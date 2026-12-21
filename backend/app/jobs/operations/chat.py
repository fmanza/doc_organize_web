"""``chat_answer``: turno del chat con IA (fase 13, cola ``chat``; §9, §12, §15; ADR-020).

Pasos, cada uno con su evento ``progress`` (``phase``: ``scope`` → ``retrieve`` → ``generate`` → ``validate``) y, al
cerrar el run, ``end``:

1. **Autorizar de nuevo** (el autor sigue siendo miembro, el chat y el modo IA siguen disponibles) y resolver el ámbito
   con la exclusión **actual**.
2. **Recuperar** (``retrieve_passages``: mismo BM25 y visibilidad que la búsqueda). Sin pasajes → ``no_evidence``
   **sin llamar al modelo**. Con destino externo, los pasajes de las carpetas «sin IA externa» no salen (y se avisa).
3. **Ventana**: la de ``/model/info`` (cacheada por proceso) o, si no la dice, el ajuste ``chat_ai_context_tokens``.
4. **Generar** (``complete_json`` de la tarea ``answer``) con el prompt versionado; las fuentes van como datos.
5. **Recuento y truncado** (G70): antes de llamar, el proxy cuenta los tokens de la petición (``/utils/token_counter``,
   no facturable, en ``info_requests``); si no caben en la ventana del modelo, ``chat_model_incompatible`` sin llamar.
   Tras la llamada, ``prompt_tokens`` < 0,5 × recuento (o la estimación por caracteres si el proxy no sabe contar) →
   ``chat_model_incompatible`` (sin respuesta). También si el modelo no devuelve el JSON pedido (G71).
6. **Validar** (``validate_citations``) y, si se retiró una afirmación ``documented`` por no tener cita válida, **un**
   reintento; después, ``partial``. Sin bucles.
7. **Componer** el texto visible en el servidor y guardar el turno (resultado, fuentes citadas con su cita, modelo,
   generación, versión del prompt, uso medido o estimado, avisos y duración por fase).

``summarize`` reparte el documento por secciones (*map*) dentro del presupuesto de llamadas y une las afirmaciones por
código (*reduce*); ``compare`` calcula las diferencias por secciones con ``difflib`` y pide la interpretación con
fuentes ``A…``/``B…`` de cada versión.

Antes de cada llamada se atiende la cancelación (el turno queda ``cancelled``; no se promete que el proveedor deje de
facturar lo ya enviado) y se **vuelve a autorizar** (autor con acceso, chat y modo IA disponibles, mismo destino). El
presupuesto de llamadas cuenta las **peticiones HTTP reales** (reintentos y caída a ``json_object`` incluidos) y los
reintentos de la librería se acotan a las llamadas y al tiempo que le quedan al turno; la consulta de la ventana
(``/model/info``) y el recuento de tokens se cuentan aparte (``info_requests``), sin reintentos. Ninguna transacción queda abierta durante una llamada al modelo. El resultado del **run** no
lleva texto (lo ven todos los miembros del proyecto): solo recuentos, modelo y uso. Los logs, tampoco.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any, Final

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app.db.models import ChatTurn, ChatTurnSource, Conversation, Project, User, utcnow
from app.domain.chat import agent, analysis, availability, rerank
from app.domain.chat import answer as compose
from app.domain.chat.answer import ClaimView, ContextSource, TurnOperation, is_turn_operation
from app.domain.chat.errors import CHAT_MODEL_INCOMPATIBLE
from app.domain.chat.scope import ChatScope, ResolvedScope, resolve
from app.domain.passages.query import DocumentPassages, RetrievedPassage, passage_text, retrieve_passages
from app.domain.passages.store import is_building
from app.domain.projects import service as projects
from app.domain.projects.errors import ProjectForbiddenError, ProjectNotFoundError
from app.domain.projects.service import state_dir
from app.domain.runs.operations import ChatAnswerParams
from app.domain.runs.results import ChatAnswerResult
from app.domain.search.errors import SearchTooBroadError
from app.domain.settings.service import effective_settings
from app.integrations.doc_organize import answer as library
from app.integrations.doc_organize import embeddings
from app.integrations.doc_organize.ai import AiConnection, AiServiceError
from app.jobs.context import JobCancelled, JobContext, JobFailed
from app.jobs.operations.common import require_project
from app.jobs.operations.context import ai_connection

logger = logging.getLogger(__name__)

MESSAGES: Final[dict[str, str]] = {
    "turn_missing": "El turno ya no existe.",
    "forbidden": "El autor de la conversación ya no tiene acceso al proyecto.",
    "chat_disabled": "Un administrador ha desactivado el chat.",
    "chat_ai_disabled": "El modo IA ya no está disponible en este proyecto.",
    "chat_index_unavailable": "El índice de búsqueda del proyecto no está disponible.",
    "chat_document_not_found": "El documento ya no está en el ámbito de la conversación.",
    "chat_scope_empty": "El ámbito ya no tiene documentos.",
    "search_too_broad": "La pregunta es demasiado amplia: concreta más.",
    CHAT_MODEL_INCOMPATIBLE: (
        "El modelo no es compatible con el chat: leyó menos texto del enviado (ventana pequeña), su ventana no admite "
        "el contexto mínimo o no devuelve la respuesta en el formato pedido. Un administrador debe revisar el modelo "
        "de respuestas."
    ),
    "chat_turn_timeout": (
        "La respuesta superó el tiempo máximo del turno. Un administrador puede subir «Tiempo por turno (s)» en "
        "Administración › Ajustes (los modelos locales pequeños necesitan más para resumir)."
    ),
    "chat_turn_budget": "La respuesta agotó las llamadas al modelo del turno.",
    "ai_auth": "El servicio de IA rechazó la clave del modelo de respuestas.",
    "ai_connection": "No se pudo conectar con el servicio de IA.",
    "ai_error": "El servicio de IA devolvió un error o una respuesta que no cumple el formato.",
}
#: Tokens que se reservan para la petición, el historial y la lista de diferencias al repartir el contexto.
REQUEST_RESERVE: Final = 400


class _TurnFailed(Exception):
    """El turno termina con error (se guarda en el turno y el run falla con el mismo código)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _OutOfCalls(Exception):
    """No quedan llamadas o tiempo para otra (solo corta el resumen por partes)."""


@dataclass
class _State:
    """Lo que acumula un turno: llamadas, uso, avisos y tiempos (nada de texto)."""

    ctx: JobContext
    connection: AiConnection
    max_calls: int
    deadline: float
    calls: int = 0
    #: Tope de pasajes del asistente (fase 14): solo baja el ajuste.
    max_passages: int | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated: bool = False
    model: str | None = None
    served_model: str | None = None
    response_format: str | None = None
    phases: dict[str, int] = field(default_factory=dict)
    _phase: str | None = None
    _phase_started: float = 0.0
    destination: str | None = None
    passages: int = 0
    info_requests: int = 0
    #: Vuelve a autorizar antes de cada llamada (lanza ``_TurnFailed``); ``None`` = no se comprueba (medición).
    recheck: Callable[[], None] | None = None
    #: Reordenación con embeddings (fase 15): ``embeddings``, ``bm25`` o ``None`` (desactivada).
    rerank: str | None = None
    embed_model: str | None = None
    embedded: int = 0
    embed_reused: int = 0
    #: Guarda el borrador de la respuesta mientras se escribe (fase 15, iteración 2); ``None`` = sin streaming.
    draft: Callable[[list[str]], None] | None = None
    #: Prompt con el que se generó el turno (F1: las preguntas usan ``chat_ai_prompt_version``).
    prompt_version: str = compose.PROMPT_VERSION
    #: Modo agente (F2): por qué terminó (``None`` = no se usó), llamadas del agente y búsquedas que hizo.
    agent_stop: str | None = None
    agent_steps: int = 0
    agent_searches: int = 0
    #: Afirmaciones por llamada como mucho (el análisis exhaustivo pide más, F3).
    max_claims: int = library.MAX_CLAIMS

    def _count(self) -> None:
        self.calls += 1

    def _count_info(self) -> None:
        self.info_requests += 1

    def bounded(self, remaining_calls: int, remaining_time: float) -> AiConnection:
        """La conexión con los reintentos y plazos de la librería acotados a lo que le queda al turno."""
        spare = max(0, remaining_calls - 1)
        return replace(
            self.connection,
            timeout_s=max(1.0, min(self.connection.timeout_s, remaining_time)),
            retries=min(self.connection.retries, spare),
            rate_limit_retries=min(2, spare),
            max_retry_wait_s=max(0.0, min(30.0, remaining_time / 4)),
        )

    def phase(self, name: str) -> None:
        """Cierra el tiempo de la fase anterior y publica el progreso de la nueva."""
        now = time.monotonic()
        if self._phase is not None:
            self.phases[self._phase] = self.phases.get(self._phase, 0) + int((now - self._phase_started) * 1000)
        self._phase, self._phase_started = name, now
        if name != "done":
            self.ctx.progress(name, 0, None)

    def result(self, **extra: Any) -> ChatAnswerResult:
        return ChatAnswerResult(
            model=self.model,
            served_model=self.served_model,
            destination=self.destination,
            calls=self.calls,
            passages=self.passages,
            prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens,
            tokens_estimated=self.estimated,
            info_requests=self.info_requests,
            phases_ms=dict(self.phases),
            rerank=self.rerank,
            embed_model=self.embed_model,
            embedded=self.embedded if self.embed_model else None,
            embed_reused=self.embed_reused if self.embed_model else None,
            agent_stop=self.agent_stop,
            agent_steps=self.agent_steps if self.agent_stop else None,
            agent_searches=self.agent_searches if self.agent_stop else None,
            **extra,
        )

    def usage(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "measured": not self.estimated,
            "info_requests": self.info_requests,
        }

    def call(self, messages: list[dict[str, str]], *, soft: bool = False, stream: bool = False) -> library.Generation:
        """Una llamada al modelo con los controles del turno; con ``stream`` (y ``draft``), en streaming.

        Raises:
            JobCancelled: Se pidió cancelar (antes de llamar).
            _OutOfCalls: Con ``soft``, no quedan llamadas o tiempo.
            _TurnFailed: Sin llamadas o tiempo (sin ``soft``), error del servicio o truncado (incompatibilidad).
        """
        if self.ctx.cancelled:
            raise JobCancelled(self.result(turn_status="cancelled"))
        if self.recheck is not None:
            self.recheck()
        remaining_time = self.deadline - time.monotonic()
        if self.calls >= self.max_calls or remaining_time <= 0:
            if soft:
                raise _OutOfCalls()
            raise _TurnFailed("chat_turn_timeout" if remaining_time <= 0 else "chat_turn_budget")
        counted = library.count_tokens(self.connection, messages, on_request=self._count_info)
        expected = counted if counted is not None else compose.estimate_messages(messages)
        if counted is not None:
            window = library.model_window(self.connection, on_request=self._count_info)
            if window.max_input_tokens and counted > window.max_input_tokens:
                logger.warning(
                    "La petición no cabe en la ventana del modelo de respuestas",
                    extra={"run_id": self.ctx.run_id, "counted": counted, "max_input": window.max_input_tokens},
                )
                raise _TurnFailed(CHAT_MODEL_INCOMPATIBLE)
        before = self.calls
        try:
            generation = library.generate(
                self.bounded(self.max_calls - self.calls, remaining_time),
                messages,
                on_request=self._count,
                on_draft=self.draft if stream else None,
                max_claims=self.max_claims,
            )
        except library.AnswerFormatError:
            self.calls = max(self.calls, before + 1)
            raise _TurnFailed(CHAT_MODEL_INCOMPATIBLE) from None
        except AiServiceError as exc:
            self.calls = max(self.calls, before + 1)
            # La llamada se acota al tiempo que le queda al turno: si se corta por eso, la librería lo da como
            # error de conexión, pero es el tiempo del turno (con un modelo lento, resumir supera 180 s).
            if exc.code == "ai_connection" and time.monotonic() >= self.deadline - 1.0:
                raise _TurnFailed("chat_turn_timeout") from None
            raise _TurnFailed(exc.code) from None
        self.calls = max(self.calls, before + 1)
        self.model, self.served_model = generation.model, generation.served_model
        self.response_format = generation.response_format
        if generation.prompt_tokens is None:
            self.estimated = True
            self.prompt_tokens += expected
        else:
            self.prompt_tokens += generation.prompt_tokens
        if generation.completion_tokens is None:
            self.estimated = True
        else:
            self.completion_tokens += generation.completion_tokens
        if compose.is_truncated(generation.prompt_tokens, expected):
            logger.warning(
                "Modelo de respuestas con la entrada truncada",
                extra={
                    "run_id": self.ctx.run_id,
                    "prompt_tokens": generation.prompt_tokens,
                    "expected": expected,
                    "counted": counted is not None,
                },
            )
            raise _TurnFailed(CHAT_MODEL_INCOMPATIBLE)
        return generation


@dataclass(frozen=True)
class _Loaded:
    """Turno, ámbito y lo necesario para responder, leídos en una transacción corta."""

    turn_id: int
    operation: TurnOperation
    request: dict[str, Any]
    scope: ResolvedScope
    history: list[str]
    availability: availability.AiAvailability


@dataclass
class _Outcome:
    """Respuesta lista para guardar."""

    status: str
    claims: list[ClaimView]
    gaps: list[str]
    clarification: str | None
    sources: dict[str, ContextSource]
    warnings: list[str]
    extra: dict[str, Any] = field(default_factory=dict)
    generation: str | None = None
    removed: int = 0
    downgraded: int = 0
    retried: bool = False


def run(ctx: JobContext, params: ChatAnswerParams, project: Project | None) -> ChatAnswerResult:
    """Ejecuta el turno ``params.turn_id`` y lo guarda; el resultado del run solo lleva recuentos."""
    project = require_project(project)
    settings = ctx.settings
    state = _State(
        ctx=ctx,
        connection=replace(ai_connection(ctx, "litellm"), redact_credentials=project.ai_redact_credentials),
        max_calls=settings.chat_ai_max_calls,
        deadline=time.monotonic() + settings.chat_ai_turn_timeout_seconds,
    )
    state.phase("scope")
    try:
        loaded = _load(ctx, params, project)
        if loaded.operation == "analyze":
            # Un análisis tiene su propio presupuesto (F3): muchas llamadas, en su cola.
            state.max_calls = settings.chat_analysis_max_calls
            state.deadline = time.monotonic() + settings.chat_analysis_timeout_seconds
            state.max_claims = analysis.MAX_ELEMENTS
        _apply_limits(state, loaded)
        state.destination = loaded.availability.destination
        state.model = loaded.availability.model
        state.recheck = _rechecker(ctx, project.id, params.conversation_id, state.destination)
        if settings.chat_ai_stream:
            state.draft = _draft_writer(ctx, loaded.turn_id)
        outcome = _OPERATIONS[loaded.operation](state, project, loaded)
    except _TurnFailed as exc:
        _fail(ctx, params.turn_id, exc.code, state)
        failed = state.result(turn_status="error", error_code=exc.code)
        raise JobFailed(exc.code, MESSAGES.get(exc.code, MESSAGES["ai_error"]), result=failed) from None
    except JobCancelled:
        raise
    state.phase("done")
    status, turn_status = _save(ctx, loaded, outcome, state)
    logger.info(
        "Turno del chat con IA terminado",
        extra={"run_id": ctx.run_id, "turn_id": loaded.turn_id, "status": status, "calls": state.calls},
    )
    return state.result(turn_status=turn_status, answer_status=status)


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


def _redactor(state: _State) -> Callable[[str], str]:
    return library.redact if state.connection.redact_credentials else (lambda text: text)


def _budget(state: _State, fixed: list[dict[str, str]]) -> int:
    """Tokens para las fuentes en una llamada: la ventana (modelo o ajuste) menos lo fijo de la petición.

    Raises:
        _TurnFailed: La ventana no admite el contexto mínimo (``chat_model_incompatible``).
    """
    window = library.model_window(state.connection, on_request=state._count_info)
    limit = compose.context_limit(state.ctx.settings.chat_ai_context_tokens, window.max_input_tokens)
    available = limit - compose.estimate_messages(fixed) - REQUEST_RESERVE
    if limit < compose.MIN_CONTEXT_TOKENS or available < compose.MIN_CONTEXT_TOKENS // 2:
        raise _TurnFailed(CHAT_MODEL_INCOMPATIBLE)
    return available


def _instructions(loaded: _Loaded) -> str | None:
    """Indicaciones del asistente del turno (fase 14), o ``None``."""
    assistant = loaded.request.get("assistant")
    text = str(assistant.get("instructions") or "").strip() if isinstance(assistant, dict) else ""
    return text or None


def _apply_limits(state: _State, loaded: _Loaded) -> None:
    """Los límites del asistente solo bajan los del turno (nunca los suben)."""
    assistant = loaded.request.get("assistant")
    limits = assistant.get("limits") if isinstance(assistant, dict) else None
    if not isinstance(limits, dict):
        return
    if isinstance(calls := limits.get("max_calls"), int) and calls > 0:
        state.max_calls = min(state.max_calls, calls)
    if isinstance(passages := limits.get("max_passages"), int) and passages > 0:
        state.max_passages = passages


def _passage_budget(state: _State) -> int:
    """Pasajes como mucho: el ajuste o, si es menor, el presupuesto de la tarea ``answer`` (``budget_answer``) o el
    tope del asistente."""
    raw = state.connection.values.get("budget_answer")
    limit = state.ctx.settings.chat_ai_max_passages
    if state.max_passages is not None:
        limit = min(limit, state.max_passages)
    return min(limit, int(raw)) if raw else limit


# --- validación común -----------------------------------------------------------------------------------------------


@dataclass
class _Checked:
    claims: list[ClaimView]
    validation: library.Validation
    removed: int
    downgraded: int
    retried: bool
    other_version: int = 0


def _generate_and_validate(
    state: _State,
    messages: list[dict[str, str]],
    sources: list[ContextSource],
    *,
    compare: bool = False,
    soft: bool = False,
    stream: bool = False,
) -> _Checked:
    """Genera, valida y, si hace falta y quedan llamadas, reintenta **una** vez con la lista de citas que no valen.
    Con ``stream`` las dos llamadas dejan su borrador en el turno mientras se escriben."""
    state.phase("generate")
    generation = state.call(messages, soft=soft, stream=stream)
    return _validate(state, messages, sources, generation.answer, compare=compare, stream=stream)


def _validate(
    state: _State,
    messages: list[dict[str, str]],
    sources: list[ContextSource],
    answer: library.Answer,
    *,
    compare: bool = False,
    stream: bool = False,
) -> _Checked:
    """Valida ``answer`` contra ``sources`` y, si hace falta y quedan llamadas, reintenta **una** vez con ``messages``
    y la lista de citas que no valen."""
    state.phase("validate")
    source_texts = [s.as_source() for s in sources]
    validation = library.validate(answer, source_texts)
    retried = False
    if compose.needs_retry(validation) and state.calls < state.max_calls and time.monotonic() < state.deadline:
        state.phase("generate")
        retry = compose.retry_messages(messages, answer, validation)
        try:
            second = state.call(retry, soft=True, stream=stream)
        except _OutOfCalls:
            second = None
        state.phase("validate")
        if second is not None:
            validation = library.validate(second.answer, source_texts)
            retried = True
    kinds = {s.source_id: s.kind for s in sources}
    claims, other_version = compose.kept_claims(validation, kinds, compare=compare)
    removed = sum(1 for c in validation.checks if c.outcome == "removed") + other_version
    downgraded = sum(1 for c in validation.checks if c.outcome == "downgraded")
    return _Checked(claims, validation, removed, downgraded, retried, other_version)


def _coverage_warnings(reasons: list[str]) -> list[str]:
    """Avisos de cobertura que impiden una respuesta ``complete`` (puerta 4): documentos sin indexar, truncados, de
    cobertura desconocida o índice en reconstrucción."""
    return [f"coverage:{reason}" for reason in reasons]


# --- pregunta -------------------------------------------------------------------------------------------------------


def _answer(state: _State, project: Project, loaded: _Loaded) -> _Outcome:
    question = str(loaded.request.get("text") or "")
    settings = state.ctx.settings
    state.phase("retrieve")
    max_passages = _passage_budget(state)
    candidates = max(settings.chat_ai_rerank_candidates, max_passages * 2) if settings.chat_ai_rerank else 0
    try:
        retrieval = retrieve_passages(
            state_dir(settings, project.id),
            question,
            visible=loaded.scope.visible,
            limit=candidates or max_passages * 2,
            per_document=settings.chat_ai_per_document,
            expected_keys=loaded.scope.expected_keys,
        )
    except SearchTooBroadError:
        raise _TurnFailed("search_too_broad") from None
    if retrieval.status != "ready":
        raise _TurnFailed("chat_index_unavailable")
    warnings = _coverage_warnings(list(retrieval.summary.reasons if retrieval.summary else []))
    passages, dropped = _without_local_only(project, state, retrieval.passages)
    if dropped:
        warnings.append("local_only_removed")
    if candidates and len(passages) > 1:
        passages, rerank_warning = _rerank(state, project, question, passages)
        if rerank_warning:
            warnings.append(rerank_warning)
    if settings.chat_ai_skip_copies:
        passages = compose.without_copies(passages)
    passages = passages[:max_passages]
    if not passages:
        return _Outcome(
            status="no_evidence",
            claims=[],
            gaps=[],
            clarification=None,
            sources={},
            warnings=[*warnings, "no_passages"],
            generation=retrieval.generation,
            extra={"local_only_removed": dropped},
        )
    state.prompt_version = f"answer_v{settings.chat_ai_prompt_version}"
    fixed = compose.messages_for(
        "answer",
        request=question,
        sources=[],
        history=loaded.history,
        instructions=_instructions(loaded),
        version=state.prompt_version,
    )
    selection = compose.select_sources(
        passages, budget_tokens=_budget(state, fixed), max_passages=max_passages, redact=_redactor(state)
    )
    if not selection.sources:
        raise _TurnFailed(CHAT_MODEL_INCOMPATIBLE)
    if selection.dropped_budget:
        warnings.append("context_budget")
    state.passages = len(selection.sources)
    messages = compose.messages_for(
        "answer",
        request=question,
        sources=selection.sources,
        history=loaded.history,
        instructions=_instructions(loaded),
        version=state.prompt_version,
    )
    sources = selection.sources
    if settings.chat_ai_agent and _agent_calls(state) >= 2:
        checked, sources = _agent_answer(state, project, loaded, question, selection.sources, messages)
    else:
        checked = _generate_and_validate(state, messages, selection.sources, stream=True)
    result = checked.validation.answer
    return _Outcome(
        status=result.status,
        claims=checked.claims,
        gaps=list(result.gaps),
        clarification=result.clarification,
        sources={s.source_id: s for s in sources},
        warnings=warnings,
        generation=retrieval.generation,
        removed=checked.removed,
        downgraded=checked.downgraded,
        retried=checked.retried,
        extra={"local_only_removed": dropped, "budget_dropped": selection.dropped_budget},
    )


#: Parte del tiempo que le queda al turno que puede gastar el agente (el resto, para validar, reintentar o responder sin
#: él si no termina).
AGENT_TIME_SHARE: Final = 0.7


def _agent_calls(state: _State) -> int:
    """Llamadas que puede hacer el agente: su ajuste, dejando una del turno para reintentar o responder sin él."""
    return min(state.ctx.settings.chat_ai_agent_max_steps, state.max_calls - state.calls - 1)


def _agent_search(state: _State, project: Project, loaded: _Loaded) -> agent.Search:
    """La búsqueda de la herramienta: la misma que la de la pregunta (ámbito del turno, corte por documento y filtro
    «sin IA externa»)."""
    settings = state.ctx.settings

    def _search(query: str) -> list[RetrievedPassage]:
        try:
            retrieval = retrieve_passages(
                state_dir(settings, project.id),
                query,
                visible=loaded.scope.visible,
                limit=settings.chat_ai_agent_passages * 3,
                per_document=settings.chat_ai_per_document,
                expected_keys=loaded.scope.expected_keys,
            )
        except SearchTooBroadError:
            raise ValueError("consulta demasiado amplia: usa palabras más concretas") from None
        if retrieval.status != "ready":
            raise ValueError("el índice de búsqueda no está disponible")
        return _without_local_only(project, state, retrieval.passages)[0]

    return _search


def _agent_before(state: _State) -> Callable[[], None]:
    """Antes de cada búsqueda: el turno sigue sin cancelar y autorizado (lanza y para el agente si no)."""

    def _check() -> None:
        if state.ctx.cancelled:
            raise JobCancelled(state.result(turn_status="cancelled"))
        if state.recheck is not None:
            state.recheck()

    return _check


def _agent_answer(
    state: _State,
    project: Project,
    loaded: _Loaded,
    question: str,
    seed: list[ContextSource],
    plain: list[dict[str, str]],
) -> tuple[_Checked, list[ContextSource]]:
    """Pregunta en modo agente (F2): el modelo parte de ``seed`` y puede buscar más con ``buscar_pasajes``. Su respuesta
    se valida contra todas las fuentes numeradas. Si no responde (topes, tiempo, respuesta no válida), se responde como
    siempre con las fuentes reunidas que caben, así que nunca parte de menos que sin agente."""
    settings = state.ctx.settings
    state.phase("search")
    window = library.model_window(state.connection, on_request=state._count_info)
    limit = compose.context_limit(settings.chat_ai_context_tokens, window.max_input_tokens)
    sources = agent.Sources.seeded(
        seed,
        budget_tokens=max(compose.MIN_CONTEXT_TOKENS, limit // 3),
        per_search=settings.chat_ai_agent_passages,
        redact=_redactor(state),
    )
    tool = library.AgentTool(
        agent.SEARCH_TOOL,
        agent.SEARCH_DESCRIPTION,
        agent.SEARCH_PARAMETERS,
        agent.search_handler(sources, _agent_search(state, project, loaded), _agent_before(state)),
    )
    steps = _agent_calls(state)
    started = time.monotonic()
    stop_at = started + (state.deadline - started) * AGENT_TIME_SHARE
    if state.recheck is not None:
        state.recheck()
    try:
        generation = library.agent_generate(
            state.bounded(steps, stop_at - started),
            agent.messages(question, seed, history=loaded.history, instructions=_instructions(loaded)),
            [tool],
            max_steps=steps,
            max_tokens=steps * limit * 2,
            max_tool_result_chars=int(limit // 3 * compose.CHARS_PER_TOKEN) + 500,
            should_stop=lambda: state.ctx.cancelled or time.monotonic() >= stop_at,
            on_request=state._count,
        )
    except AiServiceError as exc:
        raise _TurnFailed(exc.code) from None
    if state.ctx.cancelled:
        raise JobCancelled(state.result(turn_status="cancelled"))
    state.agent_stop, state.agent_steps, state.agent_searches = (
        generation.stop_reason,
        generation.steps,
        sources.searches,
    )
    state.model = generation.model
    state.prompt_tokens += generation.prompt_tokens
    state.completion_tokens += generation.completion_tokens
    state.estimated = state.estimated or generation.tokens_estimated
    state.passages = len(sources.items)
    if generation.answer is not None:
        state.prompt_version = agent.PROMPT_VERSION
        retry = compose.messages_for(
            "answer",
            request=question,
            sources=sources.items,
            history=loaded.history,
            instructions=_instructions(loaded),
            version=state.prompt_version,
        )
        return _validate(state, retry, sources.items, generation.answer), sources.items
    logger.info("El agente del chat no respondió", extra={"run_id": state.ctx.run_id, "stop": generation.stop_reason})
    if len(sources.items) == len(seed):
        return _generate_and_validate(state, plain, seed, stream=True), seed
    fixed = compose.messages_for(
        "answer",
        request=question,
        sources=[],
        history=loaded.history,
        instructions=_instructions(loaded),
        version=state.prompt_version,
    )
    selection = compose.select_sources(
        [s.passage for s in sources.items],
        budget_tokens=_budget(state, fixed),
        max_passages=len(sources.items),
        redact=_redactor(state),
    )
    fallback = compose.messages_for(
        "answer",
        request=question,
        sources=selection.sources,
        history=loaded.history,
        instructions=_instructions(loaded),
        version=state.prompt_version,
    )
    state.passages = len(selection.sources)
    return _generate_and_validate(state, fallback, selection.sources, stream=True), selection.sources


#: Parte del tiempo que le queda al turno que pueden gastar los embeddings (el resto es para responder).
RERANK_TIME_SHARE: Final = 0.25
RERANK_MAX_SECONDS: Final = 30.0


def _rerank(
    state: _State, project: Project, question: str, passages: list[RetrievedPassage]
) -> tuple[list[RetrievedPassage], str | None]:
    """Reordena ``passages`` (orden de BM25) con embeddings y RRF (fase 15, D2–D5).

    Con la tarea ``embed`` sin destino clasificado, o externo sin que el proyecto lo admita, no se envía nada
    (``rerank_unavailable``). Con destino externo, los pasajes de carpetas «sin IA externa» no se embeben y solo cuentan
    por BM25. Si fallan los embeddings, sigue el orden de BM25 (``rerank_failed``).
    """
    state.rerank = "bm25"
    destination = state.connection.destination_for("embed")
    if destination is None or (destination == "external" and not project.ai_external_allowed):
        return passages, "rerank_unavailable"
    local_only = availability.local_only_filter(project) if destination == "external" else None
    eligible = [i for i, p in enumerate(passages) if local_only is None or not local_only(p.output, p.source)]
    if not eligible:
        return passages, "rerank_unavailable"
    if state.ctx.cancelled:
        raise JobCancelled(state.result(turn_status="cancelled"))
    if state.recheck is not None:
        state.recheck()
    remaining = min(RERANK_MAX_SECONDS, (state.deadline - time.monotonic()) * RERANK_TIME_SHARE)
    if remaining < 1.0:
        return passages, "rerank_failed"
    texts = [question, *(passages[i].text for i in eligible)]
    try:
        result = embeddings.embed_texts(
            state.bounded(1, remaining), state_dir(state.ctx.settings, project.id), texts, on_request=state._count_info
        )
    except AiServiceError as exc:
        logger.warning("Reordenación del chat sin embeddings", extra={"run_id": state.ctx.run_id, "error": exc.code})
        return passages, "rerank_failed"
    state.embed_model = result.model
    state.embedded += result.embedded
    state.embed_reused += result.reused
    query, *vectors = result.vectors
    similarity = {index: rerank.cosine(query, vector) for index, vector in zip(eligible, vectors, strict=False)}
    state.rerank = "embeddings"
    return rerank.fuse(passages, similarity, k=state.ctx.settings.chat_ai_rerank_k), None


def _without_local_only(
    project: Project, state: _State, passages: list[RetrievedPassage]
) -> tuple[list[RetrievedPassage], int]:
    """Con destino externo, quita los pasajes de las carpetas «sin IA externa» y cuenta cuántos."""
    local_only = availability.local_only_filter(project) if state.destination == "external" else None
    if local_only is None:
        return passages, 0
    kept = [p for p in passages if not local_only(p.output, p.source)]
    return kept, len(passages) - len(kept)


def _document_warnings(state: _State, project: Project, doc: DocumentPassages) -> list[str]:
    """Avisos de cobertura de un documento entero (resumir y comparar): truncado al indexar, cobertura desconocida o
    índice en reconstrucción."""
    warnings = ["coverage:truncated"] if doc.truncated else []
    if doc.coverage == "unknown":
        warnings.append("coverage:unknown_coverage")
    if is_building(state_dir(state.ctx.settings, project.id)):
        warnings.append("coverage:updating")
    return warnings


def _document(state: _State, project: Project, loaded: _Loaded, output: str) -> DocumentPassages:
    """Pasajes de un documento del ámbito (resumir y comparar), con la visibilidad y el destino actuales.

    Raises:
        _TurnFailed: No está indexado o ya no está en el ámbito, o es «sin IA externa» con destino externo.
    """
    doc = passage_text(state_dir(state.ctx.settings, project.id), output)
    if doc is None or not loaded.scope.visible(doc.output, doc.source, doc.context_key):
        raise _TurnFailed("chat_document_not_found")
    local_only = availability.local_only_filter(project) if state.destination == "external" else None
    if local_only is not None and local_only(doc.output, doc.source):
        raise _TurnFailed("chat_ai_disabled")
    return doc


# --- resumen --------------------------------------------------------------------------------------------------------


def _summarize(state: _State, project: Project, loaded: _Loaded) -> _Outcome:
    instructions = str(loaded.request.get("text") or "") or "Resume el documento."
    state.phase("retrieve")
    doc = _document(state, project, loaded, str(loaded.request.get("output") or ""))
    warnings = _document_warnings(state, project, doc)
    sections = compose.sections_of(doc.passages)
    if not doc.passages:
        return _Outcome("no_evidence", [], [], None, {}, [*warnings, "no_passages"], generation=doc.generation)
    fixed = compose.messages_for("summarize", request=instructions, sources=[], instructions=_instructions(loaded))
    budget = _budget(state, fixed)
    max_passages = _passage_budget(state)
    groups = compose.plan_groups(doc.passages, budget_tokens=budget, max_passages=max_passages)
    redact = _redactor(state)
    all_sources: dict[str, ContextSource] = {}
    parts: list[list[ClaimView]] = []
    covered: set[str] = set()
    sent: set[str] = set()
    removed = downgraded = 0
    retried = part_partial = False
    gaps: list[str] = []
    # El borrador de cada parte se suma a lo ya validado de las anteriores (fase 15, iteración 3).
    written: list[str] = []
    state.draft = _accumulating(state.draft, written)
    for group in groups:
        selection = compose.select_sources(
            group, budget_tokens=budget, max_passages=max_passages, redact=redact, start=len(all_sources) + 1
        )
        if selection.dropped_budget:
            warnings.append("context_budget")
        if not selection.sources:
            continue
        messages = compose.messages_for(
            "summarize", request=instructions, sources=selection.sources, instructions=_instructions(loaded)
        )
        try:
            checked = _generate_and_validate(state, messages, selection.sources, soft=True, stream=True)
        except _OutOfCalls:
            warnings.append("summary_budget")
            break
        state.passages += len(selection.sources)
        all_sources.update({s.source_id: s for s in selection.sources})
        parts.append(checked.claims)
        written.extend(claim.text[: library.MAX_DRAFT_CHARS] for claim in checked.claims)
        covered.update(s.passage.section or "" for s in selection.sources)
        sent.update(s.passage.passage_id for s in selection.sources)
        # Una parte que el modelo no pudo resumir entera (o que pidió aclaración) deja el resumen parcial.
        part_partial = part_partial or checked.validation.answer.status != "complete"
        removed += checked.removed
        downgraded += checked.downgraded
        retried = retried or checked.retried
        gaps.extend(checked.validation.answer.gaps)
    claims = compose.merge_claims(parts)
    summarized = sum(1 for name in sections if name in covered)
    total = {p.passage_id for p in doc.passages}
    # Puerta 4: la cobertura se mide por pasajes enviados frente a todos los del documento, no por secciones.
    if len(sent & total) < len(total):
        warnings.append("coverage:passages_not_sent")
    status = "partial" if part_partial or removed or compose.has_coverage_warning(warnings) else "complete"
    if not claims:
        status = "partial" if parts else "no_evidence"
    return _Outcome(
        status=status,
        claims=claims,
        gaps=list(dict.fromkeys(gaps)),
        clarification=None,
        sources=all_sources,
        warnings=warnings,
        generation=doc.generation,
        removed=removed,
        downgraded=downgraded,
        retried=retried,
        extra={
            "sections": {"summarized": summarized, "total": len(sections)},
            "passages": {"sent": len(sent & total), "total": len(total)},
            "groups": len(groups),
        },
    )


# --- análisis exhaustivo (F3) ---------------------------------------------------------------------------------------


def _analyze(state: _State, project: Project, loaded: _Loaded) -> _Outcome:
    """Recorre todos los documentos candidatos (:func:`analysis.plan`) por partes y extrae cada elemento con su cita.
    Si se acaban las llamadas o el tiempo, o se cancela, el resultado es parcial con lo recorrido."""
    request = str(loaded.request.get("text") or "")
    state.phase("retrieve")
    local_only = availability.local_only_filter(project) if state.destination == "external" else None
    try:
        status_, documents, excluded = analysis.plan(
            state_dir(state.ctx.settings, project.id),
            request,
            whole_scope=bool(loaded.request.get("whole_scope")),
            visible=loaded.scope.visible,
            local_only=local_only,
        )
    except SearchTooBroadError:
        raise _TurnFailed("search_too_broad") from None
    if status_ != "ready":
        raise _TurnFailed("chat_index_unavailable")
    warnings: list[str] = ["local_only_removed"] if excluded else []
    limit = state.ctx.settings.chat_analysis_max_passages
    kept: list[analysis.Planned] = []
    for planned in documents:
        if sum(p.passages for p in kept) + planned.passages > limit:
            warnings.append("analysis_passages_budget")
            break
        kept.append(planned)
    documents = kept
    fixed = compose.messages_for(
        "analyze", request=request, sources=[], instructions=_instructions(loaded), version=analysis.PROMPT_VERSION
    )
    state.prompt_version = analysis.PROMPT_VERSION
    budget = _budget(state, fixed)
    max_passages = _passage_budget(state)
    redact = _redactor(state)
    all_sources: dict[str, ContextSource] = {}
    parts: list[list[ClaimView]] = []
    removed = downgraded = 0
    retried = stopped = False
    done = passages_sent = passages_total = 0
    generation: str | None = None
    state.phase("analyze")
    for doc_ref in documents:
        if state.ctx.cancelled:
            raise JobCancelled(state.result(turn_status="cancelled"))
        doc = passage_text(state_dir(state.ctx.settings, project.id), doc_ref.output, doc_ref.passage_ids)
        if doc is None or not loaded.scope.visible(doc.output, doc.source, doc.context_key):
            warnings.append("coverage:document_missing")
            continue
        generation = generation or doc.generation
        warnings.extend(_document_warnings(state, project, doc))
        passages_total += len(doc.passages)
        for group in compose.plan_groups(doc.passages, budget_tokens=budget, max_passages=max_passages):
            selection = compose.select_sources(
                group, budget_tokens=budget, max_passages=max_passages, redact=redact, start=len(all_sources) + 1
            )
            if selection.dropped_budget:
                warnings.append("context_budget")
            if not selection.sources:
                continue
            messages = compose.messages_for(
                "analyze",
                request=request,
                sources=selection.sources,
                instructions=_instructions(loaded),
                version=analysis.PROMPT_VERSION,
            )
            try:
                checked = _generate_and_validate(state, messages, selection.sources, soft=True)
            except _OutOfCalls:
                stopped = True
                break
            all_sources.update({s.source_id: s for s in selection.sources})
            passages_sent += len(selection.sources)
            parts.append(checked.claims)
            removed += checked.removed
            downgraded += checked.downgraded
            retried = retried or checked.retried
        if stopped:
            warnings.append("analysis_budget")
            break
        done += 1
        state.ctx.progress("analyze", done, len(documents))
    state.passages = passages_sent
    claims = analysis.merge_elements(parts)
    cited = {sid for claim in claims for sid, _ in claim.citations}
    sources = {sid: source for sid, source in all_sources.items() if sid in cited}
    if passages_sent < passages_total:
        warnings.append("coverage:passages_not_sent")
    warnings = list(dict.fromkeys(warnings))
    status = "partial" if removed or compose.has_coverage_warning(warnings) or stopped else "complete"
    if not claims:
        status = "partial" if stopped else "no_evidence"
    return _Outcome(
        status=status,
        claims=claims,
        gaps=[],
        clarification=None,
        sources=sources,
        warnings=warnings,
        generation=generation,
        removed=removed,
        downgraded=downgraded,
        retried=retried,
        extra={
            "analysis": {
                "documents": {"done": done, "total": len(documents)},
                "passages": {"sent": passages_sent, "total": passages_total},
                "elements": len(claims),
                "local_only_excluded": excluded,
                "whole_scope": bool(loaded.request.get("whole_scope")),
            }
        },
    )


# --- comparación ----------------------------------------------------------------------------------------------------


def _compare(state: _State, project: Project, loaded: _Loaded) -> _Outcome:
    instructions = str(loaded.request.get("text") or "") or "Compara las dos versiones."
    outputs = list(loaded.request.get("outputs") or [])
    if len(outputs) != 2:
        raise _TurnFailed("chat_document_not_found")
    state.phase("retrieve")
    doc_a = _document(state, project, loaded, str(outputs[0]))
    doc_b = _document(state, project, loaded, str(outputs[1]))
    diff = compose.section_diff(doc_a.passages, doc_b.passages)
    warnings = list(
        dict.fromkeys(_document_warnings(state, project, doc_a) + _document_warnings(state, project, doc_b))
    )
    extra: dict[str, Any] = {"diff": diff.summary()}
    if diff.identical:
        status = "partial" if compose.has_coverage_warning(warnings) else "complete"
        return _Outcome(status, [], [], None, {}, [*warnings, "no_differences"], extra, doc_b.generation)
    describe = diff.describe()
    fixed = compose.messages_for(
        "compare", request=instructions, sources=[], extra=describe, instructions=_instructions(loaded)
    )
    budget = _budget(state, fixed)
    max_passages = _passage_budget(state)
    redact = _redactor(state)
    half_tokens, half_passages = budget // 2, max(1, max_passages // 2)
    side_a = compose.select_sources(
        diff.only_a, budget_tokens=half_tokens, max_passages=half_passages, redact=redact, prefix="A"
    )
    side_b = compose.select_sources(
        diff.only_b,
        budget_tokens=budget - side_a.tokens,
        max_passages=max(1, max_passages - len(side_a.sources)),
        redact=redact,
        prefix="B",
    )
    sources = [*side_a.sources, *side_b.sources]
    if not sources:
        raise _TurnFailed(CHAT_MODEL_INCOMPATIBLE)
    if side_a.dropped_budget or side_b.dropped_budget:
        warnings.append("context_budget")
    state.passages = len(sources)
    messages = compose.messages_for(
        "compare", request=instructions, sources=sources, extra=describe, instructions=_instructions(loaded)
    )
    checked = _generate_and_validate(state, messages, sources, compare=True, stream=True)
    result = checked.validation.answer
    status = result.status
    if (checked.other_version or compose.has_coverage_warning(warnings)) and status == "complete":
        status = "partial"
    extra["other_version_removed"] = checked.other_version
    return _Outcome(
        status=status,
        claims=checked.claims,
        gaps=list(result.gaps),
        clarification=result.clarification,
        sources={s.source_id: s for s in sources},
        warnings=warnings,
        extra=extra,
        generation=doc_b.generation,
        removed=checked.removed,
        downgraded=checked.downgraded,
        retried=checked.retried,
    )


_OPERATIONS: Final[dict[str, Callable[[_State, Project, _Loaded], _Outcome]]] = {
    "analyze": _analyze,
    "answer": _answer,
    "summarize": _summarize,
    "compare": _compare,
}


# --- guardar --------------------------------------------------------------------------------------------------------


def _save(ctx: JobContext, loaded: _Loaded, outcome: _Outcome, state: _State) -> tuple[str, str]:
    """Guarda la respuesta en el turno (y solo las fuentes citadas, con su cita), en una transacción corta. Devuelve
    el estado final de la respuesta y el del turno (``partial`` o ``completed``)."""
    warnings = list(dict.fromkeys(outcome.warnings))
    if outcome.removed:
        warnings.append("claims_removed")
    if outcome.retried:
        warnings.append("validation_retry")
    status = compose.final_status(
        outcome.status,
        coverage_warnings=compose.has_coverage_warning(warnings),
        removed=bool(outcome.removed),
    )
    turn_status = "partial" if status == "partial" else "completed"
    reasons = [w.removeprefix("coverage:") for w in warnings if w.startswith("coverage:")]
    reasons += [w for w in warnings if w in compose.COVERAGE_WARNINGS]
    result = {
        "status": status,
        "text": compose.compose_text(
            outcome.claims, gaps=outcome.gaps, clarification=outcome.clarification, status=status
        ),
        "claims": [claim.as_dict() for claim in outcome.claims],
        "gaps": outcome.gaps,
        "clarification": outcome.clarification,
        "warnings": warnings,
        "coverage": "partial" if reasons else "complete",
        "reasons": reasons,
        "excluded": loaded.scope.excluded,
        "superseded_hidden": loaded.scope.superseded_hidden,
        "model": state.model,
        "served_model": state.served_model,
        "destination": state.destination,
        "prompt_version": state.prompt_version,
        "response_format": state.response_format,
        "usage": state.usage(),
        "validation": {"removed": outcome.removed, "downgraded": outcome.downgraded, "retried": outcome.retried},
        "sources_supplied": len(outcome.sources),
        "phases_ms": dict(state.phases),
        "rerank": state.rerank,
        "ai_generated": True,
        **outcome.extra,
    }
    quotes = compose.first_quotes(outcome.claims)
    with ctx.session_factory() as db:
        turn = db.get(ChatTurn, loaded.turn_id)
        # Como en ``_fail``: solo el turno de este run y aún en marcha (no pisa uno cancelado o interrumpido).
        if turn is None or turn.run_id != ctx.run_id or turn.status != "running":
            return status, turn_status
        turn.status = turn_status
        turn.result = result
        turn.draft = None
        turn.generation = outcome.generation
        for ordinal, (source_id, quote) in enumerate(quotes.items(), start=1):
            source = outcome.sources.get(source_id)
            if source is None:
                continue
            passage = source.passage
            db.add(
                ChatTurnSource(
                    turn_id=turn.id,
                    ordinal=ordinal,
                    source_id=source_id,
                    output=passage.output,
                    source=passage.source,
                    context_key=passage.context_key,
                    title=passage.title[:1024],
                    passage_id=passage.passage_id,
                    section=passage.section[:1024],
                    page_numbers=passage.page_numbers,
                    kind=passage.kind,
                    quote=quote[:300],
                    snippet=quote[:600],
                    content_hash=passage.content_hash,
                )
            )
        conversation = db.get(Conversation, turn.conversation_id)
        if conversation is not None:
            conversation.updated_at = utcnow()
        db.commit()
    return status, turn_status


def _fail(ctx: JobContext, turn_id: int, code: str, state: _State) -> None:
    """Guarda el error en el turno si sigue activo (sin respuesta; nunca texto de excepciones)."""
    with ctx.session_factory() as db:
        turn = db.get(ChatTurn, turn_id)
        if turn is None or turn.run_id != ctx.run_id or turn.status not in ("queued", "running"):
            return
        turn.status = "error"
        turn.draft = None
        turn.result = {
            "error_code": code,
            "message": MESSAGES.get(code, MESSAGES["ai_error"]),
            "model": state.model,
            "served_model": state.served_model,
            "destination": state.destination,
            "prompt_version": state.prompt_version,
            "usage": state.usage(),
            "phases_ms": dict(state.phases),
        }
        db.commit()
