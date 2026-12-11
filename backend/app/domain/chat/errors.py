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


class ChatAiDisabledError(AppError):
    """El modo IA no está disponible en el proyecto (``reason``: ``not_configured``, ``not_classified`` o
    ``external_not_allowed``)."""

    status = 403
    title = "El chat con IA no está disponible"
    code = "chat_ai_disabled"

    def __init__(self, detail: str | None = None, *, reason: str) -> None:
        super().__init__(detail)
        self.reason = reason

    def extensions(self) -> dict[str, object]:
        return {"reason": self.reason}


class ChatTurnActiveError(AppError):
    """Ya hay un turno con IA en cola o en marcha en la conversación."""

    status = 409
    title = "Ya hay una respuesta en curso"
    code = "chat_turn_active"


class ChatTurnConflictError(AppError):
    """El ``client_turn_id`` ya es de un turno de otro modo (con IA frente a sin IA) en la conversación."""

    status = 409
    title = "Ese identificador de turno ya se usó"
    code = "chat_turn_conflict"


class ChatAiBusyError(AppError):
    """El usuario tiene ya ``chat_ai_user_concurrency`` turnos con IA en cola o en marcha."""

    status = 429
    title = "Demasiadas respuestas con IA a la vez"
    code = "chat_ai_busy"


class ChatDocumentNotFoundError(AppError):
    """El documento que se quiere resumir o comparar no está en el ámbito o no está indexado (404 uniforme)."""

    status = 404
    title = "Documento no encontrado en el ámbito"
    code = "chat_document_not_found"


class ChatAnalysisDisabledError(AppError):
    """El análisis exhaustivo (F3) está desactivado en la instancia (``chat_analysis_enabled``)."""

    status = 403
    title = "El análisis exhaustivo no está activado"
    code = "chat_analysis_disabled"


class ChatAnalysisTooLargeError(AppError):
    """El análisis pasa de los topes de documentos o llamadas (``over``), o no tiene documentos que recorrer."""

    status = 422
    title = "El análisis no cabe en el presupuesto"
    code = "chat_analysis_too_large"

    def __init__(self, detail: str | None = None, *, over: list[str]) -> None:
        super().__init__(detail)
        self.over = over

    def extensions(self) -> dict[str, object]:
        return {"over": self.over}


#: Código del turno que termina por incompatibilidad del modelo (truncado silencioso, ventana insuficiente): va en el
#: resultado del turno (``result.error_code``), no como respuesta HTTP.
CHAT_MODEL_INCOMPATIBLE = "chat_model_incompatible"
