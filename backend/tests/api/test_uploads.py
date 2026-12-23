"""Subida de documentos desde el navegador (web 3.17 y 3.18): cuarentena, tipo, antivirus, publicación, cuotas y escaneo."""

from __future__ import annotations

import asyncio
import hashlib
import io
import os
import threading
import uuid
import zipfile
from collections.abc import AsyncIterator, Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import AppSetting, Location, Run, Upload, User
from app.integrations.clamav import ScanVerdict
from app.jobs import queue, runner
from app.jobs.operations import upload_check
from tests.conftest import ADMIN_PASSWORD, add_member, login_as, project_payload

#: Marca del antivirus falso: el EICAR de verdad lo bloquea el antivirus del equipo de pruebas en la cuarentena.
EICAR = b"DOW-FAKE-VIRUS-MARKER"
PDF = b"%PDF-1.7\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _docx(*, macro: bool = False, extra: bytes = b"") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        kind = "macroEnabled" if macro else "document"
        archive.writestr("[Content_Types].xml", f"<Types><Override ContentType='{kind}'/></Types>")
        archive.writestr("word/document.xml", "<w:document/>")
        if extra:
            archive.writestr("word/media/zeros.bin", extra)
    return buffer.getvalue()


class FakeScanner:
    def __init__(self, status: str = "ok") -> None:
        self.status = status
        self.scanned = 0

    def scan(self, path: Path) -> ScanVerdict:
        self.scanned += 1
        if self.status == "down":
            return ScanVerdict("unavailable")
        if EICAR in path.read_bytes():
            return ScanVerdict("infected", "Eicar-Test-Signature")
        return ScanVerdict("clean")


@pytest.fixture
def scanner(monkeypatch: pytest.MonkeyPatch) -> FakeScanner:
    fake = FakeScanner()
    monkeypatch.setattr(upload_check, "scanner_for", lambda _settings: fake)
    return fake


@pytest.fixture
def project(user_client: TestClient, project_locations: dict[str, Location], db: Session) -> dict[str, Any]:
    source = project_locations["source"]
    source.access = "rw"
    source.uploads_allowed = True
    db.add(AppSetting(key="uploads_enabled", value=True))
    db.commit()
    response = user_client.post("/api/v1/projects", json=project_payload(project_locations, source_subpaths=["2024"]))
    assert response.status_code == 201, response.text
    return dict(response.json())


def _put(client: TestClient, project: dict[str, Any], name: str, data: bytes, batch: str, **query: Any) -> Any:
    return client.put(
        f"/api/v1/projects/{project['id']}/uploads/files",
        params={"batch_id": batch, "name": name, "folder": "2024", **query},
        content=data,
        headers={"Content-Type": "application/octet-stream"},
    )


def _check(client: TestClient, db: Session, project: dict[str, Any], batch: str) -> Run:
    started = client.post(f"/api/v1/projects/{project['id']}/uploads/{batch}/check")
    assert started.status_code == 202, started.text
    run_id = started.json()["id"]
    assert queue.claim_next(db, "worker-test", ("cpu",)) == run_id
    runner.main(run_id)
    db.expire_all()
    run = db.get(Run, run_id)
    assert run is not None
    return run


def _uploads(db: Session, batch: str) -> dict[str, Upload]:
    db.expire_all()
    return {u.original_name: u for u in db.scalars(select(Upload).where(Upload.batch_id == batch))}


def test_off_by_default(user_client: TestClient, project_locations: dict[str, Location]) -> None:
    created = user_client.post("/api/v1/projects", json=project_payload(project_locations)).json()
    options = user_client.get(f"/api/v1/projects/{created['id']}/uploads/options").json()

    assert not options["enabled"] and options["reason"] == "uploads_disabled"
    put = _put(user_client, created, "a.pdf", PDF, str(uuid.uuid4()))
    assert put.status_code == 403 and put.json()["code"] == "uploads_disabled"


def test_good_files_are_published_and_bad_ones_rejected(
    user_client: TestClient,
    db: Session,
    migrated: Settings,
    project: dict[str, Any],
    scanner: FakeScanner,
) -> None:
    batch = str(uuid.uuid4())
    (migrated.locations_root / "origen" / "2024" / "_subidas").mkdir()
    (migrated.locations_root / "origen" / "2024" / "_subidas" / "acta.pdf").write_bytes(b"ya estaba")
    files = {
        "acta.pdf": PDF,  # ya existe uno con ese nombre: no se pisa
        "informe.docx": _docx(),
        "macros.docx": _docx(macro=True),
        "bomba.docx": _docx(extra=b"\0" * 20_000_000),
        "falso.pdf": b"MZ\x90\x00ejecutable",
        "virus.txt": EICAR,
    }
    for name, data in files.items():
        assert _put(user_client, project, name, data, batch, scan_after="false").status_code == 201

    run = _check(user_client, db, project, batch)

    assert run.status == "succeeded", run.error_message
    assert run.result == {"accepted": 2, "rejected": 4, "pending": 0, "errors": 0}
    found = _uploads(db, batch)
    assert {name: (u.status, u.reason) for name, u in found.items()} == {
        "acta.pdf": ("accepted", None),
        "informe.docx": ("accepted", None),
        "macros.docx": ("rejected_type", "macro"),
        "bomba.docx": ("rejected_type", "zip_bomb"),
        "falso.pdf": ("rejected_type", "type_mismatch"),
        "virus.txt": ("rejected_virus", "Eicar-Test-Signature"),
    }
    uploaded = migrated.locations_root / "origen" / "2024" / "_subidas"
    assert sorted(p.name for p in uploaded.iterdir()) == ["acta (2).pdf", "acta.pdf", "informe.docx"]
    assert (uploaded / "acta.pdf").read_bytes() == b"ya estaba"
    assert found["acta.pdf"].published_name == "_subidas/acta (2).pdf"
    assert not any((migrated.data_dir / "uploads").rglob("*")) or all(
        p.is_dir() for p in (migrated.data_dir / "uploads").rglob("*")
    )  # la cuarentena queda vacía


def test_antivirus_down_keeps_files_in_quarantine(
    user_client: TestClient,
    db: Session,
    migrated: Settings,
    project: dict[str, Any],
    scanner: FakeScanner,
) -> None:
    scanner.status = "down"
    batch = str(uuid.uuid4())
    _put(user_client, project, "acta.pdf", PDF, batch)

    run = _check(user_client, db, project, batch)

    assert run.result == {"accepted": 0, "rejected": 0, "pending": 1, "errors": 0}
    assert _uploads(db, batch)["acta.pdf"].reason == "antivirus_unavailable"
    assert not (migrated.locations_root / "origen" / "2024" / "_subidas").exists()  # nada sin analizar

    scanner.status = "ok"
    again = _check(user_client, db, project, batch)  # se puede volver a revisar
    assert again.result is not None and again.result["accepted"] == 1


def test_scan_after_enqueues_a_scan_as_the_uploader(
    user_client: TestClient, db: Session, user: User, project: dict[str, Any], scanner: FakeScanner
) -> None:
    batch = str(uuid.uuid4())
    _put(user_client, project, "acta.pdf", PDF, batch)  # por omisión, upload_scan_after = true

    run = _check(user_client, db, project, batch)

    assert run.result is not None and run.result["scan_run_id"]
    scan = db.get(Run, run.result["scan_run_id"])
    assert scan is not None and scan.operation == "scan" and scan.created_by == user.id
    assert scan.params["folders"] == []  # la única carpeta del proyecto: todas


def test_names_and_folders_are_validated(user_client: TestClient, project: dict[str, Any]) -> None:
    batch = str(uuid.uuid4())

    def reason(name: str, data: bytes = PDF, **query: Any) -> str:
        response = _put(user_client, project, name, data, batch, **query)
        assert response.status_code == 422, response.text
        return str(response.json()["reason"])

    assert reason("script.exe") == "unsupported_type"
    assert reason("macro.docm") == "unsupported_type"
    assert reason("....pdf") == "invalid_name"
    assert reason("a.pdf", folder="2025") == "folder_not_saved"
    assert reason("vacio.pdf", b"") == "empty"
    created = _put(user_client, project, "../../fuera/informe.pdf", PDF, batch).json()
    assert created["original_name"] == "informe.pdf" and created["status"] == "quarantined"


def test_limits_per_file_batch_and_day(user_client: TestClient, db: Session, project: dict[str, Any]) -> None:
    db.add_all(
        [
            AppSetting(key="upload_max_file_mb", value=1),
            AppSetting(key="upload_max_files", value=2),
            AppSetting(key="upload_user_daily_mb", value=2),
        ]
    )
    db.commit()
    batch = str(uuid.uuid4())

    big = _put(user_client, project, "grande.pdf", PDF + b"0" * (1024 * 1024), batch)
    assert big.status_code == 413 and big.json()["code"] == "upload_too_large"
    assert _put(user_client, project, "a.pdf", PDF + b"0" * 900_000, batch).status_code == 201
    assert _put(user_client, project, "b.pdf", PDF + b"0" * 900_000, batch).status_code == 201
    third = _put(user_client, project, "c.pdf", PDF, batch)
    assert third.status_code == 429 and third.json()["code"] == "upload_quota"  # 2 por subida
    over = _put(user_client, project, "d.pdf", PDF + b"0" * 400_000, str(uuid.uuid4()))
    assert over.status_code == 413  # quedan ~0,2 MB de los 2 MB del día
    assert user_client.get(f"/api/v1/projects/{project['id']}/uploads/options").json()["remaining_bytes"] < 300_000


def test_viewers_and_strangers_cannot_upload(
    user_client: TestClient,
    client: TestClient,
    project: dict[str, Any],
    make_user: Callable[..., User],
) -> None:
    viewer = add_member(user_client, project["id"], make_user, "lectora", "viewer")
    make_user("ajena")
    stranger = login_as(client, "ajena")
    batch = str(uuid.uuid4())

    assert _put(viewer, project, "a.pdf", PDF, batch).status_code == 403
    assert viewer.get(f"/api/v1/projects/{project['id']}/uploads/options").json()["reason"] == "forbidden"
    assert _put(stranger, project, "a.pdf", PDF, batch).status_code == 404
    assert _put(user_client, project, "a.pdf", PDF, batch).status_code == 201
    assert viewer.post(f"/api/v1/projects/{project['id']}/uploads/{batch}/check").status_code == 403
    other = add_member(user_client, project["id"], make_user, "editora", "editor")
    assert other.post(f"/api/v1/projects/{project['id']}/uploads/{batch}/check").status_code == 404  # no es suya


def test_only_rw_source_locations_allow_uploads(
    user_client: TestClient, admin: User, project_locations: dict[str, Location]
) -> None:
    admin_api = login_as(user_client, admin.username, ADMIN_PASSWORD)
    source = project_locations["source"]

    refused = admin_api.patch(f"/api/v1/locations/{source.id}", json={"uploads_allowed": True})
    assert refused.status_code == 422 and refused.json()["code"] == "invalid_upload_location"  # es de solo lectura
    allowed = admin_api.patch(f"/api/v1/locations/{source.id}", json={"access": "rw", "uploads_allowed": True})
    assert allowed.status_code == 200 and allowed.json()["uploads_allowed"] is True


def test_quarantine_expires(user_client: TestClient, db: Session, migrated: Settings, project: dict[str, Any]) -> None:
    from datetime import timedelta

    from app.db.models import utcnow
    from app.domain.uploads import service

    batch = str(uuid.uuid4())
    _put(user_client, project, "acta.pdf", PDF, batch)
    upload = _uploads(db, batch)["acta.pdf"]
    upload.created_at = utcnow() - timedelta(hours=25)
    db.commit()

    assert service.expire_quarantine(db, migrated) == 1
    assert _uploads(db, batch)["acta.pdf"].status == "expired"
    assert not service.quarantine_path(migrated, upload).exists()


def test_quota_is_reserved_before_receiving_even_across_sessions(db: Session, project: dict[str, Any]) -> None:
    """3.18 (D4): dos procesos reservando a la vez la misma cuota: solo uno lo consigue (``BEGIN IMMEDIATE``)."""
    import threading

    from sqlalchemy.orm import sessionmaker

    from app.db.models import Project
    from app.domain.uploads import service
    from app.domain.uploads.errors import UploadQuotaError, UploadTooLargeError

    db.add(AppSetting(key="upload_user_daily_mb", value=2))
    db.commit()
    owner_id = db.scalar(select(Project.created_by).where(Project.id == project["id"]))
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    gate = threading.Barrier(2)
    outcomes: list[str] = []

    def reserve() -> None:
        from app.core.config import get_settings
        from app.domain.settings.service import effective_settings

        with factory() as session:
            settings = effective_settings(session, get_settings())
            proj = session.get(Project, project["id"])
            actor = session.get(User, owner_id)
            assert proj is not None and actor is not None
            gate.wait()
            try:
                service._reserve(
                    session,
                    settings,
                    proj,
                    batch_id=str(uuid.uuid4()),
                    folder="2024",
                    subpath="",
                    name="a.pdf",
                    size=1_500_000,
                    scan_after=False,
                    actor=actor,
                )
                outcomes.append("reserved")
            except UploadQuotaError, UploadTooLargeError:
                outcomes.append("refused")

    threads = [threading.Thread(target=reserve) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(outcomes) == ["refused", "reserved"]
    assert db.scalar(select(func.count()).select_from(Upload).where(Upload.status == "receiving")) == 1


def test_length_is_required_and_body_cannot_exceed_it(
    user_client: TestClient, db: Session, project: dict[str, Any]
) -> None:
    url = f"/api/v1/projects/{project['id']}/uploads/files"
    params = {"batch_id": str(uuid.uuid4()), "name": "a.pdf", "folder": "2024"}

    chunked = user_client.put(
        url, params=params, content=iter([PDF]), headers={"Content-Type": "application/octet-stream"}
    )
    assert chunked.status_code == 411  # sin Content-Length no hay reserva posible
    assert db.scalar(select(func.count()).select_from(Upload)) == 0


def test_failed_receive_releases_the_reservation(
    user_client: TestClient, db: Session, migrated: Settings, project: dict[str, Any]
) -> None:
    from datetime import timedelta

    from app.db.models import utcnow
    from app.domain.uploads import service

    rejected = _put(user_client, project, "a.exe", b"MZ", str(uuid.uuid4()))
    assert rejected.status_code == 422
    assert db.scalar(select(func.count()).select_from(Upload)) == 0

    orphan = Upload(
        batch_id=str(uuid.uuid4()),
        project_id=project["id"],
        folder="2024",
        original_name="x.pdf",
        size_bytes=10_000,
        sha256="",
        status="receiving",
        scan_after=False,
        created_at=utcnow() - timedelta(hours=2),
    )
    db.add(orphan)
    db.commit()
    service.expire_quarantine(db, migrated)
    db.expire_all()
    assert db.get(Upload, orphan.id) is None  # la reserva de un proceso caído no bloquea la cuota


def test_stalled_upload_is_cut_and_releases_its_reservation(
    db: Session, migrated: Settings, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una conexión que deja de mandar datos no retiene la cuota hasta la limpieza de una hora."""
    from app.core.config import get_settings
    from app.db.models import Project
    from app.domain.identity.audit import CLI_CONTEXT
    from app.domain.projects.service import ProjectAccess
    from app.domain.settings.service import effective_settings
    from app.domain.uploads import service
    from app.domain.uploads.errors import UploadTimeoutError

    monkeypatch.setattr(service, "RECEIVING_IDLE_SECONDS", 0.05)
    proj = db.get(Project, project["id"])
    assert proj is not None
    actor = db.get(User, proj.created_by)
    assert actor is not None

    async def stalled() -> AsyncIterator[bytes]:
        yield PDF[:10]
        await asyncio.sleep(5)
        yield PDF[10:]

    with pytest.raises(UploadTimeoutError):
        asyncio.run(
            service.receive(
                db,
                effective_settings(db, get_settings()),
                ProjectAccess(project=proj, role="owner"),
                stalled(),
                batch_id=str(uuid.uuid4()),
                folder="2024",
                name="a.pdf",
                size=len(PDF),
                scan_after=False,
                actor=actor,
                ctx=CLI_CONTEXT,
            )
        )
    assert db.scalar(select(func.count()).select_from(Upload)) == 0
    assert not any(p.is_file() for p in service.quarantine_dir(migrated).rglob("*"))


def test_publish_never_overwrites_and_keeps_numbering(tmp_path: Path) -> None:
    from app.domain.uploads import service

    root = tmp_path / "ubicacion"
    (root / "2024").mkdir(parents=True)
    source = tmp_path / "a.pdf"
    source.write_bytes(PDF)
    names = [service.publish(root, "2024", "a.pdf", source, timeout=5, subpath="x/y") for _ in range(3)]

    assert names == ["_subidas/x/y/a.pdf", "_subidas/x/y/a (2).pdf", "_subidas/x/y/a (3).pdf"]
    assert sorted(p.name for p in (root / "2024" / "_subidas" / "x" / "y").iterdir()) == [
        "a (2).pdf",
        "a (3).pdf",
        "a.pdf",
    ]


@pytest.mark.posix_paths
def test_symlink_swapped_in_after_the_check_is_not_followed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sin carrera entre comprobar y usar: aunque la carpeta pase a ser un enlace justo al abrirla, no se sigue."""
    from app.domain.uploads import service

    assert service._FD_WALK
    root = tmp_path / "ubicacion"
    (root / "2024" / "_subidas").mkdir(parents=True)
    outside = tmp_path / "fuera"
    outside.mkdir()
    source = tmp_path / "a.pdf"
    source.write_bytes(PDF)
    real_open_dir = service._open_dir

    def swap(name: str, dir_fd: int) -> int:
        if name == "dentro":  # el atacante cambia la carpeta por un enlace tras crearla
            os.mkdir(name, dir_fd=dir_fd)
            os.rmdir(name, dir_fd=dir_fd)
            os.symlink(outside, name, dir_fd=dir_fd)
        return real_open_dir(name, dir_fd)

    monkeypatch.setattr(service, "_open_dir", swap)
    with pytest.raises(OSError):
        service.publish(root, "2024", "a.pdf", source, timeout=5, subpath="dentro")
    assert not any(outside.iterdir())


def test_subfolders_keep_their_structure(
    user_client: TestClient, db: Session, migrated: Settings, project: dict[str, Any], scanner: FakeScanner
) -> None:
    batch = str(uuid.uuid4())
    assert _put(user_client, project, "a.pdf", PDF, batch, subpath="Expediente 12/anexos").status_code == 201
    assert _put(user_client, project, "a.pdf", PDF, batch, subpath="Expediente 12").status_code == 201
    assert _put(user_client, project, "b.pdf", PDF, batch, subpath="CON").status_code == 201

    run = _check(user_client, db, project, batch)

    assert run.status == "succeeded", run.error_message
    base = migrated.locations_root / "origen" / "2024" / "_subidas"
    assert (base / "Expediente 12" / "anexos" / "a.pdf").read_bytes() == PDF
    assert (base / "Expediente 12" / "a.pdf").is_file()
    assert (base / "_CON" / "b.pdf").is_file()
    published = sorted(db.scalars(select(Upload.published_name).where(Upload.batch_id == batch)))
    assert published == ["_subidas/Expediente 12/a.pdf", "_subidas/Expediente 12/anexos/a.pdf", "_subidas/_CON/b.pdf"]


@pytest.mark.parametrize("subpath", ["../fuera", "a/../../fuera", "a\\b", "/a/./b", "a/b/c/d/e/f", "x" * 101, "a//b"])
def test_unsafe_subfolders_are_refused(user_client: TestClient, project: dict[str, Any], subpath: str) -> None:
    put = _put(user_client, project, "a.pdf", PDF, str(uuid.uuid4()), subpath=subpath)
    assert put.status_code == 422 and put.json()["reason"] == "invalid_path"


@pytest.mark.posix_paths
def test_symlinked_subfolder_is_not_followed(
    user_client: TestClient,
    db: Session,
    migrated: Settings,
    project: dict[str, Any],
    scanner: FakeScanner,
    tmp_path: Path,
) -> None:
    outside = tmp_path / "fuera"
    outside.mkdir()
    base = migrated.locations_root / "origen" / "2024" / "_subidas"
    base.mkdir()
    (base / "enlace").symlink_to(outside, target_is_directory=True)
    batch = str(uuid.uuid4())
    assert _put(user_client, project, "a.pdf", PDF, batch, subpath="enlace/dentro").status_code == 201

    _check(user_client, db, project, batch)

    assert _uploads(db, batch)["a.pdf"].reason == "publish_failed"
    assert not any(outside.iterdir())


# --- 3.18.7: la recepción va en hilos; ningún corte deja reserva ni fichero a medias ---------------------------------


def _receive(db: Session, project: dict[str, Any], chunks: AsyncIterator[bytes], size: int) -> Coroutine[Any, Any, Any]:
    from app.core.config import get_settings
    from app.db.models import Project
    from app.domain.identity.audit import CLI_CONTEXT
    from app.domain.projects.service import ProjectAccess
    from app.domain.settings.service import effective_settings
    from app.domain.uploads import service

    proj = db.get(Project, project["id"])
    assert proj is not None
    actor = db.get(User, proj.created_by)
    assert actor is not None
    return service.receive(
        db,
        effective_settings(db, get_settings()),
        ProjectAccess(project=proj, role="owner"),
        chunks,
        batch_id=str(uuid.uuid4()),
        folder="2024",
        name="a.pdf",
        size=size,
        scan_after=False,
        actor=actor,
        ctx=CLI_CONTEXT,
    )


def _nothing_left(db: Session, settings: Settings) -> bool:
    files = [p for p in (settings.data_dir / "uploads").rglob("*") if p.is_file()]
    return db.scalar(select(func.count()).select_from(Upload)) == 0 and not files


def test_body_longer_than_declared_leaves_nothing(db: Session, migrated: Settings, project: dict[str, Any]) -> None:
    from app.domain.uploads.errors import UploadTooLargeError

    async def body() -> AsyncIterator[bytes]:
        yield b"0" * (2 * 1024 * 1024)  # ya hay un tramo escrito en disco
        yield b"1"

    with pytest.raises(UploadTooLargeError):
        asyncio.run(_receive(db, project, body(), 2 * 1024 * 1024))
    assert _nothing_left(db, migrated)


def test_client_that_leaves_halfway_leaves_nothing(db: Session, migrated: Settings, project: dict[str, Any]) -> None:
    from starlette.requests import ClientDisconnect

    async def body() -> AsyncIterator[bytes]:
        yield b"0" * (2 * 1024 * 1024)
        raise ClientDisconnect()

    with pytest.raises(ClientDisconnect):
        asyncio.run(_receive(db, project, body(), 3 * 1024 * 1024))
    assert _nothing_left(db, migrated)


@pytest.mark.parametrize("stage", ["_reserve", "sha256", "record"])
def test_cancelled_upload_waits_for_its_thread_and_leaves_nothing(
    db: Session, migrated: Settings, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    """Cancelar con un hilo trabajando (reservar, escribir o cerrar) espera a que acabe y luego limpia."""
    from app.domain.uploads import service

    reached, release = threading.Event(), threading.Event()

    def held(function: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            result = function(*args, **kwargs)
            reached.set()
            assert release.wait(10)
            return result

        return wrapper

    if stage == "_reserve":
        monkeypatch.setattr(service, "_reserve", held(service._reserve))
    elif stage == "record":
        monkeypatch.setattr(service.audit, "record", held(service.audit.record))
    else:

        class SlowHash:
            def __init__(self) -> None:
                self._hash = hashlib.sha256()
                self.update = held(self._hash.update)
                self.hexdigest = self._hash.hexdigest

        monkeypatch.setattr(service, "hashlib", SimpleNamespace(sha256=SlowHash))  # solo en este módulo

    async def body() -> AsyncIterator[bytes]:
        yield PDF

    async def scenario() -> None:
        task = asyncio.ensure_future(_receive(db, project, body(), len(PDF)))
        assert await asyncio.to_thread(reached.wait, 10)
        task.cancel()
        await asyncio.sleep(0.05)
        assert not task.done()  # el hilo sigue con la sesión: la limpieza no puede empezar
        task.cancel()  # una segunda cancelación tampoco la adelanta
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    if stage == "record":  # el fichero ya estaba completo: el cierre termina y queda en cuarentena, no a medias
        assert db.scalars(select(Upload.status)).all() == ["quarantined"]
    else:
        assert _nothing_left(db, migrated)


def test_files_sent_at_once_are_all_stored_whole(
    user_client: TestClient, db: Session, migrated: Settings, project: dict[str, Any]
) -> None:
    batch = str(uuid.uuid4())
    bodies = {f"{n}.pdf": PDF + bytes([n]) * (1_500_000 + n) for n in range(3)}  # más de un tramo cada uno

    with ThreadPoolExecutor(3) as pool:
        codes = list(pool.map(lambda item: _put(user_client, project, *item, batch).status_code, bodies.items()))

    assert codes == [201, 201, 201]
    for name, upload in _uploads(db, batch).items():
        stored = (migrated.data_dir / "uploads" / batch / str(upload.id)).read_bytes()
        assert stored == bodies[name] and upload.size_bytes == len(stored)
        assert upload.sha256 == hashlib.sha256(stored).hexdigest()
