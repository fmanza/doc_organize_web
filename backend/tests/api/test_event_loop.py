"""Ninguna petición deja a las demás sin respuesta: ``/api/health`` contesta mientras otra trabaja (web 3.18.7).

La API es un solo proceso con un bucle de eventos. Cada caso detiene a propósito una parte síncrona de la petición (base
de datos, disco) hasta que ``/api/health`` haya respondido: si esa parte corre en el bucle, la salud no llega a tiempo.
"""

from __future__ import annotations

import hashlib
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import AppSetting, Location
from app.domain.context import quality
from app.domain.uploads import service
from tests.conftest import project_payload

PDF = b"%PDF-1.7\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
#: Lo que espera la parte detenida antes de rendirse (solo se agota si el bucle está bloqueado).
PATIENCE = 3.0


class Gate:
    """Detiene a quien pasa por ella hasta que se abre; ``opened_in_time`` dice si se abrió antes de rendirse."""

    def __init__(self) -> None:
        self.reached = threading.Event()
        self.release = threading.Event()
        self.opened_in_time: list[bool] = []

    def hold[**P, T](self, function: Callable[P, T]) -> Callable[P, T]:
        def held(*args: P.args, **kwargs: P.kwargs) -> T:
            self.reached.set()
            self.opened_in_time.append(self.release.wait(PATIENCE))
            return function(*args, **kwargs)

        return held


@pytest.fixture
def project_id(user_client: TestClient, project_locations: dict[str, Location], db: Session) -> int:
    source = project_locations["source"]
    source.access = "rw"
    source.uploads_allowed = True
    db.add(AppSetting(key="uploads_enabled", value=True))
    db.commit()
    created = user_client.post("/api/v1/projects", json=project_payload(project_locations))
    assert created.status_code == 201, created.text
    return int(created.json()["id"])


def _health_answers_during(client: TestClient, gate: Gate, request: Callable[[], Any]) -> Any:
    """Lanza ``request``, pide la salud mientras está detenida y devuelve la respuesta de ``request``."""
    with ThreadPoolExecutor(1) as pool:
        slow = pool.submit(request)
        assert gate.reached.wait(10)
        health = client.get("/api/health")
        gate.release.set()
        response = slow.result(timeout=30)
    assert health.status_code == 200
    assert gate.opened_in_time and all(gate.opened_in_time), "la API no respondió mientras duraba la petición"
    return response


@pytest.mark.parametrize("stage", ["reserve", "write", "finish"])
def test_health_answers_during_a_slow_upload(
    user_client: TestClient, project_id: int, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    gate = Gate()
    if stage == "reserve":
        monkeypatch.setattr(service, "_reserve", gate.hold(service._reserve))
    elif stage == "finish":
        monkeypatch.setattr(service.audit, "record", gate.hold(service.audit.record))
    else:

        class SlowHash:
            def __init__(self) -> None:
                self._hash = hashlib.sha256()
                self.update = gate.hold(self._hash.update)
                self.hexdigest = self._hash.hexdigest

        monkeypatch.setattr(service, "hashlib", SimpleNamespace(sha256=SlowHash))  # solo en este módulo

    response = _health_answers_during(
        user_client,
        gate,
        lambda: user_client.put(
            f"/api/v1/projects/{project_id}/uploads/files",
            params={"batch_id": str(uuid.uuid4()), "name": "acta.pdf", "folder": "2024"},
            content=PDF,
            headers={"Content-Type": "application/octet-stream"},
        ),
    )

    assert response.status_code == 201, response.text


def test_health_answers_while_a_big_reference_is_read(
    user_client: TestClient, project_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = Gate()
    # El contenido no es un Excel: basta con que la comprobación (lectura, disco y base de datos) esté detenida.
    monkeypatch.setattr(quality, "upload_gold", gate.hold(quality.upload_gold))

    response = _health_answers_during(
        user_client,
        gate,
        lambda: user_client.put(
            f"/api/v1/projects/{project_id}/context/quality/gold",
            content=b"0" * (4 * 1024 * 1024),
            headers={"Content-Type": "application/octet-stream"},
        ),
    )

    assert response.status_code == 422 and response.json()["code"] == "gold_invalid"
