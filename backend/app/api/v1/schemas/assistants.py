"""Esquemas de ``/api/v1/projects/{id}/assistants`` (fase 14). El contenido de una versión es ``AssistantSpec`` del
dominio: el mismo para editar, publicar, exportar e importar."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.chat.assistant_specs import AssistantExport, AssistantSpec

__all__ = [
    "AssistantCreate",
    "AssistantDeleteOut",
    "AssistantDraftUpdate",
    "AssistantDuplicate",
    "AssistantExport",
    "AssistantLock",
    "AssistantOut",
    "AssistantPage",
    "AssistantPreviewIn",
    "AssistantPreviewOut",
    "AssistantSpec",
    "AssistantVersionOut",
]


class AssistantOut(BaseModel):
    """Asistente visible. ``ref``: id o ``builtin.<clave>`` (iniciales, de solo lectura). ``spec``: el borrador para
    quien lo gestiona (si hay), si no la última versión publicada. ``version``: número de la versión mostrada
    (``null`` si es el borrador)."""

    ref: str
    kind: Literal["assistant", "template"]
    scope: Literal["personal", "project", "builtin"]
    status: Literal["draft", "published", "archived"]
    version: int | None
    current_version: int | None
    has_draft: bool
    can_manage: bool
    is_owner: bool
    lock_version: int
    updated_at: datetime | None
    spec: AssistantSpec


class AssistantPage(BaseModel):
    items: list[AssistantOut]
    total: int


class AssistantCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["personal", "project"] = "personal"
    spec: AssistantSpec


class AssistantDraftUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lock_version: int = Field(ge=1)
    spec: AssistantSpec


class AssistantLock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lock_version: int = Field(ge=1)


class AssistantDuplicate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["assistant", "template"] | None = None


class AssistantDeleteOut(BaseModel):
    """``deleted``: se borró. Si ya se había usado en algún turno no se borra: se archiva (``assistant``)."""

    deleted: bool
    assistant: AssistantOut | None


class AssistantVersionOut(BaseModel):
    version: int
    created_at: datetime | None
    spec: AssistantSpec


class AssistantPreviewIn(BaseModel):
    """Vista previa: valores de las variables (sin llamar a ningún modelo). Sin ``version``, el borrador o la última
    publicada."""

    model_config = ConfigDict(extra="forbid")

    version: int | None = Field(default=None, ge=1)
    variables: dict[str, Annotated[str, Field(max_length=4096)]] = Field(default_factory=dict, max_length=10)


class AssistantPreviewOut(BaseModel):
    operation: Literal["search", "answer", "summarize", "compare"]
    text: str | None = Field(description="Pregunta o búsqueda resultante de la plantilla (null si no hay plantilla)")
    instructions: str
    documents: list[str] = Field(description="Documentos de resumir o comparar, en orden")
    limits: dict[str, int]
    output_format: str
