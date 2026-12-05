"""Operaciones ``export_zip``, ``export_xlsx`` y ``search_index`` (Fase 5) en el propio proceso, con
``doc_organize.export`` real (no carga Docling): contenido del ZIP y de los Excel sin rutas del contenedor, vista previa
igual al ZIP, cuota, cancelación sin fichero parcial e índice de búsqueda al día."""

from __future__ import annotations

import json
import unicodedata
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.models import Artifact, Location, Project, User
from app.db.session import get_engine
from app.domain.passages.query import search_passages
from app.domain.projects.service import state_dir
from app.domain.runs.operations import ExportXlsxParams, ExportZipParams, SearchIndexParams
from app.domain.scan.state import CONVERSION_DIR, folder_cache
from app.integrations import doc_organize as library
from app.jobs import queue
from app.jobs.context import JobCancelled, JobContext, JobFailed
from app.jobs.operations import export, search_index
from tests.api.test_documents import entry, write_cache
from tests.conftest import add_member, project_payload

EXPORT_ZIP = Path("export") / "Proyecto_A.zip"


@pytest.fixture
def project(user_client: TestClient, project_locations: dict[str, Location], migrated: Settings) -> Project:
    response = user_client.post(
        "/api/v1/projects", json=project_payload(project_locations, source_subpaths=["2024", "2025"])
    )
    assert response.status_code == 201, response.text
    with sessionmaker(bind=get_engine(), expire_on_commit=False)() as db:
        loaded = db.get(Project, response.json()["id"])
        assert loaded is not None
        _ = (loaded.source_location, loaded.destination_location)
        db.expunge(loaded)
    source = Path(loaded.source_location.container_path)
    state = state_dir(migrated, loaded.id)
    write_cache(
        folder_cache(state, "2024"),
        [
            entry(source / "2024" / "factura.txt"),
            entry(source / "2024" / "roto.pdf", status="error", error=f"Fallo en {source}/2024/roto.pdf"),
        ],
    )
    write_cache(folder_cache(state, "2025"), [entry(source / "2025" / "acta.txt")])
    conversion = Path(loaded.destination_location.container_path) / "Proyecto A" / CONVERSION_DIR
    (conversion / "2024").mkdir(parents=True)
    (conversion / "2025").mkdir()
    (conversion / "2024" / "factura.md").write_text("# Factura\n\nImporte de la luz.", encoding="utf-8")
    (conversion / "2025" / "acta.md").write_text("# Acta\n\nSin luz.", encoding="utf-8")
    return loaded


@pytest.fixture
def ctx(
    user_client: TestClient, project: Project, db: Session, migrated: Settings, tmp_path: Path
) -> Iterator[JobContext]:
    response = user_client.post(f"/api/v1/projects/{project.id}/runs", json={"operation": "export_zip"})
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


def _no_container_paths(text: str, settings: Settings) -> None:
    assert str(settings.locations_root) not in text and str(settings.data_dir) not in text


@pytest.mark.posix_paths
def test_zip_has_outputs_and_snapshot_without_container_paths(
    ctx: JobContext, project: Project, db: Session, migrated: Settings
) -> None:
    preview = export.run_zip(ctx, ExportZipParams(dry_run=True), project).stored()
    result = export.run_zip(ctx, ExportZipParams(), project).stored()

    assert (preview["file_count"], preview["total_size_bytes"]) == (result["file_count"], result["total_size_bytes"])
    artifact = db.scalars(select(Artifact).where(Artifact.run_id == ctx.run_id)).one()
    assert artifact.name == "Proyecto_A.zip"
    with zipfile.ZipFile(ctx.workdir / artifact.rel_path) as archive:
        names = archive.namelist()
        snapshot = archive.read("cache_export.json").decode("utf-8")
    assert names == ["Conversión/2024/factura.md", "Conversión/2025/acta.md", "cache_export.json"]
    paths = [e["file_path"] for e in json.loads(snapshot)["entries"]]
    assert paths == ["2024/factura.txt", "2024/roto.pdf", "2025/acta.txt"]
    assert "«Origen»/2024/roto.pdf" in snapshot
    _no_container_paths(snapshot, migrated)


@pytest.mark.parametrize(
    ("capture_owner", "exporter", "expected"),
    [(True, "owner", "ana"), (True, "viewer", None), (True, "editor", None), (False, "owner", None)],
)
def test_zip_snapshot_carries_the_file_owner_only_for_project_owners(
    ctx: JobContext,
    project: Project,
    user_client: TestClient,
    make_user: Callable[..., User],
    migrated: Settings,
    capture_owner: bool,
    exporter: str,
    expected: str | None,
) -> None:
    """El propietario de cada fichero es un dato personal (3.7.1): ``cache_export.json`` y, desde doc_organize 2.15.0,
    el Excel de la caché solo lo llevan si el proyecto lo guarda y quien lanzó la exportación es owner del proyecto,
    como en la lista de documentos."""
    with ctx.session_factory() as session:
        stored = session.get(Project, project.id)
        assert stored is not None
        stored.capture_owner = capture_owner
        session.commit()
    project.capture_owner = capture_owner
    source = Path(project.source_location.container_path)
    owned = entry(source / "2025" / "acta.txt").model_copy(update={"owner_name": "ana"})
    write_cache(folder_cache(state_dir(migrated, project.id), "2025"), [owned])
    if exporter != "owner":
        add_member(user_client, project.id, make_user, f"miembro-{exporter}", exporter)
        with ctx.session_factory() as session:
            member = session.scalars(select(User).where(User.username == f"miembro-{exporter}")).one()
        ctx = replace(ctx, created_by=member.id)

    export.run_zip(ctx, ExportZipParams(), project)

    with zipfile.ZipFile(ctx.workdir / EXPORT_ZIP) as archive:
        entries = json.loads(archive.read("cache_export.json"))["entries"]
    assert [e["owner_name"] for e in entries if e["file_path"].endswith("acta.txt")] == [expected]

    export.run_xlsx(ctx, ExportXlsxParams(kind="cache"), project)

    sheet = load_workbook(ctx.workdir / "export" / "Proyecto_A-cache.xlsx", read_only=True).worksheets[0]
    rows = list(sheet.iter_rows(values_only=True))
    owner = rows[0].index("Propietario")
    assert [row[owner] for row in rows[1:] if str(row[2]).endswith("acta.txt")] == [expected]


def test_zip_preview_writes_nothing(ctx: JobContext, project: Project, db: Session) -> None:
    result = export.run_zip(ctx, ExportZipParams(dry_run=True), project).stored()

    assert result["file_count"] == 3
    assert db.scalars(select(Artifact).where(Artifact.run_id == ctx.run_id)).first() is None
    assert not (ctx.workdir / export.EXPORT_DIR).exists()


def test_zip_larger_than_the_quota_is_refused(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx.settings = ctx.settings.model_copy(update={"user_quota_mb": 1})
    monkeypatch.setattr(library, "zip_preview", lambda request: library.ExportSize(files=1, bytes=5 * 1024 * 1024))

    with pytest.raises(JobFailed) as failed:
        export.run_zip(ctx, ExportZipParams(), project)

    assert failed.value.code == "quota_exceeded"


def test_cancelled_zip_leaves_no_partial_file(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx._cancel.set()

    with pytest.raises(JobCancelled) as cancelled:
        export.run_zip(ctx, ExportZipParams(), project)

    assert cancelled.value.result is not None and cancelled.value.result.stored()["file_count"] == 3
    # Se atiende entre la vista previa y la escritura: no se llega a crear nada.
    assert not (ctx.workdir / export.EXPORT_DIR).exists()


def test_zip_cancelled_while_writing_removes_the_partial_file(
    ctx: JobContext, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = {"n": 0}

    def cancelled_after_preview() -> bool:
        calls["n"] += 1
        return calls["n"] > 1

    monkeypatch.setattr(type(ctx), "cancelled", property(lambda self: cancelled_after_preview()))

    with pytest.raises(JobCancelled):
        export.run_zip(ctx, ExportZipParams(), project)

    assert list((ctx.workdir / export.EXPORT_DIR).iterdir()) == []


@pytest.mark.posix_paths
@pytest.mark.parametrize(("kind", "sheets"), [("cache", ["Cache"]), ("errors", ["Estado actual", "Histórico"])])
def test_xlsx_exports_without_container_paths(
    ctx: JobContext, project: Project, db: Session, migrated: Settings, kind: str, sheets: list[str]
) -> None:
    result: dict[str, Any] = export.run_xlsx(ctx, ExportXlsxParams(kind=kind), project).stored()

    artifact = db.scalars(select(Artifact).where(Artifact.run_id == ctx.run_id)).one()
    workbook = load_workbook(ctx.workdir / artifact.rel_path, read_only=True)
    assert workbook.sheetnames == sheets
    cells = " ".join(str(c) for ws in workbook.worksheets for row in ws.iter_rows(values_only=True) for c in row)
    _no_container_paths(cells, migrated)
    if kind == "cache":
        assert result["rows"] == 3 and "2024/factura.txt" in cells
    else:
        assert result["rows"] == 1 and "«Origen»/2024/roto.pdf" in cells


def _conversion_json(markdown: Path, source: str, text: str, pages: list[int]) -> None:
    payload = {"source_path": source, "title": markdown.stem, "chunks": [{"text": text, "page_numbers": pages}]}
    markdown.with_suffix(".json").write_text(json.dumps(payload), encoding="utf-8")


def test_search_index_is_incremental(ctx: JobContext, project: Project, migrated: Settings) -> None:
    """Índice de pasajes (3.9.0): solo salidas con JSON; errores de conversión de la caché y páginas del PDF original
    (2 páginas, el JSON solo ve la 1: cobertura desconocida)."""
    import pypdfium2

    conversion = Path(project.destination_location.container_path) / "Proyecto A" / CONVERSION_DIR
    source = Path(project.source_location.container_path)
    _conversion_json(conversion / "2024" / "factura.md", "factura.pdf", "Importe de la luz.", [1])
    _conversion_json(conversion / "2025" / "acta.md", "acta.txt", "Sin luz.", [])
    pdf = pypdfium2.PdfDocument.new()
    for _ in range(2):
        pdf.new_page(200, 200)
    pdf.save(source / "2024" / "factura.pdf")
    pdf.close()

    first = search_index.run(ctx, SearchIndexParams(), project).stored()
    second = search_index.run(ctx, SearchIndexParams(), project).stored()
    (conversion / "2025" / "acta.md").unlink()
    third = search_index.run(ctx, SearchIndexParams(), project).stored()

    assert (first["added"], first["indexed"], first["passages"]) == (2, 2, 2)
    assert (first["not_indexed"], first["unknown_coverage"]) == (1, 1)  # roto.pdf con error de conversión
    assert (second["added"], second["updated"], second["removed"]) == (0, 0, 0)
    assert (third["removed"], third["indexed"]) == (1, 1)
    result = search_passages(state_dir(migrated, project.id), "luz", limit=10, offset=0)
    assert result.status == "ready"
    assert result.total == 1 and result.hits[0].output == "2024/factura.md"


def test_original_in_stays_inside_the_folder(tmp_path: Path) -> None:
    folder = tmp_path / "origen"
    (folder / "sub").mkdir(parents=True)
    (folder / "sub" / "doc.pdf").write_bytes(b"%PDF")
    (tmp_path / "fuera.pdf").write_bytes(b"%PDF")
    nfd = unicodedata.normalize("NFD", "Política.pdf")
    (folder / nfd).write_bytes(b"%PDF")

    assert search_index.original_in(folder, "sub/doc.pdf") == (folder / "sub" / "doc.pdf").resolve()
    assert search_index.original_in(folder, "../fuera.pdf") is None
    assert search_index.original_in(folder, "/etc/passwd") is None
    assert search_index.original_in(folder, "sub") is None
    assert search_index.original_in(folder, "Política.pdf") is not None


@pytest.mark.posix_paths
def test_excluded_folders_still_in_the_cache_are_not_exported(ctx: JobContext, project: Project, db: Session) -> None:
    """Web 2.7 (ADR-017): una carpeta excluida que sigue en la caché (sin «forzar») no se exporta."""
    stored = db.get(Project, project.id)
    assert stored is not None
    stored.ignore_patterns = ["roto.*"]
    stored.excluded_paths = ["2025"]
    db.commit()

    result = export.run_zip(ctx, ExportZipParams(), project).stored()

    artifact = db.scalars(select(Artifact).where(Artifact.run_id == ctx.run_id)).one()
    with zipfile.ZipFile(ctx.workdir / artifact.rel_path) as archive:
        snapshot = archive.read("cache_export.json").decode("utf-8")
    assert [e["file_path"] for e in json.loads(snapshot)["entries"]] == ["2024/factura.txt"]
    assert result["file_count"] >= 1
