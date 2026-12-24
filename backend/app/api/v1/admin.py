"""``/api/v1/admin``: ajustes administrables (ADR-012), montajes, workers y refresco de capacidades (solo admin)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, status

from app.api.deps import Context, DbSession, InstanceAdmin, SettingsDep
from app.api.v1.fs import FS_ERRORS, listing
from app.api.v1.listing import FolderLimitQuery, OffsetQuery
from app.api.v1.schemas import (
    BackupStatusOut,
    FolderListing,
    SettingOut,
    SettingsPage,
    SettingsUpdate,
    WorkerList,
    WorkerOut,
    WorkerResources,
)
from app.core.config import get_settings
from app.domain import backups
from app.domain.locations import service as locations
from app.domain.runs import workers
from app.domain.settings import service as settings_service
from app.domain.settings.service import SettingView

router = APIRouter(prefix="/admin", tags=["admin"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"description": "No autenticado"},
    403: {"description": "Sin rol de administrador o token CSRF no válido"},
}


def _page(views: list[SettingView]) -> SettingsPage:
    return SettingsPage(
        items=[SettingOut(key=v.key, value=v.value, default=v.default, source=v.source, group=v.group) for v in views]
    )


@router.get("/settings", response_model=SettingsPage, summary="Ver ajustes administrables", responses=_ERRORS)
def list_settings(_: InstanceAdmin, db: DbSession) -> SettingsPage:
    """Ajustes con su valor efectivo, el de la variable ``DOW_*`` (o por defecto) y su origen."""
    return _page(settings_service.list_settings(db, get_settings()))


@router.patch(
    "/settings",
    response_model=SettingsPage,
    summary="Cambiar ajustes administrables",
    responses={**_ERRORS, 400: {"description": "Ajuste desconocido"}, 422: {"description": "Valor no válido"}},
)
def update_settings(body: SettingsUpdate, admin: InstanceAdmin, db: DbSession, ctx: Context) -> SettingsPage:
    """Aplica los cambios sin reiniciar; ``null`` devuelve el ajuste al valor de la variable o por defecto."""
    return _page(settings_service.update_settings(db, body.values, settings=get_settings(), actor=admin, ctx=ctx))


@router.get("/backup", response_model=BackupStatusOut, summary="Ver el estado de la copia periódica", responses=_ERRORS)
def backup_status(_: InstanceAdmin, db: DbSession, settings: SettingsDep) -> BackupStatusOut:
    """Cómo acabó el último intento de copia de seguridad periódica y qué copias se conservan."""
    return BackupStatusOut.model_validate(backups.status(db, settings))


@router.get(
    "/mounts",
    response_model=FolderListing,
    summary="Explorar la raíz de ubicaciones",
    responses={**FS_ERRORS, **_ERRORS},
)
def browse_mounts(
    _: InstanceAdmin,
    settings: SettingsDep,
    path: Annotated[str, Query(max_length=4096, description="Ruta relativa a DOW_LOCATIONS_ROOT")] = "",
    limit: FolderLimitQuery = 200,
    offset: OffsetQuery = 0,
) -> FolderListing:
    """Subcarpetas bajo ``DOW_LOCATIONS_ROOT`` para elegir la carpeta de una ubicación nueva."""
    return listing(locations.browse_mounts(path, settings=settings, limit=limit, offset=offset), None)


@router.post(
    "/capabilities/refresh",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Volver a comprobar las capacidades",
    responses=_ERRORS,
)
def refresh_capabilities(admin: InstanceAdmin, db: DbSession, ctx: Context) -> None:
    """Pide a los workers vivos que vuelvan a sondear sus capacidades (lo hacen en su siguiente latido)."""
    workers.request_refresh(db, actor=admin, ctx=ctx)


@router.get("/workers", response_model=WorkerList, summary="Ver workers", responses=_ERRORS)
def list_workers(_: InstanceAdmin, db: DbSession, settings: SettingsDep) -> WorkerList:
    """Workers registrados con sus colas, latido, si siguen vivos y cuántas ejecuciones tienen en marcha."""
    running = workers.running_by_worker(db)
    return WorkerList(
        items=[
            WorkerOut(
                id=w.id,
                queues=w.queues,
                version=w.version,
                doc_organize_version=w.doc_organize_version,
                started_at=w.started_at,
                heartbeat_at=w.heartbeat_at,
                alive=workers.is_alive(w, settings),
                capabilities_at=w.capabilities_at,
                gpu_ready=bool(w.capabilities.get("gpu_ready")) if w.capabilities else None,
                resources=WorkerResources.model_validate(w.resources) if w.resources else None,
                running=running.get(w.id, 0),
            )
            for w in workers.list_workers(db)
        ]
    )
