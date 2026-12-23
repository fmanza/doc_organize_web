"""Operaciones ``dedup_preview`` y ``dedup_apply`` (Fase 6) en el propio proceso, con ``DeduplicationManager`` real
de doc_organize (no carga Docling) y documentos sintéticos: grupos guardados con rutas relativas, Excel sin rutas del
servidor, modo «nombre parecido» y su tope, y aplicar solo lo confirmado (copiar, mover, solo informe), saltando los
grupos que cambiaron desde la vista previa."""

from __future__ import annotations

import hashlib
import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from doc_organize import CacheEntry, ConversionStatus, DocumentStatus
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.models import Artifact, AuditEntry, DuplicateGroupRow, Location, Project
from app.db.session import get_engine
from app.domain.projects.service import state_dir
from app.domain.runs.operations import DedupApplyParams, DedupChoice, DedupPreviewParams
from app.domain.scan.state import folder_cache
from app.integrations import doc_organize as library
from app.jobs import queue
from app.jobs.context import JobCancelled, JobContext, JobFailed
from app.jobs.operations import dedup
from tests import fake_litellm
from tests.api.test_documents import write_cache
from tests.conftest import project_payload
from tests.fake_litellm import FakeLiteLLM

#: Documentos sintéticos: (carpeta, nombre, contenido, segundos de antigüedad).
FILES = [
    ("2024", "factura.txt", "factura de enero", 300),
    ("2025", "factura copia.txt", "factura de enero", 100),
    ("2025", "informe_v10.txt", "informe décima versión", 200),  # la más nueva por número, no por fecha
    ("2025", "informe_v9.txt", "informe novena versión", 50),
    ("2024", "presupuesto obra.txt", "presupuesto A", 10),
    ("2025", "presupuesto obras.txt", "presupuesto B", 20),
]


def _entry(path: Path) -> CacheEntry:
    return CacheEntry(
        file_path=str(path),
        sha256_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
        timestamp=time.time(),
        status=DocumentStatus.NEW,
        conversion_status=ConversionStatus.SUCCESS,
    )


@pytest.fixture
def project(user_client: TestClient, project_locations: dict[str, Location], migrated: Settings) -> Project:
    source = migrated.locations_root / "origen"
    (source / "2024" / "factura.txt").unlink()
    now = time.time()
    for folder, name, content, age in FILES:
        path = source / folder / name
        path.write_text(content, encoding="utf-8")
        os.utime(path, (now - age, now - age))
    response = user_client.post(
        "/api/v1/projects", json=project_payload(project_locations, source_subpaths=["2024", "2025"])
    )
    assert response.status_code == 201, response.text
    with sessionmaker(bind=get_engine(), expire_on_commit=False)() as db:
        loaded = db.get(Project, response.json()["id"])
        assert loaded is not None
        _ = (loaded.source_location, loaded.destination_location)
        db.expunge(loaded)
    state = state_dir(migrated, loaded.id)
    resolved = source.resolve()
    for folder in ("2024", "2025"):
        write_cache(
            folder_cache(state, folder),
            [_entry(resolved / f / n) for f, n, _, _ in FILES if f == folder],
        )
    return loaded


@pytest.fixture
def ctx(
    user_client: TestClient, project: Project, db: Session, migrated: Settings, tmp_path: Path
) -> Iterator[JobContext]:
    response = user_client.post(f"/api/v1/projects/{project.id}/runs", json={"operation": "dedup_preview"})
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


def _groups(db: Session, run_id: str) -> list[DuplicateGroupRow]:
    return list(db.scalars(select(DuplicateGroupRow).where(DuplicateGroupRow.run_id == run_id).order_by("position")))


def _apply(
    ctx: JobContext, db: Session, mode: str, *, dry_run: bool = False, keep: dict[str, str] | None = None
) -> dict:
    groups = _groups(db, ctx.run_id)
    choices = [
        DedupChoice(
            group_id=g.group_id,
            keep=(keep or {}).get(g.reason) or next(f"{m['folder']}/{m['path']}" for m in g.members if m["canonical"]),
        )
        for g in groups
        if g.reason != "fuzzy_name_match"
    ]
    params = DedupApplyParams(groups_run_id=ctx.run_id, mode=mode, groups=choices, dry_run=dry_run)  # type: ignore[arg-type]
    return dedup.run_apply(ctx, params, ctx_project(ctx, db)).stored()


def ctx_project(ctx: JobContext, db: Session) -> Project:
    run_project = db.scalars(select(Project)).one()
    _ = (run_project.source_location, run_project.destination_location)
    db.expunge(run_project)
    return run_project


@pytest.mark.posix_paths
def test_preview_groups_exact_and_versions_across_folders(
    ctx: JobContext, project: Project, db: Session, migrated: Settings
) -> None:
    result = dedup.run_preview(ctx, DedupPreviewParams(), project).stored()

    assert (result["exact_groups"], result["version_groups"], result["fuzzy_groups"]) == (1, 1, 0)
    assert result["documents"] == 6 and result["duplicate_files"] == 2 and result["stale_cache"] == 0
    assert result["reclaimable_bytes"] == len(b"factura de enero")
    exact, version = _groups(db, ctx.run_id)
    assert exact.reason == "exact_duplicate"
    assert [(m["folder"], m["path"], m["canonical"]) for m in exact.members] == [
        ("2024", "factura.txt", True),
        ("2025", "factura copia.txt", False),
    ]
    assert version.reason == "version_conflict" and version.member_count == 2
    assert [m["path"] for m in version.members if m["canonical"]] == ["informe_v10.txt"]
    assert result["dedup_rules"] == library.dedup.DEDUP_RULES
    artifact = db.scalars(select(Artifact).where(Artifact.run_id == ctx.run_id)).one()
    book = load_workbook(ctx.workdir / artifact.rel_path, read_only=True)
    cells = " ".join(str(c) for row in book.active.iter_rows(values_only=True) for c in row)
    assert "factura copia.txt" in cells and str(migrated.locations_root) not in cells


@pytest.mark.posix_paths
def test_fuzzy_names_and_their_limit(
    ctx: JobContext, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = dedup.run_preview(ctx, DedupPreviewParams(fuzzy_threshold=80), project).stored()

    assert result["fuzzy_groups"] == 1
    fuzzy = [g for g in _groups(db, ctx.run_id) if g.reason == "fuzzy_name_match"][0]
    assert {m["path"] for m in fuzzy.members} == {"presupuesto obra.txt", "presupuesto obras.txt"}
    monkeypatch.setattr(dedup, "MAX_FUZZY_DOCUMENTS", 1)
    with pytest.raises(JobFailed) as failed:
        dedup.run_preview(ctx, DedupPreviewParams(fuzzy_threshold=80), project)
    assert failed.value.code == "fuzzy_too_large"


def _doc(path: str, modified: float) -> library.dedup.DedupDocument:
    return library.dedup.DedupDocument(path, 1, modified, hashlib.sha256(path.encode()).hexdigest())


@pytest.mark.parametrize(
    ("docs", "kept"),
    [
        ([("/o/manual_v9.pdf", 300.0), ("/o/manual_v10.pdf", 100.0)], "/o/manual_v10.pdf"),  # manda el número
        ([("/o/informe.pdf", 300.0), ("/o/informe_v2.pdf", 100.0)], "/o/informe.pdf"),  # sin número: la fecha
        ([("/o/2023/enero.pdf", 100.0), ("/o/2024/enero.pdf", 300.0)], None),
        ([("/o/2023/acta_v1.pdf", 100.0), ("/o/2024/acta_v2.pdf", 300.0)], None),
        ([("/o/foto (1).pdf", 100.0), ("/o/foto (2).pdf", 300.0)], None),
    ],
)
def test_versions_live_in_one_folder_and_keep_the_newest(docs: list[tuple[str, float]], kept: str | None) -> None:
    """3.19.1 (doc_organize 4.0.0): si esto cambia, sube ``DEDUP_RULES``."""
    groups = library.dedup.find_groups([_doc(path, modified) for path, modified in docs])

    assert [(g.reason, g.canonical) for g in groups] == ([("version_conflict", kept)] if kept else [])


@pytest.mark.posix_paths
def test_apply_keeps_what_was_confirmed_and_not_the_marked_one(
    ctx: JobContext, project: Project, db: Session, migrated: Settings
) -> None:
    """Una aplicación encolada antes de actualizar lleva los grupos de entonces: solo se mueve lo confirmado, aunque el
    grupo ya no saliera así (canónico antiguo)."""
    db.execute(update(Location).where(Location.name == "Origen").values(access="rw"))
    db.commit()
    dedup.run_preview(ctx, DedupPreviewParams(), project)
    version = next(g for g in _groups(db, ctx.run_id) if g.reason == "version_conflict")
    version.members = [{**m, "canonical": m["path"] == "informe_v9.txt"} for m in version.members]
    db.commit()
    params = DedupApplyParams(
        groups_run_id=ctx.run_id,
        mode="move",
        groups=[DedupChoice(group_id=version.group_id, keep="2025/informe_v10.txt")],
        dry_run=False,
    )

    result = dedup.run_apply(ctx, params, ctx_project(ctx, db)).stored()

    source = migrated.locations_root / "origen"
    assert result["processed"] == 1
    left = sorted(p.name for p in source.rglob("*.txt"))
    assert "informe_v10.txt" in left and "informe_v9.txt" not in left
    assert {name for _, name, _, _ in FILES} - set(left) == {"informe_v9.txt"}


def test_fuzzy_over_the_limit_only_compares_what_is_left(monkeypatch: pytest.MonkeyPatch) -> None:
    """3.19.0: con más documentos que el tope, lo exacto y las versiones se quitan antes de comparar nombres; el
    resultado es el mismo que con una sola pasada."""
    docs = [
        library.dedup.DedupDocument(f"/o/{name}", 1, float(i), sha)
        for i, (name, sha) in enumerate(
            [("a.txt", "1"), ("b.txt", "1"), ("informe_v1.txt", "2"), ("informe_v2.txt", "3")]
            + [("presupuesto obra.txt", "4"), ("presupuesto obras.txt", "5")]
        )
    ]

    def summary(groups: list[library.dedup.DedupGroup]) -> list[tuple[str, list[str]]]:
        return [(g.reason, sorted(m.path for m in g.members)) for g in groups]

    whole = library.dedup.find_groups(docs, 80)
    split = library.dedup.find_groups(docs, 80, max_fuzzy=2)

    assert summary(split) == summary(whole) and len(whole) == 3
    with pytest.raises(library.dedup.TooManyForFuzzyError) as too_many:
        library.dedup.find_groups(docs, 80, max_fuzzy=1)
    assert too_many.value.remaining == 2


def test_file_info_retries_a_network_cut_but_not_a_missing_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "a.txt"
    path.write_text("x", encoding="utf-8")
    real, calls = os.lstat, []

    def flaky(target: str) -> os.stat_result:
        calls.append(target)
        if len(calls) == 1:
            raise OSError(5, "Input/output error")
        return real(target)

    monkeypatch.setattr(library.dedup, "RETRY_BACKOFF_SECONDS", 0.0)
    monkeypatch.setattr(dedup.os, "lstat", flaky)

    info = dedup._file_info(str(path), retries=1)
    assert info is not None and info.st_size == 1 and len(calls) == 2
    assert dedup._file_info(str(tmp_path / "no.txt"), retries=3) is None and len(calls) == 3
    assert dedup._file_info(str(tmp_path), retries=0) is None  # una carpeta no es un documento


@pytest.mark.posix_paths
def test_missing_documents_are_counted_as_stale(ctx: JobContext, project: Project, migrated: Settings) -> None:
    (migrated.locations_root / "origen" / "2025" / "factura copia.txt").unlink()

    result = dedup.run_preview(ctx, DedupPreviewParams(), project).stored()

    assert result["stale_cache"] == 1 and result["exact_groups"] == 0


@pytest.mark.posix_paths
def test_dry_run_counts_without_touching_files(
    ctx: JobContext, project: Project, db: Session, migrated: Settings
) -> None:
    dedup.run_preview(ctx, DedupPreviewParams(), project)

    result = _apply(ctx, db, "copy", dry_run=True)

    assert (result["groups"], result["files"], result["skipped_changed"]) == (2, 2, 0)
    assert not (migrated.locations_root / "salidas" / "Proyecto A" / "duplicados").exists()


@pytest.mark.posix_paths
def test_copy_keeps_the_source_and_audits_each_file(
    ctx: JobContext, project: Project, db: Session, migrated: Settings
) -> None:
    dedup.run_preview(ctx, DedupPreviewParams(), project)

    result = _apply(ctx, db, "copy")

    assert (result["processed"], result["failed"], result["groups_done"]) == (2, 0, 2)
    # Relativas a la raíz del origen (G24, doc_organize 0.12.1): sin la ruta absoluta del contenedor.
    duplicates = migrated.locations_root / "salidas" / "Proyecto A" / "duplicados"
    copies = sorted(p.relative_to(duplicates).as_posix() for p in duplicates.rglob("*.txt"))
    assert copies == ["2025/factura copia.txt", "2025/informe_v9.txt"]
    assert (migrated.locations_root / "origen" / "2025" / "factura copia.txt").exists()
    audited = db.scalars(select(AuditEntry).where(AuditEntry.action == "duplicate.copy")).all()
    assert sorted(a.details["path"] for a in audited) == ["2025/factura copia.txt", "2025/informe_v9.txt"]
    assert db.scalars(select(AuditEntry).where(AuditEntry.action == "duplicate.apply")).one()
    report_dir = state_dir(migrated, project.id) / "duplicados"
    assert (report_dir / "DEDUP_REPORT.json").is_file() and (report_dir / "DEDUP_HISTORY.jsonl").is_file()


@pytest.mark.posix_paths
def test_move_keeps_the_chosen_document(ctx: JobContext, project: Project, db: Session, migrated: Settings) -> None:
    db.execute(update(Location).where(Location.name == "Origen").values(access="rw"))
    db.commit()
    dedup.run_preview(ctx, DedupPreviewParams(), project)

    result = _apply(ctx, db, "move", keep={"exact_duplicate": "2025/factura copia.txt"})

    source = migrated.locations_root / "origen"
    assert result["processed"] == 2
    assert (source / "2025" / "factura copia.txt").exists() and not (source / "2024" / "factura.txt").exists()
    assert (source / "2025" / "informe_v10.txt").exists() and not (source / "2025" / "informe_v9.txt").exists()
    duplicates = migrated.locations_root / "salidas" / "Proyecto A" / "duplicados"
    assert (duplicates / "2024" / "factura.txt").is_file() and (duplicates / "2025" / "informe_v9.txt").is_file()
    assert db.scalars(select(AuditEntry).where(AuditEntry.action == "duplicate.move")).all()


@pytest.mark.posix_paths
def test_changed_groups_are_skipped(ctx: JobContext, project: Project, db: Session, migrated: Settings) -> None:
    dedup.run_preview(ctx, DedupPreviewParams(), project)
    (migrated.locations_root / "origen" / "2025" / "factura copia.txt").write_text("otra cosa", encoding="utf-8")

    result = _apply(ctx, db, "copy")

    assert (result["skipped_changed"], result["groups_done"], result["processed"]) == (1, 1, 1)


@pytest.mark.posix_paths
def test_report_only_touches_no_file(ctx: JobContext, project: Project, db: Session, migrated: Settings) -> None:
    dedup.run_preview(ctx, DedupPreviewParams(), project)

    result = _apply(ctx, db, "report_only")

    assert result["processed"] == 2
    assert not (migrated.locations_root / "salidas" / "Proyecto A" / "duplicados").exists()
    assert not db.scalars(select(AuditEntry).where(AuditEntry.action.in_(["duplicate.copy", "duplicate.move"]))).all()


@pytest.mark.posix_paths
def test_cancel_stops_between_groups(ctx: JobContext, project: Project, db: Session) -> None:
    dedup.run_preview(ctx, DedupPreviewParams(), project)
    ctx._cancel.set()

    with pytest.raises(JobCancelled):
        _apply(ctx, db, "copy")


@pytest.mark.skipif(os.name == "nt", reason="enlaces simbólicos")
def test_a_member_replaced_by_a_link_is_never_followed(
    ctx: JobContext, project: Project, db: Session, migrated: Settings
) -> None:
    dedup.run_preview(ctx, DedupPreviewParams(), project)
    secret = migrated.data_dir / "secreto.txt"
    secret.write_text("factura de enero", encoding="utf-8")
    copy = migrated.locations_root / "origen" / "2025" / "factura copia.txt"
    copy.unlink()
    copy.symlink_to(secret)

    result = _apply(ctx, db, "copy")

    assert result["skipped_changed"] == 1
    copies = [p.name for p in (migrated.locations_root / "salidas" / "Proyecto A" / "duplicados").rglob("*")]
    assert "secreto.txt" not in copies and "factura copia.txt" not in copies


@pytest.mark.skipif(os.name == "nt", reason="enlaces simbólicos")
def test_duplicates_folder_replaced_by_a_link_is_refused(
    ctx: JobContext, project: Project, db: Session, migrated: Settings, tmp_path: Path
) -> None:
    dedup.run_preview(ctx, DedupPreviewParams(), project)
    elsewhere = tmp_path / "otra"
    elsewhere.mkdir()
    (migrated.locations_root / "salidas" / "Proyecto A" / "duplicados").symlink_to(elsewhere)

    with pytest.raises(JobFailed) as failed:
        _apply(ctx, db, "copy")

    assert failed.value.code == "folder_replaced" and list(elsewhere.iterdir()) == []


@pytest.mark.posix_paths
def test_a_new_preview_replaces_the_groups_of_older_ones(
    user_client: TestClient, ctx: JobContext, project: Project, db: Session, migrated: Settings, tmp_path: Path
) -> None:
    dedup.run_preview(ctx, DedupPreviewParams(), project)
    second = user_client.post(f"/api/v1/projects/{project.id}/runs", json={"operation": "dedup_preview"}).json()["id"]
    other = JobContext(
        run_id=second,
        settings=migrated,
        session_factory=ctx.session_factory,
        workdir=tmp_path / "run2",
        created_by=project.created_by,
    )

    dedup.run_preview(other, DedupPreviewParams(), project)

    assert _groups(db, ctx.run_id) == [] and len(_groups(db, second)) == 2


# --- por contenido (web 2.2, doc_organize 2.2) ------------------------------------------------------------------------

#: Texto de las conversiones (más de 30 palabras: doc_organize no compara documentos casi vacíos).
CONTENT = " ".join(["El presupuesto de la obra incluye materiales, mano de obra, plazos y penalizaciones."] * 4)


def _convert(migrated: Settings, project: Project, texts: dict[tuple[str, str], str]) -> dict[tuple[str, str], Path]:
    """Escribe el ``.md`` y el ``.json`` de conversión de los documentos de ``texts`` donde la web los busca."""
    from doc_organize import resolve_output_paths

    output = migrated.locations_root / "salidas" / "Proyecto A"
    state = state_dir(migrated, project.id)
    source = (migrated.locations_root / "origen").resolve()
    written = {}
    for (folder, name), text in texts.items():
        markdown, json_path = resolve_output_paths(
            str(source / folder / name), library.conversion_dir(output, state, folder), [str(source / folder)]
        )
        markdown.parent.mkdir(parents=True, exist_ok=True)
        markdown.write_text(text, encoding="utf-8")
        json_path.write_text('{"chunks": [], "title": null}', encoding="utf-8")
        written[(folder, name)] = markdown
    return written


@pytest.mark.posix_paths
def test_same_content_groups_what_the_first_pass_left_ungrouped(
    ctx: JobContext, project: Project, db: Session, migrated: Settings
) -> None:
    _convert(
        migrated,
        project,
        {("2024", "presupuesto obra.txt"): CONTENT, ("2025", "presupuesto obras.txt"): f"# {CONTENT.upper()}"},
    )

    result = dedup.run_preview(ctx, DedupPreviewParams(content=True), project).stored()

    assert (result["exact_groups"], result["version_groups"], result["content_groups"]) == (1, 1, 1)
    assert "semantic_groups" not in result  # sin IA
    assert result["content_compared"] == 2 and result["content_not_compared"] == 0
    same = [g for g in _groups(db, ctx.run_id) if g.reason == "same_content"][0]
    assert {m["path"] for m in same.members} == {"presupuesto obra.txt", "presupuesto obras.txt"}
    assert (same.similarity, same.lexical_similarity, same.contained) == (1.0, 1.0, False)


@pytest.mark.posix_paths
def test_similar_content_uses_the_dedup_model(
    ctx: JobContext, project: Project, db: Session, migrated: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    for family in library.ai.FAMILIES:
        for spec in family.fields:
            if spec.env_var:
                monkeypatch.delenv(spec.env_var, raising=False)
    monkeypatch.setenv("DOC_ORGANIZE_LITELLM_BASE_URL", "https://litellm.example.internal")
    monkeypatch.setenv("DOC_ORGANIZE_LITELLM_VIRTUAL_KEY", "sk-dedup-test")
    monkeypatch.setenv("DOC_ORGANIZE_LITELLM_MODEL_DEDUP", "bge-m3-sintetico")
    proxy = FakeLiteLLM(keys={"sk-dedup-test"}).install(monkeypatch)
    monkeypatch.setattr(fake_litellm, "embedding", lambda text, dimensions=8: [1.0] + [0.0] * (dimensions - 1))
    _convert(
        migrated,
        project,
        {
            ("2024", "presupuesto obra.txt"): CONTENT,
            ("2025", "presupuesto obras.txt"): CONTENT.replace("penalizaciones", "garantías y revisiones"),
        },
    )

    result = dedup.run_preview(ctx, DedupPreviewParams(semantic_threshold=0.9), project).stored()

    assert (result["content_groups"], result["semantic_groups"], result["semantic_threshold"]) == (0, 1, 0.9)
    assert result["embedded"] == 2
    requests = proxy.sent(path="/embeddings")
    assert requests and {(r.task, r.body["model"]) for r in requests} == {("dedup", "bge-m3-sintetico")}
    similar = [g for g in _groups(db, ctx.run_id) if g.reason == "semantic_content_match"][0]
    assert similar.similarity == pytest.approx(1.0) and similar.lexical_similarity is not None


@pytest.mark.posix_paths
def test_moving_a_content_duplicate_moves_its_conversion_too(
    ctx: JobContext, project: Project, db: Session, migrated: Settings
) -> None:
    db.execute(update(Location).where(Location.name == "Origen").values(access="rw"))
    db.commit()
    written = _convert(
        migrated, project, {("2024", "presupuesto obra.txt"): CONTENT, ("2025", "presupuesto obras.txt"): CONTENT}
    )
    dedup.run_preview(ctx, DedupPreviewParams(content=True), project)

    result = _apply(ctx, db, "move")

    assert result["failed"] == 0
    output = migrated.locations_root / "salidas" / "Proyecto A"
    conversions = library.conversion_dir(output, state_dir(migrated, project.id), "")
    moved = [path for path in written.values() if not path.exists()]
    assert len(moved) == 1  # el que se conserva sigue en su sitio
    target = output / "duplicados" / "Conversión" / moved[0].relative_to(conversions)
    assert target.is_file() and target.with_suffix(".json").is_file()


@pytest.mark.posix_paths
def test_excluded_folders_and_patterns_are_not_compared(ctx: JobContext, project: Project, db: Session) -> None:
    """Web 2.7 (ADR-017): lo excluido sigue en la caché, pero la vista previa no lo compara y lo cuenta."""
    from app.domain.runs.operations import ExclusionSnapshot

    by_folder = dedup.run_preview(
        ctx, DedupPreviewParams(exclusion=ExclusionSnapshot(paths=["2025"])), project
    ).stored()
    by_pattern = dedup.run_preview(
        ctx, DedupPreviewParams(exclusion=ExclusionSnapshot(patterns=["* copia.*"])), project
    ).stored()

    assert (by_folder["documents"], by_folder["excluded"], by_folder["exact_groups"]) == (2, 4, 0)
    assert (by_pattern["documents"], by_pattern["excluded"], by_pattern["exact_groups"]) == (5, 1, 0)


@pytest.mark.posix_paths
def test_without_a_snapshot_the_current_project_exclusion_applies(
    ctx: JobContext, project: Project, db: Session
) -> None:
    stored = db.get(Project, project.id)
    assert stored is not None
    stored.excluded_paths = ["2025"]
    db.commit()

    result = dedup.run_preview(ctx, DedupPreviewParams(), project).stored()

    assert result["excluded"] == 4 and result["exact_groups"] == 0
