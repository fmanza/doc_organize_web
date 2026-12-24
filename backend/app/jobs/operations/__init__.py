"""Implementaciones de las operaciones, una por módulo (``jobs.instructions.md``).

Cada una recibe el contexto del job, sus parámetros ya validados y el proyecto (desvinculado de la sesión, con sus
ubicaciones cargadas) y devuelve el ``result`` del run como su modelo de ``app.domain.runs.results`` (solo recuentos y
rutas relativas: nunca rutas del contenedor).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Final

from app.db.models import Project
from app.domain.runs.results import RunResult
from app.jobs.context import JobContext
from app.jobs.operations import (
    agents,
    ai,
    chat,
    context,
    dedup,
    delivery,
    export,
    history_clear,
    noop,
    project_delete,
    project_move,
    quality,
    scan,
    search_index,
    upload_check,
)

Operation = Callable[[JobContext, Any, Project | None], RunResult]

REGISTRY: Final[dict[str, Operation]] = {
    "noop": noop.run,
    "history_clear": history_clear.run,
    "project_move": project_move.run,
    "project_delete": project_delete.run,
    "scan": scan.run,
    "export_zip": export.run_zip,
    "export_xlsx": export.run_xlsx,
    "export_site": delivery.run_site,
    "export_ai_bundle": delivery.run_ai_bundle,
    "search_index": search_index.run,
    "dedup_preview": dedup.run_preview,
    "dedup_apply": dedup.run_apply,
    "context_build": context.run_build,
    "context_delete": context.run_delete,
    "taxonomy_draft": ai.run,
    "context_evaluate": quality.run_evaluate,
    "context_dry_run": quality.run_dry_run,
    "taxonomy_agent": agents.run_design,
    "taxonomy_check": agents.run_check,
    "context_review_agent": agents.run_review,
    "context_audit": agents.run_audit,
    "context_keyword_compare": quality.run_keyword_compare,
    "chat_answer": chat.run,
    "upload_check": upload_check.run,
}
