"""Análisis exhaustivo (F3): qué documentos se recorren y cuánto costará, sin IA.

El análisis es una petición del chat (``analyze``) que no cabe en un turno normal: recorre **todos** los documentos
candidatos por partes (como el resumen) y extrae cada elemento con su cita. Antes de lanzarlo, :func:`estimate` dice
cuántos documentos, pasajes, llamadas, tokens y tiempo costará y qué se queda fuera; el job usa la misma selección
(:func:`plan`) para que lo estimado y lo hecho coincidan.

Candidatos: los documentos del ámbito que contienen algún término de la petición (búsqueda de alta cobertura, sin
corte de resultados) o, si el usuario lo pide, todos los del ámbito. De cada candidato se recorren **todos** sus
pasajes: un elemento puede estar en un pasaje que no repite las palabras de la petición.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from app.domain.chat import answer as compose
from app.domain.passages.query import CandidateDocument, IndexStatus, VisibleFn, candidate_documents

PROMPT_VERSION: Final = "analysis_v1"
#: Afirmaciones (elementos) por llamada como mucho: un grupo de pasajes puede tener muchos elementos de una lista.
MAX_ELEMENTS: Final = 20
#: Segundos por llamada para estimar la duración (p50 medido con gpt-4.1 en el chat, más margen).
SECONDS_PER_CALL: Final = 10
#: Tokens de salida estimados por llamada.
OUTPUT_TOKENS_PER_CALL: Final = 900
#: Tokens fijos de cada llamada (sistema, petición, formato) además de las fuentes.
FIXED_TOKENS_PER_CALL: Final = 1200

LocalOnly = Callable[[str, str | None], bool]


@dataclass(frozen=True)
class Estimate:
    """Lo que costará un análisis, para que el usuario lo confirme.

    Attributes:
        status: Estado del índice de pasajes (``ready`` para poder lanzarlo).
        documents: Documentos que se recorrerán, en orden.
        passages: Pasajes que se enviarán al modelo.
        calls: Llamadas al modelo estimadas (una por grupo de pasajes).
        prompt_tokens: Tokens de entrada estimados (lo que sale hacia el destino).
        seconds: Duración estimada.
        local_only_excluded: Documentos fuera por estar en una carpeta «sin IA externa» con destino externo.
        truncated: Documentos truncados al indexar (su final no está en el índice).
        unknown_coverage: Documentos con cobertura desconocida.
        over: Topes que se pasan (``documents``, ``calls``): con alguno, no se puede lanzar.
    """

    status: IndexStatus
    documents: list[CandidateDocument] = field(default_factory=list)
    passages: int = 0
    calls: int = 0
    prompt_tokens: int = 0
    seconds: int = 0
    local_only_excluded: int = 0
    truncated: int = 0
    unknown_coverage: int = 0
    over: list[str] = field(default_factory=list)

    @property
    def can_run(self) -> bool:
        return self.status == "ready" and bool(self.documents) and not self.over


def calls_for(document: CandidateDocument, *, budget_tokens: int, max_passages: int) -> int:
    """Llamadas estimadas para un documento: grupos de como mucho ``max_passages`` pasajes y ``budget_tokens``."""
    tokens = compose.estimate_tokens("x" * document.chars) + 40 * document.passages
    return max(1, math.ceil(document.passages / max_passages), math.ceil(tokens / max(1, budget_tokens)))


def plan(
    project_state: Path,
    text: str,
    *,
    whole_scope: bool,
    visible: VisibleFn | None,
    local_only: LocalOnly | None,
) -> tuple[IndexStatus, list[CandidateDocument], int]:
    """Documentos que recorre el análisis y cuántos quedan fuera por «sin IA externa».

    Raises:
        SearchTooBroadError: la búsqueda de candidatos tarda demasiado.
    """
    status, documents = candidate_documents(project_state, None if whole_scope else text, visible=visible)
    if local_only is None:
        return status, documents, 0
    kept = [d for d in documents if not local_only(d.output, d.source)]
    return status, kept, len(documents) - len(kept)


def estimate(
    project_state: Path,
    text: str,
    *,
    whole_scope: bool,
    visible: VisibleFn | None,
    local_only: LocalOnly | None,
    budget_tokens: int,
    max_passages: int,
    max_documents: int,
    max_calls: int,
) -> Estimate:
    """Coste del análisis de ``text`` (ver :func:`plan`) y los topes que pasa.

    Raises:
        SearchTooBroadError: la búsqueda de candidatos tarda demasiado.
    """
    status, documents, excluded = plan(
        project_state, text, whole_scope=whole_scope, visible=visible, local_only=local_only
    )
    calls = sum(calls_for(d, budget_tokens=budget_tokens, max_passages=max_passages) for d in documents)
    source_tokens = sum(compose.estimate_tokens("x" * d.chars) + 40 * d.passages for d in documents)
    over = []
    if len(documents) > max_documents:
        over.append("documents")
    if calls > max_calls:
        over.append("calls")
    return Estimate(
        status=status,
        documents=documents,
        passages=sum(d.passages for d in documents),
        calls=calls,
        prompt_tokens=source_tokens + calls * FIXED_TOKENS_PER_CALL,
        seconds=calls * SECONDS_PER_CALL,
        local_only_excluded=excluded,
        truncated=sum(1 for d in documents if d.truncated),
        unknown_coverage=sum(1 for d in documents if d.unknown_coverage),
        over=over,
    )
