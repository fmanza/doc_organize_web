"""Turnos del chat con IA en la API (fase 13, §15): validar, encolar en la cola ``chat`` y nada más.

La API **nunca llama al modelo**: crea el turno ``queued`` (``result = {}``) y su run ``chat_answer`` en la misma
transacción, y el ``worker-chat`` lo ejecuta. Reglas:

- **Idempotencia**: el mismo ``client_turn_id`` en la conversación devuelve el turno con IA ya guardado (doble clic,
  reintento, reconexión), sin otro run; si es de un turno sin IA, 409 ``chat_turn_conflict``.
- **Un turno con IA activo por conversación** (409 ``chat_turn_active``) y **concurrencia por usuario**
  (``chat_ai_user_concurrency``, 429 ``chat_ai_busy``). Se comprueban antes y **otra vez tras escribir** (con el
  bloqueo de escritura de SQLite ya tomado, nadie más puede confirmar en medio), y el índice único parcial
  ``uq_chat_turns_active_ai`` impide dos turnos activos en la misma conversación aunque coincidan dos peticiones.
- **Modo IA disponible** (403 ``chat_ai_disabled`` con el motivo): configurado, clasificado y destino admitido.
- Resumir y comparar exigen documentos del ámbito (404 ``chat_document_not_found``); con destino externo, un
  documento de una carpeta «sin IA externa» no se puede enviar (403 ``chat_ai_disabled``, motivo ``local_only_folder``).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import (
    ACTIVE_RUN_STATUSES,
    CHAT_ACTIVE_TURN_STATUSES,
    ChatTurn,
    Conversation,
    Project,
    Run,
    User,
    utcnow,
)
from app.domain.chat import analysis, availability
from app.domain.chat import answer as compose
from app.domain.chat.answer import TurnOperation
from app.domain.chat.errors import (
    ChatAiBusyError,
    ChatAiDisabledError,
    ChatAnalysisDisabledError,
    ChatAnalysisTooLargeError,
    ChatDocumentNotFoundError,
    ChatIndexUnavailableError,
    ChatTurnActiveError,
    ChatTurnConflictError,
)
from app.domain.chat.scope import ChatScope, resolve
from app.domain.identity import audit
from app.domain.identity.audit import AuditAction, RequestContext
from app.domain.passages.query import passage_text
from app.domain.passages.store import current_generation
from app.domain.projects.service import state_dir
from app.domain.runs import events
from app.domain.runs.operations import OPERATIONS, ChatAnswerParams

logger = logging.getLogger(__name__)

OPERATION: Final = "chat_answer"
#: Cola de los análisis exhaustivos (F3): el mismo run ``chat_answer`` en su propio worker.
ANALYSIS_QUEUE: Final = "analysis"
SEQ_ATTEMPTS: Final = 3
_DISABLED: Final[dict[str, str]] = {
    "not_configured": "La IA de respuestas no está configurada: un administrador debe configurarla en Administración › IA › Configuración.",
    "not_classified": "Un administrador debe clasificar el modelo de respuestas como local o externo (Administración › IA › Configuración).",
    "external_not_allowed": "El modelo de respuestas es externo y este proyecto no admite modelos externos.",
    "local_only_folder": "El documento está en una carpeta «sin IA externa» y el modelo de respuestas es externo.",
}


@dataclass(frozen=True)
class AiTurnRequest:
    """Lo que pide un turno con IA: ``text`` (pregunta o indicaciones), ``output`` (resumir) u ``outputs`` (comparar:
    versión A y versión B)."""

    client_turn_id: str
    operation: TurnOperation
    scope: ChatScope
    text: str | None = None
    output: str | None = None
    outputs: tuple[str, str] | None = None
    #: Asistente usado (fase 14): lo que guarda ``request["assistant"]`` y la versión (``None`` si es inicial).
    assistant: dict[str, Any] | None = None
    assistant_version_id: int | None = None
    #: Análisis (F3): recorrer todo el ámbito en vez de los documentos con algún término de ``text``.
    whole_scope: bool = False

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"operation": self.operation, "scope": self.scope.as_dict(), "text": self.text or ""}
        if self.operation == "summarize":
            data["output"] = self.output
        if self.operation == "compare" and self.outputs:
            data["outputs"] = list(self.outputs)
        if self.operation == "analyze":
            data["whole_scope"] = self.whole_scope
        if self.assistant is not None:
            data["assistant"] = self.assistant
        return data


def require_available(db: Session, settings: Settings, project: Project) -> availability.AiAvailability:
    """Raises: ChatAiDisabledError: El modo IA no está disponible (con el motivo)."""
    found = availability.for_project(db, settings, project)
    if not found.available:
        reason = found.reason or "not_configured"
        raise ChatAiDisabledError(_DISABLED[reason], reason=reason)
    return found


def analysis_estimate(
    db: Session,
    settings: Settings,
    project: Project,
    scope: ChatScope,
    text: str,
    *,
    whole_scope: bool,
    found: availability.AiAvailability | None = None,
) -> analysis.Estimate:
    """Coste de un análisis exhaustivo (F3), sin IA.

    Raises:
        ChatAnalysisDisabledError, ChatAiDisabledError: Análisis o modo IA no disponibles.
        ChatScopeEmptyError, FolderNotInProjectError: Ámbito no válido.
        ChatIndexUnavailableError: No hay índice publicado.
        SearchTooBroadError: La búsqueda de candidatos tarda demasiado.
    """
    if not settings.chat_analysis_enabled:
        raise ChatAnalysisDisabledError("Un administrador debe activar el análisis exhaustivo en Ajustes › Chat.")
    found = found or require_available(db, settings, project)
    state = state_dir(settings, project.id)
    if current_generation(state) is None:
        raise ChatIndexUnavailableError("Falta actualizar el índice de búsqueda del proyecto.")
    resolved = resolve(db, project, scope)
    local_only = availability.local_only_filter(project) if found.destination == "external" else None
    return analysis.estimate(
        state,
        text,
        whole_scope=whole_scope,
        visible=resolved.visible,
        local_only=local_only,
        budget_tokens=max(compose.MIN_CONTEXT_TOKENS, settings.chat_ai_context_tokens - analysis.FIXED_TOKENS_PER_CALL),
        max_passages=settings.chat_ai_max_passages,
        max_passages_total=settings.chat_analysis_max_passages,
        max_calls=settings.chat_analysis_max_calls,
    )


def _active_in_conversation(db: Session, conversation: Conversation, *, exclude_own: bool = False) -> bool:
    """Si hay un turno con IA activo en la conversación (con ``exclude_own``, otro además del único recién escrito)."""
    query = (
        select(func.count())
        .select_from(ChatTurn)
        .join(Run, Run.id == ChatTurn.run_id)
        .where(
            ChatTurn.conversation_id == conversation.id,
            ChatTurn.status.in_(CHAT_ACTIVE_TURN_STATUSES),
            Run.status.in_(ACTIVE_RUN_STATUSES),
        )
    )
    return int(db.scalar(query) or 0) > (1 if exclude_own else 0)


def active_for_user(db: Session, user: User) -> int:
    """Turnos con IA del usuario en cola o en marcha (en cualquier proyecto)."""
    query = select(func.count()).where(
        Run.created_by == user.id, Run.operation == OPERATION, Run.status.in_(ACTIVE_RUN_STATUSES)
    )
    return int(db.scalar(query) or 0)


def _check_documents(
    db: Session, settings: Settings, project: Project, request: AiTurnRequest, found: availability.AiAvailability
) -> None:
    """Los documentos de resumir y comparar: indexados, del ámbito y, con destino externo, fuera de las carpetas «sin IA
    externa».

    Raises:
        ChatIndexUnavailableError: No hay índice publicado.
        ChatDocumentNotFoundError: Alguno no está indexado o no está en el ámbito.
        ChatAiDisabledError: Alguno es de una carpeta «sin IA externa» y el destino es externo.
    """
    wanted = [request.output] if request.operation == "summarize" else list(request.outputs or ())
    state = state_dir(settings, project.id)
    if current_generation(state) is None:
        raise ChatIndexUnavailableError("Falta actualizar el índice de búsqueda del proyecto.")
    scope = resolve(db, project, request.scope)
    local_only = availability.local_only_filter(project) if found.destination == "external" else None
    for output in wanted:
        doc = passage_text(state, output or "", [])
        if doc is None or not scope.visible(doc.output, doc.source, doc.context_key):
            raise ChatDocumentNotFoundError("Ese documento no está en el ámbito de la conversación.")
        if local_only is not None and local_only(doc.output, doc.source):
            raise ChatAiDisabledError(_DISABLED["local_only_folder"], reason="local_only_folder")


def _by_client_id(db: Session, conversation: Conversation, client_turn_id: str) -> ChatTurn | None:
    return db.scalars(
        select(ChatTurn).where(ChatTurn.conversation_id == conversation.id, ChatTurn.client_turn_id == client_turn_id)
    ).first()


def reuse(existing: ChatTurn, *, ai: bool) -> ChatTurn:
    """El turno ya guardado con ese ``client_turn_id`` si es del mismo modo.

    Raises:
        ChatTurnConflictError: Es de otro modo (un turno sin IA no se devuelve como uno con IA, ni al revés).
    """
    if (existing.mode == "ai") is not ai:
        raise ChatTurnConflictError("Ese identificador de turno ya se usó para otro tipo de turno.")
    return existing


def check_client_turn(db: Session, conversation: Conversation, client_turn_id: str, *, ai: bool) -> None:
    """Raises: ChatTurnConflictError: ``client_turn_id`` ya es de un turno del otro modo."""
    existing = _by_client_id(db, conversation, client_turn_id)
    if existing is not None:
        reuse(existing, ai=ai)


def _close_stale(db: Session, conversation: Conversation) -> None:
    """Marca ``interrupted`` los turnos con IA activos cuyo run ya no existe o ya terminó (no deben bloquear el índice
    único de turnos activos)."""
    finished = select(Run.id).where(Run.status.not_in(ACTIVE_RUN_STATUSES))
    db.execute(
        update(ChatTurn)
        .where(
            ChatTurn.conversation_id == conversation.id,
            ChatTurn.mode == "ai",
            ChatTurn.status.in_(CHAT_ACTIVE_TURN_STATUSES),
            (ChatTurn.run_id.is_(None)) | (ChatTurn.run_id.in_(finished)),
        )
        .values(status="interrupted", result={"error_code": "interrupted"})
    )


def _check_limits(db: Session, settings: Settings, conversation: Conversation, actor: User, *, own: int = 0) -> None:
    """Raises: ChatTurnActiveError, ChatAiBusyError. ``own``: turnos propios ya escritos en esta transacción."""
    if _active_in_conversation(db, conversation, exclude_own=own > 0):
        raise ChatTurnActiveError("Espera a que termine la respuesta en curso o detenla.")
    if active_for_user(db, actor) - own >= settings.chat_ai_user_concurrency:
        raise ChatAiBusyError(
            f"Tienes {settings.chat_ai_user_concurrency} respuestas con IA en curso; espera a que acabe alguna."
        )


def create(
    db: Session,
    settings: Settings,
    project: Project,
    conversation: Conversation,
    request: AiTurnRequest,
    *,
    actor: User,
    ctx: RequestContext,
) -> tuple[ChatTurn, bool]:
    """Encola un turno con IA o devuelve el ya guardado con el mismo ``client_turn_id``; ``True`` si es nuevo.

    Raises:
        ChatAiDisabledError, ChatTurnActiveError, ChatAiBusyError: Modo IA no disponible, turno activo o demasiados.
        ChatScopeEmptyError, FolderNotInProjectError: Ámbito no válido.
        ChatIndexUnavailableError, ChatDocumentNotFoundError: Documentos de resumir o comparar.
    """
    existing = _by_client_id(db, conversation, request.client_turn_id)
    if existing is not None:
        return reuse(existing, ai=True), False
    found = require_available(db, settings, project)
    _close_stale(db, conversation)
    _check_limits(db, settings, conversation, actor)
    resolve(db, project, request.scope)  # ámbito válido (carpetas del proyecto, contexto construido)
    if request.operation in ("summarize", "compare"):
        _check_documents(db, settings, project, request, found)
    if request.operation == "analyze":
        estimated = analysis_estimate(
            db, settings, project, request.scope, request.text or "", whole_scope=request.whole_scope, found=found
        )
        if not estimated.can_run:
            raise ChatAnalysisTooLargeError(
                "El análisis pasa de los topes o no tiene documentos: concreta la petición o el ámbito.",
                over=estimated.over or ["no_documents"],
            )
    stored_request = {**request.as_dict(), "fingerprint": resolve(db, project, request.scope).fingerprint}

    def _new_run() -> Run:
        return Run(
            id=str(uuid.uuid4()),
            project_id=project.id,
            operation=OPERATION,
            queue=ANALYSIS_QUEUE if request.operation == "analyze" else OPERATIONS[OPERATION].queue,
            is_write=False,
            params={"operation": OPERATION, "conversation_id": conversation.id, "turn_id": 0},
            created_by=actor.id,
        )

    for attempt in range(SEQ_ATTEMPTS):
        run = _new_run()
        db.add(run)
        db.flush()
        previous = db.scalars(
            select(ChatTurn).where(ChatTurn.conversation_id == conversation.id).order_by(ChatTurn.seq.desc()).limit(1)
        ).first()
        turn = ChatTurn(
            conversation_id=conversation.id,
            seq=(previous.seq + 1) if previous else 1,
            client_turn_id=request.client_turn_id,
            assistant_version_id=request.assistant_version_id,
            mode="ai",
            operation=request.operation,
            request=stored_request,
            result={},
            status="queued",
            run_id=run.id,
        )
        db.add(turn)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            # Doble envío simultáneo del mismo turno: gana el primero.
            existing = _by_client_id(db, conversation, request.client_turn_id)
            if existing is not None:
                return reuse(existing, ai=True), False
            # Otro turno con IA se activó a la vez (índice único parcial) o tomó el mismo ``seq``.
            _check_limits(db, settings, conversation, actor)
            if attempt == SEQ_ATTEMPTS - 1:
                raise
            continue
        # Con la escritura ya hecha nadie más confirma hasta el commit: se repiten los límites con lo que hay ahora.
        try:
            _check_limits(db, settings, conversation, actor, own=1)
        except ChatTurnActiveError, ChatAiBusyError:
            db.rollback()
            raise
        break
    run.params = ChatAnswerParams(conversation_id=conversation.id, turn_id=turn.id).model_dump(mode="json")
    conversation.updated_at = utcnow()
    if request.operation == "answer" and request.text and conversation.title == "Conversación":
        conversation.title = " ".join(request.text.split())[:200]
    audit.record(
        db,
        action=AuditAction.RUN_ENQUEUE,
        ctx=ctx,
        actor_id=actor.id,
        target_type="run",
        target_id=run.id,
        details={"project_id": project.id, "operation": OPERATION, "chat_operation": request.operation},
    )
    db.commit()
    events.append(db, run.id, "status", {"status": "queued"})
    logger.info(
        "Turno del chat con IA encolado",
        extra={"project_id": project.id, "operation": request.operation, "turn_id": turn.id, "run_id": run.id},
    )
    return turn, True
