"""Reordenación híbrida de los pasajes del chat con IA (fase 15, ADR-019 §11).

BM25 trae los candidatos; los que se pueden enviar al modelo de embeddings se ordenan también por similitud con la
pregunta, y los dos órdenes se combinan con *Reciprocal Rank Fusion* (RRF). Un pasaje que no se embebe (carpeta «sin
IA externa» con destino externo) conserva solo su puesto de BM25. Funciones puras: el worker hace las llamadas.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Final

#: Constante de RRF (la habitual; la del experimento de la 3.11.0).
RRF_K: Final = 60


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Similitud coseno (0 si algún vector es nulo o tienen otra dimensión).

    >>> cosine([1.0, 0.0], [1.0, 0.0]), cosine([1.0, 0.0], [0.0, 1.0]), cosine([0.0], [1.0])
    (1.0, 0.0, 0.0)
    """
    if len(a) != len(b):
        return 0.0
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)


def fuse[T](items: Sequence[T], similarity: Mapping[int, float], *, k: int = RRF_K) -> list[T]:
    """``items`` (en orden de BM25) reordenados por RRF con ``similarity`` (índice en ``items`` → coseno). Los que no
    tienen similitud solo suman su puesto de BM25; a igualdad, manda el orden de BM25.

    >>> fuse(["a", "b", "c"], {0: 0.1, 1: 0.2, 2: 0.9})
    ['a', 'c', 'b']
    >>> fuse(["a", "b"], {})
    ['a', 'b']
    """
    semantic = sorted(similarity, key=lambda i: (-similarity[i], i))
    semantic_rank = {index: rank for rank, index in enumerate(semantic)}

    def score(index: int) -> float:
        value = 1.0 / (k + index + 1)
        if index in semantic_rank:
            value += 1.0 / (k + semantic_rank[index] + 1)
        return value

    order = sorted(range(len(items)), key=lambda i: (-score(i), i))
    return [items[i] for i in order]
