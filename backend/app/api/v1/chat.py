"""``/api/v1/projects/{id}/conversations`` y ``/chat/scope``: chat documental (fase 12 sin IA, fase 13 con IA;
ADR-019, ADR-020).

Cualquier miembro del proyecto (``viewer``) usa el chat; las conversaciones son **privadas** de su autor (404 a
cualquier otro). Con ``chat_enabled`` desactivado, todo responde ``chat_disabled`` (403). Nada aquí llama a un modelo:
los turnos con IA se encolan (202) y los ejecuta el ``worker-chat``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Query, Response, status
from pydantic import ValidationError
from sqlalchemy import select

from app.api.deps import Context, CurrentUser, DbSession, SettingsDep
from app.api.v1.listing import LimitQuery, OffsetQuery
from app.api.v1.schemas.chat import (
    SEARCH_TEXT_MAX,
    AiTurnOut,
    AnalysisCreate,
    AnalysisDocumentOut,
    AnalysisEstimateOut,
    AnalysisIn,
    ChatAiOut,
    ChatScopeOptions,
    ConversationCreate,
    ConversationOut,
    ConversationPage,
    ConversationUpdate,
    ListItemOut,
    ListItemPage,
    ScopeAxisOut,
    ScopeOptionOut,
    SourceOut,
    TurnCreate,
    TurnDraftOut,
    TurnOut,
    TurnPage,
)
from app.core.config import Settings
from app.db.models import ContextDocumentAxisValue, Project, ProjectContext, User
from app.domain.chat import ai_turns, assistant_specs, assistants, availability
from app.domain.chat import service as chat
from app.domain.chat.ai_turns import AiTurnRequest
from app.domain.chat.answer import TurnOperation
from app.domain.chat.errors import ChatTextRequiredError
from app.domain.chat.scope import ChatScope, resolve
from app.domain.chat.service import Operation, TurnRequest, TurnView
from app.domain.passages.store import current_generation, is_building
from app.domain.projects import service as projects
from app.domain.projects.service import state_dir

router = APIRouter(prefix="/projects", tags=["chat"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"description": "No autenticado"},
    403: {"description": "Chat desactivado por un administrador (chat_disabled)"},
    404: {"description": "Proyecto o conversación no encontrados (o sin acceso: las conversaciones son privadas)"},
}


def _project(db: DbSession, settings: Settings, project_id: int, user: User) -> Project:
    """Proyecto visible para ``user`` (cualquier rol) con el chat activado: autorización antes que nada."""
    access = projects.get_access(db, project_id, user)
    chat.require_enabled(settings)
    return access.project


def _ai_out(view: TurnView) -> AiTurnOut | None:
    """Resultado tipado de un turno con IA (``None`` sin IA, restringido o aún sin resultado que no valide)."""
    if view.mode != "ai" or not view.result:
        return None
    try:
        return AiTurnOut.model_validate(view.result)
    except ValidationError:
        return AiTurnOut(error_code=str(view.result.get("error_code") or "") or None)


def _turn_out(view: TurnView) -> TurnOut:
    return TurnOut(
        id=view.id,
        seq=view.seq,
        client_turn_id=view.client_turn_id,
        operation=view.operation,
        mode="ai" if view.mode == "ai" else "search",
        request=view.request,
        result=view.result,
        state=view.state,
        run_id=view.run_id,
        ai=_ai_out(view),
        generation=view.generation,
        created_at=view.created_at,
        sources=[SourceOut.model_validate(source, from_attributes=True) for source in view.sources],
        scope_changed=view.scope_changed,
    )


@router.get(
    "/{project_id}/conversations", response_model=ConversationPage, summary="Mis conversaciones", responses=_ERRORS
)
def list_conversations(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    q: Annotated[str | None, Query(max_length=200, description="Busca en el título")] = None,
    limit: LimitQuery = 50,
    offset: OffsetQuery = 0,
) -> ConversationPage:
    """Conversaciones del usuario en el proyecto, la de actividad más reciente primero."""
    project = _project(db, settings, project_id, user)
    rows, total = chat.list_conversations(db, project, user, q=q, limit=limit, offset=offset)
    return ConversationPage(items=[ConversationOut.model_validate(row) for row in rows], total=total)


@router.post(
    "/{project_id}/conversations",
    response_model=ConversationOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una conversación",
    responses=_ERRORS,
)
def create_conversation(
    project_id: int, body: ConversationCreate, user: CurrentUser, db: DbSession, settings: SettingsDep
) -> ConversationOut:
    project = _project(db, settings, project_id, user)
    return ConversationOut.model_validate(chat.create_conversation(db, project, user, body.title))


@router.get(
    "/{project_id}/conversations/{conversation_id}",
    response_model=ConversationOut,
    summary="Ver una conversación",
    responses=_ERRORS,
)
def get_conversation(
    project_id: int, conversation_id: int, user: CurrentUser, db: DbSession, settings: SettingsDep
) -> ConversationOut:
    project = _project(db, settings, project_id, user)
    return ConversationOut.model_validate(chat.get_conversation(db, project, user, conversation_id))


@router.patch(
    "/{project_id}/conversations/{conversation_id}",
    response_model=ConversationOut,
    summary="Renombrar una conversación",
    responses=_ERRORS,
)
def rename_conversation(
    project_id: int,
    conversation_id: int,
    body: ConversationUpdate,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
) -> ConversationOut:
    project = _project(db, settings, project_id, user)
    conversation = chat.get_conversation(db, project, user, conversation_id)
    return ConversationOut.model_validate(chat.rename_conversation(db, conversation, body.title))


@router.delete(
    "/{project_id}/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borrar una conversación",
    responses=_ERRORS,
)
def delete_conversation(
    project_id: int, conversation_id: int, user: CurrentUser, db: DbSession, settings: SettingsDep
) -> Response:
    """Borra la conversación con sus turnos y fuentes (no recupera lo que ya se haya copiado o descargado)."""
    project = _project(db, settings, project_id, user)
    chat.delete_conversation(db, chat.get_conversation(db, project, user, conversation_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{project_id}/conversations/{conversation_id}/turns",
    response_model=TurnPage,
    summary="Historial de una conversación",
    responses=_ERRORS,
)
def list_turns(
    project_id: int,
    conversation_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    limit: LimitQuery = 50,
    offset: OffsetQuery = 0,
) -> TurnPage:
    """Turnos del más antiguo al más reciente, revalidados con la autorización y la exclusión actuales."""
    project = _project(db, settings, project_id, user)
    conversation = chat.get_conversation(db, project, user, conversation_id)
    views, total = chat.list_turns(db, settings, project, conversation, limit=limit, offset=offset)
    return TurnPage(items=[_turn_out(view) for view in views], total=total)


@router.post(
    "/{project_id}/conversations/{conversation_id}/turns",
    response_model=TurnOut,
    status_code=status.HTTP_201_CREATED,
    summary="Buscar, contar o listar sin IA, o preguntar, resumir o comparar con IA",
    responses={
        **_ERRORS,
        202: {"description": "Turno con IA encolado (queued) con su run_id", "model": TurnOut},
        403: {
            "description": (
                "Chat desactivado (chat_disabled) o modo IA no disponible (chat_ai_disabled, con reason: "
                "not_configured, not_classified, external_not_allowed o local_only_folder)"
            )
        },
        404: {
            "description": "Proyecto, conversación o documento a resumir o comparar no encontrados "
            "(conversation_not_found, chat_document_not_found)"
        },
        409: {
            "description": (
                "No hay índice de búsqueda publicado (chat_index_unavailable), ya hay un turno con IA en curso en la "
                "conversación (chat_turn_active) o el client_turn_id ya es de un turno del otro modo "
                "(chat_turn_conflict)"
            )
        },
        422: {
            "description": (
                "Ámbito sin documentos (chat_scope_empty), búsqueda demasiado amplia (search_too_broad), carpeta "
                "ajena (folder_not_saved) o datos no válidos"
            )
        },
        429: {"description": "Demasiados turnos con IA en curso del usuario (chat_ai_busy)"},
    },
)
def create_turn(
    project_id: int,
    conversation_id: int,
    body: TurnCreate,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    ctx: Context,
    response: Response,
) -> TurnOut:
    """Sin IA, ejecuta el turno en la misma petición y lo guarda (201). Con IA (``answer``, ``summarize``,
    ``compare``), lo encola y responde 202 con el turno ``queued`` y su ``run_id``. Repetir el mismo ``client_turn_id``
    devuelve el guardado."""
    project = _project(db, settings, project_id, user)
    conversation = chat.get_conversation(db, project, user, conversation_id)
    scope = ChatScope(
        corpus=body.scope.corpus,
        versions=body.scope.versions,
        folders=tuple(body.scope.folders),
        domains=tuple(body.scope.domains),
        material_types=tuple(body.scope.material_types),
        axes=tuple(body.scope.axes),
    )
    is_ai = body.operation in ("answer", "summarize", "compare")
    ai_turns.check_client_turn(db, conversation, body.client_turn_id, ai=is_ai)
    text, output = body.text, body.output
    outputs = (body.outputs[0], body.outputs[1]) if body.outputs else None
    applied: assistants.AppliedAssistant | None = None
    if body.assistant is not None:
        applied = assistants.apply(
            db,
            projects.get_access(db, project_id, user),
            user,
            body.assistant.ref,
            body.assistant.version,
            body.assistant.variables,
            operation=body.operation,
            text=body.text,
        )
        text, output, outputs = applied.text, applied.output or output, applied.outputs or outputs
        if body.operation == "search" and text and len(text) > SEARCH_TEXT_MAX:
            raise assistant_specs.AssistantVariableError(
                f"La búsqueda resultante pasa de {SEARCH_TEXT_MAX} caracteres."
            )
    assistant_data = applied.as_request() if applied else None
    assistant_version_id = applied.version_id if applied else None
    if is_ai:
        if body.operation == "answer" and not (text or "").strip():
            raise ChatTextRequiredError("Escribe tu pregunta.")
        if body.operation == "summarize" and not output:
            raise assistant_specs.AssistantVariableError("Falta el documento que resumir.")
        if body.operation == "compare" and (not outputs or outputs[0] == outputs[1]):
            raise assistant_specs.AssistantVariableError("Para comparar hacen falta dos documentos distintos.")
        ai_request = AiTurnRequest(
            client_turn_id=body.client_turn_id,
            operation=cast(TurnOperation, body.operation),
            scope=scope,
            text=(text or "").strip() or None,
            output=output,
            outputs=outputs,
            assistant=assistant_data,
            assistant_version_id=assistant_version_id,
        )
        turn, _ = ai_turns.create(db, settings, project, conversation, ai_request, actor=user, ctx=ctx)
        response.status_code = status.HTTP_202_ACCEPTED
        return _turn_out(chat.revalidate(db, settings, project, [turn])[0])
    request = TurnRequest(
        client_turn_id=body.client_turn_id,
        operation=cast(Operation, body.operation),
        scope=scope,
        text=text,
        search_mode=body.search_mode,
        include_hidden=body.include_hidden,
        group_by=body.group_by,
        list_filter=body.list_filter,
        list_value=body.list_value,
        assistant=assistant_data,
        assistant_version_id=assistant_version_id,
    )
    if body.operation == "search" and not (text or "").strip():
        raise ChatTextRequiredError("Escribe qué quieres buscar.")
    return _turn_out(chat.create_turn(db, settings, project, conversation, request))


@router.get(
    "/{project_id}/conversations/{conversation_id}/turns/{turn_id}/items",
    response_model=ListItemPage,
    summary="Otra página de un listado",
    responses={**_ERRORS, 422: {"description": "El proyecto ya no tiene contexto (chat_scope_empty)"}},
)
def list_turn_items(
    project_id: int,
    conversation_id: int,
    turn_id: int,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    limit: LimitQuery = 50,
    offset: OffsetQuery = 0,
) -> ListItemPage:
    """Página del listado de un turno, recalculada con el ámbito y la exclusión actuales."""
    project = _project(db, settings, project_id, user)
    conversation = chat.get_conversation(db, project, user, conversation_id)
    items, total = chat.list_items(db, project, chat.get_turn(db, conversation, turn_id), limit=limit, offset=offset)
    return ListItemPage(items=[ListItemOut.model_validate(item) for item in items], total=total)


@router.get(
    "/{project_id}/conversations/{conversation_id}/turns/{turn_id}/draft",
    response_model=TurnDraftOut,
    summary="Borrador sin verificar de un turno con IA en curso",
    responses=_ERRORS,
)
def get_turn_draft(
    project_id: int, conversation_id: int, turn_id: int, user: CurrentUser, db: DbSession, settings: SettingsDep
) -> TurnDraftOut:
    """Lo que el modelo lleva escrito de la respuesta, **sin verificar** (``chat_ai_stream``). Privado como la
    conversación: no va por los eventos del run, que ve cualquier miembro del proyecto."""
    project = _project(db, settings, project_id, user)
    turn = chat.get_turn(db, chat.get_conversation(db, project, user, conversation_id), turn_id)
    claims = (turn.draft or {}).get("claims") if turn.status == "running" else None
    return TurnDraftOut(
        state=cast(Any, turn.status),
        claims=[claim for claim in claims if isinstance(claim, str)] if isinstance(claims, list) else [],
    )


@router.get(
    "/{project_id}/chat/scope", response_model=ChatScopeOptions, summary="Opciones del ámbito", responses=_ERRORS
)
def scope_options(project_id: int, user: CurrentUser, db: DbSession, settings: SettingsDep) -> ChatScopeOptions:
    """Carpetas, dominios, tipos de material y ejes del contexto (con documentos visibles por valor) y estado del
    índice de pasajes."""
    project = _project(db, settings, project_id, user)
    state = state_dir(settings, project.id)
    generation = current_generation(state)
    building = is_building(state)
    context = db.get(ProjectContext, project.id)
    domains: list[ScopeOptionOut] = []
    materials: list[ScopeOptionOut] = []
    axes: list[ScopeAxisOut] = []
    if context is not None:
        resolved = resolve(db, project, ChatScope(versions="all"))
        domain_counts: dict[str, int] = {}
        material_counts: dict[str, tuple[str, int]] = {}
        for doc in resolved.documents:
            domain_counts[doc.domain or ""] = domain_counts.get(doc.domain or "", 0) + 1
            name, n = material_counts.get(doc.material_type or "", (doc.material_type_name or "", 0))
            material_counts[doc.material_type or ""] = (name, n + 1)
        domains = [
            ScopeOptionOut(key=slug, label=resolved.domain_names.get(slug, slug), documents=n)
            for slug, n in sorted(domain_counts.items())
        ]
        materials = [
            ScopeOptionOut(key=slug, label=name or slug, documents=n)
            for slug, (name, n) in sorted(material_counts.items())
        ]
        # Sobre los documentos del ámbito (exclusión efectiva aplicada), como los de dominio y tipo: los excluidos no
        # cuentan ni se delatan por el recuento.
        visible_seqs = {doc.seq for doc in resolved.documents}
        counts: dict[tuple[str, str], int] = {}
        for seq, axis_key, slug in db.execute(
            select(ContextDocumentAxisValue.seq, ContextDocumentAxisValue.axis, ContextDocumentAxisValue.slug).where(
                ContextDocumentAxisValue.project_id == project.id
            )
        ):
            if seq in visible_seqs:
                counts[(axis_key, slug)] = counts.get((axis_key, slug), 0) + 1
        organizing = {"domain", "material_type"}
        for axis in context.taxonomy_axes or []:
            key = str(axis.get("key") or "")
            if not key or key in organizing or axis.get("organizes"):
                continue
            values = [
                ScopeOptionOut(
                    key=str(v.get("slug")),
                    label=str(v.get("name") or v.get("slug")),
                    documents=counts.get((key, str(v.get("slug"))), 0),
                )
                for v in axis.get("values") or []
                if v.get("slug")
            ]
            axes.append(ScopeAxisOut(key=key, name=str(axis.get("name") or key), values=values))
    indexed_at = datetime.fromtimestamp(generation.stat().st_mtime, tz=UTC) if generation is not None else None
    found = availability.for_project(db, settings, project)
    return ChatScopeOptions(
        has_context=context is not None,
        folders=sorted(project.source_subpaths, key=str.casefold),
        domains=domains,
        material_types=materials,
        axes=axes,
        index_status="ready" if generation is not None else "building" if building else "missing",
        indexed_at=indexed_at,
        updating=building,
        ai=ChatAiOut(
            available=found.available,
            reason=found.reason,
            model=found.model,
            destination=found.destination,
            max_passages=settings.chat_ai_max_passages,
            stream=settings.chat_ai_stream,
            local_only_folders=len(project.ai_local_only_folders or []),
            analysis_enabled=settings.chat_analysis_enabled,
        ),
    )


# --- análisis exhaustivo (F3) ---------------------------------------------------------------------------------------

#: Documentos que la estimación lista como mucho (el total va en ``documents``).
ESTIMATE_ITEMS = 200

_ANALYSIS_ERRORS: dict[int | str, dict[str, Any]] = {
    **_ERRORS,
    403: {
        "description": "Chat desactivado (chat_disabled), análisis desactivado (chat_analysis_disabled) o modo IA no "
        "disponible (chat_ai_disabled)"
    },
    409: {"description": "No hay índice de búsqueda publicado (chat_index_unavailable)"},
    422: {
        "description": "Ámbito sin documentos (chat_scope_empty), búsqueda demasiado amplia (search_too_broad) o "
        "datos no válidos"
    },
}


def _scope_of(body: AnalysisIn) -> ChatScope:
    return ChatScope(
        corpus=body.scope.corpus,
        versions=body.scope.versions,
        folders=tuple(body.scope.folders),
        domains=tuple(body.scope.domains),
        material_types=tuple(body.scope.material_types),
        axes=tuple(body.scope.axes),
    )


@router.post(
    "/{project_id}/conversations/{conversation_id}/analysis/estimate",
    response_model=AnalysisEstimateOut,
    summary="Estimar un análisis exhaustivo (sin IA)",
    responses=_ANALYSIS_ERRORS,
)
def estimate_analysis(
    project_id: int,
    conversation_id: int,
    body: AnalysisIn,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
) -> AnalysisEstimateOut:
    """Documentos, pasajes, llamadas, tokens y tiempo que costaría analizar ``text`` en el ámbito, adónde saldría el
    texto y qué se queda fuera. No llama al modelo ni guarda nada."""
    project = _project(db, settings, project_id, user)
    chat.get_conversation(db, project, user, conversation_id)
    found = ai_turns.require_available(db, settings, project)
    estimated = ai_turns.analysis_estimate(
        db, settings, project, _scope_of(body), body.text, whole_scope=body.whole_scope, found=found
    )
    return AnalysisEstimateOut(
        can_run=estimated.can_run,
        documents=len(estimated.documents),
        passages=estimated.passages,
        calls=estimated.calls,
        prompt_tokens=estimated.prompt_tokens,
        seconds=estimated.seconds,
        destination=found.destination,
        local_only_excluded=estimated.local_only_excluded,
        truncated=estimated.truncated,
        unknown_coverage=estimated.unknown_coverage,
        over=estimated.over,
        max_passages=settings.chat_analysis_max_passages,
        max_calls=settings.chat_analysis_max_calls,
        items=[
            AnalysisDocumentOut(output=d.output, title=d.document.title, passages=d.passages)
            for d in estimated.documents[:ESTIMATE_ITEMS]
        ],
    )


@router.post(
    "/{project_id}/conversations/{conversation_id}/analysis",
    response_model=TurnOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar un análisis exhaustivo",
    responses={
        **_ANALYSIS_ERRORS,
        409: {
            "description": "Sin índice publicado (chat_index_unavailable), turno con IA en curso (chat_turn_active) o "
            "client_turn_id de otro modo (chat_turn_conflict)"
        },
        422: {
            "description": "Pasa de los topes o no tiene documentos (chat_analysis_too_large, con over), ámbito sin "
            "documentos (chat_scope_empty) o búsqueda demasiado amplia (search_too_broad)"
        },
        429: {"description": "Demasiados turnos con IA en curso del usuario (chat_ai_busy)"},
    },
)
def create_analysis(
    project_id: int,
    conversation_id: int,
    body: AnalysisCreate,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    ctx: Context,
) -> TurnOut:
    """Encola el análisis como un turno con IA (``operation=analyze``, cola ``analysis``): el resultado se guarda en la
    conversación, privado de su autor, con cada elemento citado. Repetir el ``client_turn_id`` devuelve el guardado."""
    project = _project(db, settings, project_id, user)
    conversation = chat.get_conversation(db, project, user, conversation_id)
    ai_turns.check_client_turn(db, conversation, body.client_turn_id, ai=True)
    request = AiTurnRequest(
        client_turn_id=body.client_turn_id,
        operation="analyze",
        scope=_scope_of(body),
        text=body.text.strip(),
        whole_scope=body.whole_scope,
    )
    turn, _ = ai_turns.create(db, settings, project, conversation, request, actor=user, ctx=ctx)
    return _turn_out(chat.revalidate(db, settings, project, [turn])[0])
