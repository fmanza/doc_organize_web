"""Ubicaciones, explorador, montajes, ajustes administrables, capacidades y salud (Fase 2)."""

from __future__ import annotations

import shutil
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.backup import periodic_backup
from app.db.models import AuditEntry, Location, PeriodicTask, Project, Tenant, User, Worker, utcnow
from app.domain.backups import BACKUP_TASK
from app.domain.locations.errors import LocationUnavailableError
from app.domain.locations.paths import MAX_CALLS_PER_ROOT, run_with_timeout
from tests.conftest import USER_PASSWORD, do_login, project_payload

LOCATION = {"name": "Expedientes", "path": "expedientes", "usage": "source", "access": "ro", "kind": "network"}


@pytest.fixture
def mnt(migrated: Settings) -> Path:
    """``DOW_LOCATIONS_ROOT`` con ``expedientes/{2024/enero, 2025}`` y ``salidas``."""
    root = migrated.locations_root
    (root / "expedientes" / "2024" / "enero").mkdir(parents=True)
    (root / "expedientes" / "2025").mkdir()
    (root / "expedientes" / "nota.txt").write_text("x", encoding="utf-8")
    (root / "salidas").mkdir()
    return root


@pytest.fixture
def location(admin_client: TestClient, mnt: Path) -> dict[str, object]:
    response = admin_client.post("/api/v1/locations", json=LOCATION)
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body


def _as_user(admin_client: TestClient, user: User) -> TestClient:
    other = TestClient(admin_client.app, base_url="https://testserver")
    do_login(other, user.username, USER_PASSWORD)
    return other


# --- ubicaciones ------------------------------------------------------------------------------------------------


def test_admin_registers_location_and_it_is_probed(location: dict[str, object], mnt: Path) -> None:
    assert location["name"] == "Expedientes"
    assert location["container_path"] == str((mnt / "expedientes").resolve())
    assert location["status"] == "ok"
    assert location["writable"] is None  # ro: no se prueba la escritura


def test_user_sees_locations_without_container_path(
    admin_client: TestClient, location: dict[str, object], user: User
) -> None:
    other = _as_user(admin_client, user)

    listed = other.get("/api/v1/locations").json()
    detail = other.get(f"/api/v1/locations/{location['id']}").json()

    assert listed["total"] == 1
    assert "container_path" not in listed["items"][0]
    assert "container_path" not in detail
    assert detail["status"] == "ok"


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/api/v1/locations"), ("PATCH", "/api/v1/locations/1"), ("DELETE", "/api/v1/locations/1"),
     ("POST", "/api/v1/locations/1/probe"), ("GET", "/api/v1/admin/mounts"), ("GET", "/api/v1/admin/settings"),
     ("PATCH", "/api/v1/admin/settings"), ("POST", "/api/v1/admin/capabilities/refresh"),
     ("GET", "/api/v1/admin/backup")],
)  # fmt: skip
def test_admin_only_endpoints_forbidden_for_users(user_client: TestClient, method: str, path: str) -> None:
    response = user_client.request(method, path, json={})

    assert response.status_code == 403


@pytest.mark.parametrize(
    "path",
    ["/api/v1/locations", "/api/v1/locations/1", "/api/v1/fs/browse?location_id=1", "/api/v1/instance/capabilities"],
)
def test_location_endpoints_require_session(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 401


@pytest.mark.parametrize(
    ("body", "status", "fragment"),
    [
        ({**LOCATION, "name": "Otra", "path": "../fuera"}, 400, "«..»"),
        ({**LOCATION, "name": "Otra", "path": "/etc"}, 400, "relativa"),
        ({**LOCATION, "name": "Otra", "path": "no-existe"}, 400, "no existe"),
        ({**LOCATION, "name": "Otra", "path": ""}, 400, "subcarpeta"),
        ({**LOCATION, "name": "Otra", "path": "expedientes/2024"}, 400, "dentro de la ubicación «Expedientes»"),
        ({**LOCATION, "name": "Otra"}, 409, "carpeta: «Expedientes»"),
        ({**LOCATION, "path": "salidas"}, 409, "nombre"),
        ({**LOCATION, "name": "expedientes", "path": "salidas"}, 409, "nombre"),
    ],
)
def test_create_location_rejects_invalid_or_duplicate(
    admin_client: TestClient, location: dict[str, object], body: dict[str, str], status: int, fragment: str
) -> None:
    response = admin_client.post("/api/v1/locations", json=body)

    assert response.status_code == status
    assert fragment in response.json()["detail"]


def _register(admin_client: TestClient, name: str, path: str, usage: str = "source") -> None:
    access = "ro" if usage == "source" else "rw"
    response = admin_client.post(
        "/api/v1/locations", json={**LOCATION, "name": name, "path": path, "usage": usage, "access": access}
    )
    assert response.status_code == 201, response.text


def _foreign_location(db: Session, tenant: Tenant, name: str, folder: Path, usage: str = "source") -> None:
    """Ubicación de otro tenant, insertada directamente (``POST /locations`` la crea en el tenant del admin)."""
    db.add(
        Location(
            tenant_id=tenant.id,
            name=name,
            container_path=str(folder.resolve()),
            kind="local",
            usage=usage,
            access="ro",
        )
    )
    db.commit()


def _overlap_detail(admin_client: TestClient, mnt: Path, path: str, usage: str = "source") -> tuple[int, str]:
    access = "ro" if usage == "source" else "rw"
    response = admin_client.post(
        "/api/v1/locations", json={**LOCATION, "name": "Nueva", "path": path, "usage": usage, "access": access}
    )
    detail: str = response.json()["detail"]
    assert str(mnt) not in detail  # nunca la ruta del contenedor
    return response.status_code, detail


def test_destination_inside_destination_suggests_using_it(admin_client: TestClient, mnt: Path) -> None:
    # Caso real de MEJORAS: registrar una subcarpeta de una ubicación de destino como otro destino.
    (mnt / "salidas" / "calidad" / "calidad").mkdir(parents=True)
    _register(admin_client, "Salida Calidad-1", "salidas", usage="destination")

    status, detail = _overlap_detail(admin_client, mnt, "salidas/calidad/calidad", usage="destination")

    assert status == 400
    assert detail == (
        "La carpeta está dentro de la ubicación «Salida Calidad-1». Para escribir ahí, usa «Salida Calidad-1» como"
        " destino del proyecto con la carpeta de salidas «calidad/calidad»."
    )


def test_source_inside_destination_has_no_suggestion(admin_client: TestClient, mnt: Path) -> None:
    (mnt / "salidas" / "calidad").mkdir()
    _register(admin_client, "Salidas", "salidas", usage="both")

    status, detail = _overlap_detail(admin_client, mnt, "salidas/calidad", usage="source")

    assert status == 400
    assert detail == "La carpeta está dentro de la ubicación «Salidas»."


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["Enero"], "La carpeta contiene la ubicación «Enero»."),
        (["b", "A"], "La carpeta contiene las ubicaciones «A» y «b»."),
        (["E", "D", "C", "B", "A"], "La carpeta contiene las ubicaciones «A», «B», «C» y 2 más."),
    ],
)
def test_folder_containing_locations_names_them(
    admin_client: TestClient, mnt: Path, names: list[str], expected: str
) -> None:
    for name in names:
        (mnt / "expedientes" / f"sub-{name}").mkdir()
        _register(admin_client, name, f"expedientes/sub-{name}")

    status, detail = _overlap_detail(admin_client, mnt, "expedientes")

    assert status == 400
    assert detail == expected


def test_overlap_with_another_tenant_hides_its_name(
    admin_client: TestClient, mnt: Path, db: Session, make_tenant: Callable[..., Tenant]
) -> None:
    other = make_tenant("obras", "Obras")
    _foreign_location(db, other, "Secreta", mnt / "expedientes" / "2024", usage="destination")

    inside = _overlap_detail(admin_client, mnt, "expedientes/2024/enero", usage="destination")
    same = _overlap_detail(admin_client, mnt, "expedientes/2024")
    contains = _overlap_detail(admin_client, mnt, "expedientes")

    assert inside == (400, "La carpeta está dentro de una ubicación de otro tenant.")
    assert same == (409, "La carpeta ya está registrada en otro tenant.")
    assert contains == (400, "La carpeta contiene una ubicación de otro tenant.")
    assert all("Secreta" not in detail for _, detail in (inside, same, contains))


def test_folder_containing_own_and_foreign_locations(
    admin_client: TestClient, mnt: Path, db: Session, make_tenant: Callable[..., Tenant]
) -> None:
    other = make_tenant("obras", "Obras")
    _foreign_location(db, other, "Secreta", mnt / "expedientes" / "2024")
    _foreign_location(db, other, "Oculta", mnt / "expedientes" / "2025")
    (mnt / "expedientes" / "propia").mkdir()
    _register(admin_client, "Propia", "expedientes/propia")

    status, detail = _overlap_detail(admin_client, mnt, "expedientes")

    assert status == 400
    assert detail == "La carpeta contiene las ubicaciones «Propia» y 2 de otros tenants."


def test_location_cannot_contain_data_volume(admin_client: TestClient, migrated: Settings, mnt: Path) -> None:
    # Los volúmenes de la app no pueden quedar dentro de una ubicación (aquí, ``data`` bajo ``/mnt``).
    (mnt / "todo").mkdir()
    settings_with_data_inside = migrated.model_copy(update={"data_dir": mnt / "todo" / "data"})
    from app.api.deps import get_effective_settings

    admin_client.app.dependency_overrides[get_effective_settings] = lambda: settings_with_data_inside  # type: ignore[attr-defined]
    try:
        response = admin_client.post("/api/v1/locations", json={**LOCATION, "path": "todo"})
    finally:
        admin_client.app.dependency_overrides.clear()  # type: ignore[attr-defined]

    assert response.status_code == 400
    assert "volúmenes" in response.json()["detail"]


def test_update_location_keeps_container_path(admin_client: TestClient, location: dict[str, object]) -> None:
    changed = admin_client.patch(
        f"/api/v1/locations/{location['id']}", json={"name": "Expedientes NAS", "access": "rw"}
    )
    forbidden = admin_client.patch(f"/api/v1/locations/{location['id']}", json={"container_path": "/etc"})

    assert changed.status_code == 200
    assert changed.json()["name"] == "Expedientes NAS"
    assert changed.json()["writable"] is True  # al pasar a rw se vuelve a sondear con escritura
    assert changed.json()["container_path"] == location["container_path"]
    assert forbidden.status_code == 422


def test_delete_location_keeps_folder(
    admin_client: TestClient, location: dict[str, object], mnt: Path, db: Session
) -> None:
    response = admin_client.delete(f"/api/v1/locations/{location['id']}")

    assert response.status_code == 204
    assert admin_client.get(f"/api/v1/locations/{location['id']}").status_code == 404
    assert (mnt / "expedientes" / "2024").is_dir()
    actions = db.scalars(select(AuditEntry.action).where(AuditEntry.action.startswith("location."))).all()
    assert actions == ["location.create", "location.delete"]


def _project_on(admin_client: TestClient, locations: dict[str, Location], name: str) -> int:
    response = admin_client.post("/api/v1/projects", json=project_payload(locations, name))
    assert response.status_code == 201, response.text
    project_id: int = response.json()["id"]
    return project_id


def test_delete_location_used_by_active_project_names_it(
    admin_client: TestClient, project_locations: dict[str, Location]
) -> None:
    """2.1.1: antes salía «La ubicación ya existe» (el título de ``LocationConflictError``) al borrar."""
    _project_on(admin_client, project_locations, "Proyecto A")
    source_id = project_locations["source"].id

    usage = admin_client.get(f"/api/v1/locations/{source_id}/usage")
    response = admin_client.delete(f"/api/v1/locations/{source_id}")

    assert usage.status_code == 200
    assert [p["name"] for p in usage.json()["active_projects"]] == ["Proyecto A"]
    assert usage.json()["can_delete"] is False
    assert response.status_code == 409
    problem = response.json()
    assert (problem["title"], problem["code"]) == ("La ubicación está en uso", "location_in_use")
    assert "«Proyecto A»" in problem["detail"]
    assert "ya existe" not in problem["title"]


def test_location_used_only_by_deleted_projects_can_be_deleted_or_moved(
    admin_client: TestClient,
    project_locations: dict[str, Location],
    db: Session,
    make_tenant: Callable[..., Tenant],
) -> None:
    """2.3.1 (opción (a) de C1): un proyecto borrado ya no la retiene (``project_delete`` suelta sus ubicaciones)."""
    project_id = _project_on(admin_client, project_locations, "Proyecto B")
    project = db.get(Project, project_id)
    assert project is not None
    project.status = "deleted"
    project.source_location_id = None  # type: ignore[assignment]  # lo que deja project_delete (test_worker)
    project.destination_location_id = None  # type: ignore[assignment]
    db.commit()
    source_id, destination_id = project_locations["source"].id, project_locations["destination"].id

    usage = admin_client.get(f"/api/v1/locations/{source_id}/usage")
    moved = admin_client.patch(f"/api/v1/locations/{destination_id}", json={"tenant_id": make_tenant("obras").id})
    deleted = admin_client.delete(f"/api/v1/locations/{source_id}")

    assert usage.json() == {"active_projects": [], "can_delete": True}
    assert moved.status_code == 200, moved.text
    assert deleted.status_code == 204


def test_active_project_cannot_lose_its_locations(
    admin_client: TestClient, project_locations: dict[str, Location], db: Session
) -> None:
    """CHECK ``ck_projects_locations``: solo un proyecto borrado puede quedarse sin ubicaciones."""
    project = db.get(Project, _project_on(admin_client, project_locations, "Proyecto C"))
    assert project is not None
    project.source_location_id = None  # type: ignore[assignment]
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_location_usage_without_projects_allows_delete(admin_client: TestClient, location: dict[str, object]) -> None:
    usage = admin_client.get(f"/api/v1/locations/{location['id']}/usage")

    assert usage.json() == {"active_projects": [], "can_delete": True}


def test_location_usage_is_admin_only(admin_client: TestClient, location: dict[str, object], user: User) -> None:
    other = _as_user(admin_client, user)

    assert other.get(f"/api/v1/locations/{location['id']}/usage").status_code == 403


def test_location_usage_of_other_tenant_is_not_found(
    admin_client: TestClient, mnt: Path, db: Session, make_tenant: Callable[..., Tenant]
) -> None:
    _foreign_location(db, make_tenant("obras", "Obras"), "Ajena", mnt / "salidas")
    foreign = db.scalar(select(Location).where(Location.name == "Ajena"))
    assert foreign is not None

    assert admin_client.get(f"/api/v1/locations/{foreign.id}/usage").status_code == 404


def test_probe_marks_removed_folder_unavailable(
    admin_client: TestClient, location: dict[str, object], mnt: Path
) -> None:
    shutil.rmtree(mnt / "expedientes")

    response = admin_client.post(f"/api/v1/locations/{location['id']}/probe")

    assert response.status_code == 200
    assert (response.json()["status"], response.json()["status_reasons"]) == ("unavailable", ["missing"])


# --- explorador -------------------------------------------------------------------------------------------------


def test_browse_lists_subfolders_paginated(admin_client: TestClient, location: dict[str, object], user: User) -> None:
    other = _as_user(admin_client, user)
    root = other.get("/api/v1/fs/browse", params={"location_id": location["id"]}).json()
    page = other.get("/api/v1/fs/browse", params={"location_id": location["id"], "limit": 1, "offset": 1}).json()
    nested = other.get("/api/v1/fs/browse", params={"location_id": location["id"], "path": "2024"}).json()

    assert [(i["name"], i["path"]) for i in root["items"]] == [("2024", "2024"), ("2025", "2025")]
    assert (root["path"], root["parent"], root["total"]) == ("", None, 2)
    assert [i["name"] for i in page["items"]] == ["2025"]
    assert nested["items"] == [{"name": "enero", "path": "2024/enero"}]
    assert nested["parent"] == ""


def test_hung_location_only_affects_itself(admin_client: TestClient, location: dict[str, object], mnt: Path) -> None:
    """Con una ubicación de red colgada, esa da 503 y las demás se siguen explorando (web 3.18.8)."""
    body = {"name": "Salidas", "path": "salidas", "usage": "destination", "access": "rw", "kind": "network"}
    other = admin_client.post("/api/v1/locations", json=body).json()
    hang = threading.Event()
    try:
        for _ in range(MAX_CALLS_PER_ROOT):
            with pytest.raises(LocationUnavailableError):
                run_with_timeout(hang.wait, 0.05, root=Path(str(location["container_path"])))

        hung = admin_client.get("/api/v1/fs/browse", params={"location_id": location["id"]})
        healthy = admin_client.get("/api/v1/fs/browse", params={"location_id": other["id"]})
    finally:
        hang.set()

    assert (hung.status_code, healthy.status_code) == (503, 200)


def test_browse_escape_and_missing_give_same_404(
    admin_client: TestClient, location: dict[str, object], mnt: Path
) -> None:
    try:
        (mnt / "expedientes" / "salida").symlink_to(mnt / "salidas", target_is_directory=True)
    except OSError:
        pytest.skip("Sin permiso para crear enlaces simbólicos")
    params = {"location_id": location["id"]}

    escaped = admin_client.get("/api/v1/fs/browse", params={**params, "path": "salida"})
    missing = admin_client.get("/api/v1/fs/browse", params={**params, "path": "no-existe"})

    assert escaped.status_code == missing.status_code == 404
    # Mismo cuerpo salvo el ``request_id``: no se distingue «fuera de la ubicación» de «no existe».
    strip = lambda body: {k: v for k, v in body.items() if k != "request_id"}  # noqa: E731
    assert (
        strip(escaped.json())
        == strip(missing.json())
        == {
            "type": "about:blank",
            "title": "Carpeta no encontrada",
            "status": 404,
        }
    )


@pytest.mark.parametrize("path", ["/etc", "..", "../salidas", "C:\\Windows", "\\\\nas\\share", "a\\b"])
def test_browse_rejects_paths_outside_syntax(admin_client: TestClient, location: dict[str, object], path: str) -> None:
    response = admin_client.get("/api/v1/fs/browse", params={"location_id": location["id"], "path": path})

    assert response.status_code == 400
    assert "/" not in response.json().get("detail", "").replace("«/»", "")  # sin rutas del contenedor


def test_browse_unknown_location_is_404(admin_client: TestClient, mnt: Path) -> None:
    assert admin_client.get("/api/v1/fs/browse", params={"location_id": 99}).status_code == 404


def test_browse_unavailable_location_is_503_without_container_path(
    admin_client: TestClient, location: dict[str, object], mnt: Path
) -> None:
    shutil.rmtree(mnt / "expedientes")
    admin_client.post(f"/api/v1/locations/{location['id']}/probe")

    response = admin_client.get("/api/v1/fs/browse", params={"location_id": location["id"]})

    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    assert str(mnt) not in response.text


def test_mounts_lists_locations_root(admin_client: TestClient, mnt: Path) -> None:
    body = admin_client.get("/api/v1/admin/mounts").json()
    escape = admin_client.get("/api/v1/admin/mounts", params={"path": ".."})

    assert [i["name"] for i in body["items"]] == ["expedientes", "salidas"]
    assert body["location_id"] is None
    assert escape.status_code == 400


# --- ajustes ----------------------------------------------------------------------------------------------------


def test_backup_status_follows_the_setting(admin_client: TestClient, db: Session, migrated: Settings) -> None:
    empty = {"last_attempt_at": None, "last_copy_at": None, "last_copy_bytes": None, "copies": 0}
    assert admin_client.get("/api/v1/admin/backup").json() == {"enabled": False, "state": "never", **empty}

    admin_client.patch("/api/v1/admin/settings", json={"values": {"backup_interval_hours": 24}})
    db.add(PeriodicTask(name=BACKUP_TASK, last_run_at=utcnow()))
    db.commit()
    periodic_backup(migrated, keep=2)

    body = admin_client.get("/api/v1/admin/backup").json()
    assert (body["enabled"], body["state"], body["copies"]) == (True, "ok", 1)
    assert body["last_copy_bytes"] > 0 and body["last_copy_at"].endswith("Z")
    assert str(migrated.data_dir) not in str(body)


def test_settings_api_shows_source_and_applies_without_restart(
    admin_client: TestClient, user: User, db: Session
) -> None:
    initial = {i["key"]: i for i in admin_client.get("/api/v1/admin/settings").json()["items"]}
    updated = admin_client.patch("/api/v1/admin/settings", json={"values": {"login_max_attempts": 1}})
    other = TestClient(admin_client.app, base_url="https://testserver")
    csrf = other.get("/api/v1/auth/csrf").json()["csrf_token"]
    other.post("/api/v1/auth/login", json={"username": "ana", "password": "mal"}, headers={"X-CSRF-Token": csrf})
    locked = admin_client.get(f"/api/v1/users/{user.id}").json()

    assert initial["login_max_attempts"] == {
        "key": "login_max_attempts",
        "value": 5,
        "default": 5,
        "source": "default",
        "group": "security",
    }
    assert {i["key"]: i["source"] for i in updated.json()["items"]}["login_max_attempts"] == "db"
    assert locked["locked_until"] is not None  # un solo fallo ya bloquea: el ajuste vale sin reiniciar
    entry = db.scalars(select(AuditEntry).where(AuditEntry.action == "settings.update")).one()
    assert entry.details == {"changes": {"login_max_attempts": [5, 1]}}


@pytest.mark.parametrize(
    ("values", "status"), [({"password_min_length": 3}, 422), ({"app_secret_key": 1}, 400), ({"x": None}, 400)]
)
def test_settings_api_rejects_invalid(admin_client: TestClient, values: dict[str, object], status: int) -> None:
    assert admin_client.patch("/api/v1/admin/settings", json={"values": values}).status_code == status


def test_settings_api_null_restores_default(admin_client: TestClient) -> None:
    admin_client.patch("/api/v1/admin/settings", json={"values": {"password_min_length": 20}})

    body = admin_client.patch("/api/v1/admin/settings", json={"values": {"password_min_length": None}}).json()

    assert {i["key"]: (i["value"], i["source"]) for i in body["items"]}["password_min_length"] == (12, "default")


# --- capacidades y salud ----------------------------------------------------------------------------------------


@pytest.fixture
def published_capabilities(db: Session) -> None:
    """Un worker vivo que ya publicó sus capacidades (las calcula el worker desde la Fase 3)."""
    db.add(
        Worker(
            id="worker:1",
            queues=["cpu"],
            version="test",
            heartbeat_at=datetime.now(UTC),
            capabilities_at=datetime(2026, 10, 31, tzinfo=UTC),
            capabilities={
                "gpu_support_installed": True,
                "gpu_active": False,
                "asr_installed": False,
                "ffmpeg_installed": True,
                "av_ready": False,
                "libreoffice_installed": False,
            },
        )
    )
    db.commit()


def test_capabilities_for_any_session(user_client: TestClient, published_capabilities: None) -> None:
    body = user_client.get("/api/v1/instance/capabilities").json()

    assert body["status"] == "ok"
    assert body["queues"] == ["cpu"]
    assert body["capabilities"]["gpu_active"] is False
    assert body["capabilities"]["ffmpeg_installed"] is True
    assert body["doc_organize_version"] == version("doc_organize")


def test_capabilities_add_up_the_live_workers(user_client: TestClient, db: Session) -> None:
    """1.0.1: con un worker de cpu y otro de gpu, la ficha dice «Sí» a la GPU y en qué cola (antes, solo el de cpu)."""
    base = {
        "gpu_support_installed": True,
        "gpu_active": False,
        "asr_installed": True,
        "ffmpeg_installed": True,
        "av_ready": True,
        "libreoffice_installed": True,
        "models_ready": True,
        "picture_description_ready": False,
        "gpu_ready": False,
    }
    now = datetime.now(UTC)
    db.add_all(
        [
            Worker(
                id="worker:cpu",
                queues=["cpu"],
                version="test",
                heartbeat_at=now,
                capabilities_at=datetime(2026, 11, 6, 1, tzinfo=UTC),
                capabilities=base,
            ),
            Worker(
                id="worker:gpu",
                queues=["gpu"],
                version="test",
                heartbeat_at=now,
                capabilities_at=datetime(2026, 11, 6, 2, tzinfo=UTC),
                capabilities=base | {"gpu_active": True, "gpu_ready": True, "libreoffice_installed": False},
            ),
            Worker(
                id="worker:viejo",
                queues=["gpu"],
                version="test",
                heartbeat_at=datetime(2026, 1, 1, tzinfo=UTC),
                capabilities=base | {"picture_description_ready": True},
            ),
        ]
    )
    db.commit()

    body = user_client.get("/api/v1/instance/capabilities").json()

    assert body["status"] == "ok"
    assert body["queues"] == ["cpu", "gpu"]
    caps = body["capabilities"]
    assert (caps["gpu_ready"], caps["gpu_active"], caps["libreoffice_installed"]) == (True, True, True)
    assert caps["picture_description_ready"] is False  # el worker caído no cuenta
    assert body["capability_queues"]["gpu_ready"] == ["gpu"]
    assert body["capability_queues"]["libreoffice_installed"] == ["cpu"]
    assert body["capability_queues"]["av_ready"] == ["cpu", "gpu"]
    assert "picture_description_ready" not in body["capability_queues"]
    assert body["checked_at"].startswith("2026-11-06T01:00")  # la comprobación más antigua
    assert body["scan_options"]["use_gpu"] is True


def test_health_reports_worst_location_status(admin_client: TestClient, location: dict[str, object], mnt: Path) -> None:
    assert admin_client.get("/api/health").json()["locations"] == "ok"

    shutil.rmtree(mnt / "expedientes")
    admin_client.post(f"/api/v1/locations/{location['id']}/probe")

    body = admin_client.get("/api/health").json()
    assert (body["status"], body["locations"]) == ("ok", "unavailable")


def test_health_without_locations(client: TestClient) -> None:
    assert client.get("/api/health").json()["locations"] == "none"


def test_uploads_can_be_allowed_when_creating(admin_client: TestClient, mnt: Path) -> None:
    """3.17.1: «Admite subidas» también en el alta, con la misma regla que al editar (origen de lectura y escritura)."""
    refused = admin_client.post("/api/v1/locations", json={**LOCATION, "uploads_allowed": True})
    assert refused.status_code == 422 and refused.json()["code"] == "invalid_upload_location"
    refused = admin_client.post(
        "/api/v1/locations",
        json={"name": "Salidas", "path": "salidas", "usage": "destination", "access": "rw", "uploads_allowed": True},
    )
    assert refused.status_code == 422
    created = admin_client.post("/api/v1/locations", json={**LOCATION, "access": "rw", "uploads_allowed": True})
    assert created.status_code == 201, created.text
    assert created.json()["uploads_allowed"] is True
    assert (
        admin_client.post("/api/v1/locations", json={**LOCATION, "name": "Otra", "path": "salidas"}).json()[
            "uploads_allowed"
        ]
        is False
    )
