"""Resumen y análisis con partes a la vez (``chat_ai_parallel_calls``), con el runner real y LiteLLM falso: el mismo
resultado que en serie, cada cita en su fuente y nunca más llamadas que las del turno."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import AppSetting, ChatTurnSource, User
from app.integrations.doc_organize import answer as library_answer
from app.integrations.doc_organize.answer import normalize
from tests.api.test_chat_ai import (  # noqa: F401 - fixtures
    _ai_env,
    _conversation,
    _destination,
    _get_turn,
    _index,
    _sources,
    _spy_drafts,
    _summarize,
    _write_output,
    admin_of,
    conversion,
    grounded,
    litellm,
)
from tests.api.test_chat_analysis import ALL, _enable, _run
from tests.api.test_documents import project  # noqa: F401 - fixture
from tests.fake_litellm import FakeLiteLLM

PARTS = 6


@pytest.fixture
def long_doc(
    user_client: TestClient,
    admin_of: TestClient,  # noqa: F811
    project: dict[str, object],  # noqa: F811
    db: Session,
    migrated: Settings,
) -> str:
    """Un documento de seis secciones con un texto distinto en cada una: citar la fuente de otra parte no vale."""
    root = conversion(migrated)
    words = " ".join(f"palabra{i}" for i in range(60))
    _write_output(root, "2025/informe.md", f"# Informe\n\n{words}", "informe.pdf", sections=PARTS)
    _index(migrated, project)
    _destination(admin_of, "local")
    db.add(AppSetting(key="chat_ai_max_passages", value=1))
    db.commit()
    return _conversation(user_client, project)


def _parallel(db: Session, value: int = 4, **extra: Any) -> None:
    db.add_all([AppSetting(key=k, value=v) for k, v in {"chat_ai_parallel_calls": value, **extra}.items()])
    db.commit()


class _Overlap:
    """Respuesta que tarda, menos cuanto más tarde llega la parte, y anota cuántas hubo a la vez."""

    def __init__(self, inner: Callable[[dict[str, Any]], dict[str, Any] | httpx.Response]) -> None:
        self._inner = inner
        self._lock = threading.Lock()
        self._now = 0
        self.most = 0

    def __call__(self, body: dict[str, Any]) -> dict[str, Any] | httpx.Response:
        with self._lock:
            self._now += 1
            self.most = max(self.most, self._now)
        number = min(int(sid[1:]) for sid in _sources(body))
        time.sleep(0.05 * max(1, PARTS - number))
        try:
            return self._inner(body)
        finally:
            with self._lock:
                self._now -= 1


def _assert_citations_match(db: Session, turn: dict[str, Any], litellm: FakeLiteLLM) -> None:  # noqa: F811
    """Cada cita publicada está, literal, en el texto que se envió con ese identificador; ninguno se envió con dos
    textos distintos."""
    texts: dict[str, set[str]] = {}
    for request in litellm.sent("answer"):
        for sid, text in _sources(request.body).items():
            texts.setdefault(sid, set()).add(text)
    assert texts and all(len(found) == 1 for found in texts.values())
    cited = 0
    for claim in turn["ai"]["claims"]:
        for citation in claim["citations"]:
            sid, quote = citation["source_id"], citation["quote"]
            assert claim["text"].endswith(sid)  # el modelo falso dice de qué fuente sale cada afirmación
            assert quote and normalize(quote) in normalize(next(iter(texts[sid])))
            cited += 1
    assert cited
    stored = db.scalars(select(ChatTurnSource).where(ChatTurnSource.turn_id == turn["id"])).all()
    assert len({source.source_id for source in stored}) == len(stored)


def _comparable(turn: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in turn["ai"].items() if key not in {"phases_ms", "seconds"}}


def test_parallel_summary_is_the_same_as_the_serial_one(
    user_client: TestClient,
    long_doc: str,
    db: Session,
    litellm: FakeLiteLLM,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    serial_calls = _Overlap(grounded())
    litellm.answers["answer"] = serial_calls
    run, serial = _summarize(user_client, long_doc, db)
    assert run.status == "succeeded", run.error_message
    assert serial_calls.most == 1  # apagado por defecto
    _assert_citations_match(db, serial, litellm)

    _parallel(db)
    litellm.requests.clear()
    library_answer.clear_window_cache()
    calls = _Overlap(grounded())
    litellm.answers["answer"] = calls
    seen = _spy_drafts(monkeypatch)
    second = _turn_url(user_client, long_doc)
    run, parallel = _summarize(user_client, second, db)

    assert run.status == "succeeded", run.error_message
    assert calls.most > 1
    assert _comparable(parallel) == _comparable(serial)
    _assert_citations_match(db, parallel, litellm)
    # El borrador crece en orden: siempre es un principio de la lista final (la última, quizá a medias).
    final = [f"Dato de S{n}" for n in range(1, PARTS + 1)]
    assert seen and all(draft[:-1] == final[: len(draft) - 1] for draft in seen)
    assert all(final[len(draft) - 1].startswith(draft[-1]) for draft in seen)


def _turn_url(client: TestClient, conversation: str) -> str:
    """Otra conversación del mismo proyecto (el identificador de turno no se puede repetir en la misma)."""
    base = conversation.rsplit("/", 1)[0]
    response = client.post(base, json={})
    assert response.status_code == 201, response.text
    return f"{base}/{response.json()['id']}"


def test_parallel_summary_never_goes_over_the_calls_of_the_turn(
    user_client: TestClient,
    long_doc: str,
    db: Session,
    litellm: FakeLiteLLM,  # noqa: F811
) -> None:
    """Todas las respuestas piden reintento de validación: dos peticiones por parte y cinco llamadas en el turno."""
    _parallel(db, chat_ai_max_calls=5)
    litellm.answers["answer"] = _Overlap(grounded(invent=True))

    run, stored = _summarize(user_client, long_doc, db)

    assert run.status == "succeeded", run.error_message
    assert len(litellm.sent("answer")) == stored["ai"]["usage"]["calls"] <= 5
    assert stored["ai"]["status"] == "partial" and "summary_budget" in stored["ai"]["warnings"]


def test_parallel_summary_fails_with_the_error_of_the_service(
    user_client: TestClient,
    long_doc: str,
    db: Session,
    litellm: FakeLiteLLM,  # noqa: F811
) -> None:
    _parallel(db, 2)
    litellm.answers["answer"] = lambda _: httpx.Response(401, json={"error": "invalid key"})

    run, stored = _summarize(user_client, long_doc, db)

    assert run.status == "failed" and run.error_code == "ai_auth"
    assert stored["state"] == "error" and len(litellm.sent("answer")) <= 2


def test_parallel_analysis_is_the_same_as_the_serial_one(
    user_client: TestClient,
    long_doc: str,
    db: Session,
    migrated: Settings,
    project: dict[str, object],  # noqa: F811
    user: User,
    litellm: FakeLiteLLM,  # noqa: F811
) -> None:
    del user
    _write_output(conversion(migrated), "2025/acta.md", "# Acta\n\npalabra1 en el acta", "acta.pdf", sections=2)
    _index(migrated, project)
    _enable(db)
    turns = []
    for number, parallel in enumerate((1, 3)):
        if parallel > 1:
            _parallel(db, parallel)
        litellm.requests.clear()
        library_answer.clear_window_cache()
        calls = _Overlap(grounded())
        litellm.answers["answer"] = calls
        body = {"text": "palabra1", "scope": ALL, "client_turn_id": f"analisis-{number}"}
        created = user_client.post(f"{long_doc}/analysis", json=body)
        assert created.status_code == 202, created.text
        run = _run(db, created.json()["run_id"])
        assert run.status == "succeeded", run.error_message
        turn = _get_turn(user_client, long_doc, created.json()["id"])
        _assert_citations_match_merged(turn, litellm)
        assert (calls.most > 1) is (parallel > 1)
        turns.append(turn)

    serial, together = turns
    assert serial["ai"]["analysis"]["documents"] == {"done": 2, "total": 2}
    assert _comparable(together) == _comparable(serial)


def _assert_citations_match_merged(turn: dict[str, Any], litellm: FakeLiteLLM) -> None:  # noqa: F811
    texts = {sid: text for request in litellm.sent("answer") for sid, text in _sources(request.body).items()}
    citations = [c for claim in turn["ai"]["claims"] for c in claim["citations"]]
    assert citations
    assert all(normalize(c["quote"]) in normalize(texts[c["source_id"]]) for c in citations)
