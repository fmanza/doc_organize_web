"""Operaciones ``context_build`` y ``context_delete`` (Fase 7) en el propio proceso, con ``ContextBuilder``,
``Reorganizer`` y ``SiteGenerator`` reales de doc_organize 0.14.0 (sin Docling) y documentos sintéticos: conversiones
falsas (``.md`` + ``.json`` con ``title``/``chunks``) en ``Conversión/``, proyección en la BD con rutas relativas,
avisos sin rutas del contenedor, colisiones (G30), enlaces (G27) y borrado con vista previa."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from doc_organize import CacheEntry, ConversionStatus, DocumentStatus
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.models import AuditEntry, ContextDocument, Location, Project, ProjectContext, Run, RunEvent
from app.db.session import get_engine
from app.domain.documents.outputs import output_paths
from app.domain.projects.service import state_dir
from app.domain.runs.operations import RUN_PARAMS
from app.domain.scan.state import CONVERSION_DIR, folder_cache
from app.integrations.doc_organize.context.requests import CANCEL_POLL_SECONDS
from app.jobs import queue
from app.jobs.context import JobCancelled, JobContext, JobFailed
from app.jobs.operations import context as operation
from tests.api.test_context import TEMPLATE
from tests.api.test_documents import write_cache
from tests.conftest import project_payload

#: Documentos sintéticos: (carpeta, ruta, título, texto).
FILES = [
    ("2024", "factura.txt", "Factura de enero", "facturas de enero: importe e iva de las facturas"),
    ("2024", "obras/informe.txt", "Informe de obra", "informes técnicos de la obra y otros informes"),
    ("2025", "factura.txt", "Factura de febrero", "facturas de febrero y sus facturas"),
    ("2025", "receta.txt", "Receta", "harina huevos azúcar"),
]


def _entry(path: Path) -> CacheEntry:
    return CacheEntry(
        file_path=str(path),
        sha256_hash="0" * 64,
        timestamp=time.time(),
        status=DocumentStatus.NEW,
        conversion_status=ConversionStatus.SUCCESS,
    )


@pytest.fixture
def project(user_client: TestClient, project_locations: dict[str, Location], migrated: Settings) -> Project:
    source = migrated.locations_root / "origen"
    (source / "2024" / "factura.txt").unlink()
    for folder, relative, _, text in FILES:
        original = source / folder / relative
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_text(text, encoding="utf-8")
    response = user_client.post(
        "/api/v1/projects", json=project_payload(project_locations, source_subpaths=["2024", "2025"])
    )
    assert response.status_code == 201, response.text
    with sessionmaker(bind=get_engine(), expire_on_commit=False)() as db:
        loaded = db.get(Project, response.json()["id"])
        assert loaded is not None
        _ = (loaded.source_location, loaded.destination_location)
        db.expunge(loaded)
    conversion = migrated.locations_root / "salidas" / "Proyecto A" / CONVERSION_DIR
    for folder, relative, title, text in FILES:
        paths = output_paths(folder, relative, include_extension=False)
        (conversion / paths.markdown).parent.mkdir(parents=True, exist_ok=True)
        (conversion / paths.markdown).write_text(f"# {title}\n\n{text}\n", encoding="utf-8")
        (conversion / paths.json).write_text(json.dumps({"title": title, "chunks": [{"text": text}]}), encoding="utf-8")
    state = state_dir(migrated, loaded.id)
    resolved = source.resolve()
    for folder in ("2024", "2025"):
        write_cache(folder_cache(state, folder), [_entry(resolved / f / r) for f, r, _, _ in FILES if f == folder])
    return loaded


@pytest.fixture
def run(user_client: TestClient, project: Project, db: Session, migrated: Settings, tmp_path: Path) -> Iterator[Any]:
    """Encola ``body`` por la API (que fija carpeta y plantilla), lo reclama y devuelve ``(ctx, params)``."""
    contexts: list[JobContext] = []

    def _run(body: dict[str, Any]) -> tuple[JobContext, Any]:
        response = user_client.post(f"/api/v1/projects/{project.id}/runs", json=body)
        assert response.status_code == 202, response.text
        run_id = response.json()["id"]
        assert queue.claim_next(db, "worker-test", ("cpu",)) == run_id
        stored = db.get(Run, run_id)
        assert stored is not None
        db.refresh(stored)
        ctx = JobContext(
            run_id=run_id,
            settings=migrated,
            session_factory=sessionmaker(bind=get_engine(), expire_on_commit=False),
            workdir=tmp_path / run_id,
            created_by=project.created_by,
        )
        contexts.append(ctx)
        return ctx, RUN_PARAMS.validate_python(stored.params)

    yield _run
    for ctx in contexts:
        ctx.stop_cancel_watch()


def _finish(db: Session, ctx: JobContext) -> None:
    db.execute(update(Run).where(Run.id == ctx.run_id).values(status="succeeded"))
    db.commit()


def _logs(db: Session, run_id: str) -> list[str]:
    events = db.scalars(select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.type == "log"))
    return [str(e.data["message"]) for e in events]


DOMAINS = {"operation": "context_build", "catalog": "domains", "domains": ["facturas", "informes"], "build_site": False}


@pytest.mark.posix_paths
def test_build_classifies_copies_and_projects(run: Any, project: Project, db: Session, migrated: Settings) -> None:
    ctx, params = run(DOMAINS)

    result = operation.run_build(ctx, params, project).stored()

    output = migrated.locations_root / "salidas" / "Proyecto A"
    assert result["output_folder_name"] == "organizado"
    assert result["documents"] + result["unclassified"] == 4 and result["failed"] == 0
    assert (output / "context.json").is_file() and (output / "organizado").is_dir()
    stored = db.get(ProjectContext, project.id)
    assert stored is not None and stored.catalog_kind == "domains" and stored.built_by_run_id == ctx.run_id
    assert {d["slug"] for d in stored.domains} >= {"facturas"}
    docs = list(db.scalars(select(ContextDocument).where(ContextDocument.project_id == project.id)))
    assert {(d.folder, d.path) for d in docs} == {(f, r) for f, r, _, _ in FILES}
    facturas = [d for d in docs if d.domain_slug == "facturas"]
    assert facturas and all(d.organized_path and d.organized_path.startswith("organizado/facturas/") for d in facturas)
    for doc in facturas:
        assert (output / str(doc.organized_path)).is_file()
    # Nada del contenedor en la proyección, el resultado ni los avisos.
    container = str(migrated.locations_root)
    dumped = json.dumps(result) + json.dumps([d.path for d in docs]) + json.dumps(_logs(db, ctx.run_id))
    assert container not in dumped
    assert db.scalar(select(AuditEntry.action).where(AuditEntry.action == "project.context_build"))


def test_build_stores_the_traceability(run: Any, project: Project, db: Session) -> None:
    """web 1.5.0 (doc_organize 1.5.0): versión de la librería, sin modelos de IA, y cómo clasificaron las reglas."""
    import doc_organize

    ctx, params = run(DOMAINS)

    operation.run_build(ctx, params, project)

    stored = db.get(ProjectContext, project.id)
    assert stored is not None and stored.built_with_version == doc_organize.__version__
    assert stored.ai_classification_model is None and stored.ai_enrichment_model is None
    docs = list(db.scalars(select(ContextDocument).where(ContextDocument.project_id == project.id)))
    classified = [d for d in docs if d.domain_slug is not None]
    assert classified and all(d.rules_domain == d.domain_slug and d.rules_confidence for d in classified)
    assert all(d.ai_domain is None and d.ai_filled == [] for d in docs)
    assert all(isinstance(d.keywords, list) for d in docs)


def test_two_builds_leave_their_history_and_its_excel(
    run: Any, project: Project, db: Session, migrated: Settings, user_client: TestClient
) -> None:
    """web 1.5.0 (doc_organize 1.5.0): cada construcción deja una línea en el historial; la API la lee y el Excel
    tiene sus dos hojas. Cambiar el catálogo cambia documentos de sitio."""
    from openpyxl import load_workbook

    from app.domain.runs.operations import ExportXlsxParams
    from app.jobs.operations import export

    ctx, params = run(DOMAINS)
    operation.run_build(ctx, params, project)
    _finish(db, ctx)
    ctx, params = run(DOMAINS | {"domains": ["informes"]})
    operation.run_build(ctx, params, project)
    _finish(db, ctx)

    body = user_client.get(f"/api/v1/projects/{project.id}/context/history").json()

    assert body["total"] == 2 and body["error"] is None
    newest, first = body["items"]
    assert first["changes_total"] == 4 and {c["change"] for c in first["changes"]} == {"added"}
    assert newest["changes_total"] >= 1 and newest["previous_built_at"] == first["built_at"]
    ctx, _ = run({"operation": "export_xlsx", "kind": "context_history"})
    result = export.run_xlsx(ctx, ExportXlsxParams(kind="context_history"), project).stored()
    (artifact,) = ctx.workdir.glob("export/*-historial-contexto.xlsx")
    assert result["rows"] > 0
    assert load_workbook(artifact, read_only=True).sheetnames == ["Construcciones", "Cambios"]


def test_rebuild_replaces_the_projection_and_keeps_the_folder(run: Any, project: Project, db: Session) -> None:
    ctx, params = run(DOMAINS | {"output_folder_name": "por-temas"})
    operation.run_build(ctx, params, project)
    _finish(db, ctx)
    first = db.scalar(select(ProjectContext.output_folder_name).where(ProjectContext.project_id == project.id))

    ctx, params = run({"operation": "context_build", "build_site": False})
    result = operation.run_build(ctx, params, project).stored()

    assert first == "por-temas" and result["output_folder_name"] == "por-temas"
    count = db.scalar(
        select(ContextDocument.seq).where(ContextDocument.project_id == project.id).order_by(ContextDocument.seq.desc())
    )
    assert count == 3


def test_build_with_a_template_uses_two_axes(
    run: Any, project: Project, db: Session, user_client: TestClient, admin: Any
) -> None:
    from tests.conftest import ADMIN_PASSWORD, login_as

    admin_client = login_as(user_client, admin.username, ADMIN_PASSWORD)
    assert admin_client.put("/api/v1/taxonomy-templates/obras", json={"markdown": TEMPLATE}).status_code == 201
    ctx, params = run(
        {"operation": "context_build", "catalog": "template", "template_name": "obras", "build_site": False}
    )

    operation.run_build(ctx, params, project)

    stored = db.get(ProjectContext, project.id)
    assert stored is not None and stored.taxonomy_template_name == "obras"
    docs = list(db.scalars(select(ContextDocument).where(ContextDocument.domain_slug.is_not(None))))
    assert docs and all(d.material_type for d in docs)


def test_build_keeps_both_copies_of_repeated_names(run: Any, project: Project, db: Session, migrated: Settings) -> None:
    """G30, resuelto en 0.14.0 (L-8d): ``2024/factura.txt`` y ``2025/factura.txt`` ya no comparten carpeta."""
    ctx, params = run(DOMAINS)

    operation.run_build(ctx, params, project)

    output = migrated.locations_root / "salidas" / "Proyecto A"
    docs = list(db.scalars(select(ContextDocument).where(ContextDocument.path == "factura.txt")))
    copies = {str(d.organized_path) for d in docs}
    assert len(docs) == 2 and len(copies) == 2
    assert all((output / copy).is_file() for copy in copies)


def test_build_skips_originals_that_are_gone(run: Any, project: Project, db: Session, migrated: Settings) -> None:
    (migrated.locations_root / "origen" / "2025" / "receta.txt").unlink()
    ctx, params = run(DOMAINS)

    result = operation.run_build(ctx, params, project).stored()

    assert result["missing_originals"] == 1
    assert ("2025", "receta.txt") not in {(d.folder, d.path) for d in db.scalars(select(ContextDocument))}


def test_build_needs_a_writable_destination(run: Any, project: Project, db: Session) -> None:
    ctx, params = run(DOMAINS)
    project.destination_location.access = "ro"
    with pytest.raises(JobFailed) as failed:
        operation.run_build(ctx, params, project)
    assert failed.value.code == "location_read_only"


def test_build_with_the_site(run: Any, project: Project, db: Session, migrated: Settings) -> None:
    ctx, params = run(DOMAINS | {"build_site": True})

    result = operation.run_build(ctx, params, project).stored()

    output = migrated.locations_root / "salidas" / "Proyecto A"
    assert result["site_built"] is True, _logs(db, ctx.run_id)
    assert (output / "site" / "index.html").is_file() and (output / "zensical.toml").is_file()
    stored = db.get(ProjectContext, project.id)
    assert stored is not None and stored.site_built


def test_a_failed_site_logs_the_cause_not_the_head_of_the_traceback(
    run: Any, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La causa de Zensical va al final de su salida: el aviso muestra ``SiteBuildError.cause`` entera, no el principio
    del traceback recortado a 500 caracteres."""
    from doc_organize import SiteBuildError, SiteGenerator

    cause = "RuntimeError: Search field 'text' at 'x/' exceeds the search index limit"

    async def failing_build(self: Any, *args: Any, **kwargs: Any) -> None:
        raise SiteBuildError("Traceback (most recent call last):\n" + "  File x\n" * 200 + cause, cause=cause)

    monkeypatch.setattr(SiteGenerator, "build_site", failing_build)
    ctx, params = run(DOMAINS | {"build_site": True})

    result = operation.run_build(ctx, params, project).stored()

    assert result["site_built"] is False
    assert f"El sitio no se pudo construir: {cause}" in _logs(db, ctx.run_id)


def test_a_page_that_cannot_be_redacted_only_loses_the_site(
    run: Any, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """doc_organize 3.5.3 para la generación si no puede redactar una página: el contexto ya construido se guarda."""
    from doc_organize import SiteBuildError, SiteGenerator

    cause = "No se pudo reescribir 'facturas/txt/factura/factura.md' antes de publicar (PermissionError)"

    async def failing_generate(self: Any, *args: Any, **kwargs: Any) -> None:
        raise SiteBuildError(f"{cause}: el sitio no se construye.", cause=cause)

    monkeypatch.setattr(SiteGenerator, "generate", failing_generate)
    ctx, params = run(DOMAINS | {"build_site": True})

    result = operation.run_build(ctx, params, project).stored()

    assert result["site_built"] is False
    assert f"El sitio no se pudo construir: {cause}" in _logs(db, ctx.run_id)
    stored = db.get(ProjectContext, project.id)
    assert stored is not None and not stored.site_built


def test_pages_left_out_of_the_site_search_are_reported(
    run: Any, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    import dataclasses

    from doc_organize import SiteGenerator

    generate = SiteGenerator.generate

    async def generate_with_exclusions(self: Any, *args: Any, **kwargs: Any) -> Any:
        result = await generate(self, *args, **kwargs)
        return dataclasses.replace(result, search_excluded=("facturas/txt/factura/factura.md",))

    monkeypatch.setattr(SiteGenerator, "generate", generate_with_exclusions)
    ctx, params = run(DOMAINS | {"build_site": True})

    result = operation.run_build(ctx, params, project).stored()

    assert result["site_built"] is True, _logs(db, ctx.run_id)
    assert (
        "1 página(s) del sitio no aparecen en el buscador por su tamaño (se pueden navegar): "
        "«facturas/txt/factura/factura.md»"
    ) in _logs(db, ctx.run_id)


@pytest.mark.skipif(sys.platform == "win32", reason="enlaces simbólicos")
def test_linked_artifacts_are_never_copied(
    run: Any, project: Project, db: Session, migrated: Settings, tmp_path: Path
) -> None:
    """G27: un original cambiado por un enlace ni se entrega a doc_organize (cuenta como que ya no está); una carpeta
    de imágenes enlazada hace fallar solo ese documento en doc_organize 0.13.0, y el resto se copia."""
    secret = tmp_path / "secreto.txt"
    secret.write_text("facturas secretas", encoding="utf-8")
    original = migrated.locations_root / "origen" / "2025" / "factura.txt"
    original.unlink()
    os.symlink(secret, original)
    images = (
        migrated.locations_root
        / "salidas"
        / "Proyecto A"
        / CONVERSION_DIR
        / output_paths("2024", "factura.txt", include_extension=False).images
    )
    images.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "secreta.png").write_bytes(b"secreto")
    os.symlink(tmp_path / "img", images)
    ctx, params = run(DOMAINS)

    result = operation.run_build(ctx, params, project).stored()

    assert result["missing_originals"] == 1
    assert result["failed"] == 1 and result["failed_paths"] == ["2024/factura.txt"]
    organized = migrated.locations_root / "salidas" / "Proyecto A" / "organizado"
    assert all(c.read_bytes() not in (b"secreto", b"facturas secretas") for c in organized.rglob("*") if c.is_file())
    failed = db.scalars(select(ContextDocument).where(ContextDocument.failed.is_(True))).one()
    assert failed.organized_path is None
    assert str(tmp_path) not in json.dumps(_logs(db, ctx.run_id))


def test_incomplete_conversions_are_left_out(run: Any, project: Project, migrated: Settings) -> None:
    """Un ``.md`` que falta no tumba la construcción: ese documento no entra (Reorganizer valida todos antes)."""
    conversion = migrated.locations_root / "salidas" / "Proyecto A" / CONVERSION_DIR
    (conversion / output_paths("2024", "obras/informe.txt", include_extension=False).markdown).unlink()
    ctx, params = run(DOMAINS)

    result = operation.run_build(ctx, params, project).stored()

    assert result["missing_originals"] == 1 and result["documents"] + result["unclassified"] == 3


@pytest.mark.parametrize("folder", ["..", "/data", "Conversión"])
def test_an_invalid_folder_in_context_json_touches_nothing(
    run: Any, project: Project, db: Session, migrated: Settings, folder: str
) -> None:
    """G32 (resuelto en 0.14.0, L-8f): ``context.json`` se puede cambiar desde el recurso de red. doc_organize rechaza
    la carpeta al leerlo y la reconstrucción usa la del proyecto, sin tocar nada fuera de ella."""
    ctx, params = run(DOMAINS)
    operation.run_build(ctx, params, project)
    _finish(db, ctx)
    output = migrated.locations_root / "salidas" / "Proyecto A"
    data = json.loads((output / "context.json").read_text(encoding="utf-8"))
    (output / "context.json").write_text(json.dumps(data | {"output_folder_name": folder}), encoding="utf-8")
    ctx, params = run(DOMAINS)

    result = operation.run_build(ctx, params, project).stored()

    assert result["output_folder_name"] == "organizado"
    assert json.loads((output / "context.json").read_text(encoding="utf-8"))["output_folder_name"] == "organizado"
    assert (output / CONVERSION_DIR).is_dir() and (migrated.locations_root / "origen").is_dir()


@pytest.mark.skipif(sys.platform == "win32", reason="enlaces simbólicos")
def test_linked_temporaries_do_not_redirect_writes(
    run: Any, project: Project, migrated: Settings, tmp_path: Path
) -> None:
    """G31 (resuelto en 0.14.0, L-8e): un enlace con el nombre de un temporal antiguo no desvía las escrituras."""
    victim = tmp_path / "config.db"
    victim.write_text("no tocar", encoding="utf-8")
    output = migrated.locations_root / "salidas" / "Proyecto A"
    for name in ("context.tmp", "zensical.toml.tmp"):
        os.symlink(victim, output / name)
    ctx, params = run(DOMAINS)

    operation.run_build(ctx, params, project)

    assert victim.read_text(encoding="utf-8") == "no tocar"


def test_cancel_during_classification_saves_nothing(
    run: Any, project: Project, db: Session, migrated: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx, params = run(DOMAINS)
    calls = iter([False])  # la primera comprobación (antes de reunir documentos) pasa; luego, cancelado
    monkeypatch.setattr(JobContext, "cancelled", property(lambda self: next(calls, True)))

    with pytest.raises(JobCancelled):
        operation.run_build(ctx, params, project)

    assert not (migrated.locations_root / "salidas" / "Proyecto A" / "context.json").exists()
    assert db.get(ProjectContext, project.id) is None


def _tree(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def _change(output: Path) -> None:
    """Todas las conversiones cambian de texto (y de tamaño), como tras un escaneo con los originales cambiados."""
    for markdown in (output / CONVERSION_DIR).rglob("*.md"):
        markdown.write_text(markdown.read_text(encoding="utf-8") + "\nPárrafo nuevo.\n", encoding="utf-8")


def test_cancel_during_the_copy_keeps_the_published_context(
    run: Any, project: Project, db: Session, migrated: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Se cancela tras copiar el primer documento: ni contexto nuevo ni cambios en el sitio; cada copia está entera, la
    nueva o la anterior, y la construcción siguiente deja todo al día."""
    output = migrated.locations_root / "salidas" / "Proyecto A"
    ctx, params = run(DOMAINS | {"build_site": True})
    operation.run_build(ctx, params, project)
    _finish(db, ctx)
    first_run = ctx.run_id
    records = output / "historial_contexto"
    saved = {name: (output / name).read_bytes() for name in ("context.json", "unclassified.json")}
    site, domains, history, before = (
        _tree(output / "site"),
        _tree(output / "domains"),
        {p.name: p.read_bytes() for p in records.iterdir()},
        _tree(output / "organizado"),
    )
    assert history
    _change(output)

    cancelled = threading.Event()
    progress = JobContext.progress

    def cancel_after_the_first(self: JobContext, phase: str, processed: int, *args: Any) -> None:
        progress(self, phase, processed, *args)
        if phase == "context_reorganize" and processed == 1:
            cancelled.set()
            time.sleep(CANCEL_POLL_SECONDS * 4)  # que lo vea el hilo que avisa a doc_organize

    with monkeypatch.context() as patch:
        patch.setattr(JobContext, "progress", cancel_after_the_first)
        patch.setattr(JobContext, "cancelled", property(lambda self: cancelled.is_set()))
        ctx, params = run(DOMAINS | {"build_site": True})
        with pytest.raises(JobCancelled):
            operation.run_build(ctx, params, project)
    _finish(db, ctx)

    assert {name: (output / name).read_bytes() for name in saved} == saved
    assert _tree(output / "site") == site and _tree(output / "domains") == domains
    assert {p.name: p.read_bytes() for p in records.iterdir()} == history
    db.expire_all()
    stored = db.get(ProjectContext, project.id)
    assert stored is not None and stored.built_by_run_id == first_run
    halfway = _tree(output / "organizado")
    assert halfway.keys() == before.keys()
    changed = [path for path in halfway if halfway[path] != before[path]]
    assert len(changed) == 1 and "Párrafo nuevo" in halfway[changed[0]].decode("utf-8")

    ctx, params = run(DOMAINS | {"build_site": True})
    operation.run_build(ctx, params, project)

    copies = [text for path, text in _tree(output / "organizado").items() if path in before and path.endswith(".md")]
    assert sum("Párrafo nuevo" in text.decode("utf-8") for text in copies) >= 2


def test_the_copy_can_be_interrupted_but_not_the_saving(
    run: Any, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from doc_organize import ContextBuilder, ContextRegistry, Reorganizer

    seen: dict[str, bool] = {}

    def spy(owner: Any, name: str) -> None:
        original = getattr(owner, name)

        async def wrapped(*args: Any, **kwargs: Any) -> Any:
            db.expire_all()
            stored = db.get(Run, ctx.run_id)
            assert stored is not None
            seen[name] = stored.uninterruptible
            db.rollback()
            return await original(*args, **kwargs)

        monkeypatch.setattr(owner, name, wrapped)

    spy(Reorganizer, "reorganize")
    spy(ContextRegistry, "save_context")
    spy(ContextBuilder, "save")  # incluye la línea del historial (4.3.0, G87)
    ctx, params = run(DOMAINS)

    operation.run_build(ctx, params, project)

    assert seen == {"reorganize": False, "save": True, "save_context": True}
    assert list(seen) == ["reorganize", "save", "save_context"]


def test_a_failed_copy_keeps_the_context_and_its_history(
    run: Any, project: Project, db: Session, migrated: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from doc_organize import Reorganizer

    output = migrated.locations_root / "salidas" / "Proyecto A"
    ctx, params = run(DOMAINS)
    operation.run_build(ctx, params, project)
    _finish(db, ctx)
    before = (output / "context.json").read_bytes(), _tree(output / "historial_contexto")

    async def fail(*_: Any, **__: Any) -> None:
        raise OSError("disco lleno")

    monkeypatch.setattr(Reorganizer, "reorganize", fail)
    ctx, params = run(DOMAINS)
    with pytest.raises(JobFailed):
        operation.run_build(ctx, params, project)

    assert ((output / "context.json").read_bytes(), _tree(output / "historial_contexto")) == before


def test_rebuilding_adds_one_history_line_and_keeps_the_creation_date(
    run: Any, project: Project, db: Session, migrated: Settings
) -> None:
    output = migrated.locations_root / "salidas" / "Proyecto A"
    contexts: list[dict[str, Any]] = []
    for _ in range(2):
        ctx, params = run(DOMAINS)
        operation.run_build(ctx, params, project)
        _finish(db, ctx)
        contexts.append(json.loads((output / "context.json").read_text(encoding="utf-8")))

    history = (output / "historial_contexto" / "CONTEXT_HISTORY.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(history) == 2
    assert contexts[0]["created_at"] == contexts[1]["created_at"]
    assert contexts[0]["updated_at"] < contexts[1]["updated_at"]
    assert contexts[1]["reorganized"] is True


def test_rebuilding_copies_only_what_changed(run: Any, project: Project, db: Session, migrated: Settings) -> None:
    output = migrated.locations_root / "salidas" / "Proyecto A"
    ctx, params = run(DOMAINS)
    operation.run_build(ctx, params, project)
    _finish(db, ctx)

    def copies() -> dict[str, int]:
        root = output / "organizado"
        return {p.relative_to(root).as_posix(): p.stat().st_ino for p in root.rglob("*") if p.is_file()}

    before = copies()
    january = output / CONVERSION_DIR / output_paths("2024", "factura.txt", include_extension=False).markdown
    january.write_text(january.read_text(encoding="utf-8") + "\nMás facturas.\n", encoding="utf-8")

    ctx, params = run(DOMAINS)
    operation.run_build(ctx, params, project)

    after = copies()
    assert after.keys() == before.keys()
    rewritten = {Path(path).parent for path in after if after[path] != before[path]}
    assert len(rewritten) == 1  # solo la carpeta del documento que cambió


def test_delete_previews_then_removes_only_the_context(
    run: Any, project: Project, db: Session, migrated: Settings
) -> None:
    output = migrated.locations_root / "salidas" / "Proyecto A"
    ctx, params = run(DOMAINS | {"build_site": True})
    operation.run_build(ctx, params, project)
    _finish(db, ctx)

    preview_ctx, preview_params = run({"operation": "context_delete"})
    preview = operation.run_delete(preview_ctx, preview_params, project).stored()
    assert preview["output_folder_name"] == "organizado" and preview["files"] > 0
    assert (output / "context.json").is_file()
    _finish(db, preview_ctx)
    db.execute(update(Run).where(Run.id == preview_ctx.run_id).values(finished_at=Run.created_at, result=preview))
    db.commit()

    real_ctx, real_params = run(
        {
            "operation": "context_delete",
            "dry_run": False,
            "preview_run_id": preview_ctx.run_id,
            "confirm_name": "Proyecto A",
        }
    )
    operation.run_delete(real_ctx, real_params, project)

    for gone in ("context.json", "domains", "organizado", "site", "zensical.toml", ".cache"):
        assert not (output / gone).exists(), gone
    assert (output / CONVERSION_DIR).is_dir()
    assert (output / "historial_contexto" / "CONTEXT_HISTORY.jsonl").is_file()  # 1.5.0: el historial se conserva
    assert db.get(ProjectContext, project.id) is None
    assert db.scalar(select(ContextDocument.seq)) is None
    assert db.scalar(select(AuditEntry.action).where(AuditEntry.action == "project.context_delete"))


def test_delete_refuses_a_folder_other_than_the_previewed_one(
    run: Any, project: Project, db: Session, migrated: Settings
) -> None:
    """La vista previa confirmó «organizado»: si context.json pasa a decir otra carpeta, no se borra nada."""
    output = migrated.locations_root / "salidas" / "Proyecto A"
    ctx, params = run(DOMAINS)
    operation.run_build(ctx, params, project)
    _finish(db, ctx)
    preview_ctx, preview_params = run({"operation": "context_delete"})
    preview = operation.run_delete(preview_ctx, preview_params, project).stored()
    _finish(db, preview_ctx)
    db.execute(update(Run).where(Run.id == preview_ctx.run_id).values(finished_at=Run.created_at, result=preview))
    db.commit()
    (output / "otra").mkdir()
    data = json.loads((output / "context.json").read_text(encoding="utf-8"))
    (output / "context.json").write_text(json.dumps(data | {"output_folder_name": "otra"}), encoding="utf-8")
    real_ctx, real_params = run(
        {
            "operation": "context_delete",
            "dry_run": False,
            "preview_run_id": preview_ctx.run_id,
            "confirm_name": "Proyecto A",
        }
    )

    with pytest.raises(JobFailed) as failed:
        operation.run_delete(real_ctx, real_params, project)

    assert failed.value.code == "context_changed"
    assert (output / "otra").is_dir() and (output / "organizado").is_dir()


def test_a_context_left_on_disk_is_detected_and_can_be_deleted(
    run: Any, project: Project, db: Session, migrated: Settings, user_client: TestClient
) -> None:
    """2.1: una construcción interrumpida tras escribir en disco deja ``context.json`` y la carpeta reorganizada sin
    contexto guardado. La API lo detecta (``/context/leftover``), «Borrar contexto» lo borra y «Construir» lo completa."""
    output = migrated.locations_root / "salidas" / "Proyecto A"
    url = f"/api/v1/projects/{project.id}/context/leftover"
    assert user_client.get(url).json() == {"output_folder_name": None}  # sin nada en disco

    ctx, params = run(DOMAINS)
    operation.run_build(ctx, params, project)
    _finish(db, ctx)
    assert user_client.get(url).json() == {"output_folder_name": None}  # guardado: no son restos

    # La web no llegó a guardar el contexto (lo que deja un worker reiniciado a mitad de la construcción).
    for model in (ContextDocument, ProjectContext):
        db.execute(delete(model).where(model.project_id == project.id))
    db.commit()
    assert user_client.get(f"/api/v1/projects/{project.id}/context").status_code == 404
    assert user_client.get(url).json() == {"output_folder_name": "organizado"}

    preview_ctx, preview_params = run({"operation": "context_delete"})
    preview = operation.run_delete(preview_ctx, preview_params, project).stored()
    assert preview["output_folder_name"] == "organizado" and preview["files"] > 0
    _finish(db, preview_ctx)
    db.execute(update(Run).where(Run.id == preview_ctx.run_id).values(finished_at=Run.created_at, result=preview))
    db.commit()
    real_ctx, real_params = run(
        {
            "operation": "context_delete",
            "dry_run": False,
            "preview_run_id": preview_ctx.run_id,
            "confirm_name": "Proyecto A",
        }
    )
    operation.run_delete(real_ctx, real_params, project)

    assert not (output / "organizado").exists() and not (output / "context.json").exists()
    assert user_client.get(url).json() == {"output_folder_name": None}
