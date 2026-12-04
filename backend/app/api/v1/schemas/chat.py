"""Chat documental sin IA (fase 12): conversaciones, turnos, fuentes y opciones del ámbito."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.v1.schemas._common import _Out

#: Valor de eje ``clave:slug`` (mismo patrón que los filtros de Contexto).
AxisValue = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,40}:[a-z0-9-]{1,128}$")]
ScopeValue = Annotated[str, StringConstraints(max_length=4096)]


class ChatScopeIn(BaseModel):
    """Ámbito del turno (§5). Por defecto, el contexto organizado y solo versiones vigentes. ``domains`` admite ``""``
    para «sin clasificar»."""

    model_config = ConfigDict(extra="forbid")

    corpus: Literal["context", "all"] = Field(
        default="context", description="context: contexto organizado; all: todos los convertidos (explícito)"
    )
    versions: Literal["current", "all"] = "current"
    folders: list[ScopeValue] = Field(default_factory=list, max_length=50)
    domains: list[Annotated[str, StringConstraints(max_length=128)]] = Field(default_factory=list, max_length=50)
    material_types: list[Annotated[str, StringConstraints(max_length=128)]] = Field(default_factory=list, max_length=50)
    axes: list[AxisValue] = Field(default_factory=list, max_length=20)


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)


class ConversationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)


class ConversationOut(_Out):
    id: int
    project_id: int
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationPage(BaseModel):
    items: list[ConversationOut]
    total: int


class TurnCreate(BaseModel):
    """Turno sin IA. ``search``: ``text`` y ``search_mode``; ``count``: ``group_by``; ``list``: ``list_filter`` y
    ``list_value``. ``client_turn_id`` hace el envío idempotente (el mismo id devuelve el turno ya guardado)."""

    model_config = ConfigDict(extra="forbid")

    client_turn_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    operation: Literal["search", "count", "list"]
    scope: ChatScopeIn = Field(default_factory=ChatScopeIn)
    text: str | None = Field(default=None, max_length=200)
    search_mode: Literal["auto", "words", "phrase", "code"] = "auto"
    include_hidden: bool = Field(default=False, description="Incluir índices y texto repetido (marcas de agua)")
    group_by: Literal["domain", "material_type", "folder", "classification", "version"] = "domain"
    list_filter: Literal["all", "domain", "material_type", "unclassified"] = "all"
    list_value: str | None = Field(default=None, max_length=128)


class SourceOut(BaseModel):
    """Fuente ``S<ordinal>`` con su localizador. ``state``: ok, changed (versión anterior; puede no coincidir) o
    unavailable (la fuente ya no está)."""

    ordinal: int
    output: str = Field(description="Markdown relativo a Conversión/ (abre el visor)")
    title: str
    section: str
    page_numbers: list[int]
    kind: Literal["text", "table", "generated", "index", "repeated"]
    quote: str = Field(description="Cita literal (≤ 300 caracteres) para resaltarla en el visor")
    snippet: str = Field(description="Fragmento; las coincidencias van entre U+0002 y U+0003 (texto, nunca HTML)")
    passage_id: str
    context_key: str | None
    state: Literal["ok", "changed", "unavailable"]


class TurnOut(BaseModel):
    """Turno revalidado. ``state=restricted``: depende de documentos que ya no se pueden ver (sin resultado ni
    fuentes). ``result`` depende de la operación (ver la guía); en todas lleva ``coverage`` y ``reasons``."""

    id: int
    seq: int
    client_turn_id: str
    operation: Literal["search", "count", "list"]
    request: dict[str, Any]
    result: dict[str, Any] | None
    state: Literal["completed", "restricted", "error"]
    generation: str | None
    created_at: datetime
    sources: list[SourceOut]
    scope_changed: bool = Field(description="El ámbito cambió respecto al turno anterior")


class TurnPage(BaseModel):
    items: list[TurnOut]
    total: int


class ListItemOut(BaseModel):
    key: str
    title: str
    folder: str
    path: str
    domain: str | None
    material_type: str | None
    material_type_name: str | None
    is_current: bool | None


class ListItemPage(BaseModel):
    items: list[ListItemOut]
    total: int = Field(description="Total actual del listado (recalculado con la exclusión de ahora)")


class ScopeOptionOut(BaseModel):
    key: str
    label: str
    documents: int


class ScopeAxisOut(BaseModel):
    key: str
    name: str
    values: list[ScopeOptionOut]


class ChatScopeOptions(BaseModel):
    """Opciones del ámbito y estado del índice de pasajes."""

    has_context: bool
    folders: list[str]
    domains: list[ScopeOptionOut]
    material_types: list[ScopeOptionOut]
    axes: list[ScopeAxisOut]
    index_status: Literal["ready", "missing", "building"]
    indexed_at: datetime | None
    updating: bool


class OutputAnnotations(BaseModel):
    """Lo que el visor necesita para marcar un documento convertido: descripciones automáticas de imagen (no son
    contenido del documento) y secciones."""

    image_descriptions: list[str]
    sections: list[str]
