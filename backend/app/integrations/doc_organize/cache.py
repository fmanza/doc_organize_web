"""Lectura paginada de la caché de doc_organize para la API (WB-5.1).

Es lo único de doc_organize que carga el proceso de la API, y solo al listar documentos: ``doc_organize.cache`` no
importa Docling ni torch (G15; decisión del mantenedor en la Fase 5). Firmas verificadas en el tag ``v2.10.0`` (reverificadas el 2026-12-03, sin cambios desde v2.9.0)::

    async with CacheManager(db_path, read_only=True) as cache:
        await cache.count_entries(search=None, *, relative_to=None, conversion_status=None) -> int
        await cache.load_cache_page(limit, offset, search=None, *, relative_to=None, conversion_status=None,
                                    order_by="file_path", descending=False) -> list[CacheEntry]

``order_by`` y ``descending`` llegan con doc_organize 1.2.0 (G40/L-18, verificados en el wheel): empates por
``file_path`` ascendente y los ``NULL`` al final en los dos sentidos. doc_organize 1.6.0 (G43) añade el orden por
``mime_type``, ``created_time`` y ``owner_name`` (este sin distinguir mayúsculas, ``COLLATE NOCASE``), el filtro
``mime_type`` (uno o varios tipos, igualdad exacta) en ``count_entries`` y ``load_cache_page``, y
``list_mime_types(search=None, *, relative_to=None, conversion_status=None) -> list[tuple[str, int]]``.
doc_organize 2.9.0 añade ``folder=`` (subcarpeta de ``relative_to`` y lo que cuelga de ella) en los tres y
``list_subfolders(parent="", *, relative_to, search=None, conversion_status=None, mime_type=None)
-> list[tuple[str, int]]`` (subcarpetas inmediatas con su recuento), más ``normalize_cache_folder`` (``ValueError``).

Con ``read_only=True`` (G21) la API no escribe en la caché (URI ``mode=ro``, sin WAL, ``CREATE`` ni ``ALTER``) y una
caché que aún no existe da ``CacheNotFoundError``. ``relative_to`` (G22) limita a las entradas bajo la carpeta y hace
que ``search`` mire la ruta **relativa** a ella, no la del contenedor.

doc_organize 3.2.0 (G47) añade ``CacheExclusions.build(*, roots=(), exclude_paths=(), ignore_patterns=())`` con
``covers(file_path) -> bool`` y ``empty``, el criterio exacto del escaneo, y ``exclude: CacheExclusions | None = None``
(solo por nombre, también en solo lectura) en ``count_entries``, ``load_cache_page``, ``list_mime_types`` y
``list_subfolders``: lo excluido se filtra en SQLite sin leer la caché entera. Aquí se construye con
``cache_exclusions`` a partir de rutas absolutas y patrones, para que el dominio no dependa de tipos de doc_organize.

doc_organize 3.6.0 añade ``CacheEntry.partial`` (``bool | None``), el filtro ``partial`` en ``count_entries`` y
``load_cache_page`` e ``include_extension`` en ``resolve_output_paths``. doc_organize 4.3.0 (G80) lo añade también en
``list_mime_types`` y ``list_subfolders``.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal, Protocol

#: Columnas por las que ``documents_page`` ordena (``doc_organize.cache.CacheOrderBy``, doc_organize 1.2.0; las tres
#: últimas desde 1.6.0, G43).
CacheOrder = Literal[
    "file_path",
    "timestamp",
    "conversion_status",
    "status",
    "error_retry_count",
    "mime_type",
    "created_time",
    "owner_name",
]
#: Atributo de ``CachedDocument`` con el valor de cada orden, para mezclar páginas de varias cachés igual que la librería.
ORDER_ATTRIBUTE: Final[dict[CacheOrder, str]] = {
    "file_path": "path",
    "timestamp": "updated_at",
    "conversion_status": "conversion_status",
    "status": "status",
    "error_retry_count": "error_retry_count",
    "mime_type": "mime_type",
    "created_time": "created_time",
    "owner_name": "owner_name",
}
#: Órdenes que la librería hace sin distinguir mayúsculas (``COLLATE NOCASE`` de SQLite: solo las letras ASCII).
CASE_INSENSITIVE_ORDERS: Final[frozenset[CacheOrder]] = frozenset({"owner_name"})


@dataclass(frozen=True)
class CachedDocument:
    """Entrada de caché (``CacheEntry``) con tipos propios; ``path`` es la ruta absoluta del contenedor.

    Attributes:
        path: Ruta absoluta del documento de origen (quien llama la hace relativa antes de mostrarla).
        status: ``new``, ``modified``, ``unchanged`` o ``deleted``.
        conversion_status: ``success``, ``error``, ``pending``… o ``None``.
        error_message: Último error de conversión, sin sanear.
        error_retry_count: Fallos seguidos sin cambios en el fichero.
        updated_at: Marca Unix de la última actualización de la entrada.
        mime_type: Tipo MIME según la extensión (doc_organize 1.5.0); ``None`` en entradas anteriores o extensión
            desconocida.
        created_time: Marca Unix de creación del fichero (``st_birthtime``); ``None`` en Linux o en entradas anteriores.
        file_permissions: Permisos POSIX en octal; ``None`` en Windows o en entradas anteriores.
        owner_name: Cuenta propietaria, solo si el proyecto la guarda (``capture_owner``).
        partial: La conversión tiene salida, pero incompleta (doc_organize 3.6.0); ``False`` en entradas anteriores.
    """

    path: str
    status: str
    conversion_status: str | None
    error_message: str | None
    error_retry_count: int
    updated_at: float
    mime_type: str | None = None
    created_time: float | None = None
    file_permissions: str | None = None
    owner_name: str | None = None
    partial: bool = False


#: Comienzo del error de un documento cuya salida ya es de otro (doc_organize 3.6.0, ``_output_collisions``).
COLLISION_PREFIX: Final = "No se convierte porque iría a la misma salida que "
#: Consejos de doc_organize que nombran una opción suya, y lo que hay que hacer en la web.
_HINTS: Final = (
    (
        re.compile(r"Activa `extension_in_output`[^.]*\."),
        "Activa «Conservar la extensión en el nombre de las salidas» en el proyecto y fuerza la reconversión, o cambia "
        "el nombre de uno de ellos.",
    ),
    (re.compile(r"escanea con `allow_empty_roots`\."), "usa «Vaciar histórico» y vuelve a escanear."),
    (re.compile(r"escanea con `force`\."), "usa «Forzar reconversión»."),
)


def web_message(message: str) -> str:
    """Mensaje de doc_organize con sus consejos en términos de la web (las opciones se llaman de otra forma aquí)."""
    for pattern, advice in _HINTS:
        message = pattern.sub(advice, message)
    return message


class PathMatcher(Protocol):
    """Si una ruta absoluta de la caché queda excluida (``CacheExclusions`` de doc_organize 3.2.0, G47)."""

    @property
    def empty(self) -> bool: ...

    def covers(self, file_path: str) -> bool: ...


def cache_exclusions(roots: Iterable[Path], excluded: Iterable[Path], patterns: Sequence[str]) -> PathMatcher:
    """Exclusiones de un escaneo para las rutas de su caché (ADR-017): ``CacheExclusions.build`` de doc_organize 3.2.0
    (G47), con el mismo criterio que el recorrido del escaneo.

    ``roots`` son las carpetas escaneadas (los patrones se aplican a los tramos por debajo de la que contiene la ruta),
    ``excluded`` las rutas absolutas excluidas y ``patterns`` los patrones ``fnmatch`` de nombre.

    Raises:
        ValueError: Una ruta vacía o un patrón que el escaneo no admite.
    """
    from doc_organize import CacheExclusions

    matcher: PathMatcher = CacheExclusions.build(
        roots=list(roots), exclude_paths=list(excluded), ignore_patterns=list(patterns)
    )
    return matcher


def _exclude(root: Path, excluded: Sequence[Path], patterns: Sequence[str]) -> Any:
    """El ``exclude=`` de ``CacheManager`` para una carpeta, o ``None`` sin exclusiones."""
    if not excluded and not patterns:
        return None
    return cache_exclusions([root], excluded, patterns)


def count_documents(
    cache_db: Path,
    search: str | None = None,
    *,
    root: Path,
    conversion_status: str | None = None,
    mime_type: Sequence[str] | None = None,
    subfolder: str | None = None,
    excluded: Sequence[Path] = (),
    patterns: Sequence[str] = (),
    partial: bool | None = None,
) -> int:
    """Entradas de ``cache_db`` bajo ``root`` (0 si la caché aún no existe), filtradas por ``search`` en la ruta relativa
    a ``root``, por estado de conversión y por tipo MIME (alguno de ``mime_type``, 1.6.0). Sin las cubiertas por
    ``excluded`` (rutas absolutas) y ``patterns`` (3.2.0, G47). ``partial``: solo las que tienen (o no) la salida
    incompleta (3.6.0)."""
    from doc_organize import CacheManager, CacheNotFoundError

    exclude = _exclude(root, excluded, patterns)

    async def _count() -> int:
        async with CacheManager(cache_db, read_only=True) as cache:
            return int(
                await cache.count_entries(
                    search or None,
                    relative_to=root,
                    conversion_status=conversion_status,
                    mime_type=list(mime_type) if mime_type else None,
                    folder=subfolder or None,
                    exclude=exclude,
                    partial=partial,
                )
            )

    try:
        return asyncio.run(_count())
    except CacheNotFoundError:
        return 0


def documents_page(
    cache_db: Path,
    *,
    root: Path,
    limit: int,
    offset: int,
    search: str | None = None,
    conversion_status: str | None = None,
    order_by: CacheOrder = "file_path",
    descending: bool = False,
    mime_type: Sequence[str] | None = None,
    subfolder: str | None = None,
    excluded: Sequence[Path] = (),
    patterns: Sequence[str] = (),
    partial: bool | None = None,
) -> list[CachedDocument]:
    """Página de ``cache_db`` (vacía si la caché aún no existe), con los mismos filtros, ordenada por ``order_by``
    (por ruta si no se dice otra cosa; empates por ruta y los vacíos al final)."""
    if limit <= 0:
        return []
    from doc_organize import CacheManager, CacheNotFoundError

    exclude = _exclude(root, excluded, patterns)

    async def _page() -> list[CachedDocument]:
        async with CacheManager(cache_db, read_only=True) as cache:
            entries = await cache.load_cache_page(
                limit,
                offset,
                search or None,
                relative_to=root,
                conversion_status=conversion_status,
                order_by=order_by,
                descending=descending,
                mime_type=list(mime_type) if mime_type else None,
                folder=subfolder or None,
                exclude=exclude,
                partial=partial,
            )
        return [
            CachedDocument(
                path=entry.file_path,
                status=entry.status.value,
                conversion_status=entry.conversion_status.value if entry.conversion_status else None,
                error_message=web_message(entry.error_message) if entry.error_message else entry.error_message,
                error_retry_count=entry.error_retry_count,
                updated_at=entry.timestamp,
                mime_type=entry.mime_type,
                created_time=entry.created_time,
                file_permissions=entry.file_permissions,
                owner_name=entry.owner_name,
                partial=entry.partial is True,
            )
            for entry in entries
        ]

    try:
        return asyncio.run(_page())
    except CacheNotFoundError:
        return []


#: Errores de conversión que se leen por carpeta para el resumen de cobertura del chat (fase 12); más allá, se cuentan
#: los leídos.
MAX_FAILED_CONVERSIONS: Final = 100_000
_FAILED_PAGE: Final = 1_000


def failed_conversions(cache_db: Path, *, root: Path) -> list[str]:
    """Rutas relativas a ``root`` (con ``/`` y en NFC) de las entradas con ``conversion_status = error`` y que no están
    borradas: documentos de origen sin salida, que el chat cuenta como no indexados (§5)."""
    found: list[str] = []
    offset = 0
    while len(found) < MAX_FAILED_CONVERSIONS:
        page = documents_page(cache_db, root=root, limit=_FAILED_PAGE, offset=offset, conversion_status="error")
        for entry in page:
            if entry.status == "deleted":
                continue
            try:
                relative = Path(entry.path).relative_to(root).as_posix()
            except ValueError:
                continue
            found.append(unicodedata.normalize("NFC", relative))
        if len(page) < _FAILED_PAGE:
            break
        offset += _FAILED_PAGE
    return found[:MAX_FAILED_CONVERSIONS]


def mime_types(
    cache_db: Path,
    search: str | None = None,
    *,
    root: Path,
    conversion_status: str | None = None,
    subfolder: str | None = None,
    excluded: Sequence[Path] = (),
    patterns: Sequence[str] = (),
    partial: bool | None = None,
) -> list[tuple[str, int]]:
    """``(tipo MIME, entradas)`` de ``cache_db`` bajo ``root`` con los mismos filtros que ``count_documents`` (salvo el
    tipo), de más a menos entradas; vacía si la caché aún no existe o es anterior a 1.5.0 (doc_organize 1.6.0, G43)."""
    from doc_organize import CacheManager, CacheNotFoundError

    exclude = _exclude(root, excluded, patterns)

    async def _types() -> list[tuple[str, int]]:
        async with CacheManager(cache_db, read_only=True) as cache:
            found = await cache.list_mime_types(
                search or None,
                relative_to=root,
                conversion_status=conversion_status,
                folder=subfolder or None,
                exclude=exclude,
                partial=partial,
            )
        return [(str(mime), int(count)) for mime, count in found]

    try:
        return asyncio.run(_types())
    except CacheNotFoundError:
        return []


def subfolders(
    cache_db: Path,
    parent: str = "",
    *,
    root: Path,
    search: str | None = None,
    conversion_status: str | None = None,
    mime_type: Sequence[str] | None = None,
    excluded: Sequence[Path] = (),
    patterns: Sequence[str] = (),
    partial: bool | None = None,
) -> list[tuple[str, int]]:
    """``(nombre, entradas)`` de las subcarpetas inmediatas de ``parent`` bajo ``root`` con los mismos filtros que
    ``count_documents`` (doc_organize 2.9.0); vacía si la caché aún no existe. Una subcarpeta con todo excluido no
    aparece.

    Raises:
        ValueError: ``parent`` no válida (``normalize_cache_folder``).
    """
    from doc_organize import CacheManager, CacheNotFoundError

    exclude = _exclude(root, excluded, patterns)

    async def _list() -> list[tuple[str, int]]:
        async with CacheManager(cache_db, read_only=True) as cache:
            found = await cache.list_subfolders(
                parent,
                relative_to=root,
                search=search or None,
                conversion_status=conversion_status,
                mime_type=list(mime_type) if mime_type else None,
                exclude=exclude,
                partial=partial,
            )
        return [(str(name), int(count)) for name, count in found]

    try:
        return asyncio.run(_list())
    except CacheNotFoundError:
        return []


def normalize_subfolder(value: str) -> str:
    """Subcarpeta con ``/`` y sin barras de más (``normalize_cache_folder`` de doc_organize 2.9.0).

    Raises:
        ValueError: Con ``..``, ``.``, segmentos vacíos o caracteres de control.
    """
    from doc_organize.cache import normalize_cache_folder

    return str(normalize_cache_folder(value))


def output_paths(folder: str, relative: str, *, include_extension: bool) -> tuple[str, str, str]:
    """``(markdown, json, imágenes)`` de un documento, relativos a ``Conversión/`` (G20, resuelto en 0.12.0).

    Usa ``resolve_output_paths``/``resolve_images_dir`` de ``doc_organize.projects.layout`` (sin Docling) sobre una raíz
    ficticia: solo importa la ruta relativa del documento dentro de su carpeta de origen. ``include_extension``: la
    salida conserva la extensión (``acta.pdf.md``, doc_organize 3.6.0).
    """
    from doc_organize import resolve_images_dir, resolve_output_paths

    root = Path("/dow-source")
    output = Path("/dow-output")
    target = output / folder if folder else output
    markdown, json_path = resolve_output_paths(
        str(root / relative), target, [str(root)], include_extension=include_extension
    )
    images = resolve_images_dir(markdown)
    markdown_rel, json_rel, images_rel = (p.relative_to(output).as_posix() for p in (markdown, json_path, images))
    return markdown_rel, json_rel, images_rel
