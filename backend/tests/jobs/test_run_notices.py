"""Los avisos del run llegan a su ``run.log`` descargable y no al log del contenedor."""

from __future__ import annotations

import io
import json
import logging
import logging.handlers
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Location, RunEvent
from app.domain.runs.results import NoopResult
from app.jobs import queue, runner
from app.jobs.context import JobContext, notices
from app.workspace import runs as workspace
from tests.conftest import project_payload

INFO_NOTICE = "Carpeta 1 de 1: «Informe sintético»."
WARNING_NOTICE = "No se pudo copiar «100 %s.pdf»."
PATH_NOTICE = "Fallo en /data/projects/7/cache.db"


def _noop_with_notices(ctx: JobContext, _params: Any, _project: Any) -> NoopResult:
    ctx.log(INFO_NOTICE)
    ctx.log(WARNING_NOTICE, level="warning")
    ctx.log(PATH_NOTICE, level="error")
    return NoopResult(steps=1)


def test_notices_go_to_the_run_log_and_not_to_the_container_log(
    user_client: TestClient,
    project_locations: dict[str, Location],
    migrated: Settings,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # El runner real, en este proceso: no debe reconfigurar el logging de pytest.
    monkeypatch.setattr(runner, "configure_logging", lambda _level: None)
    monkeypatch.setitem(runner.REGISTRY, "noop", _noop_with_notices)
    # Como la salida del contenedor: un handler en el logger raíz (`caplog` escucha también los que no propagan).
    container = io.StringIO()
    monkeypatch.setattr(logging.getLogger(), "handlers", [logging.StreamHandler(container)])
    monkeypatch.setattr(logging.getLogger(), "level", logging.INFO)
    project = user_client.post("/api/v1/projects", json=project_payload(project_locations)).json()
    body = {"operation": "noop", "steps": 1, "step_seconds": 0}
    run_id = user_client.post(f"/api/v1/projects/{project['id']}/runs", json=body).json()["id"]
    assert queue.claim_next(db, "w-test", ("cpu",)) == run_id

    runner.main(run_id)

    log = (workspace.run_dir(migrated, run_id) / workspace.LOG_REL).read_text(encoding="utf-8")
    written = [line for line in map(json.loads, log.splitlines()) if line["logger"] == notices.name]
    assert [(line["level"], line["msg"]) for line in written] == [
        ("INFO", INFO_NOTICE),
        ("WARNING", WARNING_NOTICE),
        ("ERROR", "Fallo en «ruta»"),  # segunda barrera: quien avisa ya no debería poner rutas del contenedor
    ]
    assert "Run terminado" in container.getvalue()
    assert "Informe sintético" not in container.getvalue() and "No se pudo copiar" not in container.getvalue()
    # Al terminar no queda enganchado el fichero de este run, y los avisos se siguen viendo en su detalle.
    assert not [h for h in notices.handlers if isinstance(h, logging.handlers.RotatingFileHandler)]
    events = db.scalars(
        select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.type == "log").order_by(RunEvent.seq)
    )
    assert [e.data["message"] for e in events] == [INFO_NOTICE, WARNING_NOTICE, PATH_NOTICE]
