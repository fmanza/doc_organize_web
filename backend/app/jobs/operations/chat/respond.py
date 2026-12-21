"""``answer``: recuperación, reordenación, agente y respuesta con fuentes."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Final

from app.db.models import Project
from app.domain.chat import agent, availability, rerank
from app.domain.chat import answer as compose
from app.domain.chat.answer import ContextSource
from app.domain.chat.errors import CHAT_MODEL_INCOMPATIBLE
from app.domain.passages.query import RetrievedPassage, retrieve_passages
from app.domain.projects.service import state_dir
from app.domain.search.errors import SearchTooBroadError
from app.integrations.doc_organize import answer as library
from app.integrations.doc_organize import embeddings
from app.integrations.doc_organize.ai import AiServiceError
from app.jobs.context import JobCancelled
from app.jobs.operations.chat.generate import _Checked, _coverage_warnings, _generate_and_validate, _validate
from app.jobs.operations.chat.state import (
    _budget,
    _instructions,
    _Loaded,
    _Outcome,
    _passage_budget,
    _redactor,
    _State,
    _TurnFailed,
    logger,
)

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
