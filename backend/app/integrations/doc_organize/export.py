"""Exportaciones del proyecto con ``doc_organize.export`` 0.11.0 (WB-5.3, L-7; cierra G8).

Solo se llama desde el subproceso de un job (importa doc_organize **dentro** de la función). Firmas verificadas en el
tag ``v2.10.0`` (reverificadas el 2026-12-03, sin cambios desde v2.5.0; las funciones del ZIP aceptan además ``layout=``, sin uso aquí)::

    await load_cache_entries(cache_dbs: Iterable[str | Path]) -> list[CacheEntry]
    load_scan_error_history(history_logs: Iterable[str | Path]) -> list[ScanErrorReport]
    preview_project_zip(entries, *, conversion_dir: Path | None, dedup_report: Path | None) -> ExportStats
    write_project_zip(destination, entries, *, conversion_dir, dedup_report, on_progress, cancel_token) -> ExportStats
    write_cache_xlsx(destination, entries, *, on_progress, cancel_token) -> int
    write_scan_errors_xlsx(destination, entries, history, *, on_progress, cancel_token) -> int
    load_context_history(history_logs) -> list[ContextBuildRecord]                       # 1.5.0
    write_context_history_xlsx(destination, history, *, on_progress, cancel_token) -> int  # 1.5.0
    write_context_documents_xlsx(destination, context, *, roots, on_progress, cancel_token) -> int  # 2.0.0rc2 (D4)

Las escrituras son síncronas y borran el fichero parcial si se cancelan (``OperationCancelledError``). La caché guarda
rutas **absolutas** del contenedor: antes de escribir nada, cada ``file_path`` pasa por ``ExportRequest.rename`` y cada
mensaje de error por ``ExportRequest.clean``: ni ``cache_export.json`` ni los Excel llevan rutas del servidor. Los JSON
de ``Conversión/`` que van en el ZIP son los que escribió doc_organize, con ``source_path`` absoluta (G23, aceptado por
el mantenedor hasta que doc_organize lo corrija).
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from app.integrations.doc_organize.projects import DocOrganizeOperationError

if TYPE_CHECKING:
    from doc_organize import CacheEntry, CancelToken, ScanErrorReport

CANCEL_POLL_SECONDS: Final = 1.0
ProgressFn = Callable[[int, int | None, str | None], None]


class ContextMissingError(Exception):
    """El proyecto no tiene contexto construido (o no se puede leer)."""


class ExportCancelled(Exception):  # noqa: N818 - nombre del dominio (como JobCancelled)
    """La exportación paró por cancelación; doc_organize ya borró el fichero parcial."""


@dataclass(frozen=True)
class ExportRequest:
    """Qué se exporta.

    Attributes:
        output_root: Carpeta de salidas del proyecto (``Conversión/`` cuelga de ella).
        states: Carpeta de estado de cada carpeta de origen (una caché y un historial de errores en cada una).
        rename: Ruta absoluta de un documento → ruta que ve el usuario (``2024/facturas/a.pdf``).
        clean: Mensaje de error → mensaje sin rutas del contenedor.
        include_owner: Conservar la cuenta propietaria de cada fichero (dato personal, 3.7.1): solo si quien exporta
            es owner del proyecto o admin; si no, ``cache_export.json`` la lleva vacía.
    """

    output_root: Path
    states: list[Path]
    rename: Callable[[str], str]
    clean: Callable[[str], str]
    #: Nombre y fecha de alta del proyecto (para leer su contexto con ``ContextRegistry``).
    project_name: str = ""
    created_at: datetime | None = None
    #: Raíces de escaneo para las claves de los documentos (``<carpeta>/<ruta>``; Excel del contexto, rc2).
    roots: tuple[str, ...] = ()
    #: Si una ruta absoluta de la caché queda fuera por la exclusión efectiva (web 2.7, ADR-017): no se exporta.
    skip: Callable[[str], bool] | None = field(default=None, compare=False, repr=False)
    include_owner: bool = False
    #: Entradas ya cargadas (la vista previa y la escritura del ZIP leen las cachés una sola vez).
    loaded: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)


@dataclass(frozen=True)
class ExportSize:
    """Ficheros y bytes sin comprimir de un ZIP (``ExportStats``)."""

    files: int
    bytes: int


def _entries(request: ExportRequest) -> list[CacheEntry]:
    from doc_organize import ProjectLayout, load_cache_entries

    if "entries" in request.loaded:
        cached: list[CacheEntry] = request.loaded["entries"]
        return cached
    caches = [ProjectLayout(request.output_root, state_root=state).cache_db for state in request.states]
    entries = asyncio.run(load_cache_entries(caches))
    if request.skip is not None:
        skip = request.skip
        entries = [entry for entry in entries if not skip(entry.file_path)]
    request.loaded["entries"] = [
        entry.model_copy(
            update={
                "file_path": request.rename(entry.file_path),
                "error_message": request.clean(entry.error_message) if entry.error_message else None,
                "owner_name": entry.owner_name if request.include_owner else None,
            }
        )
        for entry in entries
    ]
    return _entries(request)


def _history(request: ExportRequest) -> list[ScanErrorReport]:
    from doc_organize import ProjectLayout, load_scan_error_history

    logs = [ProjectLayout(request.output_root, state_root=state).scan_errors_log for state in request.states]
    return [
        report.model_copy(
            update={
                "entries": [
                    entry.model_copy(
                        update={
                            "file_path": request.rename(entry.file_path),
                            "error_message": request.clean(entry.error_message),
                        }
                    )
                    for entry in report.entries
                ]
            }
        )
        for report in load_scan_error_history(logs)
    ]


def _conversion_dir(output_root: Path) -> Path:
    from doc_organize import ProjectLayout

    return Path(ProjectLayout(output_root).conversion_dir)


def zip_preview(request: ExportRequest) -> ExportSize:
    """Ficheros y bytes que tendría el ZIP del proyecto, sin escribirlo (recorre ``Conversión/``)."""
    from doc_organize import preview_project_zip

    stats = preview_project_zip(_entries(request), conversion_dir=_conversion_dir(request.output_root))
    return ExportSize(stats.file_count, stats.total_size_bytes)


def _run(
    write: Callable[[CancelToken, Callable[[Any], None]], Any],
    *,
    on_progress: ProgressFn,
    is_cancelled: Callable[[], bool],
) -> Any:
    """Ejecuta ``write`` con un ``CancelToken`` unido a la cancelación del job y traduce las excepciones."""
    from doc_organize import CancelToken, DocOrganizeError, OperationCancelledError, ProgressEvent

    token = CancelToken()
    stop = threading.Event()

    def _bridge() -> None:
        while not stop.wait(CANCEL_POLL_SECONDS):
            if is_cancelled():
                token.cancel()
                return

    def _progress(event: ProgressEvent) -> None:
        on_progress(event.processed, event.total, event.current)
        if is_cancelled():
            token.cancel()

    watcher = threading.Thread(target=_bridge, name="dow-export-cancel", daemon=True)
    watcher.start()
    try:
        return write(token, _progress)
    except OperationCancelledError:
        raise ExportCancelled() from None
    except DocOrganizeError as exc:
        raise DocOrganizeOperationError("doc_organize no pudo completar la exportación.") from exc
    finally:
        stop.set()
        watcher.join()


def write_zip(
    destination: Path, request: ExportRequest, *, on_progress: ProgressFn, is_cancelled: Callable[[], bool]
) -> ExportSize:
    """Escribe el ZIP del proyecto (``Conversión/`` y ``cache_export.json``) en ``destination``.

    Raises:
        ExportCancelled: Se canceló (el parcial ya está borrado).
        DocOrganizeOperationError: doc_organize no pudo escribirlo.
    """
    from doc_organize import write_project_zip

    entries = _entries(request)
    conversion = _conversion_dir(request.output_root)
    stats = _run(
        lambda token, progress: write_project_zip(
            destination, entries, conversion_dir=conversion, on_progress=progress, cancel_token=token
        ),
        on_progress=on_progress,
        is_cancelled=is_cancelled,
    )
    return ExportSize(stats.file_count, stats.total_size_bytes)


def write_cache_xlsx(
    destination: Path, request: ExportRequest, *, on_progress: ProgressFn, is_cancelled: Callable[[], bool]
) -> int:
    """Excel con todas las entradas de las cachés del proyecto; devuelve las filas escritas."""
    from doc_organize import write_cache_xlsx as _write

    entries = _entries(request)
    rows: int = _run(
        lambda token, progress: _write(destination, entries, on_progress=progress, cancel_token=token),
        on_progress=on_progress,
        is_cancelled=is_cancelled,
    )
    return rows


def _context_history(request: ExportRequest) -> list[Any]:
    """``ContextBuildRecord`` del proyecto (1.5.0), las más recientes primero, con rutas relativas al origen."""
    from doc_organize import ProjectLayout, load_context_history

    records = load_context_history([ProjectLayout(request.output_root).context_history])
    return [
        record.model_copy(
            update={
                "changes": [
                    change.model_copy(update={"source_path": request.rename(change.source_path)})
                    for change in record.changes
                ]
            }
        )
        for record in records
    ]


def write_context_history_xlsx(
    destination: Path, request: ExportRequest, *, on_progress: ProgressFn, is_cancelled: Callable[[], bool]
) -> int:
    """Excel del historial del contexto (1.5.0: hojas ``Construcciones`` y ``Cambios``); devuelve las filas escritas.

    El historial vive en la carpeta del proyecto (``historial_contexto/CONTEXT_HISTORY.jsonl``) y no se borra con el
    contexto. Las líneas dañadas se ignoran (``load_context_history``).
    """
    from doc_organize import write_context_history_xlsx as _write

    history = _context_history(request)
    rows: int = _run(
        lambda token, progress: _write(destination, history, on_progress=progress, cancel_token=token),
        on_progress=on_progress,
        is_cancelled=is_cancelled,
    )
    return rows


def write_errors_xlsx(
    destination: Path, request: ExportRequest, *, on_progress: ProgressFn, is_cancelled: Callable[[], bool]
) -> int:
    """Excel de errores de escaneo (estado actual e histórico de todas las carpetas); devuelve las filas escritas."""
    from doc_organize import write_scan_errors_xlsx

    entries, history = _entries(request), _history(request)
    rows: int = _run(
        lambda token, progress: write_scan_errors_xlsx(
            destination, entries, history, on_progress=progress, cancel_token=token
        ),
        on_progress=on_progress,
        is_cancelled=is_cancelled,
    )
    return rows


def load_context(request: ExportRequest) -> Any:
    """El ``Context`` del proyecto (``ContextRegistry.load_context``).

    Raises:
        ContextMissingError: Sin ``context.json`` o no válido.
    """
    from doc_organize import ContextRegistry, DocOrganizeError, Project

    created_at = (request.created_at or datetime.now()).isoformat()
    project = Project(name=request.project_name, root_path=str(request.output_root), created_at=created_at)
    try:
        return asyncio.run(ContextRegistry().load_context(project))
    except DocOrganizeError:
        raise ContextMissingError() from None


def write_context_documents_xlsx(
    destination: Path, request: ExportRequest, *, on_progress: ProgressFn, is_cancelled: Callable[[], bool]
) -> int:
    """Excel del contexto (D4: hojas ``Documentos``, ``Ejes`` y, desde la rc2, ``Valores``; una columna por eje que
    etiqueta, y grupo de versiones, versión y vigente); devuelve las filas escritas. Con ``roots=`` (rc2) las rutas van
    como la clave relativa de cada documento (``<carpeta>/<ruta>``), sin rutas del contenedor.

    Raises:
        ContextMissingError: Sin contexto construido.
        ExportCancelled, DocOrganizeOperationError.
    """
    from doc_organize import write_context_documents_xlsx as _write

    context = load_context(request)
    roots = list(request.roots) or None
    rows: int = _run(
        lambda token, progress: _write(destination, context, roots=roots, on_progress=progress, cancel_token=token),
        on_progress=on_progress,
        is_cancelled=is_cancelled,
    )
    return rows
