"""web 3.19.0: extensión del original en el nombre de las salidas (``acta.pdf.md``), por proyecto; conversiones a medias
y documentos a los que les faltan páginas.

El ajuste del proyecto dice lo que se quiere; cada carpeta de origen, con qué nombre están las salidas que hay en disco.
Todas las rutas que da la web tienen que salir de lo segundo."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import pytest
from doc_organize import DocumentStatus
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import AuditEntry, DuplicateGroupRow, Location, Project, Run, ScannedFolder, User, utcnow
from app.domain.documents.outputs import ProjectOutputs
from app.domain.projects.service import state_dir
from app.domain.scan.state import (
    extension_in_output,
    folder_cache,
    folder_state,
    read_output_naming,
    write_output_naming,
)
from app.integrations.doc_organize.context.freshness import converted_documents
from app.integrations.doc_organize.context.requests import SourceFolder
from tests.api.test_documents import _index, conversion, entry, write_cache
from tests.conftest import login_as, project_payload


@pytest.fixture
def project(user_client: TestClient, project_locations: dict[str, Location], migrated: Settings) -> dict[str, object]:
    response = user_client.post(
        "/api/v1/projects", json=project_payload(project_locations, source_subpaths=["2024", "2025"])
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def _url(project: dict[str, object]) -> str:
    return f"/api/v1/projects/{project['id']}"


def _state(migrated: Settings, project: dict[str, object]) -> Path:
    return state_dir(migrated, int(project["id"]))  # type: ignore[call-overload]


# --- ajuste del proyecto ---------------------------------------------------------------------------------------------


def test_new_projects_keep_the_extension_and_existing_ones_do_not(
    user_client: TestClient, project: dict[str, object], db: Session, project_locations: dict[str, Location]
) -> None:
    assert project["extension_in_output"] is True and project["extension_in_output_pending"] is False
    # Un proyecto anterior a la migración 3011 toma el valor por defecto de la columna.
    assert Project.__table__.c.extension_in_output.server_default is not None
    old = Project(tenant_id=1, name="Antiguo", source_subpaths=[], destination_subpath="", status="deleted")
    db.add(old)
    db.commit()
    db.refresh(old)
    assert old.extension_in_output is False


def test_the_owner_changes_it_and_it_is_audited(
    user_client: TestClient, project: dict[str, object], db: Session
) -> None:
    response = user_client.patch(_url(project), json={"extension_in_output": False})

    assert response.status_code == 200, response.text
    assert response.json()["extension_in_output"] is False
    entries = db.scalars(select(AuditEntry).where(AuditEntry.target_id == str(project["id"]))).all()
    assert any((e.details or {}).get("fields") == ["extension_in_output"] for e in entries)


@pytest.mark.parametrize("role", ["viewer", "editor"])
def test_only_the_owner_changes_it(
    user_client: TestClient, project: dict[str, object], make_user: Callable[..., User], role: str
) -> None:
    member = make_user("miembro")
    user_client.post(f"{_url(project)}/members", json={"user_id": member.id, "role": role})

    other = login_as(user_client, "miembro")
    assert other.patch(_url(project), json={"extension_in_output": False}).status_code == 403


@pytest.mark.parametrize("wanted", [True, False])
def test_the_run_copies_the_project_setting_and_ignores_the_client(
    user_client: TestClient, project: dict[str, object], wanted: bool
) -> None:
    user_client.patch(_url(project), json={"extension_in_output": wanted})

    response = user_client.post(f"{_url(project)}/runs", json={"operation": "scan", "extension_in_output": not wanted})

    assert response.status_code == 202, response.text
    assert response.json()["params"]["extension_in_output"] is wanted


def test_pending_until_the_folders_are_converted_again(
    user_client: TestClient,
    project: dict[str, object],
    db: Session,
    migrated: Settings,
    project_locations: dict[str, Location],
) -> None:
    state = _state(migrated, project)
    source = Path(project_locations["source"].container_path)
    write_cache(folder_cache(state, "2024"), [entry(source / "2024" / "factura.txt")])
    db.execute(
        update(ScannedFolder)
        .where(ScannedFolder.project_id == project["id"], ScannedFolder.subpath == "2024")
        .values(used=True)
    )
    db.commit()

    def pending() -> object:
        return user_client.get(_url(project)).json()["extension_in_output_pending"]

    assert pending() is True  # escaneada antes de la 3.19.0: salidas sin extensión
    write_output_naming(folder_state(state, "2024"), True)
    assert pending() is False
    user_client.patch(_url(project), json={"extension_in_output": False})
    assert pending() is True


def test_a_broken_marker_counts_as_the_old_name(tmp_path: Path) -> None:
    state = folder_state(tmp_path, "2024")
    assert read_output_naming(state) is None and extension_in_output(tmp_path, "2024") is False
    write_output_naming(state, True)
    assert extension_in_output(tmp_path, "2024") is True and extension_in_output(tmp_path, "2025") is False
    (state / "output_naming.json").write_text("{", encoding="utf-8")
    assert read_output_naming(state) is None


# --- rutas de salida -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("keeps", "name"), [(True, "acta.pdf"), (False, "acta")])
@pytest.mark.posix_paths
def test_every_output_path_follows_the_name_on_disk(
    user_client: TestClient,
    project: dict[str, object],
    db: Session,
    migrated: Settings,
    project_locations: dict[str, Location],
    keeps: bool,
    name: str,
) -> None:
    """Lista de documentos, duplicados, contexto y frescura dan la misma ruta, sea cual sea el ajuste del proyecto."""
    user_client.patch(_url(project), json={"extension_in_output": not keeps})
    state = _state(migrated, project)
    root = Path(project_locations["source"].container_path) / "2024"
    (root / "sub").mkdir(parents=True)
    (root / "sub" / "acta.pdf").write_bytes(b"%PDF-1.4")
    write_cache(folder_cache(state, "2024"), [entry(root / "sub" / "acta.pdf")])
    write_output_naming(folder_state(state, "2024"), keeps)
    expected = f"2024/sub/{name}.md"
    out = conversion(migrated)
    (out / expected).parent.mkdir(parents=True, exist_ok=True)
    (out / expected).write_text("# Acta\n", encoding="utf-8")
    (out / f"2024/sub/{name}.json").write_text('{"title": "Acta", "chunks": []}', encoding="utf-8")

    paths = ProjectOutputs(state).paths("2024", "sub/acta.pdf")
    listed = user_client.get(f"{_url(project)}/documents").json()["items"]
    folder = SourceFolder(
        folder="2024",
        root=root,
        cache_db=folder_cache(state, "2024"),
        conversion_dir=out / "2024",
        extension_in_output=extension_in_output(state, "2024"),
    )
    converted, _ = converted_documents([folder])
    run_id = str(user_client.post(f"{_url(project)}/runs", json={"operation": "dedup_preview"}).json()["id"])
    now = utcnow() - timedelta(minutes=1)
    db.execute(update(Run).where(Run.id == run_id).values(status="succeeded", started_at=now, finished_at=now))
    member = {"folder": "2024", "path": "sub/acta.pdf", "size_bytes": 1, "modified_time": 1.0, "sha256": "0" * 64}
    db.add(
        DuplicateGroupRow(
            run_id=run_id,
            group_id="g",
            reason="exact_duplicate",
            position=0,
            member_count=1,
            members=[{**member, "canonical": True}],
        )
    )
    db.commit()
    groups = user_client.get(f"/api/v1/runs/{run_id}/duplicate-groups").json()["items"]

    assert (paths.markdown, paths.json) == (expected, f"2024/sub/{name}.json")
    assert [d["output_path"] for d in listed] == [expected]
    assert [Path(c.markdown_path) for c in converted] == [out / expected]
    assert groups[0]["members"][0]["output_path"] == expected
    assert user_client.get(f"{_url(project)}/outputs", params={"path": expected}).status_code == 200


# --- conversiones a medias y borrados --------------------------------------------------------------------------------


def test_documents_tell_partial_and_deleted_and_filter_partial(
    user_client: TestClient, project: dict[str, object], migrated: Settings, project_locations: dict[str, Location]
) -> None:
    source = Path(project_locations["source"].container_path)
    entries = [
        entry(source / "2024" / "entero.pdf"),
        entry(source / "2024" / "medias.pdf").model_copy(update={"partial": True}),
        entry(source / "2024" / "ya_no.pdf").model_copy(update={"status": DocumentStatus.DELETED}),
    ]
    write_cache(folder_cache(_state(migrated, project), "2024"), entries)
    write_cache(folder_cache(_state(migrated, project), "2025"), [entry(source / "2025" / "otro.pdf")])
    base = f"{_url(project)}/documents"

    every = user_client.get(base).json()
    partial = user_client.get(base, params={"partial": True}).json()
    rest = user_client.get(base, params={"partial": False}).json()

    assert {d["path"]: d["partial"] for d in every["items"]} == {
        "entero.pdf": False,
        "medias.pdf": True,
        "ya_no.pdf": False,
        "otro.pdf": False,
    }
    assert next(d for d in every["items"] if d["path"] == "ya_no.pdf")["status"] == "deleted"
    assert partial["total"] == 1 and [d["path"] for d in partial["items"]] == ["medias.pdf"]
    assert rest["total"] == 3


# --- páginas que faltan ----------------------------------------------------------------------------------------------


def _write(root: Path, rel: str, source: str, *, without_text: list[int], unknown: list[int]) -> None:
    markdown = root / rel
    markdown.parent.mkdir(parents=True, exist_ok=True)
    markdown.write_text("# Título\n\nTexto.\n", encoding="utf-8")
    pages = {"total": 4, "native_text": [1], "ocr": [], "without_text": without_text, "unknown": unknown}
    payload = {
        "source_path": source,
        "title": Path(source).stem,
        "chunks": [{"text": "Texto.", "headings": [], "page_numbers": [1]}],
        "conversion": {"format_version": 2, "pages": pages},
    }
    markdown.with_suffix(".json").write_text(json.dumps(payload), encoding="utf-8")


def test_incomplete_documents(
    user_client: TestClient, project: dict[str, object], migrated: Settings, make_user: Callable[..., User]
) -> None:
    root = conversion(migrated)
    _write(root, "2024/cortado.pdf.md", "cortado.pdf", without_text=[2], unknown=[3, 4])
    _write(root, "2024/entero.pdf.md", "entero.pdf", without_text=[], unknown=[])
    _write(root, "2024/privado/nomina.pdf.md", "privado/nomina.pdf", without_text=[2], unknown=[])
    _write(root, "2025/blanco.pdf.md", "blanco.pdf", without_text=[2, 3], unknown=[])
    (migrated.locations_root / "origen" / "2024" / "privado").mkdir(parents=True, exist_ok=True)
    base = f"{_url(project)}/documents/incomplete"

    before = user_client.get(base).json()
    _index(migrated, project)
    found = user_client.get(base).json()
    in_2025 = user_client.get(base, params={"folder": "2025"}).json()
    saved = user_client.put(
        f"{_url(project)}/exclusions",
        json={"excluded": ["2024/privado"], "ignore_patterns": [], "exclude_system_folders": False},
    )
    visible = user_client.get(base).json()
    annotations = user_client.get(f"{_url(project)}/outputs/annotations", params={"path": "2024/cortado.pdf.md"}).json()

    assert before == {"items": [], "total": 0, "indexed_at": None, "index_status": "missing"}
    assert found["index_status"] == "ready" and found["indexed_at"] is not None and found["total"] == 3
    assert found["items"][0] == {
        "output_path": "2024/cortado.pdf.md",
        "title": "Título",
        "folder": "2024",
        "path": "cortado.pdf",
        "pages_total": 4,
        "pages_without_text": 1,
        "pages_unknown": 2,
    }
    assert [d["output_path"] for d in in_2025["items"]] == ["2025/blanco.pdf.md"]
    assert saved.status_code == 200, saved.text
    assert {d["path"] for d in visible["items"]} == {"cortado.pdf", "blanco.pdf"}
    assert annotations["pages"] == {"total": 4, "without_text": 1, "unknown": 2}
    assert user_client.get(base, params={"folder": "otra"}).json()["code"] == "folder_not_saved"
    make_user("ajena")
    assert login_as(user_client, "ajena").get(base).status_code == 404
