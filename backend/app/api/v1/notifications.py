"""``/api/v1/notifications``: avisos del usuario de la sesión (web 3.16). Cada usuario ve solo los suyos."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession
from app.api.v1.schemas.notifications import NotificationOut, NotificationPage, UnreadCountOut
from app.domain.notifications import service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationPage, summary="Listar notificaciones", responses={401: {}})
def list_notifications(
    user: CurrentUser,
    db: DbSession,
    unread: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotificationPage:
    """Las más recientes primero; con ``unread``, solo las sin leer."""
    rows, total = service.list_for(db, user.id, unread=unread, limit=limit, offset=offset)
    return NotificationPage(items=[NotificationOut.model_validate(r) for r in rows], total=total)


@router.get("/unread-count", response_model=UnreadCountOut, summary="Notificaciones sin leer", responses={401: {}})
def unread_count(user: CurrentUser, db: DbSession) -> UnreadCountOut:
    """Cuántas hay sin leer (el cliente lo consulta cada poco)."""
    return UnreadCountOut(unread=service.unread_count(db, user.id))


@router.post(
    "/{notification_id}/read",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Marcar leída",
    responses={401: {}},
)
def mark_read(notification_id: int, user: CurrentUser, db: DbSession) -> None:
    """Marca leída una notificación del usuario; idempotente (una ya leída o ajena no cambia nada)."""
    service.mark_read(db, user.id, notification_id)


@router.post("/read-all", status_code=status.HTTP_204_NO_CONTENT, summary="Marcar todas leídas", responses={401: {}})
def mark_all_read(user: CurrentUser, db: DbSession) -> None:
    """Marca leídas todas las del usuario."""
    service.mark_read(db, user.id)
