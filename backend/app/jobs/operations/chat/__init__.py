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

import time
from collections.abc import Callable
from dataclasses import replace
from typing import Final

from app.db.models import Project
from app.domain.chat import analysis
from app.domain.runs.operations import ChatAnswerParams
from app.domain.runs.results import ChatAnswerResult
from app.jobs.context import JobCancelled, JobContext, JobFailed
from app.jobs.operations.chat.documents import _analyze, _compare, _summarize
from app.jobs.operations.chat.load import _draft_writer, _load, _rechecker
from app.jobs.operations.chat.persist import _fail, _save
from app.jobs.operations.chat.respond import _answer
from app.jobs.operations.chat.state import MESSAGES, _apply_limits, _Loaded, _Outcome, _State, _TurnFailed, logger
from app.jobs.operations.common import require_project
from app.jobs.operations.context import ai_connection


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


_OPERATIONS: Final[dict[str, Callable[[_State, Project, _Loaded], _Outcome]]] = {
    "analyze": _analyze,
    "answer": _answer,
    "summarize": _summarize,
    "compare": _compare,
}
