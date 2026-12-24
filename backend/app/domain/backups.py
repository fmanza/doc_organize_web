"""Estado de la copia de seguridad periódica (3.21.0), para la administración.

No se guarda en ningún sitio: se deduce de lo que hay. ``periodic_tasks`` dice cuándo empezó el último intento y qué
worker lo hizo, y ``/data/backups/auto``, qué copias hay. Solo lee.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db import backup
from app.db.models import PeriodicTask, Worker
from app.domain.runs.workers import is_alive

#: Nombre de la tarea en ``periodic_tasks``.
BACKUP_TASK: Final = "backup"

#: ``never``: aún no se ha intentado; ``running``: en marcha; ``ok``: el último intento dejó una copia; ``failed``: no la
#: dejó (falló, no había espacio o el worker se paró a mitad).
BackupState = Literal["never", "running", "ok", "failed"]


@dataclass(frozen=True)
class BackupStatus:
    """Estado de las copias periódicas.

    Attributes:
        enabled: Si están activadas (``backup_interval_hours`` > 0); lo demás se informa también con ellas apagadas.
        state: Cómo acabó el último intento.
        last_attempt_at: Cuándo empezó el último intento.
        last_copy_at: Cuándo empezó la copia más reciente que se conserva: puede ser anterior al último intento.
        last_copy_bytes: Lo que ocupa esa copia; ``None`` si su manifiesto no se puede leer.
        copies: Copias periódicas que hay (las hechas a mano no cuentan).
    """

    enabled: bool
    state: BackupState
    last_attempt_at: datetime | None
    last_copy_at: datetime | None
    last_copy_bytes: int | None
    copies: int


def _size(copy: Path) -> int | None:
    try:
        files = json.loads((copy / backup.MANIFEST).read_text(encoding="utf-8"))["files"]
        return sum(int(item["size"]) for item in files)
    except OSError, ValueError, KeyError, TypeError:
        return None


def _in_progress(db: Session, task: PeriodicTask, settings: Settings) -> bool:
    """Si el worker del último intento sigue vivo y no ha arrancado después: tras reiniciar puede tener el mismo id."""
    worker = db.get(Worker, task.claimed_by) if task.claimed_by else None
    return (
        worker is not None
        and task.last_run_at is not None
        and worker.started_at <= task.last_run_at
        and is_alive(worker, settings)
    )


def status(db: Session, settings: Settings) -> BackupStatus:
    """Estado de las copias periódicas; ``settings`` son los ajustes efectivos."""
    root = settings.data_dir / backup.BACKUPS_DIR / backup.AUTO_DIR
    started = backup.started_copies(root)
    done = [(when, path) for when, path in started if (path / backup.MANIFEST).is_file()]
    task = db.get(PeriodicTask, BACKUP_TASK)
    attempt = task.last_run_at if task is not None else None
    state: BackupState = "never"
    if task is not None and attempt is not None:
        # El nombre de la copia no lleva fracciones de segundo.
        since = attempt.replace(microsecond=0)
        if any(when >= since for when, _ in done):
            state = "ok"
        elif any(when >= since for when, _ in started) and _in_progress(db, task, settings):
            state = "running"
        else:
            state = "failed"
    last = done[-1] if done else None
    return BackupStatus(
        enabled=settings.backup_interval_hours > 0,
        state=state,
        last_attempt_at=attempt.astimezone(UTC) if attempt is not None else None,
        last_copy_at=last[0] if last else None,
        last_copy_bytes=_size(last[1]) if last else None,
        copies=len(done),
    )
