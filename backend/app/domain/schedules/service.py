"""Programación del re-escaneo de un proyecto: guardarla, calcular su siguiente franja y dispararla.

El worker llama a :func:`fire_due` desde su tarea periódica (``claim_periodic``). Cada programación vencida se reclama
con un *compare-and-set* sobre ``next_run_at``: con varios workers solo uno encola el escaneo de cada franja. El
escaneo se encola **en nombre de quien guardó la programación**, con la misma validación que uno a mano
(``runs.service.enqueue``): si ya no puede, no se encola y se le avisa.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Final, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.models import Project, ProjectMember, ScanSchedule, User, utcnow
from app.db.results import affected_rows
from app.domain.identity import audit
from app.domain.identity.audit import AuditAction, RequestContext
from app.domain.notifications import service as notifications
from app.domain.projects.service import ProjectAccess, get_access
from app.domain.runs import service as runs
from app.domain.runs.errors import WriteLockedError
from app.domain.runs.operations import ScanParams
from app.domain.scan.errors import FolderNotSavedError

logger = logging.getLogger(__name__)

SCHEDULE_CONTEXT: Final = RequestContext(ip=None, user_agent="schedule")
Frequency = Literal["daily", "weekly"]


class ScheduleScan(BaseModel):
    """Opciones del escaneo programado: las de un escaneo a mano salvo ``force`` y la vista previa, que piden
    confirmación de una persona."""

    model_config = ConfigDict(extra="forbid")

    folders: list[str] = Field(default_factory=list, max_length=20)
    use_ocr: bool = True
    use_gpu: bool = False
    include_audio_video: bool = False
    extract_images: bool = False
    use_picture_description: bool = False
    repair_outputs: bool = Field(
        default=False,
        description="Rehacer los documentos sin cambios cuyo Markdown o JSON falta o está dañado (3.23.0)",
    )


class ScheduleIn(BaseModel):
    """Programación pedida: frecuencia, día (solo semanal, 0 = lunes), hora (en ``schedule_timezone``) y escaneo."""

    model_config = ConfigDict(extra="forbid")

    frequency: Frequency
    weekday: int | None = Field(default=None, ge=0, le=6)
    hour: int = Field(ge=0, le=23)
    enabled: bool = True
    scan: ScheduleScan = Field(default_factory=ScheduleScan)

    @model_validator(mode="after")
    def _weekday_only_weekly(self) -> ScheduleIn:
        if (self.frequency == "weekly") != (self.weekday is not None):
            raise ValueError("El día de la semana va solo, y siempre, con la frecuencia semanal")
        return self


def next_run(frequency: str, weekday: int | None, hour: int, after: datetime, tz: ZoneInfo) -> datetime:
    """Primera franja (en UTC) estrictamente posterior a ``after`` (UTC).

    La hora es local de ``tz``: una hora que no existe por el cambio de hora cae en la hora siguiente, y una que se
    repite se dispara una vez (la primera).

    Example:
        >>> from datetime import UTC, datetime
        >>> from zoneinfo import ZoneInfo
        >>> madrid = ZoneInfo("Europe/Madrid")
        >>> next_run("daily", None, 2, datetime(2026, 12, 11, 0, 0, tzinfo=UTC), madrid).isoformat()
        '2026-12-11T01:00:00+00:00'
        >>> next_run("weekly", 0, 2, datetime(2026, 12, 11, 0, 0, tzinfo=UTC), madrid).isoformat()  # lunes
        '2026-12-14T01:00:00+00:00'
        >>> next_run("daily", None, 2, datetime(2027, 3, 27, 2, 0, tzinfo=UTC), madrid).isoformat()  # 02:00 no existe
        '2027-03-28T01:00:00+00:00'
    """
    local_after = after.astimezone(tz)
    day: date = local_after.date()
    for _ in range(9):
        if frequency == "daily" or day.weekday() == weekday:
            candidate = datetime.combine(day, time(hour), tzinfo=tz).astimezone(UTC)
            if candidate > after:
                return candidate
        day += timedelta(days=1)
    raise ValueError("Programación sin franja")  # inalcanzable: una semana siempre tiene el día


def _tz(settings: Settings) -> ZoneInfo:
    return ZoneInfo(settings.schedule_timezone)


def get_schedule(db: Session, access: ProjectAccess) -> ScanSchedule | None:
    """Programación del proyecto, o ``None``."""
    return db.get(ScanSchedule, access.project.id)


def save(
    db: Session, access: ProjectAccess, body: ScheduleIn, *, settings: Settings, actor: User, ctx: RequestContext
) -> ScanSchedule:
    """Crea o cambia la programación del proyecto, en nombre de ``actor`` (editor o superior: lo comprueba la API).

    Raises:
        FolderNotSavedError: Alguna carpeta no es de origen del proyecto.
    """
    unknown = [f or "(raíz)" for f in body.scan.folders if f not in access.project.source_subpaths]
    if unknown:
        raise FolderNotSavedError(f"No son carpetas de origen del proyecto: {', '.join(unknown)}.")
    schedule = db.get(ScanSchedule, access.project.id) or ScanSchedule(project_id=access.project.id)
    schedule.owner_id = actor.id
    schedule.params = body.scan.model_dump()
    schedule.frequency = body.frequency
    schedule.weekday = body.weekday
    schedule.hour = body.hour
    schedule.enabled = body.enabled
    schedule.next_run_at = next_run(body.frequency, body.weekday, body.hour, utcnow(), _tz(settings))
    schedule.updated_at = utcnow()
    db.add(schedule)
    audit.record(
        db,
        action=AuditAction.PROJECT_SCAN_SCHEDULE_SAVE,
        ctx=ctx,
        actor_id=actor.id,
        target_type="project",
        target_id=access.project.id,
        details={"frequency": body.frequency, "weekday": body.weekday, "hour": body.hour, "enabled": body.enabled},
    )
    db.commit()
    return schedule


def remove(db: Session, access: ProjectAccess, *, actor: User, ctx: RequestContext) -> bool:
    """Borra la programación del proyecto; ``False`` si no había."""
    schedule = db.get(ScanSchedule, access.project.id)
    if schedule is None:
        return False
    db.delete(schedule)
    audit.record(
        db,
        action=AuditAction.PROJECT_SCAN_SCHEDULE_DELETE,
        ctx=ctx,
        actor_id=actor.id,
        target_type="project",
        target_id=access.project.id,
    )
    db.commit()
    return True


def _claim(db: Session, schedule: ScanSchedule, now: datetime, tz: ZoneInfo) -> bool:
    """Pasa la programación a su siguiente franja futura si nadie lo hizo antes; ``True`` si la reclamó este worker."""
    due = schedule.next_run_at
    following = next_run(schedule.frequency, schedule.weekday, schedule.hour, now, tz)
    claimed = affected_rows(
        db.execute(
            update(ScanSchedule)
            .where(ScanSchedule.project_id == schedule.project_id, ScanSchedule.next_run_at == due)
            .values(next_run_at=following, last_fired_at=now)
        )
    )
    db.commit()
    return bool(claimed)


def _project_owners(db: Session, project_id: int) -> list[int]:
    query = select(ProjectMember.user_id).where(ProjectMember.project_id == project_id, ProjectMember.role == "owner")
    return list(db.scalars(query))


def _record(db: Session, project_id: int, status: str, *, run_id: str | None = None, code: str | None = None) -> None:
    values: dict[str, object] = {"last_status": status, "last_error_code": code}
    if run_id is not None:
        values["last_run_id"] = run_id
    db.execute(update(ScanSchedule).where(ScanSchedule.project_id == project_id).values(**values))
    if status == "failed":
        # 3.17.1: un disparo fallido queda en la auditoría (antes solo en la programación y en la notificación).
        project = db.get(Project, project_id)
        audit.record(
            db,
            action=AuditAction.PROJECT_SCAN_SCHEDULE_FAIL,
            ctx=SCHEDULE_CONTEXT,
            actor_id=None,
            outcome="failure",
            target_type="project",
            target_id=project_id,
            details={"code": code},
            tenant_id=project.tenant_id if project is not None else None,
        )
    db.commit()


def _code_of(exc: AppError) -> str:
    """Código estable de un error sin ``code``: el nombre de su clase en *snake_case* sin ``Error``.

    Example:
        >>> from app.domain.projects.errors import ProjectForbiddenError
        >>> _code_of(ProjectForbiddenError())
        'project_forbidden'
    """
    name = type(exc).__name__.removesuffix("Error")
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()[:64]


def _fire(db: Session, settings: Settings, schedule: ScanSchedule) -> str:
    """Encola el escaneo de una programación ya reclamada; devuelve cómo quedó."""
    project_id = schedule.project_id
    project = db.get(Project, project_id)
    owner = db.get(User, schedule.owner_id) if schedule.owner_id is not None else None
    if project is None or project.status == "deleted":
        _record(db, project_id, "failed", code="project_unavailable")
        return "failed"
    if owner is None or not owner.is_active:
        # Sin dueño que la respalde, la programación se apaga y se avisa a los propietarios del proyecto.
        db.execute(update(ScanSchedule).where(ScanSchedule.project_id == project_id).values(enabled=False))
        for user_id in _project_owners(db, project_id):
            notifications.notify_schedule_failed(db, schedule, user_id, "schedule_owner_missing")
        _record(db, project_id, "failed", code="schedule_owner_missing")
        return "failed"
    if owner.is_instance_admin:
        owner.act_in(project.tenant_id)
    try:
        access = get_access(db, project_id, owner, min_role="editor")
        params = ScanParams(**ScheduleScan.model_validate(schedule.params).model_dump())
        run = runs.enqueue(db, access, params, settings=settings, actor=owner, ctx=SCHEDULE_CONTEXT)
    except WriteLockedError:
        db.rollback()
        _record(db, project_id, "skipped_busy")
        return "skipped_busy"
    except AppError as exc:
        db.rollback()
        code = exc.code or _code_of(exc)
        notifications.notify_schedule_failed(db, schedule, owner.id, code)
        _record(db, project_id, "failed", code=code)
        return "failed"
    _record(db, project_id, "enqueued", run_id=run.id)
    return "enqueued"


def fire_due(db: Session, settings: Settings, *, now: datetime | None = None) -> dict[str, int]:
    """Encola los escaneos de las programaciones vencidas; recuento por resultado.

    Si el servidor estuvo parado varias franjas, cada programación se dispara **una vez** y salta a la siguiente
    franja futura.
    """
    now = now or utcnow()
    tz = _tz(settings)
    due = list(
        db.scalars(
            select(ScanSchedule).where(
                ScanSchedule.enabled.is_(True), ScanSchedule.next_run_at.is_not(None), ScanSchedule.next_run_at <= now
            )
        )
    )
    counts: dict[str, int] = {}
    for schedule in due:
        if not _claim(db, schedule, now, tz):
            continue
        try:
            outcome = _fire(db, settings, schedule)
        except Exception as exc:  # noqa: BLE001 - una programación rota no debe parar las demás
            db.rollback()
            logger.error(
                "Escaneo programado fallido", extra={"project_id": schedule.project_id, "exc_type": type(exc).__name__}
            )
            _record(db, schedule.project_id, "failed", code="internal")
            outcome = "failed"
        counts[outcome] = counts.get(outcome, 0) + 1
    return counts
