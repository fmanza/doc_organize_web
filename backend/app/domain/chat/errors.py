"""Errores del chat documental (RFC 9457 con ``code``)."""

from __future__ import annotations

from app.core.errors import AppError


class ChatDisabledError(AppError):
    """Un admin ha desactivado el chat (``chat_enabled``)."""

    status = 403
    title = "El chat está desactivado"
    code = "chat_disabled"


class ChatScopeEmptyError(AppError):
    """El ámbito pedido no tiene documentos (p. ej. el contexto organizado aún no se ha construido)."""

    status = 422
    title = "El ámbito no tiene documentos"
    code = "chat_scope_empty"


class ChatIndexUnavailableError(AppError):
    """No hay índice de pasajes publicado (falta actualizarlo o se está construyendo)."""

    status = 409
    title = "El índice de búsqueda no está disponible"
    code = "chat_index_unavailable"


class ConversationNotFoundError(AppError):
    """No existe o no es del usuario (404 uniforme: tampoco el owner del proyecto ve las ajenas)."""

    status = 404
    title = "Conversación no encontrada"
    code = "conversation_not_found"


class TurnNotFoundError(AppError):
    """El turno no existe en esa conversación."""

    status = 404
    title = "Turno no encontrado"
    code = "turn_not_found"


class ChatTextRequiredError(AppError):
    """Una búsqueda sin texto."""

    status = 422
    title = "Falta el texto de la búsqueda"
    code = "chat_text_required"
