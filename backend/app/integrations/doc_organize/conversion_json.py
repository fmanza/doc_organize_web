"""Lector del JSON de conversión de doc_organize (capa anticorrupción; fase 12 del chat, G54–G57).

La web lee el JSON con este lector propio (sin importar doc_organize, que no está en el proceso de la API): conserva
``page_numbers``, ``captions`` e ``image_descriptions`` y, desde el formato 2 (doc_organize 2.17.0, G53–G57, G68,
G69), el ``id`` y las ``labels`` de cada fragmento, el ordinal y la hoja de las tablas, ``document_title`` y el
inventario de páginas del bloque ``conversion``. Conoce ese formato y los anteriores.

Lo que falta en un JSON antiguo se trata como desconocido (``degraded``), sin reconvertir nada.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

#: JSON más grande que se lee (más allá, el documento queda sin indexar por tamaño).
MAX_JSON_BYTES: Final = 64 * 1024 * 1024
_DRIVE: Final = re.compile(r"^[A-Za-z]:/")


@dataclass(frozen=True)
class Chunk:
    """Fragmento tal como viene en el JSON de conversión (``HierarchicalChunker`` de doc_organize).

    ``id``, ``labels``, ``table_ordinal`` y ``sheet_name`` solo llegan en el formato 2 (doc_organize ≥ 2.17.0).
    """

    text: str
    headings: tuple[str, ...] = ()
    page_numbers: tuple[int, ...] = ()
    captions: tuple[str, ...] = ()
    image_descriptions: tuple[str, ...] = ()
    id: str | None = None
    labels: tuple[str, ...] = ()
    table_ordinal: int | None = None
    sheet_name: str | None = None

    @property
    def is_table(self) -> bool:
        """Fragmento de tabla según Docling (formato 2; en los anteriores no se sabe y es ``False``)."""
        return "table" in self.labels


@dataclass(frozen=True)
class ConversionRecord:
    """JSON de conversión leído por la capa de integración.

    ``source_path``: ruta del original relativa a la carpeta escaneada, con ``/`` y en NFC (``None`` si falta o es
    absoluta). ``degraded``: qué falta respecto al formato actual (JSON antiguo), o ``None``.
    """

    source_path: str | None
    sha256: str | None
    title: str | None
    chunks: tuple[Chunk, ...]
    degraded: str | None = None
    format_version: str | None = None
    converter_version: str | None = None
    #: Título del documento según Docling (formato 2), distinto de ``title`` (nombre del fichero).
    document_title: str | None = None
    #: Páginas del PDF o imagen según el inventario del formato 2 (``conversion.pages.total``).
    page_total: int | None = None
    #: Páginas sin capa de texto ni texto de OCR (también las que están en blanco) y páginas que no se procesaron
    #: (``conversion.pages.without_text`` y ``unknown``). ``None`` si el documento no lleva inventario.
    pages_without_text: int | None = None
    pages_unknown: int | None = None

    @property
    def format_number(self) -> int | None:
        """``format_version`` como entero (``None`` en los JSON anteriores al formato 2)."""
        return int(self.format_version) if self.format_version and self.format_version.isdigit() else None


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


class ConversionReadError(Exception):
    """El JSON no se puede leer: ``reason`` es ``unreadable`` o ``too_large``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def relative_source(value: object) -> str | None:
    """``source_path`` si es relativo (doc_organize ≥ 0.12.0), con ``/`` y en NFC; ``None`` si falta o es absoluto."""
    if not isinstance(value, str) or not value.strip():
        return None
    posix = value.replace("\\", "/")
    if posix.startswith("/") or _DRIVE.match(posix) or any(part == ".." for part in posix.split("/")):
        return None
    return nfc(posix.strip("/"))


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(nfc(item) for item in value if isinstance(item, str) and item.strip())


def _pages(value: object) -> tuple[int, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(sorted({item for item in value if isinstance(item, int) and not isinstance(item, bool) and item > 0}))


def _positive(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _page_count(pages: object, key: str) -> int | None:
    """Cuántas páginas hay en una lista del inventario (``None`` si no está)."""
    value = pages.get(key) if isinstance(pages, dict) else None
    return len(_pages(value)) if isinstance(value, list) else None


def _text(value: object) -> str | None:
    return nfc(value.strip()) if isinstance(value, str) and value.strip() else None


def _chunk(raw: Any) -> Chunk | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("text"), str):
        return None
    return Chunk(
        text=nfc(raw["text"]),
        headings=_strings(raw.get("headings")),
        page_numbers=_pages(raw.get("page_numbers")),
        captions=_strings(raw.get("captions")),
        image_descriptions=_strings(raw.get("image_descriptions")),
        id=_text(raw.get("id")),
        labels=_strings(raw.get("labels")),
        table_ordinal=_positive(raw.get("table_ordinal")),
        sheet_name=_text(raw.get("sheet")),
    )


def parse_conversion_json(payload: Any) -> ConversionRecord:
    """Convierte el JSON ya decodificado. Lanza ``ConversionReadError("unreadable")`` si no tiene la forma esperada."""
    if not isinstance(payload, dict) or not isinstance(payload.get("chunks"), list):
        raise ConversionReadError("unreadable")
    raw_source = payload.get("source_path")
    source = relative_source(raw_source)
    missing: list[str] = []
    if source is None:
        missing.append("source_path" if not raw_source else "relative_source_path")
    chunks = tuple(chunk for raw in payload["chunks"] if (chunk := _chunk(raw)) is not None)
    if chunks and not any(chunk.page_numbers for chunk in chunks) and "page_numbers" not in payload["chunks"][0]:
        missing.append("page_numbers")
    raw_block = payload.get("conversion")
    block: dict[str, Any] = raw_block if isinstance(raw_block, dict) else {}
    raw_version = block.get("format_version")
    version = raw_version if isinstance(raw_version, int) and not isinstance(raw_version, bool) else None
    raw_pages = block.get("pages")
    sha = payload.get("sha256_hash")
    title = payload.get("title")
    return ConversionRecord(
        source_path=source,
        sha256=sha if isinstance(sha, str) and sha else None,
        title=nfc(title) if isinstance(title, str) and title.strip() else None,
        chunks=chunks,
        degraded=",".join(missing) or None,
        format_version=str(version) if version is not None else None,
        converter_version=str(block["doc_organize"]) if block.get("doc_organize") is not None else None,
        document_title=_text(block.get("document_title")),
        page_total=_positive(raw_pages.get("total")) if isinstance(raw_pages, dict) else None,
        pages_without_text=_page_count(raw_pages, "without_text"),
        pages_unknown=_page_count(raw_pages, "unknown"),
    )


def read_conversion_json(path: Path) -> ConversionRecord:
    """Lee el JSON hermano de un ``.md`` (sin seguir enlaces y con tope de tamaño)."""
    try:
        if path.is_symlink():
            raise ConversionReadError("unreadable")
        if path.stat().st_size > MAX_JSON_BYTES:
            raise ConversionReadError("too_large")
        with path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError) as exc:
        raise ConversionReadError("unreadable") from exc
    return parse_conversion_json(payload)
