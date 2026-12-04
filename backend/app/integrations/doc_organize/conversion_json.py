"""Lector del JSON de conversión de doc_organize (capa anticorrupción; fase 12 del chat, G54–G57).

``parse_conversion_document`` de la librería reduce cada fragmento a ``text`` y ``headings`` (G55), así que la web lee
el JSON con este lector propio, que conserva ``page_numbers``, ``captions`` e ``image_descriptions``. No importa
doc_organize: solo conoce el formato que escribe su conversor (2.15.x, ``converter/converter.py``) y los anteriores.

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
    """Fragmento tal como viene en el JSON de conversión (doc_organize 2.15.x, ``HierarchicalChunker``)."""

    text: str
    headings: tuple[str, ...] = ()
    page_numbers: tuple[int, ...] = ()
    captions: tuple[str, ...] = ()
    image_descriptions: tuple[str, ...] = ()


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


def _chunk(raw: Any) -> Chunk | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("text"), str):
        return None
    return Chunk(
        text=nfc(raw["text"]),
        headings=_strings(raw.get("headings")),
        page_numbers=_pages(raw.get("page_numbers")),
        captions=_strings(raw.get("captions")),
        image_descriptions=_strings(raw.get("image_descriptions")),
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
    sha = payload.get("sha256_hash")
    title = payload.get("title")
    return ConversionRecord(
        source_path=source,
        sha256=sha if isinstance(sha, str) and sha else None,
        title=nfc(title) if isinstance(title, str) and title.strip() else None,
        chunks=chunks,
        degraded=",".join(missing) or None,
        format_version=str(block["format_version"]) if block.get("format_version") is not None else None,
        converter_version=str(block["doc_organize"]) if block.get("doc_organize") is not None else None,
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
