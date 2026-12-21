"""Análisis exhaustivo (F3): qué documentos se recorren y cuánto costará, sin IA.

El análisis es una petición del chat (``analyze``) que no cabe en un turno normal: recorre **todos** los documentos
candidatos por partes (como el resumen) y extrae cada elemento con su cita. Antes de lanzarlo, :func:`estimate` dice
cuántos documentos, pasajes, llamadas, tokens y tiempo costará y qué se queda fuera; el job usa la misma selección
(:func:`plan`) para que lo estimado y lo hecho coincidan.

Qué se recorre: los **pasajes** del ámbito que coinciden con la petición (la búsqueda de «Buscar» sin corte de
resultados: las frases entre comillas son obligatorias y las palabras sueltas, opcionales), agrupados por documento.
Con «todo el ámbito», todos los pasajes de todos los documentos del ámbito. Recorrer documentos enteros por coincidir
una palabra no cabe en ningún presupuesto (en el corpus real, cualquier petición tocaba casi todo).
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Final

from app.domain.chat import answer as compose
from app.domain.chat.answer import ClaimView
from app.domain.passages.query import (
    CandidateDocument,
    IndexStatus,
    VisibleFn,
    candidate_documents,
    retrieve_passages,
)

PROMPT_VERSION: Final = "analysis_v2"
#: Afirmaciones (elementos) por llamada como mucho: un grupo de pasajes puede tener muchos elementos de una lista.
MAX_ELEMENTS: Final = 20
#: Segundos por llamada para estimar la duración (p50 medido con gpt-4.1 en el chat, más margen).
SECONDS_PER_CALL: Final = 10
#: Tokens de salida estimados por llamada.
OUTPUT_TOKENS_PER_CALL: Final = 900
#: Tokens fijos de cada llamada (sistema, petición, formato) además de las fuentes.
FIXED_TOKENS_PER_CALL: Final = 1200

LocalOnly = Callable[[str, str | None], bool]
_QUOTED: Final = re.compile(r'"[^"]+"')


def search_text(request: str) -> str:
    """Lo que busca el análisis: las frases entre comillas de la petición si tiene alguna (el resto del texto dice qué
    extraer, no dónde buscar); si no, la petición entera.

    >>> search_text('"acuerdo de nivel de servicio": cada compromiso y su valor')
    '"acuerdo de nivel de servicio"'
    >>> search_text("normas UNE citadas")
    'normas UNE citadas'
    """
    quoted = _QUOTED.findall(request)
    return " ".join(quoted) if quoted else request


#: Pasajes que trae la búsqueda de candidatos como mucho (muy por encima de cualquier tope de un análisis).
SEARCH_LIMIT: Final = 100_000


@dataclass(frozen=True)
class Planned:
    """Un documento del análisis: qué pasajes se recorren (``None`` = todos) y cuánto ocupan."""

    document: CandidateDocument
    passage_ids: list[str] | None

    @property
    def output(self) -> str:
        return self.document.output

    @property
    def passages(self) -> int:
        return self.document.passages


@dataclass(frozen=True)
class Estimate:
    """Lo que costará un análisis, para que el usuario lo confirme.

    Attributes:
        status: Estado del índice de pasajes (``ready`` para poder lanzarlo).
        documents: Documentos que se recorrerán, en orden, con sus pasajes.
        passages: Pasajes que se enviarán al modelo.
        calls: Llamadas al modelo estimadas (una por grupo de pasajes).
        prompt_tokens: Tokens de entrada estimados (lo que sale hacia el destino).
        seconds: Duración estimada.
        local_only_excluded: Documentos fuera por estar en una carpeta «sin IA externa» con destino externo.
        truncated: Documentos truncados al indexar (su final no está en el índice).
        unknown_coverage: Documentos con cobertura desconocida.
        over: Topes que se pasan (``passages``, ``calls``): con alguno, no se puede lanzar.
    """

    status: IndexStatus
    documents: list[Planned] = field(default_factory=list)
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
    """Llamadas estimadas para los pasajes de un documento: grupos de ``max_passages`` y ``budget_tokens`` como mucho."""
    tokens = compose.estimate_tokens("x" * document.chars) + 40 * document.passages
    return max(1, math.ceil(document.passages / max_passages), math.ceil(tokens / max(1, budget_tokens)))


def plan(
    project_state: Path,
    text: str,
    *,
    whole_scope: bool,
    visible: VisibleFn | None,
    local_only: LocalOnly | None,
) -> tuple[IndexStatus, list[Planned], int]:
    """Documentos y pasajes que recorre el análisis, y documentos fuera por «sin IA externa».

    Raises:
        SearchTooBroadError: la búsqueda tarda demasiado.
    """
    query = search_text(text)
    status, documents = candidate_documents(project_state, None if whole_scope else query, visible=visible)
    if local_only is not None:
        kept = [d for d in documents if not local_only(d.output, d.source)]
        excluded = len(documents) - len(kept)
        documents = kept
    else:
        excluded = 0
    if whole_scope or status != "ready":
        return status, [Planned(d, None) for d in documents], excluded
    found = retrieve_passages(project_state, query, visible=visible, limit=SEARCH_LIMIT, per_document=SEARCH_LIMIT)
    by_output: dict[str, list[tuple[int, str, int]]] = {}
    for passage in found.passages:
        by_output.setdefault(passage.output, []).append((passage.ordinal, passage.passage_id, len(passage.text)))
    planned = []
    for document in documents:
        matches = sorted(by_output.get(document.output, []))
        if not matches:
            continue
        subset = replace(document, passages=len(matches), chars=sum(chars for _, _, chars in matches))
        planned.append(Planned(subset, [passage_id for _, passage_id, _ in matches]))
    return status, planned, excluded


def estimate(
    project_state: Path,
    text: str,
    *,
    whole_scope: bool,
    visible: VisibleFn | None,
    local_only: LocalOnly | None,
    budget_tokens: int,
    max_passages: int,
    max_passages_total: int,
    max_calls: int,
) -> Estimate:
    """Coste del análisis de ``text`` (ver :func:`plan`) y los topes que pasa.

    Raises:
        SearchTooBroadError: la búsqueda tarda demasiado.
    """
    status, planned, excluded = plan(
        project_state, text, whole_scope=whole_scope, visible=visible, local_only=local_only
    )
    documents = [p.document for p in planned]
    calls = sum(calls_for(d, budget_tokens=budget_tokens, max_passages=max_passages) for d in documents)
    passages = sum(d.passages for d in documents)
    source_tokens = sum(compose.estimate_tokens("x" * d.chars) + 40 * d.passages for d in documents)
    over = []
    if passages > max_passages_total:
        over.append("passages")
    if calls > max_calls:
        over.append("calls")
    return Estimate(
        status=status,
        documents=planned,
        passages=passages,
        calls=calls,
        prompt_tokens=source_tokens + calls * FIXED_TOKENS_PER_CALL,
        seconds=calls * SECONDS_PER_CALL,
        local_only_excluded=excluded,
        truncated=sum(1 for d in documents if d.truncated),
        unknown_coverage=sum(1 for d in documents if d.unknown_coverage),
        over=over,
    )


#: Citas que conserva un elemento repetido (el mismo elemento en varios documentos o partes).
MAX_ELEMENT_CITATIONS: Final = 10


def merge_elements(groups: Iterable[Sequence[ClaimView]]) -> list[ClaimView]:
    """Une los elementos de todas las llamadas: los de igual texto (sin mayúsculas ni espacios de más) quedan una vez,
    en el orden en que aparecieron, con las citas de todos ellos (hasta :data:`MAX_ELEMENT_CITATIONS`), para que se vea
    dónde aparece cada uno. Un elemento documentado gana a una inferencia."""
    merged: dict[str, ClaimView] = {}
    for group in groups:
        for claim in group:
            key = " ".join(claim.text.casefold().split())
            seen = merged.get(key)
            if seen is None:
                merged[key] = claim
                continue
            citations = list(dict.fromkeys([*seen.citations, *claim.citations]))[:MAX_ELEMENT_CITATIONS]
            kind = "documented" if "documented" in (seen.kind, claim.kind) else seen.kind
            merged[key] = replace(seen, kind=kind, citations=citations, generated=seen.generated and claim.generated)
    return list(merged.values())
