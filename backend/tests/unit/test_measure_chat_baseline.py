"""Script de línea base del chat (fase 11) y arnés de evaluación sobre el corpus sintético."""

from __future__ import annotations

import importlib.util
import json
import unicodedata
from pathlib import Path
from types import ModuleType

import pytest

from app.domain.search.evaluation import EvalQuery, QuerySet, evaluate, ndcg_at, percentile, recall_at
from app.domain.search.index import reindex, search
from tests.chat_corpus import DESCRIPTION, WATERMARK, write_corpus

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "measure_chat_baseline.py"


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("measure_chat_baseline", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_metrics_by_hand() -> None:
    assert recall_at([1, 4], expected=2, k=1) == 0.5
    assert recall_at([], expected=0, k=5) == 0.0
    assert ndcg_at([1], expected=1, k=5) == 1.0
    assert ndcg_at([2], expected=1, k=5) == pytest.approx(1 / 1.5849625, rel=1e-6)
    assert percentile([1.0, 2.0, 3.0, 4.0], 0.5) == 2.5
    assert percentile([], 0.9) == 0.0


def test_evaluate_counts_errors_and_unanswerable() -> None:
    queries = QuerySet(
        queries=[
            EvalQuery(id="a", question="uno", expected_sources=["x.md"], tags=["t"]),
            EvalQuery(id="b", question="dos", expected_sources=["y.md"]),
            EvalQuery(id="c", question="tres", answerable=False),
            EvalQuery(id="d", question="falla", expected_sources=["z.md"]),
        ]
    )

    def retrieve(question: str) -> list[str]:
        if question == "falla":
            raise RuntimeError("caído")
        return {"uno": ["x.md"], "dos": ["w.md", "y.md"], "tres": ["w.md"]}[question]

    report = evaluate(queries, retrieve, ks=(1, 5))

    assert report.answerable == 3 and report.unanswerable == 1 and report.errors == 1
    assert report.recall == {1: pytest.approx(1 / 3), 5: pytest.approx(2 / 3)}
    assert report.mrr == pytest.approx((1 + 0.5 + 0) / 3)
    assert report.unanswerable_with_results == 1
    assert report.by_tag == {"t": {"queries": 1.0, "recall@5": 1.0}}


def test_sources_are_compared_in_nfc() -> None:
    nfd = unicodedata.normalize("NFD", "ENS/Categorización.md")
    queries = QuerySet(queries=[EvalQuery(id="a", question="q", expected_sources=["ENS/Categorización.md"])])

    assert evaluate(queries, lambda _: [nfd]).recall[1] == 1.0


def test_superseded_versions_do_not_count_and_are_reported_when_first() -> None:
    queries = QuerySet(
        queries=[
            EvalQuery(id="a", question="antes", expected_sources=["v5.md"], superseded_sources=["v3.md"]),
            EvalQuery(id="b", question="despues", expected_sources=["v5.md"], superseded_sources=["v3.md"]),
            EvalQuery(id="c", question="solo vieja", expected_sources=["v5.md"], superseded_sources=["v3.md"]),
            EvalQuery(id="d", question="sin versiones", expected_sources=["x.md"]),
        ]
    )
    results = {
        "antes": ["v3.md", "v5.md"],
        "despues": ["v5.md", "v3.md"],
        "solo vieja": ["v3.md"],
        "sin versiones": ["x.md"],
    }

    report = evaluate(queries, lambda q: results[q], ks=(1, 5))

    assert report.recall[1] == pytest.approx(2 / 4)  # la versión antigua nunca es un acierto
    assert report.recall[5] == pytest.approx(3 / 4)
    assert (report.with_superseded, report.superseded_first) == (3, 2)
    assert report.as_dict()["superseded"] == {"queries": 3, "ranked_before_current": 2}


def test_query_set_rejects_unknown_fields() -> None:
    with pytest.raises(ValueError):
        QuerySet.model_validate({"version": 1, "queries": [{"id": "a", "question": "q", "extra": 1}]})


def test_synthetic_corpus_baseline_with_the_current_search(tmp_path: Path) -> None:
    """Línea base de ``/search`` sobre el corpus sintético: todas las formas del §17 se encuentran por palabras."""
    conversion = tmp_path / "Conversión"
    queries = write_corpus(conversion)
    index = tmp_path / "search.db"
    reindex(index, conversion)

    report = evaluate(queries, lambda q: [h.output_path for h in search(index, q, limit=10, offset=0).hits])

    assert report.recall[10] == 1.0 and report.errors == 0
    assert report.unanswerable_with_results == 0


def test_script_builds_a_local_index_for_a_given_conversion_folder(tmp_path: Path) -> None:
    conversion = tmp_path / "Conversión"
    write_corpus(conversion)
    out = tmp_path / "real.json"

    assert (
        _script().main(["--conversion", str(conversion), "--build-index", "--engine", "legacy", "--out", str(out)]) == 0
    )

    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["corpus"] == "proporcionado"
    assert report["search"]["indexed"] == 10 and report["search"]["built_by_script_seconds"] >= 0
    assert "evaluation" not in report["search"]  # sin consultas etiquetadas no hay recall
    assert not list(conversion.rglob("*.db"))  # el índice nunca se escribe junto a las salidas
    assert "Activo 9999" not in out.read_text(encoding="utf-8")


def test_script_reports_only_aggregates(tmp_path: Path) -> None:
    out = tmp_path / "base.json"

    assert _script().main(["--synthetic", "--engine", "legacy", "--out", str(out)]) == 0

    raw = out.read_text(encoding="utf-8") + out.with_suffix(".md").read_text(encoding="utf-8")
    report = json.loads(out.read_text(encoding="utf-8"))
    art = report["artifacts"]
    assert art["documents"] == 10 and art["with_json"] == 9 and art["markdown_without_json"] == 1
    assert art["legacy_absolute_source_path"] == 1 and art["nfd_names"] == 1
    assert art["documents_by_type"] == {"pdf": 6, "pptx": 1, "xlsx": 1, "docx": 1}
    assert art["chunks"]["page_numbers_pct_by_type"]["docx"] == 0.0
    assert art["chunks"]["long_by_type"] == {"xlsx": 1}
    assert art["tables"]["documents_with_triplets"] == 2 and art["toc_chunks"] == 1
    assert art["image_descriptions"] == {"total": 1, "inside_text": 1, "language": {"en": 1}}
    assert art["markdown"]["markers"] == {"image": 1, "formula": 1}
    assert art["repeated"][">30c x5"]["documents_pct"] > 0
    assert report["thresholds"]["window_tokens"] in (256, 384, 512, 768, 1024)
    assert report["search"]["schema_version"] == 2 and report["search"]["degraded_no_source"] == 2
    assert report["search"]["evaluation"]["recall"]["@10"] == 1.0
    assert report["trigram"]["measured"] is True
    assert report["search"]["latency_probe"]["measured"] is True
    # Privacidad: ni texto, ni títulos, ni rutas, ni preguntas del corpus.
    for secret in (WATERMARK, DESCRIPTION, "Licencias", "corpus/", "presupuesto", "PR-SEG-004", "adjuntos", "nas."):
        assert secret not in raw


def test_script_measures_the_passage_index_with_only_aggregates(tmp_path: Path) -> None:
    """Fase 12: el motor por omisión es el índice de pasajes del chat, construido fuera de ``Conversión/``."""
    out = tmp_path / "pasajes.json"

    assert _script().main(["--synthetic", "--out", str(out)]) == 0

    raw = out.read_text(encoding="utf-8") + out.with_suffix(".md").read_text(encoding="utf-8")
    passages = json.loads(out.read_text(encoding="utf-8"))["passages"]
    assert passages["engine"] == "passages" and passages["documents"] == 9
    assert passages["not_indexed"] == {"no_json": 1}  # el Markdown sin JSON no se indexa (D2)
    assert passages["bytes_per_document"] > 0
    assert passages["evaluation"]["recall"]["@10"] == 1.0
    assert passages["evaluation_dev"]["queries"] >= 1
    for secret in (WATERMARK, DESCRIPTION, "Licencias", "corpus/", "presupuesto", "PR-SEG-004", "adjuntos", "nas."):
        assert secret not in raw
