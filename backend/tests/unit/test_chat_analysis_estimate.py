"""Estimación del análisis exhaustivo (F3): llamadas por documento y topes."""

from __future__ import annotations

from app.domain.chat import analysis
from app.domain.passages.query import CandidateDocument


def _doc(passages: int, chars: int) -> CandidateDocument:
    return CandidateDocument("a.md", "A", None, passages, chars, truncated=False, unknown_coverage=False)


def test_calls_follow_passages_or_tokens_whichever_needs_more() -> None:
    assert analysis.calls_for(_doc(1, 100), budget_tokens=4000, max_passages=12) == 1
    assert analysis.calls_for(_doc(25, 100), budget_tokens=4000, max_passages=12) == 3
    assert analysis.calls_for(_doc(2, 35_000), budget_tokens=4000, max_passages=12) == 3
