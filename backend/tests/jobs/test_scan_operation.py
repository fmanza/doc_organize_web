"""Operación ``scan`` (Fase 4) en el propio proceso, con doc_organize sustituido en la capa anticorrupción: una llamada
por carpeta, recuentos sumados, errores guardados sin rutas del contenedor, carpetas marcadas como usadas, cancelación
a mitad conservando lo hecho, documento que agota el tiempo (parada ordenada) y la vista previa de «forzar».

La conversión real con Docling está en ``tests/integration/test_scan_real.py`` (marcada ``integration``)."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import doc_organize
import pytest
from doc_organize import ScanEventType
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.models import (
    Artifact,
    AuditEntry,
    Location,
    Project,
    Run,
    RunEvent,
    ScanError,
    ScannedFolder,
    Worker,
    utcnow,
)
from app.db.session import get_engine
from app.domain.runs.operations import ScanParams
from app.domain.scan.state import read_output_naming, write_output_naming
from app.integrations import doc_organize as library
from app.integrations.doc_organize import ScanFailure, ScanOutcome, ScanProgress, ScanRequest, ScanTiming
from app.jobs import queue
from app.jobs.context import JobCancelled, JobContext, JobFailed, JobRecycle
from app.jobs.operations import scan as scan_op
from app.jobs.operations._scan_times import TIMES_REL
from app.jobs.operations.scan import folder_state
from tests.conftest import project_payload

Fake = Callable[..., ScanOutcome]


@pytest.fixture
def project(user_client: TestClient, project_locations: dict[str, Location], migrated: Settings) -> Project:
    (migrated.locations_root / "origen" / "2025" / "b.txt").write_text("otro documento", encoding="utf-8")
    payload = project_payload(project_locations, source_subpaths=["2024", "2025"])
    response = user_client.post("/api/v1/projects", json=payload)
    assert response.status_code == 201, response.text
    with sessionmaker(bind=get_engine(), expire_on_commit=False)() as db:
        loaded = db.get(Project, response.json()["id"])
        assert loaded is not None
        _ = (loaded.source_location, loaded.destination_location)
        db.expunge(loaded)
        return loaded


@pytest.fixture
def ctx(
    user_client: TestClient, project: Project, db: Session, migrated: Settings, tmp_path: Path
) -> Iterator[JobContext]:
    response = user_client.post(f"/api/v1/projects/{project.id}/runs", json={"operation": "scan"})
    assert response.status_code == 202, response.text
    assert queue.claim_next(db, "worker-test", ("cpu",)) == response.json()["id"]
    context = JobContext(
        run_id=response.json()["id"],
        settings=migrated,
        session_factory=sessionmaker(bind=get_engine(), expire_on_commit=False),
        workdir=tmp_path / "run",
        created_by=project.created_by,
    )
    yield context
    context.stop_cancel_watch()


def _outcome(request: ScanRequest, **summary: Any) -> ScanOutcome:
    return ScanOutcome(
        summary={"scanned": 1, "converted": 1, "duration_seconds": 0.5, **summary}, event_schema_version=1
    )


@pytest.mark.posix_paths
def test_one_call_per_folder_with_summed_counts(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[ScanRequest] = []
    source = Path(project.source_location.container_path)

    def fake(
        request: ScanRequest, *, on_progress: Callable[[ScanProgress], None], is_cancelled: Callable[[], bool]
    ) -> ScanOutcome:
        calls.append(request)
        folder = request.folders[0]
        on_progress(ScanProgress("conversion", 0, 1, str(folder / "doc.pdf")))
        outcome = _outcome(request)
        if folder.name == "2025":
            outcome.failures = [ScanFailure(str(folder / "roto.pdf"), f"No se pudo abrir {folder}/roto.pdf", 2, False)]
            outcome.warnings = [f"La carpeta {source}/vieja ya no existe"]
        return outcome

    monkeypatch.setattr(library, "run_scan", fake)

    result = scan_op.run(ctx, ScanParams(), project).stored()

    assert [c.folders for c in calls] == [[source / "2024"], [source / "2025"]]
    assert all(not c.force and c.use_ocr for c in calls)
    # Cada carpeta es un ámbito propio: salida y caché separadas (sin esto, 2024/x/a.pdf y 2025/x/a.pdf chocarían).
    project_state = ctx.settings.data_dir / "projects" / str(project.id)
    assert [c.output_subdir for c in calls] == ["2024", "2025"]
    assert [c.state_root for c in calls] == [folder_state(project_state, "2024"), folder_state(project_state, "2025")]
    assert calls[0].state_root != calls[1].state_root and calls[0].state_root.is_relative_to(project_state)
    assert result["scanned"] == 2 and result["converted"] == 2 and result["errors"] == 1
    assert result["folders"] == 2 and result["duration_seconds"] == 1.0 and result["event_schema_version"] == 1
    error = db.scalars(select(ScanError).where(ScanError.run_id == ctx.run_id)).one()
    assert (error.path, error.message, error.retry_count) == (
        "2025/roto.pdf",
        "No se pudo abrir «Origen»/2025/roto.pdf",
        2,
    )
    folders = db.scalars(select(ScannedFolder).where(ScannedFolder.project_id == project.id)).all()
    assert all(f.used and f.last_run_id == ctx.run_id for f in folders)
    logs = [e.data["message"] for e in db.scalars(select(RunEvent).where(RunEvent.type == "log"))]
    assert "La carpeta «Origen»/vieja ya no existe" in logs
    run = db.get(Run, ctx.run_id)
    assert run is not None and run.progress is not None
    assert all(str(source) not in str(e.data) for e in db.scalars(select(RunEvent)))


def test_force_works_folder_by_folder_and_is_audited(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[ScanRequest] = []

    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        calls.append(request)
        return _outcome(request, converted=5)

    monkeypatch.setattr(library, "run_scan", fake)
    monkeypatch.setattr(library, "cached_paths", lambda output, state: [])

    result = scan_op.run(ctx, ScanParams(force=True), project).stored()

    assert len(calls) == 2 and all(c.force and len(c.folders) == 1 for c in calls)
    assert result["converted"] == 10
    assert db.scalars(select(AuditEntry).where(AuditEntry.action == "project.scan_force")).one()


@pytest.mark.posix_paths
def test_cancel_midway_keeps_what_was_done(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(
        request: ScanRequest, *, on_progress: Callable[[ScanProgress], None], is_cancelled: Callable[[], bool]
    ) -> ScanOutcome:
        with sessionmaker(bind=get_engine())() as other:
            other.execute(update(Run).where(Run.id == ctx.run_id).values(cancel_requested=True, cancel_reason="user"))
            other.commit()
        deadline = time.monotonic() + 10
        while not is_cancelled() and time.monotonic() < deadline:  # doc_organize para entre documentos
            time.sleep(0.1)
        outcome = _outcome(request, converted=1)
        outcome.cancelled = True
        outcome.failures = [ScanFailure(str(request.folders[0] / "x.pdf"), "fallo", 1, False)]
        return outcome

    monkeypatch.setattr(library, "run_scan", fake)
    ctx.start_cancel_watch()

    with pytest.raises(JobCancelled) as stopped:
        scan_op.run(ctx, ScanParams(), project)

    assert stopped.value.result is not None and stopped.value.result.stored()["converted"] == 1
    assert db.scalar(select(ScanError.path).where(ScanError.run_id == ctx.run_id)) == "2024/x.pdf"
    folders = db.scalars(select(ScannedFolder).where(ScannedFolder.project_id == project.id)).all()
    assert not any(f.used for f in folders)  # ninguna carpeta terminó


def test_document_over_the_time_limit_stops_in_order(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un documento que tarda más que el job: el worker pide parar (``timeout``) y la caché de lo hecho se guarda."""

    def fake(
        request: ScanRequest, *, on_progress: Callable[[ScanProgress], None], is_cancelled: Callable[[], bool]
    ) -> ScanOutcome:
        queue.request_stop(db, ctx.run_id, reason="timeout")  # lo que hace el worker al vencer el plazo
        while not is_cancelled():
            time.sleep(0.1)  # el documento lento termina y la librería para antes del siguiente
        outcome = _outcome(request, converted=3)
        outcome.cancelled = True
        return outcome

    monkeypatch.setattr(library, "run_scan", fake)
    ctx.start_cancel_watch()

    with pytest.raises(JobCancelled) as stopped:
        scan_op.run(ctx, ScanParams(), project)

    assert stopped.value.result is not None and stopped.value.result.stored()["converted"] == 3
    assert db.scalar(select(Run.cancel_reason).where(Run.id == ctx.run_id)) == "timeout"


def test_missing_folder_is_skipped_with_a_warning(
    ctx: JobContext, project: Project, db: Session, migrated: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    (migrated.locations_root / "origen" / "2025" / "b.txt").unlink()
    (migrated.locations_root / "origen" / "2025").rmdir()
    calls: list[ScanRequest] = []
    monkeypatch.setattr(library, "run_scan", lambda request, **_: calls.append(request) or _outcome(request))

    result = scan_op.run(ctx, ScanParams(), project).stored()

    assert result["folders"] == 1 and len(calls) == 1
    logs = [e.data["message"] for e in db.scalars(select(RunEvent).where(RunEvent.type == "log"))]
    assert any("2025" in m and "ya no existe" in m for m in logs)


def test_worker_without_the_option_fails(ctx: JobContext, project: Project, db: Session) -> None:
    db.add(
        Worker(id="worker-test", queues=["cpu"], version="t", heartbeat_at=utcnow(), capabilities={"gpu_ready": False})
    )
    db.commit()

    with pytest.raises(JobFailed) as failed:
        scan_op.run(ctx, ScanParams(use_gpu=True), project)

    assert failed.value.code == "option_unavailable"


def _caches(project: Project, ctx: JobContext, by_folder: dict[str, list[str]]) -> Callable[[Path, Path], list[str]]:
    state = ctx.settings.data_dir / "projects" / str(project.id)
    states = {folder_state(state, sub): paths for sub, paths in by_folder.items()}
    return lambda output, folder_state_dir: states.get(folder_state_dir, [])


@pytest.mark.posix_paths
def test_force_preview_counts_cache_and_orphans(
    ctx: JobContext, project: Project, migrated: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = Path(project.source_location.container_path).resolve()
    conversions = tmp_path / "conversiones"
    (conversions / "2024").mkdir(parents=True)
    (conversions / "2024" / "factura.md").write_text("# Factura", encoding="utf-8")
    cached = {"2024": [str(source / "2024" / "factura.txt"), str(source / "2024" / "borrado.txt")]}
    monkeypatch.setattr(library, "cached_paths", _caches(project, ctx, cached))
    monkeypatch.setattr(library, "conversion_dir", lambda output, state, subdir: conversions / subdir)

    result = scan_op.run(ctx, ScanParams(force=True, dry_run=True), project).stored()

    assert result == {
        "cached": 2,
        "orphaned": 1,
        "excluded": 0,
        "output_files": 1,
        "output_bytes": len("# Factura"),
    }


def test_force_refuses_a_cache_with_documents_outside_its_folder(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    """doc_organize daría a esos documentos una salida plana y podría borrar la de otro: «forzar» no sigue."""
    source = Path(project.source_location.container_path).resolve()
    monkeypatch.setattr(library, "cached_paths", _caches(project, ctx, {"2024": [str(source / "2025" / "b.txt")]}))
    monkeypatch.setattr(library, "run_scan", lambda request, **_: pytest.fail("no debe llegar a doc_organize"))

    with pytest.raises(JobFailed) as failed:
        scan_op.run(ctx, ScanParams(force=True), project)

    assert failed.value.code == "cache_outside_folders"


def test_a_failing_folder_does_not_stop_the_others(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        if request.folders[0].name == "2024":
            raise OSError("corte de red")
        return _outcome(request, converted=4)

    monkeypatch.setattr(library, "run_scan", fake)

    with pytest.raises(JobFailed) as failed:
        scan_op.run(ctx, ScanParams(), project)

    assert failed.value.code == "scan_failed"
    assert failed.value.result is not None and failed.value.result.stored()["converted"] == 4
    assert failed.value.result.stored()["failed_folders"] == 1
    used = {f.subpath: f.used for f in db.scalars(select(ScannedFolder).where(ScannedFolder.project_id == project.id))}
    assert used == {"2024": False, "2025": True}


def test_a_folder_that_shows_up_empty_explains_why_force_stops(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        if request.folders[0].name == "2024":
            raise library.EmptySourceError("sin documentos")
        return _outcome(request, converted=4)

    monkeypatch.setattr(library, "cached_paths", _caches(project, ctx, {}))
    monkeypatch.setattr(library, "run_scan", fake)

    with pytest.raises(JobFailed) as failed:
        scan_op.run(ctx, ScanParams(force=True), project)

    assert failed.value.result is not None and failed.value.result.stored()["failed_folders"] == 1
    messages = [
        str(event.data["message"])
        for event in db.scalars(select(RunEvent).where(RunEvent.run_id == ctx.run_id, RunEvent.type == "log"))
    ]
    assert any("«2024»" in m and "no se ha borrado nada" in m and "Vaciar histórico" in m for m in messages)


def test_cancel_between_folders_keeps_the_counts(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        ctx._cancel.set()  # la cancelación llega justo al terminar la primera carpeta
        return _outcome(request, converted=2)

    monkeypatch.setattr(library, "run_scan", fake)

    with pytest.raises(JobCancelled) as stopped:
        scan_op.run(ctx, ScanParams(), project)

    assert stopped.value.result is not None and stopped.value.result.stored()["converted"] == 2


# --- Fase 10: tramos (G38) -----------------------------------------------------------------------------------------


def _save_segment(db: Session, run_id: str, result: dict[str, Any]) -> None:
    """Lo que hace el runner con ``JobRecycle``: guardar el resultado en el run, que sigue ``running``."""
    db.execute(update(Run).where(Run.id == run_id).values(result=result))
    db.commit()


def test_a_long_scan_continues_in_a_new_segment(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx.settings = ctx.settings.model_copy(
        update={
            "scan_recycle_documents": 3,
            "scan_document_timeout_seconds": 600,
            "scan_io_retries": 4,
            "scan_reuse_hashes": False,
        }
    )
    calls: list[ScanRequest] = []
    outcomes = iter(
        [
            # Tramo 1: «2024» llega al límite a mitad (doc_organize 1.1.0: stopped_reason y remaining).
            ScanOutcome(
                recycled=True,
                summary={"scanned": 10, "new": 10, "converted": 3, "io_errors": 1, "remaining": 7},
            ),
            # Tramo 2: retoma «2024» (el descubrimiento ya contado, también sus io_errors) y escanea «2025».
            ScanOutcome(summary={"scanned": 10, "new": 7, "unchanged": 3, "converted": 7, "io_errors": 1}),
            ScanOutcome(summary={"scanned": 1, "new": 1, "converted": 1, "io_errors": 2}),
        ]
    )

    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        calls.append(request)
        return next(outcomes)

    monkeypatch.setattr(library, "run_scan", fake)

    with pytest.raises(JobRecycle) as first:
        scan_op.run(ctx, ScanParams(), project)
    assert first.value.result.stored()[scan_op.RESUME] == {"done": [], "partial": "2024", "failed": []}
    assert first.value.result.stored()["converted"] == 3
    _save_segment(db, ctx.run_id, first.value.result.stored())

    result = scan_op.run(ctx, ScanParams(), project).stored()

    assert [c.output_subdir for c in calls] == ["2024", "2024", "2025"]
    assert all(c.max_conversions == 3 for c in calls)
    assert {(c.document_timeout_seconds, c.io_retries, c.reuse_hashes) for c in calls} == {(600, 4, False)}
    assert result["segments"] == 2 and scan_op.RESUME not in result
    assert result["converted"] == 11 and result["scanned"] == 11 and result["new"] == 11
    assert result["io_errors"] == 3
    logs = [e.data["message"] for e in db.scalars(select(RunEvent).where(RunEvent.type == "log"))]
    assert any(m.startswith("Tramo 2:") for m in logs)
    assert any("quedan 7 conversiones" in m for m in logs)


def test_a_forced_scan_does_not_empty_the_cache_again_when_resuming(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[ScanRequest] = []
    outcomes = iter(
        [
            ScanOutcome(recycled=True, summary={"converted": 200, "remaining": 5}),
            ScanOutcome(summary={"converted": 5}),
            ScanOutcome(summary={"converted": 1}),
        ]
    )

    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        calls.append(request)
        return next(outcomes)

    monkeypatch.setattr(library, "run_scan", fake)
    monkeypatch.setattr(library, "cached_paths", lambda output, state: [])

    with pytest.raises(JobRecycle) as first:
        scan_op.run(ctx, ScanParams(force=True), project)
    _save_segment(db, ctx.run_id, first.value.result.stored())
    result = scan_op.run(ctx, ScanParams(force=True), project).stored()

    assert [c.force for c in calls] == [True, False, True]
    assert result["converted"] == 206
    assert len(db.scalars(select(AuditEntry).where(AuditEntry.action == "project.scan_force")).all()) == 1


def test_a_finished_folder_is_not_scanned_again(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[ScanRequest] = []
    monkeypatch.setattr(library, "run_scan", lambda request, **_: calls.append(request) or _outcome(request))
    _save_segment(
        db,
        ctx.run_id,
        {"folders": 2, "force": False, "converted": 4, scan_op.RESUME: {"done": ["2024"], "partial": "2025"}},
    )

    result = scan_op.run(ctx, ScanParams(), project).stored()

    assert [c.output_subdir for c in calls] == ["2025"]
    assert result["converted"] == 5 and result["segments"] == 2


# --- web 1.4.0: exclusiones y patrones (G41) -----------------------------------------------------------------------


def test_exclusions_and_patterns_reach_each_folder(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[ScanRequest] = []
    monkeypatch.setattr(library, "run_scan", lambda request, **_: calls.append(request) or _outcome(request))
    source = Path(project.source_location.container_path).resolve()

    scan_op.run(ctx, ScanParams(exclusions={"2024": ["fotos", "a/b"]}, ignore_patterns=["~$*", "@eaDir"]), project)

    assert calls[0].exclude_paths == [source / "2024" / "fotos", source / "2024" / "a" / "b"]
    assert calls[1].exclude_paths == []
    assert all(c.ignore_patterns == ["~$*", "@eaDir"] for c in calls)
    logs = [e.data["message"] for e in db.scalars(select(RunEvent).where(RunEvent.type == "log"))]
    assert "«2024»: 2 subcarpetas excluidas." in logs


def test_without_exclusions_the_request_is_the_one_of_1_3_0(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[ScanRequest] = []

    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        calls.append(request)
        return _outcome(request, excluded_cached=0)  # doc_organize 1.3.0 siempre lo da

    monkeypatch.setattr(library, "run_scan", fake)

    result = scan_op.run(ctx, ScanParams(), project).stored()

    assert all(c.exclude_paths == [] and c.ignore_patterns == [] for c in calls)
    assert "excluded_cached" not in result


def test_every_segment_uses_the_copy_made_when_enqueued(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cambiar las exclusiones con el escaneo en marcha no afecta a sus tramos: no las releen de la BD."""
    calls: list[ScanRequest] = []
    outcomes = iter(
        [
            ScanOutcome(recycled=True, summary={"converted": 3, "remaining": 2, "excluded_cached": 4}),
            ScanOutcome(summary={"converted": 2, "excluded_cached": 4}),
            ScanOutcome(summary={"converted": 1, "excluded_cached": 1}),
        ]
    )

    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        calls.append(request)
        return next(outcomes)

    monkeypatch.setattr(library, "run_scan", fake)
    params = ScanParams(exclusions={"2024": ["fotos"]}, ignore_patterns=["~$*"])

    with pytest.raises(JobRecycle) as first:
        scan_op.run(ctx, params, project)
    _save_segment(db, ctx.run_id, first.value.result.stored())
    db.execute(
        update(ScannedFolder)
        .where(ScannedFolder.project_id == project.id, ScannedFolder.subpath == "2024")
        .values(excluded_subpaths=["otra"])
    )
    db.execute(update(Location).where(Location.id == project.source_location_id).values(ignore_patterns=["*.pdf"]))
    db.commit()
    result = scan_op.run(ctx, params, project).stored()

    assert [[p.name for p in c.exclude_paths] for c in calls] == [["fotos"], ["fotos"], []]
    assert all(c.ignore_patterns == ["~$*"] for c in calls)
    # Del descubrimiento: la carpeta retomada no se cuenta dos veces (ni se vuelve a avisar de sus exclusiones).
    assert result["excluded_cached"] == 5
    logs = [e.data["message"] for e in db.scalars(select(RunEvent).where(RunEvent.type == "log"))]
    assert logs.count("«2024»: 1 subcarpeta excluida.") == 1


@pytest.mark.posix_paths
def test_force_preview_counts_what_exclusions_and_patterns_will_delete(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = Path(project.source_location.container_path).resolve()
    (source / "2024" / "fotos").mkdir()
    for name in ("fotos/a.jpg", "~$borrador.docx", "notas.txt"):
        (source / "2024" / name).write_text("x", encoding="utf-8")
    cached = {
        "2024": [
            str(source / "2024" / "fotos" / "a.jpg"),  # bajo una exclusión
            str(source / "2024" / "~$borrador.docx"),  # encaja con un patrón
            str(source / "2024" / "notas.txt"),
            str(source / "2024" / "borrado.txt"),  # ya no existe
        ],
        "2025": [str(source / "2025" / "@EADIR" / "miniatura.jpg")],  # carpeta que encaja, sin mayúsculas
    }
    monkeypatch.setattr(library, "cached_paths", _caches(project, ctx, cached))
    monkeypatch.setattr(library, "conversion_dir", lambda output, state, subdir: tmp_path / "nada" / subdir)
    params = ScanParams(force=True, dry_run=True, exclusions={"2024": ["fotos"]}, ignore_patterns=["~$*", "@eaDir"])

    result = scan_op.run(ctx, params, project).stored()

    # Lo excluido se cuenta aparte (también se borra); «orphaned» es solo lo que ya no existe.
    assert (result["cached"], result["excluded"], result["orphaned"]) == (5, 3, 1)


@pytest.mark.posix_paths
def test_patterns_never_apply_to_the_scanned_folder_itself(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = Path(project.source_location.container_path).resolve()
    cached = {"2024": [str(source / "2024" / "factura.txt")]}
    monkeypatch.setattr(library, "cached_paths", _caches(project, ctx, cached))
    monkeypatch.setattr(library, "conversion_dir", lambda output, state, subdir: tmp_path / "nada" / subdir)

    result = scan_op.run(ctx, ScanParams(force=True, dry_run=True, ignore_patterns=["2024"]), project).stored()

    assert result["excluded"] == 0


# --- web 3.19.0: extensión en la salida, colisiones y conversiones a medias ------------------------------------------


def _planned(calls: list[ScanRequest]) -> Callable[..., ScanOutcome]:
    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        calls.append(request)
        assert request.on_planned is not None
        request.on_planned()
        return _outcome(request)

    return fake


def test_the_extension_setting_applies_to_new_folders_and_when_forcing(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una carpeta ya convertida sigue con el nombre que tienen sus salidas hasta «Forzar reconversión»."""
    calls: list[ScanRequest] = []
    state = ctx.settings.data_dir / "projects" / str(project.id)
    old, new = folder_state(state, "2024"), folder_state(state, "2025")
    monkeypatch.setattr(library, "run_scan", _planned(calls))
    monkeypatch.setattr(library, "cached_paths", lambda _, folder: ["x"] if folder == old else [])

    scan_op.run(ctx, ScanParams(extension_in_output=True), project)
    assert [c.extension_in_output for c in calls] == [False, True]
    assert (read_output_naming(old), read_output_naming(new)) == (False, True)

    # Con el ajuste apagado después, cada carpeta sigue igual.
    monkeypatch.setattr(library, "cached_paths", lambda *_: [])
    scan_op.run(ctx, ScanParams(), project)
    assert [c.extension_in_output for c in calls[2:]] == [False, True]

    scan_op.run(ctx, ScanParams(force=True, extension_in_output=True), project)
    assert [c.extension_in_output for c in calls[4:]] == [True, True]
    assert (read_output_naming(old), read_output_naming(new)) == (True, True)


def test_a_forced_scan_that_never_starts_keeps_the_previous_name(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si la librería para antes de borrar nada, las salidas siguen con el nombre de antes."""
    state = folder_state(ctx.settings.data_dir / "projects" / str(project.id), "2024")
    write_output_naming(state, False)

    def fail(request: ScanRequest, **_: Any) -> ScanOutcome:
        raise library.DocOrganizeOperationError("no se puede leer")

    monkeypatch.setattr(library, "run_scan", fail)
    monkeypatch.setattr(library, "cached_paths", lambda *_: [])
    with pytest.raises(JobFailed):
        scan_op.run(ctx, ScanParams(force=True, extension_in_output=True), project)
    assert read_output_naming(state) is False


def test_new_counts_are_added_up_and_only_shown_when_there_are_any(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        library, "run_scan", lambda request, **_: _outcome(request, partial=1, output_collisions=2, deleted=0)
    )

    result = scan_op.run(ctx, ScanParams(), project).stored()

    assert (result["partial"], result["output_collisions"]) == (2, 4)
    assert "deleted" not in result


def test_repairing_outputs_reaches_every_folder_but_not_a_forced_scan(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    """web 3.23.0 (G85): apagada por defecto; al forzar ya se convierte todo."""
    calls: list[ScanRequest] = []

    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        calls.append(request)
        return _outcome(request, broken_outputs=int(request.repair_outputs))

    monkeypatch.setattr(library, "run_scan", fake)
    monkeypatch.setattr(library, "cached_paths", lambda *_: [])

    plain = scan_op.run(ctx, ScanParams(), project).stored()
    repaired = scan_op.run(ctx, ScanParams(repair_outputs=True), project).stored()
    scan_op.run(ctx, ScanParams(repair_outputs=True, force=True), project)

    assert [c.repair_outputs for c in calls] == [False, False, True, True, False, False]
    assert "broken_outputs" not in plain and repaired["broken_outputs"] == 2


def test_broken_outputs_are_counted_only_in_the_first_segment(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Al retomar, la librería vuelve a contar los que quedan por rehacer: ya estaban en el primer tramo."""
    calls: list[ScanRequest] = []

    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        calls.append(request)
        return _outcome(request, broken_outputs=2)

    monkeypatch.setattr(library, "run_scan", fake)
    stored = {"folders": 2, "force": False, "broken_outputs": 5, scan_op.RESUME: {"done": ["2025"], "partial": "2024"}}
    _save_segment(db, ctx.run_id, stored)

    result = scan_op.run(ctx, ScanParams(repair_outputs=True), project).stored()

    assert [c.repair_outputs for c in calls] == [True]
    assert result["broken_outputs"] == 5


@pytest.mark.posix_paths
def test_warnings_about_broken_outputs_have_no_server_paths(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Los avisos de doc_organize 4.3.0 llevan rutas absolutas del origen y de las salidas (con espacios y comas)."""
    source = Path(project.source_location.container_path)

    class FakeScanCommand:
        async def run_streaming(self, folders: list[str], output_dir: Path, *_: Any, **__: Any) -> AsyncIterator[Any]:
            broken = f"'{folders[0]}/obra, fase 2/acta final.pdf'"
            data = {
                "warnings": [
                    f"Documentos sin cambios con la salida perdida o dañada, se convierten de nuevo: 1 ({broken}).",
                    f"La carpeta de conversiones '{output_dir}' no existe o está vacía y la caché tiene 3 documentos "
                    "convertidos: no se rehacen, por si es una unidad desmontada. Si se borró a propósito, escanea con "
                    "`force`.",
                ]
            }
            yield SimpleNamespace(event=ScanEventType.SCANNED, data=data, schema_version=1)
            yield SimpleNamespace(event=ScanEventType.COMPLETED, data={}, schema_version=1)

    monkeypatch.setitem(vars(doc_organize), "ScanCommand", FakeScanCommand)

    scan_op.run(ctx, ScanParams(folders=["2024"], repair_outputs=True), project)

    logs = [e.data["message"] for e in db.scalars(select(RunEvent).where(RunEvent.type == "log"))]
    assert any("1 ('«Origen»/2024/obra, fase 2/acta final.pdf')" in message for message in logs)
    empty = next(message for message in logs if message.startswith("La carpeta de conversiones"))
    assert "'«salidas»/Conversión/2024'" in empty and empty.endswith("usa «Forzar reconversión».")
    destination = project.destination_location
    assert destination is not None
    assert all(str(source) not in m and destination.container_path not in m for m in logs)


def test_collisions_are_not_counted_again_when_resuming(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        outcome = _outcome(request, output_collisions=1)
        outcome.failures = [
            ScanFailure(str(request.folders[0] / "acta.docx"), "misma salida", 0, False, collision=True),
            ScanFailure(str(request.folders[0] / "roto.pdf"), "dañado", 1, False),
        ]
        return outcome

    monkeypatch.setattr(library, "run_scan", fake)
    _save_segment(
        db,
        ctx.run_id,
        {
            "folders": 2,
            "force": False,
            "errors": 1,
            "output_collisions": 1,
            scan_op.RESUME: {"done": ["2025"], "partial": "2024"},
        },
    )

    result = scan_op.run(ctx, ScanParams(), project).stored()

    assert result["output_collisions"] == 1 and result["errors"] == 2


def _times(ctx: JobContext) -> list[str]:
    return (ctx.workdir / TIMES_REL).read_text(encoding="utf-8-sig").splitlines()


def test_document_times_are_saved_across_segments_and_summed_up_at_the_end(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """3.21.0: el CSV sigue de un tramo a otro y solo se registra, con su resumen, cuando el escaneo termina."""
    calls = 0

    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        nonlocal calls
        calls += 1
        outcome = _outcome(request)
        path = f"{request.folders[0].as_posix()}/doc{calls}.pdf"
        outcome.timings = [ScanTiming(path, "conversion", float(calls), True)]
        if calls == 1:
            outcome.timings.append(ScanTiming(path, "ocr", 40.0, False))
            outcome.recycled = True
        return outcome

    monkeypatch.setattr(library, "run_scan", fake)

    with pytest.raises(JobRecycle) as segment:
        scan_op.run(ctx, ScanParams(), project)
    assert db.scalar(select(Artifact).where(Artifact.run_id == ctx.run_id)) is None
    db.execute(update(Run).where(Run.id == ctx.run_id).values(result=segment.value.result.stored()))
    db.commit()
    scan_op.run(ctx, ScanParams(), project)

    header, *rows = _times(ctx)
    assert header == "documento;pasada;segundos;convertido"
    assert [row.split(";")[1:] for row in rows] == [
        ["conversion", "1.00", "sí"],
        ["ocr", "40.00", "no"],
        ["conversion", "2.00", "sí"],
        ["conversion", "3.00", "sí"],
    ]
    artifact = db.scalars(select(Artifact).where(Artifact.run_id == ctx.run_id)).one()
    assert (artifact.name, artifact.rel_path) == ("tiempos_por_documento.csv", TIMES_REL)
    logs = [e.data["message"] for e in db.scalars(select(RunEvent).where(RunEvent.type == "log"))]
    assert (
        "Segundos por documento y pasada: mediana 2.0, percentil 95 40.0, percentil 99 40.0, máximo 40.0 (4 medidas)."
        in logs
    )


@pytest.mark.posix_paths
def test_document_times_have_no_server_paths_nor_formulas(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        outcome = _outcome(request)
        outcome.timings = [ScanTiming(f"{request.folders[0]}/a.pdf", "conversion", 1.0, True)]
        return outcome

    monkeypatch.setattr(library, "run_scan", fake)
    scan_op.run(ctx, ScanParams(folders=["2024"]), project)

    assert _times(ctx)[1] == "2024/a.pdf;conversion;1.00;sí"


def test_a_cancelled_scan_keeps_its_times(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(request: ScanRequest, **_: Any) -> ScanOutcome:
        outcome = _outcome(request)
        outcome.timings = [ScanTiming("=cmd.pdf", "conversion", 1.0, True)]
        outcome.cancelled = True
        return outcome

    monkeypatch.setattr(library, "run_scan", fake)
    with pytest.raises(JobCancelled):
        scan_op.run(ctx, ScanParams(), project)

    assert _times(ctx)[1] == "'=cmd.pdf;conversion;1.00;sí"
    assert db.scalars(select(Artifact).where(Artifact.run_id == ctx.run_id)).one().rel_path == TIMES_REL


def test_a_scan_without_conversions_leaves_no_times(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(library, "run_scan", lambda request, **_: _outcome(request))
    scan_op.run(ctx, ScanParams(), project)

    assert db.scalar(select(Artifact).where(Artifact.run_id == ctx.run_id)) is None
