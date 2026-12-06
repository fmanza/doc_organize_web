"""Asistentes y plantillas de pregunta del chat (fase 14, §11.1; ADR-019 §10).

- Un **asistente** reúne instrucciones, operación, ámbito por defecto, formato y límites para una finalidad; una
  **plantilla de pregunta** es un asistente sin instrucciones, con el texto de la pregunta y sus variables (D2).
- Son de un proyecto (D1): ``personal`` (solo su dueño) o ``project`` (lo ven los miembros; lo gestionan ``editor`` y
  ``owner``). Las versiones publicadas no cambian; cada turno guarda la versión usada.
- **Nunca amplían nada**: la operación tiene que estar disponible, el ámbito se resuelve con los permisos actuales, los
  límites solo bajan los ajustes y las instrucciones van como texto del usuario, por debajo de las reglas del prompt
  interno (D5).
- Los recursos iniciales (``BUILTINS``) están en código, son de solo lectura y se pueden duplicar (D3).
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Annotated, Any, Final, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.models import Assistant, AssistantVersion, ChatTurn, Project, ProjectMember, User, utcnow
from app.domain.chat.scope import ChatScope, resolve
from app.domain.identity import audit
from app.domain.identity.audit import AuditAction, RequestContext
from app.domain.projects.service import ROLE_RANK, ProjectAccess

logger = logging.getLogger(__name__)

AssistantKind = Literal["assistant", "template"]
AssistantScope = Literal["personal", "project"]
AssistantStatus = Literal["draft", "published", "archived"]
AssistantOperation = Literal["search", "answer", "summarize", "compare"]
VariableType = Literal["text", "document", "domain", "version", "enum"]

#: Formato propio de exportación (§11.1): cambiarlo exige subir ``SCHEMA_VERSION``.
EXPORT_FORMAT: Final = "doc_organize_web.assistant"
SCHEMA_VERSION: Final = 1
#: Tope del JSON importado (bytes, ya serializado).
IMPORT_MAX_BYTES: Final = 64 * 1024
MAX_VARIABLES: Final = 10
MAX_EXAMPLES: Final = 5
MAX_OPTIONS: Final = 30
#: Límites que un asistente puede bajar (nunca subir) frente a los ajustes del chat.
LIMIT_KEYS: Final = ("max_passages", "max_calls")
BUILTIN_PREFIX: Final = "builtin."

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


# --- recursos iniciales ----------------------------------------------------------------------------------------------

BUILTINS: Final[dict[str, AssistantSpec]] = {
    "search_evidence": AssistantSpec(
        kind="template",
        name="Buscar evidencias",
        description="Busca sin IA los pasajes que mencionan unos términos, con extractos y filtros del ámbito.",
        template="{{terminos}}",
        variables=[AssistantVariable(name="terminos", label="Qué buscar", max_length=200)],
        operation="search",
    ),
    "summarize_document": AssistantSpec(
        kind="assistant",
        name="Resumir documento",
        description="Resume un documento con IA: ideas principales con su cita y lo que no se ha cubierto.",
        instructions=(
            "Resume las ideas principales del documento, cada una con su cita. Indica qué partes no se han cubierto."
        ),
        variables=[AssistantVariable(name="documento", label="Documento", type="document")],
        operation="summarize",
        output_format="list",
    ),
    "compare_versions": AssistantSpec(
        kind="assistant",
        name="Comparar versiones",
        description="Compara dos versiones de un documento: diferencias calculadas e interpretación citada aparte.",
        instructions=(
            "Separa las diferencias calculadas de su interpretación y cita cada afirmación en la versión de la que "
            "habla."
        ),
        variables=[
            AssistantVariable(name="version_a", label="Versión A (anterior)", type="version"),
            AssistantVariable(name="version_b", label="Versión B (posterior)", type="version"),
        ],
        operation="compare",
    ),
}
BUILTIN_VERSION: Final = 1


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


def _spec(row: AssistantVersion) -> AssistantSpec:
    return AssistantSpec.model_validate(
        {
            "kind": "assistant",
            "name": row.name,
            "description": row.description,
            "instructions": row.instructions,
            "template": row.template,
            "variables": row.variables,
            "operation": row.operation,
            "default_scope": row.default_scope,
            "output_format": row.output_format,
            "limits": row.limits,
            "examples": row.examples,
        }
    )


def _fill(row: AssistantVersion, spec: AssistantSpec) -> None:
    row.name = spec.name
    row.description = spec.description
    row.instructions = spec.instructions
    row.template = spec.template
    row.variables = [v.model_dump() for v in spec.variables]
    row.operation = spec.operation
    row.default_scope = spec.default_scope.model_dump()
    row.output_format = spec.output_format
    row.limits = spec.limits.model_dump(exclude_none=True)
    row.examples = list(spec.examples)


def can_manage(access: ProjectAccess, user: User, assistant: Assistant) -> bool:
    """Personal: su dueño. De proyecto: ``editor`` u ``owner`` del proyecto."""
    if assistant.scope == "personal":
        return assistant.owner_id == user.id
    return ROLE_RANK[access.role] >= ROLE_RANK["editor"]


def _visible(access: ProjectAccess, user: User, assistant: Assistant) -> bool:
    """Del proyecto y personal propio o de proyecto; uno de proyecto sin publicar solo lo ve quien lo gestiona."""
    if assistant.project_id != access.project.id:
        return False
    if assistant.scope == "personal":
        return assistant.owner_id == user.id
    return assistant.current_version is not None or can_manage(access, user, assistant)


def _versions(db: Session, assistant_id: int) -> list[AssistantVersion]:
    return list(
        db.scalars(
            select(AssistantVersion)
            .where(AssistantVersion.assistant_id == assistant_id)
            .order_by(AssistantVersion.version)
        )
    )


def _draft(db: Session, assistant_id: int) -> AssistantVersion | None:
    return db.scalars(
        select(AssistantVersion).where(
            AssistantVersion.assistant_id == assistant_id, AssistantVersion.published.is_(False)
        )
    ).first()


def _view(db: Session, access: ProjectAccess, user: User, assistant: Assistant, *, prefer_draft: bool) -> AssistantView:
    versions = _versions(db, assistant.id)
    draft = next((v for v in versions if not v.published), None)
    published = [v for v in versions if v.published]
    manage = can_manage(access, user, assistant)
    shown = draft if (draft is not None and (prefer_draft and manage or not published)) else published[-1]
    spec = _spec(shown).model_copy(update={"kind": assistant.kind})
    return AssistantView(
        ref=str(assistant.id),
        assistant=assistant,
        spec=spec,
        version=shown.version if shown.published else None,
        has_draft=draft is not None,
        can_manage=manage,
        kind=assistant.kind,
        scope=assistant.scope,
        status=assistant.status,
        owner_id=assistant.owner_id,
        lock_version=assistant.lock_version,
        current_version=assistant.current_version,
        updated_at=assistant.updated_at,
    )


def _builtin_view(key: str) -> AssistantView:
    spec = BUILTINS[key]
    return AssistantView(
        ref=BUILTIN_PREFIX + key,
        assistant=None,
        spec=spec,
        version=BUILTIN_VERSION,
        has_draft=False,
        can_manage=False,
        kind=spec.kind,
        scope="builtin",
        status="published",
        owner_id=None,
        lock_version=0,
        current_version=BUILTIN_VERSION,
        updated_at=None,
    )


# --- consulta --------------------------------------------------------------------------------------------------------


def list_assistants(
    db: Session,
    access: ProjectAccess,
    user: User,
    *,
    kind: AssistantKind | None = None,
    status: AssistantStatus | None = None,
    q: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[AssistantView], int]:
    """Iniciales (salvo que se filtre por estado distinto de publicado) y los visibles del proyecto, por nombre."""
    rows = db.scalars(
        select(Assistant).where(
            Assistant.project_id == access.project.id,
            (Assistant.scope == "project") | (Assistant.owner_id == user.id),
        )
    ).all()
    views = [_builtin_view(key) for key in BUILTINS] + [
        _view(db, access, user, row, prefer_draft=True) for row in rows if _visible(access, user, row)
    ]
    needle = (q or "").strip().casefold()
    views = [
        v
        for v in views
        if (kind is None or v.kind == kind)
        and (status is None or v.status == status)
        and (not needle or needle in v.spec.name.casefold() or needle in v.spec.description.casefold())
    ]
    views.sort(key=lambda v: (v.assistant is not None, v.spec.name.casefold()))
    return views[offset : offset + limit], len(views)


def get(db: Session, access: ProjectAccess, user: User, ref: str) -> AssistantView:
    """Raises: AssistantNotFoundError: No existe o no es visible (404 uniforme)."""
    if ref.startswith(BUILTIN_PREFIX):
        key = ref.removeprefix(BUILTIN_PREFIX)
        if key not in BUILTINS:
            raise AssistantNotFoundError()
        return _builtin_view(key)
    return _view(db, access, user, _row(db, access, user, ref), prefer_draft=True)


def _row(db: Session, access: ProjectAccess, user: User, ref: str) -> Assistant:
    if ref.removeprefix(BUILTIN_PREFIX) in BUILTINS and ref.startswith(BUILTIN_PREFIX):
        raise AssistantForbiddenError("Los asistentes iniciales son de solo lectura: duplícalo para cambiarlo.")
    if not ref.isdigit():
        raise AssistantNotFoundError()
    assistant = db.get(Assistant, int(ref))
    if assistant is None or not _visible(access, user, assistant):
        raise AssistantNotFoundError()
    return assistant


def versions(db: Session, access: ProjectAccess, user: User, ref: str) -> list[tuple[int, AssistantSpec, Any]]:
    """Versiones publicadas (número, contenido, fecha), de la más antigua a la más reciente."""
    if ref.startswith(BUILTIN_PREFIX):
        return [(BUILTIN_VERSION, get(db, access, user, ref).spec, None)]
    assistant = _row(db, access, user, ref)
    return [
        (v.version, _spec(v).model_copy(update={"kind": assistant.kind}), v.created_at)
        for v in _versions(db, assistant.id)
        if v.published
    ]


def get_version(db: Session, access: ProjectAccess, user: User, ref: str, version: int) -> AssistantSpec:
    for number, spec, _ in versions(db, access, user, ref):
        if number == version:
            return spec
    raise AssistantNotFoundError("Esa versión no existe.")


# --- cambios ---------------------------------------------------------------------------------------------------------


def _require_manage(access: ProjectAccess, user: User, assistant: Assistant) -> None:
    if not can_manage(access, user, assistant):
        raise AssistantForbiddenError()


def _audit(db: Session, action: str, ctx: RequestContext, user: User, assistant: Assistant, **details: Any) -> None:
    audit.record(
        db,
        action=action,
        ctx=ctx,
        actor_id=user.id,
        target_type="assistant",
        target_id=assistant.id,
        details={"project_id": assistant.project_id, "scope": assistant.scope, **details},
    )


def create(
    db: Session,
    access: ProjectAccess,
    user: User,
    spec: AssistantSpec,
    *,
    scope: AssistantScope,
    ctx: RequestContext,
    action: str = AuditAction.ASSISTANT_CREATE,
) -> AssistantView:
    """Crea el asistente con su borrador. De proyecto solo un ``editor`` u ``owner``."""
    if scope == "project" and ROLE_RANK[access.role] < ROLE_RANK["editor"]:
        raise AssistantForbiddenError("Solo un editor o el propietario crean asistentes del proyecto.")
    now = utcnow()
    assistant = Assistant(
        project_id=access.project.id,
        owner_id=user.id,
        kind=spec.kind,
        scope=scope,
        status="draft",
        lock_version=1,
        created_at=now,
        updated_at=now,
    )
    db.add(assistant)
    db.flush()
    draft = AssistantVersion(assistant_id=assistant.id, version=1, published=False, created_by=user.id, created_at=now)
    _fill(draft, spec)
    db.add(draft)
    _audit(db, action, ctx, user, assistant, kind=spec.kind)
    db.commit()
    return _view(db, access, user, assistant, prefer_draft=True)


def _next_number(db: Session, assistant_id: int) -> int:
    top = db.scalar(select(func.max(AssistantVersion.version)).where(AssistantVersion.assistant_id == assistant_id))
    return (top or 0) + 1


def _bump(assistant: Assistant, lock_version: int) -> None:
    if assistant.lock_version != lock_version:
        raise AssistantConflictError("Otra persona lo ha cambiado: vuelve a abrirlo antes de guardar.")
    assistant.lock_version += 1
    assistant.updated_at = utcnow()


def save_draft(
    db: Session, access: ProjectAccess, user: User, ref: str, spec: AssistantSpec, *, lock_version: int
) -> AssistantView:
    """Guarda el borrador (lo crea a partir de la última publicada si no hay). El tipo no cambia."""
    assistant = _row(db, access, user, ref)
    _require_manage(access, user, assistant)
    if assistant.status == "archived":
        raise AssistantStateError("Desarchívalo antes de editarlo.")
    if spec.kind != assistant.kind:
        raise AssistantOperationError("No se puede cambiar el tipo: duplícalo como el otro tipo.")
    _bump(assistant, lock_version)
    draft = _draft(db, assistant.id)
    if draft is None:
        draft = AssistantVersion(
            assistant_id=assistant.id,
            version=_next_number(db, assistant.id),
            published=False,
            created_by=user.id,
            created_at=utcnow(),
        )
        db.add(draft)
    _fill(draft, spec)
    db.commit()
    return _view(db, access, user, assistant, prefer_draft=True)


def publish(
    db: Session, access: ProjectAccess, user: User, ref: str, *, lock_version: int, ctx: RequestContext
) -> AssistantView:
    """Convierte el borrador en una versión publicada inmutable."""
    assistant = _row(db, access, user, ref)
    _require_manage(access, user, assistant)
    draft = _draft(db, assistant.id)
    if draft is None:
        raise AssistantStateError("No hay cambios sin publicar.")
    _bump(assistant, lock_version)
    draft.published = True
    draft.created_at = utcnow()
    assistant.current_version = draft.version
    assistant.status = "published"
    _audit(db, AuditAction.ASSISTANT_PUBLISH, ctx, user, assistant, version=draft.version)
    db.commit()
    return _view(db, access, user, assistant, prefer_draft=True)


def set_archived(
    db: Session, access: ProjectAccess, user: User, ref: str, archived: bool, *, ctx: RequestContext
) -> AssistantView:
    assistant = _row(db, access, user, ref)
    _require_manage(access, user, assistant)
    assistant.status = "archived" if archived else ("published" if assistant.current_version else "draft")
    assistant.lock_version += 1
    assistant.updated_at = utcnow()
    _audit(db, AuditAction.ASSISTANT_ARCHIVE if archived else AuditAction.ASSISTANT_UNARCHIVE, ctx, user, assistant)
    db.commit()
    return _view(db, access, user, assistant, prefer_draft=True)


def duplicate(
    db: Session, access: ProjectAccess, user: User, ref: str, *, kind: AssistantKind | None, ctx: RequestContext
) -> AssistantView:
    """Copia personal de la versión visible (también de los iniciales), como borrador nuevo."""
    source = get(db, access, user, ref)
    data = source.spec.model_dump()
    data["name"] = (f"{source.spec.name} (copia)")[:120]
    if kind is not None:
        data["kind"] = kind
        if kind == "template":
            data["instructions"] = ""
    try:
        spec = AssistantSpec.model_validate(data)
    except ValidationError as exc:
        raise AssistantOperationError(str(exc.errors()[0]["msg"]).removeprefix("Value error, ")) from None
    return create(db, access, user, spec, scope="personal", ctx=ctx)


def delete(db: Session, access: ProjectAccess, user: User, ref: str, *, ctx: RequestContext) -> bool:
    """Borra el asistente si ninguna versión se usó en un turno; si se usó, lo archiva (D4). Devuelve si se borró."""
    assistant = _row(db, access, user, ref)
    _require_manage(access, user, assistant)
    used = db.scalar(
        select(func.count())
        .select_from(ChatTurn)
        .join(AssistantVersion, ChatTurn.assistant_version_id == AssistantVersion.id)
        .where(AssistantVersion.assistant_id == assistant.id)
    )
    if used:
        assistant.status = "archived"
        assistant.lock_version += 1
        _audit(db, AuditAction.ASSISTANT_ARCHIVE, ctx, user, assistant, reason="in_use")
        db.commit()
        return False
    _audit(db, AuditAction.ASSISTANT_DELETE, ctx, user, assistant)
    db.delete(assistant)
    db.commit()
    return True


# --- importar y exportar ---------------------------------------------------------------------------------------------


def export(db: Session, access: ProjectAccess, user: User, ref: str, version: int | None = None) -> AssistantExport:
    """La versión pedida (por defecto la visible) en el formato propio."""
    view = get(db, access, user, ref)
    spec = view.spec if version is None else get_version(db, access, user, ref, version)
    return AssistantExport.model_validate({**spec.model_dump(), "kind": view.kind})


def parse_import(raw: bytes) -> AssistantSpec:
    """Valida el JSON (tamaño, formato, versión del esquema y campos) sin escribir nada.

    Raises:
        AssistantImportError: Con el motivo, en lenguaje claro.
    """
    if len(raw) > IMPORT_MAX_BYTES:
        raise AssistantImportError(f"El fichero pasa de {IMPORT_MAX_BYTES // 1024} KiB.")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise AssistantImportError("El fichero no es un JSON válido.") from None
    if not isinstance(data, dict):
        raise AssistantImportError("El fichero no es un asistente exportado.")
    if data.get("format") != EXPORT_FORMAT:
        raise AssistantImportError("El fichero no es un asistente exportado de esta aplicación.")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise AssistantImportError("Versión del formato no admitida.")
    try:
        exported = AssistantExport.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        message = str(first["msg"]).removeprefix("Value error, ")
        raise AssistantImportError(f"{where}: {message}" if where else message) from None
    return AssistantSpec.model_validate(exported.model_dump(exclude={"format", "schema_version"}))


def import_assistant(
    db: Session, access: ProjectAccess, user: User, raw: bytes, *, ctx: RequestContext
) -> AssistantView:
    """Crea un borrador **personal** con el contenido importado (nunca publica ni comparte)."""
    spec = parse_import(raw)
    return create(db, access, user, spec, scope="personal", ctx=ctx, action=AuditAction.ASSISTANT_IMPORT)


# --- uso en un turno -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AppliedAssistant:
    """Lo que el asistente aporta a un turno, ya validado y recortado."""

    ref: str
    name: str
    version: int
    version_id: int | None
    operation: AssistantOperation
    text: str | None
    output: str | None
    outputs: tuple[str, str] | None
    instructions: str
    output_format: str
    limits: dict[str, int]
    variables: dict[str, str]

    def as_request(self) -> dict[str, Any]:
        """Lo que se guarda en ``chat_turns.request["assistant"]`` (y lee el job)."""
        return {
            "ref": self.ref,
            "name": self.name,
            "version": self.version,
            "variables": self.variables,
            "instructions": self.instructions,
            "output_format": self.output_format,
            "limits": self.limits,
        }


def _domains(db: Session, project: Project) -> set[str]:
    try:
        resolved = resolve(db, project, ChatScope(versions="all"))
    except AppError:
        return set()
    return {doc.domain for doc in resolved.documents if doc.domain}


def render(spec: AssistantSpec, values: dict[str, str], *, domains: set[str] | None = None) -> dict[str, str]:
    """Valida los valores (obligatorias, longitud, opciones, dominios) y devuelve los normalizados.

    Raises:
        AssistantVariableError: Falta una obligatoria, sobra una, o un valor no vale.
    """
    known = {v.name: v for v in spec.variables}
    if extra := set(values) - set(known):
        raise AssistantVariableError(f"Variables desconocidas: {', '.join(sorted(extra))}.")
    clean: dict[str, str] = {}
    for var in spec.variables:
        value = (values.get(var.name) or "").strip()
        if not value:
            if var.required:
                raise AssistantVariableError(f"Falta «{var.label}».")
            clean[var.name] = ""
            continue
        if var.type == "text" and len(value) > var.max_length:
            raise AssistantVariableError(f"«{var.label}» pasa de {var.max_length} caracteres.")
        if var.type == "enum" and value not in var.options:
            raise AssistantVariableError(f"«{var.label}» no es una de las opciones.")
        if var.type == "domain" and domains is not None and value not in domains:
            raise AssistantVariableError(f"«{var.label}» no es un dominio del contexto.")
        if var.type in ("document", "version") and (
            len(value) > 4096 or value.startswith(("/", "\\")) or ".." in value
        ):
            raise AssistantVariableError(f"«{var.label}» no es un documento del proyecto.")
        clean[var.name] = value
    return clean


def fill_template(spec: AssistantSpec, values: dict[str, str]) -> str:
    """Sustituye ``{{variable}}`` (sin evaluar nada más)."""
    return " ".join(_PLACEHOLDER.sub(lambda m: values.get(m.group(1), ""), spec.template).split())


def apply(
    db: Session,
    access: ProjectAccess,
    user: User,
    ref: str,
    version: int,
    values: dict[str, str],
    *,
    operation: str,
    text: str | None,
) -> AppliedAssistant:
    """Resuelve la versión publicada pedida y la aplica a un turno: la operación tiene que coincidir, las variables se
    validan y la plantilla da el texto (si el asistente no tiene plantilla, vale el ``text`` del usuario).

    Los documentos (resumir, comparar) se comprueban después contra el ámbito, como sin asistente.

    Raises:
        AssistantNotFoundError: No existe, no es visible o esa versión no está publicada.
        AssistantStateError: Está archivado.
        AssistantOperationError: La operación del turno no es la del asistente.
        AssistantVariableError: Variables no válidas.
    """
    view = get(db, access, user, ref)
    if view.status == "archived":
        raise AssistantStateError("Ese asistente está archivado.")
    spec = get_version(db, access, user, ref, version)
    if spec.operation != operation:
        raise AssistantOperationError("La operación no es la del asistente.")
    needs_domains = any(v.type == "domain" for v in spec.variables)
    clean = render(spec, values, domains=_domains(db, access.project) if needs_domains else None)
    rendered = fill_template(spec, clean) if spec.template.strip() else None
    final_text = rendered if rendered is not None else ((text or "").strip() or None)
    docs = [clean[v.name] for v in spec.variables if v.type == "document"]
    versions_ = [clean[v.name] for v in spec.variables if v.type == "version"]
    version_id = None
    if view.assistant is not None:
        version_id = db.scalar(
            select(AssistantVersion.id).where(
                AssistantVersion.assistant_id == view.assistant.id,
                AssistantVersion.version == version,
                AssistantVersion.published.is_(True),
            )
        )
    return AppliedAssistant(
        ref=view.ref,
        name=spec.name,
        version=version,
        version_id=version_id,
        operation=spec.operation,
        text=final_text,
        output=docs[0] if docs else None,
        outputs=(versions_[0], versions_[1]) if len(versions_) == 2 else None,
        instructions=spec.instructions.strip(),
        output_format=spec.output_format,
        limits={k: v for k, v in spec.limits.model_dump(exclude_none=True).items() if k in LIMIT_KEYS},
        variables=clean,
    )


# --- usuario borrado (ADR-016) ---------------------------------------------------------------------------------------


def reassign_for_deleted_user(db: Session, user: User) -> None:
    """Antes de borrar a ``user``: sus asistentes de proyecto pasan a otro ``owner`` del proyecto (o, si no hay, se
    archivan a nombre del primer miembro que quede); los personales se borran con él (``CASCADE``)."""
    for assistant in db.scalars(select(Assistant).where(Assistant.owner_id == user.id, Assistant.scope == "project")):
        heir = db.scalar(
            select(ProjectMember.user_id)
            .where(ProjectMember.project_id == assistant.project_id, ProjectMember.user_id != user.id)
            .order_by((ProjectMember.role == "owner").desc(), ProjectMember.user_id)
            .limit(1)
        )
        if heir is None:
            continue  # sin más miembros: se borra con su dueño
        role = db.scalar(
            select(ProjectMember.role).where(
                ProjectMember.project_id == assistant.project_id, ProjectMember.user_id == heir
            )
        )
        assistant.owner_id = heir
        if role != "owner":
            assistant.status = "archived"
        assistant.lock_version += 1
    db.flush()
