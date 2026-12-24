"""Conversión real con doc_organize 0.10.0 y Docling (fuera del CI: ``pytest -m integration``).

Documentos sintéticos generados por el test: un HTML (sin modelos) y un PDF de una imagen hecho con Pillow ≥ 13
(requisito de seguridad de la Fase 4; necesita los modelos de Docling, en ``DOW_MODELS_DIR`` o descargables). Comprueba
también que el segundo escaneo es incremental (0 conversiones) y que una cancelación previa no convierte nada.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.domain.documents.outputs import output_paths
from app.integrations.doc_organize import ScanOutcome, ScanProgress, ScanRequest, run_scan

pytestmark = pytest.mark.integration


def _documents(source: Path) -> None:
    source.mkdir(parents=True)
    (source / "nota.html").write_text(
        "<html><body><h1>Nota sintética</h1><p>Texto de prueba para la conversión.</p></body></html>",
        encoding="utf-8",
    )
    image = Image.new("RGB", (800, 300), "white")
    ImageDraw.Draw(image).text((40, 120), "FACTURA SINTETICA 2026", fill="black")
    image.save(source / "factura.pdf", "PDF", resolution=100)


def _request(tmp_path: Path, models_dir: Path, **options: bool) -> ScanRequest:
    return ScanRequest(
        folders=[tmp_path / "origen"],
        output_root=tmp_path / "salidas",
        state_root=tmp_path / "estado",
        models_dir=models_dir,
        **options,
    )


@pytest.fixture
def models_dir() -> Path:
    import os

    return Path(os.environ.get("DOW_MODELS_DIR", "/models"))


def test_real_scan_is_incremental(tmp_path: Path, models_dir: Path) -> None:
    _documents(tmp_path / "origen")
    (tmp_path / "salidas").mkdir()
    progress: list[ScanProgress] = []

    first = run_scan(
        _request(tmp_path, models_dir, use_ocr=False), on_progress=progress.append, is_cancelled=lambda: False
    )
    second = run_scan(
        _request(tmp_path, models_dir, use_ocr=False), on_progress=progress.append, is_cancelled=lambda: False
    )

    assert not first.cancelled and first.summary["scanned"] == 2
    assert first.summary["converted"] + first.summary["conversion_errors"] == 2
    assert any((tmp_path / "salidas").rglob("nota.md")) and any((tmp_path / "salidas").rglob("factura.md"))
    assert second.summary["converted"] == 0 and second.summary["unchanged"] == 2
    assert {p.phase for p in progress} >= {"conversion", "done"}
    assert any((tmp_path / "estado").rglob("*.db"))
    assert len(first.reports) == 1 and first.reports[0]["completed"] is True


def test_repair_outputs_only_redoes_what_was_lost(tmp_path: Path, models_dir: Path) -> None:
    """web 3.23.0 (doc_organize 4.3.0, G85): sin la opción, un escaneo no echa en falta la salida."""
    source = tmp_path / "origen"
    source.mkdir()
    for name in ("perdido", "cortado", "intacto"):
        (source / f"{name}.html").write_text(f"<html><body><p>Texto {name}</p></body></html>", encoding="utf-8")
    (tmp_path / "salidas").mkdir()

    def scan(**options: bool) -> ScanOutcome:
        request = _request(tmp_path, models_dir, use_ocr=False, **options)
        return run_scan(request, on_progress=lambda _: None, is_cancelled=lambda: False)

    assert scan().summary["converted"] == 3
    (markdown,) = (tmp_path / "salidas").rglob("perdido.md")
    (cut,) = (tmp_path / "salidas").rglob("cortado.json")
    markdown.unlink()
    cut.write_text(cut.read_text(encoding="utf-8")[:40], encoding="utf-8")

    plain = scan()
    assert plain.summary["converted"] == 0 and not markdown.exists()
    repaired = scan(repair_outputs=True)
    assert repaired.summary["converted"] == repaired.summary["broken_outputs"] == 2
    assert "Texto perdido" in markdown.read_text(encoding="utf-8")
    assert len(repaired.warnings) == 1 and "intacto" not in repaired.warnings[0]
    assert scan(repair_outputs=True).summary["broken_outputs"] == 0


def test_cancel_stops_between_documents_and_keeps_the_cache(tmp_path: Path, models_dir: Path) -> None:
    source = tmp_path / "origen"
    source.mkdir()
    for i in range(20):
        (source / f"nota{i:02d}.html").write_text(f"<html><body><p>Nota {i}</p></body></html>", encoding="utf-8")
    (tmp_path / "salidas").mkdir()
    converted: list[str] = []

    def on_progress(event: ScanProgress) -> None:
        if event.phase == "conversion" and event.processed > len(converted):
            converted.append(event.current or "")

    stopped = run_scan(
        _request(tmp_path, models_dir, use_ocr=False), on_progress=on_progress, is_cancelled=lambda: bool(converted)
    )
    resumed = run_scan(
        _request(tmp_path, models_dir, use_ocr=False), on_progress=lambda _: None, is_cancelled=lambda: False
    )

    assert stopped.cancelled and 1 <= stopped.summary["converted"] < 20
    assert stopped.reports[0]["completed"] is False
    # Lo convertido antes de parar quedó en la caché: el siguiente escaneo solo convierte el resto.
    assert resumed.summary["converted"] == 20 - stopped.summary["converted"]


def test_same_relative_name_in_two_folders_does_not_collide(tmp_path: Path, models_dir: Path) -> None:
    """doc_organize deriva la salida sin el nombre de la carpeta escaneada (G18): la web da a cada carpeta su ámbito."""
    for year in ("2024", "2025"):
        folder = tmp_path / "origen" / year / "facturas"
        folder.mkdir(parents=True)
        (folder / "enero.html").write_text(f"<html><body><p>Factura {year}</p></body></html>", encoding="utf-8")
    (tmp_path / "salidas").mkdir()

    for year in ("2024", "2025"):
        request = ScanRequest(
            folders=[tmp_path / "origen" / year],
            output_root=tmp_path / "salidas",
            state_root=tmp_path / "estado" / year,
            models_dir=models_dir,
            output_subdir=year,
            use_ocr=False,
        )
        assert run_scan(request, on_progress=lambda _: None, is_cancelled=lambda: False).summary["converted"] == 1

    outputs = sorted(p for p in (tmp_path / "salidas").rglob("enero.md"))
    assert len(outputs) == 2
    assert {p.parent.parent.name for p in outputs} == {"2024", "2025"}
    assert {p.read_text(encoding="utf-8").strip().splitlines()[-1] for p in outputs} == {"Factura 2024", "Factura 2025"}


@pytest.mark.parametrize(("documents", "expected"), [(12, [True, True, False]), (10, [True, False])])
def test_max_conversions_splits_a_long_scan_into_segments(
    tmp_path: Path, models_dir: Path, documents: int, expected: list[bool]
) -> None:
    """Fase 10 (G38): con ``max_conversions`` la llamada para limpia tras N documentos y la siguiente sigue. Desde la
    1.1.0 lo hace doc_organize (``max_documents``): con 10 documentos y tramos de 5 no queda un tercer tramo vacío."""
    source = tmp_path / "origen"
    source.mkdir()
    for i in range(documents):  # 12 = 5 + 5 + 2; 10 = 5 + 5 (el segundo ya no deja nada pendiente)
        (source / f"nota{i:02d}.html").write_text(f"<html><body><p>Nota {i}</p></body></html>", encoding="utf-8")
    (tmp_path / "salidas").mkdir()
    request = ScanRequest(
        folders=[source],
        output_root=tmp_path / "salidas",
        state_root=tmp_path / "estado",
        models_dir=models_dir,
        use_ocr=False,
        max_conversions=5,
    )

    segments = []
    for _ in range(5):
        outcome = run_scan(request, on_progress=lambda _: None, is_cancelled=lambda: False)
        segments.append(outcome)
        if not outcome.recycled:
            break

    assert [s.recycled for s in segments] == expected
    assert sum(s.summary["converted"] for s in segments) == documents
    assert all(s.summary["converted"] == 5 and s.summary["remaining"] > 0 for s in segments[:-1])
    assert segments[-1].summary["stopped_reason"] is None
    assert len(list((tmp_path / "salidas").rglob("nota*.md"))) == documents


def test_two_formats_with_the_same_name(tmp_path: Path, models_dir: Path) -> None:
    """web 3.19.0 (doc_organize 3.6.0 y 3.7.0): sin la extensión, el segundo documento no se convierte y el error dice qué
    hacer en la web; al forzar con ella, cada uno tiene su salida, la anterior desaparece y las rutas que calcula la web
    son las del disco. Un original que se borra queda marcado y conserva su conversión."""
    source, conversion = tmp_path / "origen", tmp_path / "salidas" / "Conversión"
    source.mkdir()
    for name in ("acta.html", "acta.htm"):
        (source / name).write_text(f"<html><body><p>Documento {name}</p></body></html>", encoding="utf-8")
    (tmp_path / "salidas").mkdir()
    planned: list[list[Path]] = []

    def scan(**options: bool) -> ScanOutcome:
        request = ScanRequest(
            folders=[source],
            output_root=tmp_path / "salidas",
            state_root=tmp_path / "estado",
            models_dir=models_dir,
            use_ocr=False,
            on_planned=lambda: planned.append(sorted(conversion.rglob("*.md"))),
            **options,
        )
        return run_scan(request, on_progress=lambda _: None, is_cancelled=lambda: False)

    first = scan()
    assert first.summary["converted"] == 1 and first.summary["output_collisions"] == 1
    assert [f.collision for f in first.failures] == [True]
    assert "«Conservar la extensión en el nombre de las salidas»" in first.failures[0].message
    assert [p.name for p in conversion.rglob("*.md")] == ["acta.md"]

    forced = scan(force=True, extension_in_output=True)
    assert planned[-1] == []  # al avisar, las salidas con el nombre anterior ya no están
    assert forced.summary["converted"] == 2 and forced.summary["output_collisions"] == 0 and not forced.failures
    expected = {output_paths("", name, include_extension=True).markdown for name in ("acta.html", "acta.htm")}
    assert {p.relative_to(conversion).as_posix() for p in conversion.rglob("*.md")} == expected

    (source / "acta.htm").unlink()
    after = scan(extension_in_output=True)
    assert after.summary["deleted"] == 1 and after.summary["converted"] == 0
    assert (conversion / "acta.htm.md").is_file()
    assert scan(extension_in_output=True).summary["deleted"] == 0  # solo cuenta los que marca este escaneo
