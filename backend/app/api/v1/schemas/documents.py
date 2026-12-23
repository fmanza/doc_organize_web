"""Documentos, visor y búsqueda (Fase 5)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.api.v1.schemas._common import _Out


class DocumentOut(_Out):
    """Documento de la caché del proyecto, con rutas relativas a su carpeta de origen (nunca del servidor)."""

    folder: str = Field(description="Carpeta de origen («» = la raíz de la ubicación)")
    path: str = Field(description="Ruta del documento relativa a su carpeta")
    status: str = Field(description="new, modified, unchanged o deleted")
    conversion_status: str | None = Field(description="success, error, pending, in_progress, ocr_pending…")
    error_message: str | None
    error_retry_count: int
    updated_at: datetime
    output_path: str | None = Field(description="Markdown convertido, relativo a Conversión/ (para el visor)")
    mime_type: str | None = Field(default=None, description="Tipo MIME según la extensión (1.5.0)")
    created_at: datetime | None = Field(
        default=None, description="Creación del fichero (1.5.0); nula si el servidor no la da (Linux) o sin escanear"
    )
    file_permissions: str | None = Field(default=None, description="Permisos POSIX en octal (1.5.0); nulos en Windows")
    owner_name: str | None = Field(
        default=None,
        description="Cuenta propietaria (1.5.0): solo si el proyecto la guarda y quien pregunta es owner o admin",
    )
    partial: bool = Field(
        default=False, description="Convertido a medias: hay salida, pero faltan páginas o hubo errores (3.19.0)"
    )


class DocumentPage(BaseModel):
    """Página de documentos del proyecto."""

    items: list[DocumentOut]
    total: int


class IncompleteDocumentOut(BaseModel):
    """Documento convertido al que le faltan páginas (3.19.0)."""

    output_path: str = Field(description="Markdown relativo a Conversión/")
    title: str
    folder: str = Field(description="Carpeta de origen («» = la raíz de la ubicación)")
    path: str | None = Field(description="Original, relativo a su carpeta; nulo si su conversión no lo dice")
    pages_total: int | None
    pages_without_text: int = Field(description="Sin texto: puede ser una página en blanco")
    pages_unknown: int = Field(description="No se llegaron a procesar")


class IncompleteDocumentPage(BaseModel):
    """Página de documentos incompletos, primero los que tienen más páginas sin procesar."""

    items: list[IncompleteDocumentOut]
    total: int
    indexed_at: datetime | None
    index_status: Literal["ready", "missing", "building"] = Field(
        description="Como en la búsqueda: con missing hay que actualizar el índice para saberlo"
    )


class MimeTypeOut(BaseModel):
    """Un tipo MIME de los documentos del proyecto y cuántos hay (doc_organize 1.6.0, G43)."""

    mime_type: str
    count: int


class MimeTypeList(BaseModel):
    """Tipos MIME presentes, de más a menos documentos, para el filtro de la lista (1.6.0)."""

    items: list[MimeTypeOut]


class SubfolderOut(BaseModel):
    """Subcarpeta de una carpeta de origen con cuántos documentos cuelgan de ella (3.4.0, doc_organize 2.9.0)."""

    name: str
    path: str = Field(description="Ruta relativa a la carpeta de origen, con «/»: el valor de «subfolder»")
    count: int


class SubfolderList(BaseModel):
    """Subcarpetas inmediatas, por nombre sin distinguir mayúsculas ni tildes."""

    items: list[SubfolderOut]


class SearchHitOut(_Out):
    """Documento convertido que contiene las palabras buscadas."""

    output_path: str = Field(description="Markdown relativo a Conversión/")
    title: str
    snippet: str = Field(description="Fragmento; las coincidencias van entre U+0002 y U+0003 (texto, nunca HTML)")
    truncated: bool = Field(
        default=False, description="El documento es más largo que lo indexado: lo del final no se encuentra (3.8.0)"
    )


class SearchPage(BaseModel):
    """Resultados de la búsqueda de texto completo; ``indexed_at`` es ``None`` si aún no hay índice.

    Las carpetas excluidas del proyecto (ADR-017) no aparecen ni cuentan (3.8.0)."""

    items: list[SearchHitOut]
    total: int
    indexed_at: datetime | None
    index_status: Literal["ready", "missing", "building"] = Field(
        description=(
            "ready: se puede buscar; missing: no hay índice o es de una versión anterior (hay que actualizarlo); "
            "building: se está creando o la última actualización no terminó (3.8.0)"
        )
    )
    truncated_total: int = Field(
        default=0, description="Documentos visibles indexados solo en parte, con o sin coincidencias (3.8.0)"
    )
