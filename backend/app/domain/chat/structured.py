"""Operaciones estructuradas sin IA (§6, §7): recuentos exactos y listados completos sobre el inventario del contexto.

Siempre sobre los documentos del ámbito resuelto (autorización, exclusión efectiva y versiones ya aplicadas). Un
recuento es exacto; un listado devuelve una página y el total, y la interfaz los distingue.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Literal

from app.domain.chat.errors import ChatScopeEmptyError
from app.domain.chat.scope import ResolvedScope, ScopeDocument

GroupBy = Literal["domain", "material_type", "folder", "classification", "version"]
ListFilter = Literal["all", "domain", "material_type", "unclassified"]

#: Grupos de un recuento por estado de clasificación (como en Contexto).
CLASSIFIED: str = "classified"
BELOW_THRESHOLD: str = "below_threshold"
UNCLASSIFIED: str = "unclassified"


@dataclass(frozen=True)
class CountGroup:
    """Un grupo del recuento: ``key`` estable (slug, carpeta o estado; ``""`` = sin valor) y su nombre visible."""

    key: str
    label: str
    count: int


def _require_context(scope: ResolvedScope) -> None:
    if not scope.has_context:
        raise ChatScopeEmptyError(
            "Los recuentos y listados usan el inventario del contexto organizado, que este proyecto aún no tiene."
        )


def _group(doc: ScopeDocument, group_by: GroupBy, scope: ResolvedScope) -> tuple[str, str]:
    if group_by == "domain":
        return doc.domain or "", scope.domain_names.get(doc.domain or "", doc.domain or "")
    if group_by == "material_type":
        return doc.material_type or "", doc.material_type_name or doc.material_type or ""
    if group_by == "folder":
        return doc.folder, doc.folder
    if group_by == "classification":
        if doc.domain:
            return CLASSIFIED, CLASSIFIED
        state = BELOW_THRESHOLD if doc.unclassified_reason == BELOW_THRESHOLD else UNCLASSIFIED
        return state, state
    state = "current" if doc.is_current else "superseded" if doc.is_current is False else "no_group"
    return state, state


def count(scope: ResolvedScope, group_by: GroupBy) -> tuple[list[CountGroup], int]:
    """Grupos (de más a menos documentos; empate por clave) y el total exacto del ámbito.

    Raises:
        ChatScopeEmptyError: El proyecto no tiene contexto.
    """
    _require_context(scope)
    labels: dict[str, str] = {}
    counts: Counter[str] = Counter()
    for doc in scope.documents:
        key, label = _group(doc, group_by, scope)
        labels.setdefault(key, label)
        counts[key] += 1
    result = [CountGroup(key=key, label=labels[key], count=n) for key, n in counts.items()]
    result.sort(key=lambda g: (-g.count, g.key))
    return result, len(scope.documents)


def matching(scope: ResolvedScope, kind: ListFilter, value: str | None) -> list[ScopeDocument]:
    """Documentos del ámbito que cumplen el filtro del listado, en el orden del contexto.

    Raises:
        ChatScopeEmptyError: El proyecto no tiene contexto.
    """
    _require_context(scope)
    if kind == "domain":
        return [doc for doc in scope.documents if (doc.domain or "") == (value or "")]
    if kind == "material_type":
        return [doc for doc in scope.documents if (doc.material_type or "") == (value or "")]
    if kind == "unclassified":
        return [doc for doc in scope.documents if not doc.domain]
    return list(scope.documents)
