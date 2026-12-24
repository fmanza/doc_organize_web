"""``scan``: escanea carpetas de origen del proyecto y convierte lo nuevo o modificado a su carpeta de salidas (WB-4.1).

Cada carpeta de origen es un **ámbito propio de doc_organize** (decisión del mantenedor, Fase 4):

- salidas en ``<salidas>/Conversión/<carpeta>/…`` y caché e historiales en ``/data/projects/<id>/folders/<clave>/``.
  doc_organize deriva la ruta de cada salida de la carpeta escaneada **sin su nombre**: con una salida común,
  ``2024/x/a.pdf`` y ``2025/x/a.pdf`` acabarían en el mismo ``x/a.md`` (G18);
- una llamada a doc_organize por carpeta: si una carpeta falla, se sigue con las demás. La caché se guarda durante la
  conversión (cada 20 documentos o 30 s, G16), así que un corte a mitad pierde como mucho los últimos documentos;
- «forzar» (vacía la caché y borra las salidas de lo que ya no está) actúa carpeta a carpeta, sin tocar las de las
  demás ni las de carpetas que ya no son del proyecto. Su vista previa (``dry_run``) cuenta la caché, cuántos
  documentos ya no existen y el tamaño de las salidas, sin hashear el origen.

Un escaneo largo se parte en **tramos** (G38, Fase 10): tras ``DOW_SCAN_RECYCLE_DOCUMENTS`` documentos convertidos la
llamada para de forma ordenada (desde la 1.1.0 lo hace doc_organize con ``ScanOptions.max_documents``), el subproceso sale con ``JobRecycle`` y el worker lanza otro para el mismo run. El
nuevo tramo lee de ``runs.result`` lo ya sumado y las carpetas terminadas (``resume``), salta esas carpetas y retoma la
que estaba a medias: la caché hace que solo se convierta lo que falta.

Tiempo por documento (3.21.0): cada escaneo que convierte algo deja un CSV con lo que tardó cada documento en cada pasada
y lo resume al terminar, para elegir ``DOW_SCAN_DOCUMENT_TIMEOUT_SECONDS`` con datos (``_scan_times``).

Las rutas absolutas de doc_organize se convierten en relativas a la ubicación antes de guardarse o mostrarse.

Exclusiones (1.4.0, G41): las subcarpetas excluidas de cada carpeta y los patrones de la ubicación vienen en
``ScanParams`` (copiados al encolar), nunca de la BD, así que todos los tramos usan los mismos. Sin ``force``, lo ya
convertido que cubren se conserva; con ``force`` se borra, y la vista previa lo cuenta en ``excluded``.

Nombre de las salidas (3.19.0): el ajuste del proyecto (``acta.pdf.md`` o ``acta.md``) solo se aplica a una carpeta que
se convierte de cero o con ``force``. Las demás siguen con el nombre que ya tienen, anotado junto a su caché
(``output_naming.json``): mezclar los dos dejaría salidas que nadie encuentra.
"""

from __future__ import annotations

import logging
import os
import sqlite3
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any, Final

from sqlalchemy import select, update

from app.core.redact import PathRedactor
from app.db.models import Project, Run, ScanError, ScannedFolder, Worker, utcnow
from app.domain.identity import audit
from app.domain.identity.audit import AuditAction
from app.domain.runs.operations import ScanParams
from app.domain.runs.results import RESUME_KEY, ScanResult, ScanResume, parse_result_as
from app.domain.scan.options import missing_options
from app.domain.scan.state import folder_state, read_output_naming, write_output_naming
from app.integrations import doc_organize as library
from app.integrations.doc_organize import ScanFailure, ScanOutcome, ScanProgress, ScanRequest
from app.integrations.doc_organize.cache import cache_exclusions
from app.jobs.context import JobCancelled, JobContext, JobFailed, JobRecycle
from app.jobs.operations._files import ProjectPaths, measure, project_paths, require_rw, resolve_in
from app.jobs.operations._scan_times import report_times, save_times
from app.jobs.operations.common import WORKER_CONTEXT, require_project
from app.jobs.operations.search_index import reindex_project

logger = logging.getLogger(__name__)

MAX_MESSAGE: Final = 2000
#: Errores que se guardan por run (el total va en ``result.errors``): acota ``config.db`` ante orígenes enormes.
MAX_SAVED_ERRORS: Final = 10_000
MAX_WARNINGS: Final = 20
#: Recuentos del ``ScanSummary`` que se suman entre llamadas.
SUMMARY_COUNTS: Final = (
    "scanned",
    "new",
    "modified",
    "unchanged",
    "converted",
    "conversion_errors",
    "ocr_required",
    "ocr_processed",
    "error_retries",
    "error_retries_capped",
    "io_errors",
    "excluded_cached",
    "partial",
    "output_collisions",
    "deleted",
    "broken_outputs",
)
#: Recuentos que solo se guardan si no son cero: casi todos los escaneos los tienen a cero.
OPTIONAL_COUNTS: Final = ("excluded_cached", "partial", "output_collisions", "deleted", "broken_outputs")
SUMMARY_SECONDS: Final = ("duration_seconds", "discovery_duration_seconds", "total_conversion_seconds")
#: Recuentos del descubrimiento: al retomar una carpeta a medias se cuentan solo en su primer tramo.
DISCOVERY_COUNTS: Final = frozenset(
    {
        "scanned",
        "new",
        "modified",
        "unchanged",
        "io_errors",
        "excluded_cached",
        "output_collisions",
        "deleted",
        "broken_outputs",
    }
)
#: Clave de ``runs.result`` con lo necesario para retomar en otro tramo (se quita al terminar).
RESUME: Final = RESUME_KEY
#: Fase de doc_organize → fase que ve el usuario.
PHASES: Final = {"started": "discovery", "discovery": "discovery", "conversion": "conversion", "ocr": "ocr"}


@dataclass(frozen=True)
class Folder:
    """Carpeta de origen que se escanea y su ámbito de doc_organize.

    Attributes:
        subpath: Relativa a la ubicación de origen (``""`` = la raíz).
        absolute: Ruta resuelta en el contenedor.
        state: Caché e historiales de esta carpeta.
        excluded: Subcarpetas excluidas, absolutas (bajo ``absolute``, ya resuelta), copiadas del run.
    """

    subpath: str
    absolute: Path
    state: Path
    excluded: list[Path] = field(default_factory=list)

    @property
    def label(self) -> str:
        return self.subpath or "(raíz)"


class PathMasker:
    """Convierte rutas absolutas del contenedor en relativas a la ubicación (``«Origen»/sub/doc.pdf``).

    Las raíces deben ser rutas resueltas (las que da el resolvedor), igual que las que devuelve doc_organize.
    """

    def __init__(self, roots: list[tuple[Path, str]]) -> None:
        # Las raíces más largas primero: una ruta se atribuye a la carpeta más concreta.
        self._roots = sorted(((str(path), label) for path, label in roots), key=lambda r: -len(r[0]))
        self._redactor = PathRedactor(self._roots)

    def relative(self, path: str) -> str:
        """``path`` relativa a su ubicación; si no está bajo ninguna raíz, solo el nombre del fichero."""
        for root, _ in self._roots:
            if path == root or path.startswith(root.rstrip("/") + "/"):
                return PurePosixPath(path[len(root) :].lstrip("/")).as_posix() or "."
        return PurePosixPath(path.replace("\\", "/")).name

    def text(self, message: str) -> str:
        """``message`` sin rutas del contenedor: cada raíz por su etiqueta y cualquier otra ruta por ``«ruta»``."""
        return self._redactor.text(message)


def _check_worker_options(ctx: JobContext, params: ScanParams) -> None:
    """Vuelve a comprobar las opciones contra las capacidades del worker que ejecuta el run."""
    with ctx.session_factory() as db:
        worker_id = db.scalar(select(Run.worker_id).where(Run.id == ctx.run_id))
        worker = db.get(Worker, worker_id) if worker_id else None
        capabilities = worker.capabilities if worker is not None else None
    if capabilities is not None and missing_options(params, [capabilities]):
        raise JobFailed("option_unavailable", "Este worker no puede atender alguna de las opciones del escaneo.")


def _folders(ctx: JobContext, project: Project, params: ScanParams, state: Path) -> list[Folder]:
    """Carpetas a escanear, re-resueltas; las que ya no existen se avisan y se saltan (con «forzar», se para)."""
    wanted = params.folders or project.source_subpaths
    if any(f not in project.source_subpaths for f in wanted):
        raise JobFailed("folder_not_saved", "Alguna carpeta ya no es una carpeta de origen del proyecto.")
    result: list[Folder] = []
    for subpath in wanted:
        try:
            absolute = resolve_in(project.source_location, subpath, ctx).absolute
        except JobFailed as exc:
            if exc.code != "folder_missing" or params.force:
                raise
            ctx.log(exc.message, level="warning")
            continue
        # Relativas a la carpeta y ya validadas al guardarlas (sin «..»): la librería las vuelve a resolver.
        excluded = [absolute / rel for rel in params.exclusions.get(subpath, [])]
        result.append(Folder(subpath, absolute, folder_state(state, subpath), excluded))
    if not result:
        raise JobFailed("folder_missing", "Ninguna de las carpetas elegidas existe ya en el origen.")
    return result


def _inside(path: str, root: Path) -> bool:
    return path == str(root) or path.startswith(str(root).rstrip("/") + "/")


def _check_force(folders: list[Folder], output: Path) -> dict[str, list[str]]:
    """Condiciones de «forzar» (borra las salidas de lo que doc_organize no vea): devuelve la caché de cada carpeta.

    Raises:
        JobFailed: La caché de una carpeta tiene documentos de fuera de ella (doc_organize les calcularía una salida
            plana y podría borrar la de otro documento), o una carpeta no se puede leer (doc_organize la trataría como
            vacía y borraría todas sus salidas, G19).
    """
    cached: dict[str, list[str]] = {}
    for folder in folders:
        try:
            with os.scandir(folder.absolute) as entries:
                next(entries, None)
        except OSError:
            raise JobFailed(
                "folder_unreadable", f"No se puede leer la carpeta «{folder.label}»: no se fuerza nada."
            ) from None
        paths = library.cached_paths(output, folder.state)
        outside = sum(1 for path in paths if not _inside(path, folder.absolute))
        if outside:
            raise JobFailed(
                "cache_outside_folders",
                f"La caché de «{folder.label}» tiene {outside} documentos de fuera de la carpeta: «Forzar reconversión» "
                "borraría salidas que no les corresponden. Usa «Vaciar histórico» y vuelve a escanear.",
            )
        cached[folder.subpath] = paths
    return cached


def _preview(ctx: JobContext, folders: list[Folder], output: Path, patterns: list[str]) -> ScanResult:
    """Vista previa de «forzar reconversión»: documentos en caché, cuántos ya no existen, cuántos quedan fuera por una
    exclusión o un patrón (``excluded``, también se borran; no se cuentan además como ``orphaned``) y tamaño de las
    salidas."""
    ctx.progress("preview", 0, None)
    caches = _check_force(folders, output)
    total = sum(len(paths) for paths in caches.values())
    index = missing = excluded = 0
    for folder in folders:
        matcher = cache_exclusions([folder.absolute], folder.excluded, patterns)
        for path in caches[folder.subpath]:
            index += 1
            if index % 200 == 0:
                ctx.check_cancelled()
                ctx.progress("preview", index, total)
            if matcher.covers(path):
                excluded += 1
            elif not os.path.lexists(path):
                missing += 1
    files = size = 0
    for folder in folders:
        tree = measure(library.conversion_dir(output, folder.state, folder.subpath), ctx, "measure_outputs")
        files, size = files + tree.files, size + tree.bytes
    ctx.progress("preview", total, total)
    return ScanResult(cached=total, orphaned=missing, excluded=excluded, output_files=files, output_bytes=size)


def _output_naming(ctx: JobContext, folder: Folder, params: ScanParams, output: Path, *, resumed: bool) -> bool:
    """Si las salidas de ``folder`` conservan la extensión en esta llamada: el ajuste del proyecto al convertir de cero o
    al forzar y, si no, el nombre que ya tienen."""
    wanted = params.extension_in_output
    if params.force and not resumed:
        return wanted
    current = read_output_naming(folder.state)
    if current is None:
        # Sin anotar: sin escanear, o escaneada antes de la 3.19.0 (nombre sin extensión).
        current = wanted and not library.cached_paths(output, folder.state)
    if current != wanted and not resumed:
        ctx.log(
            f"«{folder.label}» sigue con el nombre de salida anterior: para aplicar el ajuste del proyecto, usa "
            "«Forzar reconversión»."
        )
    return current


def _save_failures(ctx: JobContext, project: Project, failures: list[ScanFailure], masker: PathMasker) -> None:
    """Guarda los errores (ya limitados por quien llama a ``MAX_SAVED_ERRORS`` por run)."""
    if not failures:
        return
    with ctx.session_factory() as db:
        db.add_all(
            ScanError(
                run_id=ctx.run_id,
                project_id=project.id,
                path=masker.relative(f.path)[:4096],
                message=masker.text(f.message)[:MAX_MESSAGE],
                retry_count=f.retry_count,
                capped=f.capped,
            )
            for f in failures
        )
        db.commit()


def _mark_used(ctx: JobContext, project: Project, subpath: str) -> None:
    with ctx.session_factory() as db:
        db.execute(
            update(ScannedFolder)
            .where(ScannedFolder.project_id == project.id, ScannedFolder.subpath == subpath)
            .values(used=True, last_scanned_at=utcnow(), last_run_id=ctx.run_id)
        )
        db.commit()


def _accumulate(total: dict[str, Any], outcome: ScanOutcome, *, resumed: bool = False) -> None:
    for key in (*SUMMARY_COUNTS, *SUMMARY_SECONDS):
        if resumed and key in DISCOVERY_COUNTS:
            continue
        value = outcome.summary.get(key)
        if isinstance(value, int | float):
            total[key] = round(total.get(key, 0) + value, 3) if key in SUMMARY_SECONDS else total.get(key, 0) + value
    total["errors"] = total.get("errors", 0) + len(outcome.failures)
    total["warnings"] = total.get("warnings", 0) + len(outcome.warnings)
    if outcome.event_schema_version is not None:
        total["event_schema_version"] = outcome.event_schema_version


def _index(ctx: JobContext, project: Project, paths: ProjectPaths, result: dict[str, Any]) -> None:
    """Pone al día el índice de pasajes con lo convertido; si falla, el escaneo no se da por fallido."""
    try:
        result["search_indexed"] = reindex_project(ctx, project, paths, cancellable=False).documents
    except OSError, sqlite3.Error:
        ctx.log(
            "No se pudo actualizar la búsqueda de texto completo; lánzala desde «Buscar en el contenido».",
            level="warning",
        )


@dataclass
class Resume:
    """Estado entre tramos de un mismo run (``runs.result[RESUME]``).

    Attributes:
        done: Carpetas ya terminadas (se saltan).
        partial: Carpeta en la que paró el tramo anterior (se retoma sin «forzar» ni contar de nuevo el descubrimiento).
        failed: Carpetas que fallaron en tramos anteriores.
    """

    done: set[str]
    partial: str | None
    failed: list[str]

    def dump(self) -> ScanResume:
        return ScanResume(done=sorted(self.done), partial=self.partial, failed=self.failed)


def _previous_segment(ctx: JobContext) -> tuple[dict[str, Any], Resume] | None:
    """Lo guardado por el tramo anterior de este run (recuentos y estado para retomar), o ``None`` si es el primero."""
    with ctx.session_factory() as db:
        stored = db.scalar(select(Run.result).where(Run.id == ctx.run_id))
    previous = parse_result_as(ScanResult, stored, run_id=ctx.run_id)
    if previous is None or (state := previous.resume) is None:
        return None
    result = {key: value for key, value in previous.stored().items() if key != RESUME}
    return result, Resume(done=set(state.done or []), partial=state.partial, failed=list(state.failed or []))


def run(ctx: JobContext, params: ScanParams, project: Project | None) -> ScanResult:
    """Escanea (o, con ``force`` y ``dry_run``, hace la vista previa) y devuelve los recuentos.

    Los recuentos se suman en un diccionario (claves de ``SUMMARY_COUNTS``/``SUMMARY_SECONDS``) y se entregan como
    ``ScanResult`` al terminar, parar o fallar.
    """
    project = require_project(project)
    paths = project_paths(project, ctx)
    source = project.source_location
    output = paths.output.absolute
    folders = _folders(ctx, project, params, paths.state)
    if params.dry_run:
        return _preview(ctx, folders, output, params.ignore_patterns)
    require_rw(project.destination_location)
    _check_worker_options(ctx, params)
    if params.force:
        _check_force(folders, output)
    masker = PathMasker(
        [
            (resolve_in(source, "", ctx).absolute, f"«{source.name}»"),
            (output, "«salidas»"),
            (paths.state, "«estado»"),
        ]
    )
    if not library.models_status(ctx.settings.models_dir).ready:
        ctx.log("Faltan los modelos de Docling: los PDF y las imágenes no se podrán convertir.", level="warning")

    def on_progress(event: ScanProgress) -> None:
        current = masker.relative(event.current) if event.current else None
        ctx.progress(PHASES.get(event.phase, event.phase), event.processed, event.total, current)

    previous = _previous_segment(ctx)
    if previous is None:
        result: dict[str, Any] = {"folders": len(folders), "force": params.force}
        resume = Resume(done=set(), partial=None, failed=[])
    else:
        result, resume = previous
        result["segments"] = int(result.get("segments", 1)) + 1
        ctx.log(f"Tramo {result['segments']}: el escaneo sigue en un proceso nuevo donde lo dejó el anterior.")
    failed = resume.failed
    warned = 0
    saved = min(int(result.get("errors", 0)), MAX_SAVED_ERRORS)
    for index, folder in enumerate(folders, start=1):
        if ctx.cancelled:
            report_times(ctx)
            raise JobCancelled(ScanResult.model_validate(result))
        if folder.subpath in resume.done:
            continue
        resumed = folder.subpath == resume.partial
        if len(folders) > 1:
            ctx.log(f"Carpeta {index} de {len(folders)}: «{folder.label}».")
        if folder.excluded and not resumed:  # una vez por carpeta, no en cada tramo
            count = len(folder.excluded)
            ctx.log(f"«{folder.label}»: {count} {'subcarpeta excluida' if count == 1 else 'subcarpetas excluidas'}.")
        folder.state.mkdir(parents=True, exist_ok=True)
        naming = _output_naming(ctx, folder, params, output, resumed=resumed)
        request = ScanRequest(
            folders=[folder.absolute],
            output_root=output,
            output_subdir=folder.subpath,
            state_root=folder.state,
            models_dir=ctx.settings.models_dir,
            use_ocr=params.use_ocr,
            use_gpu=params.use_gpu,
            # «Forzar» ya vació la caché de la carpeta en el primer tramo: al retomarla, lo convertido no se repite.
            force=params.force and not resumed,
            include_audio_video=params.include_audio_video,
            extract_images=params.extract_images,
            use_picture_description=params.use_picture_description,
            max_conversions=ctx.settings.scan_recycle_documents,
            document_timeout_seconds=ctx.settings.scan_document_timeout_seconds,
            io_retries=ctx.settings.scan_io_retries,
            reuse_hashes=ctx.settings.scan_reuse_hashes,
            exclude_paths=folder.excluded,
            ignore_patterns=params.ignore_patterns,
            capture_owner=params.capture_owner,
            extension_in_output=naming,
            # Al forzar se convierte todo: mirar las salidas solo alargaría los tramos siguientes.
            repair_outputs=params.repair_outputs and not params.force,
            on_planned=partial(write_output_naming, folder.state, naming),
        )
        try:
            outcome = library.run_scan(request, on_progress=on_progress, is_cancelled=lambda: ctx.cancelled)
        except library.EmptySourceError:
            failed.append(folder.label)
            resume.done.add(folder.subpath)
            ctx.log(
                f"No se ha forzado la carpeta «{folder.label}» y no se ha borrado nada: no está disponible o aparece sin "
                "documentos. Comprueba que está montada; si la has vaciado a propósito, usa «Vaciar histórico» y vuelve "
                "a escanear.",
                level="error",
            )
            continue
        except library.DocOrganizeOperationError, OSError:
            # Un corte de red o un fallo de doc_organize en esta carpeta no impide escanear las demás.
            failed.append(folder.label)
            resume.done.add(folder.subpath)
            ctx.log(f"No se pudo escanear la carpeta «{folder.label}».", level="error")
            continue
        if resumed:  # las colisiones se comprueban en cada tramo: ya se contaron en el primero
            outcome.failures = [failure for failure in outcome.failures if not failure.collision]
        _accumulate(result, outcome, resumed=resumed)
        save_times(ctx, outcome.timings, masker.relative)
        room = max(0, MAX_SAVED_ERRORS - saved)
        _save_failures(ctx, project, outcome.failures[:room], masker)
        saved += min(room, len(outcome.failures))
        for warning in outcome.warnings[: max(0, MAX_WARNINGS - warned)]:
            ctx.log(masker.text(warning), level="warning")
        warned += len(outcome.warnings)
        if outcome.recycled and not ctx.cancelled:
            pending = int(outcome.summary.get("remaining") or 0)
            ctx.log(
                f"Tramo {result.get('segments', 1)} terminado: quedan {pending} conversiones en esta carpeta; "
                "el escaneo sigue en un proceso nuevo."
            )
            segment = ScanResult.model_validate(result)
            segment.resume = Resume(resume.done, folder.subpath, failed).dump()
            raise JobRecycle(segment)
        if outcome.cancelled:
            report_times(ctx)
            raise JobCancelled(ScanResult.model_validate(result))
        resume.done.add(folder.subpath)
        _mark_used(ctx, project, folder.subpath)
    if params.force:
        with ctx.session_factory() as db:
            audit.record(
                db,
                action=AuditAction.PROJECT_SCAN_FORCE,
                ctx=WORKER_CONTEXT,
                actor_id=ctx.created_by,
                target_type="project",
                target_id=project.id,
                details={"run_id": ctx.run_id, "converted": result.get("converted", 0), "failed": len(failed)},
            )
            db.commit()
    report_times(ctx)
    for key in OPTIONAL_COUNTS:
        if not result.get(key):
            result.pop(key, None)
    _index(ctx, project, paths, result)
    _freshness(ctx, project)
    if failed:
        result["failed_folders"] = len(failed)
        raise JobFailed(
            "scan_failed",
            f"No se pudieron escanear {len(failed)} de {len(folders)} carpetas.",
            result=ScanResult.model_validate(result),
        )
    ctx.progress("done", 1, 1)
    return ScanResult.model_validate(result)


def _freshness(ctx: JobContext, project: Project) -> None:
    """Tras escanear, si el contexto quedó desactualizado (W4, doc_organize 2.0 F4). Un fallo no estropea el escaneo."""
    from app.jobs.operations.context import refresh_freshness

    try:
        freshness = refresh_freshness(ctx, project)
    except Exception:  # noqa: BLE001 - informativo: el escaneo ya terminó bien
        logger.warning("No se pudo comprobar la frescura del contexto", extra={"project_id": project.id})
        return
    if freshness and not freshness["up_to_date"]:
        ctx.log(
            f"El contexto está desactualizado: {freshness['changed']} cambiados, {freshness['added']} nuevos y "
            f"{freshness['removed']} que ya no están. Reconstrúyelo para incluirlos.",
            level="warning",
        )
