"""Respuestas con citas de la tarea ``answer`` (doc_organize 2.16.0, L-21/L-22, y 3.0.0, G70; chat, fase 13).

Único módulo que importa ``doc_organize.ai.grounding``. Traduce el contrato de la librería (``GroundedAnswer``,
``validate_citations``, ``LlmClient.complete_json``, ``LlmClient.model_info``, ``LlmClient.count_tokens``,
``redact_credentials``) a tipos propios
inmutables, para que el dominio y el worker no dependan de los modelos Pydantic de doc_organize. doc_organize se
importa **dentro** de cada función (G15): la API nunca carga este módulo en caliente.

Firmas verificadas en el wheel 3.0.0 (y sin cambios en 3.4.0, salvo lo que se indica)::

    grounded_answer_schema() -> dict
    validate_citations(answer: GroundedAnswer, passages: Sequence[SourcePassage]) -> CitationReport
    LlmClient.complete_json(task, messages, *, schema, parse, schema_name=None, on_redacted=None, cache=None)
        -> LlmResult(value, model, response_format, usage: LlmUsage(prompt_tokens, completion_tokens), redacted,
                     cached, served_model)
    await LlmClient.model_info(task) -> ModelInfo(task, model, deployments, max_input_tokens, max_output_tokens, ...)
    await LlmClient.count_tokens(task, messages, *, tools=None, schema=None, schema_name=None, call_endpoint=False)
        -> TokenCount(task, model, total_tokens, model_used, tokenizer_type, count_source, redacted)
    redact_credentials(text) -> RedactionResult(text, findings)
    AiResponseError > AiStructuredOutputUnsupportedError(message, *, task, model)  # públicos en 3.1.0 (G71)
    LlmClient.stream_json(task, messages, *, schema, parse, schema_name=None, chunk_timeout_s=None, on_redacted=None)
        -> LlmTextDelta(text)..., LlmJsonEnd(value, model, response_format, usage, served_model, redacted, ...)  # 3.4.0
    parse_partial_json(text) -> Any  # 3.4.0: lo recibido hasta ahora, sin validar

Desde doc_organize 3.1.0 (G71), si la respuesta no es JSON, ``complete_json`` repite **una vez** con el esquema en un
mensaje del sistema y recuerda el modelo; si sigue sin serlo lanza ``AiStructuredOutputUnsupportedError``. Un JSON que
no valida o una respuesta cortada por ``max_tokens`` siguen siendo ``AiResponseError``.

Los errores del servicio se traducen a ``AiServiceError`` (código sin URL ni clave), como en ``ai.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import logging
import threading
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any, Final, Literal
from urllib.parse import urlsplit

import httpx

from app.integrations.doc_organize import ai as _ai
from app.integrations.doc_organize.ai import AiConnection, AiServiceError, _ai_error, ai_settings_for

logger = logging.getLogger(__name__)

TASK: Final = "answer"
#: Longitud máxima de una cita (``doc_organize.ai.grounding.MAX_QUOTE_CHARS``).
MAX_QUOTE_CHARS: Final = 300
#: ``DEFAULT_MAX_TOKENS["answer"]`` de doc_organize 2.16.0 (tope de salida si no se configura otro).
DEFAULT_ANSWER_MAX_TOKENS: Final = 2048
#: Tope de afirmaciones y de citas por afirmación en el esquema enviado: con salida estructurada el modelo no puede
#: pasarse, y así la respuesta cabe en ``DEFAULT_ANSWER_MAX_TOKENS`` (un modelo pequeño ignora el límite del prompt).
MAX_CLAIMS: Final = 8
MAX_CITATIONS_PER_CLAIM: Final = 2

AnswerStatus = Literal["complete", "partial", "no_evidence", "needs_clarification"]
ClaimKind = Literal["documented", "inference"]
SourceKind = Literal["text", "table", "generated", "index", "repeated", "aggregate"]
Outcome = Literal["valid", "downgraded", "removed"]


@dataclass(frozen=True)
class SourceText:
    """Fuente del turno con el **mismo texto** que se envía al modelo (ya redactado)."""

    source_id: str
    text: str
    kind: SourceKind


@dataclass(frozen=True)
class Cite:
    source_id: str
    quote: str | None


@dataclass(frozen=True)
class Statement:
    """Afirmación de la respuesta (``Claim``)."""

    text: str
    kind: ClaimKind
    citations: tuple[Cite, ...] = ()


@dataclass(frozen=True)
class Answer:
    """Respuesta fundamentada (``GroundedAnswer``)."""

    status: AnswerStatus
    claims: tuple[Statement, ...] = ()
    gaps: tuple[str, ...] = ()
    clarification: str | None = None


@dataclass(frozen=True)
class StatementCheck:
    """Resultado de validar una afirmación (``ClaimCheck``)."""

    index: int
    claim: Statement
    outcome: Outcome
    reason: str | None
    valid: tuple[Cite, ...]
    invalid: tuple[tuple[Cite, str], ...]
    result: Statement | None


@dataclass(frozen=True)
class Validation:
    """Resultado de ``validate_citations``: estado propuesto, comprobación por afirmación y respuesta resultante."""

    status: AnswerStatus
    checks: tuple[StatementCheck, ...]
    answer: Answer


class AnswerFormatError(Exception):
    """El modelo respondió, pero no con el JSON pedido (``AiResponseError``). Es un problema del modelo elegido, no del
    servicio: con ``unsupported`` no admite salida estructurada ni con el esquema en el mensaje del sistema
    (``AiStructuredOutputUnsupportedError``, G71: p. ej. un proveedor que ignora ``response_format`` y devuelve
    Markdown); sin él, el JSON no valida o la respuesta se cortó.

    Attributes:
        unsupported: El modelo no admite salida estructurada.
    """

    def __init__(self, *, unsupported: bool = False) -> None:
        super().__init__("El modelo no devolvió el JSON pedido.")
        self.unsupported = unsupported


@dataclass(frozen=True)
class Generation:
    """Una llamada a la tarea ``answer``: la respuesta (sin validar) y lo que se sabe de la llamada."""

    answer: Answer
    model: str
    served_model: str | None
    response_format: str
    prompt_tokens: int | None
    completion_tokens: int | None
    redacted: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class ModelWindow:
    """Capacidades del modelo de ``answer`` según ``/model/info`` (``found=False`` si el proxy no lo dice)."""

    found: bool
    max_input_tokens: int | None = None
    max_output_tokens: int | None = None


#: Ventanas ya consultadas en este proceso: ``(base_url, modelo) -> ModelWindow`` (la consulta cuesta una petición).
_WINDOWS: dict[tuple[str, str], ModelWindow] = {}
#: Proxies que no saben contar tokens en este proceso (``/utils/token_counter`` falló): no se les vuelve a preguntar.
_NO_COUNTER: set[tuple[str, str]] = set()


def clear_window_cache() -> None:
    """Olvida las ventanas consultadas y los proxies sin recuento (tests)."""
    _WINDOWS.clear()
    _NO_COUNTER.clear()


def redact(text: str) -> str:
    """``text`` con las credenciales redactadas, como lo enviará ``complete_json`` (la segunda redacción de la
    librería no cambia «REDACTADO»): se valida contra esta misma representación (§9.2.2)."""
    from doc_organize import redact_credentials

    return str(redact_credentials(text).text)


def answer_schema(max_claims: int = MAX_CLAIMS) -> dict[str, Any]:
    """Esquema JSON de la respuesta (``grounded_answer_schema``), uno nuevo cada vez, con :data:`MAX_CLAIMS`
    afirmaciones y :data:`MAX_CITATIONS_PER_CLAIM` citas por afirmación como mucho."""
    from doc_organize import grounded_answer_schema

    schema = copy.deepcopy(dict(grounded_answer_schema()))
    claims = schema["properties"]["claims"]
    claims["maxItems"] = max_claims
    claims["items"]["properties"]["citations"]["maxItems"] = MAX_CITATIONS_PER_CLAIM
    return schema


def _statement(claim: Any) -> Statement:
    return Statement(
        text=str(claim.text),
        kind=claim.kind,
        citations=tuple(Cite(str(c.source_id), c.quote) for c in claim.citations),
    )


def _answer(value: Any) -> Answer:
    return Answer(
        status=value.status,
        claims=tuple(_statement(claim) for claim in value.claims),
        gaps=tuple(str(gap) for gap in value.gaps),
        clarification=value.clarification,
    )


def _library_answer(answer: Answer) -> Any:
    from doc_organize import Citation, Claim, GroundedAnswer

    return GroundedAnswer(
        status=answer.status,
        claims=[
            Claim(
                text=claim.text,
                kind=claim.kind,
                citations=[Citation(source_id=c.source_id, quote=c.quote) for c in claim.citations],
            )
            for claim in answer.claims
        ],
        gaps=list(answer.gaps),
        clarification=answer.clarification,
    )


def validate(answer: Answer, sources: list[SourceText]) -> Validation:
    """Comprueba las citas de ``answer`` contra ``sources`` (``validate_citations``: pura y determinista).

    Raises:
        ValueError: Dos fuentes con el mismo ``source_id``.
    """
    from doc_organize import SourcePassage, validate_citations

    report = validate_citations(
        _library_answer(answer),
        [SourcePassage(source_id=s.source_id, text=s.text, kind=s.kind) for s in sources],
    )
    checks = tuple(
        StatementCheck(
            index=int(check.index),
            claim=_statement(check.claim),
            outcome=check.outcome,
            reason=check.reason,
            valid=tuple(Cite(str(c.source_id), c.quote) for c in check.valid_citations),
            invalid=tuple(
                (Cite(str(item.citation.source_id), item.citation.quote), str(item.reason))
                for item in check.invalid_citations
            ),
            result=_statement(check.result) if check.result is not None else None,
        )
        for check in report.claims
    )
    return Validation(status=report.status, checks=checks, answer=_answer(report.answer))


def normalize(text: str) -> str:
    """Forma en que se comparan una cita y su fuente (``normalize_citation_text``)."""
    from doc_organize.ai.grounding import normalize_citation_text

    return str(normalize_citation_text(text))


class _CountingTransport(httpx.AsyncBaseTransport):
    """Transporte que avisa de cada petición HTTP real (reintentos de doc_organize y caída a ``json_object``
    incluidos): el presupuesto de llamadas del turno cuenta lo que de verdad sale hacia el proveedor (§15)."""

    def __init__(self, inner: httpx.AsyncBaseTransport, on_request: Callable[[], None]) -> None:
        self._inner = inner
        self._on_request = on_request

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self._on_request()
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def _default_transport(connection: AiConnection) -> httpx.AsyncBaseTransport:
    """El transporte que httpx usaría sin uno explícito, con el proxy HTTP del entorno (``HTTPS_PROXY``/``NO_PROXY``):
    al pasar un transporte propio, httpx deja de leer esas variables por sí mismo."""
    parts = urlsplit(connection.values.get("base_url", ""))
    host = parts.hostname or ""
    proxy = None
    if host and not urllib.request.proxy_bypass(host):
        proxy = urllib.request.getproxies().get(parts.scheme or "https")
    return httpx.AsyncHTTPTransport(proxy=proxy)


def _counted(connection: AiConnection, on_request: Callable[[], None] | None) -> httpx.AsyncBaseTransport | None:
    inner = _ai._transport(connection)
    if on_request is None:
        return inner
    return _CountingTransport(inner or _default_transport(connection), on_request)


def max_output_tokens(connection: AiConnection) -> int:
    """Tope de salida de ``answer`` (el de la tarea en doc_organize)."""
    settings = ai_settings_for(connection)
    value = settings.max_tokens_for(TASK)
    return int(value) if value else DEFAULT_ANSWER_MAX_TOKENS


#: Cada cuánto, como mucho, se entrega el borrador de una respuesta en streaming (segundos).
DRAFT_INTERVAL_SECONDS: Final = 0.5
#: Afirmaciones y caracteres por afirmación que lleva un borrador como mucho.
MAX_DRAFT_CLAIMS: Final = 50
MAX_DRAFT_CHARS: Final = 2000


def draft_claims(received: str) -> list[str]:
    """Texto de las afirmaciones de una respuesta a medias (``parse_partial_json``, doc_organize 3.4.0), en orden y sin
    validar: solo lo que ya es texto, sin citas ni tipos. Vacía si aún no hay ninguna."""
    from doc_organize import parse_partial_json

    partial = parse_partial_json(received)
    claims = partial.get("claims") if isinstance(partial, dict) else None
    if not isinstance(claims, list):
        return []
    texts = [c["text"] for c in claims if isinstance(c, dict) and isinstance(c.get("text"), str) and c["text"].strip()]
    return [text[:MAX_DRAFT_CHARS] for text in texts[:MAX_DRAFT_CLAIMS]]


def generate(
    connection: AiConnection,
    messages: list[dict[str, str]],
    *,
    on_request: Callable[[], None] | None = None,
    on_draft: Callable[[list[str]], None] | None = None,
    max_claims: int = MAX_CLAIMS,
) -> Generation:
    """Una llamada a ``answer`` con salida estructurada (``complete_json`` cae a ``json_object`` si el modelo no la
    admite). Los mensajes se redactan otra vez en la librería si ``redact_credentials``. ``on_request`` se llama en
    cada petición HTTP real (reintentos incluidos).

    Con ``on_draft`` (fase 15, iteración 2) la llamada va en streaming (``stream_json``, doc_organize 3.4.0): la misma
    petición y la misma escalera de formatos, y ``on_draft`` recibe el texto de las afirmaciones según llega, sin
    validar, como mucho cada ``DRAFT_INTERVAL_SECONDS`` y solo si cambió. El resultado es el mismo que sin él.

    Raises:
        AnswerFormatError: La respuesta no es el JSON pedido (G71).
        AiServiceError: Falló la llamada (código sin detalle).
    """
    from doc_organize import (
        AiError,
        AiResponseError,
        AiStructuredOutputUnsupportedError,
        GroundedAnswer,
        LlmClient,
    )

    async def _call() -> Any:
        async with LlmClient(ai_settings_for(connection), transport=_counted(connection, on_request)) as llm:
            if on_draft is not None:
                return await _streamed(llm, on_draft)
            return await llm.complete_json(
                TASK,
                messages,
                schema=answer_schema(max_claims),
                parse=GroundedAnswer.model_validate,
                schema_name="grounded_answer",
            )

    async def _streamed(llm: Any, draft: Callable[[list[str]], None]) -> Any:
        from doc_organize import LlmJsonEnd

        received, last = "", 0.0
        sent: list[str] = []
        stream = llm.stream_json(
            TASK,
            messages,
            schema=answer_schema(max_claims),
            parse=GroundedAnswer.model_validate,
            schema_name="grounded_answer",
        )
        async with contextlib.aclosing(stream) as events:
            async for event in events:
                if isinstance(event, LlmJsonEnd):
                    return event
                received += event.text
                now = time.monotonic()
                if now - last < DRAFT_INTERVAL_SECONDS:
                    continue
                claims = draft_claims(received)
                if claims and claims != sent:
                    draft(claims)
                    sent, last = claims, now
        raise AiResponseError("El stream de answer terminó sin respuesta")  # no ocurre: la librería lanza antes

    try:
        result = asyncio.run(_call())
    except AiResponseError as exc:
        unsupported = isinstance(exc, AiStructuredOutputUnsupportedError)
        logger.warning(
            "El modelo de respuestas no devolvió el JSON pedido", extra={"task": TASK, "unsupported": unsupported}
        )
        raise AnswerFormatError(unsupported=unsupported) from None
    except AiError as exc:
        error = _ai_error(exc)
        logger.warning(
            "Falló la respuesta con IA del chat",
            extra={"task": TASK, "error": error.code, "exc_type": type(exc).__name__},
        )
        raise error from None
    usage = result.usage
    return Generation(
        answer=_answer(result.value),
        model=str(result.model),
        served_model=result.served_model,
        response_format=str(result.response_format),
        prompt_tokens=usage.prompt_tokens,
        completion_tokens=usage.completion_tokens,
        redacted=dict(result.redacted),
    )


def model_window(connection: AiConnection, *, on_request: Callable[[], None] | None = None) -> ModelWindow:
    """Ventana del modelo de ``answer`` según ``/model/info`` (cacheada por proceso; con un subproceso por job, es una
    consulta por turno, que se cuenta con ``on_request``). Sin reintentos y con un plazo corto: no es facturable y, si
    falla, ``found=False`` y quien llama usa el tope del ajuste (``chat_ai_context_tokens``)."""
    from doc_organize import AiError, LlmClient

    key = (connection.values.get("base_url", ""), connection.model_for(TASK))
    cached = _WINDOWS.get(key)
    if cached is not None:
        return cached

    async def _call() -> Any:
        quick = replace(
            connection,
            timeout_s=min(connection.timeout_s, 10.0),
            retries=0,
            rate_limit_retries=0,
            max_retry_wait_s=0.0,
        )
        async with LlmClient(ai_settings_for(quick), transport=_counted(connection, on_request)) as llm:
            return await llm.model_info(TASK)

    try:
        info = asyncio.run(_call())
    except AiError as exc:
        logger.info("Sin capacidades del modelo de answer", extra={"exc_type": type(exc).__name__})
        window = ModelWindow(found=False)
    else:
        window = ModelWindow(
            found=bool(info.found), max_input_tokens=info.max_input_tokens, max_output_tokens=info.max_output_tokens
        )
    _WINDOWS[key] = window
    return window


def count_tokens(
    connection: AiConnection,
    messages: list[dict[str, str]],
    *,
    on_request: Callable[[], None] | None = None,
) -> int | None:
    """Tokens de entrada de la petición de ``answer`` con estos mensajes y el esquema de la respuesta, según
    ``/utils/token_counter`` del proxy (``LlmClient.count_tokens``, doc_organize 3.0.0, G70). No llama al modelo ni es
    facturable: sin reintentos y con un plazo corto, como ``model_window``. ``None`` si el proxy no sabe contar (ruta
    ausente, error o timeout); entonces el proceso no vuelve a preguntarle y quien llama usa la estimación por
    caracteres.
    """
    from doc_organize import AiError, LlmClient

    key = (connection.values.get("base_url", ""), connection.model_for(TASK))
    if key in _NO_COUNTER:
        return None

    async def _call() -> Any:
        quick = replace(
            connection,
            timeout_s=min(connection.timeout_s, 10.0),
            retries=0,
            rate_limit_retries=0,
            max_retry_wait_s=0.0,
        )
        async with LlmClient(ai_settings_for(quick), transport=_counted(connection, on_request)) as llm:
            return await llm.count_tokens(TASK, messages, schema=answer_schema(), schema_name="grounded_answer")

    try:
        count = asyncio.run(_call())
    except (AiError, ValueError) as exc:
        logger.info("Sin recuento de tokens del proxy para answer", extra={"exc_type": type(exc).__name__})
        _NO_COUNTER.add(key)
        return None
    return int(count.total_tokens)


__all__ = [
    "AiServiceError",
    "Answer",
    "Cite",
    "Generation",
    "ModelWindow",
    "SourceText",
    "Statement",
    "StatementCheck",
    "Validation",
]


# --- modo agente (F2) -----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AgentTool:
    """Herramienta de solo lectura del modo agente: nombre, descripción, esquema JSON de los argumentos y la función
    que la ejecuta (devuelve el texto que vuelve al modelo)."""

    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[[dict[str, Any]], str]


@dataclass(frozen=True)
class AgentGeneration:
    """Una ejecución del agente de ``answer``: la respuesta (``None`` si no la dio) y lo que se sabe de ella."""

    answer: Answer | None
    stop_reason: str
    steps: int
    tool_calls: int
    model: str
    prompt_tokens: int
    completion_tokens: int
    tokens_estimated: bool


#: Cada cuánto se mira si el turno se canceló o se le acabó el tiempo mientras el agente trabaja.
AGENT_CANCEL_POLL_SECONDS: Final = 0.5


def agent_generate(
    connection: AiConnection,
    messages: list[dict[str, str]],
    tools: list[AgentTool],
    *,
    max_steps: int,
    max_tokens: int,
    max_tool_result_chars: int,
    should_stop: Callable[[], bool],
    on_request: Callable[[], None] | None = None,
) -> AgentGeneration:
    """El modelo de ``answer`` con herramientas (``AgentRunner``, doc_organize 3.4.0) hasta que responde con
    ``finish`` (el esquema de :func:`answer_schema`) o llega a un tope. ``should_stop`` se consulta en segundo plano y
    cancela el agente (cancelación o tiempo del turno). La respuesta se devuelve sin validar las citas.

    Raises:
        AiServiceError: Falló la llamada (código sin detalle).
    """
    from doc_organize import (
        AgentLimits,
        AgentRunner,
        AiError,
        CancelToken,
        GroundedAnswer,
        LlmClient,
    )
    from doc_organize import AgentTool as LibraryTool

    token = CancelToken()
    stop = threading.Event()

    def _bridge() -> None:
        while not stop.wait(AGENT_CANCEL_POLL_SECONDS):
            if should_stop():
                token.cancel()
                return

    library_tools = [LibraryTool(t.name, t.description, t.parameters, t.handler) for t in tools]
    limits = AgentLimits(
        max_steps=max_steps,
        max_tokens=max_tokens,
        max_tool_calls=max_steps * 3,
        max_tool_result_chars=max_tool_result_chars,
        answer_retries=1,
    )

    async def _run() -> Any:
        async with LlmClient(ai_settings_for(connection), transport=_counted(connection, on_request)) as llm:
            runner = AgentRunner(
                llm,
                library_tools,
                limits=limits,
                answer_schema=answer_schema(),
                parse_answer=GroundedAnswer.model_validate,
                task=TASK,
            )
            return await runner.run(messages, cancel_token=token)

    threading.Thread(target=_bridge, name="dow-chat-agent-cancel", daemon=True).start()
    try:
        run = asyncio.run(_run())
    except AiError as exc:
        error = _ai_error(exc)
        logger.warning(
            "Falló el agente de respuestas del chat",
            extra={"task": TASK, "error": error.code, "exc_type": type(exc).__name__},
        )
        raise error from None
    finally:
        stop.set()
    return AgentGeneration(
        answer=_answer(run.answer) if run.finished and run.answer is not None else None,
        stop_reason=str(run.stop_reason),
        steps=len(run.steps),
        tool_calls=len(run.tool_calls),
        model=connection.model_for(TASK),
        prompt_tokens=int(run.prompt_tokens),
        completion_tokens=int(run.completion_tokens),
        tokens_estimated=any(bool(step.estimated_tokens) for step in run.steps),
    )
