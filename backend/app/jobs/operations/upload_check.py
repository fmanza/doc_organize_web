"""``upload_check``: revisa los ficheros en cuarentena de una subida y publica los correctos (web 3.17).

Por fichero: tipo por contenido, antivirus y publicación en la carpeta de subidas (``uploads.service.check_one``). Si el
antivirus no responde, el fichero sigue en cuarentena (*fail-closed*) y se puede volver a revisar hasta que caduque.
Al final, si se publicó algo y la subida lo pidió, encola un escaneo de esas carpetas en nombre de quien subió.
"""

from __future__ import annotations

from sqlalchemy import select

from app.core.config import Settings
from app.core.errors import AppError
from app.db.models import Project, Upload, User, utcnow
from app.domain.projects.service import get_access
from app.domain.runs import service as runs
from app.domain.runs.errors import WriteLockedError
from app.domain.runs.operations import ScanParams, UploadCheckParams
from app.domain.runs.results import UploadCheckResult
from app.domain.settings.service import effective_settings
from app.domain.uploads import service as uploads
from app.integrations.clamav import ClamdScanner, Scanner
from app.jobs.context import JobContext, JobFailed
from app.jobs.operations.common import WORKER_CONTEXT


def scanner_for(settings: Settings) -> Scanner:
    """Antivirus de la instancia (los tests lo sustituyen)."""
    return ClamdScanner(settings.clamav_host, settings.clamav_port, timeout=settings.clamav_timeout_seconds)


def _scan_after(ctx: JobContext, project: Project, folders: list[str]) -> tuple[str | None, str | None]:
    """Encola el escaneo de ``folders`` en nombre de quien subió; ``(run_id, None)`` o ``(None, motivo)``."""
    with ctx.session_factory() as db:
        owner = db.get(User, ctx.created_by) if ctx.created_by is not None else None
        if owner is None or not owner.is_active:
            return None, "owner_missing"
        if owner.is_instance_admin:
            owner.act_in(project.tenant_id)
        settings = effective_settings(db, ctx.settings)
        try:
            access = get_access(db, project.id, owner, min_role="editor")
            run = runs.enqueue(
                db, access, ScanParams(folders=folders), settings=settings, actor=owner, ctx=WORKER_CONTEXT
            )
        except WriteLockedError:
            db.rollback()
            return None, "write_locked"
        except AppError as exc:
            db.rollback()
            return None, exc.code or "not_allowed"
        return run.id, None


def run(ctx: JobContext, params: UploadCheckParams, project: Project | None) -> UploadCheckResult:
    if project is None:
        raise JobFailed("project_required", "La revisión de una subida necesita su proyecto.")
    with ctx.session_factory() as db:
        pending = list(
            db.scalars(
                select(Upload).where(
                    Upload.batch_id == params.batch_id,
                    Upload.run_id == ctx.run_id,
                    Upload.status == "quarantined",
                )
            )
        )
        db.expunge_all()
    scanner = scanner_for(ctx.settings)
    counts = {"accepted": 0, "rejected": 0, "pending": 0, "errors": 0}
    folders: list[str] = []
    ctx.progress("upload_check", 0, len(pending))
    for index, upload in enumerate(pending, start=1):
        ctx.check_cancelled()
        checked = uploads.check_one(ctx.settings, upload, project, scanner)
        key = {"accepted": "accepted", "quarantined": "pending", "error": "errors"}.get(checked.status, "rejected")
        counts[key] += 1
        if checked.status == "accepted" and upload.scan_after and upload.folder not in folders:
            folders.append(upload.folder)
        with ctx.session_factory() as db:
            row = db.get(Upload, upload.id)
            if row is not None:
                row.status = checked.status
                row.reason = checked.reason
                row.detected_type = checked.detected
                row.published_name = checked.published
                row.checked_at = utcnow()
                db.commit()
        ctx.progress("upload_check", index, len(pending), upload.original_name)
    if counts["pending"]:
        ctx.log(f"{counts['pending']} ficheros siguen en cuarentena: el antivirus no respondió.", level="warning")
    result = UploadCheckResult(**counts)
    if folders:
        result.scan_run_id, result.scan_skipped = _scan_after(ctx, project, folders)
    return result
