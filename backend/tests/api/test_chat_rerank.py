"""Reordenación con embeddings del chat con IA (fase 15, ADR-019 §11): solo con el ajuste activo, la tarea ``embed``
clasificada y el destino admitido; los pasajes de carpetas «sin IA externa» no se embeben con destino externo; si los
embeddings fallan, el turno sigue con BM25 y lo avisa; el uso de ``embed`` queda registrado. Documentos sintéticos."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AiUsageRecord, AppSetting
from app.domain.chat import rerank
from tests.api.test_chat_ai import _ai_env as _ai_env  # noqa: F401 - fixture autouse
from tests.api.test_chat_ai import _ask, _execute, _get_turn, grounded
from tests.api.test_chat_ai import admin_of as admin_of  # noqa: F401 - fixture
from tests.api.test_chat_ai import litellm as litellm  # noqa: F401 - fixture
from tests.api.test_chat_ai import ready as ready  # noqa: F401 - fixture
from tests.api.test_documents import project as project  # noqa: F401 - fixture
from tests.fake_litellm import FakeLiteLLM


def _enable(db: Session) -> None:
    db.add(AppSetting(key="chat_ai_rerank", value=True))
    db.commit()


def _embed_destination(admin: TestClient, value: str) -> None:
    response = admin.put("/api/v1/admin/ai-settings/litellm", json={"fields": {"destination_embed": value}})
    assert response.status_code == 200, response.text


def _answer(client: TestClient, url: str, db: Session) -> tuple[dict[str, object], int]:
    turn = _ask(client, url, "turno-rr-0001", operation="answer", text="luz", scope={"corpus": "all"})
    run = _execute(db, turn["run_id"])
    assert run.status == "succeeded", run.error_message
    return _get_turn(client, url, turn["id"])["ai"], int(turn["id"])


def test_off_by_default_sends_no_embeddings(
    user_client: TestClient, ready: str, db: Session, litellm: FakeLiteLLM
) -> None:
    litellm.answers["answer"] = grounded()
    ai, _ = _answer(user_client, ready, db)
    assert ai["rerank"] is None and not litellm.sent(path="/embeddings")


def test_reranks_with_embeddings_and_records_usage(
    user_client: TestClient, admin_of: TestClient, ready: str, db: Session, litellm: FakeLiteLLM
) -> None:
    _enable(db)
    _embed_destination(admin_of, "local")
    litellm.answers["answer"] = grounded()
    ai, _ = _answer(user_client, ready, db)

    assert ai["rerank"] == "embeddings" and "rerank_failed" not in ai["warnings"]
    assert litellm.sent(path="/embeddings")
    usage = {u.task: u for u in db.scalars(select(AiUsageRecord))}
    assert set(usage) == {"answer", "embed"} and usage["embed"].calls >= 2


def test_unclassified_embed_destination_sends_nothing(
    user_client: TestClient, ready: str, db: Session, litellm: FakeLiteLLM
) -> None:
    _enable(db)
    litellm.answers["answer"] = grounded()
    ai, _ = _answer(user_client, ready, db)
    assert ai["rerank"] == "bm25" and "rerank_unavailable" in ai["warnings"]
    assert not litellm.sent(path="/embeddings")


def test_external_embed_needs_the_project_to_allow_it(
    user_client: TestClient, admin_of: TestClient, ready: str, db: Session, litellm: FakeLiteLLM
) -> None:
    _enable(db)
    _embed_destination(admin_of, "external")
    litellm.answers["answer"] = grounded()
    ai, _ = _answer(user_client, ready, db)
    assert "rerank_unavailable" in ai["warnings"] and not litellm.sent(path="/embeddings")


def test_local_only_folders_are_not_embedded_externally(
    user_client: TestClient,
    admin_of: TestClient,
    ready: str,
    project: dict[str, object],
    db: Session,
    litellm: FakeLiteLLM,
) -> None:
    _enable(db)
    _embed_destination(admin_of, "external")
    project_url = f"/api/v1/projects/{project['id']}/chat-ai"
    assert admin_of.put(project_url, json={"ai_external_allowed": True}).status_code == 200
    assert user_client.put(project_url, json={"ai_local_only_folders": ["2024"]}).status_code == 200
    litellm.answers["answer"] = grounded()
    ai, _ = _answer(user_client, ready, db)

    embedded = str([r.body for r in litellm.sent(path="/embeddings")])
    assert ai["rerank"] == "embeddings"
    assert "Reunión sobre la luz" in embedded and "Importe de la luz" not in embedded


def test_embedding_failure_falls_back_to_bm25(
    user_client: TestClient,
    admin_of: TestClient,
    ready: str,
    db: Session,
    litellm: FakeLiteLLM,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable(db)
    _embed_destination(admin_of, "local")
    litellm.answers["answer"] = grounded()
    handle = litellm.handle

    def _failing(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(500, json={"error": "boom"})
        return handle(request)

    monkeypatch.setattr(litellm, "handle", _failing)
    ai, _ = _answer(user_client, ready, db)
    assert ai["rerank"] == "bm25" and "rerank_failed" in ai["warnings"]
    assert ai["status"] in ("complete", "partial")


def test_fuse_keeps_bm25_rank_for_items_without_vector() -> None:
    # «b» no se embebe (carpeta «sin IA externa»): conserva su puesto de BM25 y no lo adelanta la similitud.
    assert rerank.fuse(["a", "b", "c", "d"], {0: 0.1, 2: 0.2, 3: 0.9}) == ["a", "d", "c", "b"]
    assert rerank.fuse([], {}) == []
    assert rerank.cosine([1.0, 1.0], [1.0, 1.0]) == pytest.approx(1.0)


def test_rerank_k_setting_reaches_the_fusion(
    user_client: TestClient,
    admin_of: TestClient,
    ready: str,
    db: Session,
    litellm: FakeLiteLLM,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F1: ``chat_ai_rerank_k`` es la constante de RRF de la reordenación."""
    from app.domain.chat import rerank

    _enable(db)
    db.add(AppSetting(key="chat_ai_rerank_k", value=10))
    db.commit()
    _embed_destination(admin_of, "local")
    used: list[int] = []
    original = rerank.fuse

    def _spy(items: Any, similarity: Any, *, k: int = rerank.RRF_K) -> Any:
        used.append(k)
        return original(items, similarity, k=k)

    monkeypatch.setattr(rerank, "fuse", _spy)
    litellm.answers["answer"] = grounded()
    _answer(user_client, ready, db)
    assert used == [10]
