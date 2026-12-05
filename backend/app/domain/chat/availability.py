"""Disponibilidad del modo IA del chat y política de destino (ADR-020, enmienda de ADR-014; fase 13, D1).

El modo «Responder con IA» está disponible en un proyecto si la tarea ``answer`` está **configurada** (familia
``litellm``), su modelo está **clasificado** por el admin de instancia como ``local`` o ``external``
(``destination_answer``) y el proyecto **admite** ese destino (``external`` solo con ``ai_external_allowed``, que activa
un admin de instancia). Ningún respaldo cambia de modelo ni de destino: si no se cumple, no hay modo IA.

Con destino ``external``, los pasajes de las carpetas «sin IA externa» del proyecto (``ai_local_only_folders``) no
salen hacia el modelo (lo aplica el worker con :func:`local_only_filter`) y la respuesta lo avisa.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Project
from app.domain.ai import settings as ai_settings
from app.domain.projects.exclusions import EffectiveExclusion, OutputExclusion
from app.integrations.doc_organize.ai import DESTINATIONS, Destination, default_alias

#: Por qué no hay modo IA: sin configurar, modelo sin clasificar o destino externo que el proyecto no admite.
UnavailableReason = Literal["not_configured", "not_classified", "external_not_allowed"]

TASK: Final = "answer"


@dataclass(frozen=True)
class AiAvailability:
    """Si el modo IA está disponible y con qué modelo y destino (sin claves ni URL)."""

    available: bool
    reason: UnavailableReason | None
    model: str | None
    destination: Destination | None


def evaluate(*, configured: bool, model: str | None, destination: str | None, external_allowed: bool) -> AiAvailability:
    """Decide la disponibilidad (función pura).

    >>> evaluate(configured=True, model="m", destination="local", external_allowed=False).available
    True
    >>> evaluate(configured=True, model="m", destination="external", external_allowed=False).reason
    'external_not_allowed'
    >>> evaluate(configured=True, model="m", destination=None, external_allowed=True).reason
    'not_classified'
    """
    dest: Destination | None = destination if destination in DESTINATIONS else None
    if not configured:
        return AiAvailability(False, "not_configured", None, dest)
    if dest is None:
        return AiAvailability(False, "not_classified", model, None)
    if dest == "external" and not external_allowed:
        return AiAvailability(False, "external_not_allowed", model, dest)
    return AiAvailability(True, None, model, dest)


def for_project(db: Session, settings: Settings, project: Project) -> AiAvailability:
    """Disponibilidad del modo IA en ``project`` con la configuración de IA actual."""
    configured = ai_settings.configured_tasks(db, settings).get(TASK, False)
    values = ai_settings.resolve(db, settings, "litellm") if configured else {}
    return evaluate(
        configured=configured,
        model=values.get(f"model_{TASK}") or default_alias(TASK),
        # Solo si la huella coincide: con otro modelo, otra URL u otra clave, el destino ya no vale (ADR-020 §1).
        destination=ai_settings.classified_destination(db, settings, TASK) if configured else None,
        external_allowed=bool(project.ai_external_allowed),
    )


def local_only_filter(project: Project) -> OutputExclusion | None:
    """Si una salida es de una carpeta «sin IA externa» (``None`` si el proyecto no marca ninguna). Mismo criterio que
    la exclusión efectiva (ADR-017): prefijo de las rutas relativas a la ubicación de origen."""
    folders: Sequence[str] = project.ai_local_only_folders or []
    if not folders:
        return None
    return OutputExclusion(project.source_subpaths, EffectiveExclusion(paths=list(folders), patterns=[]))
