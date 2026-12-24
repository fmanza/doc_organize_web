"""Estado de un turno del chat con IA: llamadas, presupuestos, errores y lo leído del turno."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any, Final

from app.domain.chat import answer as compose
from app.domain.chat import availability
from app.domain.chat.answer import ClaimView, ContextSource, TurnOperation
from app.domain.chat.errors import CHAT_MODEL_INCOMPATIBLE
from app.domain.chat.scope import ResolvedScope
from app.domain.runs.results import ChatAnswerResult
from app.integrations.doc_organize import answer as library
from app.integrations.doc_organize.ai import AiConnection, AiServiceError
from app.jobs.context import JobCancelled, JobContext

logger = logging.getLogger(__package__)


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


class _CallPool:
    """Llamadas al modelo que quedan para las partes que van a la vez (:mod:`.parts`)."""

    def __init__(self, available: int) -> None:
        self._available = max(0, available)
        self._lock = threading.Lock()

    @property
    def available(self) -> int:
        return self._available

    def take(self, wanted: int) -> int:
        """Aparta ``wanted`` llamadas o las que queden; devuelve cuántas."""
        with self._lock:
            granted = min(wanted, self._available)
            self._available -= granted
            return granted

    def give(self, unused: int) -> None:
        """Devuelve las apartadas que no se usaron."""
        with self._lock:
            self._available += max(0, unused)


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
    #: Solo en el estado de una parte que va a la vez que otras (:meth:`for_part`): llamadas comunes y aviso de parar.
    pool: _CallPool | None = None
    stop: threading.Event | None = None

    def for_part(self, reserved: int, pool: _CallPool, stop: threading.Event) -> _State:
        """Estado de una parte que va en otro hilo: los mismos controles, sus ``reserved`` llamadas y su propio uso."""
        return replace(
            self,
            max_calls=reserved,
            calls=0,
            prompt_tokens=0,
            completion_tokens=0,
            estimated=False,
            served_model=None,
            response_format=None,
            phases={},
            info_requests=0,
            pool=pool,
            stop=stop,
        )

    def absorb(self, part: _State) -> None:
        """Suma al turno el uso de una parte (:meth:`for_part`)."""
        self.calls += part.calls
        self.info_requests += part.info_requests
        self.prompt_tokens += part.prompt_tokens
        self.completion_tokens += part.completion_tokens
        self.estimated = self.estimated or part.estimated
        if part.response_format is not None:  # respondió el modelo al menos una vez
            self.model, self.served_model = part.model, part.served_model
            self.response_format = part.response_format

    def calls_left(self) -> int:
        """Llamadas que quedan: las propias y, en una parte, las comunes sin reservar."""
        own = max(0, self.max_calls - self.calls)
        return own if self.pool is None else own + self.pool.available

    def _count(self) -> None:
        """Una petición a punto de salir. Una parte sin reserva pide otra a las comunes; si no quedan, no sale."""
        if self.pool is not None and self.calls >= self.max_calls:
            if not self.pool.take(1):
                raise _OutOfCalls()
            self.max_calls += 1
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
        """Cierra el tiempo de la fase anterior y publica el progreso de la nueva. Una parte que va a la vez que otras no
        tiene fases: cuenta en la del turno."""
        if self.pool is not None:
            return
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
        if self.stop is not None and self.stop.is_set():
            raise _OutOfCalls()
        if self.recheck is not None:
            self.recheck()
        remaining_time = self.deadline - time.monotonic()
        if self.calls_left() <= 0 or remaining_time <= 0:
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
                self.bounded(self.calls_left(), remaining_time),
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
