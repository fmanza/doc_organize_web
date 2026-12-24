"""``summarize``, ``analyze`` y ``compare``: operaciones sobre documentos por secciones."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from app.db.models import Project
from app.domain.chat import analysis, availability
from app.domain.chat import answer as compose
from app.domain.chat.answer import ClaimView, ContextSource
from app.domain.chat.errors import CHAT_MODEL_INCOMPATIBLE
from app.domain.passages.query import DocumentPassages, passage_text
from app.domain.passages.store import is_building
from app.domain.projects.service import state_dir
from app.domain.search.errors import SearchTooBroadError
from app.jobs.context import JobCancelled
from app.jobs.operations.chat.generate import _Checked, _generate_and_validate
from app.jobs.operations.chat.parts import _OrderedDraft, _run_parts
from app.jobs.operations.chat.state import (
    _budget,
    _instructions,
    _Loaded,
    _Outcome,
    _passage_budget,
    _redactor,
    _State,
    _TurnFailed,
)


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


@dataclass(frozen=True)
class _Part:
    """Fuentes de una llamada de un resumen o un análisis, con sus identificadores ya repartidos."""

    index: int
    document: int
    sources: list[ContextSource]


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
    drafts = _OrderedDraft(state.draft) if state.draft is not None else None

    def _parts() -> Iterator[_Part]:
        index, start = 0, 1
        for group in groups:
            selection = compose.select_sources(
                group, budget_tokens=budget, max_passages=max_passages, redact=redact, start=start
            )
            if selection.dropped_budget:
                warnings.append("context_budget")
            if not selection.sources:
                continue
            yield _Part(index, 0, selection.sources)
            index += 1
            start += len(selection.sources)

    def _work(own: _State, part: _Part) -> _Checked:
        messages = compose.messages_for(
            "summarize", request=instructions, sources=part.sources, instructions=_instructions(loaded)
        )
        own.draft = drafts.part(part.index) if drafts is not None else None
        return _generate_and_validate(own, messages, part.sources, soft=True, stream=True)

    parallel = state.ctx.settings.chat_ai_parallel_calls
    if parallel > 1:
        state.phase("generate")
    for part, checked in _run_parts(state, _parts(), _work, parallel=parallel):
        if drafts is not None:
            drafts.finish(part.index, [claim.text for claim in checked.claims] if checked is not None else [])
        if checked is None:
            if "summary_budget" not in warnings:
                warnings.append("summary_budget")
            continue
        state.passages += len(part.sources)
        all_sources.update({s.source_id: s for s in part.sources})
        parts.append(checked.claims)
        covered.update(s.passage.section or "" for s in part.sources)
        sent.update(s.passage.passage_id for s in part.sources)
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


@dataclass
class _Walk:
    """Lo recorrido de los documentos de un análisis."""

    total: int
    done: int = 0
    passages: int = 0
    generation: str | None = None


class _DocumentProgress:
    """Un documento cuenta como recorrido cuando ya se lanzaron todas sus partes y todas acabaron bien."""

    def __init__(self, state: _State, walk: _Walk) -> None:
        self._state = state
        self._walk = walk
        self._pending: dict[int, int] = {}
        self._closed: set[int] = set()

    def launched(self, document: int) -> None:
        self._pending[document] = self._pending.get(document, 0) + 1

    def closed(self, document: int) -> None:
        self._closed.add(document)
        self._settle(document)

    def finished(self, document: int) -> None:
        self._pending[document] -= 1
        self._settle(document)

    def _settle(self, document: int) -> None:
        if document in self._closed and not self._pending.get(document):
            self._walk.done += 1
            self._state.ctx.progress("analyze", self._walk.done, self._walk.total)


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
    passages_sent = 0
    walk = _Walk(total=len(documents))
    progress = _DocumentProgress(state, walk)
    state.phase("analyze")

    def _parts() -> Iterator[_Part]:
        index, start = 0, 1
        for number, doc_ref in enumerate(documents):
            if state.ctx.cancelled:
                raise JobCancelled(state.result(turn_status="cancelled"))
            doc = passage_text(state_dir(state.ctx.settings, project.id), doc_ref.output, doc_ref.passage_ids)
            if doc is None or not loaded.scope.visible(doc.output, doc.source, doc.context_key):
                warnings.append("coverage:document_missing")
                continue
            walk.generation = walk.generation or doc.generation
            warnings.extend(_document_warnings(state, project, doc))
            walk.passages += len(doc.passages)
            for group in compose.plan_groups(doc.passages, budget_tokens=budget, max_passages=max_passages):
                selection = compose.select_sources(
                    group, budget_tokens=budget, max_passages=max_passages, redact=redact, start=start
                )
                if selection.dropped_budget:
                    warnings.append("context_budget")
                if not selection.sources:
                    continue
                progress.launched(number)
                yield _Part(index, number, selection.sources)
                index += 1
                start += len(selection.sources)
            progress.closed(number)

    def _work(own: _State, part: _Part) -> _Checked:
        messages = compose.messages_for(
            "analyze",
            request=request,
            sources=part.sources,
            instructions=_instructions(loaded),
            version=analysis.PROMPT_VERSION,
        )
        return _generate_and_validate(own, messages, part.sources, soft=True)

    parallel = state.ctx.settings.chat_ai_parallel_calls
    for part, checked in _run_parts(state, _parts(), _work, parallel=parallel):
        if checked is None:
            stopped = True
            continue
        all_sources.update({s.source_id: s for s in part.sources})
        passages_sent += len(part.sources)
        parts.append(checked.claims)
        removed += checked.removed
        downgraded += checked.downgraded
        retried = retried or checked.retried
        progress.finished(part.document)
    if stopped:
        warnings.append("analysis_budget")
    state.passages = passages_sent
    claims = analysis.merge_elements(parts)
    cited = {sid for claim in claims for sid, _ in claim.citations}
    sources = {sid: source for sid, source in all_sources.items() if sid in cited}
    if passages_sent < walk.passages:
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
        generation=walk.generation,
        removed=removed,
        downgraded=downgraded,
        retried=retried,
        extra={
            "analysis": {
                "documents": {"done": walk.done, "total": walk.total},
                "passages": {"sent": passages_sent, "total": walk.passages},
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
