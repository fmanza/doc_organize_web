"""Mide las respuestas con IA del chat (fase 13) sobre un corpus de conversión y un conjunto de consultas.

Ejecuta, consulta a consulta, el mismo camino que el job ``chat_answer`` (recuperación, selección y redacción de
fuentes, generación, validación con un reintento y composición) contra el LiteLLM configurado con las variables de
doc_organize (``DOC_ORGANIZE_LITELLM_BASE_URL``, ``…_VIRTUAL_KEY``, ``…_MODEL_ANSWER``). El índice de pasajes se
construye en una carpeta temporal local (nunca junto a las salidas, que pueden estar en red).

Solo escribe **cifras agregadas** (JSON y resumen Markdown): nunca preguntas, respuestas, citas, títulos ni rutas. Los
umbrales (D4 del plan de la fase 13) están fijados aquí, antes de medir; no se ajustan a las consultas ``held_out``.

Uso (desde ``backend/``)::

    uv run --frozen python scripts/measure_chat_answers.py --synthetic            # corpus sintético, con el modelo configurado
    uv run --frozen python scripts/measure_chat_answers.py --conversion "//nas.example.internal/salidas/Conversión" \\
        --queries consultas.json --destination external --out ../build/private/chat_answers.json
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any, Final, cast

BACKEND: Final = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.domain.search.evaluation import QuerySet  # noqa: E402

REPORT_VERSION: Final = 1
PROJECT_ID: Final = 1
ABSTENTION: Final = frozenset({"no_evidence", "needs_clarification"})

#: Umbrales de D4, fijados antes de medir (plan de la fase 13, §3).
THRESHOLDS: Final[dict[str, float]] = {
    "invalid_citations_published": 0.0,  # puerta 3: ninguna cita publicada sin fuente o sin cita literal
    "abstention_unanswerable_min": 0.75,  # ≥ 3 de 4 sin respuesta acaban en no_evidence/needs_clarification
    "expected_cited_recall_min": 0.70,  # fuentes esperadas citadas en las respondibles
    "removed_or_downgraded_max": 0.20,  # afirmaciones retiradas o rebajadas sobre las propuestas
}


@dataclass
class _Ctx:
    """Lo que el job usa de ``JobContext``: ajustes, cancelación y progreso (aquí, nada que publicar)."""

    settings: Any
    run_id: str = "measure"
    cancelled: bool = False

    def progress(self, phase: str, processed: int, total: int | None, current: str | None = None) -> None:
        del phase, processed, total, current


@dataclass
class _Row:
    """Cifras de una consulta (sin texto)."""

    split: str
    answerable: bool
    status: str
    error: str | None
    claims: int
    citations: int
    invalid_published: int
    removed: int
    downgraded: int
    retried: bool
    expected: int
    expected_cited: int
    expected_supplied: int
    retrieve_ms: int
    calls: int
    prompt_tokens: int
    completion_tokens: int
    estimated: bool
    seconds: float
    warnings: list[str] = field(default_factory=list)
    #: Con ``--stream`` (F1, M1): segundos hasta la primera afirmación visible en el borrador, o ``None`` si no hubo.
    first_draft_seconds: float | None = None
    #: F1, diagnóstico: esperadas entre los candidatos de la búsqueda (antes de reordenar y recortar).
    expected_candidates: int = 0
    #: F1, diagnóstico: esperadas entregadas al modelo, o con una copia equivalente entregada en su lugar.
    expected_supplied_or_copy: int = 0
    #: Esperadas citadas, o con una copia equivalente citada en su lugar (3.22.0). Una versión distinta no es una copia.
    expected_cited_or_copy: int = 0
    #: F1, mejora C: similitud (coseno) del pasaje más parecido a la pregunta, si hubo reordenación.
    top_similarity: float | None = None


def connection_from_env(destination: str, *, rerank: bool = False) -> Any:
    """Conexión de la tarea ``answer`` (y, con ``rerank``, de ``embed``, con el mismo destino) con las variables de
    doc_organize (la clave no sale del proceso)."""
    from app.integrations.doc_organize.ai import ENV_PREFIX, AiConnection

    values = {
        "base_url": os.environ.get(f"{ENV_PREFIX}BASE_URL", ""),
        "virtual_key": os.environ.get(f"{ENV_PREFIX}VIRTUAL_KEY", ""),
        "destination_answer": destination,
    }
    if rerank:
        values["destination_embed"] = destination
    for name in ("MODEL_ANSWER", "VIRTUAL_KEY_ANSWER", "MODEL_EMBED", "VIRTUAL_KEY_EMBED"):
        if value := os.environ.get(f"{ENV_PREFIX}{name}"):
            values[name.lower()] = value
    if not values["base_url"] or not values["virtual_key"]:
        raise SystemExit(f"Faltan {ENV_PREFIX}BASE_URL o {ENV_PREFIX}VIRTUAL_KEY")
    timeout = float(os.environ.get("DOW_MEASURE_TIMEOUT_SECONDS", "120"))
    return AiConnection(family="litellm", values={k: v for k, v in values.items() if v}, timeout_s=timeout, retries=1)


def _settings(
    data_dir: Path,
    *,
    rerank: bool = False,
    per_document: int | None = None,
    skip_copies: bool = False,
    rerank_candidates: int | None = None,
    rerank_k: int | None = None,
    overrides: dict[str, Any] | None = None,
) -> Any:
    """Los ajustes del chat que lee el job, con los valores por defecto (y, con ``rerank``, la reordenación; con
    ``per_document`` y ``skip_copies``, los de la mejora A de F1)."""
    from app.core.config import Settings

    defaults = Settings.model_fields
    return SimpleNamespace(
        data_dir=data_dir,
        chat_ai_rerank=rerank,
        chat_ai_rerank_candidates=rerank_candidates or defaults["chat_ai_rerank_candidates"].default,
        chat_ai_rerank_k=rerank_k or defaults["chat_ai_rerank_k"].default,
        chat_ai_per_document=per_document or defaults["chat_ai_per_document"].default,
        chat_ai_skip_copies=skip_copies,
        **{
            name: defaults[name].default
            for name in (
                "chat_ai_max_passages",
                "chat_ai_context_tokens",
                "chat_ai_max_calls",
                "chat_ai_turn_timeout_seconds",
                "chat_ai_prompt_version",
                "chat_ai_agent",
                "chat_ai_agent_max_steps",
                "chat_ai_agent_passages",
                "chat_ai_parallel_calls",
            )
        }
        | (overrides or {}),
    )


def nfc_paths(paths: Iterable[str]) -> set[str]:
    """Rutas en NFC, para comparar las esperadas con las citadas: en disco un nombre creado en macOS llega en NFD.

    >>> nfc_paths(["día.md"]) == {"día.md"}
    True
    """
    return {unicodedata.normalize("NFC", path) for path in paths}


def context_scope(documents: Sequence[dict[str, Any]], *, versions: str = "current") -> Callable[..., bool]:
    """``visible`` del ámbito por omisión de la web (F1, paso 0): los documentos del contexto organizado y, con
    ``versions="current"``, sin las versiones sustituidas (``is_current`` falso), como ``scope.resolve``.

    ``documents`` son las filas ``context_documents`` del proyecto (``path`` relativo a la carpeta de origen y
    ``is_current``). La salida de cada una es su ruta con la extensión ``.md``, en NFC.

    >>> visible = context_scope([{"path": "A/x_v2.pptx", "is_current": True}, {"path": "A/x_v1.pptx", "is_current": False}])
    >>> visible("A/x_v2.md", None, None), visible("A/x_v1.md", None, None), visible("B/otro.md", None, None)
    (True, False, False)
    >>> context_scope([{"path": "A/x_v1.pptx", "is_current": False}], versions="all")("A/x_v1.md", None, None)
    True
    """
    allowed = nfc_paths(
        str(PurePosixPath(doc["path"]).with_suffix(".md"))
        for doc in documents
        if versions == "all" or doc.get("is_current") is not False
    )

    def visible(output: str, source: str | None, key: str | None) -> bool:
        return unicodedata.normalize("NFC", output) in allowed

    return visible


#: Parte de los pasajes (del documento más corto) que deben coincidir para tratar dos documentos como copias.
COPY_SHARE: Final = 0.8


def version_groups(documents: Iterable[Mapping[str, Any]]) -> dict[str, set[str]]:
    """Por salida, las demás versiones del mismo documento según el contexto (``version_group`` de sus filas
    ``context_documents``). Cada fila cuenta con los dos nombres que puede tener su salida (``acta.md`` y, si el
    proyecto conserva la extensión, ``acta.pdf.md``).

    >>> rows = [{"path": "A/x_v1.pdf", "version_group": "x"}, {"path": "A/x_v2.pdf", "version_group": "x"}]
    >>> sorted(version_groups([*rows, {"path": "A/y.pdf", "version_group": None}])["A/x_v2.md"])
    ['A/x_v1.md', 'A/x_v1.pdf.md']
    """
    groups: dict[str, list[set[str]]] = {}
    for document in documents:
        if group := document.get("version_group"):
            path = str(document["path"])
            outputs = nfc_paths((str(PurePosixPath(path).with_suffix(".md")), f"{path}.md"))
            groups.setdefault(str(group), []).append(outputs)
    versions: dict[str, set[str]] = {}
    for members in groups.values():
        for own in members:
            others = set().union(*(m for m in members if m is not own)) - own
            for output in own:
                versions.setdefault(output, set()).update(others)
    return versions


def covered_by_copies(
    expected: set[str],
    supplied: set[str],
    hashes: dict[str, set[str]],
    *,
    share: float = COPY_SHARE,
    versions: Mapping[str, set[str]] | None = None,
) -> int:
    """Esperadas entregadas o con una copia entregada en su lugar (comparten al menos ``share`` de las huellas de
    pasaje del más corto). Con ``versions`` (salida → sus otras versiones), otra versión del mismo documento no vale
    como copia aunque casi todo su texto sea igual.

    >>> covered_by_copies({"a", "b", "c"}, {"a", "b2"}, {"b": {"1", "2"}, "b2": {"1", "2", "3"}, "c": {"9"}})
    2
    >>> covered_by_copies({"v2"}, {"v1"}, {"v1": {"1"}, "v2": {"1"}}, versions={"v2": {"v1"}})
    0
    """
    covered = 0
    for wanted in expected:
        if wanted in supplied:
            covered += 1
            continue
        own = hashes.get(wanted, set())
        for other in supplied - (versions or {}).get(wanted, set()):
            theirs = hashes.get(other, set())
            if own and theirs and len(own & theirs) >= share * min(len(own), len(theirs)):
                covered += 1
                break
    return covered


def _hashes(project_state: Path, outputs: set[str]) -> dict[str, set[str]]:
    """Huellas de pasaje por salida, en NFC (las rutas del índice pueden estar en NFD)."""
    from app.domain.passages.query import passage_hashes

    variants = sorted({form for o in outputs for form in (o, unicodedata.normalize("NFD", o))})
    found = passage_hashes(project_state, variants) or {}
    return {unicodedata.normalize("NFC", output): set(rows.values()) for output, rows in found.items()}


def _published_invalid(claims: Sequence[Any], sources: dict[str, Any]) -> int:
    """Citas publicadas que no resuelven a una fuente suministrada con su cita literal presente (puerta 3)."""
    from app.integrations.doc_organize.answer import normalize

    invalid = 0
    for claim in claims:
        for source_id, quote in claim.citations:
            source = sources.get(source_id)
            if source is None:
                invalid += 1
            elif source.kind != "aggregate" and (not quote or normalize(quote) not in normalize(source.text)):
                invalid += 1
    return invalid


class _FirstDraft:
    """Borrador de ``--stream``: anota cuándo llega la primera afirmación visible y descarta el texto."""

    def __init__(self) -> None:
        self.start = time.perf_counter()
        self.seconds: float | None = None

    def __call__(self, claims: list[str]) -> None:
        if self.seconds is None and any(claim.strip() for claim in claims):
            self.seconds = time.perf_counter() - self.start


def answer_one(
    question: str,
    *,
    settings: Any,
    connection: Any,
    destination: str,
    draft: _FirstDraft | None = None,
    visible: Callable[..., bool] | None = None,
) -> tuple[Any, Any]:
    """Responde ``question`` con el camino del job; devuelve el resultado y el estado (uso, llamadas).

    Con ``draft``, las llamadas van en streaming como con ``chat_ai_stream`` y ``draft.seconds`` dice cuándo se vio
    la primera afirmación. Con ``visible``, el ámbito del turno (``context_scope``); sin él, todos los convertidos.
    """
    from app.jobs.operations import chat

    state = chat.state._State(
        ctx=cast(Any, _Ctx(settings)),
        connection=connection,
        max_calls=settings.chat_ai_max_calls,
        deadline=time.monotonic() + settings.chat_ai_turn_timeout_seconds,
    )
    state.destination = destination
    state.draft = draft
    loaded = SimpleNamespace(
        turn_id=0,
        operation="answer",
        request={"text": question},
        scope=SimpleNamespace(visible=visible, expected_keys=None),
        history=[],
        availability=None,
    )
    project = SimpleNamespace(
        id=PROJECT_ID, ai_local_only_folders=[], source_subpaths=[], ai_external_allowed=destination == "external"
    )
    state.phase("scope")
    try:
        outcome = chat.respond._answer(state, cast(Any, project), cast(Any, loaded))
    except chat.state._TurnFailed as exc:
        return exc.code, state
    state.phase("done")
    return outcome, state


#: Órdenes de prueba para la reordenación (F1, diagnóstico): ``rrf`` es el del chat.
ORDERS: Final = ("rrf", "rrf_k10", "rrf_embed2", "embed", "doc_round_robin")


def order_variant(name: str) -> Callable[..., list[Any]]:
    """Sustituto de ``rerank.fuse`` para ``--order``: los mismos datos (orden de BM25 y similitudes), otra forma de
    combinarlos.

    - ``rrf_k10``: RRF con k=10 (pesan más los primeros puestos).
    - ``rrf_embed2``: RRF con el doble de peso para el puesto por embeddings.
    - ``embed``: solo por similitud; los que no se embebieron, detrás y en orden de BM25.
    - ``doc_round_robin``: RRF y después un pasaje de cada documento por turnos, en el orden de su mejor pasaje.

    >>> order_variant("embed")(["a", "b", "c"], {0: 0.1, 1: 0.9})
    ['b', 'a', 'c']
    >>> order_variant("rrf_embed2")(["a", "b"], {0: 0.1, 1: 0.9})
    ['b', 'a']
    """
    from app.domain.chat import rerank

    fuse = rerank.fuse

    def _weighted(items: Sequence[Any], similarity: Mapping[int, float], *, k: int, weight: float) -> list[Any]:
        semantic = {index: rank for rank, index in enumerate(sorted(similarity, key=lambda i: (-similarity[i], i)))}

        def score(index: int) -> float:
            value = 1.0 / (k + index + 1)
            if index in semantic:
                value += weight / (k + semantic[index] + 1)
            return value

        return [items[i] for i in sorted(range(len(items)), key=lambda i: (-score(i), i))]

    def _embed(items: Sequence[Any], similarity: Mapping[int, float], **_: Any) -> list[Any]:
        ranked = sorted(similarity, key=lambda i: (-similarity[i], i))
        return [items[i] for i in ranked] + [items[i] for i in range(len(items)) if i not in similarity]

    def _round_robin(items: Sequence[Any], similarity: Mapping[int, float], **_: Any) -> list[Any]:
        groups: dict[str, list[Any]] = {}
        for item in fuse(items, similarity):
            groups.setdefault(str(getattr(item, "output", item)), []).append(item)
        ordered: list[Any] = []
        while any(groups.values()):
            for group in groups.values():
                if group:
                    ordered.append(group.pop(0))
        return ordered

    variants: dict[str, Callable[..., list[Any]]] = {
        "rrf": fuse,
        "rrf_k10": lambda items, similarity, **_: _weighted(items, similarity, k=10, weight=1.0),
        "rrf_embed2": lambda items, similarity, **_: _weighted(items, similarity, k=rerank.RRF_K, weight=2.0),
        "embed": _embed,
        "doc_round_robin": _round_robin,
    }
    return variants[name]


def _skip_generation() -> Callable[[], None]:
    """Sustituye la llamada al modelo por una respuesta vacía (``--retrieval-only``): el turno elige sus fuentes como
    siempre y termina sin afirmaciones, y solo cuentan las fuentes que llegarían al modelo, que no dependen de él (F1,
    mejora A). Devuelve con qué deshacerlo."""
    from app.integrations.doc_organize import answer as library
    from app.jobs.operations import chat

    def _empty(state: Any, messages: Any, sources: Any, **_: Any) -> Any:
        empty = library.Answer(status="partial")
        return chat.generate._Checked([], library.Validation(status="partial", checks=(), answer=empty), 0, 0, False)

    # Se sustituye en cada módulo que la llama (``answer`` y las operaciones por documento).
    callers = (chat.respond, chat.documents)
    original = chat.generate._generate_and_validate
    for module in callers:
        setattr(module, "_generate_and_validate", _empty)  # noqa: B010 - sustitución temporal

    def _restore() -> None:
        for module in callers:
            setattr(module, "_generate_and_validate", original)  # noqa: B010

    return _restore


def measure(
    conversion: Path,
    queries: QuerySet,
    *,
    connection: Any,
    destination: str,
    work: Path,
    rerank: bool = False,
    stream: bool = False,
    visible: Callable[..., bool] | None = None,
    per_document: int | None = None,
    skip_copies: bool = False,
    rerank_candidates: int | None = None,
    rerank_k: int | None = None,
    overrides: dict[str, Any] | None = None,
    versions: Mapping[str, set[str]] | None = None,
) -> dict[str, Any]:
    """Construye el índice en ``work`` y responde cada consulta. Solo cifras. ``versions``: :func:`version_groups`."""
    from app.domain.passages.store import update
    from app.integrations.doc_organize.conversion_json import read_conversion_json

    data_dir = work / "data"
    project_state = data_dir / "projects" / str(PROJECT_ID)
    project_state.mkdir(parents=True)
    stats = update(project_state, conversion, folders=[], read_json=read_conversion_json)
    settings = _settings(
        data_dir,
        rerank=rerank,
        per_document=per_document,
        skip_copies=skip_copies,
        rerank_candidates=rerank_candidates,
        rerank_k=rerank_k,
        overrides=overrides,
    )
    if rerank:
        from app.jobs.operations import chat

        # El tiempo de los embeddings no se resta al de responder (comparable con la medición sin reordenar).
        settings.chat_ai_turn_timeout_seconds += int(chat.respond.RERANK_MAX_SECONDS)
    rows: list[_Row] = []
    candidates: list[str] = []
    similarity_seen: list[float] = []
    from app.domain.chat import rerank as rerank_module
    from app.jobs.operations.chat import respond as chat_operation

    current_fuse = rerank_module.fuse

    def _fuse_recording(items: Any, similarity: Any, **kwargs: Any) -> Any:
        similarity_seen[:] = [max(similarity.values())] if similarity else []
        return current_fuse(items, similarity, **kwargs)

    setattr(rerank_module, "fuse", _fuse_recording)  # noqa: B010 - sustitución temporal

    original_retrieve = getattr(chat_operation, "retrieve_passages")  # noqa: B009 - se sustituye y se repone

    def _recording(*args: Any, **kwargs: Any) -> Any:
        result = original_retrieve(*args, **kwargs)
        candidates[:] = [passage.output for passage in result.passages]
        return result

    setattr(chat_operation, "retrieve_passages", _recording)  # noqa: B010
    try:
        _answer_all(
            queries,
            rows,
            candidates,
            project_state,
            settings,
            connection,
            destination,
            stream,
            visible,
            similarity_seen,
            versions or {},
        )
    finally:
        setattr(chat_operation, "retrieve_passages", original_retrieve)  # noqa: B010
        setattr(rerank_module, "fuse", current_fuse)  # noqa: B010
    return _report(rows, stats)


def _answer_all(
    queries: QuerySet,
    rows: list[_Row],
    candidates: list[str],
    project_state: Path,
    settings: Any,
    connection: Any,
    destination: str,
    stream: bool,
    visible: Callable[..., bool] | None,
    similarity_seen: list[float],
    versions: Mapping[str, set[str]],
) -> None:
    from app.domain.chat.answer import final_status, has_coverage_warning

    total = len(queries.queries)
    for number, query in enumerate(queries.queries, start=1):
        if number % 10 == 0 or number == total:
            print(f"{number}/{total}", file=sys.stderr, flush=True)  # noqa: T201 - avance, sin texto de consultas
        draft = _FirstDraft() if stream else None
        candidates.clear()
        similarity_seen.clear()
        start = time.perf_counter()
        outcome, state = answer_one(
            query.question,
            settings=settings,
            connection=connection,
            destination=destination,
            draft=draft,
            visible=visible,
        )
        seconds = time.perf_counter() - start
        first = draft.seconds if draft is not None else None
        expected = nfc_paths(query.expected_sources)
        if isinstance(outcome, str):
            rows.append(
                _row(
                    query,
                    state,
                    seconds,
                    status="error",
                    error=outcome,
                    expected=len(expected),
                    first_draft_seconds=first,
                )
            )
            continue
        top = similarity_seen[0] if similarity_seen else None
        status = final_status(
            outcome.status,
            coverage_warnings=has_coverage_warning(outcome.warnings),
            removed=outcome.removed > 0,
        )
        cited = nfc_paths(outcome.sources[sid].passage.output for claim in outcome.claims for sid, _ in claim.citations)
        supplied = nfc_paths(source.passage.output for source in outcome.sources.values())
        found = nfc_paths(candidates)
        copies = _hashes(project_state, expected | supplied) if expected - cited else {}
        # Las versiones anteriores etiquetadas tampoco son copias de la vigente, aunque el contexto no las conozca.
        superseded = nfc_paths(query.superseded_sources)
        other_versions = {source: versions.get(source, set()) | superseded for source in expected}
        rows.append(
            _row(
                query,
                state,
                seconds,
                status=status,
                claims=len(outcome.claims),
                citations=sum(len(c.citations) for c in outcome.claims),
                invalid_published=_published_invalid(outcome.claims, outcome.sources),
                removed=outcome.removed,
                downgraded=outcome.downgraded,
                retried=outcome.retried,
                expected=len(expected),
                expected_cited=len(expected & cited),
                expected_cited_or_copy=covered_by_copies(expected, cited, copies, versions=other_versions),
                expected_supplied=len(expected & supplied),
                expected_candidates=len(expected & found),
                expected_supplied_or_copy=covered_by_copies(expected, supplied, copies),
                top_similarity=top,
                warnings=sorted({w.split(":")[0] for w in outcome.warnings}),
                first_draft_seconds=first,
            )
        )


def _report(rows: Sequence[_Row], stats: Any) -> dict[str, Any]:
    return {
        "index": {"documents": stats.documents, "passages": stats.passages, "not_indexed": stats.not_indexed},
        "all": summarize(rows),
        **{
            f"split_{split}": summarize([r for r in rows if r.split == split])
            for split in sorted({r.split for r in rows})
        },
    }


def _row(query: Any, state: Any, seconds: float, **values: Any) -> _Row:
    return _Row(
        split=query.split,
        answerable=query.answerable,
        calls=state.calls,
        prompt_tokens=state.prompt_tokens,
        completion_tokens=state.completion_tokens,
        estimated=state.estimated,
        seconds=seconds,
        retrieve_ms=state.phases.get("retrieve", 0),
        **{
            "claims": 0,
            "citations": 0,
            "invalid_published": 0,
            "removed": 0,
            "downgraded": 0,
            "retried": False,
            "expected_cited": 0,
            "expected_supplied": 0,
            "error": None,
            "first_draft_seconds": None,
            **values,
        },
    )


def _percentile(values: Sequence[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


#: Umbrales de similitud que se prueban para la abstención (F1, mejora C).
SIMILARITY_GRID: Final = tuple(round(0.30 + 0.025 * i, 3) for i in range(21))


def similarity_thresholds(rows: Sequence[_Row]) -> dict[str, dict[str, int]]:
    """Por umbral: preguntas sin respuesta que se abstendrían y con respuesta que se perderían si el turno terminara
    en ``no_evidence`` cuando el mejor pasaje no llega al umbral (solo cifras)."""
    measured = [r for r in rows if r.top_similarity is not None]
    return {
        str(t): {
            "unanswerable_abstained": sum(1 for r in measured if not r.answerable and (r.top_similarity or 0) < t),
            "answerable_lost": sum(1 for r in measured if r.answerable and (r.top_similarity or 0) < t),
        }
        for t in SIMILARITY_GRID
    }


def summarize(rows: Sequence[_Row]) -> dict[str, Any]:
    """Cifras agregadas de un conjunto de filas y si cumplen los umbrales."""
    answerable = [r for r in rows if r.answerable]
    unanswerable = [r for r in rows if not r.answerable]
    proposed = sum(r.claims + r.removed for r in rows)
    expected = sum(r.expected for r in answerable)
    statuses: dict[str, int] = {}
    for row in rows:
        statuses[row.status] = statuses.get(row.status, 0) + 1
    abstention = sum(1 for r in unanswerable if r.status in ABSTENTION) / len(unanswerable) if unanswerable else None
    recall = sum(r.expected_cited for r in answerable) / expected if expected else None
    cited_or_copy = sum(r.expected_cited_or_copy for r in answerable) / expected if expected else None
    supplied = sum(r.expected_supplied for r in answerable) / expected if expected else None
    found = sum(r.expected_candidates for r in answerable) / expected if expected else None
    or_copy = sum(r.expected_supplied_or_copy for r in answerable) / expected if expected else None
    retrieve = [r.retrieve_ms / 1000 for r in rows]
    altered = sum(r.removed + r.downgraded for r in rows) / proposed if proposed else 0.0
    invalid = sum(r.invalid_published for r in rows)
    seconds = [r.seconds for r in rows]
    first_drafts = [r.first_draft_seconds for r in rows if r.first_draft_seconds is not None]
    return {
        "queries": len(rows),
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "statuses": dict(sorted(statuses.items())),
        "errors": sorted({r.error for r in rows if r.error}),
        "claims": sum(r.claims for r in rows),
        "citations": sum(r.citations for r in rows),
        "invalid_citations_published": invalid,
        "abstention_unanswerable": None if abstention is None else round(abstention, 4),
        "expected_cited_recall": None if recall is None else round(recall, 4),
        # Cambia la medida, no el chat: va siempre al lado de la anterior, que es la que se compara con el umbral.
        "expected_cited_or_copy_recall": None if cited_or_copy is None else round(cited_or_copy, 4),
        "expected_supplied_recall": None if supplied is None else round(supplied, 4),
        "expected_candidate_recall": None if found is None else round(found, 4),
        "expected_supplied_or_copy_recall": None if or_copy is None else round(or_copy, 4),
        "similarity_thresholds": similarity_thresholds(rows),
        "retrieve_p95_seconds": round(_percentile(retrieve, 0.95), 2),
        "removed_or_downgraded": round(altered, 4),
        "retried": sum(1 for r in rows if r.retried),
        "warnings": sorted({w for r in rows for w in r.warnings}),
        "latency_seconds": {
            "p50": round(statistics.median(seconds), 2) if seconds else 0.0,
            "p95": round(_percentile(seconds, 0.95), 2),
        },
        # M1: tiempo hasta la primera afirmación visible (solo con --stream; las abstenciones no muestran ninguna).
        "first_draft_seconds": {
            "turns": len(first_drafts),
            "p50": round(statistics.median(first_drafts), 2) if first_drafts else None,
            "p95": round(_percentile(first_drafts, 0.95), 2) if first_drafts else None,
        },
        "usage": {
            "calls": sum(r.calls for r in rows),
            "prompt_tokens": sum(r.prompt_tokens for r in rows),
            "completion_tokens": sum(r.completion_tokens for r in rows),
            "estimated": any(r.estimated for r in rows),
        },
        "thresholds": {
            "invalid_citations_published": invalid <= THRESHOLDS["invalid_citations_published"],
            "abstention_unanswerable": None
            if abstention is None
            else abstention >= THRESHOLDS["abstention_unanswerable_min"],
            "expected_cited_recall": None if recall is None else recall >= THRESHOLDS["expected_cited_recall_min"],
            "removed_or_downgraded": altered <= THRESHOLDS["removed_or_downgraded_max"],
        },
    }


def summary_markdown(report: dict[str, Any]) -> str:
    """Resumen legible del informe (solo cifras)."""
    lines = [
        "# Medición de las respuestas con IA del chat",
        "",
        f"- Generado: {report['generated_at']} · corpus {report['corpus']} · destino {report['destination']}",
        f"- Índice: {report['result']['index']['documents']} documentos, {report['result']['index']['passages']} pasajes",
        f"- Reordenación: {report.get('rerank') or 'no (BM25)'}",
        "",
        "| Conjunto | Consultas | Citas inválidas publicadas | Abstención | Fuentes esperadas en el contexto | Fuentes "
        "esperadas citadas | Citadas ellas o una copia | Retiradas o rebajadas | p95 (s) | p95 recuperación (s) | Llamadas |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, data in report["result"].items():
        if name == "index":
            continue
        lines.append(
            f"| {name} | {data['queries']} | {data['invalid_citations_published']} | {data['abstention_unanswerable']} "
            f"| {data['expected_supplied_recall']} | {data['expected_cited_recall']} "
            f"| {data['expected_cited_or_copy_recall']} | {data['removed_or_downgraded']} "
            f"| {data['latency_seconds']['p95']} | {data['retrieve_p95_seconds']} | {data['usage']['calls']} |"
        )
    if report.get("stream"):
        lines += [
            "",
            "Primera afirmación visible (streaming):",
            "",
            "| Conjunto | Turnos con borrador | p50 (s) | p95 (s) |",
            "|---|---|---|---|",
        ]
        for name, data in report["result"].items():
            if name == "index":
                continue
            first = data["first_draft_seconds"]
            lines.append(f"| {name} | {first['turns']} | {first['p50']} | {first['p95']} |")
    lines += [
        "",
        "«Citadas ellas o una copia» da por buena la cita de un documento con el mismo texto; no se compara con ningún "
        f"umbral. Otra versión no es una copia (versiones conocidas por: {report.get('copy_versions')}).",
    ]
    lines += ["", f"Umbrales: `{json.dumps(THRESHOLDS)}`", ""]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--conversion", type=Path, help="Carpeta Conversión/ del proyecto")
    parser.add_argument("--queries", type=Path, help="Conjunto de consultas (JSON de QuerySet)")
    parser.add_argument("--synthetic", action="store_true", help="Corpus sintético de los tests")
    parser.add_argument("--destination", choices=("local", "external"), default="external")
    parser.add_argument("--out", type=Path, default=BACKEND.parent / "build" / "logs" / "chat_answers.json")
    parser.add_argument("--rerank", action="store_true", help="Reordenar con embeddings (tarea embed, fase 15)")
    parser.add_argument(
        "--stream", action="store_true", help="Responder en streaming y medir la primera afirmación visible (F1, M1)"
    )
    parser.add_argument(
        "--context-documents",
        type=Path,
        help="JSON con las filas context_documents del proyecto (path, is_current, version_group): mide con el ámbito por omisión de "
        "la web, contexto organizado y solo versiones vigentes (F1, paso 0)",
    )
    parser.add_argument("--per-document", type=int, choices=range(1, 6), help="Pasajes por documento (F1, mejora A)")
    parser.add_argument("--order", choices=ORDERS, default="rrf", help="Orden de la reordenación (F1, diagnóstico)")
    parser.add_argument("--prompt-version", type=int, choices=(2, 3), help="chat_ai_prompt_version (F1)")
    parser.add_argument("--agent", action="store_true", help="Modo agente de las preguntas (F2, chat_ai_agent)")
    parser.add_argument("--agent-steps", type=int, help="Llamadas del modo agente (chat_ai_agent_max_steps)")
    parser.add_argument("--max-passages", type=int, help="Pasajes como mucho al modelo (chat_ai_max_passages)")
    parser.add_argument("--context-tokens", type=int, help="Tokens de contexto por llamada (chat_ai_context_tokens)")
    parser.add_argument("--rerank-k", type=int, help="Constante de RRF de la reordenación (chat_ai_rerank_k)")
    parser.add_argument("--rerank-candidates", type=int, help="Pasajes de BM25 que se reordenan (F1, diagnóstico)")
    parser.add_argument("--skip-copies", action="store_true", help="No enviar copias del mismo texto (F1, mejora A)")
    parser.add_argument(
        "--retrieval-only",
        action="store_true",
        help="Sin modelo de respuestas: solo las fuentes que llegarían al modelo (F1, mejora A)",
    )
    args = parser.parse_args(argv)
    visible, versions = None, None
    if args.context_documents:
        context_rows = json.loads(args.context_documents.read_text(encoding="utf-8"))
        visible, versions = context_scope(context_rows), version_groups(context_rows)
    connection = connection_from_env(args.destination, rerank=args.rerank)
    rerank_seconds = None
    if args.rerank:
        # Mide la calidad de la reordenación, no la carga del modelo: con una GPU pequeña, Ollama alterna el modelo de
        # respuestas y el de embeddings, y cargarlo supera el tope del turno (30 s). Se anota en el informe.
        from app.jobs.operations import chat

        rerank_seconds = float(os.environ.get("DOW_MEASURE_RERANK_SECONDS", "120"))
        chat.respond.RERANK_MAX_SECONDS = rerank_seconds
        chat.respond.RERANK_TIME_SHARE = 0.75
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        if args.synthetic or args.conversion is None:
            from tests.chat_corpus import write_corpus

            conversion = work / "Conversión"
            queries = write_corpus(conversion)
            corpus = "sintético"
        else:
            if args.queries is None:
                parser.error("--queries es obligatorio con --conversion")
            conversion = Path(args.conversion)
            queries = QuerySet.model_validate_json(args.queries.read_text(encoding="utf-8"))
            corpus = "proporcionado"
        restore = _skip_generation() if args.retrieval_only else None
        from app.domain.chat import rerank as rerank_module

        original_fuse = rerank_module.fuse
        setattr(rerank_module, "fuse", order_variant(args.order))  # noqa: B010 - sustitución temporal
        try:
            result = measure(
                conversion,
                queries,
                connection=connection,
                destination=args.destination,
                work=work / "w",
                rerank=args.rerank,
                stream=args.stream,
                visible=visible,
                per_document=args.per_document,
                skip_copies=args.skip_copies,
                rerank_candidates=args.rerank_candidates,
                rerank_k=args.rerank_k,
                overrides={
                    name: value
                    for name, value in (
                        ("chat_ai_max_passages", args.max_passages),
                        ("chat_ai_context_tokens", args.context_tokens),
                        ("chat_ai_prompt_version", args.prompt_version),
                        ("chat_ai_agent", args.agent),
                        ("chat_ai_agent_max_steps", args.agent_steps),
                    )
                    if value
                },
                versions=versions,
            )
        finally:
            setattr(rerank_module, "fuse", original_fuse)  # noqa: B010
            if restore is not None:
                restore()
    report = {
        "report_version": REPORT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "corpus": corpus,
        "destination": args.destination,
        "model": connection.model_for("answer"),
        "rerank": connection.model_for("embed") if args.rerank else None,
        "rerank_max_seconds": rerank_seconds,
        "stream": args.stream,
        # Sin contexto, solo se conocen las versiones anteriores etiquetadas en las consultas.
        "copy_versions": "contexto y etiquetas" if versions else "solo etiquetas",
        "scope": "context_current" if visible else "all_converted",
        "per_document": args.per_document,
        "skip_copies": args.skip_copies,
        "rerank_candidates": args.rerank_candidates,
        "order": args.order,
        "rerank_k": args.rerank_k,
        "max_passages": args.max_passages,
        "prompt_version": args.prompt_version,
        "context_tokens": args.context_tokens,
        "retrieval_only": args.retrieval_only,
        "thresholds": THRESHOLDS,
        "result": result,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    args.out.with_suffix(".md").write_text(summary_markdown(report), encoding="utf-8")
    print(f"Informe: {args.out}")  # noqa: T201 - script de consola
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
