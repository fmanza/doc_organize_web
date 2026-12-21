"""Análisis exhaustivo del chat (F3): estimación sin IA, cola ``analysis``, recorrido por documentos y cobertura."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import AppSetting, Run
from app.jobs import queue, runner
from tests.api.test_chat_ai import _ai_env, _get_turn, admin_of, grounded, litellm, ready  # noqa: F401 - fixtures
from tests.api.test_documents import project  # noqa: F401 - fixture
from tests.fake_litellm import FakeLiteLLM

ALL = {"corpus": "all"}


def _enable(db: Session, **extra: Any) -> None:
    db.add(AppSetting(key="chat_analysis_enabled", value=True))
    for key, value in extra.items():
        db.add(AppSetting(key=key, value=value))
    db.commit()


def _run(db: Session, run_id: str) -> Run:
    assert queue.claim_next(db, "worker-analysis-test", ("analysis",)) == run_id
    runner.main(run_id)
    db.expire_all()
    run = db.get(Run, run_id)
    assert run is not None
    return run


def test_analysis_is_off_by_default(user_client: TestClient, ready: str) -> None:  # noqa: F811
    response = user_client.post(f"{ready}/analysis/estimate", json={"text": "luz", "scope": ALL})

    assert response.status_code == 403 and response.json()["code"] == "chat_analysis_disabled"


def test_estimate_counts_candidates_without_calling_the_model(
    user_client: TestClient,
    ready: str,  # noqa: F811
    db: Session,
    litellm: FakeLiteLLM,  # noqa: F811
) -> None:
    _enable(db)

    words = user_client.post(f"{ready}/analysis/estimate", json={"text": "portal", "scope": ALL}).json()
    whole = user_client.post(f"{ready}/analysis/estimate", json={"text": "portal", "scope": ALL, "whole_scope": True})

    assert words["can_run"] and words["documents"] == 1 and words["calls"] == 1 and words["over"] == []
    assert words["items"][0]["output"].endswith("acta.md") and words["destination"] == "local"
    assert whole.status_code == 200 and whole.json()["documents"] > words["documents"]
    assert litellm.sent("answer") == []


def test_estimate_over_budget_blocks_the_launch(
    user_client: TestClient,
    ready: str,  # noqa: F811
    db: Session,
) -> None:
    _enable(db, chat_analysis_max_passages=1)
    body = {"text": "luz", "scope": ALL}

    estimated = user_client.post(f"{ready}/analysis/estimate", json=body).json()
    launched = user_client.post(f"{ready}/analysis", json={**body, "client_turn_id": "analisis-grande"})

    assert not estimated["can_run"] and estimated["over"] == ["passages"]
    assert launched.status_code == 422 and launched.json()["code"] == "chat_analysis_too_large"


def test_analysis_goes_through_every_candidate_and_records_coverage(
    user_client: TestClient,
    ready: str,  # noqa: F811
    db: Session,
    litellm: FakeLiteLLM,  # noqa: F811
) -> None:
    _enable(db)
    litellm.answers["answer"] = grounded()
    estimated = user_client.post(f"{ready}/analysis/estimate", json={"text": "luz", "scope": ALL}).json()

    created = user_client.post(f"{ready}/analysis", json={"text": "luz", "scope": ALL, "client_turn_id": "analisis-1"})
    assert created.status_code == 202, created.text
    turn = created.json()
    assert turn["operation"] == "analyze" and db.get(Run, turn["run_id"]).queue == "analysis"  # type: ignore[union-attr]

    run = _run(db, turn["run_id"])
    stored = _get_turn(user_client, ready, turn["id"])

    assert run.status == "succeeded", run.error_message
    ai = stored["ai"]
    assert ai["prompt_version"] == "analysis_v2" and ai["claims"]
    coverage = ai["analysis"]
    assert coverage["documents"] == {"done": estimated["documents"], "total": estimated["documents"]}
    assert coverage["elements"] == len(ai["claims"])
    sent = litellm.sent("answer")
    assert len(sent) == estimated["calls"]
    assert "Que la fuente nombre el" in sent[0].body["messages"][1]["content"]
    # El análisis pide hasta 20 elementos por llamada (el chat, 8).
    assert sent[0].body["response_format"]["json_schema"]["schema"]["properties"]["claims"]["maxItems"] == 20


def test_analysis_out_of_calls_is_partial(
    user_client: TestClient,
    ready: str,  # noqa: F811
    db: Session,
    litellm: FakeLiteLLM,  # noqa: F811
) -> None:
    _enable(db, chat_analysis_max_calls=10)
    litellm.answers["answer"] = grounded()
    created = user_client.post(f"{ready}/analysis", json={"text": "luz", "scope": ALL, "client_turn_id": "analisis-2"})
    # Solo queda una llamada: el primer documento se recorre y el resto no.
    from app.jobs.operations import chat as chat_op

    original = chat_op.state._State.call
    calls = {"n": 0}

    def limited(self: Any, *args: Any, **kwargs: Any) -> Any:
        if calls["n"] >= 1:
            raise chat_op.state._OutOfCalls()
        calls["n"] += 1
        return original(self, *args, **kwargs)

    chat_op.state._State.call = limited  # type: ignore[method-assign]
    try:
        run = _run(db, created.json()["run_id"])
    finally:
        chat_op.state._State.call = original  # type: ignore[method-assign]
    ai = _get_turn(user_client, ready, created.json()["id"])["ai"]

    assert run.status == "succeeded", run.error_message
    assert ai["status"] == "partial" and "analysis_budget" in ai["warnings"]
    assert ai["analysis"]["documents"]["done"] < ai["analysis"]["documents"]["total"]
