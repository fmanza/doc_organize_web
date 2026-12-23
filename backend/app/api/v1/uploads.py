"""``/api/v1/projects/{id}/uploads``: subida de documentos desde el navegador (web 3.17).

Un fichero por petición, con el cuerpo en bruto (``application/octet-stream``): se escribe por trozos en la cuarentena
sin cargarlo en memoria. Luego ``…/{batch_id}/check`` lanza la revisión (tipo, antivirus y publicación).
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Final

from fastapi import APIRouter, Query, Request, status
from pydantic import BaseModel, Field

from app.api.deps import Context, CurrentUser, DbSession, SettingsDep
from app.api.v1.runs import run_out
from app.api.v1.schemas import RunOut
from app.api.v1.schemas._common import _Out
from app.core.threads import run_blocking
from app.domain.projects import service as projects
from app.domain.uploads import service
from app.domain.uploads.errors import UploadLengthRequiredError

router = APIRouter(prefix="/projects/{project_id}/uploads", tags=["uploads"])

UPLOAD_PATH: Final = re.compile(r"/api/v1/projects/\d+/uploads/files")
#: Tope del cuerpo en el middleware: el máximo del ajuste ``upload_max_file_mb``.
UPLOAD_MAX_BODY: Final = 2048 * 1024 * 1024

_ERRORS: Final[dict[int | str, dict[str, object]]] = {
    401: {"description": "No autenticado"},
    403: {"description": "Rol insuficiente o subidas no disponibles (uploads_disabled)"},
    404: {"description": "Proyecto o subida no encontrados"},
}


class UploadOptionsOut(BaseModel):
    enabled: bool
    reason: str | None = Field(description="Por qué no se puede subir (uploads_disabled, location_not_allowed…)")
    folders: list[str]
    max_file_bytes: int
    max_files: int
    scan_after: bool = Field(description="Valor por omisión de «escanear después» (ajuste upload_scan_after)")
    remaining_bytes: int | None = Field(description="Lo que queda de la cuota de hoy; null sin límite")
    extensions: list[str] = Field(description="Extensiones admitidas (sin punto), para no enviar lo que se rechazaría")


class UploadOut(_Out):
    id: int
    batch_id: str
    folder: str
    original_name: str
    published_name: str | None
    size_bytes: int
    detected_type: str | None
    status: str
    reason: str | None
    scan_after: bool
    run_id: str | None
    user_id: int | None
    created_at: datetime
    checked_at: datetime | None


class UploadPage(BaseModel):
    items: list[UploadOut]
    total: int


@router.get("/options", response_model=UploadOptionsOut, summary="Opciones de subida", responses=_ERRORS)
def get_options(project_id: int, user: CurrentUser, db: DbSession, settings: SettingsDep) -> UploadOptionsOut:
    """Si el usuario puede subir a este proyecto, a qué carpetas y con qué límites."""
    access = projects.get_access(db, project_id, user)
    found = service.options(db, settings, access, user)
    return UploadOptionsOut(**found.__dict__)


@router.put(
    "/files",
    response_model=UploadOut,
    status_code=status.HTTP_201_CREATED,
    summary="Subir un fichero a la cuarentena",
    responses={
        **_ERRORS,
        411: {"description": "Falta Content-Length (upload_length_required)"},
        408: {"description": "El fichero dejó de llegar a medias (upload_timeout)"},
        413: {"description": "Pasa del tamaño por fichero o de la cuota (upload_too_large)"},
        422: {"description": "Nombre, tipo o carpeta no válidos (upload_rejected, con reason)"},
        429: {"description": "Demasiados ficheros en la subida o cuota del día agotada (upload_quota)"},
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def put_file(
    project_id: int,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    ctx: Context,
    batch_id: Annotated[uuid.UUID, Query(description="Identificador de la subida, generado por el cliente")],
    name: Annotated[str, Query(min_length=1, max_length=255)],
    folder: Annotated[str, Query(max_length=4096)] = "",
    subpath: Annotated[
        str, Query(max_length=1024, description="Subcarpeta dentro de la carpeta de subidas (a/b), web 3.18")
    ] = "",
    scan_after: bool | None = None,
) -> UploadOut:
    """Guarda el fichero en cuarentena (editor o superior). No llega a la carpeta hasta que lo revise
    ``…/{batch_id}/check``."""
    access = await run_blocking(projects.get_access, db, project_id, user, min_role="editor")
    declared = request.headers.get("content-length", "")
    if not declared.isdigit():
        raise UploadLengthRequiredError()
    upload = await service.receive(
        db,
        settings,
        access,
        request.stream(),
        batch_id=str(batch_id),
        folder=folder,
        name=name,
        size=int(declared),
        subpath=subpath,
        scan_after=scan_after,
        actor=user,
        ctx=ctx,
    )
    return UploadOut.model_validate(upload)


@router.post(
    "/{batch_id}/check",
    response_model=RunOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Revisar y publicar una subida",
    responses=_ERRORS,
)
def check_batch(project_id: int, batch_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Context) -> RunOut:
    """Encola la revisión (tipo, antivirus y publicación) de lo que el usuario dejó en cuarentena en esa subida."""
    access = projects.get_access(db, project_id, user, min_role="editor")
    run = service.start_check(db, access, str(batch_id), actor=user, ctx=ctx)
    return run_out(db, run, user, access.role)


@router.get("", response_model=UploadPage, summary="Subidas del proyecto", responses=_ERRORS)
def list_uploads(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UploadPage:
    """Últimas subidas del proyecto y su estado (cualquier miembro)."""
    projects.get_access(db, project_id, user)
    rows, total = service.list_uploads(db, project_id, limit=limit, offset=offset)
    return UploadPage(items=[UploadOut.model_validate(r) for r in rows], total=total)
