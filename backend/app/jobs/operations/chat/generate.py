"""Generación con el modelo y validación de las citas, con un reintento como mucho."""

from __future__ import annotations

import time
from dataclasses import dataclass

from app.domain.chat import answer as compose
from app.domain.chat.answer import ClaimView, ContextSource
from app.integrations.doc_organize import answer as library
from app.jobs.operations.chat.state import _OutOfCalls, _State

# --- validación común -----------------------------------------------------------------------------------------------


@dataclass
class _Checked:
    claims: list[ClaimView]
    validation: library.Validation
    removed: int
    downgraded: int
    retried: bool
    other_version: int = 0


def _generate_and_validate(
    state: _State,
    messages: list[dict[str, str]],
    sources: list[ContextSource],
    *,
    compare: bool = False,
    soft: bool = False,
    stream: bool = False,
) -> _Checked:
    """Genera, valida y, si hace falta y quedan llamadas, reintenta **una** vez con la lista de citas que no valen.
    Con ``stream`` las dos llamadas dejan su borrador en el turno mientras se escriben."""
    state.phase("generate")
    generation = state.call(messages, soft=soft, stream=stream)
    return _validate(state, messages, sources, generation.answer, compare=compare, stream=stream)


def _validate(
    state: _State,
    messages: list[dict[str, str]],
    sources: list[ContextSource],
    answer: library.Answer,
    *,
    compare: bool = False,
    stream: bool = False,
) -> _Checked:
    """Valida ``answer`` contra ``sources`` y, si hace falta y quedan llamadas, reintenta **una** vez con ``messages``
    y la lista de citas que no valen."""
    state.phase("validate")
    source_texts = [s.as_source() for s in sources]
    validation = library.validate(answer, source_texts)
    retried = False
    if compose.needs_retry(validation) and state.calls < state.max_calls and time.monotonic() < state.deadline:
        state.phase("generate")
        retry = compose.retry_messages(messages, answer, validation)
        try:
            second = state.call(retry, soft=True, stream=stream)
        except _OutOfCalls:
            second = None
        state.phase("validate")
        if second is not None:
            validation = library.validate(second.answer, source_texts)
            retried = True
    kinds = {s.source_id: s.kind for s in sources}
    claims, other_version = compose.kept_claims(validation, kinds, compare=compare)
    removed = sum(1 for c in validation.checks if c.outcome == "removed") + other_version
    downgraded = sum(1 for c in validation.checks if c.outcome == "downgraded")
    return _Checked(claims, validation, removed, downgraded, retried, other_version)


def _coverage_warnings(reasons: list[str]) -> list[str]:
    """Avisos de cobertura que impiden una respuesta ``complete`` (puerta 4): documentos sin indexar, truncados, de
    cobertura desconocida o índice en reconstrucción."""
    return [f"coverage:{reason}" for reason in reasons]
