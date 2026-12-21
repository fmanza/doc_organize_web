"""Errores de la subida de documentos (web 3.17)."""

from __future__ import annotations

from app.core.errors import AppError


class UploadsDisabledError(AppError):
    """Subidas desactivadas en la instancia o en la ubicación de origen del proyecto."""

    status = 403
    title = "Subidas no disponibles"
    code = "uploads_disabled"


class UploadRejectedError(AppError):
    """El fichero no se acepta (nombre o tipo); ``reason`` es el código estable."""

    status = 422
    title = "Fichero no aceptado"
    code = "upload_rejected"

    def __init__(self, reason: str, detail: str | None = None) -> None:
        super().__init__(detail)
        self.reason = reason

    def extensions(self) -> dict[str, object]:
        return {"reason": self.reason}


class UploadTooLargeError(AppError):
    """Pasa del tamaño por fichero o de lo que queda de la cuota del día (del usuario o del proyecto)."""

    status = 413
    title = "Fichero demasiado grande"
    code = "upload_too_large"


class UploadLengthRequiredError(AppError):
    """La petición no dice cuánto ocupa el fichero (``Content-Length``): sin eso no se puede reservar la cuota."""

    status = 411
    title = "Falta el tamaño del fichero"
    code = "upload_length_required"


class UploadTimeoutError(AppError):
    """El navegador dejó de mandar el fichero a medias (se libera su reserva de cuota)."""

    status = 408
    title = "Subida interrumpida"
    code = "upload_timeout"


class UploadQuotaError(AppError):
    """Demasiados ficheros en la subida o cuota del día agotada."""

    status = 429
    title = "Límite de subida"
    code = "upload_quota"


class UploadBatchNotFoundError(AppError):
    """No hay ficheros en cuarentena de esa subida para este usuario."""

    status = 404
    title = "Subida no encontrada"
    code = "upload_batch_not_found"
