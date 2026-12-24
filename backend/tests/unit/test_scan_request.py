"""web 1.1.0: ``run_scan`` pasa los tramos, el timeout, los reintentos y los hashes a ``ScanOptions`` (doc_organize 1.1.0,
G38 y G11) y decide si hay otro tramo por ``ScanSummary.stopped_reason``, sin contar eventos."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import doc_organize
import pytest
from doc_organize import ScanEventType

from app.integrations.doc_organize import DocOrganizeOperationError, EmptySourceError, ScanRequest, ScanTiming, run_scan
from app.integrations.doc_organize.cache import COLLISION_PREFIX, web_message


class _Event:
    def __init__(self, event: ScanEventType, data: dict[str, Any]) -> None:
        self.event, self.data, self.schema_version = event, data, 1


def _fake(monkeypatch: pytest.MonkeyPatch, final: ScanEventType, summary: dict[str, Any]) -> list[Any]:
    seen: list[Any] = []

    class FakeScanCommand:
        async def run_streaming(self, *args: Any, options: Any, **kwargs: Any) -> AsyncIterator[_Event]:
            seen.append(options)
            yield _Event(final, summary)

    # En el ``__dict__`` del módulo y no con ``setattr``: este lee antes el valor original, lo que dispara la importación
    # perezosa de ``ScanCommand`` y carga Docling (de 1 a 4 minutos en Windows) solo para sustituirlo.
    monkeypatch.setitem(vars(doc_organize), "ScanCommand", FakeScanCommand)
    return seen


def _request(tmp_path: Path, **kwargs: Any) -> ScanRequest:
    return ScanRequest(
        folders=[tmp_path / "origen"],
        output_root=tmp_path / "salidas",
        state_root=tmp_path / "estado",
        models_dir=tmp_path / "modelos",
        **kwargs,
    )


def test_options_reach_scan_options(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen = _fake(monkeypatch, ScanEventType.COMPLETED, {"converted": 3, "remaining": 0, "stopped_reason": None})
    request = _request(tmp_path, max_conversions=200, document_timeout_seconds=900, io_retries=2, reuse_hashes=True)

    outcome = run_scan(request, on_progress=lambda _: None, is_cancelled=lambda: False)

    (options,) = seen
    assert (options.max_documents, options.document_timeout_s) == (200, 900.0)
    assert (options.io_retries, options.reuse_unchanged_hashes) == (2, True)
    assert not outcome.recycled and outcome.summary["converted"] == 3


def test_zero_means_no_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen = _fake(monkeypatch, ScanEventType.COMPLETED, {})

    run_scan(_request(tmp_path), on_progress=lambda _: None, is_cancelled=lambda: False)

    (options,) = seen
    assert (options.max_documents, options.document_timeout_s, options.io_retries) == (None, None, 0)
    assert options.reuse_unchanged_hashes is False


def test_max_documents_with_pending_work_recycles(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _fake(monkeypatch, ScanEventType.COMPLETED, {"converted": 1, "remaining": 4, "stopped_reason": "max_documents"})

    outcome = run_scan(_request(tmp_path, max_conversions=1), on_progress=lambda _: None, is_cancelled=lambda: False)

    assert outcome.recycled and not outcome.cancelled


def test_cancelled_or_requested_stop_never_recycles(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _fake(monkeypatch, ScanEventType.CANCELLED, {"converted": 1, "stopped_reason": "max_documents"})
    outcome = run_scan(_request(tmp_path, max_conversions=1), on_progress=lambda _: None, is_cancelled=lambda: False)
    assert outcome.cancelled and not outcome.recycled

    _fake(monkeypatch, ScanEventType.COMPLETED, {"remaining": 2, "stopped_reason": "max_documents"})
    outcome = run_scan(_request(tmp_path, max_conversions=1), on_progress=lambda _: None, is_cancelled=lambda: True)
    assert not outcome.recycled  # el usuario pidió cancelar: el worker cierra el run, no lo relanza


def test_exclusions_reach_scan_options(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """web 1.4.0 (doc_organize 1.3.0, G41): subcarpetas absolutas y patrones de nombre."""
    seen = _fake(monkeypatch, ScanEventType.COMPLETED, {"excluded_cached": 2})
    excluded = tmp_path / "origen" / "fotos"
    request = _request(tmp_path, exclude_paths=[excluded], ignore_patterns=["~$*", "@eaDir"])

    outcome = run_scan(request, on_progress=lambda _: None, is_cancelled=lambda: False)

    (options,) = seen
    assert options.exclude_paths == [str(excluded)]
    assert options.ignore_patterns == ["~$*", "@eaDir"]
    assert outcome.summary["excluded_cached"] == 2


def test_without_exclusions_scan_options_keep_their_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen = _fake(monkeypatch, ScanEventType.COMPLETED, {})

    run_scan(_request(tmp_path), on_progress=lambda _: None, is_cancelled=lambda: False)

    (options,) = seen
    assert options.exclude_paths == [] and options.ignore_patterns == []
    assert "exclude_paths" not in options.model_fields_set and "ignore_patterns" not in options.model_fields_set
    assert options.capture_owner is False
    assert "capture_owner" not in options.model_fields_set


def test_capture_owner_reaches_scan_options(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """web 1.5.0 (doc_organize 1.5.0): el ajuste del proyecto llega a ``ScanOptions.capture_owner``."""
    seen = _fake(monkeypatch, ScanEventType.COMPLETED, {})

    run_scan(_request(tmp_path, capture_owner=True), on_progress=lambda _: None, is_cancelled=lambda: False)

    (options,) = seen
    assert options.capture_owner is True


@pytest.mark.parametrize(("force", "expected"), [(True, EmptySourceError), (False, DocOrganizeOperationError)])
def test_a_refused_force_is_told_apart(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, force: bool, expected: type[Exception]
) -> None:
    """doc_organize 3.5.3 no fuerza una carpeta que aparece vacía: la web lo distingue, sin rutas en el mensaje."""

    class FakeScanCommand:
        async def run_streaming(self, *args: Any, **kwargs: Any) -> AsyncIterator[_Event]:
            raise doc_organize.InvalidPathError(f"La carpeta '{tmp_path}' aparece sin documentos")
            yield

    monkeypatch.setitem(vars(doc_organize), "ScanCommand", FakeScanCommand)

    with pytest.raises(DocOrganizeOperationError) as error:
        run_scan(_request(tmp_path, force=force), on_progress=lambda _: None, is_cancelled=lambda: False)

    assert type(error.value) is expected
    assert str(tmp_path) not in str(error.value)


# --- web 3.19.0 (doc_organize 3.6.0): extensión en la salida y colisiones ---------------------------------------------


def test_extension_in_output_reaches_scan_options_only_when_asked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = _fake(monkeypatch, ScanEventType.COMPLETED, {})

    run_scan(_request(tmp_path, extension_in_output=True), on_progress=lambda _: None, is_cancelled=lambda: False)
    run_scan(_request(tmp_path), on_progress=lambda _: None, is_cancelled=lambda: False)

    assert seen[0].extension_in_output is True
    assert "extension_in_output" not in seen[1].model_fields_set


def test_repair_outputs_reaches_scan_options_only_when_asked(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """web 3.23.0 (doc_organize 4.3.0, G85): apagada, las opciones son las de antes."""
    seen = _fake(monkeypatch, ScanEventType.COMPLETED, {"broken_outputs": 2})

    outcome = run_scan(_request(tmp_path, repair_outputs=True), on_progress=lambda _: None, is_cancelled=lambda: False)
    run_scan(_request(tmp_path), on_progress=lambda _: None, is_cancelled=lambda: False)

    assert seen[0].repair_outputs is True and outcome.summary["broken_outputs"] == 2
    assert seen[1].repair_outputs is False and "repair_outputs" not in seen[1].model_fields_set


def test_on_planned_is_called_once_the_walk_is_over(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []
    _fake(monkeypatch, ScanEventType.SCANNED, {"warnings": []})
    run_scan(
        _request(tmp_path, on_planned=lambda: calls.append("planned")),
        on_progress=lambda _: None,
        is_cancelled=lambda: False,
    )
    assert calls == ["planned"]


def test_messages_name_the_setting_of_the_web() -> None:
    collision = (
        "No se convierte porque iría a la misma salida que 'acta.docx'. Activa `extension_in_output` para que cada "
        "uno conserve su extensión en la salida."
    )
    assert collision.startswith(COLLISION_PREFIX)
    shown = web_message(collision)
    assert "extension_in_output" not in shown and "'acta.docx'" in shown
    assert "«Conservar la extensión en el nombre de las salidas»" in shown
    empty = "No se marcan como borrados. Si la has vaciado a propósito, escanea con `allow_empty_roots`."
    assert web_message(empty).endswith("Si la has vaciado a propósito, usa «Vaciar histórico» y vuelve a escanear.")
    unmounted = "no se rehacen, por si es una unidad desmontada. Si se borró a propósito, escanea con `force`."
    assert web_message(unmounted).endswith("Si se borró a propósito, usa «Forzar reconversión».")
    assert web_message("PDF dañado.") == "PDF dañado."


def test_every_document_and_pass_is_timed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """3.21.0: el tiempo de cada pasada, también si falla, que es lo que limita el tiempo máximo por documento."""

    class FakeScanCommand:
        async def run_streaming(self, *args: Any, **kwargs: Any) -> AsyncIterator[_Event]:
            yield _Event(ScanEventType.FILE_STARTED, {"path": "/o/a.pdf", "index": 1, "total": 2})
            yield _Event(
                ScanEventType.FILE_CONVERTED,
                {"path": "/o/a.pdf", "success": True, "ocr_required": True, "duration_seconds": 2.5},
            )
            yield _Event(
                ScanEventType.FILE_CONVERTED,
                {"path": "/o/b.pdf", "success": False, "ocr_required": False, "duration_seconds": 0},
            )
            yield _Event(ScanEventType.OCR_PROCESSED, {"path": "/o/a.pdf", "success": True, "duration_seconds": 30.0})
            yield _Event(ScanEventType.COMPLETED, {"scanned": 2})

    monkeypatch.setitem(vars(doc_organize), "ScanCommand", FakeScanCommand)

    outcome = run_scan(_request(tmp_path), on_progress=lambda _: None, is_cancelled=lambda: False)

    assert outcome.timings == [
        ScanTiming("/o/a.pdf", "conversion", 2.5, True),
        ScanTiming("/o/b.pdf", "conversion", 0.0, False),
        ScanTiming("/o/a.pdf", "ocr", 30.0, True),
    ]
