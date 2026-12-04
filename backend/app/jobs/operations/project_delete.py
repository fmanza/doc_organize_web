"""``project_delete``: borra el proyecto (lógico en la BD), su estado y, con ``delete_outputs``, su carpeta de salidas.

La carpeta de salidas pertenece al proyecto (nueva o vacía al crearlo), así que borrarla entera no toca ficheros
ajenos. Con ``dry_run`` solo cuenta lo que se borraría. Al borrarlo suelta sus ubicaciones (2.3.1: claves a ``NULL``)
para que se puedan eliminar; cuáles eran queda en la auditoría.
"""

from __future__ import annotations

import logging

from sqlalchemy import update

from app.db.models import Project, utcnow
from app.domain.chat import service as chat_service
from app.domain.identity import audit
from app.domain.identity.audit import AuditAction
from app.domain.projects.service import state_dir
from app.domain.runs.operations import ProjectDeleteParams
from app.domain.runs.results import ProjectDeleteResult
from app.jobs.context import JobContext
from app.jobs.operations._files import delete_tree, measure, project_paths, require_rw
from app.jobs.operations.common import WORKER_CONTEXT, require_project

logger = logging.getLogger(__name__)


def run(ctx: JobContext, params: ProjectDeleteParams, project: Project | None) -> ProjectDeleteResult:
    """Cuenta (``dry_run``) o borra; devuelve los recuentos y, si quedó algo sin borrar, cuántos elementos."""
    project = require_project(project)
    paths = project_paths(project, ctx) if params.delete_outputs else None
    outputs = measure(paths.output.absolute, ctx, "measure_outputs") if paths else None
    state_root = state_dir(ctx.settings, project.id)
    state = measure(state_root, ctx, "measure_state")
    result = ProjectDeleteResult(
        delete_outputs=params.delete_outputs,
        output_files=outputs.files if outputs else None,
        output_bytes=outputs.bytes if outputs else None,
        state_files=state.files,
        state_bytes=state.bytes,
    )
    if params.dry_run:
        return result
    ctx.check_cancelled()
    if paths:
        require_rw(project.destination_location)
    # Antes de soltarlas: el proyecto ya no las referencia en la BD, la auditoría sí (sin rutas del contenedor).
    locations = {
        "source_location": {"id": project.source_location.id, "name": project.source_location.name},
        "destination_location": {"id": project.destination_location.id, "name": project.destination_location.name},
    }
    with ctx.uninterruptible():
        # Primero se marca como borrado: si el borrado de ficheros se corta, el proyecto no queda activo a medias.
        with ctx.session_factory() as db:
            db.execute(
                update(Project)
                .where(Project.id == project.id)
                .values(status="deleted", deleted_at=utcnow(), source_location_id=None, destination_location_id=None)
            )
            # El borrado del proyecto es lógico: sus conversaciones del chat (privadas) se borran ya (§13).
            chat_service.delete_for_project(db, project.id)
            db.commit()
        leftovers: list[str] = []
        if paths and outputs:
            leftovers += delete_tree(paths.output.absolute, ctx, "delete_outputs", total=outputs.files)
        if state_root.exists():
            leftovers += [f"estado/{p}" for p in delete_tree(state_root, ctx, "delete_state", total=state.files)]
    if leftovers:
        logger.warning("Restos tras borrar el proyecto", extra={"run_id": ctx.run_id, "items": leftovers[:1000]})
        ctx.log(f"No se pudieron borrar {len(leftovers)} elementos; revisa el registro del run.", level="warning")
    result.leftovers = len(leftovers)
    with ctx.session_factory() as db:
        audit.record(
            db,
            action=AuditAction.PROJECT_DELETE,
            ctx=WORKER_CONTEXT,
            actor_id=ctx.created_by,
            target_type="project",
            target_id=project.id,
            details={"run_id": ctx.run_id, "name": project.name, **locations, **result.stored()},
        )
        db.commit()
    return result
