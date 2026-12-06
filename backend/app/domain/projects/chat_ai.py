"""Destino de la IA del chat en un proyecto (ADR-020, fase 13).

- ``ai_external_allowed``: si el proyecto admite modelos clasificados ``external``. Solo lo cambia un **admin de
  instancia** (por defecto, no: solo funcionan los modelos ``local``).
- ``ai_local_only_folders``: carpetas «sin IA externa» que marca el ``owner``. Mismo validador que las exclusiones del
  proyecto (ADR-017): rutas relativas a la ubicación de origen dentro de sus carpetas; se admite además una carpeta de
  origen completa.

Se audita con el valor anterior y el nuevo (``project.ai_settings_update``). No toca ficheros.
"""

from __future__ import annotations

from typing import Final

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import User, utcnow
from app.domain.identity import audit
from app.domain.identity.audit import AuditAction, RequestContext
from app.domain.locations.paths import normalize_relative
from app.domain.projects import exclusions
from app.domain.projects.errors import ProjectForbiddenError
from app.domain.projects.service import ProjectAccess

#: Carpetas «sin IA externa» como mucho por proyecto.
MAX_LOCAL_ONLY: Final = 50


def check_local_only(access: ProjectAccess, folders: list[str], settings: Settings) -> list[str]:
    """Valida las carpetas «sin IA externa»: una carpeta de origen del proyecto o una ruta dentro de ellas.

    Raises:
        InvalidExclusionError: Demasiadas, fuera de las carpetas del proyecto o un enlace.
        InvalidRelativePathError: Sintaxis no válida.
        LocationUnavailableError: La ubicación no responde.
    """
    project = access.project
    whole: list[str] = []
    inner: list[str] = []
    for raw in folders:
        clean = normalize_relative(raw)
        (whole if clean and clean in project.source_subpaths else inner).append(raw)
    checked = exclusions.check_paths(project, inner, settings, limit=MAX_LOCAL_ONLY)
    found = [normalize_relative(f) for f in whole] + checked
    if len(found) > MAX_LOCAL_ONLY:
        from app.domain.scan.errors import InvalidExclusionError

        raise InvalidExclusionError(f"Se pueden marcar como mucho {MAX_LOCAL_ONLY} carpetas.")
    return sorted(dict.fromkeys(found), key=str.casefold)


def update(
    db: Session,
    access: ProjectAccess,
    *,
    external_allowed: bool | None,
    local_only_folders: list[str] | None,
    settings: Settings,
    actor: User,
    ctx: RequestContext,
) -> None:
    """Cambia el destino admitido (admin de instancia) o las carpetas «sin IA externa» (``owner``).

    Raises:
        ProjectForbiddenError: Sin permiso para el campo que se cambia.
        InvalidExclusionError, InvalidRelativePathError, LocationUnavailableError: Carpetas no válidas.
    """
    project = access.project
    changed: dict[str, list[object]] = {}
    if external_allowed is not None:
        if not actor.is_instance_admin:
            raise ProjectForbiddenError(
                "Solo un administrador de la instancia decide si el proyecto admite IA externa."
            )
        if external_allowed != project.ai_external_allowed:
            changed["ai_external_allowed"] = [project.ai_external_allowed, external_allowed]
            project.ai_external_allowed = external_allowed
    if local_only_folders is not None:
        if access.role != "owner":
            raise ProjectForbiddenError("Solo el propietario del proyecto marca las carpetas sin IA externa.")
        folders = check_local_only(access, local_only_folders, settings)
        if folders != list(project.ai_local_only_folders or []):
            changed["ai_local_only_folders"] = [list(project.ai_local_only_folders or []), folders]
            project.ai_local_only_folders = folders
    if changed:
        project.updated_at = utcnow()
        audit.record(
            db,
            action=AuditAction.PROJECT_AI_SETTINGS_UPDATE,
            ctx=ctx,
            actor_id=actor.id,
            target_type="project",
            target_id=project.id,
            details=changed,
        )
    db.commit()
