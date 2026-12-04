"""Arnés de evaluación de la recuperación (chat documental, fase 11; §17 del prompt).

Puro y sin modelos: un conjunto de consultas versionado con sus fuentes esperadas y una función de recuperación
cualquiera (hoy, la búsqueda FTS5 por documento; en la fase 12, el índice de pasajes). Calcula Recall@k, nDCG@k, MRR y
percentiles de latencia, por separado para las consultas con respuesta y para las que no la tienen (en esas solo cuenta
cuántas devuelven algo: con la búsqueda sin IA no hay abstención).

El conjunto **real** de un proyecto vive en la aplicación (privado, fase 13); en el repositorio solo hay uno sintético.
"""

from __future__ import annotations

import math
import time
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field

#: Versión del formato del conjunto de consultas.
QUERY_SET_VERSION: Final = 1
DEFAULT_K: Final = (1, 5, 10)


class EvalQuery(BaseModel):
    """Una consulta etiquetada. ``expected_sources``: salidas (``.md`` relativos a ``Conversión/``) que la responden.

    ``superseded_sources``: versiones anteriores de esas fuentes. No cuentan como acierto; el informe cuenta las
    consultas en las que una de ellas sale por delante de la vigente.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    question: str = Field(min_length=1, max_length=500)
    expected_sources: list[str] = Field(default_factory=list, max_length=100)
    superseded_sources: list[str] = Field(default_factory=list, max_length=100)
    answerable: bool = True
    language: str = Field(default="es", min_length=2, max_length=8)
    split: Literal["dev", "held_out"] = "dev"
    tags: list[str] = Field(default_factory=list, max_length=20)


class QuerySet(BaseModel):
    """Conjunto de consultas versionado (``version`` = ``QUERY_SET_VERSION``)."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    queries: list[EvalQuery] = Field(max_length=10_000)


#: ``consulta -> salidas ordenadas por relevancia`` (como mucho ``max(k)``).
Retriever = Callable[[str], Sequence[str]]


@dataclass(frozen=True)
class QueryOutcome:
    """Resultado de una consulta: posición (desde 1) de cada fuente esperada encontrada y latencia."""

    id: str
    answerable: bool
    returned: int
    ranks: list[int]
    expected: int
    seconds: float
    tags: list[str] = field(default_factory=list)
    #: Tiene versiones anteriores etiquetadas / una de ellas sale antes que cualquier fuente vigente.
    has_superseded: bool = False
    superseded_first: bool = False


@dataclass(frozen=True)
class EvalReport:
    """Métricas agregadas (solo números: nunca el texto de las consultas ni de los documentos)."""

    queries: int
    answerable: int
    unanswerable: int
    recall: dict[int, float]
    ndcg: dict[int, float]
    mrr: float
    unanswerable_with_results: int
    latency_p50: float
    latency_p95: float
    errors: int
    by_tag: dict[str, dict[str, float]]
    with_superseded: int = 0
    superseded_first: int = 0

    def as_dict(self) -> dict[str, object]:
        return {
            "queries": self.queries,
            "answerable": self.answerable,
            "unanswerable": self.unanswerable,
            "recall": {f"@{k}": round(v, 4) for k, v in self.recall.items()},
            "ndcg": {f"@{k}": round(v, 4) for k, v in self.ndcg.items()},
            "mrr": round(self.mrr, 4),
            "unanswerable_with_results": self.unanswerable_with_results,
            "latency_seconds": {"p50": round(self.latency_p50, 4), "p95": round(self.latency_p95, 4)},
            "errors": self.errors,
            "by_tag": self.by_tag,
            "superseded": {"queries": self.with_superseded, "ranked_before_current": self.superseded_first},
        }


def percentile(values: Sequence[float], fraction: float) -> float:
    """Percentil por interpolación lineal (``fraction`` en ``[0, 1]``); ``0`` si no hay valores."""
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low = math.floor(position)
    high = math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def recall_at(ranks: Sequence[int], expected: int, k: int) -> float:
    """Fracción de las fuentes esperadas que aparecen entre las ``k`` primeras."""
    return sum(1 for r in ranks if r <= k) / expected if expected else 0.0


def ndcg_at(ranks: Sequence[int], expected: int, k: int) -> float:
    """nDCG@k con relevancia binaria."""
    if not expected:
        return 0.0
    dcg = sum(1 / math.log2(r + 1) for r in ranks if r <= k)
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(expected, k) + 1))
    return dcg / ideal


def run_query(query: EvalQuery, retrieve: Retriever, *, max_k: int) -> QueryOutcome:
    """Ejecuta una consulta y mide su latencia (con ``time.perf_counter``)."""
    start = time.perf_counter()
    # Rutas comparadas en NFC (§8.1): en disco un nombre creado en macOS llega en NFD.
    returned = [unicodedata.normalize("NFC", s) for s in retrieve(query.question)][:max_k]
    seconds = time.perf_counter() - start
    expected = list(dict.fromkeys(unicodedata.normalize("NFC", s) for s in query.expected_sources))
    position = {source: index for index, source in enumerate(returned, start=1)}
    ranks = sorted(position[s] for s in expected if s in position)
    superseded = {unicodedata.normalize("NFC", s) for s in query.superseded_sources}
    old = [position[s] for s in superseded if s in position]
    first = bool(old) and (not ranks or min(old) < ranks[0])
    return QueryOutcome(
        query.id,
        query.answerable,
        len(returned),
        ranks,
        len(expected),
        seconds,
        list(query.tags),
        has_superseded=bool(superseded),
        superseded_first=first,
    )


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def evaluate(query_set: QuerySet, retrieve: Retriever, *, ks: Sequence[int] = DEFAULT_K) -> EvalReport:
    """Evalúa ``retrieve`` sobre el conjunto. Una consulta que lanza cuenta como error y como sin resultados."""
    max_k = max(ks)
    outcomes: list[QueryOutcome] = []
    errors = 0
    for query in query_set.queries:
        try:
            outcomes.append(run_query(query, retrieve, max_k=max_k))
        except Exception:  # noqa: BLE001 - el arnés no se detiene por una consulta (se cuenta como error)
            errors += 1
            outcomes.append(
                QueryOutcome(
                    query.id,
                    query.answerable,
                    0,
                    [],
                    len(query.expected_sources),
                    0.0,
                    has_superseded=bool(query.superseded_sources),
                )
            )
    graded = [o for o in outcomes if o.answerable and o.expected]
    unanswerable = [o for o in outcomes if not o.answerable]
    tags = sorted({t for o in graded for t in o.tags})
    by_tag = {
        tag: {
            "queries": float(len(tagged := [o for o in graded if tag in o.tags])),
            f"recall@{max_k}": round(_mean([recall_at(o.ranks, o.expected, max_k) for o in tagged]), 4),
        }
        for tag in tags
    }
    latencies = [o.seconds for o in outcomes]
    return EvalReport(
        queries=len(outcomes),
        answerable=len(graded),
        unanswerable=len(unanswerable),
        recall={k: _mean([recall_at(o.ranks, o.expected, k) for o in graded]) for k in ks},
        ndcg={k: _mean([ndcg_at(o.ranks, o.expected, k) for o in graded]) for k in ks},
        mrr=_mean([1 / o.ranks[0] if o.ranks else 0.0 for o in graded]),
        unanswerable_with_results=sum(1 for o in unanswerable if o.returned),
        latency_p50=percentile(latencies, 0.5),
        latency_p95=percentile(latencies, 0.95),
        errors=errors,
        by_tag=by_tag,
        with_superseded=sum(1 for o in graded if o.has_superseded),
        superseded_first=sum(1 for o in graded if o.superseded_first),
    )
