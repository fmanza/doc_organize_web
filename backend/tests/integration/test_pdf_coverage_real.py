"""Chat documental, fase 11: repite el §2.6 del prompt con el wheel de ``uv.lock`` (fuera del CI: ``-m integration``).

PDF sintéticos generados por el test: **nativo** de dos páginas (PDF escrito a mano, Helvetica, un código único y una
tabla por página), **escaneado** (cada página renderizada con pypdfium2 a 200 ppp y guardada como imagen con Pillow,
sin capa de texto) y **mixto** (página 1 nativa y 2 escaneada, con ``import_pages``). Se convierten con el escaneo real
a través de la capa anticorrupción (``run_scan``), como en producción:

| Caso | Exigido |
|---|---|
| Nativo sin OCR (con y sin imágenes) | Los dos códigos y la tabla, con su página |
| Escaneado sin OCR | ``success`` sin texto: cero fragmentos (la limitación que el chat debe declarar) |
| Escaneado con OCR | Los dos códigos, páginas 1 y 2 |
| Mixto automático con OCR | Los dos códigos, páginas 1 y 2 (G51, doc_organize ≥ 2.15.1) |

El caso «mixto con OCR explícito en el conversor» del §2.6 no se puede pedir desde la web (no hay opción de forzar el
OCR); lo cubre la librería en ``tests/integration/test_mixed_pdf_ocr.py``. Las versiones usadas y el resultado quedan
en ``build/logs/chat_pdf_coverage.json``. Necesita los modelos de Docling y de OCR en ``DOW_MODELS_DIR``.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import pytest

from app.integrations.doc_organize import ScanRequest, run_scan

pytestmark = pytest.mark.integration

CODES = ("CHATCOD-P1-7Q3K", "CHATCOD-P2-9X4M")
LOG = Path(__file__).resolve().parents[3] / "build" / "logs" / "chat_pdf_coverage.json"
_RESULTS: dict[str, Any] = {}


def _page_stream(page: int) -> bytes:
    lines = [
        (72, 760, 18, f"Informe sintetico - pagina {page}"),
        (72, 720, 12, f"Codigo unico: {CODES[page - 1]}"),
        (72, 690, 12, "Concepto        Enero        Febrero"),
        (72, 670, 12, f"Licencias       1.234,56     2.345,8{page}"),
        (72, 650, 12, f"Soporte         -45,67       78,9{page}"),
    ]
    body = "".join(f"BT /F1 {size} Tf {x} {y} Td ({text}) Tj ET\n" for x, y, size, text in lines)
    return body.encode("latin-1")


def _native_pdf(path: Path) -> None:
    """PDF 1.4 mínimo de dos páginas con texto real (sin dependencias)."""
    streams = [_page_stream(1), _page_stream(2)]
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> "
        b"/Contents 6 0 R >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> "
        b"/Contents 7 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        *(b"<< /Length %d >>\nstream\n" % len(s) + s + b"endstream" for s in streams),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(bytes(out))


def _scanned_pdf(native: Path, path: Path) -> None:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(native)
    try:
        images = [document[i].render(scale=200 / 72).to_pil().convert("RGB") for i in range(len(document))]
    finally:
        document.close()
    images[0].save(path, "PDF", save_all=True, append_images=images[1:], resolution=200)


def _mixed_pdf(native: Path, scanned: Path, path: Path) -> None:
    import pypdfium2 as pdfium

    mixed = pdfium.PdfDocument.new()
    first, second = pdfium.PdfDocument(native), pdfium.PdfDocument(scanned)
    try:
        mixed.import_pages(first, [0])
        mixed.import_pages(second, [1])
        mixed.save(path)
    finally:
        for doc in (first, second, mixed):
            doc.close()


def _text_layer_chars(path: Path) -> list[int]:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(path)
    try:
        return [len(document[i].get_textpage().get_text_range().strip()) for i in range(len(document))]
    finally:
        document.close()


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("pdf")
    native, scanned, mixed = base / "nativo.pdf", base / "escaneado.pdf", base / "mixto.pdf"
    _native_pdf(native)
    _scanned_pdf(native, scanned)
    _mixed_pdf(native, scanned, mixed)
    assert all(n > 0 for n in _text_layer_chars(native))
    assert _text_layer_chars(scanned) == [0, 0]
    layer = _text_layer_chars(mixed)
    assert layer[0] > 0 and layer[1] == 0
    return {"nativo": native, "escaneado": scanned, "mixto": mixed}


@pytest.fixture(scope="module")
def models_dir() -> Path:
    path = Path(os.environ.get("DOW_MODELS_DIR", "/models"))
    if not path.is_dir():
        pytest.skip(f"Sin modelos de Docling/OCR en {path} (DOW_MODELS_DIR)")
    return path


def _convert(tmp_path: Path, pdf: Path, models_dir: Path, **options: bool) -> list[dict[str, Any]]:
    source = tmp_path / "origen"
    source.mkdir()
    (source / pdf.name).write_bytes(pdf.read_bytes())
    (tmp_path / "salidas").mkdir()
    request = ScanRequest(
        folders=[source],
        output_root=tmp_path / "salidas",
        state_root=tmp_path / "estado",
        models_dir=models_dir,
        **options,
    )
    outcome = run_scan(request, on_progress=lambda _: None, is_cancelled=lambda: False)
    assert outcome.summary["conversion_errors"] == 0, outcome.failures
    produced = list((tmp_path / "salidas").rglob(f"{pdf.stem}.json"))
    assert len(produced) == 1, "el escaneo no dejó el JSON del documento"
    chunks: list[dict[str, Any]] = json.loads(produced[0].read_text(encoding="utf-8"))["chunks"]
    return chunks


def _pages_with(chunks: list[dict[str, Any]], needle: str) -> set[int]:
    compact = needle.replace("-", "")
    return {
        page
        for chunk in chunks
        if needle in chunk["text"] or compact in chunk["text"].replace("-", "").replace(" ", "")
        for page in chunk.get("page_numbers") or []
    }


def _record(case: str, chunks: list[dict[str, Any]]) -> None:
    _RESULTS[case] = {
        "chunks": len(chunks),
        "pages": sorted({p for c in chunks for p in c.get("page_numbers") or []}),
        "codes": {code: sorted(_pages_with(chunks, code)) for code in CODES},
    }


@pytest.fixture(scope="module", autouse=True)
def _write_log() -> Any:
    yield
    versions = {}
    for package in ("doc-organize", "docling", "docling-core", "rapidocr", "onnxruntime", "pypdfium2"):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            versions[package] = None
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text(
        json.dumps(
            {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "versions": versions, "cases": _RESULTS},
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("extract_images", [True, False])
def test_native_keeps_both_pages_without_ocr(
    tmp_path: Path, pdfs: dict[str, Path], models_dir: Path, extract_images: bool
) -> None:
    chunks = _convert(tmp_path, pdfs["nativo"], models_dir, use_ocr=False, extract_images=extract_images)
    _record(f"nativo_sin_ocr{'_imagenes' if extract_images else ''}", chunks)

    assert _pages_with(chunks, CODES[0]) == {1}
    assert _pages_with(chunks, CODES[1]) == {2}
    assert any("1.234,56" in c["text"] for c in chunks) and any("-45,67" in c["text"] for c in chunks)


def test_scanned_without_ocr_converts_to_nothing(tmp_path: Path, pdfs: dict[str, Path], models_dir: Path) -> None:
    """``success`` sin texto consultable: el chat no debe tomarlo por «documento sin información» (§8.4.3)."""
    chunks = _convert(tmp_path, pdfs["escaneado"], models_dir, use_ocr=False)
    _record("escaneado_sin_ocr", chunks)

    assert all(not _pages_with(chunks, code) for code in CODES)


def test_scanned_with_ocr_recovers_both_pages(tmp_path: Path, pdfs: dict[str, Path], models_dir: Path) -> None:
    chunks = _convert(tmp_path, pdfs["escaneado"], models_dir, use_ocr=True)
    _record("escaneado_con_ocr", chunks)

    assert _pages_with(chunks, CODES[0]) == {1}
    assert _pages_with(chunks, CODES[1]) == {2}


def test_mixed_automatic_ocr_recovers_the_scanned_page(tmp_path: Path, pdfs: dict[str, Path], models_dir: Path) -> None:
    """G51: con doc_organize ≥ 2.15.1 el mixto entra en la segunda pasada y conserva la página escaneada."""
    chunks = _convert(tmp_path, pdfs["mixto"], models_dir, use_ocr=True)
    _record("mixto_automatico", chunks)

    assert _pages_with(chunks, CODES[0]) == {1}
    assert _pages_with(chunks, CODES[1]) == {2}
