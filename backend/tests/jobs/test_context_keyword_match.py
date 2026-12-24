"""Cómo buscan las reglas las palabras clave (3.20.0, doc_organize 4.1.0 ``keyword_match``): el ajuste del proyecto llega
a construir, comprobar, comparar y diseñar, y «Calidad» compara las dos formas sin guardar nada. Datos sintéticos."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import ContextDocument, Project, ProjectContext, Run, User
from app.integrations.doc_organize import agents as library_agents
from app.jobs.context import JobCancelled, JobContext, JobFailed
from app.jobs.operations import agents, quality
from app.jobs.operations import context as operation
from tests.conftest import ADMIN_PASSWORD, login_as
from tests.jobs.test_context_operation import DOMAINS, _finish
from tests.jobs.test_context_quality import _upload, _xlsx

#: «factur» solo está dentro de «factura» y «facturas»; «harina» es una palabra completa de la receta.
TEMPLATE = """---
schema: 2
title: Palabras sintéticas
axes:
  - key: domains
    name: Dominios
    organizes: folder
    entries:
      - slug: cobros
        name: Cobros
        keywords: [factur]
      - slug: harina
        name: Cocina
  - key: material_types
    name: Tipos de material
    organizes: subfolder
    entries:
      - slug: original
        name: Original
---
Plantilla sintética.
"""
BUILD = {"operation": "context_build", "catalog": "template", "template_name": "palabras", "build_site": False}
COMPARE = {"operation": "context_keyword_compare"}


@pytest.fixture(autouse=True)
def _template(user_client: TestClient, admin: User) -> None:
    client = login_as(user_client, admin.username, ADMIN_PASSWORD)
    assert client.put("/api/v1/taxonomy-templates/palabras", json={"markdown": TEMPLATE}).status_code == 201


def _words(db: Session, project: Project) -> None:
    stored = db.get(Project, project.id)
    assert stored is not None
    stored.keyword_match = project.keyword_match = "word"
    db.commit()


def _domains(db: Session, project: Project) -> dict[str, str | None]:
    db.expire_all()
    docs = db.scalars(select(ContextDocument).where(ContextDocument.project_id == project.id))
    return {str(doc.document_key): doc.domain_slug for doc in docs}


def _build(run: Any, project: Project, db: Session, body: dict[str, Any] = BUILD) -> Any:
    ctx, params = run(body)
    result = operation.run_build(ctx, params, project)
    _finish(db, ctx)
    return result


def test_the_build_uses_the_project_setting(run: Any, project: Project, db: Session) -> None:
    before = _build(run, project, db)
    inside = _domains(db, project)
    _words(db, project)
    after = _build(run, project, db)
    whole = _domains(db, project)

    assert (before.keyword_match, after.keyword_match) == ("substring", "word")
    assert inside["2024/factura.txt"] == inside["2025/factura.txt"] == "cobros"
    assert "cobros" not in whole.values()
    assert inside["2025/receta.txt"] == whole["2025/receta.txt"] == "harina"


def test_compare_says_what_changes_without_saving(
    run: Any, project: Project, db: Session, user_client: TestClient, migrated: Settings
) -> None:
    _build(run, project, db)
    context_file = migrated.locations_root / "salidas" / "Proyecto A" / "context.json"
    saved, projected = context_file.read_bytes(), _domains(db, project)

    ctx, params = run(COMPARE)
    result = quality.run_keyword_compare(ctx, params, project)
    db.get(Run, ctx.run_id).result = result.stored()  # type: ignore[union-attr]
    _finish(db, ctx)

    assert params.catalog == "template" and params.threshold == 0.5
    assert result.current == "substring" and result.documents == 4
    axis = next(a for a in result.axes or [] if a.axis == "domains")
    assert (axis.substring, axis.word, axis.lost, axis.gained, axis.changed) == (3, 1, 2, 0, 0)
    assert result.changed_documents == 2
    changed = {c.document_key: (c.before, c.after) for c in result.changes or [] if c.axis == "domains"}
    assert changed == {"2024/factura.txt": (["cobros"], []), "2025/factura.txt": (["cobros"], [])}
    assert result.substring_report is None and result.word_report is None  # sin Excel de referencia
    assert context_file.read_bytes() == saved and _domains(db, project) == projected
    shown = user_client.get(f"/api/v1/projects/{project.id}/context/quality").json()["keyword_compare"]
    assert shown["run_id"] == ctx.run_id and shown["result"]["changed_documents"] == 2
    public = user_client.get(f"/api/v1/runs/{ctx.run_id}").json()["params"]
    assert "template_markdown" not in public


def test_compare_measures_both_against_the_excel(
    run: Any, project: Project, db: Session, user_client: TestClient
) -> None:
    _build(run, project, db)
    _upload(user_client, project, _xlsx([("2024/factura.txt", "cobros"), ("2025/receta.txt", "harina")]))

    ctx, params = run(COMPARE)
    result = quality.run_keyword_compare(ctx, params, project)

    assert result.documents == 4  # la referencia mide, no recorta
    assert result.substring_report is not None and result.word_report is not None
    assert result.substring_report.axes["domains"].accuracy == 1.0
    assert result.word_report.axes["domains"].accuracy == 0.5


def test_compare_uses_the_catalog_of_the_last_build(
    run: Any, project: Project, db: Session, user_client: TestClient
) -> None:
    _build(run, project, db, DOMAINS | {"threshold": 0.4})
    body = COMPARE | {"catalog": "template", "template_name": "palabras", "threshold": 0.9, "template_markdown": "x"}

    ctx, params = run(body)  # lo que mande el cliente se descarta
    result = quality.run_keyword_compare(ctx, params, project)

    assert (params.catalog, params.domains, params.threshold) == ("domains", DOMAINS["domains"], 0.4)
    assert params.template_markdown is None
    assert result.documents == 4 and result.changed_documents == 0


def test_compare_without_the_build_run_uses_the_current_catalog(run: Any, project: Project, db: Session) -> None:
    _build(run, project, db)
    row = db.get(ProjectContext, project.id)
    assert row is not None
    row.built_by_run_id = None
    db.commit()

    _, params = run(COMPARE)

    assert params.template_name == "palabras" and params.threshold == 0.5
    assert "Palabras sintéticas" in params.template_markdown


def test_compare_needs_a_context_with_keywords(
    run: Any, project: Project, db: Session, user_client: TestClient
) -> None:
    url = f"/api/v1/projects/{project.id}/runs"
    without = user_client.post(url, json=COMPARE)
    _build(run, project, db, {"operation": "context_build", "catalog": "discover", "build_site": False})
    folders = user_client.post(url, json=COMPARE)

    assert (without.status_code, without.json()["code"]) == (404, "context_not_found")
    assert (folders.status_code, folders.json()["code"]) == (422, "context_build_invalid")


def test_compare_can_be_cancelled(run: Any, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    _build(run, project, db)
    ctx, params = run(COMPARE)
    monkeypatch.setattr(quality.library, "compare_keyword_match", lambda *args, **kwargs: None)

    with pytest.raises(JobCancelled):
        quality.run_keyword_compare(ctx, params, project)


def test_compare_stops_with_unreadable_decisions(run: Any, project: Project, db: Session, migrated: Settings) -> None:
    _build(run, project, db)
    store = migrated.locations_root / "salidas" / "Proyecto A" / ".doc_organize" / "decisions.json"
    store.parent.mkdir(exist_ok=True)
    store.write_text("{roto", encoding="utf-8")
    ctx, params = run(COMPARE)

    with pytest.raises(JobFailed) as failure:
        quality.run_keyword_compare(ctx, params, project)
    assert failure.value.code == "decisions_unreadable"


def test_check_and_design_use_the_project_setting(
    run: Any, project: Project, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def covered() -> int:
        ctx, params = run({"operation": "taxonomy_check", "markdown": TEMPLATE})
        report = agents.run_check(ctx, params, project).report
        _finish(db, ctx)
        assert report is not None
        return next(axis.covered for axis in report.axes if axis.axis == "domains")

    inside = covered()
    _words(db, project)

    assert (inside, covered()) == (3, 1)

    seen: list[library_agents.DesignRequest] = []

    def design(request: library_agents.DesignRequest, **_: Any) -> dict[str, Any]:
        seen.append(request)
        raise library_agents.NoDocumentsError()

    monkeypatch.setattr(agents, "ai_connection", lambda *_: _Connection())
    monkeypatch.setattr(agents, "replace", lambda value, **_: value)
    monkeypatch.setattr(library_agents, "design_taxonomy", design)
    ctx, _ = _design_context(run)
    with pytest.raises(JobFailed):
        agents.run_design(ctx, _DesignParams(), project)  # type: ignore[arg-type]
    assert seen[0].keyword_match == "word"


class _Connection:
    """Sustituto de ``AiConnection``: el diseñador está sustituido y no la usa."""


class _DesignParams:
    template_markdown = None
    instructions = ""
    max_steps = 3


def _design_context(run: Any) -> tuple[JobContext, Any]:
    ctx, params = run({"operation": "taxonomy_check", "markdown": TEMPLATE})
    return ctx, params


def test_compare_leaves_the_excluded_documents_out(
    run: Any, project: Project, db: Session, user_client: TestClient
) -> None:
    """Un excluido no se clasifica: ni cambia ni cuenta en el total."""
    _build(run, project, db)
    decision = {"document_key": "2024/factura.txt", "action": "exclude"}
    assert user_client.post(f"/api/v1/projects/{project.id}/context/decisions", json=decision).status_code == 201

    ctx, params = run(COMPARE)
    result = quality.run_keyword_compare(ctx, params, project)

    assert result.documents == 3
    assert [change.document_key for change in result.changes or []] == ["2025/factura.txt"]
