"""``search_index``: pone al día el índice de pasajes del proyecto (fase 12 del chat; §8.2).

El escaneo lo hace también al terminar (``reindex_project``), así que este run solo hace falta para un proyecto
escaneado antes de la 3.9.0 (el índice por documento de la 3.8.0 se sustituye al publicar la primera generación) o si
el índice se ha perdido.

Además del Markdown y el JSON de ``Conversión/``, lee los errores de conversión de la caché de cada carpeta de origen
(para contarlos como no indexados) y las páginas de los PDF originales (cobertura, §8.1). Los originales se abren
dentro de su carpeta de origen, ya resuelta por el resolvedor de ubicaciones, sin seguir enlaces que salgan de ella.
"""

from __future__ import annotations

import unicodedata
from functools import partial
from pathlib import Path

from app.db.models import Project
from app.domain.locations.errors import InvalidRelativePathError
from app.domain.locations.paths import normalize_relative
from app.domain.passages.store import UpdateStats, update
from app.domain.runs.operations import SearchIndexParams
from app.domain.runs.results import SearchIndexResult
from app.domain.scan.state import CONVERSION_DIR, folder_cache
from app.integrations.doc_organize.cache import failed_conversions
from app.integrations.doc_organize.conversion_json import read_conversion_json
from app.integrations.doc_organize.pages import count_pdf_pages
from app.jobs.context import JobContext, JobFailed
from app.jobs.operations._files import ProjectPaths, project_paths, source_folders
from app.jobs.operations.common import require_project


def original_in(folder: Path, source: str) -> Path | None:
    """El original ``source`` dentro de ``folder`` (ya resuelta), o ``None`` si la ruta no es válida, no existe o sale
    de la carpeta. Prueba la forma NFC y la NFD del nombre (el JSON va en NFC; el disco puede guardar cualquiera)."""
    try:
        clean = normalize_relative(source)
    except InvalidRelativePathError:
        return None
    for form in dict.fromkeys((clean, unicodedata.normalize("NFD", clean))):
        try:
            target = (folder / form).resolve(strict=True)
        except OSError:
            continue
        if target.is_relative_to(folder) and target.is_file():
            return target
    return None


def _count_pages(folders: dict[str, Path], folder: str, source: str) -> int | None:
    root = folders.get(folder)
    original = original_in(root, source) if root is not None else None
    return count_pdf_pages(original) if original is not None else None


def reindex_project(ctx: JobContext, project: Project, paths: ProjectPaths, *, cancellable: bool = True) -> UpdateStats:
    """Actualiza el índice de pasajes con progreso y, si ``cancellable``, cancelación.

    Al final de un escaneo no se cancela: lo convertido ya está hecho y una cancelación tardía perdería sus recuentos.
    """
    errors: list[tuple[str, str]] | None
    try:
        resolved = dict(source_folders(ctx, project))
    except JobFailed as exc:
        # Sin origen se indexa igual, sin cobertura de páginas; los errores de conversión de la vez anterior se
        # conservan (sin ellos, «todos los convertidos» parecería completo).
        ctx.log(f"{exc.message} Se indexa sin contar páginas ni leer errores de conversión.", level="warning")
        resolved = {}
    folders = {subpath: absolute.resolve() for subpath, absolute in resolved.items()}
    if resolved or not project.source_subpaths:
        errors = [
            (subpath, source)
            for subpath, absolute in folders.items()
            for source in failed_conversions(folder_cache(paths.state, subpath), root=absolute)
        ]
    else:
        errors = None
    return update(
        paths.state,
        paths.output.absolute / CONVERSION_DIR,
        folders=project.source_subpaths,
        read_json=read_conversion_json,
        page_counter=partial(_count_pages, folders),
        conversion_errors=errors,
        check_cancelled=ctx.check_cancelled if cancellable else lambda: None,
        on_progress=lambda done, total: ctx.progress("search_index", done, total),
    )


def result_of(stats: UpdateStats) -> SearchIndexResult:
    return SearchIndexResult(
        indexed=stats.documents,
        added=stats.added,
        updated=stats.updated,
        removed=stats.removed,
        passages=stats.passages,
        not_indexed=sum(stats.not_indexed.values()),
        unknown_coverage=stats.unknown_coverage,
        truncated=stats.truncated,
    )


def run(ctx: JobContext, params: SearchIndexParams, project: Project | None) -> SearchIndexResult:
    """Reindexa y devuelve los recuentos."""
    project = require_project(project)
    return result_of(reindex_project(ctx, project, project_paths(project, ctx)))
