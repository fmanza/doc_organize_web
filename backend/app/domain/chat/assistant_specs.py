"""Definiciones de los asistentes del chat: tipos, especificación validada, exportación, vista y errores."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.core.errors import AppError
from app.db.models import Assistant

AssistantKind = Literal["assistant", "template"]


AssistantScope = Literal["personal", "project"]


AssistantStatus = Literal["draft", "published", "archived"]


AssistantOperation = Literal["search", "answer", "summarize", "compare"]


VariableType = Literal["text", "document", "domain", "version", "enum"]


#: Formato propio de exportación (§11.1): cambiarlo exige subir ``SCHEMA_VERSION``.
EXPORT_FORMAT: Final = "doc_organize_web.assistant"


SCHEMA_VERSION: Final = 1


MAX_VARIABLES: Final = 10


MAX_EXAMPLES: Final = 5


MAX_OPTIONS: Final = 30


#: Límites que un asistente puede bajar (nunca subir) frente a los ajustes del chat.
LIMIT_KEYS: Final = ("max_passages", "max_calls")


_PLACEHOLDER: Final = re.compile(r"\{\{\s*([a-z_]{1,32})\s*\}\}")


_HTML: Final = re.compile(r"<\s*/?\s*[a-zA-Z!]")


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


VariableName = Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,32}$")]


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


def _no_html(value: str) -> str:
    if _HTML.search(value):
        raise ValueError("No se admite HTML.")
    return value


class AssistantVariable(BaseModel):
    """Variable tipada de una plantilla. ``document`` y ``version`` solo en resumir (un ``document``) y comparar (dos
    ``version``, en orden A y B): son el documento sobre el que se trabaja, no texto de la pregunta."""

    model_config = ConfigDict(extra="forbid")

    name: VariableName
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    type: VariableType = "text"
    required: bool = True
    options: list[ShortText] = Field(default_factory=list, max_length=MAX_OPTIONS)
    max_length: int = Field(default=200, ge=1, le=500)

    @model_validator(mode="after")
    def _options(self) -> AssistantVariable:
        if self.type == "enum" and not self.options:
            raise ValueError(f"La variable «{self.name}» de tipo lista necesita opciones.")
        if self.type != "enum" and self.options:
            raise ValueError(f"Solo las variables de tipo lista llevan opciones («{self.name}»).")
        return self


class AssistantLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_passages: int | None = Field(default=None, ge=1, le=100)
    max_calls: int | None = Field(default=None, ge=1, le=50)


class DefaultScope(BaseModel):
    """Ámbito por defecto: solo corpus y versiones (nunca rutas, que son de cada proyecto)."""

    model_config = ConfigDict(extra="forbid")

    corpus: Literal["context", "all"] = "context"
    versions: Literal["current", "all"] = "current"


class AssistantSpec(BaseModel):
    """Contenido de una versión: lo que se edita, se publica, se exporta y se importa."""

    model_config = ConfigDict(extra="forbid")

    kind: AssistantKind = "assistant"
    name: Name
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    instructions: Annotated[str, StringConstraints(max_length=4000)] = ""
    template: Annotated[str, StringConstraints(max_length=2000)] = ""
    variables: list[AssistantVariable] = Field(default_factory=list, max_length=MAX_VARIABLES)
    operation: AssistantOperation = "answer"
    default_scope: DefaultScope = Field(default_factory=DefaultScope)
    output_format: Literal["text", "list", "table"] = "text"
    limits: AssistantLimits = Field(default_factory=AssistantLimits)
    examples: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]] = Field(
        default_factory=list, max_length=MAX_EXAMPLES
    )

    _html = field_validator("name", "description", "instructions", "template")(_no_html)

    @model_validator(mode="after")
    def _coherent(self) -> AssistantSpec:
        names = [v.name for v in self.variables]
        if len(set(names)) != len(names):
            raise ValueError("Hay variables con el mismo nombre.")
        used = set(_PLACEHOLDER.findall(self.template))
        text_vars = {v.name for v in self.variables if v.type in ("text", "domain", "enum")}
        if unknown := used - text_vars:
            raise ValueError(f"La plantilla usa variables que no existen: {', '.join(sorted(unknown))}.")
        docs = [v for v in self.variables if v.type == "document"]
        versions = [v for v in self.variables if v.type == "version"]
        if self.operation == "summarize" and (len(docs) != 1 or versions):
            raise ValueError("Resumir necesita exactamente una variable de tipo documento.")
        if self.operation == "compare" and (len(versions) != 2 or docs):
            raise ValueError("Comparar necesita exactamente dos variables de tipo versión (A y B).")
        if self.operation in ("search", "answer") and (docs or versions):
            raise ValueError("Las variables de documento o versión solo sirven para resumir o comparar.")
        if self.operation == "search" and self.instructions.strip():
            raise ValueError("La búsqueda sin IA no usa instrucciones: déjalas vacías.")
        if self.kind == "template" and self.instructions.strip():
            raise ValueError("Una plantilla de pregunta no lleva instrucciones: crea un asistente.")
        if self.kind == "template" and not self.template.strip():
            raise ValueError("Una plantilla de pregunta necesita el texto de la pregunta.")
        return self


class AssistantExport(AssistantSpec):
    """JSON del formato propio (``format`` y ``schema_version``); sin dueño, ids, proyecto ni turnos."""

    format: Literal["doc_organize_web.assistant"] = EXPORT_FORMAT
    schema_version: Literal[1] = SCHEMA_VERSION


# --- errores ---------------------------------------------------------------------------------------------------------


class AssistantNotFoundError(AppError):
    status = 404
    title = "Asistente no encontrado"
    code = "assistant_not_found"


class AssistantForbiddenError(AppError):
    status = 403
    title = "No puedes cambiar este asistente"
    code = "assistant_forbidden"


class AssistantConflictError(AppError):
    """El borrador cambió desde que se leyó (``lock_version``)."""

    status = 409
    title = "El asistente ha cambiado"
    code = "assistant_conflict"


class AssistantStateError(AppError):
    """La acción no vale en el estado actual (publicar sin borrador, usar uno archivado…)."""

    status = 409
    title = "El asistente no admite esa acción ahora"
    code = "assistant_state"


class AssistantVariableError(AppError):
    status = 422
    title = "Variable del asistente no válida"
    code = "assistant_variable_invalid"


class AssistantOperationError(AppError):
    status = 422
    title = "El asistente no admite esa operación"
    code = "assistant_operation_unavailable"


class AssistantImportError(AppError):
    status = 422
    title = "No se puede importar el asistente"
    code = "assistant_import_invalid"


# --- vistas ----------------------------------------------------------------------------------------------------------


@dataclass
class AssistantView:
    """Asistente visible: el registro (``None`` en los iniciales), la versión mostrada y si el usuario lo gestiona."""

    ref: str
    assistant: Assistant | None
    spec: AssistantSpec
    version: int | None
    has_draft: bool
    can_manage: bool
    kind: str
    scope: str
    status: str
    owner_id: int | None
    lock_version: int
    current_version: int | None
    updated_at: Any
