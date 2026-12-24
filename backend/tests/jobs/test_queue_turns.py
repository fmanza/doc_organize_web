"""Turno entre proyectos al reclamar un run: nadie acapara la cola, y dos workers nunca toman el mismo."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.models import DEFAULT_TENANT_ID, Location, Project, Run, User
from app.db.session import get_engine
from app.jobs import queue

START = datetime(2026, 1, 1, tzinfo=UTC)

AddRun = Callable[..., None]


@pytest.fixture
def add(db: Session, project_locations: dict[str, Location], admin: User) -> AddRun:
    """``add("a1", "a")``: encola el run ``a1`` del proyecto ``a`` (``None`` = sin proyecto), un segundo después que
    el anterior."""
    projects: dict[str, int] = {}
    count = 0

    def _add(run_id: str, project: str | None, *, queue_name: str = "cpu") -> None:
        nonlocal count
        if project is not None and project not in projects:
            row = Project(
                tenant_id=DEFAULT_TENANT_ID,
                name=project,
                source_location_id=project_locations["source"].id,
                source_subpaths=["2024"],
                destination_location_id=project_locations["destination"].id,
                destination_subpath=project,
                created_by=admin.id,
            )
            db.add(row)
            db.flush()
            projects[project] = row.id
        count += 1
        db.add(
            Run(
                id=run_id,
                project_id=projects[project] if project is not None else None,
                operation="noop",
                queue=queue_name,
                created_at=START + timedelta(seconds=count),
            )
        )
        db.commit()

    return _add


@pytest.fixture(autouse=True)
def _clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cada reclamo ocurre un segundo después del anterior: el orden no depende de la resolución del reloj."""
    ticks = iter(range(10_000))
    monkeypatch.setattr(queue, "utcnow", lambda: START + timedelta(hours=1, seconds=next(ticks)))


def _claims(db: Session, times: int, queues: tuple[str, ...] = ("cpu",)) -> list[str | None]:
    return [queue.claim_next(db, "a:1", queues) for _ in range(times)]


def test_another_project_does_not_wait_for_all_the_runs_of_the_first(db: Session, add: AddRun) -> None:
    for run_id, project in (("a1", "a"), ("a2", "a"), ("a3", "a"), ("b1", "b")):
        add(run_id, project)

    assert _claims(db, 5) == ["a1", "b1", "a2", "a3", None]


def test_projects_take_turns_and_keep_their_own_order(db: Session, add: AddRun) -> None:
    for run_id in ("a1", "a2", "a3", "b1", "a4", "b2"):
        add(run_id, run_id[0])

    assert _claims(db, 6) == ["a1", "b1", "a2", "b2", "a3", "a4"]


def test_runs_without_project_are_one_more_turn(db: Session, add: AddRun) -> None:
    for run_id, project in (("s1", None), ("s2", None), ("a1", "a"), ("a2", "a")):
        add(run_id, project)

    assert _claims(db, 4) == ["s1", "a1", "s2", "a2"]


def test_the_turn_only_counts_the_queues_of_the_worker(db: Session, add: AddRun) -> None:
    """Un turno del chat no quita el suyo al proyecto en la cola de los escaneos."""
    add("chat", "a", queue_name="chat")
    add("a1", "a")
    add("b1", "b")

    assert _claims(db, 1, ("chat",)) == ["chat"]
    assert _claims(db, 2) == ["a1", "b1"]


def test_workers_claiming_at_once_never_take_the_same_run(migrated: Settings, add: AddRun) -> None:
    for index in range(24):
        add(f"r{index:02}", "abc"[index % 3])
    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    barrier = Barrier(4)

    def work(worker: int) -> list[str]:
        taken = []
        barrier.wait()
        with factory() as session:
            while (run_id := queue.claim_next(session, f"w:{worker}", ("cpu",))) is not None:
                taken.append(run_id)
        return taken

    with ThreadPoolExecutor(4) as pool:
        taken = [run_id for runs in pool.map(work, range(4)) for run_id in runs]

    assert sorted(taken) == [f"r{index:02}" for index in range(24)]
