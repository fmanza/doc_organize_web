"""Ajustes administrables (ADR-012): precedencia BD > variable ``DOW_*`` > valor por defecto, sin reiniciar.

Los ajustes **efectivos** son una copia de ``Settings`` con las filas de ``app_settings`` aplicadas: quien recibía
``Settings`` (identidad, ubicaciones) recibe los efectivos sin cambiar de firma. Se leen en cada petición. Solo se
admiten las claves de ``ADMIN_KEYS``, con los mismos rangos que ``Settings``; una fila fuera de rango se ignora y se
avisa en el log. Nunca se guardan secretos aquí.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import cache
from typing import Annotated, Any, Final, Literal, cast

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.models import AppSetting, User
from app.domain.identity import audit
from app.domain.identity.audit import AuditAction, RequestContext

logger = logging.getLogger(__name__)

#: Claves administrables, en el orden en que se muestran.
ADMIN_KEYS: Final[tuple[str, ...]] = (
    "session_idle_minutes",
    "session_absolute_hours",
    "login_max_attempts",
    "login_lockout_minutes",
    "password_min_length",
    "location_probe_timeout_seconds",
    "location_latency_degraded_ms",
    "location_min_free_gb",
    "location_probe_interval_minutes",
    "run_retention_days",
    "user_quota_mb",
    "backup_interval_hours",
    "backup_keep",
    "uploads_enabled",
    "upload_max_file_mb",
    "upload_max_files",
    "upload_user_daily_mb",
    "upload_project_daily_mb",
    "upload_scan_after",
    "upload_quarantine_hours",
    "ai_timeout_seconds",
    "ai_retries",
    "ai_max_documents_per_run",
    "ai_draft_timeout_seconds",
    "ai_draft_retries",
    "chat_enabled",
    "chat_retention_days",
    "chat_ai_max_passages",
    "chat_ai_context_tokens",
    "chat_ai_max_calls",
    "chat_ai_turn_timeout_seconds",
    "chat_ai_user_concurrency",
    "chat_ai_rerank",
    "chat_ai_rerank_candidates",
    "chat_ai_rerank_k",
    "chat_ai_prompt_version",
    "chat_ai_per_document",
    "chat_ai_skip_copies",
    "chat_ai_agent",
    "chat_ai_agent_max_steps",
    "chat_ai_agent_passages",
    "chat_analysis_enabled",
    "chat_analysis_max_passages",
    "chat_analysis_max_calls",
    "chat_analysis_timeout_seconds",
    "chat_ai_parallel_calls",
    "chat_ai_stream",
)

Source = Literal["db", "env", "default"]

SettingGroup = Literal["security", "locations", "storage", "ai", "chat"]

#: Sección de cada clave en la administración: «Ajustes» pinta ``security``, ``locations``, ``storage`` y ``chat`` y
#: «IA › Parámetros» la de ``ai``. Lo decide el backend para que el frontend no deduzca la sección por el prefijo de
#: la clave.
SETTING_GROUPS: Final[dict[str, SettingGroup]] = {
    "session_idle_minutes": "security",
    "session_absolute_hours": "security",
    "login_max_attempts": "security",
    "login_lockout_minutes": "security",
    "password_min_length": "security",
    "location_probe_timeout_seconds": "locations",
    "location_latency_degraded_ms": "locations",
    "location_min_free_gb": "locations",
    "location_probe_interval_minutes": "locations",
    "run_retention_days": "storage",
    "user_quota_mb": "storage",
    "backup_interval_hours": "storage",
    "backup_keep": "storage",
    "uploads_enabled": "storage",
    "upload_max_file_mb": "storage",
    "upload_max_files": "storage",
    "upload_user_daily_mb": "storage",
    "upload_project_daily_mb": "storage",
    "upload_scan_after": "storage",
    "upload_quarantine_hours": "storage",
    "ai_timeout_seconds": "ai",
    "ai_retries": "ai",
    "ai_max_documents_per_run": "ai",
    "ai_draft_timeout_seconds": "ai",
    "ai_draft_retries": "ai",
    "chat_enabled": "chat",
    "chat_retention_days": "chat",
    "chat_ai_max_passages": "chat",
    "chat_ai_context_tokens": "chat",
    "chat_ai_max_calls": "chat",
    "chat_ai_turn_timeout_seconds": "chat",
    "chat_ai_user_concurrency": "chat",
    "chat_ai_rerank": "chat",
    "chat_ai_rerank_candidates": "chat",
    "chat_ai_rerank_k": "chat",
    "chat_ai_prompt_version": "chat",
    "chat_ai_per_document": "chat",
    "chat_ai_skip_copies": "chat",
    "chat_ai_agent": "chat",
    "chat_ai_agent_max_steps": "chat",
    "chat_ai_agent_passages": "chat",
    "chat_analysis_enabled": "chat",
    "chat_analysis_max_passages": "chat",
    "chat_analysis_max_calls": "chat",
    "chat_analysis_timeout_seconds": "chat",
    "chat_ai_parallel_calls": "chat",
    "chat_ai_stream": "chat",
}


class UnknownSettingError(AppError):
    """Clave no administrable."""

    title = "Ajuste desconocido"


class InvalidSettingError(AppError):
    """Valor fuera de rango o de otro tipo."""

    status = 422
    title = "Valor de ajuste no válido"


@dataclass(frozen=True)
class SettingView:
    """Un ajuste con su valor efectivo, el que tendría sin la fila de la BD y de dónde sale."""

    key: str
    value: Any
    default: Any
    source: Source
    group: SettingGroup


def _validate(key: str, value: Any) -> Any:
    """Valida ``value`` con el campo de ``Settings`` (tipo y rango).

    Raises:
        InvalidSettingError: Fuera de rango o de otro tipo.
    """
    try:
        return _adapter(key).validate_python(value, strict=True)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise InvalidSettingError(f"{key}: {first['msg']}") from None


@cache
def _adapter(key: str) -> TypeAdapter[Any]:
    """Validador del campo ``key`` de ``Settings`` con su tipo y sus restricciones (``ge``/``le``)."""
    field = Settings.model_fields[key]
    if not field.metadata:  # p. ej. ``chat_enabled: bool`` (``Annotated`` exige al menos un metadato)
        return TypeAdapter(cast(Any, field.annotation))
    # ``Annotated`` construido en tiempo de ejecución: mypy no puede tiparlo.
    return TypeAdapter(cast(Any, Annotated[field.annotation, *field.metadata]))


def overrides(db: Session) -> dict[str, Any]:
    """Valores guardados por un admin y válidos; uno fuera de rango se ignora (y se avisa)."""
    stored: dict[str, Any] = {}
    for row in db.scalars(select(AppSetting).where(AppSetting.key.in_(ADMIN_KEYS))):
        try:
            stored[row.key] = _validate(row.key, row.value)
        except InvalidSettingError:
            logger.warning("Ajuste administrable fuera de rango ignorado", extra={"key": row.key})
    return stored


def effective_settings(db: Session, settings: Settings) -> Settings:
    """``settings`` con los ajustes de los admins aplicados."""
    values = overrides(db)
    return settings.model_copy(update=values) if values else settings


def list_settings(db: Session, settings: Settings) -> list[SettingView]:
    """Ajustes administrables con su valor efectivo y su origen."""
    stored = overrides(db)
    return [
        SettingView(
            key=key,
            value=stored.get(key, getattr(settings, key)),
            default=getattr(settings, key),
            source="db" if key in stored else "env" if key in settings.model_fields_set else "default",
            group=SETTING_GROUPS[key],
        )
        for key in ADMIN_KEYS
    ]


def update_settings(
    db: Session, changes: dict[str, Any], *, settings: Settings, actor: User, ctx: RequestContext
) -> list[SettingView]:
    """Guarda los cambios (``None`` = volver al valor de la variable o por defecto) y los audita.

    Se valida todo antes de escribir nada.

    Raises:
        UnknownSettingError: Alguna clave no es administrable.
        InvalidSettingError: Algún valor no es válido.
    """
    unknown = sorted(set(changes) - set(ADMIN_KEYS))
    if unknown:
        raise UnknownSettingError(f"No se pueden cambiar: {', '.join(unknown)}")
    validated = {key: None if value is None else _validate(key, value) for key, value in changes.items()}
    before = {view.key: view.value for view in list_settings(db, settings)}
    for key, value in validated.items():
        row = db.get(AppSetting, key)
        if value is None:
            if row is not None:
                db.delete(row)
        elif row is None:
            db.add(AppSetting(key=key, value=value, updated_by=actor.id))
        else:
            row.value = value
            row.updated_by = actor.id
    db.flush()
    after = list_settings(db, settings)
    changed = {view.key: [before[view.key], view.value] for view in after if before[view.key] != view.value}
    if changed:
        audit.record(
            db,
            action=AuditAction.SETTINGS_UPDATE,
            ctx=ctx,
            actor_id=actor.id,
            target_type="settings",
            details={"changes": changed},
        )
    db.commit()
    return after
