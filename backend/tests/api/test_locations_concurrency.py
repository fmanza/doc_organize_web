"""Dos peticiones que registran o renombran ubicaciones a la vez: la segunda recibe el aviso de siempre, nunca un 500."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import AuditEntry, Location
from app.domain.locations import service

NEW = {"name": "Expedientes", "path": "expedientes", "usage": "source", "access": "ro", "kind": "network"}


@pytest.fixture
def mnt(migrated: Settings) -> Path:
    root = migrated.locations_root
    (root / "expedientes" / "2024").mkdir(parents=True)
    (root / "otra").mkdir()
    return root


def _register_before(
    monkeypatch: pytest.MonkeyPatch, target: object, function: str, db: Session, mnt: Path, name: str, path: str
) -> None:
    """Otra petición registra ``name`` justo antes de ``function``: después de comprobar y antes de guardar."""
    original: Callable[..., object] = getattr(target, function)

    def raced(*args: object, **kwargs: object) -> object:
        with Session(db.get_bind()) as other:
            other.add(
                Location(
                    name=name, container_path=str((mnt / path).resolve()), kind="local", usage="source", access="ro"
                )
            )
            other.commit()
        return original(*args, **kwargs)

    monkeypatch.setattr(target, function, raced)


@pytest.mark.parametrize(
    ("name", "path", "status", "detail"),
    [
        ("Expedientes", "otra", 409, "Ya hay una ubicación con ese nombre."),
        ("EXPEDIENTES", "otra", 409, "Ya hay una ubicación con ese nombre."),
        ("Primera", "expedientes", 409, "Ya hay una ubicación con esa carpeta: «Primera»."),
        ("Primera", "expedientes/2024", 400, "La carpeta contiene la ubicación «Primera»."),
    ],
)
def test_registering_at_once_is_a_normal_conflict(
    admin_client: TestClient,
    db: Session,
    mnt: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    path: str,
    status: int,
    detail: str,
) -> None:
    _register_before(monkeypatch, service, "_apply_probe", db, mnt, name, path)

    response = admin_client.post("/api/v1/locations", json=NEW)

    assert (response.status_code, response.json()["detail"]) == (status, detail)
    assert db.scalars(select(Location.name)).all() == [name]
    created = select(func.count()).select_from(AuditEntry).where(AuditEntry.action == "location.create")
    assert db.scalar(created) == 0
    # La base de datos no se queda bloqueada para quien escriba después.
    monkeypatch.undo()
    free = {**NEW, "name": "Libre", "path": "otra" if path != "otra" else "expedientes"}
    assert admin_client.post("/api/v1/locations", json=free).status_code == 201


def test_renaming_at_once_is_a_normal_conflict(
    admin_client: TestClient, db: Session, mnt: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    location_id = admin_client.post("/api/v1/locations", json=NEW).json()["id"]
    _register_before(monkeypatch, service.audit, "record", db, mnt, "Archivo", "otra")

    response = admin_client.patch(f"/api/v1/locations/{location_id}", json={"name": "Archivo"})

    assert (response.status_code, response.json()["detail"]) == (409, "Ya hay una ubicación con ese nombre.")
    assert sorted(db.scalars(select(Location.name))) == ["Archivo", "Expedientes"]
