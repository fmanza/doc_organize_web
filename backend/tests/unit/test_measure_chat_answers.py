"""Medición de las respuestas con IA (``scripts/measure_chat_answers.py``) con el corpus sintético y LiteLLM falso."""

from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path
from typing import Any

import pytest

from tests.fake_litellm import FakeLiteLLM

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import measure_chat_answers as script  # noqa: E402

KEY = "sk-measure"


def _cite_first(body: dict[str, Any]) -> dict[str, Any]:
    """Cita literalmente el principio de la primera fuente del mensaje (o se abstiene si no hay)."""
    content = "\n".join(str(m.get("content", "")) for m in body["messages"])
    marker = 'id="S1"'
    if marker not in content:
        return {"status": "no_evidence", "claims": [], "gaps": ["nada"], "clarification": None}
    text = content.split(marker, 1)[1].split(">", 1)[1].strip()
    quote = " ".join(text.split()[:6])
    return {
        "status": "complete",
        "claims": [{"text": "Dato", "kind": "documented", "citations": [{"source_id": "S1", "quote": quote}]}],
        "gaps": [],
        "clarification": None,
    }


@pytest.fixture
def litellm(monkeypatch: pytest.MonkeyPatch) -> FakeLiteLLM:
    monkeypatch.setenv("DOC_ORGANIZE_LITELLM_BASE_URL", "https://litellm.example.internal")
    monkeypatch.setenv("DOC_ORGANIZE_LITELLM_VIRTUAL_KEY", KEY)
    return FakeLiteLLM(keys={KEY}, measured_usage=True, answers={"answer": _cite_first}).install(monkeypatch)


def test_synthetic_measurement_writes_only_aggregates(litellm: FakeLiteLLM, tmp_path: Path) -> None:
    out = tmp_path / "answers.json"
    assert script.main(["--synthetic", "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    overall = report["result"]["all"]
    assert overall["queries"] > 0
    assert overall["invalid_citations_published"] == 0
    assert overall["claims"] > 0
    assert 0 < overall["usage"]["calls"] <= len(litellm.requests)
    assert overall["thresholds"]["invalid_citations_published"] is True
    assert set(overall["thresholds"]) == {
        "invalid_citations_published",
        "abstention_unanswerable",
        "expected_cited_recall",
        "removed_or_downgraded",
    }
    text = out.read_text(encoding="utf-8") + out.with_suffix(".md").read_text(encoding="utf-8")
    assert KEY not in text
    assert "litellm.example.internal" not in text


def test_published_invalid_counts_missing_and_unquoted_citations() -> None:
    source = type("S", (), {"kind": "text", "text": "La luz del faro se enciende al anochecer."})()
    good = type("C", (), {"citations": [("S1", "se enciende al anochecer")]})()
    bad = type("C", (), {"citations": [("S1", "no está"), ("S9", "x")]})()
    assert script._published_invalid([good], {"S1": source}) == 0
    assert script._published_invalid([bad], {"S1": source}) == 2


def test_missing_connection_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOC_ORGANIZE_LITELLM_BASE_URL", raising=False)
    monkeypatch.delenv("DOC_ORGANIZE_LITELLM_VIRTUAL_KEY", raising=False)
    with pytest.raises(SystemExit):
        script.connection_from_env("external")


def test_nfc_paths_matches_nfd_names() -> None:
    """Un nombre en NFD (macOS) cuenta como la fuente esperada escrita en NFC."""
    expected = script.nfc_paths(["ENS/Corte de luz día 13.md"])
    cited = script.nfc_paths(["ENS/Corte de luz día 13.md", "otro.md"])
    assert expected & cited == expected


def test_synthetic_measurement_with_rerank_embeds_and_reports_coverage(litellm: FakeLiteLLM, tmp_path: Path) -> None:
    out = tmp_path / "rerank.json"
    assert script.main(["--synthetic", "--rerank", "--destination", "local", "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    overall = report["result"]["all"]
    assert report["rerank"] == "doc-organize-embed"
    assert litellm.sent(path="/embeddings")
    assert overall["expected_supplied_recall"] is not None and overall["retrieve_p95_seconds"] >= 0
    assert "rerank_unavailable" not in overall["warnings"] and "rerank_failed" not in overall["warnings"]


def test_synthetic_measurement_with_stream_reports_first_draft(litellm: FakeLiteLLM, tmp_path: Path) -> None:
    """F1 (M1): con ``--stream`` las respuestas van en streaming y se mide la primera afirmación visible."""
    out = tmp_path / "stream.json"
    assert script.main(["--synthetic", "--stream", "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    overall = report["result"]["all"]
    assert report["stream"] is True
    assert any(r.body.get("stream") for r in litellm.sent())
    first = overall["first_draft_seconds"]
    assert 0 < first["turns"] <= overall["queries"]
    assert 0 <= first["p50"] <= first["p95"] <= overall["latency_seconds"]["p95"]
    assert "Primera afirmación visible" in out.with_suffix(".md").read_text(encoding="utf-8")


def test_without_stream_there_is_no_first_draft(litellm: FakeLiteLLM, tmp_path: Path) -> None:
    out = tmp_path / "plain.json"
    assert script.main(["--synthetic", "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["stream"] is False
    assert report["result"]["all"]["first_draft_seconds"] == {"turns": 0, "p50": None, "p95": None}
    assert not any(r.body.get("stream") for r in litellm.sent())


def test_context_documents_restrict_the_scope(litellm: FakeLiteLLM, tmp_path: Path) -> None:
    """F1, paso 0: con un contexto vacío ningún documento es visible y todas las consultas quedan sin evidencia."""
    out, context = tmp_path / "answers.json", tmp_path / "context.json"
    context.write_text("[]", encoding="utf-8")
    assert script.main(["--synthetic", "--context-documents", str(context), "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["scope"] == "context_current"
    assert report["result"]["all"]["statuses"] == {"no_evidence": report["result"]["all"]["queries"]}
    assert report["result"]["all"]["usage"]["calls"] == 0


def test_context_scope_hides_superseded_and_matches_nfd() -> None:
    visible = script.context_scope(
        [{"path": "ENS/Categorización_v2.pdf", "is_current": None}, {"path": "ENS/Guía_v1.docx", "is_current": False}]
    )
    assert visible(unicodedata.normalize("NFD", "ENS/Categorización_v2.md"), None, None)
    assert not visible("ENS/Guía_v1.md", None, None)


def test_retrieval_only_never_calls_the_answer_model(litellm: FakeLiteLLM, tmp_path: Path) -> None:
    from app.jobs.operations import chat

    original = chat.respond._generate_and_validate
    out = tmp_path / "answers.json"
    assert script.main(["--synthetic", "--retrieval-only", "--per-document", "1", "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["retrieval_only"] is True and report["per_document"] == 1
    overall = report["result"]["all"]
    assert overall["expected_supplied_recall"] > 0
    assert overall["expected_candidate_recall"] >= overall["expected_supplied_recall"]
    assert overall["expected_supplied_or_copy_recall"] >= overall["expected_supplied_recall"]
    assert not litellm.sent("answer")
    assert chat.respond._generate_and_validate is original


def test_round_robin_takes_one_passage_per_document_in_turn() -> None:
    from types import SimpleNamespace

    a1, a2, b1, c1 = (SimpleNamespace(output=o, n=n) for o, n in (("a", 1), ("a", 2), ("b", 1), ("c", 1)))
    ordered = script.order_variant("doc_round_robin")([a1, a2, b1, c1], {})
    assert ordered == [a1, b1, c1, a2]


def test_order_option_restores_the_chat_fusion(litellm: FakeLiteLLM, tmp_path: Path) -> None:
    from app.domain.chat import rerank

    original = rerank.fuse
    out = tmp_path / "answers.json"
    assert script.main(["--synthetic", "--retrieval-only", "--order", "embed", "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["order"] == "embed"
    assert rerank.fuse is original


def test_similarity_thresholds_count_abstentions_and_losses() -> None:
    def row(answerable: bool, top: float | None) -> script._Row:
        return script._Row(
            "dev",
            answerable,
            "partial",
            None,
            0,
            0,
            0,
            0,
            0,
            False,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            False,
            0.0,
            top_similarity=top,
        )

    table = script.similarity_thresholds([row(True, 0.6), row(False, 0.4), row(True, None)])
    assert table["0.5"] == {"unanswerable_abstained": 1, "answerable_lost": 0}
    assert table["0.8"] == {"unanswerable_abstained": 1, "answerable_lost": 1}


def test_citing_a_copy_counts_only_in_the_new_figure() -> None:
    hashes = {"a.md": {"1", "2"}, "copia.md": {"1", "2"}, "otro.md": {"9"}}

    assert script.covered_by_copies({"a.md"}, {"copia.md"}, hashes) == 1
    assert script.covered_by_copies({"a.md"}, {"otro.md"}, hashes) == 0
    # Otra versión, aunque el texto sea casi el mismo, no es una copia.
    assert script.covered_by_copies({"a.md"}, {"copia.md"}, hashes, versions={"a.md": {"copia.md"}}) == 0


def test_version_groups_know_both_output_names() -> None:
    nfd = unicodedata.normalize("NFD", "A/Guía_v1.docx")
    versions = script.version_groups(
        [
            {"path": nfd, "version_group": "guia", "is_current": False},
            {"path": "A/Guía_v2.pdf", "version_group": "guia", "is_current": True},
            {"path": "A/sola.pdf", "version_group": None},
            {"path": "A/vieja.pdf"},  # exportación sin el campo
        ]
    )

    assert versions["A/Guía_v2.md"] == versions["A/Guía_v2.pdf.md"] == {"A/Guía_v1.md", "A/Guía_v1.docx.md"}
    assert "A/sola.md" not in versions and "A/vieja.md" not in versions


@pytest.mark.parametrize(("superseded", "expected"), [([], 1.0), (["corpus/copia.md"], 0.0)])
def test_measurement_reports_both_citation_figures(
    litellm: FakeLiteLLM, tmp_path: Path, superseded: list[str], expected: float
) -> None:
    """El modelo cita la copia y no el original: la cifra de siempre no la cuenta y la nueva sí, salvo que la
    etiqueta diga que es una versión anterior."""
    conversion = tmp_path / "Conversión"
    for name in ("copia", "original"):
        folder = conversion / "corpus"
        folder.mkdir(parents=True, exist_ok=True)
        text = "La lámpara del faro se revisa cada trimestre."
        (folder / f"{name}.md").write_text(f"# Faro\n\n{text}\n", encoding="utf-8")
        chunk = {"text": text, "headings": ["Faro"], "page_numbers": [1]}
        (folder / f"{name}.json").write_text(
            json.dumps({"source_path": f"corpus/{name}.pdf", "chunks": [chunk]}), encoding="utf-8"
        )
    query = {
        "id": "q1",
        "question": "lámpara del faro",
        "expected_sources": ["corpus/original.md"],
        "superseded_sources": superseded,
    }
    queries = tmp_path / "consultas.json"
    queries.write_text(json.dumps({"version": 1, "queries": [query]}), encoding="utf-8")
    out = tmp_path / "answers.json"

    args = ["--conversion", str(conversion), "--queries", str(queries), "--out", str(out)]
    assert script.main(args) == 0

    report = json.loads(out.read_text(encoding="utf-8"))
    overall = report["result"]["all"]
    assert overall["claims"] == 1
    assert overall["expected_cited_recall"] == 0.0
    assert overall["expected_cited_or_copy_recall"] == expected
    assert overall["thresholds"]["expected_cited_recall"] is False  # el umbral sigue con la cifra de siempre
    assert report["copy_versions"] == "solo etiquetas"
    assert "Citadas ellas o una copia" in out.with_suffix(".md").read_text(encoding="utf-8")
