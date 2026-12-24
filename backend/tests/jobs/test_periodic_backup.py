"""Copia de seguridad periódica (3.21.0): apagada por defecto, en su hilo, comprobada, rotada y con aviso si falla."""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db import backup
from app.db.models import AppSetting, Notification, PeriodicTask, User, Worker, utcnow
from app.domain import backups
from app.domain.settings.service import effective_settings
from app.jobs.worker import JobWorker


class Usage(NamedTuple):
    total: int
    used: int
    free: int


@pytest.fixture
def worker(migrated: Settings) -> JobWorker:
    return JobWorker(get_settings())


def _enable(db: Session, *, hours: int = 24, keep: int = 7) -> None:
    for key, value in (("backup_interval_hours", hours), ("backup_keep", keep)):
        db.merge(AppSetting(key=key, value=value))
    db.commit()


def _maintain(worker: JobWorker) -> None:
    """Una vuelta del mantenimiento, esperando al hilo de la copia si la lanza."""
    worker.maintenance_once()
    for thread in threading.enumerate():
        if thread.name == "dow-backup":
            thread.join(30)
            assert not thread.is_alive()


def _auto(settings: Settings) -> Path:
    return settings.data_dir / backup.BACKUPS_DIR / backup.AUTO_DIR


def _old(root: Path, *stamps: str, manifest: bool = True) -> None:
    for stamp in stamps:
        (root / stamp).mkdir(parents=True)
        if manifest:
            (root / stamp / backup.MANIFEST).write_text('{"files": []}', encoding="utf-8")


def test_it_is_off_by_default(worker: JobWorker, migrated: Settings, db: Session) -> None:
    _maintain(worker)

    assert not (migrated.data_dir / backup.BACKUPS_DIR).exists()
    assert db.get(PeriodicTask, "backup") is None


def test_it_copies_once_per_interval(worker: JobWorker, migrated: Settings, db: Session) -> None:
    _enable(db)

    _maintain(worker)
    _maintain(worker)

    [copy] = backup.backups(_auto(migrated))
    assert backup.verify_backup(copy) == []
    assert (copy / "config.db").is_file()
    assert db.scalar(select(Notification)) is None


def test_it_copies_again_when_the_interval_is_over(worker: JobWorker, migrated: Settings, db: Session) -> None:
    _enable(db, hours=2)
    db.add(PeriodicTask(name="backup", last_run_at=utcnow() - timedelta(hours=1)))
    db.commit()
    _maintain(worker)
    assert backup.backups(_auto(migrated)) == []

    db.execute(update(PeriodicTask).values(last_run_at=utcnow() - timedelta(hours=3)))
    db.commit()
    _maintain(worker)
    assert len(backup.backups(_auto(migrated))) == 1


def test_rotation_keeps_the_newest_and_never_the_manual_ones(
    worker: JobWorker, migrated: Settings, db: Session
) -> None:
    manual = migrated.data_dir / backup.BACKUPS_DIR
    _old(manual, "20250101T000000Z")
    _old(_auto(migrated), "20260101T000000Z", "20260102T000000Z")
    _enable(db, keep=2)

    _maintain(worker)

    names = [path.name for path in backup.backups(_auto(migrated))]
    assert names[0] == "20260102T000000Z" and len(names) == 2
    assert [path.name for path in backup.backups(manual)] == ["20250101T000000Z"]


def test_half_done_copies_are_cleaned_but_not_a_recent_one(migrated: Settings) -> None:
    """Sin manifiesto y de hace más de un día: el worker se paró a mitad. Una reciente puede ser de otro worker."""
    recent = (datetime.now(UTC) - timedelta(hours=1)).strftime("%Y%m%dT%H%M%SZ")
    _old(_auto(migrated), "20260101T000000Z", recent, manifest=False)
    (_auto(migrated) / "otra-cosa").mkdir()

    created = backup.periodic_backup(migrated, keep=7)

    assert {path.name for path in _auto(migrated).iterdir()} == {recent, "otra-cosa", created.name}


def test_without_space_nothing_is_written_and_admins_are_told_once(
    worker: JobWorker,
    migrated: Settings,
    db: Session,
    admin: User,
    make_user: Callable[..., User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    make_user("ana")
    blocked = make_user("antes", role="admin")
    blocked.is_active = False
    _old(_auto(migrated), "20260101T000000Z")
    _enable(db, keep=1)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: Usage(10**12, 10**12, backup.FREE_MARGIN_BYTES))

    for _ in range(2):
        _maintain(worker)
        db.execute(update(PeriodicTask).values(last_run_at=None))
        db.commit()

    assert [path.name for path in _auto(migrated).iterdir()] == ["20260101T000000Z"]  # la anterior sigue
    [notice] = db.scalars(select(Notification))
    assert (notice.user_id, notice.operation, notice.status, notice.error_code) == (
        admin.id,
        "backup",
        "failed",
        "backup_no_space",
    )
    assert (notice.project_id, notice.run_id) == (None, None)


def test_a_wrong_copy_is_deleted_and_the_previous_ones_are_kept(
    worker: JobWorker, migrated: Settings, db: Session, admin: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    _old(_auto(migrated), "20260101T000000Z")
    _enable(db, keep=1)
    monkeypatch.setattr(backup, "verify_backup", lambda _: ["config.db: dañada."])

    _maintain(worker)

    assert [path.name for path in _auto(migrated).iterdir()] == ["20260101T000000Z"]
    assert db.scalars(select(Notification.error_code)).all() == ["backup_invalid"]


@pytest.mark.parametrize("error", [OSError("fallo"), sqlite3.OperationalError("bloqueada")])
def test_any_other_failure_is_told_too_and_the_next_one_still_runs(
    worker: JobWorker,
    migrated: Settings,
    db: Session,
    admin: User,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
) -> None:
    _enable(db)

    def broken(*_: object, **__: object) -> Path:
        raise error

    with monkeypatch.context() as patch:
        patch.setattr(backup, "create_backup", broken)
        _maintain(worker)
    assert db.scalars(select(Notification.error_code)).all() == ["backup_failed"]

    db.execute(update(PeriodicTask).values(last_run_at=None))
    db.commit()
    _maintain(worker)
    assert len(backup.backups(_auto(migrated))) == 1


def test_a_slow_copy_does_not_delay_the_rest_of_the_maintenance(
    worker: JobWorker, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable(db)
    release = threading.Event()
    calls: list[int] = []

    def slow(settings: Settings, *, keep: int) -> Path:
        calls.append(keep)
        assert release.wait(30)
        return settings.data_dir

    monkeypatch.setattr(backup, "periodic_backup", slow)
    try:
        worker.maintenance_once()  # vuelve con la copia aún en marcha
        assert db.get(PeriodicTask, "purge_workspace") is not None
        db.execute(update(PeriodicTask).where(PeriodicTask.name == "backup").values(last_run_at=None))
        db.commit()
        worker.maintenance_once()  # le vuelve a tocar, pero la anterior no ha terminado
        assert calls == [7]
    finally:
        release.set()
    _maintain(worker)


@pytest.mark.skipif(sys.platform == "win32", reason="permisos POSIX")
def test_the_copy_is_private_without_touching_the_umask_of_the_process(migrated: Settings) -> None:
    """``umask`` es de todo el proceso: si la copia la cambiara, la heredarían los jobs que arrancan mientras."""
    seen: list[int] = []
    original = backup._copy

    def spy(source: Path, target: Path) -> None:
        current = os.umask(0o022)
        os.umask(current)
        seen.append(current)
        original(source, target)

    before = os.umask(0o022)
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(backup, "_copy", spy)
            created = backup.periodic_backup(migrated, keep=7)
    finally:
        os.umask(before)

    assert seen == [0o022]
    assert created.stat().st_mode & 0o777 == 0o700
    assert (created / "config.db").stat().st_mode & 0o777 == 0o600


def test_only_the_instance_admin_changes_it_and_the_range_is_checked(admin_client: TestClient, db: Session) -> None:
    url = "/api/v1/admin/settings"
    assert admin_client.patch(url, json={"values": {"backup_interval_hours": 24, "backup_keep": 3}}).status_code == 200
    assert admin_client.patch(url, json={"values": {"backup_keep": 0}}).status_code == 422
    items = {item["key"]: item for item in admin_client.get(url).json()["items"]}
    assert (items["backup_interval_hours"]["value"], items["backup_interval_hours"]["default"]) == (24, 0)
    assert items["backup_keep"]["group"] == "storage"


# --- estado para la administración ---------------------------------------------------------------------------------


def _status(db: Session) -> backups.BackupStatus:
    db.expire_all()
    return backups.status(db, effective_settings(db, get_settings()))


def _attempt(db: Session, settings: Settings, *, worker_started: timedelta, heartbeat: timedelta) -> None:
    """Un intento de hace un minuto con la copia aún sin manifiesto, de un worker con esas fechas."""
    now = utcnow()
    began = now - timedelta(minutes=1)
    _old(_auto(settings), began.strftime("%Y%m%dT%H%M%SZ"), manifest=False)
    db.add(PeriodicTask(name=backups.BACKUP_TASK, last_run_at=began, claimed_by="w:1"))
    db.add(Worker(id="w:1", queues=["cpu"], version="0", started_at=now - worker_started, heartbeat_at=now - heartbeat))
    db.commit()


def test_status_before_the_first_copy(migrated: Settings, db: Session) -> None:
    assert _status(db) == backups.BackupStatus(False, "never", None, None, None, 0)


def test_status_after_a_copy_and_after_turning_it_off(worker: JobWorker, migrated: Settings, db: Session) -> None:
    _enable(db)
    _maintain(worker)

    status = _status(db)

    [copy] = backup.backups(_auto(migrated))
    assert (status.enabled, status.state, status.copies) == (True, "ok", 1)
    assert status.last_copy_bytes == sum(p.stat().st_size for p in copy.rglob("*.db"))
    assert status.last_copy_at is not None and status.last_attempt_at is not None
    assert abs(status.last_copy_at - status.last_attempt_at) < timedelta(seconds=30)

    _enable(db, hours=0)
    assert (_status(db).enabled, _status(db).state) == (False, "ok")


def test_status_of_a_failure_still_shows_the_previous_copy(
    worker: JobWorker, migrated: Settings, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _old(_auto(migrated), "20260101T000000Z")
    _enable(db)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: Usage(1, 1, 0))
    _maintain(worker)

    status = _status(db)

    assert (status.state, status.copies) == ("failed", 1)
    assert status.last_copy_at == datetime(2026, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    ("worker_started", "heartbeat", "state"),
    [
        (timedelta(hours=1), timedelta(0), "running"),
        (timedelta(hours=1), timedelta(minutes=30), "failed"),  # el worker dejó de responder
        (timedelta(seconds=10), timedelta(0), "failed"),  # se reinició con el mismo identificador
    ],
)
def test_status_tells_a_running_copy_from_an_interrupted_one(
    migrated: Settings, db: Session, worker_started: timedelta, heartbeat: timedelta, state: str
) -> None:
    _attempt(db, migrated, worker_started=worker_started, heartbeat=heartbeat)

    assert (_status(db).state, _status(db).copies, _status(db).last_copy_at) == (state, 0, None)


def test_status_survives_an_unreadable_manifest(migrated: Settings, db: Session) -> None:
    _old(_auto(migrated), "20260101T000000Z")
    (_auto(migrated) / "20260101T000000Z" / backup.MANIFEST).write_text("roto", encoding="utf-8")

    assert (_status(db).copies, _status(db).last_copy_bytes) == (1, None)
