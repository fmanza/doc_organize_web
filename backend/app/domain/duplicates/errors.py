"""Errores de dominio de duplicados (Fase 6), con ``code`` estable para el cliente."""

from __future__ import annotations

from app.core.errors import AppError


class DuplicatePreviewRequiredError(AppError):
    """La vista previa de duplicados no existe, no es de este proyecto, no terminó bien o ha caducado."""

    status = 422
    title = "Vista previa de duplicados no válida"
    code = "duplicates_preview_required"


class DedupRulesChangedError(AppError):
    """La búsqueda se hizo con otra versión de las reglas de doc_organize (3.19.1): sus grupos y el documento marcado para
    conservar ya no son los que saldrían ahora."""

    status = 409
    title = "La búsqueda es de una versión anterior"
    code = "dedup_rules_changed"


class GroupNotInPreviewError(AppError):
    """Un grupo enviado no está en la vista previa, o el documento a conservar no es de ese grupo."""

    status = 422
    title = "Grupo no válido"
    code = "group_not_in_preview"


class SourceReadOnlyError(AppError):
    """Mover duplicados saca ficheros del origen: no se puede con una ubicación de solo lectura."""

    status = 422
    title = "La ubicación de origen es de solo lectura"
    code = "location_read_only"


class ExclusionsChangedError(AppError):
    """Las exclusiones del proyecto cambiaron después de la vista previa de duplicados (web 2.7, ADR-017): lo que se
    movería ya no es lo que se vio."""

    status = 409
    title = "Las exclusiones cambiaron después del análisis"
    code = "exclusions_changed"
