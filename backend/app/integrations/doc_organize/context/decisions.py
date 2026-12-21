"""Decisiones de clasificación del usuario (``ClassificationDecisionStore``)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from app.integrations.doc_organize.context.requests import DecisionInvalidError


def decisions_file(output_root: Path) -> Path:
    """``<raíz>/.doc_organize/decisions.json``: decisiones de personas del proyecto (``DECISIONS_FILE``, F6)."""
    from doc_organize import DECISIONS_FILE

    return Path(Path(output_root) / Path(str(DECISIONS_FILE)))


def _decision_dict(decision: Any) -> dict[str, Any]:
    return dict(decision.model_dump(mode="json"))


def load_decisions(output_root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Decisiones vigentes y el historial de revocadas (``ClassificationDecisionStore``)."""
    from doc_organize import ClassificationDecisionStore

    store = ClassificationDecisionStore(output_root)
    try:
        active = asyncio.run(store.load())
        revoked = asyncio.run(store.revoked())
    except (AttributeError, TypeError) as exc:
        # ``ClassificationDecisionStore`` hace ``json.loads(...).get(...)``: un ``decisions.json`` que no es un objeto
        # (``[]``, ``null``) da AttributeError/TypeError. Se trata como fichero no válido, igual que un JSON roto.
        raise ValueError("decisions.json no es un objeto JSON") from exc
    return [_decision_dict(d) for d in active], [_decision_dict(d) for d in revoked]


def add_decision(
    output_root: Path,
    *,
    document_key: str,
    action: str,
    axes: dict[str, list[str]],
    author: str,
    reason: str | None,
    source_sha256: str | None,
) -> dict[str, Any]:
    """Guarda una decisión (``ClassificationDecisionStore.add``: escritura atómica y con bloqueo; sustituye a las que
    decidían lo mismo, que pasan al historial).

    Raises:
        DecisionInvalidError: doc_organize no la acepta (p. ej. ``set_axis`` con más de un eje).
    """
    from doc_organize import ClassificationDecision, ClassificationDecisionStore
    from pydantic import ValidationError

    try:
        decision = ClassificationDecision(
            document_key=document_key,
            action=action,
            axes=axes,
            author=author,
            reason=reason,
            source_sha256=source_sha256,
        )
    except ValidationError as exc:
        raise DecisionInvalidError(str(exc.errors()[0].get("msg", "decisión no válida"))) from None
    return _decision_dict(asyncio.run(ClassificationDecisionStore(output_root).add(decision)))


def revoke_decision(output_root: Path, decision_id: str, *, author: str, reason: str | None) -> bool:
    """Revoca una decisión vigente (pasa al historial); ``False`` si no existe."""
    from doc_organize import ClassificationDecisionStore

    return bool(asyncio.run(ClassificationDecisionStore(output_root).revoke(decision_id, author=author, reason=reason)))
