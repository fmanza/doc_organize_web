"""Recibir, revisar y publicar ficheros subidos.

1. :func:`receive` escribe el cuerpo de la petición **por trozos** en la cuarentena (``/data/uploads/<subida>/<id>``),
   nunca en la ubicación ni entero en memoria, cortando en cuanto pasa del límite.
2. :func:`start_check` crea el run ``upload_check`` de la subida, que llama a :func:`check_one` por fichero: tipo por
   contenido, antivirus (*fail-closed*: sin respuesta, el fichero sigue en cuarentena) y :func:`publish`.
3. :func:`publish` copia a un temporal ``.part`` en la carpeta de subidas y lo renombra al nombre final, que nunca
   pisa uno existente.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Final

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Project, Run, Upload, User, utcnow
from app.domain.identity import audit
from app.domain.identity.audit import AuditAction, RequestContext
from app.domain.locations.paths import resolve_within
from app.domain.projects.service import ProjectAccess
from app.domain.runs import events
from app.domain.uploads import files
from app.domain.uploads.errors import (
    UploadBatchNotFoundError,
    UploadQuotaError,
    UploadRejectedError,
    UploadsDisabledError,
    UploadTooLargeError,
)
from app.integrations.clamav import Scanner

logger = logging.getLogger(__name__)

MB: Final = 1024 * 1024
DAY: Final = timedelta(hours=24)
OPERATION: Final = "upload_check"


@dataclass(frozen=True)
class UploadOptions:
    """Lo que puede subir el usuario a este proyecto ahora."""

    enabled: bool
    reason: str | None
    folders: list[str]
    max_file_bytes: int
    max_files: int
    scan_after: bool
    remaining_bytes: int | None


def quarantine_dir(settings: Settings) -> Path:
    return settings.data_dir / "uploads"


def quarantine_path(settings: Settings, upload: Upload) -> Path:
    return quarantine_dir(settings) / upload.batch_id / str(upload.id)


def _unavailable_reason(settings: Settings, project: Project) -> str | None:
    location = project.source_location
    if not settings.uploads_enabled:
        return "uploads_disabled"
    if not location.uploads_allowed or location.access != "rw":
        return "location_not_allowed"
    if location.status == "unavailable":
        return "location_unavailable"
    return None


def _received_since(db: Session, *where: ColumnElement[bool]) -> int:
    query = select(func.coalesce(func.sum(Upload.size_bytes), 0)).where(Upload.created_at >= utcnow() - DAY, *where)
    return int(db.scalar(query) or 0)


def _remaining(db: Session, settings: Settings, project_id: int, user_id: int) -> int | None:
    """Bytes que quedan hoy (lo más estricto entre la cuota del usuario y la del proyecto); ``None`` sin límite."""
    left: list[int] = []
    if settings.upload_user_daily_mb:
        left.append(settings.upload_user_daily_mb * MB - _received_since(db, Upload.user_id == user_id))
    if settings.upload_project_daily_mb:
        left.append(settings.upload_project_daily_mb * MB - _received_since(db, Upload.project_id == project_id))
    return max(min(left), 0) if left else None


def options(db: Session, settings: Settings, access: ProjectAccess, user: User) -> UploadOptions:
    """Si se puede subir al proyecto, a qué carpetas y con qué límites."""
    reason = _unavailable_reason(settings, access.project)
    if reason is None and access.role == "viewer":
        reason = "forbidden"
    return UploadOptions(
        enabled=reason is None,
        reason=reason,
        folders=list(access.project.source_subpaths),
        max_file_bytes=settings.upload_max_file_mb * MB,
        max_files=settings.upload_max_files,
        scan_after=settings.upload_scan_after,
        remaining_bytes=_remaining(db, settings, access.project.id, user.id),
    )


# Un fichero a la vez por usuario: la cuota se calcula antes de recibir y, en paralelo, cada petición vería la misma
# cuota libre. La web es un único proceso (uvicorn sin --workers), así que basta un candado en memoria.
_RECEIVING: set[int] = set()


async def receive(
    db: Session,
    settings: Settings,
    access: ProjectAccess,
    chunks: AsyncIterator[bytes],
    *,
    batch_id: str,
    folder: str,
    name: str,
    scan_after: bool | None,
    actor: User,
    ctx: RequestContext,
) -> Upload:
    """Guarda en cuarentena un fichero de la subida ``batch_id`` (editor o superior: lo comprueba la API).

    Raises:
        UploadsDisabledError: Subidas desactivadas o ubicación sin subidas.
        UploadRejectedError: Nombre no válido, extensión no aceptada o carpeta que no es del proyecto.
        UploadQuotaError: Demasiados ficheros en la subida o cuota del día agotada.
        UploadTooLargeError: Pasa del tamaño por fichero o de lo que queda de la cuota.
    """
    if actor.id in _RECEIVING:
        raise UploadQuotaError("Ya hay un fichero subiéndose: se envían de uno en uno.")
    _RECEIVING.add(actor.id)
    try:
        return await _receive(
            db,
            settings,
            access,
            chunks,
            batch_id=batch_id,
            folder=folder,
            name=name,
            scan_after=scan_after,
            actor=actor,
            ctx=ctx,
        )
    finally:
        _RECEIVING.discard(actor.id)


async def _receive(
    db: Session,
    settings: Settings,
    access: ProjectAccess,
    chunks: AsyncIterator[bytes],
    *,
    batch_id: str,
    folder: str,
    name: str,
    scan_after: bool | None,
    actor: User,
    ctx: RequestContext,
) -> Upload:
    project = access.project
    reason = _unavailable_reason(settings, project)
    if reason is not None:
        raise UploadsDisabledError()
    if folder not in project.source_subpaths:
        raise UploadRejectedError("folder_not_saved", "La carpeta no es de origen del proyecto.")
    try:
        safe = files.safe_name(name)
    except files.RejectedFile as exc:
        raise UploadRejectedError(exc.code) from None
    in_batch = db.scalar(
        select(func.count()).select_from(Upload).where(Upload.batch_id == batch_id, Upload.user_id == actor.id)
    )
    if (in_batch or 0) >= settings.upload_max_files:
        raise UploadQuotaError(f"Una subida admite como mucho {settings.upload_max_files} ficheros.")
    remaining = _remaining(db, settings, project.id, actor.id)
    if remaining == 0:
        raise UploadQuotaError("Se ha llegado al límite de subida de hoy.")
    limit = settings.upload_max_file_mb * MB if remaining is None else min(settings.upload_max_file_mb * MB, remaining)
    upload = Upload(
        batch_id=batch_id,
        project_id=project.id,
        user_id=actor.id,
        folder=folder,
        original_name=safe,
        size_bytes=0,
        sha256="",
        scan_after=settings.upload_scan_after if scan_after is None else scan_after,
    )
    db.add(upload)
    db.flush()
    path = quarantine_path(settings, upload)
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("xb") as handle:
            async for chunk in chunks:
                size += len(chunk)
                if size > limit:
                    raise UploadTooLargeError(f"El fichero pasa de {limit // MB} MB.")
                digest.update(chunk)
                handle.write(chunk)
    except BaseException:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    if size == 0:
        db.rollback()
        path.unlink(missing_ok=True)
        raise UploadRejectedError("empty")
    upload.size_bytes = size
    upload.sha256 = digest.hexdigest()
    audit.record(
        db,
        action=AuditAction.PROJECT_UPLOAD,
        ctx=ctx,
        actor_id=actor.id,
        target_type="project",
        target_id=project.id,
        details={"batch_id": batch_id, "upload_id": upload.id, "size_bytes": size, "sha256": upload.sha256},
    )
    db.commit()
    return upload


def start_check(db: Session, access: ProjectAccess, batch_id: str, *, actor: User, ctx: RequestContext) -> Run:
    """Encola la revisión de lo que ``actor`` dejó en cuarentena en la subida ``batch_id``.

    Raises:
        UploadBatchNotFoundError: No hay ficheros en cuarentena de esa subida de ``actor`` en el proyecto.
    """
    pending = list(
        db.scalars(
            select(Upload).where(
                Upload.batch_id == batch_id,
                Upload.project_id == access.project.id,
                Upload.user_id == actor.id,
                Upload.status == "quarantined",
            )
        )
    )
    if not pending:
        raise UploadBatchNotFoundError()
    run = Run(
        id=str(uuid.uuid4()),
        project_id=access.project.id,
        operation=OPERATION,
        queue="cpu",
        is_write=False,
        params={"operation": OPERATION, "batch_id": batch_id},
        created_by=actor.id,
    )
    db.add(run)
    db.flush()
    for upload in pending:
        upload.run_id = run.id
    audit.record(
        db,
        action=AuditAction.RUN_ENQUEUE,
        ctx=ctx,
        actor_id=actor.id,
        target_type="run",
        target_id=run.id,
        details={"project_id": access.project.id, "operation": OPERATION, "files": len(pending)},
    )
    db.commit()
    events.append(db, run.id, "status", {"status": "queued"})
    return run


def list_uploads(db: Session, project_id: int, *, limit: int = 50, offset: int = 0) -> tuple[list[Upload], int]:
    """Subidas del proyecto, las más recientes primero."""
    where = Upload.project_id == project_id
    total = int(db.scalar(select(func.count()).select_from(Upload).where(where)) or 0)
    rows = db.scalars(
        select(Upload).where(where).order_by(Upload.created_at.desc(), Upload.id.desc()).limit(limit).offset(offset)
    )
    return list(rows), total


def _unique(target_dir: Path, name: str) -> Path:
    """``name`` en ``target_dir`` o, si existe, ``<nombre> (2).<ext>``, ``(3)``…"""
    candidate = target_dir / name
    stem, dot, ext = name.rpartition(".")
    number = 2
    while candidate.exists() or candidate.is_symlink():
        candidate = target_dir / f"{stem} ({number}){dot}{ext}"
        number += 1
    return candidate


def publish(root: Path, folder: str, name: str, source: Path, *, timeout: float) -> str:
    """Copia ``source`` a la carpeta de subidas de ``folder`` (relativa a ``root``) sin pisar nada; devuelve la ruta
    publicada relativa a ``folder``.

    Raises:
        OSError: No se pudo escribir (el temporal ``.part`` se borra).
    """
    base = resolve_within(root, folder or None, timeout=timeout).absolute
    target_dir = base / files.UPLOAD_DIR
    if target_dir.is_symlink():
        raise OSError("La carpeta de subidas es un enlace")
    target_dir.mkdir(exist_ok=True)
    if not target_dir.resolve().is_relative_to(root.resolve()):
        raise OSError("La carpeta de subidas sale de la ubicación")
    part = target_dir / f"{files.PART_PREFIX}{uuid.uuid4().hex}.part"
    try:
        shutil.copyfile(source, part)
        final = _unique(target_dir, name)
        os.replace(part, final)
    finally:
        part.unlink(missing_ok=True)
    return f"{files.UPLOAD_DIR}/{final.name}"


@dataclass(frozen=True)
class Checked:
    status: str
    reason: str | None = None
    detected: str | None = None
    published: str | None = None


def check_one(settings: Settings, upload: Upload, project: Project, scanner: Scanner) -> Checked:
    """Revisa un fichero en cuarentena: tipo, antivirus y publicación. Borra la cuarentena salvo si el antivirus no
    respondió (se reintenta hasta que caduque)."""
    path = quarantine_path(settings, upload)
    if not path.is_file():
        return Checked("error", "missing")
    try:
        detected = files.check(path, upload.original_name)
        verdict = scanner.scan(path)
    except files.RejectedFile as exc:
        path.unlink(missing_ok=True)
        return Checked("rejected_type", exc.code)
    except OSError as exc:  # p. ej. un antivirus del propio servidor bloqueó el fichero en la cuarentena
        logger.warning("No se pudo leer un fichero en cuarentena", extra={"exc_type": type(exc).__name__})
        return Checked("error", "unreadable")
    if verdict.status == "unavailable":
        return Checked("quarantined", "antivirus_unavailable", detected)
    if verdict.status == "infected":
        path.unlink(missing_ok=True)
        return Checked("rejected_virus", verdict.signature or "infected", detected)
    try:
        published = publish(
            Path(project.source_location.container_path),
            upload.folder,
            upload.original_name,
            path,
            timeout=settings.location_probe_timeout_seconds,
        )
    except OSError as exc:
        logger.warning("No se pudo publicar un fichero subido", extra={"exc_type": type(exc).__name__})
        return Checked("error", "publish_failed", detected)
    path.unlink(missing_ok=True)
    return Checked("accepted", None, detected, published)


def expire_quarantine(db: Session, settings: Settings) -> int:
    """Borra lo que lleva en cuarentena más de ``upload_quarantine_hours`` sin un run en marcha; cuántos."""
    cutoff = utcnow() - timedelta(hours=settings.upload_quarantine_hours)
    active = select(Run.id).where(Run.status.in_(("queued", "running")))
    stale = list(
        db.scalars(
            select(Upload).where(
                Upload.status == "quarantined",
                Upload.created_at < cutoff,
                (Upload.run_id.is_(None)) | (Upload.run_id.not_in(active)),
            )
        )
    )
    for upload in stale:
        quarantine_path(settings, upload).unlink(missing_ok=True)
    if stale:
        db.execute(
            update(Upload).where(Upload.id.in_([u.id for u in stale])).values(status="expired", checked_at=utcnow())
        )
    db.commit()
    root = quarantine_dir(settings)
    if root.is_dir():
        for batch in root.iterdir():
            if batch.is_dir() and not any(batch.iterdir()):
                batch.rmdir()
    return len(stale)
