"""Partes de un resumen o un análisis a la vez (``jobs/operations/chat/parts.py``): orden, llamadas reservadas, uso y
borrador. Con hilos reales y esperas controladas, sin modelo."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.integrations.doc_organize import answer as library
from app.integrations.doc_organize.ai import AiConnection
from app.jobs.context import JobCancelled
from app.jobs.operations.chat.generate import _Checked
from app.jobs.operations.chat.parts import _OrderedDraft, _run_parts
from app.jobs.operations.chat.state import _OutOfCalls, _State, _TurnFailed

WAIT = 10.0


def _state(tmp_path: Path, max_calls: int = 20) -> _State:
    ctx = SimpleNamespace(settings=None, run_id="r", cancelled=False, progress=lambda *_: None, workdir=tmp_path)
    connection = AiConnection(family="litellm", values={}, timeout_s=5, retries=0)
    return _State(cast(Any, ctx), connection, max_calls, time.monotonic() + 60, model="alias")


def _checked(number: int) -> _Checked:
    answer = library.Answer(status="complete", gaps=(str(number),))
    return _Checked([], library.Validation(status="complete", checks=(), answer=answer), 0, 0, False)


def _numbers(results: list[tuple[int, _Checked | None]]) -> list[tuple[int, str | None]]:
    return [(part, checked.validation.answer.gaps[0] if checked else None) for part, checked in results]


def _spend(state: _State, calls: int = 1) -> None:
    for _ in range(calls):
        state._count()
    state.prompt_tokens += 10 * calls


@pytest.mark.parametrize("parallel", [1, 3])
def test_results_come_in_order_and_usage_adds_up(tmp_path: Path, parallel: int) -> None:
    state = _state(tmp_path)

    def work(own: _State, part: int) -> _Checked:
        time.sleep(0.03 * (3 - part % 3))  # las últimas de cada tanda acaban antes
        _spend(own)
        return _checked(part)

    results = list(_run_parts(state, range(7), work, parallel=parallel))

    assert _numbers(results) == [(n, str(n)) for n in range(7)]
    assert state.calls == 7 and state.prompt_tokens == 70


def test_parts_really_overlap_up_to_the_limit(tmp_path: Path) -> None:
    together = threading.Barrier(3)
    lock = threading.Lock()
    running: list[int] = [0, 0]

    def work(own: _State, part: int) -> _Checked:
        with lock:
            running[0] += 1
            running[1] = max(running)
        together.wait(WAIT)  # sin tres a la vez, falla
        with lock:
            running[0] -= 1
        return _checked(part)

    assert len(list(_run_parts(_state(tmp_path), range(6), work, parallel=3))) == 6
    assert running[1] == 3


@pytest.mark.parametrize("max_calls", [1, 2, 3, 5, 6])
def test_in_flight_calls_never_exceed_the_budget(tmp_path: Path, max_calls: int) -> None:
    """Cada parte quiere tres peticiones (más que su reserva): salen como mucho las del turno."""
    state = _state(tmp_path, max_calls)
    sent: list[int] = []

    def work(own: _State, part: int) -> _Checked:
        for _ in range(3):
            own._count()
            sent.append(part)
            time.sleep(0.005)
        return _checked(part)

    results = list(_run_parts(state, range(8), work, parallel=4))

    assert len(sent) == state.calls <= max_calls
    assert results[-1][1] is None
    assert [part for part, _ in results] == list(range(len(results)))


def test_unused_reservations_go_back_to_the_next_parts(tmp_path: Path) -> None:
    state = _state(tmp_path, 6)

    def work(own: _State, part: int) -> _Checked:
        _spend(own)
        return _checked(part)

    results = list(_run_parts(state, range(8), work, parallel=4))

    # Seis llamadas de una petición cada una: seis partes, aunque se aparten de dos en dos.
    assert _numbers(results) == [*((n, str(n)) for n in range(6)), (6, None)]


def test_a_failed_part_stops_launching_and_counts_what_was_sent(tmp_path: Path) -> None:
    state = _state(tmp_path)
    started: list[int] = []
    second = threading.Event()

    def work(own: _State, part: int) -> _Checked:
        started.append(part)
        _spend(own)
        if part == 0:
            second.wait(WAIT)
            raise _TurnFailed("ai_auth")
        second.set()
        time.sleep(0.05)
        return _checked(part)

    with pytest.raises(_TurnFailed, match="ai_auth"):
        list(_run_parts(state, range(50), work, parallel=2))

    assert state.calls == len(started) < 50


def test_cancelling_reports_the_usage_of_every_part(tmp_path: Path) -> None:
    state = _state(tmp_path)
    both = threading.Barrier(2)

    def work(own: _State, part: int) -> _Checked:
        _spend(own)
        both.wait(WAIT)
        if part == 0:
            raise JobCancelled()
        return _checked(part)

    with pytest.raises(JobCancelled) as raised:
        list(_run_parts(state, range(2), work, parallel=2))

    assert raised.value.result is not None
    assert raised.value.result.stored()["calls"] == 2


def test_out_of_calls_still_delivers_the_parts_already_launched(tmp_path: Path) -> None:
    second = threading.Event()

    def work(own: _State, part: int) -> _Checked:
        if part == 0:
            second.wait(WAIT)
            raise _OutOfCalls()
        second.set()
        return _checked(part)

    results = list(_run_parts(_state(tmp_path), range(2), work, parallel=2))

    assert _numbers(results) == [(0, None), (1, "1")]


# --- borrador ---------------------------------------------------------------------------------------------------------


def _draft() -> tuple[list[list[str]], _OrderedDraft, Callable[[int], Callable[[list[str]], None]]]:
    seen: list[list[str]] = []
    draft = _OrderedDraft(seen.append)
    return seen, draft, draft.part


def test_draft_holds_later_parts_until_their_turn() -> None:
    seen, draft, part = _draft()

    part(1)(["segunda a medias"])
    assert seen == []  # la primera no ha escrito nada: no se ve la segunda
    part(0)(["primera a medias"])
    part(1)(["segunda", "tercera"])
    assert seen == [["primera a medias"]]
    draft.finish(0, ["primera"])
    assert seen[-1] == ["primera", "segunda", "tercera"]
    draft.finish(1, ["segunda"])
    part(2)(["cuarta"])
    assert seen[-1] == ["primera", "segunda", "cuarta"]


def test_draft_keeps_the_last_claims() -> None:
    seen, draft, part = _draft()
    draft.finish(0, [f"parte {i}" for i in range(library.MAX_DRAFT_CLAIMS)])

    part(1)(["nueva"])

    assert len(seen[0]) == library.MAX_DRAFT_CLAIMS and seen[0][-1] == "nueva" and seen[0][0] == "parte 1"
