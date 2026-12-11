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


def test_merge_elements_keeps_citations_of_repeated_elements() -> None:
    from app.domain.chat.analysis import merge_elements
    from app.domain.chat.answer import ClaimView

    a = ClaimView("Norma X", "inferred", [("p1", None)], True, "v")
    b = ClaimView("norma  x", "documented", [("p2", None), ("p1", None)], True, "v")
    c = ClaimView("Norma Y", "documented", [("p3", None)], True, "v")
    merged = merge_elements([[a], [b, c]])
    assert [m.text for m in merged] == ["Norma X", "Norma Y"]
    assert merged[0].citations == [("p1", None), ("p2", None)]
    assert merged[0].kind == "documented"
