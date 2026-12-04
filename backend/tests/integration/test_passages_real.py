"""Chat documental, fase 12: del escaneo real al índice de pasajes (fuera del CI: ``-m integration``).

Mismos PDF sintéticos que ``test_pdf_coverage_real.py`` (fase 11), convertidos con el escaneo real a través de la capa
anticorrupción y luego indexados como en el worker, con el recuento de páginas de pypdfium2 bajo el cerrojo de Docling
(G67):

| Caso | Exigido |
|---|---|
| Nativo sin OCR | Cobertura completa (2 de 2 páginas) y cada código, encontrado como código, en su página |
| Escaneado sin OCR | No indexado («sin texto» o «solo imágenes»), contado aparte: nunca un documento sin información |
| Mixto con OCR automático | Cobertura completa y la página escaneada encontrable |

Necesita los modelos de Docling y de OCR en ``DOW_MODELS_DIR``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.domain.passages.query import search_passages
from app.domain.passages.store import UpdateStats, update
from app.integrations.doc_organize import ScanRequest, run_scan
from app.integrations.doc_organize.conversion_json import read_conversion_json
from app.integrations.doc_organize.pages import count_pdf_pages
from app.jobs.operations.search_index import original_in
from tests.integration.test_pdf_coverage_real import CODES, models_dir, pdfs  # noqa: F401 - fixtures

pytestmark = pytest.mark.integration


def _scan_and_index(tmp_path: Path, files: list[Path], models: Path, *, use_ocr: bool) -> tuple[Path, UpdateStats]:
    source = tmp_path / "origen"
    source.mkdir()
    for pdf in files:
        (source / pdf.name).write_bytes(pdf.read_bytes())
    outputs = tmp_path / "salidas"
    outputs.mkdir()
    request = ScanRequest(
        folders=[source],
        output_root=outputs,
        state_root=tmp_path / "estado",
        models_dir=models,
        use_ocr=use_ocr,
    )
    outcome = run_scan(request, on_progress=lambda _: None, is_cancelled=lambda: False)
    assert outcome.summary["conversion_errors"] == 0, outcome.failures
    produced = sorted(outputs.rglob("*.json"))
    assert len(produced) == len(files), "el escaneo no dejó un JSON por documento"
    conversion = next((p for p in outputs.rglob("*") if p.is_dir() and p.name.startswith("Conversi")), outputs)

    def pages(_folder: str, source_path: str) -> int | None:
        original = original_in(source, source_path)
        return count_pdf_pages(original) if original is not None else None

    state = tmp_path / "estado_web"
    stats = update(state, conversion, folders=[], read_json=read_conversion_json, page_counter=pages)
    return state, stats


def _pages_of(state: Path, code: str) -> list[int]:
    result = search_passages(state, code, mode="code", limit=10, offset=0)
    assert result.total == 1, f"{code}: {result.total} documentos"
    return result.hits[0].page_numbers


def test_native_pdf_has_complete_coverage_and_codes_in_their_page(
    tmp_path: Path,
    pdfs: dict[str, Path],  # noqa: F811
    models_dir: Path,  # noqa: F811
) -> None:
    state, stats = _scan_and_index(tmp_path, [pdfs["nativo"], pdfs["escaneado"]], models_dir, use_ocr=False)

    assert stats.documents == 1 and stats.unknown_coverage == 0
    assert _pages_of(state, CODES[0]) == [1]
    assert _pages_of(state, CODES[1]) == [2]
    # El escaneado sin OCR no tiene texto: no se indexa y se cuenta con su motivo (§8.4.3).
    assert sum(stats.not_indexed.get(reason, 0) for reason in ("empty", "visual")) == 1


def test_mixed_pdf_with_automatic_ocr_is_fully_covered(
    tmp_path: Path,
    pdfs: dict[str, Path],  # noqa: F811
    models_dir: Path,  # noqa: F811
) -> None:
    state, stats = _scan_and_index(tmp_path, [pdfs["mixto"]], models_dir, use_ocr=True)

    assert stats.documents == 1 and stats.unknown_coverage == 0 and not stats.not_indexed
    assert _pages_of(state, CODES[0]) == [1]
    assert _pages_of(state, CODES[1]) == [2]
