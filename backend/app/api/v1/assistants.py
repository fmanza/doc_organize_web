"""``/api/v1/projects/{id}/assistants``: asistentes y plantillas de pregunta del chat (fase 14, §11.1; ADR-019 §10).

Cualquier miembro ve los iniciales, los suyos personales y los publicados del proyecto, y crea personales. Los del
proyecto los crean, editan, publican y archivan ``editor`` y ``owner``. Nada aquí llama a un modelo: la vista previa
solo rellena la plantilla.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Path, Query, status

from app.api.deps import Context, CurrentUser, DbSession, SettingsDep
from app.api.v1.listing import LimitQuery, OffsetQuery
from app.api.v1.schemas.assistants import (
    AssistantCreate,
    AssistantDeleteOut,
    AssistantDraftUpdate,
    AssistantDuplicate,
    AssistantExport,
    AssistantLock,
    AssistantOut,
    AssistantPage,
    AssistantPreviewIn,
    AssistantPreviewOut,
    AssistantVersionOut,
)
from app.db.models import User
from app.domain.chat import assistants
from app.domain.chat import service as chat
from app.domain.chat.assistant_specs import AssistantView
from app.domain.projects import service as projects
from app.domain.projects.service import ProjectAccess

router = APIRouter(prefix="/projects", tags=["assistants"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"description": "No autenticado"},
    403: {"description": "Chat desactivado (chat_disabled) o sin permiso para gestionarlo (assistant_forbidden)"},
    404: {"description": "Proyecto o asistente no encontrados, o sin acceso (assistant_not_found)"},
}
_CHANGE_ERRORS: dict[int | str, dict[str, Any]] = {
    **_ERRORS,
    409: {"description": "Cambió desde que se leyó (assistant_conflict) o no admite la acción (assistant_state)"},
    422: {"description": "Contenido no válido"},
}
Ref = Annotated[str, Path(pattern=r"^(\d{1,12}|builtin\.[a-z_]{1,40})$")]


def _access(db: DbSession, settings: SettingsDep, project_id: int, user: User) -> ProjectAccess:
    access = projects.get_access(db, project_id, user)
    chat.require_enabled(settings)
    return access


def _out(view: AssistantView, user: User) -> AssistantOut:
    return AssistantOut(
        ref=view.ref,
        kind=view.kind,
        scope=view.scope,
        status=view.status,
        version=view.version,
        current_version=view.current_version,
        has_draft=view.has_draft,
        can_manage=view.can_manage,
        is_owner=view.owner_id == user.id,
        lock_version=view.lock_version,
        updated_at=view.updated_at,
        spec=view.spec,
    )


@router.get("/{project_id}/assistants", response_model=AssistantPage, summary="Asistentes visibles", responses=_ERRORS)
def list_assistants(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    limit: LimitQuery = 25,
    offset: OffsetQuery = 0,
    kind: Literal["assistant", "template"] | None = None,
    status_: Annotated[Literal["draft", "published", "archived"] | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> AssistantPage:
    """Los iniciales y los del proyecto que el usuario ve, por nombre (los iniciales primero)."""
    access = _access(db, settings, project_id, user)
    views, total = assistants.list_assistants(
        db, access, user, kind=kind, status=status_, q=q, limit=limit, offset=offset
    )
    return AssistantPage(items=[_out(v, user) for v in views], total=total)


@router.post(
    "/{project_id}/assistants",
    response_model=AssistantOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear un asistente (borrador)",
    responses=_CHANGE_ERRORS,
)
def create_assistant(
    project_id: int, body: AssistantCreate, user: CurrentUser, db: DbSession, settings: SettingsDep, ctx: Context
) -> AssistantOut:
    access = _access(db, settings, project_id, user)
    return _out(assistants.create(db, access, user, body.spec, scope=body.scope, ctx=ctx), user)


@router.post(
    "/{project_id}/assistants/import",
    response_model=AssistantOut,
    status_code=status.HTTP_201_CREATED,
    summary="Importar un asistente (JSON del formato propio) como borrador personal",
    responses={**_CHANGE_ERRORS, 422: {"description": "Fichero no válido (assistant_import_invalid)"}},
)
def import_assistant(
    project_id: int,
    body: Annotated[dict[str, Any], Body()],
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    ctx: Context,
) -> AssistantOut:
    """Valida tamaño, formato, versión del esquema y campos; si algo falla no se crea nada."""
    access = _access(db, settings, project_id, user)
    raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
    return _out(assistants.import_assistant(db, access, user, raw, ctx=ctx), user)


@router.get(
    "/{project_id}/assistants/{ref}",
    response_model=AssistantOut,
    summary="Ver un asistente",
    responses=_ERRORS,
)
def get_assistant(project_id: int, ref: Ref, user: CurrentUser, db: DbSession, settings: SettingsDep) -> AssistantOut:
    access = _access(db, settings, project_id, user)
    return _out(assistants.get(db, access, user, ref), user)


@router.get(
    "/{project_id}/assistants/{ref}/versions",
    response_model=list[AssistantVersionOut],
    summary="Versiones publicadas",
    responses=_ERRORS,
)
def list_versions(
    project_id: int, ref: Ref, user: CurrentUser, db: DbSession, settings: SettingsDep
) -> list[AssistantVersionOut]:
    access = _access(db, settings, project_id, user)
    return [
        AssistantVersionOut(version=n, created_at=at, spec=spec)
        for n, spec, at in assistants.versions(db, access, user, ref)
    ]


@router.put(
    "/{project_id}/assistants/{ref}/draft",
    response_model=AssistantOut,
    summary="Guardar el borrador",
    responses=_CHANGE_ERRORS,
)
def save_draft(
    project_id: int, ref: Ref, body: AssistantDraftUpdate, user: CurrentUser, db: DbSession, settings: SettingsDep
) -> AssistantOut:
    access = _access(db, settings, project_id, user)
    view = assistants.save_draft(db, access, user, ref, body.spec, lock_version=body.lock_version)
    return _out(view, user)


@router.post(
    "/{project_id}/assistants/{ref}/publish",
    response_model=AssistantOut,
    summary="Publicar el borrador como versión nueva (inmutable)",
    responses=_CHANGE_ERRORS,
)
def publish(
    project_id: int,
    ref: Ref,
    body: AssistantLock,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    ctx: Context,
) -> AssistantOut:
    access = _access(db, settings, project_id, user)
    return _out(assistants.publish(db, access, user, ref, lock_version=body.lock_version, ctx=ctx), user)


@router.post(
    "/{project_id}/assistants/{ref}/archive",
    response_model=AssistantOut,
    summary="Archivar (deja de poder usarse; los turnos conservan su versión)",
    responses=_CHANGE_ERRORS,
)
def archive(
    project_id: int, ref: Ref, user: CurrentUser, db: DbSession, settings: SettingsDep, ctx: Context
) -> AssistantOut:
    access = _access(db, settings, project_id, user)
    return _out(assistants.set_archived(db, access, user, ref, True, ctx=ctx), user)


@router.post(
    "/{project_id}/assistants/{ref}/unarchive",
    response_model=AssistantOut,
    summary="Desarchivar",
    responses=_CHANGE_ERRORS,
)
def unarchive(
    project_id: int, ref: Ref, user: CurrentUser, db: DbSession, settings: SettingsDep, ctx: Context
) -> AssistantOut:
    access = _access(db, settings, project_id, user)
    return _out(assistants.set_archived(db, access, user, ref, False, ctx=ctx), user)


@router.post(
    "/{project_id}/assistants/{ref}/duplicate",
    response_model=AssistantOut,
    status_code=status.HTTP_201_CREATED,
    summary="Duplicar como borrador personal (también los iniciales)",
    responses=_CHANGE_ERRORS,
)
def duplicate(
    project_id: int,
    ref: Ref,
    body: AssistantDuplicate,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    ctx: Context,
) -> AssistantOut:
    access = _access(db, settings, project_id, user)
    return _out(assistants.duplicate(db, access, user, ref, kind=body.kind, ctx=ctx), user)


@router.delete(
    "/{project_id}/assistants/{ref}",
    response_model=AssistantDeleteOut,
    summary="Borrar (si ya se usó en un turno, se archiva: deleted=false)",
    responses=_CHANGE_ERRORS,
)
def delete_assistant(
    project_id: int, ref: Ref, user: CurrentUser, db: DbSession, settings: SettingsDep, ctx: Context
) -> AssistantDeleteOut:
    access = _access(db, settings, project_id, user)
    if assistants.delete(db, access, user, ref, ctx=ctx):
        return AssistantDeleteOut(deleted=True, assistant=None)
    return AssistantDeleteOut(deleted=False, assistant=_out(assistants.get(db, access, user, ref), user))


@router.get(
    "/{project_id}/assistants/{ref}/export",
    response_model=AssistantExport,
    summary="Exportar en JSON del formato propio",
    responses=_ERRORS,
)
def export(
    project_id: int,
    ref: Ref,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> AssistantExport:
    access = _access(db, settings, project_id, user)
    return assistants.export(db, access, user, ref, version)


@router.post(
    "/{project_id}/assistants/{ref}/preview",
    response_model=AssistantPreviewOut,
    summary="Vista previa con unas variables (sin llamar al modelo)",
    responses={**_ERRORS, 422: {"description": "Variables no válidas (assistant_variable_invalid)"}},
)
def preview(
    project_id: int, ref: Ref, body: AssistantPreviewIn, user: CurrentUser, db: DbSession, settings: SettingsDep
) -> AssistantPreviewOut:
    access = _access(db, settings, project_id, user)
    spec = (
        assistants.get(db, access, user, ref).spec
        if body.version is None
        else assistants.get_version(db, access, user, ref, body.version)
    )
    values = assistants.render(spec, body.variables)
    return AssistantPreviewOut(
        operation=spec.operation,
        text=assistants.fill_template(spec, values) if spec.template.strip() else None,
        instructions=spec.instructions,
        documents=[values[v.name] for v in spec.variables if v.type in ("document", "version") and values[v.name]],
        limits=spec.limits.model_dump(exclude_none=True),
        output_format=spec.output_format,
    )
