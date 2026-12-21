"""Guardado del turno terminado o fallido."""

from __future__ import annotations

from app.db.models import ChatTurn, ChatTurnSource, Conversation, utcnow
from app.domain.chat import answer as compose
from app.jobs.context import JobContext
from app.jobs.operations.chat.state import MESSAGES, _Loaded, _Outcome, _State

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
