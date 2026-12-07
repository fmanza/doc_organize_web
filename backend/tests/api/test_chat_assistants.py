"""Asistentes y plantillas del chat en la API (fase 14): quién ve y gestiona qué, versiones inmutables, conflictos,
borrado que archiva, importación hostil y turnos que guardan la versión usada. Ningún asistente llama a un modelo
fuera de un turno con IA (``no_model``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Assistant, ChatTurn, User
from tests.api.test_chat import _conversation, _seed, _turn
from tests.api.test_chat import no_model as no_model  # noqa: F401 - puerta: ninguna llamada a un modelo
from tests.api.test_documents import project as project  # noqa: F401
from tests.conftest import ADMIN_PASSWORD, add_member, login_as

TEMPLATE: dict[str, Any] = {
    "kind": "template",
    "name": "Buscar en facturas",
    "template": "{{tema}} factura",
    "variables": [{"name": "tema", "label": "Tema"}],
    "operation": "search",
}


def _base(project: dict[str, object]) -> str:
    return f"/api/v1/projects/{project['id']}/assistants"


def _create(client: TestClient, project: dict[str, object], spec: dict[str, Any], scope: str = "personal") -> Any:
    created = client.post(_base(project), json={"scope": scope, "spec": spec})
    assert created.status_code == 201, created.text
    return created.json()


def _publish(client: TestClient, project: dict[str, object], item: dict[str, Any]) -> Any:
    done = client.post(f"{_base(project)}/{item['ref']}/publish", json={"lock_version": item["lock_version"]})
    assert done.status_code == 200, done.text
    return done.json()


def test_builtins_are_listed_and_read_only(user_client: TestClient, project: dict[str, object]) -> None:
    page = user_client.get(_base(project)).json()
    refs = [a["ref"] for a in page["items"]]
    assert sorted(refs[:3]) == ["builtin.compare_versions", "builtin.search_evidence", "builtin.summarize_document"]
    assert not any(a["can_manage"] for a in page["items"])
    url = f"{_base(project)}/builtin.summarize_document"
    assert user_client.put(f"{url}/draft", json={"lock_version": 1, "spec": TEMPLATE}).status_code == 403
    assert user_client.delete(url).status_code == 403
    copy = user_client.post(f"{url}/duplicate", json={}).json()
    assert copy["scope"] == "personal" and copy["status"] == "draft" and copy["can_manage"]


def test_visibility_and_roles(
    user_client: TestClient, project: dict[str, object], make_user: Callable[..., User]
) -> None:
    viewer = add_member(user_client, project["id"], make_user, "lector", "viewer")
    editor = add_member(user_client, project["id"], make_user, "editora", "editor")
    mine = _create(viewer, project, TEMPLATE)  # cualquier miembro crea personales
    assert viewer.post(_base(project), json={"scope": "project", "spec": TEMPLATE}).status_code == 403
    shared = _create(editor, project, {**TEMPLATE, "name": "Compartida"}, scope="project")
    assert user_client.get(f"{_base(project)}/{mine['ref']}").status_code == 404  # personal: solo su dueño
    assert viewer.get(f"{_base(project)}/{shared['ref']}").status_code == 404  # borrador del proyecto
    _publish(editor, project, shared)
    seen = viewer.get(f"{_base(project)}/{shared['ref']}").json()
    assert seen["version"] == 1 and not seen["can_manage"]
    assert viewer.post(f"{_base(project)}/{shared['ref']}/archive").status_code == 403
    assert user_client.post(f"{_base(project)}/{shared['ref']}/archive").status_code == 200  # owner del proyecto
    make_user("ajena")
    assert login_as(user_client, "ajena").get(_base(project)).status_code == 404


def test_versions_are_immutable_and_conflicts_409(user_client: TestClient, project: dict[str, object]) -> None:
    item = _create(user_client, project, TEMPLATE)
    url = f"{_base(project)}/{item['ref']}"
    v1 = _publish(user_client, project, item)
    edited = user_client.put(
        f"{url}/draft", json={"lock_version": v1["lock_version"], "spec": {**TEMPLATE, "name": "Otra"}}
    )
    assert edited.status_code == 200 and edited.json()["has_draft"]
    stale = user_client.put(f"{url}/draft", json={"lock_version": v1["lock_version"], "spec": TEMPLATE})
    assert stale.status_code == 409 and stale.json()["code"] == "assistant_conflict"
    _publish(user_client, project, edited.json())
    versions = user_client.get(f"{url}/versions").json()
    assert sorted((v["version"], v["spec"]["name"]) for v in versions) == [(1, "Buscar en facturas"), (2, "Otra")]
    exported = user_client.get(f"{url}/export", params={"version": 1}).json()
    assert exported["name"] == "Buscar en facturas" and exported["format"] == "doc_organize_web.assistant"
    preview = user_client.post(f"{url}/preview", json={"version": 1, "variables": {"tema": "luz"}}).json()
    assert preview["text"] == "luz factura" and preview["operation"] == "search"


def test_import_is_validated_and_creates_a_personal_draft(user_client: TestClient, project: dict[str, object]) -> None:
    url = f"{_base(project)}/import"
    good = {"format": "doc_organize_web.assistant", "schema_version": 1, **TEMPLATE}
    created = user_client.post(url, json=good)
    assert created.status_code == 201 and created.json()["scope"] == "personal"
    assert created.json()["status"] == "draft"
    for bad in [
        {**good, "schema_version": 9},
        {**good, "format": "otro"},
        {**good, "owner_id": 1, "project_id": 2},
        {**good, "template": "<script>x</script>"},
        {**good, "description": "x" * 70_000},
    ]:
        refused = user_client.post(url, json=bad)
        assert refused.status_code == 422, bad
        assert refused.json()["code"] in ("assistant_import_invalid", "validation_error")


def test_turn_with_assistant_stores_the_version_and_delete_archives(
    user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings
) -> None:
    _seed(db, migrated, project)
    item = _publish(user_client, project, _create(user_client, project, TEMPLATE))
    conversation = _conversation(user_client, project)
    use = {"ref": item["ref"], "version": 1, "variables": {"tema": "luz"}}
    done = _turn(user_client, conversation, "con-asistente", operation="search", assistant=use)
    assert done.status_code == 201, done.text
    turn = db.scalar(select(ChatTurn).where(ChatTurn.client_turn_id == "con-asistente"))
    assert turn is not None and turn.assistant_version_id is not None
    assert turn.request["assistant"]["version"] == 1 and turn.request["text"] == "luz factura"
    wrong = _turn(user_client, conversation, "otra-operacion", operation="answer", text="x", assistant=use)
    assert wrong.json()["code"] == "assistant_operation_unavailable"
    missing = _turn(user_client, conversation, "sin-variable", operation="search", assistant={**use, "variables": {}})
    assert missing.status_code == 422 and missing.json()["code"] == "assistant_variable_invalid"

    removed = user_client.delete(f"{_base(project)}/{item['ref']}").json()
    assert removed["deleted"] is False and removed["assistant"]["status"] == "archived"
    archived = _turn(user_client, conversation, "archivado", operation="search", assistant=use)
    assert archived.status_code == 409 and archived.json()["code"] == "assistant_state"
    unused = _create(user_client, project, TEMPLATE)
    assert user_client.delete(f"{_base(project)}/{unused['ref']}").json() == {"deleted": True, "assistant": None}


def test_deleted_user_hands_project_assistants_over(
    admin: User,
    user_client: TestClient,
    project: dict[str, object],
    make_user: Callable[..., User],
    db: Session,
) -> None:
    editor = add_member(user_client, project["id"], make_user, "editora", "editor")
    shared = _publish(editor, project, _create(editor, project, TEMPLATE, scope="project"))
    personal = _create(editor, project, TEMPLATE)
    gone = db.scalar(select(User).where(User.username == "editora"))
    assert gone is not None
    gone_id = gone.id
    assert login_as(user_client, admin.username, ADMIN_PASSWORD).delete(f"/api/v1/users/{gone_id}").status_code == 204
    db.expire_all()
    heir = db.get(Assistant, int(shared["ref"]))
    assert heir is not None and heir.owner_id != gone_id and heir.status == "published"
    assert db.get(Assistant, int(personal["ref"])) is None
