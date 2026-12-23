"""Recibir, revisar y publicar ficheros subidos.

1. :func:`receive` escribe el cuerpo de la petición **por trozos** en la cuarentena (``/data/uploads/<subida>/<id>``),
   nunca en la ubicación ni entero en memoria, cortando en cuanto pasa del límite. El bucle de eventos solo recibe: la
   base de datos y el disco van en hilos (:class:`_Reception`).
2. :func:`start_check` crea el run ``upload_check`` de la subida, que llama a :func:`check_one` por fichero: tipo por
   contenido, antivirus (*fail-closed*: sin respuesta, el fichero sigue en cuarentena) y :func:`publish`.
3. :func:`publish` copia a un temporal ``.part`` en la carpeta de subidas y lo renombra al nombre final, que nunca
   pisa uno existente.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import shutil
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import BinaryIO, Final

from sqlalchemy import ColumnElement, delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.threads import run_blocking
from app.db.models import Project, Run, Upload, User, utcnow
from app.db.session import begin_immediate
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
    UploadTimeoutError,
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
    extensions: list[str]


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
        extensions=sorted(files.ALLOWED_EXTENSIONS),
    )


#: Ficheros que un usuario puede estar subiendo a la vez (el navegador manda 3).
MAX_OPEN_RECEIVING: Final = 6
#: Una reserva ``receiving`` más vieja que esto es de un proceso que se cayó a medias: la limpieza la borra.
RECEIVING_STALE: Final = timedelta(hours=1)
#: Segundos sin recibir nada a partir de los que se corta la subida y se libera su reserva (una conexión lenta o
#: abandonada no retiene la cuota hasta ``RECEIVING_STALE``).
RECEIVING_IDLE_SECONDS: float = 60
#: Lo que se junta en memoria antes de escribirlo: un salto a otro hilo por tramo, no por cada paquete de la red.
WRITE_BLOCK_BYTES: Final = MB


def _reserve(
    db: Session,
    settings: Settings,
    project: Project,
    *,
    batch_id: str,
    folder: str,
    subpath: str,
    name: str,
    size: int,
    scan_after: bool | None,
    actor: User,
) -> Upload:
    """Comprueba límites y cuota y confirma la fila ``receiving`` con ``size`` bytes **en la misma transacción de
    escritura**: dos procesos no pueden reservar la misma cuota (D4 de la 3.18)."""
    if size > settings.upload_max_file_mb * MB:
        raise UploadTooLargeError(f"El fichero pasa de {settings.upload_max_file_mb} MB.")
    begin_immediate(db)
    try:
        in_batch = db.scalar(
            select(func.count()).select_from(Upload).where(Upload.batch_id == batch_id, Upload.user_id == actor.id)
        )
        if (in_batch or 0) >= settings.upload_max_files:
            raise UploadQuotaError(f"Una subida admite como mucho {settings.upload_max_files} ficheros.")
        receiving = db.scalar(
            select(func.count()).select_from(Upload).where(Upload.user_id == actor.id, Upload.status == "receiving")
        )
        if (receiving or 0) >= MAX_OPEN_RECEIVING:
            raise UploadQuotaError("Hay demasiados ficheros subiéndose a la vez.")
        remaining = _remaining(db, settings, project.id, actor.id)
        if remaining is not None and size > remaining:
            if remaining == 0:
                raise UploadQuotaError("Se ha llegado al límite de subida de hoy.")
            raise UploadTooLargeError(f"Solo quedan {remaining // MB} MB de la cuota de hoy.")
        upload = Upload(
            batch_id=batch_id,
            project_id=project.id,
            user_id=actor.id,
            folder=folder,
            subpath=subpath,
            original_name=name,
            size_bytes=size,
            sha256="",
            status="receiving",
            scan_after=settings.upload_scan_after if scan_after is None else scan_after,
        )
        db.add(upload)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return upload


def _discard(db: Session, settings: Settings, upload: Upload) -> None:
    """Quita una reserva que no llegó a recibirse (y su fichero a medias)."""
    db.rollback()
    quarantine_path(settings, upload).unlink(missing_ok=True)
    db.execute(delete(Upload).where(Upload.id == upload.id))
    db.commit()


class _Reception:
    """Un fichero que está llegando: reservar, escribir cada tramo y cerrar.

    Son las partes síncronas de :func:`receive` (base de datos, disco y SHA-256). Cada una corre en un hilo, de una en
    una y en orden, así que la sesión y el fichero nunca los usan dos a la vez.
    """

    def __init__(self, db: Session, settings: Settings) -> None:
        self._db = db
        self._settings = settings
        self._digest = hashlib.sha256()
        self._received = 0
        self._handle: BinaryIO | None = None
        #: Reserva que hay que quitar si algo falla; ``None`` antes de reservar y al terminar bien.
        self._reserved: Upload | None = None

    def start(
        self,
        project: Project,
        *,
        batch_id: str,
        folder: str,
        subpath: str,
        name: str,
        size: int,
        scan_after: bool | None,
        actor: User,
    ) -> None:
        """Comprueba el destino, reserva la cuota y abre el fichero en cuarentena."""
        if _unavailable_reason(self._settings, project) is not None:
            raise UploadsDisabledError()
        if folder not in project.source_subpaths:
            raise UploadRejectedError("folder_not_saved", "La carpeta no es de origen del proyecto.")
        try:
            safe = files.safe_name(name)
            sub = files.safe_subpath(subpath)
        except files.RejectedFile as exc:
            raise UploadRejectedError(exc.code) from None
        if size <= 0:
            raise UploadRejectedError("empty")
        self._reserved = _reserve(
            self._db,
            self._settings,
            project,
            batch_id=batch_id,
            folder=folder,
            subpath=sub,
            name=safe,
            size=size,
            scan_after=scan_after,
            actor=actor,
        )
        path = quarantine_path(self._settings, self._reserved)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = path.open("xb")

    def _opened(self) -> tuple[Upload, BinaryIO]:
        if self._reserved is None or self._handle is None:
            raise RuntimeError("La recepción no se ha iniciado")
        return self._reserved, self._handle

    def write(self, block: bytes | bytearray) -> None:
        _, handle = self._opened()
        self._digest.update(block)
        handle.write(block)
        self._received += len(block)

    def finish(self, *, actor: User, ctx: RequestContext) -> Upload:
        """Cierra el fichero y lo deja en cuarentena, auditado."""
        upload, handle = self._opened()
        if self._received == 0:
            raise UploadRejectedError("empty")
        handle.close()
        upload.size_bytes = self._received
        upload.sha256 = self._digest.hexdigest()
        upload.status = "quarantined"
        details: dict[str, object] = {
            "batch_id": upload.batch_id,
            "upload_id": upload.id,
            "size_bytes": self._received,
            "sha256": upload.sha256,
        }
        if upload.subpath:
            details["subpath"] = upload.subpath
        audit.record(
            self._db,
            action=AuditAction.PROJECT_UPLOAD,
            ctx=ctx,
            actor_id=actor.id,
            target_type="project",
            target_id=upload.project_id,
            details=details,
        )
        self._db.commit()
        self._reserved = None
        return upload

    def discard(self) -> None:
        """Deshace lo que haya a medias (fichero y reserva); nada si no se llegó a reservar o ya terminó."""
        try:
            if self._handle is not None:
                self._handle.close()
        finally:
            if self._reserved is not None:
                _discard(self._db, self._settings, self._reserved)


async def receive(
    db: Session,
    settings: Settings,
    access: ProjectAccess,
    chunks: AsyncIterator[bytes],
    *,
    batch_id: str,
    folder: str,
    name: str,
    size: int,
    scan_after: bool | None,
    actor: User,
    ctx: RequestContext,
    subpath: str = "",
) -> Upload:
    """Guarda en cuarentena un fichero de la subida ``batch_id`` (editor o superior: lo comprueba la API).

    ``size`` es el tamaño declarado (``Content-Length``): se reserva de la cuota **antes** de leer el cuerpo y el
    cuerpo no puede pasar de él. ``subpath`` es la subcarpeta dentro de la carpeta de subidas (3.18).

    Raises:
        UploadsDisabledError: Subidas desactivadas o ubicación sin subidas.
        UploadRejectedError: Nombre, subcarpeta o extensión no válidos, o carpeta que no es del proyecto.
        UploadQuotaError: Demasiados ficheros en la subida o a la vez, o cuota del día agotada.
        UploadTooLargeError: Pasa del tamaño por fichero, de lo que queda de la cuota o de lo declarado.
        UploadTimeoutError: Pasaron ``RECEIVING_IDLE_SECONDS`` sin recibir nada (la reserva se libera).
    """
    reception = _Reception(db, settings)
    try:
        await run_blocking(
            reception.start,
            access.project,
            batch_id=batch_id,
            folder=folder,
            subpath=subpath,
            name=name,
            size=size,
            scan_after=scan_after,
            actor=actor,
        )
        received = 0
        block = bytearray()
        pending = aiter(chunks)
        while True:
            try:
                chunk = await asyncio.wait_for(anext(pending), RECEIVING_IDLE_SECONDS)
            except StopAsyncIteration:
                break
            except TimeoutError:
                raise UploadTimeoutError("El fichero dejó de llegar a medias.") from None
            received += len(chunk)
            if received > size:
                raise UploadTooLargeError("El fichero es más grande de lo declarado.")
            block += chunk
            if len(block) >= WRITE_BLOCK_BYTES:
                await run_blocking(reception.write, block)
                block = bytearray()
        if block:
            await run_blocking(reception.write, block)
        return await run_blocking(reception.finish, actor=actor, ctx=ctx)
    except BaseException:  # también una petición cancelada: ni reserva ni fichero a medias
        await run_blocking(reception.discard)
        raise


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


def _enter(parent: Path, name: str, root: Path) -> Path:
    """``parent/name`` como carpeta (la crea si falta), sin seguir enlaces y sin salir de ``root`` (camino por rutas,
    para sistemas sin ``dir_fd``; tiene una carrera entre comprobar y usar que ``_publish_fd`` no tiene)."""
    child = parent / name
    if child.is_symlink():
        raise OSError("La carpeta de subidas contiene un enlace")
    child.mkdir(exist_ok=True)
    if child.is_symlink() or not child.is_dir():
        raise OSError("La carpeta de subidas no es una carpeta")
    if not child.resolve().is_relative_to(root):
        raise OSError("La carpeta de subidas sale de la ubicación")
    return child


#: Recorrido por descriptores (Linux, el contenedor): cada nivel se abre relativo al anterior con ``O_NOFOLLOW``, así
#: que cambiar una carpeta por un enlace entre la comprobación y el uso no saca la escritura de la ubicación.
_FD_WALK: Final = (
    hasattr(os, "O_NOFOLLOW")
    and hasattr(os, "O_DIRECTORY")
    and {os.open, os.mkdir, os.stat, os.link, os.unlink} <= os.supports_dir_fd
)


def _open_dir(name: str, dir_fd: int) -> int:
    """Abre (creándola si falta) la carpeta ``name`` dentro de ``dir_fd`` sin seguir enlaces."""
    try:
        os.mkdir(name, 0o755, dir_fd=dir_fd)
    except FileExistsError:
        pass
    return os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)


def _publish_fd(base: Path, segments: list[str], name: str, source: Path) -> str:
    """Copia ``source`` a ``base/segments…`` sin seguir enlaces ni pisar nada; devuelve el nombre final."""
    fds = [os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)]
    try:
        for segment in segments:
            fds.append(_open_dir(segment, fds[-1]))
        target = fds[-1]
        part = f"{files.PART_PREFIX}{uuid.uuid4().hex}.part"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        try:
            with source.open("rb") as src, os.fdopen(os.open(part, flags, 0o644, dir_fd=target), "wb") as dst:
                shutil.copyfileobj(src, dst)
            stem, dot, ext = name.rpartition(".")
            number = 1
            while True:
                candidate = name if number == 1 else f"{stem} ({number}){dot}{ext}"
                try:
                    os.link(part, candidate, src_dir_fd=target, dst_dir_fd=target)  # falla si ya existe: no pisa
                    return candidate
                except FileExistsError:
                    number += 1
        finally:
            try:
                os.unlink(part, dir_fd=target)
            except FileNotFoundError:
                pass
    finally:
        for fd in fds:
            os.close(fd)


def publish(root: Path, folder: str, name: str, source: Path, *, timeout: float, subpath: str = "") -> str:
    """Copia ``source`` a la carpeta de subidas de ``folder`` (relativa a ``root``), en su subcarpeta ``subpath`` si
    la hay, sin pisar nada; devuelve la ruta publicada relativa a ``folder``.

    Cada nivel se crea o se reutiliza sin seguir enlaces ni salir de ``root`` (en Linux, por descriptores).

    Raises:
        OSError: No se pudo escribir (el temporal ``.part`` se borra) o la ruta no es segura.
    """
    real_root = root.resolve()
    base = resolve_within(root, folder or None, timeout=timeout).absolute
    segments = [files.UPLOAD_DIR, *(files.safe_subpath(subpath).split("/") if subpath else ())]
    if _FD_WALK:
        final_name = _publish_fd(base, segments, name, source)
    else:
        target_dir = base
        for segment in segments:
            target_dir = _enter(target_dir, segment, real_root)
        part = target_dir / f"{files.PART_PREFIX}{uuid.uuid4().hex}.part"
        try:
            shutil.copyfile(source, part)
            final = _unique(target_dir, name)
            os.replace(part, final)
        finally:
            part.unlink(missing_ok=True)
        final_name = final.name
    return "/".join(p for p in (files.UPLOAD_DIR, subpath, final_name) if p)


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
            subpath=upload.subpath,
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
    orphans = list(
        db.scalars(select(Upload).where(Upload.status == "receiving", Upload.created_at < utcnow() - RECEIVING_STALE))
    )
    for upload in orphans:
        quarantine_path(settings, upload).unlink(missing_ok=True)
    if orphans:
        db.execute(delete(Upload).where(Upload.id.in_([u.id for u in orphans])))
        db.commit()
    root = quarantine_dir(settings)
    if root.is_dir():
        for batch in root.iterdir():
            if batch.is_dir() and not any(batch.iterdir()):
                batch.rmdir()
    return len(stale)
