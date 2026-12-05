"""Ámbito de un turno del chat (§5): qué documentos entran y qué queda fuera, y por qué.

- **Contexto organizado** (por defecto): los documentos del contexto del proyecto, con filtros de dominio, tipo de
  material, valores de eje y carpeta. **Todos los convertidos** es un ámbito explícito: nunca se pasa de uno a otro en
  silencio.
- **Versiones**: por defecto solo las vigentes (``is_current`` nulo o verdadero: sin grupo cuenta como vigente); las
  sustituidas se cuentan como «versiones no seleccionadas».
- La **exclusión efectiva** del proyecto (ADR-017) se aplica siempre, también al revalidar un turno guardado.

Los metadatos se leen de ``config.db`` en cada turno (no se copian al índice de pasajes).
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ContextDocument, ContextDocumentAxisValue, Project, ProjectContext
from app.domain.chat.errors import ChatScopeEmptyError
from app.domain.documents.service import select_folders
from app.domain.passages.query import VisibleFn
from app.domain.passages.store import context_key, folder_of, in_project
from app.domain.projects import exclusions
from app.domain.projects.exclusions import OutputExclusion

Corpus = Literal["context", "all"]
Versions = Literal["current", "all"]


@dataclass(frozen=True)
class ChatScope:
    """Ámbito pedido. Los valores de una lista se combinan con O; las listas entre sí, con Y."""

    corpus: Corpus = "context"
    versions: Versions = "current"
    folders: tuple[str, ...] = ()
    domains: tuple[str, ...] = ()
    material_types: tuple[str, ...] = ()
    #: Valores de eje ``clave:slug`` (etiquetas y ejes que no organizan).
    axes: tuple[str, ...] = ()

    @property
    def filtered(self) -> bool:
        return bool(self.domains or self.material_types or self.axes)

    def as_dict(self) -> dict[str, Any]:
        return {key: list(value) if isinstance(value, tuple) else value for key, value in asdict(self).items()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChatScope:
        return cls(
            corpus=data.get("corpus", "context"),
            versions=data.get("versions", "current"),
            folders=tuple(data.get("folders") or ()),
            domains=tuple(data.get("domains") or ()),
            material_types=tuple(data.get("material_types") or ()),
            axes=tuple(data.get("axes") or ()),
        )


@dataclass(frozen=True)
class ScopeDocument:
    """Documento del contexto dentro del ámbito (lo justo para contar, listar y filtrar)."""

    seq: int
    key: str
    folder: str
    path: str
    title: str
    domain: str | None
    material_type: str | None
    material_type_name: str | None
    is_current: bool | None
    unclassified_reason: str | None


@dataclass
class ResolvedScope:
    """Ámbito resuelto para un proyecto.

    Attributes:
        visible: Para el índice de pasajes: si una salida entra (carpeta, exclusión, contexto y versiones).
        expected_keys: Claves de contexto que deberían estar indexadas (para contar las que no tienen conversión);
            ``None`` en «todos los convertidos» sin filtros.
        documents: Documentos del contexto del ámbito, en el orden del contexto (vacío sin contexto).
        excluded: Documentos del contexto que cumplen los filtros pero quedan fuera por la exclusión efectiva.
        superseded_hidden: Versiones sustituidas que no entran por pedir solo las vigentes.
        has_context: El proyecto tiene un contexto construido.
        fingerprint: Huella de la exclusión efectiva y las carpetas del proyecto (revalidación de turnos).
    """

    visible: VisibleFn
    expected_keys: set[str] | None
    documents: list[ScopeDocument] = field(default_factory=list)
    excluded: int = 0
    superseded_hidden: int = 0
    has_context: bool = False
    fingerprint: str = ""
    domain_names: dict[str, str] = field(default_factory=dict)


def _nfc(value: str) -> str:
    return unicodedata.normalize("NFC", value)


def exclusion_fingerprint(project: Project, exclusion: exclusions.EffectiveExclusion) -> str:
    payload = json.dumps([exclusion.fingerprint(), sorted(project.source_subpaths)], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _axis_values(db: Session, project_id: int, axes: tuple[str, ...]) -> dict[int, set[str]]:
    if not axes:
        return {}
    pairs = {tuple(value.partition(":")[::2]) for value in axes}
    found: dict[int, set[str]] = {}
    rows = db.execute(
        select(ContextDocumentAxisValue.seq, ContextDocumentAxisValue.axis, ContextDocumentAxisValue.slug).where(
            ContextDocumentAxisValue.project_id == project_id,
            ContextDocumentAxisValue.axis.in_({axis for axis, _ in pairs}),
        )
    )
    for seq, axis, slug in rows:
        if (axis, slug) in pairs:
            found.setdefault(seq, set()).add(axis)
    return found


def resolve(db: Session, project: Project, scope: ChatScope) -> ResolvedScope:
    """Resuelve ``scope`` con la autorización y la exclusión **actuales** del proyecto.

    Raises:
        FolderNotInProjectError: Alguna carpeta no es de origen del proyecto.
        ChatScopeEmptyError: Se pide el contexto organizado y el proyecto aún no lo tiene.
    """
    project_folders = list(project.source_subpaths)
    selected = {folder for value in scope.folders for folder in select_folders(project, value)}
    effective = exclusions.effective(db, project)
    excluded = OutputExclusion(project_folders, effective)
    context = db.get(ProjectContext, project.id)
    if context is None and scope.corpus == "context":
        raise ChatScopeEmptyError(
            "El contexto organizado de este proyecto aún no se ha construido. Elige «Todos los convertidos» o construye "
            "el contexto."
        )
    documents: list[ScopeDocument] = []
    superseded: set[str] = set()
    excluded_count = superseded_hidden = 0
    if context is not None:
        axis_hits = _axis_values(db, project.id, scope.axes)
        wanted_axes = {value.partition(":")[0] for value in scope.axes}
        rows = db.execute(
            select(
                ContextDocument.seq,
                ContextDocument.document_key,
                ContextDocument.folder,
                ContextDocument.path,
                ContextDocument.title,
                ContextDocument.domain_slug,
                ContextDocument.material_type,
                ContextDocument.material_type_name,
                ContextDocument.is_current,
                ContextDocument.unclassified_reason,
            )
            .where(ContextDocument.project_id == project.id)
            .order_by(ContextDocument.seq)
        )
        for seq, key, folder, path, title, domain, material, material_name, current, reason in rows:
            if selected and folder not in selected:
                continue
            if scope.domains and (domain or "") not in scope.domains:
                continue
            if scope.material_types and (material or "") not in scope.material_types:
                continue
            if wanted_axes and axis_hits.get(seq, set()) != wanted_axes:
                continue
            if excluded.excludes_source(folder, path):
                excluded_count += 1
                continue
            doc_key = _nfc(key or context_key(folder, path) or path)
            if current is False:
                superseded.add(doc_key)
                if scope.versions == "current":
                    superseded_hidden += 1
                    continue
            documents.append(
                ScopeDocument(seq, doc_key, folder, path, title, domain, material, material_name, current, reason)
            )
    allowed = {doc.key for doc in documents}
    restricted_to_context = scope.corpus == "context" or scope.filtered
    hide_superseded = scope.versions == "current"

    def visible(output: str, source: str | None, key: str | None) -> bool:
        if not in_project(output, project_folders):
            return False
        if selected and folder_of(output, project_folders) not in selected:
            return False
        if not excluded.empty and excluded(output, source):
            return False
        normalized = _nfc(key) if key else None
        if restricted_to_context:
            return normalized in allowed
        return not (hide_superseded and normalized in superseded)

    return ResolvedScope(
        visible=visible,
        expected_keys=allowed if restricted_to_context else None,
        documents=documents,
        excluded=excluded_count,
        superseded_hidden=superseded_hidden,
        has_context=context is not None,
        fingerprint=exclusion_fingerprint(project, effective),
        domain_names={
            str(d.get("slug")): str(d.get("name") or d.get("slug")) for d in (context.domains if context else [])
        },
    )
