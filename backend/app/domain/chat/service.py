"""Conversaciones y turnos sin IA del chat documental (fase 12; §6, §13; ADR-019 §1.2 y §1.7).

- **Privadas**: solo su autor las ve, dentro de un proyecto al que sigue teniendo acceso (``get_access`` antes de
  nada). A cualquier otro, también al owner del proyecto o a un admin, se le responde 404.
- **Turno síncrono e idempotente**: sin IA, el turno se ejecuta y se guarda en la misma petición; repetir el mismo
  ``client_turn_id`` devuelve el turno guardado.
- **Revalidación al mostrar** (§13): cada vez que se lee un turno se aplican la autorización y la exclusión actuales. Un
  turno que dependa de un documento ahora excluido queda **restringido** completo; una fuente cuyo pasaje cambió se
  marca «versión anterior» y una que ya no está, «no disponible».
- **Garantía del modo sin IA** (§6): nada de este módulo importa ni llama a un modelo. Los turnos con IA (fase 13) los
  encola ``ai_turns`` y los ejecuta el worker; aquí solo se muestran, con la misma revalidación.
- Los logs no llevan el texto de las consultas (§14).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Final, Literal, TypeGuard

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import ChatTurn, ChatTurnSource, Conversation, Project, User, utcnow
from app.domain.chat import structured
from app.domain.chat.errors import (
    ChatDisabledError,
    ChatIndexUnavailableError,
    ConversationNotFoundError,
    TurnNotFoundError,
)
from app.domain.chat.scope import ChatScope, ResolvedScope, ScopeDocument, exclusion_fingerprint, resolve
from app.domain.chat.structured import GroupBy, ListFilter
from app.domain.passages.query import PassageSearchResult, SearchMode, passage_hashes, search_passages
from app.domain.passages.store import in_project
from app.domain.projects import exclusions
from app.domain.projects.exclusions import OutputExclusion
from app.domain.projects.service import state_dir

logger = logging.getLogger(__name__)

DEFAULT_TITLE: Final = "Conversación"
MAX_TITLE: Final = 200
#: Fuentes que guarda un turno de búsqueda (los documentos más relevantes, con su mejor pasaje).
MAX_SOURCES: Final = 20
#: Documentos que guarda la primera página de un listado; el resto, con ``list_items``.
LIST_PAGE: Final = 50
#: Grupos que guarda un recuento (los de más documentos).
MAX_GROUPS: Final = 500
#: Intentos al guardar un turno si otro turno simultáneo toma el mismo número de orden.
SEQ_ATTEMPTS: Final = 3

Operation = Literal["search", "count", "list"]
SourceState = Literal["ok", "changed", "unavailable"]
#: ``completed``/``partial``/``error`` finales; ``queued``/``running`` mientras el worker lo atiende (con IA);
#: ``cancelled`` e ``interrupted`` (el worker se cortó: nunca se presenta como final); ``restricted`` al revalidar.
TurnState = Literal["queued", "running", "completed", "partial", "error", "cancelled", "interrupted", "restricted"]
_STORED_STATES: Final = frozenset({"queued", "running", "completed", "partial", "error", "cancelled", "interrupted"})


def _is_stored_state(value: str) -> TypeGuard[TurnState]:
    return value in _STORED_STATES


#: Operaciones con fuentes guardadas (búsqueda y turnos con IA).
_WITH_SOURCES: Final = frozenset({"search", "answer", "summarize", "compare", "analyze"})


def require_enabled(settings: Settings) -> None:
    """Raises: ChatDisabledError: un admin ha desactivado el chat."""
    if not settings.chat_enabled:
        raise ChatDisabledError("Un administrador ha desactivado el chat en esta instancia.")


# --- conversaciones ------------------------------------------------------------------------------------------------


def list_conversations(
    db: Session, project: Project, user: User, *, q: str | None, limit: int, offset: int
) -> tuple[list[Conversation], int]:
    """Conversaciones del usuario en el proyecto, la más reciente primero; ``q`` busca en el título."""
    where = [Conversation.project_id == project.id, Conversation.owner_id == user.id]
    if q and q.strip():
        where.append(Conversation.title.contains(q.strip(), autoescape=True))
    total = db.scalar(select(func.count()).select_from(Conversation).where(*where)) or 0
    rows = db.scalars(
        select(Conversation)
        .where(*where)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), int(total)


def _title(value: str | None) -> str:
    clean = " ".join((value or "").split())[:MAX_TITLE]
    return clean or DEFAULT_TITLE


def create_conversation(db: Session, project: Project, user: User, title: str | None) -> Conversation:
    conversation = Conversation(project_id=project.id, owner_id=user.id, title=_title(title))
    db.add(conversation)
    db.commit()
    return conversation


def get_conversation(db: Session, project: Project, user: User, conversation_id: int) -> Conversation:
    """Raises: ConversationNotFoundError: no existe, es de otro proyecto o de otro usuario (mismo 404)."""
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or conversation.project_id != project.id or conversation.owner_id != user.id:
        raise ConversationNotFoundError()
    return conversation


def rename_conversation(db: Session, conversation: Conversation, title: str) -> Conversation:
    conversation.title = _title(title)
    conversation.updated_at = utcnow()
    db.commit()
    return conversation


def delete_conversation(db: Session, conversation: Conversation) -> None:
    db.delete(conversation)
    db.commit()


def delete_for_project(db: Session, project_id: int) -> int:
    """Borra las conversaciones del proyecto (``project_delete`` e ``history_clear``: el borrado de proyecto es lógico).
    No confirma: lo hace quien llama, en su transacción."""
    result = db.execute(delete(Conversation).where(Conversation.project_id == project_id))
    return int(getattr(result, "rowcount", 0) or 0)


def purge_expired(db: Session, settings: Settings) -> int:
    """Borra las conversaciones sin actividad desde hace más de ``chat_retention_days`` (0 = nunca)."""
    if settings.chat_retention_days <= 0:
        return 0
    limit = utcnow() - timedelta(days=settings.chat_retention_days)
    result = db.execute(delete(Conversation).where(Conversation.updated_at < limit))
    db.commit()
    purged = int(getattr(result, "rowcount", 0) or 0)
    if purged:
        logger.info("Conversaciones del chat purgadas", extra={"conversations": purged})
    return purged


# --- turnos --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TurnRequest:
    """Lo que pide un turno sin IA. ``text`` y ``search_mode`` para buscar; ``group_by`` para contar; ``list_filter`` y
    ``list_value`` para listar."""

    client_turn_id: str
    operation: Operation
    scope: ChatScope
    text: str | None = None
    search_mode: SearchMode = "auto"
    include_hidden: bool = False
    group_by: GroupBy = "domain"
    list_filter: ListFilter = "all"
    list_value: str | None = None
    #: Asistente usado (fase 14): lo que guarda ``request["assistant"]`` y la versión (``None`` si es inicial).
    assistant: dict[str, Any] | None = None
    assistant_version_id: int | None = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"operation": self.operation, "scope": self.scope.as_dict()}
        if self.operation == "search":
            data.update(text=self.text or "", search_mode=self.search_mode, include_hidden=self.include_hidden)
        elif self.operation == "count":
            data["group_by"] = self.group_by
        else:
            data.update(list_filter=self.list_filter, list_value=self.list_value)
        if self.assistant is not None:
            data["assistant"] = self.assistant
        return data


@dataclass
class SourceView:
    """Fuente ``S<ordinal>`` de un turno, revalidada."""

    ordinal: int
    output: str
    title: str
    section: str
    page_numbers: list[int]
    kind: str
    quote: str
    snippet: str
    passage_id: str
    context_key: str | None
    state: SourceState
    source_id: str | None = None


@dataclass
class TurnView:
    """Turno tal como se muestra ahora. ``restricted``: depende de documentos que ya no se pueden ver (sin resultado
    ni fuentes)."""

    id: int
    seq: int
    client_turn_id: str
    operation: str
    request: dict[str, Any]
    result: dict[str, Any] | None
    state: TurnState
    generation: str | None
    created_at: datetime
    sources: list[SourceView] = field(default_factory=list)
    scope_changed: bool = False
    mode: str = "search"
    run_id: str | None = None


def _suggestions(request: TurnRequest, result: PassageSearchResult) -> list[str]:
    """Reformulaciones deterministas cuando no hay coincidencias (§6); el cliente las traduce."""
    if result.total:
        return []
    found: list[str] = []
    text = request.text or ""
    if request.search_mode == "phrase" or '"' in text:
        found.append("use_words")
    if len(text.split()) > 3:
        found.append("fewer_words")
    if request.scope.filtered or request.scope.folders:
        found.append("remove_filters")
    if request.scope.versions == "current":
        found.append("all_versions")
    if request.scope.corpus == "context":
        found.append("all_converted")
    return found


def _summary(result: PassageSearchResult) -> dict[str, Any] | None:
    summary = result.summary
    if summary is None:
        return None
    return {
        "documents": summary.documents,
        "not_indexed": summary.not_indexed,
        "truncated": summary.truncated,
        "unknown_coverage": summary.unknown_coverage,
        "degraded": summary.degraded,
        "updating": summary.updating,
        "coverage": summary.coverage,
        "reasons": summary.reasons,
    }


def _run_search(
    settings: Settings, project: Project, request: TurnRequest, scope: ResolvedScope
) -> tuple[dict[str, Any], list[ChatTurnSource], str | None]:
    result = search_passages(
        state_dir(settings, project.id),
        request.text or "",
        mode=request.search_mode,
        visible=scope.visible,
        include_hidden=request.include_hidden,
        expected_keys=scope.expected_keys,
        limit=MAX_SOURCES,
        offset=0,
    )
    if result.status != "ready":
        raise ChatIndexUnavailableError(
            "El índice de búsqueda se está creando; prueba en unos minutos."
            if result.status == "building"
            else "Falta actualizar el índice de búsqueda del proyecto («Actualizar índice» en Buscar en el contenido)."
        )
    reasons = list(result.summary.reasons if result.summary else [])
    reasons += ["excluded"] * bool(scope.excluded) + ["superseded_hidden"] * bool(scope.superseded_hidden)
    stored = {
        "documents": result.total,
        "passages": result.total_passages,
        "shown": len(result.hits),
        "summary": _summary(result),
        "excluded": scope.excluded,
        "superseded_hidden": scope.superseded_hidden,
        "coverage": "partial" if reasons else "complete",
        "reasons": reasons,
        "suggestions": _suggestions(request, result),
        "built_at": result.built_at.isoformat() if result.built_at else None,
    }
    sources = [
        ChatTurnSource(
            ordinal=ordinal,
            output=hit.output,
            source=hit.source,
            context_key=hit.context_key,
            title=hit.title[:1024],
            passage_id=hit.passage_id,
            section=hit.section[:1024],
            page_numbers=hit.page_numbers,
            kind=hit.kind,
            quote=hit.quote[:300],
            snippet=hit.snippet[:600],
            content_hash=hit.content_hash,
        )
        for ordinal, hit in enumerate(result.hits, start=1)
    ]
    return stored, sources, result.generation


def _document_item(doc: ScopeDocument) -> dict[str, Any]:
    return {
        "key": doc.key,
        "title": doc.title,
        "folder": doc.folder,
        "path": doc.path,
        "domain": doc.domain,
        "material_type": doc.material_type,
        "material_type_name": doc.material_type_name,
        "is_current": doc.is_current,
    }


def _common(scope: ResolvedScope) -> dict[str, Any]:
    reasons = ["excluded"] * bool(scope.excluded) + ["superseded_hidden"] * bool(scope.superseded_hidden)
    return {
        "excluded": scope.excluded,
        "superseded_hidden": scope.superseded_hidden,
        "coverage": "partial" if reasons else "complete",
        "reasons": reasons,
    }


def _run_count(request: TurnRequest, scope: ResolvedScope) -> dict[str, Any]:
    groups, total = structured.count(scope, request.group_by)
    return {
        "total": total,
        "groups": [{"key": g.key, "label": g.label, "count": g.count} for g in groups[:MAX_GROUPS]],
        "groups_total": len(groups),
        **_common(scope),
    }


def _run_list(request: TurnRequest, scope: ResolvedScope, *, limit: int, offset: int) -> dict[str, Any]:
    documents = structured.matching(scope, request.list_filter, request.list_value)
    return {
        "total": len(documents),
        "items": [_document_item(doc) for doc in documents[offset : offset + limit]],
        "limit": limit,
        "offset": offset,
        **_common(scope),
    }


def create_turn(
    db: Session, settings: Settings, project: Project, conversation: Conversation, request: TurnRequest
) -> TurnView:
    """Ejecuta y guarda un turno sin IA, o devuelve el ya guardado con el mismo ``client_turn_id``.

    Raises:
        ChatScopeEmptyError: Sin contexto (ámbito «contexto», recuentos y listados).
        ChatIndexUnavailableError: No hay índice de pasajes publicado (búsqueda).
        SearchTooBroadError: La búsqueda pasa del tope de tiempo.
        FolderNotInProjectError: Una carpeta del ámbito no es del proyecto.
    """
    existing = _by_client_id(db, conversation, request.client_turn_id)
    if existing is not None:
        return revalidate(db, settings, project, [existing])[0]
    scope = resolve(db, project, request.scope)
    sources: list[ChatTurnSource] = []
    generation = None
    if request.operation == "search":
        result, sources, generation = _run_search(settings, project, request, scope)
    elif request.operation == "count":
        result = _run_count(request, scope)
    else:
        result = _run_list(request, scope, limit=LIST_PAGE, offset=0)
    stored_request = {**request.as_dict(), "fingerprint": scope.fingerprint}
    for attempt in range(SEQ_ATTEMPTS):
        previous = db.scalars(
            select(ChatTurn).where(ChatTurn.conversation_id == conversation.id).order_by(ChatTurn.seq.desc()).limit(1)
        ).first()
        turn = ChatTurn(
            conversation_id=conversation.id,
            seq=(previous.seq + 1) if previous else 1,
            client_turn_id=request.client_turn_id,
            assistant_version_id=request.assistant_version_id,
            mode="search",
            operation=request.operation,
            request=stored_request,
            result=result,
            generation=generation,
            status="completed",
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
                return revalidate(db, settings, project, [existing])[0]
            # Otro turno distinto tomó el mismo ``seq`` a la vez: se recalcula.
            if attempt == SEQ_ATTEMPTS - 1:
                raise
    for source in sources:
        source.turn_id = turn.id
        db.add(source)
    conversation.updated_at = utcnow()
    if conversation.title == DEFAULT_TITLE and request.operation == "search" and request.text:
        conversation.title = _title(request.text)
    db.commit()
    logger.info(
        "Turno del chat",
        extra={"project_id": project.id, "operation": request.operation, "turn_id": turn.id},
    )
    view = revalidate(db, settings, project, [turn])[0]
    view.scope_changed = previous is not None and previous.request.get("scope") != stored_request["scope"]
    return view


def _by_client_id(db: Session, conversation: Conversation, client_turn_id: str) -> ChatTurn | None:
    return db.scalars(
        select(ChatTurn).where(ChatTurn.conversation_id == conversation.id, ChatTurn.client_turn_id == client_turn_id)
    ).first()


def list_turns(
    db: Session, settings: Settings, project: Project, conversation: Conversation, *, limit: int, offset: int
) -> tuple[list[TurnView], int]:
    """Historial (el más antiguo primero), revalidado."""
    total = db.scalar(select(func.count()).select_from(ChatTurn).where(ChatTurn.conversation_id == conversation.id))
    turns = list(
        db.scalars(
            select(ChatTurn)
            .where(ChatTurn.conversation_id == conversation.id)
            .order_by(ChatTurn.seq)
            .limit(limit)
            .offset(offset)
        )
    )
    views = revalidate(db, settings, project, turns)
    previous_scope = None
    if offset and turns:
        before = db.scalars(
            select(ChatTurn)
            .where(ChatTurn.conversation_id == conversation.id, ChatTurn.seq < turns[0].seq)
            .order_by(ChatTurn.seq.desc())
            .limit(1)
        ).first()
        previous_scope = before.request.get("scope") if before else None
    for view in views:
        scope = view.request.get("scope")
        view.scope_changed = previous_scope is not None and scope != previous_scope
        previous_scope = scope
    return views, int(total or 0)


def get_turn(db: Session, conversation: Conversation, turn_id: int) -> ChatTurn:
    """Raises: TurnNotFoundError: no es de esa conversación."""
    turn = db.get(ChatTurn, turn_id)
    if turn is None or turn.conversation_id != conversation.id:
        raise TurnNotFoundError()
    return turn


def list_items(
    db: Session, project: Project, turn: ChatTurn, *, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    """Otra página de un listado, recalculada con el ámbito y la exclusión **actuales** (el total puede cambiar).

    Raises:
        TurnNotFoundError: El turno no es un listado.
        ChatScopeEmptyError: El proyecto ya no tiene contexto.
    """
    if turn.operation != "list":
        raise TurnNotFoundError("Ese turno no es un listado.")
    data = turn.request
    request = TurnRequest(
        client_turn_id=turn.client_turn_id,
        operation="list",
        scope=ChatScope.from_dict(data.get("scope") or {}),
        list_filter=data.get("list_filter", "all"),
        list_value=data.get("list_value"),
    )
    result = _run_list(request, resolve(db, project, request.scope), limit=limit, offset=offset)
    return result["items"], int(result["total"])


# --- revalidación ---------------------------------------------------------------------------------------------------


def revalidate(db: Session, settings: Settings, project: Project, turns: list[ChatTurn]) -> list[TurnView]:
    """Vista de ``turns`` con la autorización y la exclusión **actuales** (§13)."""
    effective = exclusions.effective(db, project)
    fingerprint = exclusion_fingerprint(project, effective)
    excluded = OutputExclusion(project.source_subpaths, effective)
    folders = list(project.source_subpaths)
    turn_ids = [turn.id for turn in turns if turn.operation in _WITH_SOURCES]
    by_turn: dict[int, list[ChatTurnSource]] = {turn_id: [] for turn_id in turn_ids}
    if turn_ids:
        for source in db.scalars(
            select(ChatTurnSource).where(ChatTurnSource.turn_id.in_(turn_ids)).order_by(ChatTurnSource.ordinal)
        ):
            by_turn[source.turn_id].append(source)
    outputs = sorted({source.output for sources in by_turn.values() for source in sources})
    hashes = passage_hashes(state_dir(settings, project.id), outputs) if outputs else {}
    views: list[TurnView] = []
    for turn in turns:
        request = {key: value for key, value in turn.request.items() if key != "fingerprint"}
        view = TurnView(
            id=turn.id,
            seq=turn.seq,
            client_turn_id=turn.client_turn_id,
            operation=turn.operation,
            request=request,
            result=turn.result,
            state=_stored_state(turn),
            generation=turn.generation,
            created_at=turn.created_at,
            mode=turn.mode,
            run_id=turn.run_id,
        )
        if view.state in ("queued", "running", "cancelled", "interrupted") or (view.state == "error" and turn.run_id):
            # Turno con IA sin respuesta: no tiene fuentes ni totales que revalidar.
            views.append(view)
            continue
        if turn.operation in _WITH_SOURCES:
            sources = by_turn.get(turn.id, [])
            # Fuera de las carpetas actuales del proyecto o excluida.
            hidden = any(
                not in_project(s.output, folders) or (not excluded.empty and excluded(s.output, s.source))
                for s in sources
            )
            # Si cambió la exclusión, los totales y el resumen guardados ya no valen (cuentan documentos que quizá ya
            # no se pueden ver): el turno se restringe igual que un recuento o un listado.
            if hidden or turn.request.get("fingerprint") != fingerprint:
                view.state, view.result = "restricted", None
            else:
                view.sources = [_source_view(source, hashes) for source in sources]
        elif turn.request.get("fingerprint") != fingerprint:
            # Recuentos y listados dependen de muchos documentos: si cambió la exclusión, el turno entero se restringe.
            view.state, view.result = "restricted", None
        views.append(view)
    return views


def _stored_state(turn: ChatTurn) -> TurnState:
    """Estado guardado del turno; uno con IA aún activo cuyo run ya no existe (purgado) cuenta como interrumpido."""
    status: TurnState = turn.status if _is_stored_state(turn.status) else "error"
    if status in ("queued", "running") and turn.run_id is None:
        return "interrupted"
    return status


def _source_view(source: ChatTurnSource, hashes: dict[str, dict[str, str]] | None) -> SourceView:
    current = (hashes or {}).get(source.output)
    if current is None:
        state: SourceState = "unavailable"
    elif current.get(source.passage_id) == source.content_hash:
        state = "ok"
    else:
        state = "changed"
    return SourceView(
        ordinal=source.ordinal,
        output=source.output,
        title=source.title,
        section=source.section,
        page_numbers=list(source.page_numbers or []),
        kind=source.kind,
        quote=source.quote,
        snippet=source.snippet,
        passage_id=source.passage_id,
        context_key=source.context_key,
        state=state,
        source_id=source.source_id,
    )
