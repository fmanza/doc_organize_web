"""Documentos de un proyecto (caché de doc_organize) y salidas convertidas para el visor (WB-5.1, WB-5.2).

Solo consultas: la API no escribe nada en el proyecto. Las cachés son una por carpeta de origen (Fase 4); el listado
las recorre en el orden de las carpetas y, dentro de cada una, por ruta (``load_cache_page``), así que la paginación
es estable aunque crucen varias cachés.
"""

from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Final

from app.core.config import Settings
from app.db.models import Project
from app.domain.documents.errors import (
    FolderNotInProjectError,
    OutputNotFoundError,
    OutputTooLargeError,
    OutputTypeNotAllowedError,
    OwnerOrderForbiddenError,
    SubfolderInvalidError,
)
from app.domain.documents.outputs import ProjectOutputs
from app.domain.documents.paths import DocumentNamer, folder_roots
from app.domain.listing import ListQuery
from app.domain.locations.errors import FolderNotFoundError
from app.domain.locations.paths import join_relative, normalize_relative, resolve_within, run_with_timeout
from app.domain.projects.exclusions import EffectiveExclusion, folder_exclusion
from app.domain.projects.service import state_dir
from app.domain.scan.state import CONVERSION_DIR, folder_cache
from app.integrations.doc_organize import cache as library_cache

#: Tamaño máximo que sirve el visor; lo demás se obtiene con una exportación.
MAX_OUTPUT_BYTES: Final = 20 * 1024 * 1024
#: Tipos que sirve el visor, con ``Content-Type`` fijo. Nada que el navegador ejecute (SVG, HTML, PDF).
OUTPUT_TYPES: Final[dict[str, str]] = {
    ".md": "text/markdown; charset=utf-8",
    ".json": "application/json",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
MAX_ERROR_MESSAGE: Final = 2000


@dataclass(frozen=True)
class DocumentRow:
    """Documento de la caché tal como lo ve el usuario.

    Attributes:
        folder: Carpeta de origen (``""`` = la raíz de la ubicación).
        path: Ruta relativa a la carpeta.
        output_path: Markdown relativo a ``Conversión/`` si se convirtió.
        mime_type: Tipo MIME según la extensión (doc_organize 1.5.0); ``None`` hasta el primer escaneo con 1.5.0.
        created_at: Fecha de creación del fichero; ``None`` si el servidor no la da (Linux) o aún no se escaneó.
        file_permissions: Permisos POSIX en octal; ``None`` en Windows o sin escanear.
        owner_name: Cuenta propietaria; solo si el proyecto la guarda y quien pregunta es ``owner`` (o admin).
        partial: Convertido a medias: hay salida, pero faltan páginas o hubo errores (doc_organize 3.6.0).
    """

    folder: str
    path: str
    status: str
    conversion_status: str | None
    error_message: str | None
    error_retry_count: int
    updated_at: datetime
    output_path: str | None
    mime_type: str | None = None
    created_at: datetime | None = None
    file_permissions: str | None = None
    owner_name: str | None = None
    partial: bool = False


def select_folders(project: Project, folder: str | None) -> list[str]:
    """Carpetas de origen del proyecto (o solo ``folder``, validada).

    Raises:
        FolderNotInProjectError: ``folder`` no es una carpeta de origen del proyecto.
    """
    folders = sorted(project.source_subpaths, key=str.casefold)
    if folder is None:
        return folders
    clean = normalize_relative(folder)
    if clean not in folders:
        raise FolderNotInProjectError(f"«{clean or '(raíz)'}» no es una carpeta de origen del proyecto.")
    return [clean]


def select_subfolder(project: Project, folder: str | None, subfolder: str | None) -> tuple[list[str], str | None]:
    """Carpetas de origen y subcarpeta normalizada del filtro (3.4.0, doc_organize 2.9.0).

    Una subcarpeta es relativa a **una** carpeta de origen: con varias, hay que elegir antes ``folder``. ``""`` es la
    raíz de esa carpeta y no filtra.

    Raises:
        FolderNotInProjectError: ``folder`` no es una carpeta de origen del proyecto.
        SubfolderInvalidError: ``subfolder`` no válida, o varias carpetas de origen sin ``folder``.
    """
    folders = select_folders(project, folder)
    if subfolder is None:
        return folders, None
    try:
        clean = library_cache.normalize_subfolder(subfolder)
    except ValueError as exc:
        raise SubfolderInvalidError(str(exc)) from None
    if not clean:
        return folders, None
    if len(folders) != 1:
        raise SubfolderInvalidError("Con varias carpetas de origen, elige una antes de filtrar por subcarpeta.")
    return folders, clean


#: Orden de la API → orden de la caché de doc_organize (web 1.3.0, G40).
DOCUMENT_ORDER: Final[dict[str, library_cache.CacheOrder]] = {
    "path": "file_path",
    "updated_at": "timestamp",
    "conversion_status": "conversion_status",
    "status": "status",
    "error_retry_count": "error_retry_count",
    # doc_organize 1.6.0 (G43).
    "mime_type": "mime_type",
    "created_at": "created_time",
    "owner_name": "owner_name",
}
#: Tipos MIME como mucho en un filtro (``?mime_type=`` repetido).
MAX_MIME_TYPES: Final = 20

_ASCII_LOWER: Final = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _merge(
    pages: list[tuple[str, list[library_cache.CachedDocument]]], order: library_cache.CacheOrder, descending: bool
) -> list[tuple[str, library_cache.CachedDocument]]:
    """Junta páginas ya ordenadas de varias cachés con el criterio de doc_organize: por ``order`` en el sentido pedido,
    los vacíos al final y los empates por ruta ascendente (los ordenamientos de Python son estables)."""
    attribute = library_cache.ORDER_ATTRIBUTE[order]
    nocase = order in library_cache.CASE_INSENSITIVE_ORDERS
    entries = sorted(((subpath, entry) for subpath, page in pages for entry in page), key=lambda item: item[1].path)
    filled = [item for item in entries if getattr(item[1], attribute) not in (None, "")]
    empty = [item for item in entries if getattr(item[1], attribute) in (None, "")]

    def key(item: tuple[str, library_cache.CachedDocument]) -> Any:
        value = getattr(item[1], attribute)
        # ``COLLATE NOCASE`` de SQLite: solo pliega las letras ASCII; hacer lo mismo mantiene el orden de la librería.
        return value.translate(_ASCII_LOWER) if nocase else value

    filled.sort(key=key, reverse=descending)
    return filled + empty


def list_documents(
    settings: Settings,
    project: Project,
    *,
    folder: str | None = None,
    search: str | None = None,
    conversion_status: str | None = None,
    limit: int,
    offset: int,
    listing: ListQuery | None = None,
    include_owner: bool = False,
    mime_type: list[str] | None = None,
    subfolder: str | None = None,
    exclusion: EffectiveExclusion | None = None,
    partial: bool | None = None,
) -> tuple[list[DocumentRow], int]:
    """Página de documentos del proyecto (o de una carpeta) y el total, con búsqueda en la ruta relativa a su carpeta,
    filtro por estado de conversión y orden (web 1.3.0, doc_organize 1.2.0).

    Con ``include_owner`` (1.5.0) cada fila lleva la cuenta propietaria que guardó el escaneo; sin él, nunca, y
    tampoco se puede ordenar por ella. ``mime_type`` (1.6.0, G43) deja solo los documentos de alguno de esos tipos.
    ``subfolder`` (3.4.0) deja una subcarpeta de la carpeta de origen y lo que cuelga de ella.
    Con ``exclusion`` (la efectiva del proyecto, ADR-017) lo excluido que siga en la caché ni se lista ni cuenta
    (doc_organize 3.2.0, G47: lo filtra la caché en SQL). ``partial`` (3.19.0) deja solo los convertidos a medias, o
    solo los demás.

    Sin orden, o con una sola carpeta, cada caché da su página ya ordenada y se encadenan por carpeta (como siempre).
    Con varias carpetas y otro orden, cada caché da sus ``offset + limit`` primeros y se mezclan: una página profunda
    cuesta más, pero el orden es el mismo que si todo estuviera en una caché.

    Raises:
        FolderNotInProjectError: ``folder`` no es una carpeta de origen del proyecto.
        OwnerOrderForbiddenError: Orden por propietario sin ``include_owner``.
        SubfolderInvalidError: ``subfolder`` no válida o sin una sola carpeta de origen.
    """
    listing = listing or ListQuery()
    if listing.sort == "owner_name" and not include_owner:
        raise OwnerOrderForbiddenError("Ordenar por propietario solo está al alcance de quien puede verlo.")
    types = list(dict.fromkeys(mime_type or [])) or None
    order: library_cache.CacheOrder = DOCUMENT_ORDER[listing.sort] if listing.sort else "file_path"
    descending = listing.sort is not None and listing.order == "desc"
    state = state_dir(settings, project.id)
    search = (search or "").strip() or None
    source = project.source_location
    timeout = settings.location_probe_timeout_seconds
    # La caché guarda las rutas que recibió doc_organize: la carpeta resuelta (la última raíz de folder_roots).
    selected, subfolder = select_subfolder(project, folder, subfolder)
    roots = {subpath: folder_roots(source.container_path, subpath, timeout=timeout) for subpath in selected}
    excluded = {subpath: _excluded(exclusion, subpath, roots[subpath][-1]) for subpath in selected}
    patterns = list(exclusion.patterns) if exclusion else []
    counts = [
        (
            subpath,
            library_cache.count_documents(
                folder_cache(state, subpath),
                search,
                root=folder_root[-1],
                conversion_status=conversion_status,
                mime_type=types,
                subfolder=subfolder,
                excluded=excluded[subpath],
                patterns=patterns,
                partial=partial,
            ),
        )
        for subpath, folder_root in roots.items()
    ]
    total = sum(count for _, count in counts)

    def page_of(subpath: str, size: int, skip: int) -> list[library_cache.CachedDocument]:
        return library_cache.documents_page(
            folder_cache(state, subpath),
            root=roots[subpath][-1],
            limit=size,
            offset=skip,
            search=search,
            conversion_status=conversion_status,
            order_by=order,
            descending=descending,
            mime_type=types,
            subfolder=subfolder,
            excluded=excluded[subpath],
            patterns=patterns,
            partial=partial,
        )

    picked: list[tuple[str, library_cache.CachedDocument]] = []
    with_documents = [(subpath, count) for subpath, count in counts if count > 0]
    if listing.sort is not None and len(with_documents) > 1:
        wanted = offset + limit
        pages = [(subpath, page_of(subpath, min(wanted, count), 0)) for subpath, count in with_documents]
        picked = _merge(pages, order, descending)[offset : offset + limit]
    else:
        skip, wanted = offset, limit
        for subpath, count in counts:
            if wanted <= 0:
                break
            if skip >= count:
                skip -= count
                continue
            page = page_of(subpath, wanted, skip)
            skip = 0
            wanted -= len(page)
            picked.extend((subpath, entry) for entry in page)

    namers = {subpath: DocumentNamer([(subpath, roots[subpath])], source.name) for subpath in roots}
    outputs = ProjectOutputs(state)
    rows = [_row(subpath, entry, namers[subpath], outputs, include_owner=include_owner) for subpath, entry in picked]
    return rows, total


def mime_types(
    settings: Settings,
    project: Project,
    *,
    folder: str | None = None,
    search: str | None = None,
    conversion_status: str | None = None,
    subfolder: str | None = None,
    exclusion: EffectiveExclusion | None = None,
    partial: bool | None = None,
) -> list[tuple[str, int]]:
    """Tipos MIME de los documentos del proyecto (o de una carpeta) con cuántos hay de cada uno, para el filtro de la
    lista (doc_organize 1.6.0, G43): suma los de cada caché, de más a menos documentos y, con empate, por tipo.

    Raises:
        FolderNotInProjectError: ``folder`` no es una carpeta de origen del proyecto.
        SubfolderInvalidError: ``subfolder`` no válida o sin una sola carpeta de origen.
    """
    state = state_dir(settings, project.id)
    search = (search or "").strip() or None
    timeout = settings.location_probe_timeout_seconds
    totals: dict[str, int] = {}
    selected, subfolder = select_subfolder(project, folder, subfolder)
    for subpath in selected:
        root = folder_roots(project.source_location.container_path, subpath, timeout=timeout)[-1]
        for mime, count in library_cache.mime_types(
            folder_cache(state, subpath),
            search,
            root=root,
            conversion_status=conversion_status,
            subfolder=subfolder,
            excluded=_excluded(exclusion, subpath, root),
            patterns=list(exclusion.patterns) if exclusion else [],
            partial=partial,
        ):
            totals[mime] = totals.get(mime, 0) + count
    return sorted(totals.items(), key=lambda item: (-item[1], item[0]))


def subfolders(
    settings: Settings,
    project: Project,
    *,
    folder: str | None = None,
    parent: str = "",
    search: str | None = None,
    conversion_status: str | None = None,
    mime_type: list[str] | None = None,
    exclusion: EffectiveExclusion | None = None,
    partial: bool | None = None,
) -> list[tuple[str, str, int]]:
    """Subcarpetas inmediatas de ``parent`` en la carpeta de origen (``folder``, o la única del proyecto) con cuántos
    documentos cuelgan de cada una, con los filtros de la lista (3.4.0, doc_organize 2.9.0): ``(nombre, ruta, total)``.

    Raises:
        FolderNotInProjectError: ``folder`` no es una carpeta de origen del proyecto.
        SubfolderInvalidError: ``parent`` no válida, o varias carpetas de origen sin ``folder``.
    """
    selected = select_folders(project, folder)
    if len(selected) != 1:
        raise SubfolderInvalidError("Con varias carpetas de origen, elige una antes de ver sus subcarpetas.")
    try:
        clean = library_cache.normalize_subfolder(parent)
    except ValueError as exc:
        raise SubfolderInvalidError(str(exc)) from None
    subpath = selected[0]
    timeout = settings.location_probe_timeout_seconds
    root = folder_roots(project.source_location.container_path, subpath, timeout=timeout)[-1]
    found = library_cache.subfolders(
        folder_cache(state_dir(settings, project.id), subpath),
        clean,
        root=root,
        search=(search or "").strip() or None,
        conversion_status=conversion_status,
        mime_type=list(dict.fromkeys(mime_type or [])) or None,
        excluded=_excluded(exclusion, subpath, root),
        patterns=list(exclusion.patterns) if exclusion else [],
        partial=partial,
    )
    return [(name, f"{clean}/{name}" if clean else name, count) for name, count in found]


def _excluded(exclusion: EffectiveExclusion | None, folder: str, root: Path) -> list[Path]:
    """Rutas excluidas de la carpeta de origen ``folder``, absolutas bajo la raíz que guarda su caché."""
    return folder_exclusion(exclusion, folder, root) if exclusion else []


def _row(
    subpath: str,
    entry: library_cache.CachedDocument,
    namer: DocumentNamer,
    outputs: ProjectOutputs,
    *,
    include_owner: bool,
) -> DocumentRow:
    """Fila de ``entry`` con su ruta relativa a ``subpath`` y los mensajes sin rutas del servidor."""
    parts = namer.split(entry.path)
    relative = parts[1] if parts else Path(entry.path).name
    converted = entry.conversion_status == "success" and parts
    return DocumentRow(
        folder=subpath,
        path=relative,
        status=entry.status,
        conversion_status=entry.conversion_status,
        error_message=namer.text(entry.error_message)[:MAX_ERROR_MESSAGE] if entry.error_message else None,
        error_retry_count=entry.error_retry_count,
        updated_at=datetime.fromtimestamp(entry.updated_at, UTC),
        output_path=outputs.paths(subpath, relative).markdown if converted else None,
        mime_type=entry.mime_type,
        created_at=datetime.fromtimestamp(entry.created_time, UTC) if entry.created_time is not None else None,
        file_permissions=entry.file_permissions,
        owner_name=entry.owner_name if include_owner else None,
        partial=entry.partial,
    )


@dataclass(frozen=True)
class OutputContent:
    """Salida leída para el visor: nombre del fichero, contenido y ``Content-Type`` fijo."""

    name: str
    content: bytes
    content_type: str


def read_inside(target: Path, root: Path, *, max_bytes: int | None = None) -> bytes:
    """Lee ``target`` si, **una vez abierto**, sigue siendo un fichero normal dentro de ``root``.

    Se comprueba el descriptor y no solo la ruta: si alguien cambia el fichero o una carpeta por un enlace simbólico
    entre la comprobación y la lectura, lo abierto ya no está dentro de ``root`` y no se sirve. También lo usan el
    manifiesto de taxonomía y el sitio de contexto (Fase 7).
    """
    if max_bytes is None:
        max_bytes = MAX_OUTPUT_BYTES
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(target, flags)
    except OSError:
        raise OutputNotFoundError() from None
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise OutputNotFoundError()
        proc = Path(f"/proc/self/fd/{handle.fileno()}")
        opened = Path(os.readlink(proc)) if proc.is_symlink() else target
        if not opened.is_relative_to(root):
            raise OutputNotFoundError()
        too_large = f"El fichero pasa de {max_bytes // (1024 * 1024) or 1} MB: descárgalo con «Exportar»."
        if info.st_size > max_bytes:
            raise OutputTooLargeError(too_large)
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise OutputTooLargeError(too_large)
    return data


def read_output(settings: Settings, project: Project, path: str) -> OutputContent:
    """Fichero de ``Conversión/`` del proyecto que pide el visor, con su ``Content-Type``.

    Pasa por el resolvedor de ubicaciones; el fichero, una vez resuelto y abierto, debe seguir dentro de
    ``Conversión/``. Inexistente o fuera dan el mismo error. El JSON se sirve sin rutas del contenedor (G23).

    Raises:
        InvalidRelativePathError: Ruta no relativa o con ``..``.
        OutputTypeNotAllowedError: Extensión que el visor no sirve.
        OutputNotFoundError: No existe, no es un fichero normal o queda fuera de ``Conversión/``.
        OutputTooLargeError: Supera ``MAX_OUTPUT_BYTES``.
        LocationUnavailableError: La ubicación destino no responde.
    """
    clean = normalize_relative(path)
    content_type = OUTPUT_TYPES.get(Path(clean).suffix.lower())
    if not clean:
        raise OutputNotFoundError()
    if content_type is None:
        raise OutputTypeNotAllowedError("El visor solo muestra Markdown, JSON e imágenes PNG, JPEG, GIF o WebP.")
    destination = project.destination_location
    timeout = settings.location_probe_timeout_seconds
    try:
        conversion = resolve_within(
            Path(destination.container_path),
            join_relative(project.destination_subpath, CONVERSION_DIR),
            timeout=timeout,
        )
    except FolderNotFoundError:
        raise OutputNotFoundError() from None

    def _read() -> tuple[Path, bytes]:
        try:
            target = (conversion.absolute / clean).resolve(strict=True)
        except OSError:
            raise OutputNotFoundError() from None
        if not target.is_relative_to(conversion.absolute):
            raise OutputNotFoundError()
        return target, read_inside(target, conversion.absolute)

    target, data = run_with_timeout(_read, timeout, root=Path(destination.container_path))
    if content_type == "application/json":
        data = json_output(project, data, clean)
    return OutputContent(name=target.name, content=data, content_type=content_type)


def project_namer(settings: Settings, project: Project) -> DocumentNamer:
    """Nombres de documentos relativos a las carpetas de origen del proyecto (sin rutas del contenedor)."""
    source = project.source_location
    timeout = settings.location_probe_timeout_seconds
    return DocumentNamer(
        [
            (subpath, folder_roots(source.container_path, subpath, timeout=timeout))
            for subpath in project.source_subpaths
        ],
        source.name,
    )


def _folder_of(project: Project, output: str) -> str | None:
    """Carpeta de origen a la que pertenece una salida (``<carpeta>/…`` dentro de ``Conversión/``)."""
    matches = [f for f in project.source_subpaths if f == "" or output.startswith(f"{f}/")]
    return max(matches, key=len) if matches else None


def json_output(project: Project, raw: bytes, output: str) -> bytes:
    """JSON de un documento convertido con ``source_path`` relativa a la carpeta de origen (``2024/facturas/a.pdf``).

    Desde doc_organize 0.12.0 (G23) ``source_path`` ya es relativa a la carpeta escaneada (``facturas/a.pdf``): se le
    antepone la carpeta. Los JSON convertidos antes llevan la ruta absoluta del contenedor: desde la 3.0 ya no se
    reescribe y queda solo el nombre del fichero (nunca la ruta del contenedor) hasta «Forzar reconversión». Si el
    fichero no es un objeto JSON válido, se sirve tal cual.
    """
    try:
        data = json.loads(raw)
    except ValueError:
        return raw
    source = data.get("source_path") if isinstance(data, dict) else None
    if not isinstance(source, str):
        return raw
    if source.startswith("/"):  # doc_organize < 0.12.0: solo el nombre, sin la ruta del contenedor
        data["source_path"] = PurePosixPath(source).name
    else:
        folder = _folder_of(project, output)
        data["source_path"] = f"{folder}/{source}" if folder else source
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


# --- visor del chat (fase 12) ----------------------------------------------------------------------------------------

_IMAGE_TYPES: Final = frozenset(t for t in OUTPUT_TYPES.values() if t.startswith("image/"))


def image_for_markdown(settings: Settings, project: Project, markdown: str, reference: str) -> OutputContent:
    r"""Imagen que referencia el Markdown ``markdown`` (relativo a ``Conversión/``) con ``reference``, relativa a él.

    La referencia se normaliza aquí (G59: doc_organize escribe ``\`` en Windows) y se rechaza si es absoluta, remota
    o sale de ``Conversión/``; después pasa por ``read_output`` (resolvedor y lectura dentro de la carpeta).

    Raises:
        InvalidRelativePathError: ``markdown`` no es relativo.
        OutputTypeNotAllowedError: No es una imagen.
        OutputNotFoundError: No existe, o la referencia es absoluta, remota o sale de ``Conversión/``.
    """
    md = normalize_relative(markdown)
    ref = reference.strip().replace("\\", "/")
    if not md.lower().endswith(".md") or not ref or ":" in ref or ref.startswith("/"):
        raise OutputNotFoundError()
    parts: list[str] = []
    for part in [*PurePosixPath(md).parent.parts, *ref.split("/")]:
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                raise OutputNotFoundError()
            parts.pop()
        else:
            parts.append(part)
    target = "/".join(parts)
    if OUTPUT_TYPES.get(Path(target).suffix.lower()) not in _IMAGE_TYPES:
        raise OutputTypeNotAllowedError("Solo se sirven imágenes PNG, JPEG, GIF o WebP.")
    return read_output(settings, project, target)


@dataclass(frozen=True)
class OutputAnnotations:
    """Descripciones automáticas de imagen, secciones e inventario de páginas de una salida, del JSON de conversión.

    ``pages``: ``(total, sin texto, sin procesar)``; ``None`` si el documento no tiene páginas o su JSON no las cuenta.
    """

    image_descriptions: list[str]
    sections: list[str]
    pages: tuple[int, int, int] | None = None


def output_annotations(settings: Settings, project: Project, markdown: str) -> OutputAnnotations:
    """Anotaciones del ``.md`` (vacías si no tiene JSON o no se puede leer).

    Raises:
        InvalidRelativePathError: Ruta no relativa.
        OutputTypeNotAllowedError: No es un ``.md``.
    """
    from app.integrations.doc_organize.conversion_json import ConversionReadError, parse_conversion_json

    md = normalize_relative(markdown)
    if not md.lower().endswith(".md"):
        raise OutputTypeNotAllowedError("Las anotaciones son de un Markdown convertido.")
    try:
        data = read_output(settings, project, f"{md[:-3]}.json").content
        record = parse_conversion_json(json.loads(data))
    except OutputNotFoundError, OutputTooLargeError, ConversionReadError, ValueError:
        return OutputAnnotations(image_descriptions=[], sections=[])
    descriptions = list(dict.fromkeys(d for chunk in record.chunks for d in chunk.image_descriptions))
    sections = list(dict.fromkeys(h for chunk in record.chunks for h in chunk.headings))
    pages = None
    if record.page_total is not None and record.pages_without_text is not None and record.pages_unknown is not None:
        pages = (record.page_total, record.pages_without_text, record.pages_unknown)
    return OutputAnnotations(image_descriptions=descriptions, sections=sections, pages=pages)
