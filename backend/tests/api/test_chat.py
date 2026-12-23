"""Chat documental sin IA (fase 12) en la API: conversaciones privadas, turnos idempotentes, ámbito, revalidación y
visor. Puertas del §17: 1 (sin fugas entre usuarios ni proyectos), 2 (ninguna llamada a un modelo: ``FakeLiteLLM``
sin peticiones) y 4 (el resultado dice qué queda fuera y por qué)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import (
    AppSetting,
    ChatTurn,
    ContextDocument,
    ContextDocumentAxisValue,
    Conversation,
    ProjectContext,
    User,
)
from app.domain.chat import service as chat_service
from tests.api.test_documents import _index, _write_output, conversion
from tests.api.test_documents import project as project  # noqa: F401 - fixture con carpetas 2024 y 2025
from tests.conftest import add_member, login_as
from tests.fake_litellm import FakeLiteLLM


@pytest.fixture(autouse=True)
def no_model(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeLiteLLM]:
    """Puerta 2: cualquier llamada a un modelo quedaría registrada aquí."""
    proxy = FakeLiteLLM(keys={"sk-chat"}).install(monkeypatch)
    yield proxy
    assert proxy.requests == []


def _seed(db: Session, migrated: Settings, project: dict[str, object]) -> None:
    """Salidas convertidas e indexadas y un contexto que las clasifica (con una versión sustituida, una sin convertir
    y una salida fuera del contexto)."""
    root = conversion(migrated)
    _write_output(root, "2024/factura.md", "# Factura enero\n\nImporte de la luz de enero.", "factura.pdf")
    _write_output(root, "2024/factura_v1.md", "# Factura antigua\n\nImporte de la luz antiguo.", "factura_v1.pdf")
    _write_output(root, "2025/acta.md", "# Acta\n\nReunión sobre la luz del portal.", "acta.docx")
    _write_output(root, "2025/fuera.md", "# Fuera\n\nLa luz fuera del contexto.", "fuera.pdf")
    _index(migrated, project)
    pid = int(project["id"])  # type: ignore[call-overload]
    db.add(
        ProjectContext(
            project_id=pid,
            output_folder_name="organizado",
            catalog_kind="discover",
            documents_count=4,
            domains=[{"slug": "facturas", "name": "Facturas", "status": "borrador", "documents": 3}],
        )
    )
    db.flush()
    rows: list[dict[str, Any]] = [
        {"folder": "2024", "path": "factura.pdf", "domain_slug": "facturas", "is_current": True},
        {"folder": "2024", "path": "factura_v1.pdf", "domain_slug": "facturas", "is_current": False},
        {"folder": "2024", "path": "sin_convertir.pdf", "domain_slug": "facturas"},
        {"folder": "2025", "path": "acta.docx", "unclassified_reason": "below_threshold"},
    ]
    for seq, row in enumerate(rows):
        db.add(
            ContextDocument(
                project_id=pid,
                seq=seq,
                title=row["path"],
                document_key=f"{row['folder']}/{row['path']}",
                material_type="factura" if row.get("domain_slug") else None,
                material_type_name="Factura" if row.get("domain_slug") else None,
                **row,
            )
        )
    db.commit()


def _conversation(client: TestClient, project: dict[str, object]) -> str:
    created = client.post(f"/api/v1/projects/{project['id']}/conversations", json={})
    assert created.status_code == 201, created.text
    return f"/api/v1/projects/{project['id']}/conversations/{created.json()['id']}"


def _turn(client: TestClient, url: str, turn_id: str, **body: Any) -> Any:
    return client.post(f"{url}/turns", json={"client_turn_id": turn_id, **body})


# --- conversaciones privadas (puerta 1) -----------------------------------------------------------------------------


def test_conversations_are_private_to_their_author(
    user_client: TestClient, project: dict[str, object], make_user: Callable[..., User]
) -> None:
    base = f"/api/v1/projects/{project['id']}/conversations"
    mine = _conversation(user_client, project)
    member = add_member(user_client, project["id"], make_user, "miembro", "editor")
    theirs = _conversation(member, project)
    make_user("ajena")
    stranger = login_as(user_client, "ajena")

    assert [c["title"] for c in user_client.get(base).json()["items"]] == ["Conversación"]
    assert member.get(base).json()["total"] == 1
    assert member.get(mine).status_code == 404
    assert member.get(f"{mine}/turns").status_code == 404
    assert member.patch(mine, json={"title": "x"}).status_code == 404
    assert member.delete(mine).status_code == 404
    assert _turn(member, mine, "turno-ajeno", operation="count").status_code == 404
    assert user_client.get(theirs).json()["code"] == "conversation_not_found"  # tampoco el owner del proyecto
    assert stranger.get(base).status_code == 404
    assert stranger.get(mine).status_code == 404
    anonymous = TestClient(user_client.app, base_url="https://testserver")
    assert anonymous.get(base).status_code == 401


def test_rename_search_and_delete(user_client: TestClient, project: dict[str, object]) -> None:
    base = f"/api/v1/projects/{project['id']}/conversations"
    url = _conversation(user_client, project)
    _conversation(user_client, project)

    renamed = user_client.patch(url, json={"title": "  Facturas   de luz "})
    found = user_client.get(base, params={"q": "luz"}).json()
    deleted = user_client.delete(url)

    assert renamed.json()["title"] == "Facturas de luz"
    assert [c["title"] for c in found["items"]] == ["Facturas de luz"]
    assert deleted.status_code == 204
    assert user_client.get(url).status_code == 404
    assert user_client.get(base).json()["total"] == 1


# --- búsqueda (puertas 2 y 4) ---------------------------------------------------------------------------------------


def test_search_in_the_organized_context_says_what_is_left_out(
    user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings
) -> None:
    _seed(db, migrated, project)
    url = _conversation(user_client, project)

    turn = _turn(user_client, url, "turno-0001", operation="search", text="luz")

    assert turn.status_code == 201, turn.text
    body = turn.json()
    assert body["state"] == "completed" and body["seq"] == 1
    assert {s["output"] for s in body["sources"]} == {"2024/factura.md", "2025/acta.md"}
    assert [s["ordinal"] for s in body["sources"]] == [1, 2]
    source = body["sources"][0]
    assert source["state"] == "ok" and "\u0002" in source["snippet"] and "\u0002" not in source["quote"]
    result = body["result"]
    assert result["documents"] == 2 and result["coverage"] == "partial"
    assert result["superseded_hidden"] == 1
    assert result["summary"]["not_indexed"] == {"not_converted": 1}
    assert "not_indexed:not_converted" in result["reasons"] and "superseded_hidden" in result["reasons"]
    # La conversación toma el título de la primera búsqueda (sin modelo).
    assert user_client.get(url).json()["title"] == "luz"


def test_all_converted_is_explicit_and_versions_can_be_included(
    user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings
) -> None:
    _seed(db, migrated, project)
    url = _conversation(user_client, project)

    every = _turn(user_client, url, "turno-0001", operation="search", text="luz", scope={"corpus": "all"}).json()
    history = _turn(
        user_client, url, "turno-0002", operation="search", text="luz", scope={"corpus": "all", "versions": "all"}
    ).json()
    in_2025 = _turn(
        user_client, url, "turno-0003", operation="search", text="luz", scope={"corpus": "all", "folders": ["2025"]}
    ).json()
    other_folder = _turn(user_client, url, "turno-0004", operation="search", text="luz", scope={"folders": ["otra"]})

    assert {s["output"] for s in every["sources"]} == {"2024/factura.md", "2025/acta.md", "2025/fuera.md"}
    assert len(history["sources"]) == 4
    assert history["scope_changed"] is True
    assert {s["output"] for s in in_2025["sources"]} == {"2025/acta.md", "2025/fuera.md"}
    assert other_folder.json()["code"] == "folder_not_saved"


def test_turns_are_idempotent(
    user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings
) -> None:
    _seed(db, migrated, project)
    url = _conversation(user_client, project)

    first = _turn(user_client, url, "turno-0001", operation="search", text="luz").json()
    again = _turn(user_client, url, "turno-0001", operation="search", text="otra cosa").json()

    assert again["id"] == first["id"] and again["request"]["text"] == "luz"
    assert user_client.get(f"{url}/turns").json()["total"] == 1


def test_no_matches_gives_deterministic_suggestions(
    user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings
) -> None:
    _seed(db, migrated, project)
    url = _conversation(user_client, project)

    body = _turn(user_client, url, "turno-0001", operation="search", text='"luz del sótano"').json()

    assert body["sources"] == [] and body["result"]["documents"] == 0
    assert body["result"]["suggestions"] == ["use_words", "all_versions", "all_converted"]


def test_errors_without_context_index_or_text(
    user_client: TestClient, project: dict[str, object], migrated: Settings
) -> None:
    url = _conversation(user_client, project)

    no_context = _turn(user_client, url, "turno-0001", operation="search", text="luz")
    no_index = _turn(user_client, url, "turno-0002", operation="search", text="luz", scope={"corpus": "all"})
    no_text = _turn(user_client, url, "turno-0003", operation="search", text="  ", scope={"corpus": "all"})
    count = _turn(user_client, url, "turno-0004", operation="count", scope={"corpus": "all"})

    assert no_context.status_code == 422 and no_context.json()["code"] == "chat_scope_empty"
    assert no_index.status_code == 409 and no_index.json()["code"] == "chat_index_unavailable"
    assert no_text.json()["code"] == "chat_text_required"
    assert count.json()["code"] == "chat_scope_empty"
    assert user_client.get(f"{url}/turns").json()["total"] == 0


# --- recuentos y listados -------------------------------------------------------------------------------------------


def test_counts_are_exact_and_lists_are_paginated(
    user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings
) -> None:
    _seed(db, migrated, project)
    url = _conversation(user_client, project)

    by_domain = _turn(user_client, url, "turno-0001", operation="count", group_by="domain").json()["result"]
    by_state = _turn(user_client, url, "turno-0002", operation="count", group_by="classification").json()["result"]
    by_version = _turn(
        user_client, url, "turno-0003", operation="count", group_by="version", scope={"versions": "all"}
    ).json()["result"]
    listed = _turn(user_client, url, "turno-0004", operation="list", list_filter="domain", list_value="facturas").json()
    page = user_client.get(f"{url}/turns/{listed['id']}/items", params={"limit": 1, "offset": 1}).json()
    not_list = user_client.get(f"{url}/turns/{listed['id'] - 1}/items")

    assert by_domain["total"] == 3
    assert by_domain["groups"] == [
        {"key": "facturas", "label": "Facturas", "count": 2},
        {"key": "", "label": "", "count": 1},
    ]
    assert by_domain["superseded_hidden"] == 1 and by_domain["coverage"] == "partial"
    assert {g["key"]: g["count"] for g in by_state["groups"]} == {"classified": 2, "below_threshold": 1}
    assert {g["key"]: g["count"] for g in by_version["groups"]} == {"current": 1, "superseded": 1, "no_group": 2}
    assert listed["result"]["total"] == 2
    assert [i["path"] for i in listed["result"]["items"]] == ["factura.pdf", "sin_convertir.pdf"]
    assert page["total"] == 2 and [i["path"] for i in page["items"]] == ["sin_convertir.pdf"]
    assert not_list.json()["code"] == "turn_not_found"


# --- revalidación (§13) ---------------------------------------------------------------------------------------------


def test_turns_are_revalidated_after_exclusion_change_and_deletion(
    user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings
) -> None:
    _seed(db, migrated, project)
    url = _conversation(user_client, project)
    _turn(user_client, url, "turno-0001", operation="search", text="portal")
    _turn(user_client, url, "turno-0002", operation="search", text="enero")
    _turn(user_client, url, "turno-0003", operation="count")
    root = conversion(migrated)

    _write_output(root, "2025/acta.md", "# Acta\n\nOtra reunión sobre el portal.", "acta.docx")
    (root / "2024" / "factura.md").unlink()
    _index(migrated, project)
    changed = user_client.get(f"{url}/turns").json()["items"]
    saved = user_client.put(
        f"/api/v1/projects/{project['id']}/exclusions",
        json={"excluded": [], "ignore_patterns": ["acta*"], "exclude_system_folders": False},
    )
    restricted = user_client.get(f"{url}/turns").json()["items"]

    assert [s["state"] for s in changed[0]["sources"]] == ["changed"]
    assert [s["state"] for s in changed[1]["sources"]] == ["unavailable"]
    assert changed[2]["state"] == "completed"
    assert saved.status_code == 200, saved.text
    assert restricted[0]["state"] == "restricted" and restricted[0]["sources"] == [] and restricted[0]["result"] is None
    # Con otra exclusión, los totales guardados de una búsqueda ya no valen aunque sus fuentes sigan visibles.
    assert restricted[1]["state"] == "restricted"
    assert restricted[2]["state"] == "restricted"  # el recuento dependía de la exclusión anterior


# --- ajustes y borrado ----------------------------------------------------------------------------------------------


def test_disabled_chat_answers_chat_disabled(user_client: TestClient, project: dict[str, object], db: Session) -> None:
    url = _conversation(user_client, project)
    db.add(AppSetting(key="chat_enabled", value=False))
    db.commit()

    for response in (
        user_client.get(f"/api/v1/projects/{project['id']}/conversations"),
        user_client.get(url),
        user_client.get(f"/api/v1/projects/{project['id']}/chat/scope"),
    ):
        assert response.status_code == 403 and response.json()["code"] == "chat_disabled"


def test_conversations_go_with_the_project_and_retention(
    user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings
) -> None:
    _conversation(user_client, project)
    _conversation(user_client, project)
    pid = int(project["id"])  # type: ignore[call-overload]

    kept = chat_service.purge_expired(db, migrated)
    old = db.scalars(select(Conversation)).first()
    assert old is not None
    old.updated_at = old.updated_at.replace(year=2000)
    db.commit()
    purged = chat_service.purge_expired(db, migrated.model_copy(update={"chat_retention_days": 30}))
    removed = chat_service.delete_for_project(db, pid)
    db.commit()

    assert (kept, purged, removed) == (0, 1, 1)


# --- ámbito y visor -------------------------------------------------------------------------------------------------


def test_scope_options(user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings) -> None:
    before = user_client.get(f"/api/v1/projects/{project['id']}/chat/scope").json()
    _seed(db, migrated, project)
    after = user_client.get(f"/api/v1/projects/{project['id']}/chat/scope").json()

    assert before["has_context"] is False and before["index_status"] == "missing" and before["domains"] == []
    assert after["has_context"] is True and after["index_status"] == "ready" and after["indexed_at"]
    assert after["folders"] == ["2024", "2025"]
    assert {d["key"]: d["documents"] for d in after["domains"]} == {"": 1, "facturas": 3}


def test_viewer_image_and_annotations(user_client: TestClient, project: dict[str, object], migrated: Settings) -> None:
    root = conversion(migrated)
    (root / "2024" / "img" / "doc").mkdir(parents=True)
    (root / "2024" / "img" / "doc" / "image_000000.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (root / "2024" / "nota.txt").write_text("x", encoding="utf-8")
    _write_output(root, "2024/doc.md", "# Doc\n\nTexto.", "doc.pdf")
    base = f"/api/v1/projects/{project['id']}/outputs"

    backslash = user_client.get(f"{base}/image", params={"md": "2024/doc.md", "ref": "img\\doc\\image_000000.png"})
    escapes = [
        user_client.get(f"{base}/image", params={"md": "2024/doc.md", "ref": ref})
        for ref in ("../../../fuera.png", "/etc/x.png", "https://ejemplo.invalid/x.png", "data:image/png;base64,AA")
    ]
    not_image = user_client.get(f"{base}/image", params={"md": "2024/doc.md", "ref": "nota.txt"})
    annotations = user_client.get(f"{base}/annotations", params={"path": "2024/doc.md"}).json()
    missing = user_client.get(f"{base}/annotations", params={"path": "2024/no.md"}).json()

    assert backslash.status_code == 200 and backslash.headers["content-type"] == "image/png"
    assert [r.status_code for r in escapes] == [404, 404, 404, 404]
    assert not_image.status_code == 415
    assert annotations == {"image_descriptions": [], "sections": ["Sección 0"], "pages": None}
    assert missing == {"image_descriptions": [], "sections": [], "pages": None}


def test_annotations_list_generated_descriptions(
    user_client: TestClient, project: dict[str, object], migrated: Settings
) -> None:
    root = conversion(migrated)
    (root / "2024").mkdir(parents=True, exist_ok=True)
    (root / "2024" / "ventas.md").write_text("# Ventas\n\nUn gráfico.", encoding="utf-8")
    payload = (
        '{"source_path": "ventas.pdf", "chunks": [{"text": "Un gráfico.", "headings": ["Ventas"], '
        '"image_descriptions": ["Un gráfico."]}]}'
    )
    (root / "2024" / "ventas.json").write_text(payload, encoding="utf-8")

    found = user_client.get(
        f"/api/v1/projects/{project['id']}/outputs/annotations", params={"path": "2024/ventas.md"}
    ).json()

    assert found == {"image_descriptions": ["Un gráfico."], "sections": ["Ventas"], "pages": None}


def test_other_projects_conversations_are_not_reachable(
    user_client: TestClient, project: dict[str, object], project_locations: Any
) -> None:
    from tests.conftest import project_payload

    url = _conversation(user_client, project)
    other = user_client.post(
        "/api/v1/projects", json=project_payload(project_locations, name="Proyecto B", source_subpaths=["2024"])
    ).json()
    conversation_id = url.rsplit("/", 1)[1]

    response = user_client.get(f"/api/v1/projects/{other['id']}/conversations/{conversation_id}")

    assert response.status_code == 404 and response.json()["code"] == "conversation_not_found"


# --- auditoría de la fase 12 ----------------------------------------------------------------------------------------


def test_outputs_of_folders_no_longer_in_the_project_are_not_shown(
    user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings
) -> None:
    """Las salidas de una carpeta que se quitó del proyecto siguen en ``Conversión/`` y en el índice: ni ``/search`` ni
    el chat las muestran (puerta 1)."""
    _seed(db, migrated, project)
    _write_output(conversion(migrated), "2023/vieja.md", "# Vieja\n\nLa luz de una carpeta quitada.", "vieja.pdf")
    _index(migrated, project)
    url = _conversation(user_client, project)

    found = user_client.get(f"/api/v1/projects/{project['id']}/search", params={"q": "quitada"}).json()
    turn = _turn(user_client, url, "turno-0001", operation="search", text="quitada", scope={"corpus": "all"}).json()

    assert found["total"] == 0
    assert turn["state"] == "completed" and turn["result"]["documents"] == 0


def test_two_different_turns_at_once_both_get_saved(
    user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings
) -> None:
    """Otro turno distinto que toma el mismo ``seq`` a la vez: se recalcula en lugar de dar un 500."""
    _seed(db, migrated, project)
    url = _conversation(user_client, project)
    conversation_id = int(url.rsplit("/", 1)[1])
    raced: list[bool] = []

    def competitor(session: Session, _context: object, _instances: object) -> None:
        if raced or not any(isinstance(obj, ChatTurn) for obj in session.new):
            return
        raced.append(True)
        with session.bind.connect() as other:  # type: ignore[union-attr]
            other.execute(
                ChatTurn.__table__.insert().values(  # type: ignore[attr-defined]
                    conversation_id=conversation_id,
                    seq=1,
                    client_turn_id="otro-turno-1",
                    mode="search",
                    operation="count",
                    request={},
                    result={},
                    status="completed",
                )
            )
            other.commit()

    event.listen(Session, "before_flush", competitor)
    try:
        created = _turn(user_client, url, "turno-0001", operation="count")
    finally:
        event.remove(Session, "before_flush", competitor)

    assert raced and created.status_code == 201, created.text
    assert created.json()["seq"] == 2


def test_scope_axis_counts_follow_the_exclusion(
    user_client: TestClient, project: dict[str, object], db: Session, migrated: Settings
) -> None:
    _seed(db, migrated, project)
    pid = int(project["id"])  # type: ignore[call-overload]
    context = db.get(ProjectContext, pid)
    assert context is not None
    context.taxonomy_axes = [{"key": "area", "name": "Área", "values": [{"slug": "ti", "name": "TI"}]}]
    for seq in (0, 3):  # factura y acta
        db.add(ContextDocumentAxisValue(project_id=pid, seq=seq, axis="area", slug="ti", name="TI"))
    db.commit()
    saved = user_client.put(
        f"/api/v1/projects/{pid}/exclusions",
        json={"excluded": [], "ignore_patterns": ["acta*"], "exclude_system_folders": False},
    )
    assert saved.status_code == 200, saved.text

    axes = user_client.get(f"/api/v1/projects/{pid}/chat/scope").json()["axes"]

    assert axes == [{"key": "area", "name": "Área", "values": [{"key": "ti", "label": "TI", "documents": 1}]}]
