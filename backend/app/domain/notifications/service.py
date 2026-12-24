"""Crear, listar, marcar y purgar notificaciones.

Solo se guardan códigos (operación, estado, ``error_code``): el frontend los traduce. Nunca rutas, mensajes de error ni
contenido de documentos.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Final

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Notification, Run, ScanSchedule, User, utcnow

logger = logging.getLogger(__name__)

#: Colas cuyos runs no notifican: los turnos del chat ya se ven en la conversación.
SILENT_QUEUES: Final = frozenset({"chat"})
#: ``operation`` de los avisos de la copia de seguridad periódica, que no es un run.
BACKUP_OPERATION: Final = "backup"
SCAN_CHANGE_COUNTS: Final = ("new", "modified", "conversion_errors", "failed_folders")


def _scheduled(db: Session, run: Run) -> bool:
    return (
        run.project_id is not None
        and db.scalar(select(func.count()).select_from(ScanSchedule).where(ScanSchedule.last_run_id == run.id)) == 1
    )


def should_notify(run: Run, status: str, *, scheduled: bool) -> bool:
    """Si el run terminado con ``status`` avisa a quien lo lanzó.

    No avisan los runs de sistema, los del chat, las vistas previas ni los cancelados por una persona (lo ve en el
    historial quien cancela, y el resto de cancelaciones son de un tiempo agotado, que termina en ``failed``). Un escaneo programado que terminó bien sin
    cambios tampoco, para no llenar la bandeja cada noche.

    Example:
        >>> from app.db.models import Run
        >>> run = Run(project_id=1, created_by=2, queue="cpu", operation="scan", params={}, result={"new": 0})
        >>> should_notify(run, "succeeded", scheduled=False), should_notify(run, "succeeded", scheduled=True)
        (True, False)
    """
    if run.created_by is None or run.project_id is None or run.queue in SILENT_QUEUES:
        return False
    if (run.params or {}).get("dry_run") or status == "cancelled":
        return False
    if scheduled and status == "succeeded":
        result = run.result or {}
        return any(int(result.get(key) or 0) for key in SCAN_CHANGE_COUNTS)
    return True


def notify_finished(db: Session, run_id: str, status: str, code: str | None) -> None:
    """Añade, si toca, la notificación del run ``run_id`` que acaba de terminar con ``status``. No confirma.

    Va en un *savepoint*: si falla, se pierde el aviso, pero el cierre del run sigue adelante.
    """
    try:
        with db.begin_nested():
            run = db.get(Run, run_id)
            if run is None:
                return
            scheduled = _scheduled(db, run)
            if run.created_by is None or not should_notify(run, status, scheduled=scheduled):
                return
            db.add(
                Notification(
                    user_id=run.created_by,
                    project_id=run.project_id,
                    run_id=run.id,
                    kind="run_finished",
                    operation=run.operation,
                    status=status,
                    error_code=code,
                    scheduled=scheduled,
                )
            )
    except SQLAlchemyError as exc:
        logger.error("No se pudo crear la notificación", extra={"run_id": run_id, "exc_type": type(exc).__name__})


def notify_schedule_failed(db: Session, schedule: ScanSchedule, user_id: int, code: str) -> None:
    """Avisa a ``user_id`` de que la programación del proyecto no pudo encolar el escaneo. No confirma."""
    db.add(
        Notification(
            user_id=user_id,
            project_id=schedule.project_id,
            kind="schedule_failed",
            operation="scan",
            error_code=code,
            scheduled=True,
        )
    )


def notify_backup_failed(db: Session, code: str) -> int:
    """Avisa a quienes administran la instancia de que la copia de seguridad periódica no se hizo; a cuántas personas.

    Quien ya tiene un aviso igual sin leer no recibe otro: una copia que falla cada hora no llena la bandeja. Se guarda
    como un ``run_finished`` sin run (``operation`` = ``backup``): ``kind`` está limitado en la BD y no hay migración.
    """
    admins = list(db.scalars(select(User.id).where(User.is_instance_admin.is_(True), User.is_active.is_(True))))
    pending = set(
        db.scalars(
            select(Notification.user_id).where(
                Notification.operation == BACKUP_OPERATION,
                Notification.error_code == code,
                Notification.read_at.is_(None),
            )
        )
    )
    targets = [user_id for user_id in admins if user_id not in pending]
    db.add_all(
        Notification(user_id=user_id, kind="run_finished", operation=BACKUP_OPERATION, status="failed", error_code=code)
        for user_id in targets
    )
    db.commit()
    return len(targets)


def unread_count(db: Session, user_id: int) -> int:
    """Notificaciones sin leer de ``user_id``."""
    query = (
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
    )
    return int(db.scalar(query) or 0)


def list_for(
    db: Session, user_id: int, *, unread: bool = False, limit: int = 50, offset: int = 0
) -> tuple[list[Notification], int]:
    """Notificaciones de ``user_id``, las más recientes primero, y su total."""
    where = [Notification.user_id == user_id]
    if unread:
        where.append(Notification.read_at.is_(None))
    total = int(db.scalar(select(func.count()).select_from(Notification).where(*where)) or 0)
    rows = db.scalars(
        select(Notification)
        .where(*where)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


def mark_read(db: Session, user_id: int, notification_id: int | None = None) -> int:
    """Marca leída la notificación ``notification_id`` de ``user_id`` (o todas sin ``notification_id``); cuántas."""
    query = update(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))
    if notification_id is not None:
        query = query.where(Notification.id == notification_id)
    changed = db.execute(query.values(read_at=utcnow()))
    db.commit()
    return int(getattr(changed, "rowcount", 0) or 0)


def purge_read(db: Session, *, retention_days: int) -> int:
    """Borra las notificaciones leídas hace más de ``retention_days`` días; cuántas."""
    removed = db.execute(
        delete(Notification).where(
            Notification.read_at.is_not(None), Notification.read_at < utcnow() - timedelta(days=retention_days)
        )
    )
    db.commit()
    return int(getattr(removed, "rowcount", 0) or 0)
