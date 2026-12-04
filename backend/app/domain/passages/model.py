"""Tipos del índice de pasajes (§8.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final, Literal

# Lo que se lee del JSON de conversión vive en la capa de integración (que no importa el dominio).
from app.integrations.doc_organize.conversion_json import Chunk, ConversionRecord

__all__ = [
    "BuiltDocument",
    "Chunk",
    "ConversionRecord",
    "Coverage",
    "HIDDEN_KINDS",
    "NotIndexedReason",
    "Passage",
    "PassageKind",
]

PassageKind = Literal["text", "table", "generated", "index", "repeated"]
Coverage = Literal["complete", "unknown", "not_applicable"]
#: ``visual``: sin texto y con imágenes (documento visual o pendiente de OCR, §19); ``not_converted``: en el contexto sin
#: conversión (solo en el resumen del ámbito).
NotIndexedReason = Literal["empty", "visual", "unreadable", "no_json", "conversion_error", "too_large", "not_converted"]

#: Tipos que no se devuelven como evidencia salvo búsqueda expresa (§8.1).
HIDDEN_KINDS: Final = frozenset({"index", "repeated"})


@dataclass(frozen=True)
class Passage:
    """Unidad de recuperación con su localizador: ``(documento, generación, sección, ordinal, páginas, cita)``."""

    passage_id: str
    ordinal: int
    kind: PassageKind
    section: str
    text: str
    page_numbers: tuple[int, ...] = ()
    structured: bool = True
    sheet: int | None = None
    content_hash: str = ""


@dataclass(frozen=True)
class BuiltDocument:
    """Pasajes de un documento y lo que se sabe de su cobertura."""

    passages: list[Passage]
    truncated: bool = False
    pages_seen: frozenset[int] = field(default_factory=frozenset)
    visual_only: bool = False
