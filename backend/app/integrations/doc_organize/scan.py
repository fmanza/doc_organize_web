"""Escaneo y conversión con ``ScanCommand.run_streaming`` de doc_organize 0.12.0 (WB-4.1; G2, G7, G13).

Solo se llama desde el subproceso de un job: importa doc_organize **dentro** de la función (G15). Recibe y devuelve
tipos propios con rutas absolutas del contenedor; el job las convierte en relativas a la ubicación antes de que
lleguen a la BD o al usuario.

Firma verificada en el tag ``v2.10.0`` (reverificada el 2026-12-03, sin cambios desde v2.5.0)::

    ScanCommand().run_streaming(paths, output_dir, cache_db, folders_json, error_log_path=, history_log_path=, *,
                                options: ScanOptions, on_progress: ProgressCallback, cancel_token: CancelToken)
        -> AsyncIterator[ScanEvent]

Los errores (``ScanErrorReport``) y la duración (``ScanRunReport``) se leen de los JSONL que escribe la librería en el
estado del proyecto: solo las líneas que añade esta llamada (posición del fichero al empezar).
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal

from app.integrations.doc_organize.cache import COLLISION_PREFIX, web_message
from app.integrations.doc_organize.models import artifacts_path
from app.integrations.doc_organize.projects import DocOrganizeOperationError

CANCEL_POLL_SECONDS: Final = 1.0
#: ``ScanSummary.stopped_reason`` cuando la llamada paró por ``ScanOptions.max_documents`` (G38, doc_organize 1.1.0).
STOPPED_MAX_DOCUMENTS: Final = "max_documents"


@dataclass(frozen=True)
class ScanRequest:
    """Una llamada a ``run_streaming``.

    Attributes:
        folders: Carpetas de origen absolutas (ya resueltas y autorizadas), que también son las raíces de las salidas.
        output_root: Carpeta de salidas del proyecto; las conversiones van a ``conversion_dir/output_subdir``.
        output_subdir: Subcarpeta de las conversiones (la carpeta de origen relativa): doc_organize deriva la salida de
            la carpeta escaneada sin su nombre, así que cada carpeta necesita la suya (G18).
        state_root: Estado del proyecto (caché, historiales) en el volumen local (G5).
        models_dir: Carpeta de modelos (ADR-011).
        max_conversions: Conversiones de Docling tras las que la llamada para de forma ordenada para seguir en un
            proceso nuevo (G38, ``ScanOptions.max_documents``); 0 = sin límite.
        document_timeout_seconds: Segundos máximos por documento y pasada (G11, ``document_timeout_s``); 0 = sin límite.
        io_retries: Reintentos ante errores de E/S transitorios (G11).
        reuse_hashes: No rehashear lo que no cambió de tamaño ni fecha (G11, ``reuse_unchanged_hashes``).
        exclude_paths: Subcarpetas absolutas (resueltas) que no se recorren (G41, ``ScanOptions.exclude_paths``).
        ignore_patterns: Patrones ``fnmatch`` de nombre que no se recorren (G41, ``ScanOptions.ignore_patterns``).
            Sin ``force``, lo ya convertido que cubren se conserva; con ``force``, se borra como si no existiera.
        capture_owner: Guardar en la caché la cuenta propietaria de cada fichero (doc_organize 1.5.0,
            ``ScanOptions.capture_owner``). Sin ella, la caché guarda ``None`` y borra el propietario que hubiera.
        extension_in_output: La salida conserva la extensión (``acta.pdf.md``; doc_organize 3.6.0).
        repair_outputs: Convertir de nuevo los documentos sin cambios cuyo ``.md`` o ``.json`` falta o está dañado
            (doc_organize 4.3.0, G85). Mira las dos salidas de cada uno.
        on_planned: Aviso de que el recorrido ha terminado (evento ``SCANNED``). Con ``force``, en ese momento ya se han
            borrado las salidas anteriores y todavía no se ha escrito ninguna nueva.
    """

    folders: list[Path]
    output_root: Path
    state_root: Path
    models_dir: Path
    output_subdir: str = ""
    use_ocr: bool = True
    use_gpu: bool = False
    force: bool = False
    include_audio_video: bool = False
    extract_images: bool = False
    use_picture_description: bool = False
    max_conversions: int = 0
    document_timeout_seconds: int = 0
    io_retries: int = 0
    reuse_hashes: bool = False
    exclude_paths: list[Path] = field(default_factory=list)
    ignore_patterns: list[str] = field(default_factory=list)
    capture_owner: bool = False
    extension_in_output: bool = False
    repair_outputs: bool = False
    on_planned: Callable[[], None] | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class ScanProgress:
    """Progreso con unidades (``ProgressEvent`` de doc_organize); ``current`` es una ruta absoluta del contenedor."""

    phase: str
    processed: int
    total: int | None
    current: str | None


@dataclass(frozen=True)
class ScanFailure:
    """Documento que no se pudo convertir (``ScanErrorEntry``), con su ruta absoluta y el mensaje sin sanear.
    ``collision``: no se convirtió porque su salida es la de otro documento (doc_organize 3.6.0)."""

    path: str
    message: str
    retry_count: int
    capped: bool
    collision: bool = False


@dataclass(frozen=True)
class ScanTiming:
    """Lo que tardó un documento en una pasada (``ConversionResult.duration_seconds``), también si no se pudo convertir.

    Es lo que limita ``document_timeout_seconds``: un documento con OCR tiene dos pasadas y cada una su tiempo. El primer
    documento de cada pasada incluye la carga de los modelos.
    """

    path: str
    phase: Literal["conversion", "ocr"]
    seconds: float
    success: bool


@dataclass
class ScanOutcome:
    """Resultado de una llamada.

    Attributes:
        cancelled: Paró por el ``CancelToken``; lo convertido quedó guardado en la caché.
        recycled: La llamada paró por ``max_conversions`` (no por el usuario ni el timeout): queda trabajo por hacer.
        summary: Recuentos del ``ScanSummary`` (evento final ``completed`` o ``cancelled``).
        warnings: Avisos del descubrimiento (carpetas que ya no existen…); pueden llevar rutas absolutas.
        failures: Errores de conversión de esta llamada.
        reports: ``ScanRunReport`` de esta llamada (duraciones).
        timings: Tiempo de cada documento y pasada, en el orden en que terminaron (3.21.0).
        event_schema_version: ``schema_version`` de los eventos de doc_organize (G7).
    """

    cancelled: bool = False
    recycled: bool = False
    summary: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    failures: list[ScanFailure] = field(default_factory=list)
    reports: list[dict[str, Any]] = field(default_factory=list)
    timings: list[ScanTiming] = field(default_factory=list)
    event_schema_version: int | None = None


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _new_lines(path: Path, offset: int) -> list[str]:
    """Líneas añadidas a ``path`` desde ``offset`` (el fichero es *append-only*)."""
    try:
        with path.open("rb") as handle:
            handle.seek(offset)
            data = handle.read()
    except OSError:
        return []
    return [line for line in data.decode("utf-8", errors="replace").splitlines() if line.strip()]


def _optional_options(request: ScanRequest) -> dict[str, Any]:
    """Opciones de ``ScanOptions`` que solo se pasan si se usan, para que sin ellas sean las de antes: exclusiones
    (G41, doc_organize 1.3.0), propietario (doc_organize 1.5.0), extensión en la salida (doc_organize 3.6.0) y
    rehacer las salidas perdidas (doc_organize 4.3.0)."""
    options: dict[str, Any] = {}
    if request.exclude_paths:
        options["exclude_paths"] = [str(path) for path in request.exclude_paths]
    if request.ignore_patterns:
        options["ignore_patterns"] = list(request.ignore_patterns)
    if request.capture_owner:
        options["capture_owner"] = True
    if request.extension_in_output:
        options["extension_in_output"] = True
    if request.repair_outputs:
        options["repair_outputs"] = True
    return options


class EmptySourceError(DocOrganizeOperationError):
    """``force`` no sigue: la carpeta no está o aparece vacía (p. ej. un montaje caído) y se perdería lo convertido."""


def run_scan(
    request: ScanRequest,
    *,
    on_progress: Callable[[ScanProgress], None],
    is_cancelled: Callable[[], bool],
) -> ScanOutcome:
    """Escanea ``request.folders`` y convierte lo nuevo o modificado; bloquea hasta terminar o cancelar.

    Raises:
        EmptySourceError: Con ``force``, la carpeta no está o aparece sin documentos: no se ha borrado nada.
        DocOrganizeOperationError: doc_organize abortó el escaneo (mensaje genérico: el de la librería lleva rutas).
    """
    models = artifacts_path(request.models_dir)
    from doc_organize import (
        CancelToken,
        DocOrganizeError,
        InvalidPathError,
        ModelsNotAvailableError,
        ProgressEvent,
        ProjectLayout,
        ScanCommand,
        ScanErrorReport,
        ScanEventType,
        ScanOptions,
        ScanRunReport,
    )

    layout = ProjectLayout(request.output_root, state_root=request.state_root)
    options = ScanOptions(
        **_optional_options(request),
        use_ocr=request.use_ocr,
        use_gpu=request.use_gpu,
        force=request.force,
        include_audio_video=request.include_audio_video,
        extract_images=request.extract_images,
        use_picture_description=request.use_picture_description,
        # G17: con modelos descargados, Docling los toma de ahí y nunca descarga (falta uno → ModelsNotAvailableError).
        artifacts_path=models,
        allow_model_downloads=models is None,
        # G38/G11 (doc_organize 1.1.0): tramos, timeout por documento, reintentos de E/S y hashes reutilizados.
        max_documents=request.max_conversions or None,
        document_timeout_s=float(request.document_timeout_seconds) if request.document_timeout_seconds else None,
        io_retries=request.io_retries,
        reuse_unchanged_hashes=request.reuse_hashes,
    )
    errors_log, history_log = layout.scan_errors_log, layout.scan_history_log
    errors_offset, history_offset = _size(errors_log), _size(history_log)
    token = CancelToken()
    stop = threading.Event()

    def _bridge() -> None:  # une la cancelación del job (BD) con el CancelToken de la librería (G2)
        while not stop.wait(CANCEL_POLL_SECONDS):
            if is_cancelled():
                token.cancel()
                return

    outcome = ScanOutcome()

    def _progress(event: ProgressEvent) -> None:
        on_progress(ScanProgress(event.phase, event.processed, event.total, event.current))
        if is_cancelled():  # cada documento: la parada llega antes del siguiente sin esperar al sondeo
            token.cancel()

    async def _consume() -> None:
        async for event in ScanCommand().run_streaming(
            [str(folder) for folder in request.folders],
            _conversion_dir(layout.conversion_dir, request.output_subdir),
            layout.cache_db,
            layout.folders_json,
            error_log_path=errors_log,
            history_log_path=history_log,
            options=options,
            on_progress=_progress,
            cancel_token=token,
        ):
            outcome.event_schema_version = event.schema_version
            if event.event == ScanEventType.SCANNED:
                outcome.warnings.extend(web_message(str(w)) for w in event.data.get("warnings") or [])
                if request.on_planned is not None:
                    request.on_planned()
            elif event.event in (ScanEventType.FILE_CONVERTED, ScanEventType.OCR_PROCESSED):
                outcome.timings.append(
                    ScanTiming(
                        path=event.data["path"],
                        phase="ocr" if event.event == ScanEventType.OCR_PROCESSED else "conversion",
                        seconds=float(event.data["duration_seconds"]),
                        success=bool(event.data["success"]),
                    )
                )
            elif event.event in (ScanEventType.COMPLETED, ScanEventType.CANCELLED):
                outcome.summary = dict(event.data)
                outcome.cancelled = event.event == ScanEventType.CANCELLED

    watcher = threading.Thread(target=_bridge, name="dow-scan-cancel", daemon=True)
    watcher.start()
    try:
        asyncio.run(_consume())
    except ModelsNotAvailableError as exc:
        raise DocOrganizeOperationError(
            "Faltan modelos de Docling para las opciones elegidas: repite «models-init»."
        ) from exc
    except DocOrganizeError as exc:
        # 3.5.3: ``force`` se para antes de borrar si la carpeta tenía documentos y ahora no da ninguno.
        if request.force and isinstance(exc, InvalidPathError):
            raise EmptySourceError("La carpeta no está disponible o aparece sin documentos.") from exc
        raise DocOrganizeOperationError("doc_organize no pudo completar el escaneo.") from exc
    finally:
        stop.set()
        watcher.join()
    # doc_organize solo dice «max_documents» si quedan conversiones (``remaining``): sin ellas no hay otro tramo.
    outcome.recycled = (
        not outcome.cancelled and outcome.summary.get("stopped_reason") == STOPPED_MAX_DOCUMENTS and not is_cancelled()
    )

    for line in _new_lines(errors_log, errors_offset):
        try:
            report = ScanErrorReport.model_validate_json(line)
        except ValueError:  # una línea dañada no invalida un escaneo ya guardado en la caché
            outcome.warnings.append("Una línea del historial de errores no se pudo leer.")
            continue
        outcome.failures.extend(
            ScanFailure(
                e.file_path,
                web_message(e.error_message),
                e.error_retry_count,
                e.capped,
                collision=e.error_message.startswith(COLLISION_PREFIX),
            )
            for e in report.entries
        )
    for line in _new_lines(history_log, history_offset):
        try:
            outcome.reports.append(ScanRunReport.model_validate_json(line).model_dump())
        except ValueError:
            continue
    return outcome


def cached_paths(output_root: Path, state_root: Path) -> list[str]:
    """Rutas absolutas de los documentos de la caché del proyecto (vista previa de «forzar reconversión»).

    ``CacheManager(db_path).load_cache() -> dict[str, CacheEntry]`` (reverificado en ``v2.5.0``). Sin caché, lista vacía.
    """
    from doc_organize import CacheManager, ProjectLayout

    cache_db = ProjectLayout(output_root, state_root=state_root).cache_db
    if not cache_db.is_file():
        return []

    async def _load() -> list[str]:
        async with CacheManager(cache_db) as cache:
            return sorted(await cache.load_cache())

    return asyncio.run(_load())


def _conversion_dir(base: Path, subdir: str) -> Path:
    return base / subdir if subdir else base


def conversion_dir(output_root: Path, state_root: Path, subdir: str = "") -> Path:
    """Carpeta de las conversiones de una carpeta de origen (``ProjectLayout.conversion_dir`` / ``subdir``)."""
    from doc_organize import ProjectLayout

    return _conversion_dir(Path(ProjectLayout(output_root, state_root=state_root).conversion_dir), subdir)
