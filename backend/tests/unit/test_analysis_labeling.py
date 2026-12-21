"""Etiquetado y medición del análisis exhaustivo (``scripts/analysis_labeling.py``, F3) con el corpus sintético."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook

from tests.chat_corpus import write_corpus
from tests.fake_litellm import FakeLiteLLM

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import analysis_labeling as script  # noqa: E402

KEY = "sk-analysis-labeling"
SOURCE = re.compile(r'<fuente id="(\w+)"[^>]*>\n(.*?)\n</fuente>', re.DOTALL)


def _cite_each(body: dict[str, Any]) -> dict[str, Any]:
    """Un elemento por fuente del mensaje, con el principio de su texto como cita literal."""
    content = "\n".join(str(m.get("content", "")) for m in body["messages"])
    claims = [
        {
            "text": f"Elemento de {sid}",
            "kind": "documented",
            "citations": [{"source_id": sid, "quote": " ".join(text.split()[:5])}],
        }
        for sid, text in SOURCE.findall(content)
    ]
    status = "complete" if claims else "no_evidence"
    return {"status": status, "claims": claims[:20], "gaps": [], "clarification": None}


@pytest.fixture
def litellm(monkeypatch: pytest.MonkeyPatch) -> FakeLiteLLM:
    monkeypatch.setenv("DOC_ORGANIZE_LITELLM_BASE_URL", "https://litellm.example.internal")
    monkeypatch.setenv("DOC_ORGANIZE_LITELLM_VIRTUAL_KEY", KEY)
    return FakeLiteLLM(keys={KEY}, measured_usage=True, answers={"answer": _cite_each}).install(monkeypatch)


def test_candidates_then_measure_with_marks(litellm: FakeLiteLLM, tmp_path: Path) -> None:
    conversion = tmp_path / "Conversión"
    write_corpus(conversion)
    book = tmp_path / "etiquetado_analisis.xlsx"
    workbook = script._workbook(book)
    workbook[script.REQUESTS_SHEET].append(["a1", "presupuesto mantenimiento", "no", None])
    workbook.save(book)
    common = ["--workbook", str(book), "--conversion", str(conversion)]

    assert script.main(["candidates", *common]) == 0
    sheet = load_workbook(book)[script.PASSAGES_SHEET]
    rows = list(sheet.iter_rows(min_row=2, values_only=True))
    assert rows and all(row[0] == "a1" for row in rows)
    # Marca: el primer pasaje contiene elementos; el resto, no.
    for index, _row in enumerate(rows, start=2):
        sheet.cell(index, 6, "sí" if index == 2 else "no")
    sheet.parent.save(book)
    assert script.main(["candidates", *common]) == 0  # conserva las marcas
    assert load_workbook(book)[script.PASSAGES_SHEET].cell(2, 6).value == "sí"

    out = tmp_path / "informe.json"
    assert script.main(["measure", *common, "--destination", "local", "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))

    summary = report["summary"]
    assert summary["requests"] == 1 and summary["errors"] == 0 and summary["invalid_published"] == 0
    assert summary["coverage"] == 1.0 and summary["calls"] >= 1
    row = report["requests"][0]
    assert row["expected"] == 1 and row["judged"] >= 1 and row["documents"]["done"] == row["documents"]["total"]
    # Solo cifras: ni la petición ni el corpus en el informe.
    assert "presupuesto" not in out.read_text(encoding="utf-8")
