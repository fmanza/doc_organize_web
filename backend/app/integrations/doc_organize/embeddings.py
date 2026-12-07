"""Embeddings de la tarea ``embed`` para reordenar los pasajes del chat con IA (fase 15). Único módulo de la web que
importa ``doc_organize.ai.embeddings``; doc_organize se importa **dentro** de la función (G15).

Firmas verificadas en el tag ``v3.0.0``::

    EmbeddingIndex(project_root, *, model, redacted)       # caché en <root>/.doc_organize/embeddings/<huella>/
    await EmbeddingIndex.vectors(llm, texts, *, batch_size=EMBED_BATCH_SIZE, task="embed") -> list[list[float]]
    EmbeddingIndex.embedded / .reused                       # textos pedidos al modelo / salidos de la caché
    LlmClient.embed redacta los textos antes de enviarlos si ``redact_credentials``.

Los errores del servicio se traducen a ``AiServiceError`` (código sin URL ni clave).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from app.integrations.doc_organize.ai import AiConnection, _ai_error, ai_settings_for
from app.integrations.doc_organize.answer import _counted

logger = logging.getLogger(__name__)

TASK: Final = "embed"


@dataclass(frozen=True)
class Embedded:
    """Un vector por texto (en el mismo orden) y cuántos se pidieron al modelo o salieron de la caché."""

    vectors: list[list[float]]
    model: str
    embedded: int
    reused: int


def embed_texts(
    connection: AiConnection,
    cache_root: Path,
    texts: Sequence[str],
    *,
    on_request: Callable[[], None] | None = None,
) -> Embedded:
    """Vectores de ``texts`` con el modelo de ``embed``, guardados en ``cache_root`` (volumen ``data``, nunca una
    ubicación) para no volver a pedirlos.

    Raises:
        AiServiceError: Falló la llamada o el modelo devolvió vectores de otra dimensión (código sin detalle).
    """
    from doc_organize import AiError, LlmClient
    from doc_organize.ai.embeddings import EmbeddingIndex

    model = connection.model_for(TASK)
    index = EmbeddingIndex(cache_root, model=model, redacted=connection.redact_credentials)

    async def _call() -> list[list[float]]:
        async with LlmClient(ai_settings_for(connection), transport=_counted(connection, on_request)) as llm:
            vectors: list[list[float]] = await index.vectors(llm, list(texts), task=TASK)
            return vectors

    try:
        vectors = asyncio.run(_call())
    except AiError as exc:
        error = _ai_error(exc)
        logger.warning(
            "Fallaron los embeddings del chat",
            extra={"task": TASK, "error": error.code, "exc_type": type(exc).__name__},
        )
        raise error from None
    return Embedded(vectors=vectors, model=model, embedded=index.embedded, reused=index.reused)
