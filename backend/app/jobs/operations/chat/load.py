"""Lectura del turno en una transacción corta, reautorización y escritura del borrador."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app.db.models import ChatTurn, Conversation, Project, User
from app.domain.chat import answer as compose
from app.domain.chat import availability
from app.domain.chat.answer import TurnOperation, is_turn_operation
from app.domain.chat.scope import ChatScope, resolve
from app.domain.projects import service as projects
from app.domain.projects.errors import ProjectForbiddenError, ProjectNotFoundError
from app.domain.runs.operations import ChatAnswerParams
from app.domain.settings.service import effective_settings
from app.integrations.doc_organize import answer as library
from app.jobs.context import JobContext
from app.jobs.operations.chat.state import _Loaded, _TurnFailed, logger

# --- autorización y ámbito ------------------------------------------------------------------------------------------


def _load(ctx: JobContext, params: ChatAnswerParams, project: Project) -> _Loaded:
    """Vuelve a autorizar y resuelve el ámbito con la exclusión actual; marca el turno ``running``.

    Raises:
        _TurnFailed: El turno no es de este run, el autor ya no tiene acceso, el chat o el modo IA ya no están.
    """
    with ctx.session_factory() as db:
        turn = db.get(ChatTurn, params.turn_id)
        conversation = db.get(Conversation, params.conversation_id)
        if (
            turn is None
            or conversation is None
            or turn.conversation_id != conversation.id
            or conversation.project_id != project.id
            or turn.run_id != ctx.run_id
            or turn.status not in ("queued", "running")
        ):
            raise _TurnFailed("turn_missing")
        owner = db.get(User, conversation.owner_id)
        if owner is None or not owner.is_active:
            raise _TurnFailed("forbidden")
        try:
            access = projects.get_access(db, project.id, owner)
        except ProjectNotFoundError, ProjectForbiddenError:
            raise _TurnFailed("forbidden") from None
        if not ctx.settings.chat_enabled:
            raise _TurnFailed("chat_disabled")
        found = availability.for_project(db, ctx.settings, access.project)
        if not found.available:
            raise _TurnFailed("chat_ai_disabled")
        request = dict(turn.request)
        try:
            scope = resolve(db, access.project, ChatScope.from_dict(request.get("scope") or {}))
        except Exception as exc:  # noqa: BLE001 - ámbito que ya no vale (carpeta quitada, contexto borrado)
            logger.info("Ámbito del turno no válido", extra={"run_id": ctx.run_id, "exc_type": type(exc).__name__})
            raise _TurnFailed("chat_scope_empty") from None
        history = [
            str(previous.request.get("text") or "")
            for previous in db.scalars(
                select(ChatTurn)
                .where(
                    ChatTurn.conversation_id == conversation.id,
                    ChatTurn.seq < turn.seq,
                    ChatTurn.operation.in_(("answer", "search")),
                )
                .order_by(ChatTurn.seq.desc())
                .limit(compose.HISTORY_QUESTIONS)
            )
            if previous.request.get("text")
        ][::-1]
        turn.status = "running"
        db.commit()
        return _Loaded(
            turn_id=turn.id,
            operation=_operation(turn.operation),
            request=request,
            scope=scope,
            history=history,
            availability=found,
        )


def _operation(value: str) -> TurnOperation:
    """Operación guardada del turno; una desconocida es un fallo interno (el runner cierra el run con error)."""
    if not is_turn_operation(value):
        raise ValueError(f"Operación de turno desconocida: {value!r}")
    return value


def _rechecker(ctx: JobContext, project_id: int, conversation_id: int, destination: str | None) -> Callable[[], None]:
    """Comprobación previa a cada llamada al modelo (un resumen hace varias): el autor sigue con acceso, el chat y el
    modo IA siguen disponibles con el **mismo destino**, con los ajustes y la configuración de IA de ahora.

    Raises (la función devuelta):
        _TurnFailed: ``forbidden``, ``chat_disabled`` o ``chat_ai_disabled``.
    """

    def _recheck() -> None:
        with ctx.session_factory() as db:
            conversation = db.get(Conversation, conversation_id)
            owner = db.get(User, conversation.owner_id) if conversation is not None else None
            if owner is None or not owner.is_active:
                raise _TurnFailed("forbidden")
            try:
                access = projects.get_access(db, project_id, owner)
            except ProjectNotFoundError, ProjectForbiddenError:
                raise _TurnFailed("forbidden") from None
            settings = effective_settings(db, ctx.settings)
            if not settings.chat_enabled:
                raise _TurnFailed("chat_disabled")
            found = availability.for_project(db, settings, access.project)
            if not found.available or found.destination != destination:
                raise _TurnFailed("chat_ai_disabled")

    return _recheck


def _draft_writer(ctx: JobContext, turn_id: int) -> Callable[[list[str]], None]:
    """Guarda en el turno el texto de las afirmaciones según llega (fase 15, iteración 2), sin validar; solo mientras
    el turno sigue siendo de este run y está en marcha. Lo lee el dueño de la conversación (``GET …/draft``). Es un
    avance: si no se puede guardar, la respuesta sigue (se registra sin el texto)."""

    def _write(claims: list[str]) -> None:
        try:
            with ctx.session_factory() as db:
                db.execute(
                    update(ChatTurn)
                    .where(ChatTurn.id == turn_id, ChatTurn.run_id == ctx.run_id, ChatTurn.status == "running")
                    .values(draft={"claims": claims})
                )
                db.commit()
        except SQLAlchemyError as exc:
            logger.warning("No se pudo guardar el borrador del turno %s: %s", turn_id, type(exc).__name__)

    return _write


def _accumulating(draft: Callable[[list[str]], None] | None, written: list[str]) -> Callable[[list[str]], None] | None:
    """Borrador de un resumen por partes: lo ya validado de las partes anteriores (``written``, que el llamador va
    ampliando) seguido de lo que llega de la parte en curso; si pasa del tope, las últimas afirmaciones."""
    if draft is None:
        return None

    def _write(claims: list[str]) -> None:
        draft([*written, *claims][-library.MAX_DRAFT_CLAIMS :])

    return _write
