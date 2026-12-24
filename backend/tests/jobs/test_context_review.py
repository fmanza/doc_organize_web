"""Revisar la clasificación (W5, doc_organize 2.0 F6): la construcción deja la cola de revisión en la BD; las
decisiones (editor, destino ``rw``, auditadas, validadas contra el catálogo) se guardan donde las lee doc_organize y se
aplican al reconstruir; revocar; desfasadas cuando cambia el original. Documentos y plantilla sintéticos."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from doc_organize import CacheEntry, ConversionStatus, DocumentStatus
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import (
    AuditEntry,
    ContextDocument,
    ContextDocumentAxisValue,
    ContextReviewItem,
    Project,
    ProjectContext,
    RunEvent,
    User,
)
from app.domain.projects.service import state_dir
from app.domain.scan.state import folder_cache
from app.jobs.context import JobFailed
from app.jobs.operations import context as operation
from app.jobs.operations import quality
from tests.api.test_documents import write_cache
from tests.conftest import ADMIN_PASSWORD, login_as
from tests.jobs.test_context_axes import AXES_TEMPLATE
from tests.jobs.test_context_operation import _finish

TEMPLATE_RUN = {"operation": "context_build", "catalog": "template", "template_name": "ejes", "build_site": False}
RECETA = "2025/receta.txt"


def _build(run: Any, project: Project, db: Session) -> Any:
    ctx, params = run(TEMPLATE_RUN)
    operation.run_build(ctx, params, project)
    _finish(db, ctx)
    return ctx


def _setup(user_client: TestClient, admin: User) -> None:
    admin_client = login_as(user_client, admin.username, ADMIN_PASSWORD)
    assert admin_client.put("/api/v1/taxonomy-templates/ejes", json={"markdown": AXES_TEMPLATE}).status_code == 201


def test_review_queue_and_a_decision_applied_on_rebuild(
    run: Any, project: Project, db: Session, user_client: TestClient, admin: User, migrated: Settings
) -> None:
    _setup(user_client, admin)
    _build(run, project, db)
    base = f"/api/v1/projects/{project.id}/context"

    page = user_client.get(f"{base}/review").json()
    unclassified = [i for i in page["items"] if i["reason"] == "unclassified"]
    assert page["counts"]["unclassified"] == len(unclassified) >= 1
    receta = next(i for i in unclassified if i["document_key"] == RECETA)
    assert receta["document"]["path"] == "receta.txt" and receta["decision"] is None
    assert str(migrated.locations_root) not in str(page)

    decided = user_client.post(
        f"{base}/decisions",
        json={"document_key": RECETA, "action": "set_axis", "axes": {"domains": ["informes"]}, "reason": "Prueba"},
    )

    assert decided.status_code == 201, decided.text
    decision = decided.json()
    assert decision["author"] == "ana"  # el usuario de la web
    assert (migrated.locations_root / "salidas" / "Proyecto A" / ".doc_organize" / "decisions.json").is_file()
    again = user_client.get(f"{base}/review", params={"reason": "unclassified"}).json()
    assert next(i for i in again["items"] if i["document_key"] == RECETA)["decision"]["id"] == decision["id"]
    entry = db.scalars(select(AuditEntry).where(AuditEntry.action == "project.decision_add")).one()
    assert entry.details["action"] == "set_axis" and entry.details["axes"] == {"domains": ["informes"]}  # type: ignore[index]

    _build(run, project, db)

    doc = db.scalars(
        select(ContextDocument).where(ContextDocument.project_id == project.id, ContextDocument.document_key == RECETA)
    ).one()
    assert doc.domain_slug == "informes"
    value = db.scalars(
        select(ContextDocumentAxisValue).where(
            ContextDocumentAxisValue.project_id == project.id,
            ContextDocumentAxisValue.seq == doc.seq,
            ContextDocumentAxisValue.axis == "domains",
        )
    ).one()
    assert value.classified_by == "human"
    stored = db.get(ProjectContext, project.id)
    assert stored is not None and stored.decisions_applied == 1

    revoked = user_client.post(f"{base}/decisions/{decision['id']}/revoke", json={"reason": "Ya no"})
    assert revoked.status_code == 204
    listing = user_client.get(f"{base}/decisions").json()
    assert listing["decisions"] == [] and listing["revoked"][0]["revoke_reason"] == "Ya no"
    assert user_client.post(f"{base}/decisions/{decision['id']}/revoke", json={}).status_code == 404


def test_review_filters_by_name(run: Any, project: Project, db: Session, user_client: TestClient, admin: User) -> None:
    """2.5.0: además del motivo, por texto en el título, la carpeta, la ruta o la clave (la única de una decisión de un
    documento que ya no está); el total y los recuentos por motivo cuentan solo lo que coincide."""
    _setup(user_client, admin)
    _build(run, project, db)
    db.add(
        ContextReviewItem(
            project_id=project.id,
            document_key="2019/borrado.pdf",
            reason="stale_decision",
            priority=0,
            detail="missing_document",
        )
    )
    db.commit()
    url = f"/api/v1/projects/{project.id}/context/review"
    everything = user_client.get(url).json()

    receta = user_client.get(url, params={"q": "RECETA"}).json()
    orphan = user_client.get(url, params={"q": "borrado"}).json()
    literal = user_client.get(url, params={"q": "%"}).json()
    both = user_client.get(url, params={"q": "receta", "reason": "unclassified"}).json()

    assert receta["total"] < everything["total"]
    assert {i["document_key"] for i in receta["items"]} == {RECETA}
    assert sum(receta["counts"].values()) == receta["total"]
    assert [(i["document_key"], i["document"]) for i in orphan["items"]] == [("2019/borrado.pdf", None)]
    assert orphan["counts"] == {"stale_decision": 1}
    assert literal["total"] == 0 and literal["counts"] == {}
    assert [i["reason"] for i in both["items"]] == ["unclassified"]
    assert user_client.get(url, params={"q": "x" * 201}).status_code == 422


def test_decisions_are_validated_against_the_catalog(
    run: Any, project: Project, db: Session, user_client: TestClient, admin: User, make_user: Callable[..., User]
) -> None:
    _setup(user_client, admin)
    _build(run, project, db)
    url = f"/api/v1/projects/{project.id}/context/decisions"

    def code(body: dict[str, Any]) -> tuple[int, str | None]:
        response = user_client.post(url, json=body)
        return response.status_code, response.json().get("code")

    assert code({"document_key": RECETA, "action": "set_axis", "axes": {"domains": ["inventado"]}}) == (
        422,
        "decision_invalid",
    )
    assert code({"document_key": RECETA, "action": "set_axis", "axes": {"domains": ["facturas", "informes"]}})[0] == 422
    assert code({"document_key": RECETA, "action": "set_axis", "axes": {"otro_eje": ["x"]}})[0] == 422
    assert code({"document_key": RECETA, "action": "exclude", "axes": {"domains": ["informes"]}})[0] == 422
    assert code({"document_key": RECETA, "action": "set_current_version"})[0] == 422  # sin grupo de versiones
    assert code({"document_key": "no/existe.txt", "action": "exclude"}) == (404, "decision_document_not_found")
    multi = code({"document_key": RECETA, "action": "set_axis", "axes": {"impuestos": ["iva", "irpf"]}})
    assert multi[0] == 201  # eje de varios valores
    viewer = make_user("lectora")
    user_client.post(f"/api/v1/projects/{project.id}/members", json={"user_id": viewer.id, "role": "viewer"})
    assert (
        login_as(user_client, "lectora").post(url, json={"document_key": RECETA, "action": "exclude"}).status_code
        == 403
    )


def _change_original(migrated: Settings, project: Project, digit: str) -> None:
    """La caché del escaneo dice que ``receta.txt`` tiene otra huella."""
    source = (migrated.locations_root / "origen").resolve()
    write_cache(
        folder_cache(state_dir(migrated, project.id), "2025"),
        [
            CacheEntry(
                file_path=str(source / "2025" / "receta.txt"),
                sha256_hash=digit * 64,
                timestamp=time.time(),
                status=DocumentStatus.MODIFIED,
                conversion_status=ConversionStatus.SUCCESS,
            )
        ],
    )


def _keys(db: Session, project: Project) -> set[str | None]:
    return set(db.scalars(select(ContextDocument.document_key).where(ContextDocument.project_id == project.id)))


def _logs(db: Session, run_id: str) -> str:
    events = db.scalars(select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.type == "log"))
    return "\n".join(str(event.data["message"]) for event in events)


def test_an_exclusion_holds_when_the_original_changes(
    run: Any, project: Project, db: Session, user_client: TestClient, admin: User, migrated: Settings
) -> None:
    """3.20.0: el documento sigue fuera, la cola dice por qué y se puede mantener la exclusión o revocarla."""
    _setup(user_client, admin)
    _build(run, project, db)
    base = f"/api/v1/projects/{project.id}/context"
    first = user_client.post(f"{base}/decisions", json={"document_key": RECETA, "action": "exclude"}).json()
    _change_original(migrated, project, "9")

    ctx, params = run(TEMPLATE_RUN)
    result = operation.run_build(ctx, params, project)
    _finish(db, ctx)

    assert RECETA not in _keys(db, project)
    assert result is not None
    counts = ("keyword_match", "excluded_by_decision", "excluded_changed", "reexcluded", "unreadable_json")
    assert [getattr(result, key) for key in counts] == ["substring", 1, 1, 1, 0]
    listing = user_client.get(f"{base}/decisions").json()
    assert [(i["document_key"], i["reason"], i["still_excluded"]) for i in listing["stale"]] == [
        (RECETA, "source_changed", True)
    ]
    assert listing["reexcluded"] == 0
    review = user_client.get(f"{base}/review", params={"reason": "stale_decision"}).json()
    (item,) = review["items"]
    assert item["document_key"] == RECETA and item["document"] is None
    assert item["issue"]["still_excluded"] is True and item["decision"]["id"] == first["id"]
    assert "siguen excluidos aunque su original cambió" in _logs(db, ctx.run_id)
    assert "ahora quedan fuera" in _logs(db, ctx.run_id)  # estaba en el contexto anterior

    # Solo se puede volver a excluir: el documento no está en el contexto.
    fixed = {"document_key": RECETA, "action": "set_axis", "axes": {"domains": ["informes"]}}
    assert user_client.post(f"{base}/decisions", json=fixed).json()["code"] == "decision_document_not_found"
    kept = user_client.post(f"{base}/decisions", json={"document_key": RECETA, "action": "exclude"})
    assert kept.status_code == 201, kept.text
    assert kept.json()["source_sha256"] == "9" * 64
    _build(run, project, db)
    assert RECETA not in _keys(db, project)
    assert user_client.get(f"{base}/decisions").json()["stale"] == []

    assert user_client.post(f"{base}/decisions/{kept.json()['id']}/revoke", json={}).status_code == 204
    _build(run, project, db)
    assert RECETA in _keys(db, project)


def test_other_decisions_still_go_stale(
    run: Any, project: Project, db: Session, user_client: TestClient, admin: User, migrated: Settings
) -> None:
    _setup(user_client, admin)
    _build(run, project, db)
    base = f"/api/v1/projects/{project.id}/context"
    body = {"document_key": RECETA, "action": "set_axis", "axes": {"domains": ["informes"]}}
    assert user_client.post(f"{base}/decisions", json=body).status_code == 201
    _change_original(migrated, project, "9")

    _build(run, project, db)

    assert RECETA in _keys(db, project)
    (issue,) = user_client.get(f"{base}/decisions").json()["stale"]
    assert (issue["reason"], issue["still_excluded"]) == ("source_changed", False)


def test_warns_about_exclusions_an_older_version_stopped_applying(
    run: Any, project: Project, db: Session, user_client: TestClient, admin: User
) -> None:
    """Un contexto construido antes de la 3.20.0: el excluido volvió al cambiar el original y saldrá al reconstruir."""
    _setup(user_client, admin)
    _build(run, project, db)
    base = f"/api/v1/projects/{project.id}/context"
    decision = user_client.post(f"{base}/decisions", json={"document_key": RECETA, "action": "exclude"}).json()
    row = db.get(ProjectContext, project.id)
    assert row is not None
    assert user_client.get(f"{base}/decisions").json()["reexcluded"] == 0  # recién decidida: no es ese caso
    row.stale_decisions = [
        {"decision_id": decision["id"], "document_key": RECETA, "reason": "source_changed", "detail": None}
    ]
    db.commit()

    assert user_client.get(f"{base}/decisions").json()["reexcluded"] == 1


@pytest.mark.parametrize("content", ["{roto", "[]", '{"decisions": {}}'])
def test_unreadable_decisions_stop_everything_that_needs_them(
    run: Any, project: Project, db: Session, user_client: TestClient, admin: User, migrated: Settings, content: str
) -> None:
    """No se construye (volverían los excluidos) ni se escribe encima; el contexto anterior sigue como estaba."""
    _setup(user_client, admin)
    _build(run, project, db)
    output = migrated.locations_root / "salidas" / "Proyecto A"
    store = output / ".doc_organize" / "decisions.json"
    store.parent.mkdir(exist_ok=True)
    store.write_text(content, encoding="utf-8")
    context_file, keys = (output / "context.json").read_bytes(), _keys(db, project)
    base = f"/api/v1/projects/{project.id}/context"

    ctx, params = run(TEMPLATE_RUN)
    with pytest.raises(JobFailed) as failure:
        operation.run_build(ctx, params, project)
    _finish(db, ctx)
    evaluate_ctx, evaluate = run({"operation": "context_evaluate", "gold": "decisions"})
    with pytest.raises(JobFailed) as evaluation:
        quality.run_evaluate(evaluate_ctx, evaluate, project)
    _finish(db, evaluate_ctx)
    responses = [
        user_client.get(f"{base}/decisions"),
        user_client.get(f"{base}/review"),
        user_client.post(f"{base}/decisions", json={"document_key": RECETA, "action": "exclude"}),
        user_client.post(f"{base}/decisions/x/revoke", json={}),
    ]

    assert failure.value.code == evaluation.value.code == "decisions_unreadable"
    assert "copia" in str(failure.value) and str(migrated.locations_root) not in str(failure.value)
    assert [(r.status_code, r.json()["code"]) for r in responses] == [(409, "decisions_unreadable")] * 4
    assert all(str(migrated.locations_root) not in r.text for r in responses)
    assert store.read_text(encoding="utf-8") == content
    assert (output / "context.json").read_bytes() == context_file and _keys(db, project) == keys


@pytest.mark.skipif(sys.platform == "win32", reason="enlaces simbólicos sin privilegios solo en POSIX")
def test_a_linked_decisions_file_is_not_followed(
    project: Project, user_client: TestClient, migrated: Settings, tmp_path: Path
) -> None:
    outside = tmp_path / "ajeno.json"
    outside.write_text('{"schema": 1, "decisions": []}', encoding="utf-8")
    store = migrated.locations_root / "salidas" / "Proyecto A" / ".doc_organize" / "decisions.json"
    store.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(outside, store)

    response = user_client.get(f"/api/v1/projects/{project.id}/context/decisions")

    assert (response.status_code, response.json()["code"]) == (409, "decisions_unreadable")


def test_documents_with_an_unreadable_json_are_counted_and_listed(
    run: Any, project: Project, db: Session, user_client: TestClient, admin: User, migrated: Settings
) -> None:
    _setup(user_client, admin)
    broken = migrated.locations_root / "salidas" / "Proyecto A" / "Conversión" / "2025" / "receta.json"
    assert broken.is_file()
    broken.write_text("{roto", encoding="utf-8")

    ctx, params = run(TEMPLATE_RUN)
    result = operation.run_build(ctx, params, project)

    # Las rutas de Windows no se separan por carpeta (``DocumentNamer`` es de rutas del contenedor).
    shown = "receta.txt" if sys.platform == "win32" else RECETA
    assert result.unreadable_json == 1 and result.unreadable_json_paths == [shown]
    assert "«Rehacer salidas perdidas o dañadas»" in _logs(db, ctx.run_id)
    doc = db.scalars(select(ContextDocument).where(ContextDocument.document_key == RECETA)).one()
    assert doc.unclassified_reason == "incomplete_artifacts"
    entry = db.scalars(select(AuditEntry).where(AuditEntry.action == "project.context_build")).one()
    assert entry.details is not None and entry.details["unreadable_json"] == 1
    assert "unreadable_json_paths" not in entry.details
