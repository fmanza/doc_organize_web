"""Documentos convertidos y frescura del contexto respecto a ellos."""

from __future__ import annotations

import asyncio
import os
import stat as stat_mode
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app.integrations.doc_organize.context.requests import SourceFolder, _project
from app.integrations.doc_organize.projects import DocOrganizeOperationError

# --- construir y borrar (subproceso del job) -------------------------------------------------------------------------


def _is_file(path: str) -> bool:
    try:
        return stat_mode.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def converted_documents(folders: list[SourceFolder]) -> tuple[list[Any], int]:
    """``ConversionResult`` de los documentos convertidos con éxito cuyo original, ``.md`` y ``.json`` siguen ahí como
    ficheros normales, y cuántos de la caché no (movidos a ``duplicados/``, borrados, sustituidos por enlaces…).

    Mismo criterio que ``_gather_converted_documents`` de la web integrada, por carpeta (una caché y una carpeta de
    conversiones cada una, G18): salidas con ``resolve_output_paths``/``resolve_images_dir``. Se descartan aquí los que
    no están completos: ``Reorganizer`` valida todos antes de copiar y uno solo incompleto pararía la construcción.
    """
    from doc_organize import (
        ConversionResult,
        ConversionStatus,
        load_cache_entries,
        resolve_images_dir,
        resolve_output_paths,
    )

    documents: list[Any] = []
    missing = 0
    for folder in folders:
        if not folder.cache_db.is_file():
            continue
        entries = asyncio.run(load_cache_entries([folder.cache_db]))
        for entry in entries:
            if entry.conversion_status != ConversionStatus.SUCCESS:
                continue
            if not Path(entry.file_path).is_relative_to(folder.root):
                continue
            if folder.skip is not None and folder.skip(entry.file_path):
                continue
            markdown, json_path = resolve_output_paths(
                entry.file_path,
                folder.conversion_dir,
                [str(folder.root)],
                include_extension=folder.extension_in_output,
            )
            if not all(_is_file(str(path)) for path in (entry.file_path, markdown, json_path)):
                missing += 1
                continue
            images = resolve_images_dir(markdown)
            documents.append(
                ConversionResult(
                    source_path=entry.file_path,
                    markdown_path=str(markdown),
                    json_path=str(json_path),
                    images_dir=str(images) if os.path.lexists(images) else None,
                    success=True,
                    # doc_organize 2.0 (F4): la huella del original queda en el contexto para comprobar su frescura.
                    source_sha256=entry.sha256_hash or None,
                )
            )
    return documents, missing


@dataclass(frozen=True)
class Freshness:
    """Si el contexto sigue al día respecto a la caché del último escaneo (``FreshnessReport``, doc_organize 2.0 F4).

    Las rutas son las del contenedor: quien las muestre las hace relativas.
    """

    changed: list[str]
    added: list[str]
    removed: list[str]
    unknown: list[str]
    stale_site: bool

    @property
    def up_to_date(self) -> bool:
        """Sin cambios, altas, bajas ni sitio desfasado (los ``unknown`` no cuentan, como en la librería)."""
        return not (self.changed or self.added or self.removed or self.stale_site)


def context_freshness(
    output_root: Path, folders: list[SourceFolder], *, name: str, created_at: datetime
) -> Freshness | None:
    """Compara el ``context.json`` del proyecto con sus cachés (``check_context_freshness``), sin leer originales ni
    ``.json``. ``None`` si no hay contexto (o no se puede leer: cuenta como sin contexto, G32).

    Raises:
        DocOrganizeOperationError: No se pudieron leer las cachés.
    """
    from doc_organize import (
        ContextError,
        ContextRegistry,
        DocOrganizeError,
        check_context_freshness,
        load_cache_entries,
    )

    project = _project(name, output_root, created_at)
    try:
        context = asyncio.run(ContextRegistry().load_context(project))
    except ContextError, OSError, ValueError:
        return None
    caches = [folder.cache_db for folder in folders if folder.cache_db.is_file()]
    try:
        entries = asyncio.run(load_cache_entries(caches)) if caches else []
    except (DocOrganizeError, OSError) as exc:
        raise DocOrganizeOperationError("No se pudieron leer las cachés del proyecto.") from exc
    in_project = [
        e
        for e in entries
        if any(
            Path(e.file_path).is_relative_to(folder.root) and not (folder.skip is not None and folder.skip(e.file_path))
            for folder in folders
        )
    ]
    report = check_context_freshness(project, context, in_project)
    return Freshness(
        changed=list(report.changed),
        added=list(report.added),
        removed=list(report.removed),
        unknown=list(report.unknown),
        stale_site=bool(report.stale_site),
    )
