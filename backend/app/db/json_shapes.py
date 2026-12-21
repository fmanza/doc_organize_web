"""Formas de las columnas JSON de ``project_contexts`` que escribe la construcción del contexto.

Solo tipado estático: la base de datos no las valida. Las lecturas que llegan a la API pasan por los esquemas de
``app.api.v1.schemas.context``. Las claves ``NotRequired`` pueden faltar en filas de contextos construidos con versiones
anteriores (las lecturas usan ``.get``). Formas verificadas contra los modelos de doc_organize 3.5.0.
"""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict


class DomainSummary(TypedDict):
    """Un dominio del contexto (``Domain``) sin sus documentos: solo cuántos tiene."""

    slug: str
    name: str
    description: str | None
    status: str
    documents: int


class AxisValueSummary(TypedDict):
    slug: str
    name: str


class AxisSummary(TypedDict):
    """Un eje (``TaxonomyAxis``) sin palabras clave ni ejemplos."""

    key: str
    name: str
    description: NotRequired[str | None]
    multiple: NotRequired[bool]
    organizes: NotRequired[Literal["folder", "subfolder"] | None]
    values: NotRequired[list[AxisValueSummary]]


class ProvenanceSummary(TypedDict):
    """Con qué prompt y modelo se hizo una tarea de IA (``PromptProvenance``)."""

    task: str
    prompt_id: str
    version: str
    source: str
    sha256: NotRequired[str]
    model: str


class DecisionIssueSummary(TypedDict):
    """Una decisión obsoleta o huérfana (``DecisionIssue``)."""

    decision_id: str
    document_key: str
    reason: str
    detail: str | None


class VersionGroupSummary(TypedDict):
    """Un grupo de versiones (``DocumentVersionGroup``)."""

    key: str
    members: list[str]
    versions: list[str]
    current: str
    confirmed: NotRequired[bool]
