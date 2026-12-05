"""Turnos del chat con IA en la API (fase 13, §15): validar, encolar en la cola ``chat`` y nada más.

La API **nunca llama al modelo**: crea el turno ``queued`` (``result = {}``) y su run ``chat_answer`` en la misma
transacción, y el ``worker-chat`` lo ejecuta. Reglas:

- **Idempotencia**: el mismo ``client_turn_id`` en la conversación devuelve el turno ya guardado (doble clic,
  reintento, reconexión), sin otro run.
- **Un turno con IA activo por conversación** (409 ``chat_turn_active``) y **concurrencia por usuario**
  (``chat_ai_user_concurrency``, 429 ``chat_ai_busy``).
- **Modo IA disponible** (403 ``chat_ai_disabled`` con el motivo): configurado, clasificado y destino admitido.
- Resumir y comparar exigen documentos del ámbito (404 ``chat_document_not_found``); con destino externo, un
  documento de una carpeta «sin IA externa» no se puede enviar (403 ``chat_ai_disabled``, motivo ``local_only_folder``).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import func, select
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
from app.domain.chat import availability
from app.domain.chat.answer import TurnOperation
from app.domain.chat.errors import (
    ChatAiBusyError,
    ChatAiDisabledError,
    ChatDocumentNotFoundError,
    ChatIndexUnavailableError,
    ChatTurnActiveError,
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

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"operation": self.operation, "scope": self.scope.as_dict(), "text": self.text or ""}
        if self.operation == "summarize":
            data["output"] = self.output
        if self.operation == "compare" and self.outputs:
            data["outputs"] = list(self.outputs)
        return data


def require_available(db: Session, settings: Settings, project: Project) -> availability.AiAvailability:
    """Raises: ChatAiDisabledError: El modo IA no está disponible (con el motivo)."""
    found = availability.for_project(db, settings, project)
    if not found.available:
        reason = found.reason or "not_configured"
        raise ChatAiDisabledError(_DISABLED[reason], reason=reason)
    return found


def _active_in_conversation(db: Session, conversation: Conversation) -> bool:
    query = (
        select(ChatTurn.id)
        .join(Run, Run.id == ChatTurn.run_id)
        .where(
            ChatTurn.conversation_id == conversation.id,
            ChatTurn.status.in_(CHAT_ACTIVE_TURN_STATUSES),
            Run.status.in_(ACTIVE_RUN_STATUSES),
        )
        .limit(1)
    )
    return db.scalar(query) is not None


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
        return existing, False
    found = require_available(db, settings, project)
    if _active_in_conversation(db, conversation):
        raise ChatTurnActiveError("Espera a que termine la respuesta en curso o detenla.")
    if active_for_user(db, actor) >= settings.chat_ai_user_concurrency:
        raise ChatAiBusyError(
            f"Tienes {settings.chat_ai_user_concurrency} respuestas con IA en curso; espera a que acabe alguna."
        )
    resolve(db, project, request.scope)  # ámbito válido (carpetas del proyecto, contexto construido)
    if request.operation in ("summarize", "compare"):
        _check_documents(db, settings, project, request, found)
    stored_request = {**request.as_dict(), "fingerprint": resolve(db, project, request.scope).fingerprint}

    def _new_run() -> Run:
        return Run(
            id=str(uuid.uuid4()),
            project_id=project.id,
            operation=OPERATION,
            queue=OPERATIONS[OPERATION].queue,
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
            break
        except IntegrityError:
            db.rollback()
            # Doble envío simultáneo del mismo turno: gana el primero.
            existing = _by_client_id(db, conversation, request.client_turn_id)
            if existing is not None:
                return existing, False
            # Otro turno distinto tomó el mismo ``seq`` a la vez: se recalcula.
            if attempt == SEQ_ATTEMPTS - 1:
                raise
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
