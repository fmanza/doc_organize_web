"""Notificaciones al terminar un run y programación del re-escaneo (web 3.16)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.api.v1.schemas._common import _Out
from app.domain.schedules.service import ScheduleIn as ScanScheduleIn
from app.domain.schedules.service import ScheduleScan as ScanScheduleScan

NotificationKind = Literal["run_finished", "schedule_failed"]


class NotificationOut(_Out):
    """Aviso de un run terminado o de un escaneo programado que no se pudo encolar; solo códigos, que traduce el
    cliente."""

    id: int
    kind: NotificationKind
    project_id: int | None
    run_id: str | None
    operation: str | None
    status: str | None
    error_code: str | None
    scheduled: bool
    created_at: datetime
    read_at: datetime | None


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    total: int


class UnreadCountOut(BaseModel):
    unread: int


class ScanScheduleOut(BaseModel):
    """Programación del re-escaneo del proyecto, con la siguiente franja y el resultado del último disparo."""

    frequency: Literal["daily", "weekly"]
    weekday: int | None
    hour: int
    timezone: str
    enabled: bool
    scan: ScanScheduleScan
    owner_id: int | None
    next_run_at: datetime | None
    last_fired_at: datetime | None
    last_run_id: str | None
    last_status: Literal["enqueued", "skipped_busy", "failed"] | None
    last_error_code: str | None


__all__ = [
    "NotificationKind",
    "NotificationOut",
    "NotificationPage",
    "ScanScheduleIn",
    "ScanScheduleOut",
    "ScanScheduleScan",
    "UnreadCountOut",
]
