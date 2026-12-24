"""Notificaciones al terminar un run y re-escaneos programados (web 3.16)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import AuditEntry, Location, Notification, Run, ScanSchedule, User
from app.domain.notifications import service as notifications
from app.domain.schedules import service as schedules
from app.jobs import queue
from tests.conftest import add_member, login_as, project_payload


@pytest.fixture
def project(user_client: TestClient, project_locations: dict[str, Location]) -> dict[str, Any]:
    response = user_client.post("/api/v1/projects", json=project_payload(project_locations, source_subpaths=["2024"]))
    assert response.status_code == 201, response.text
    return dict(response.json())


def _running(db: Session, project_id: int, user_id: int, **extra: Any) -> str:
    run = Run(
        id=str(uuid.uuid4()),
        project_id=project_id,
        operation=extra.pop("operation", "scan"),
        queue=extra.pop("queue", "cpu"),
        status="running",
        created_by=user_id,
        params=extra.pop("params", {}),
        result=extra.pop("result", None),
    )
    db.add(run)
    db.commit()
    return run.id


def _mine(db: Session, user_id: int) -> list[Notification]:
    db.expire_all()
    return list(db.scalars(select(Notification).where(Notification.user_id == user_id)))


# --- notificaciones ----------------------------------------------------------------------------------------------


def test_finished_run_notifies_who_launched_it(
    user_client: TestClient, db: Session, user: User, project: dict[str, Any]
) -> None:
    run_id = _running(db, project["id"], user.id)

    assert queue.finish(db, run_id, "failed", code="scan_failed", message="detalle con /ruta/secreta")

    listed = user_client.get("/api/v1/notifications").json()
    assert user_client.get("/api/v1/notifications/unread-count").json() == {"unread": 1}
    item = listed["items"][0]
    assert listed["total"] == 1
    assert (item["kind"], item["run_id"], item["status"], item["error_code"]) == (
        "run_finished",
        run_id,
        "failed",
        "scan_failed",
    )
    assert "ruta" not in str(item)  # solo códigos: nunca el mensaje de error


def test_chat_previews_and_cancellations_do_not_notify(db: Session, user: User, project: dict[str, Any]) -> None:
    quiet = [
        _running(db, project["id"], user.id, queue="chat", operation="chat_answer"),
        _running(db, project["id"], user.id, params={"dry_run": True, "force": True}),
    ]
    for run_id in quiet:
        queue.finish(db, run_id, "succeeded")
    queue.finish(db, _running(db, project["id"], user.id), "cancelled")

    assert _mine(db, user.id) == []


def test_notifications_are_private_and_marked_read(
    user_client: TestClient, db: Session, user: User, project: dict[str, Any], make_user: Callable[..., User]
) -> None:
    other = add_member(user_client, project["id"], make_user, "otra", "editor")
    queue.finish(db, _running(db, project["id"], user.id), "succeeded")
    mine = user_client.get("/api/v1/notifications").json()["items"][0]["id"]

    assert other.get("/api/v1/notifications").json() == {"items": [], "total": 0}
    assert other.post(f"/api/v1/notifications/{mine}/read").status_code == 204
    assert user_client.get("/api/v1/notifications/unread-count").json() == {"unread": 1}  # la ajena no cambia
    assert user_client.post(f"/api/v1/notifications/{mine}/read").status_code == 204
    assert user_client.get("/api/v1/notifications?unread=true").json()["total"] == 0


def test_read_notifications_are_purged_after_retention(db: Session, user: User, project: dict[str, Any]) -> None:
    queue.finish(db, _running(db, project["id"], user.id), "succeeded")
    queue.finish(db, _running(db, project["id"], user.id), "succeeded")
    old, recent = _mine(db, user.id)
    old.read_at = datetime.now(UTC) - timedelta(days=40)
    db.commit()

    assert notifications.purge_read(db, retention_days=30) == 1
    assert [n.id for n in _mine(db, user.id)] == [recent.id]


# --- programación ------------------------------------------------------------------------------------------------


def _schedule_url(project: dict[str, Any]) -> str:
    return f"/api/v1/projects/{project['id']}/scan-schedule"


def _due(db: Session, project_id: int) -> datetime:
    db.expire_all()
    schedule = db.get(ScanSchedule, project_id)
    assert schedule is not None and schedule.next_run_at is not None
    return schedule.next_run_at


def test_schedule_is_saved_by_editors_only(
    user_client: TestClient, project: dict[str, Any], make_user: Callable[..., User]
) -> None:
    viewer = add_member(user_client, project["id"], make_user, "lectora", "viewer")
    body = {"frequency": "weekly", "weekday": 0, "hour": 3}

    assert user_client.get(_schedule_url(project)).json() is None
    assert viewer.put(_schedule_url(project), json=body).status_code == 403
    saved = user_client.put(_schedule_url(project), json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["next_run_at"] and saved.json()["timezone"] == "UTC"
    assert viewer.get(_schedule_url(project)).json()["frequency"] == "weekly"
    assert (
        user_client.put(_schedule_url(project), json={"frequency": "daily", "weekday": 2, "hour": 3}).status_code == 422
    )
    assert (
        user_client.put(_schedule_url(project), json={**body, "scan": {"force": True}}).status_code == 422
    )  # forzar pide confirmación de una persona
    bad = user_client.put(_schedule_url(project), json={**body, "scan": {"folders": ["2025"]}})
    assert bad.status_code == 422 and bad.json()["code"] == "folder_not_saved"
    assert user_client.delete(_schedule_url(project)).status_code == 204
    assert user_client.get(_schedule_url(project)).json() is None


def test_due_schedule_enqueues_one_scan_per_slot(
    user_client: TestClient, db: Session, migrated: Settings, user: User, project: dict[str, Any]
) -> None:
    user_client.put(_schedule_url(project), json={"frequency": "daily", "hour": 3})
    now = _due(db, project["id"]) + timedelta(minutes=1)

    first = schedules.fire_due(db, migrated, now=now)
    second = schedules.fire_due(db, migrated, now=now)  # otro worker en la misma franja

    runs = list(db.scalars(select(Run).where(Run.project_id == project["id"], Run.operation == "scan")))
    assert first == {"enqueued": 1} and second == {}
    assert len(runs) == 1 and runs[0].created_by == user.id and not runs[0].params["force"]
    state = user_client.get(_schedule_url(project)).json()
    assert state["last_status"] == "enqueued" and state["last_run_id"] == runs[0].id
    assert _due(db, project["id"]) > now  # salta a la siguiente franja


def test_a_schedule_can_repair_lost_outputs(
    user_client: TestClient, db: Session, migrated: Settings, project: dict[str, Any]
) -> None:
    """web 3.23.0 (G85): mismas opciones que un escaneo a mano, también apagada por defecto."""
    body = {"frequency": "daily", "hour": 3}
    default = user_client.put(_schedule_url(project), json=body).json()
    saved = user_client.put(_schedule_url(project), json={**body, "scan": {"repair_outputs": True}}).json()

    schedules.fire_due(db, migrated, now=_due(db, project["id"]) + timedelta(minutes=1))

    run = db.scalars(select(Run).where(Run.project_id == project["id"], Run.operation == "scan")).one()
    assert default["scan"]["repair_outputs"] is False and saved["scan"]["repair_outputs"] is True
    assert run.params["repair_outputs"] is True


def test_stale_claim_loses_to_the_first_worker(
    user_client: TestClient, db: Session, migrated: Settings, project: dict[str, Any]
) -> None:
    user_client.put(_schedule_url(project), json={"frequency": "daily", "hour": 3})
    now = _due(db, project["id"]) + timedelta(minutes=1)
    schedule = db.get(ScanSchedule, project["id"])
    assert schedule is not None
    # El segundo worker leyó la fila antes del primer reclamo: tiene la misma franja vencida.
    read_before = SimpleNamespace(
        project_id=schedule.project_id, frequency="daily", weekday=None, hour=3, next_run_at=schedule.next_run_at
    )
    tz = schedules._tz(migrated)

    assert schedules._claim(db, cast(Any, read_before), now, tz)
    assert not schedules._claim(db, cast(Any, read_before), now, tz)


def test_busy_project_skips_the_slot(
    user_client: TestClient, db: Session, migrated: Settings, user: User, project: dict[str, Any]
) -> None:
    user_client.put(_schedule_url(project), json={"frequency": "daily", "hour": 3})
    db.add(
        Run(
            id=str(uuid.uuid4()),
            project_id=project["id"],
            operation="scan",
            status="running",
            is_write=True,
            created_by=user.id,
        )
    )
    db.commit()

    fired = schedules.fire_due(db, migrated, now=_due(db, project["id"]) + timedelta(minutes=1))

    assert fired == {"skipped_busy": 1}
    assert user_client.get(_schedule_url(project)).json()["last_status"] == "skipped_busy"
    assert _mine(db, user.id) == []


def test_owner_without_permission_is_not_used_and_is_told(
    user_client: TestClient,
    db: Session,
    migrated: Settings,
    user: User,
    project: dict[str, Any],
    make_user: Callable[..., User],
) -> None:
    editor = add_member(user_client, project["id"], make_user, "editora", "editor")
    assert editor.put(_schedule_url(project), json={"frequency": "daily", "hour": 3}).status_code == 200
    member_id = editor.get("/api/v1/auth/me").json()["id"]
    assert user_client.patch(
        f"/api/v1/projects/{project['id']}/members/{member_id}", json={"role": "viewer"}
    ).is_success

    fired = schedules.fire_due(db, migrated, now=_due(db, project["id"]) + timedelta(minutes=1))

    assert fired == {"failed": 1}
    assert db.scalars(select(Run).where(Run.project_id == project["id"])).first() is None
    told = _mine(db, member_id)
    assert [(n.kind, n.error_code) for n in told] == [("schedule_failed", "project_forbidden")]
    failures = db.scalars(select(AuditEntry).where(AuditEntry.action == "project.scan_schedule_fail")).all()
    assert [(e.outcome, e.details) for e in failures] == [("failure", {"code": "project_forbidden"})]  # 3.17.1


def test_deactivated_owner_disables_the_schedule(
    user_client: TestClient,
    db: Session,
    migrated: Settings,
    user: User,
    project: dict[str, Any],
    make_user: Callable[..., User],
) -> None:
    editor = add_member(user_client, project["id"], make_user, "editora", "editor")
    editor.put(_schedule_url(project), json={"frequency": "daily", "hour": 3})
    owner = db.scalar(select(User).where(User.username == "editora"))
    assert owner is not None
    owner.is_active = False
    db.commit()

    schedules.fire_due(db, migrated, now=_due(db, project["id"]) + timedelta(minutes=1))

    state = user_client.get(_schedule_url(project)).json()
    assert not state["enabled"] and state["last_error_code"] == "schedule_owner_missing"
    assert [n.error_code for n in _mine(db, user.id)] == ["schedule_owner_missing"]  # avisa al propietario


def test_scheduled_scan_without_changes_does_not_notify(
    user_client: TestClient, db: Session, migrated: Settings, user: User, project: dict[str, Any]
) -> None:
    user_client.put(_schedule_url(project), json={"frequency": "daily", "hour": 3})
    schedules.fire_due(db, migrated, now=_due(db, project["id"]) + timedelta(minutes=1))
    run_id = user_client.get(_schedule_url(project)).json()["last_run_id"]
    db.query(Run).filter(Run.id == run_id).update({"status": "running", "result": {"new": 0, "modified": 0}})
    db.commit()
    queue.finish(db, run_id, "succeeded")
    assert _mine(db, user.id) == []

    changed = _running(db, project["id"], user.id, result={"new": 2})
    db.query(ScanSchedule).filter(ScanSchedule.project_id == project["id"]).update({"last_run_id": changed})
    db.commit()
    queue.finish(db, changed, "succeeded")
    assert [(n.scheduled, n.status) for n in _mine(db, user.id)] == [(True, "succeeded")]


def test_schedule_from_other_tenant_project_is_hidden(
    user_client: TestClient, project: dict[str, Any], client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user("ajena")
    stranger = login_as(client, "ajena")

    assert stranger.get(_schedule_url(project)).status_code == 404
    assert stranger.put(_schedule_url(project), json={"frequency": "daily", "hour": 3}).status_code == 404


def test_failed_notification_does_not_leave_the_run_open(
    db: Session, user: User, project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> bool:
        raise SQLAlchemyError("fallo simulado")

    monkeypatch.setattr(notifications, "_scheduled", broken)
    run_id = _running(db, project["id"], user.id)

    assert queue.finish(db, run_id, "succeeded")

    db.expire_all()
    run = db.get(Run, run_id)
    assert run is not None and run.status == "succeeded" and _mine(db, user.id) == []


def test_removed_member_loses_the_project_notifications(
    user_client: TestClient, db: Session, project: dict[str, Any], make_user: Callable[..., User]
) -> None:
    """3.17.1: quien sale de un proyecto deja de ver sus avisos (nombre del proyecto, ejecuciones)."""
    editor = add_member(user_client, project["id"], make_user, "editora", "editor")
    member_id = editor.get("/api/v1/auth/me").json()["id"]
    run_id = _running(db, project["id"], member_id)
    assert queue.finish(db, run_id, "succeeded")
    assert len(_mine(db, member_id)) == 1

    assert user_client.delete(f"/api/v1/projects/{project['id']}/members/{member_id}").is_success

    assert _mine(db, member_id) == []
    assert editor.get("/api/v1/notifications").json()["total"] == 0
