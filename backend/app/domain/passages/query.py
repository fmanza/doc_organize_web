"""Consulta sin IA sobre la generación publicada del índice de pasajes (§6, §8.3; ADR-019 §5, lecturas 1 y 4).

- **Palabras**: sin palabras vacías, con ``OR`` y ordenadas por BM25 (título y sección pesan más); cada una se busca
  tal cual y por su raíz (``stem``: «teletrabajar» encuentra «teletrabajo»; la forma exacta puntúa más), como prefijo
  solo desde ``MIN_PREFIX`` letras. Ya no
  se exigen todas las palabras (causa del recall 0,18 en preguntas naturales).
- **Frase exacta** (entre comillas o modo ``phrase``): sin prefijos.
- **Código o referencia** (``PR-SEG-004``, ``op.exp.2``): frase de sus partes en los pasajes y subcadena en títulos y
  rutas (``titles``, trigram); obligatorio.
- Resultados agrupados por documento, con su mejor pasaje. ``index`` y ``repeated`` no se devuelven salvo que se pida.
- Visibilidad (exclusión efectiva y ámbito) **dentro** de la consulta, con la función SQLite ``dow_visible``.
- Resumen del ámbito en cada resultado: lo que queda fuera y por qué (puerta 4 del §17).

Nada de este módulo llama a un modelo (puerta 2).
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Final, Literal

from app.domain.passages.model import HIDDEN_KINDS
from app.domain.passages.store import current_generation, is_building
from app.domain.passages.text import code_key, fold, highlight, is_stopword, quote_of, stem, words
from app.domain.search.errors import SearchTooBroadError

SearchMode = Literal["auto", "words", "phrase", "code"]
IndexStatus = Literal["ready", "missing", "building"]
#: ``(salida, source_path, clave de contexto) -> visible`` (exclusión efectiva y ámbito; lo construye la API).
VisibleFn = Callable[[str, str | None, str | None], bool]

QUERY_SECONDS: Final = 5.0
MAX_WORDS: Final = 12
MIN_PREFIX: Final = 4
MAX_QUERY_CHARS: Final = 500
#: Pesos BM25 de ``title``, ``section`` y ``body``.
WEIGHTS: Final = (3.0, 1.5, 1.0)
_PHRASE: Final = re.compile(r'"([^"]+)"')
_HAS_ALNUM: Final = re.compile(r"[^\W_]")
#: Código o referencia: partes unidas por separadores, y el número que lo sigue («CCN-STIC 817»).
_CODE: Final = re.compile(r"\w+(?:[.\-_/:]\w+)+(?:\s+\d[\w.\-]*)?", re.UNICODE)


@dataclass(frozen=True)
class CompiledQuery:
    """Expresión FTS5 segura (nada de la sintaxis del usuario llega tal cual) y términos para resaltar."""

    match: str | None
    terms: list[str]
    codes: list[str] = field(default_factory=list)


def _phrase(text: str) -> str | None:
    tokens = words(text)
    return '"' + " ".join(tokens) + '"' if tokens else None


def compile_query(text: str, mode: SearchMode = "auto") -> CompiledQuery:
    """Traduce lo que escribe el usuario a FTS5. Frases y códigos son obligatorios; las palabras, opcionales (``OR``)."""
    text = text[:MAX_QUERY_CHARS]
    required: list[str] = []
    codes: list[str] = []
    terms: list[str] = []
    rest = text
    if mode == "phrase":
        rest, phrases = "", [text]
    elif mode == "code":
        rest, phrases, codes = "", [], [text.strip()]
    else:
        phrases = _PHRASE.findall(text)
        rest = _PHRASE.sub(" ", text)
        if mode == "auto":
            codes = _CODE.findall(rest)
            rest = _CODE.sub(" ", rest)
    # Sin ninguna letra ni dígito («___») no es un código ni una frase: sería una condición obligatoria imposible.
    codes = [code for code in codes if _HAS_ALNUM.search(code)]
    phrases = [phrase for phrase in phrases if _HAS_ALNUM.search(phrase)]
    for phrase in [*phrases, *codes]:
        compiled = _phrase(phrase)
        if compiled:
            required.append(compiled)
            terms += [fold(token) for token in words(phrase)]
    tokens = words(rest)[:MAX_WORDS]
    tokens = [token for token in tokens if _HAS_ALNUM.search(token)]
    meaningful = [token for token in tokens if not is_stopword(token) and len(token) >= 2]
    chosen = meaningful or ([] if required else [token for token in tokens if len(token) >= 2])
    # La palabra tal cual y su raíz: la forma exacta suma dos veces en BM25 y la familia no se pierde.
    keys = list(dict.fromkeys(key for token in chosen for key in (fold(token), stem(token))))
    optional = [f'"{key}"*' if len(key) >= MIN_PREFIX else f'"{key}"' for key in keys]
    terms += keys
    parts = list(required)
    if optional:
        parts.append("(" + " OR ".join(optional) + ")")
    match = " AND ".join(parts) or None
    return CompiledQuery(match=match, terms=terms, codes=[code for code in codes if len(code) >= 3])


@dataclass(frozen=True)
class PassageHit:
    """Documento que coincide, con su mejor pasaje (localizador del §8.1) y cuántos pasajes coinciden."""

    output: str
    title: str
    folder: str
    source: str | None
    context_key: str | None
    passage_id: str
    ordinal: int
    kind: str
    section: str
    page_numbers: list[int]
    structured: bool
    sheet: int | None
    snippet: str
    quote: str
    content_hash: str
    matches: int
    truncated: bool
    coverage: str
    degraded: str | None


@dataclass(frozen=True)
class ScopeSummary:
    """Lo que queda fuera del resultado y por qué (§5). ``coverage`` es ``partial`` si hay algún motivo."""

    documents: int
    not_indexed: dict[str, int]
    truncated: int
    unknown_coverage: int
    degraded: int
    updating: bool
    coverage: Literal["complete", "partial"]
    reasons: list[str]


@dataclass(frozen=True)
class PassageSearchResult:
    hits: list[PassageHit]
    total: int
    total_passages: int
    status: IndexStatus
    generation: str | None
    built_at: datetime | None
    summary: ScopeSummary | None


def _status(project_state: Path) -> tuple[IndexStatus, Path | None]:
    path = current_generation(project_state)
    if path is not None:
        return "ready", path
    return ("building" if is_building(project_state) else "missing"), None


def _open(path: Path, visible: VisibleFn | None) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=10)
    conn.create_function(
        "dow_visible",
        3,
        (lambda o, s, k: int(visible(o, s, k))) if visible is not None else (lambda o, s, k: 1),
        deterministic=True,
    )
    return conn


def scope_summary(
    conn: sqlite3.Connection,
    *,
    visible: VisibleFn | None,
    updating: bool,
    expected_keys: set[str] | None = None,
) -> ScopeSummary:
    """Resumen del ámbito visible. ``expected_keys``: claves de contexto del ámbito (si es el contexto organizado),
    para contar las que no tienen conversión."""
    check = visible or (lambda o, s, k: True)
    not_indexed: dict[str, int] = {}
    documents = truncated = unknown = degraded = 0
    indexed_keys: set[str] = set()
    for output, source, key, reason, is_truncated, coverage, is_degraded in conn.execute(
        "SELECT output, source, context_key, reason, truncated, coverage, degraded IS NOT NULL FROM documents"
    ):
        if not check(output, source, key):
            continue
        if key:
            indexed_keys.add(key)
        if reason:
            not_indexed[reason] = not_indexed.get(reason, 0) + 1
            continue
        documents += 1
        truncated += int(is_truncated)
        unknown += int(coverage == "unknown")
        degraded += int(is_degraded)
    for folder, source in conn.execute("SELECT folder, source FROM conversion_errors"):
        key = f"{folder}/{source}" if folder else source
        if check(key, source, key):
            not_indexed["conversion_error"] = not_indexed.get("conversion_error", 0) + 1
            indexed_keys.add(key)
    if expected_keys is not None:
        missing = len(expected_keys - indexed_keys)
        if missing:
            not_indexed["not_converted"] = missing
    reasons = [f"not_indexed:{reason}" for reason in sorted(not_indexed)]
    reasons += ["truncated"] * bool(truncated) + ["unknown_coverage"] * bool(unknown) + ["updating"] * updating
    return ScopeSummary(
        documents=documents,
        not_indexed=not_indexed,
        truncated=truncated,
        unknown_coverage=unknown,
        degraded=degraded,
        updating=updating,
        coverage="partial" if reasons else "complete",
        reasons=reasons,
    )


def _meta(conn: sqlite3.Connection) -> tuple[str | None, datetime | None]:
    rows = dict(conn.execute("SELECT key, value FROM meta WHERE key IN ('generation', 'built_at')").fetchall())
    built = datetime.fromisoformat(rows["built_at"]) if "built_at" in rows else None
    return rows.get("generation"), built


def search_passages(
    project_state: Path,
    text: str,
    *,
    mode: SearchMode = "auto",
    visible: VisibleFn | None = None,
    include_hidden: bool = False,
    expected_keys: set[str] | None = None,
    limit: int,
    offset: int,
) -> PassageSearchResult:
    """Documentos con pasajes que casan, los más relevantes primero, con el resumen del ámbito.

    Raises:
        SearchTooBroadError: la consulta pasa de ``QUERY_SECONDS``.
    """
    status, path = _status(project_state)
    if path is None:
        return PassageSearchResult([], 0, 0, status, None, None, None)
    compiled = compile_query(text, mode)
    updating = is_building(project_state)
    deadline = time.monotonic() + QUERY_SECONDS
    with closing(_open(path, visible)) as conn:
        generation, built_at = _meta(conn)
        summary = scope_summary(conn, visible=visible, updating=updating, expected_keys=expected_keys)
        if compiled.match is None and not compiled.codes:
            return PassageSearchResult([], 0, 0, status, generation, built_at, summary)
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
        hidden = "" if include_hidden else f"AND r.kind NOT IN ({', '.join(repr(k) for k in sorted(HIDDEN_KINDS))})"
        selects: list[str] = []
        params: list[object] = []
        if compiled.match is not None:
            selects.append(
                "SELECT r.doc_id AS doc_id, r.rowid AS rid, bm25(passages, ?, ?, ?) AS score "  # noqa: S608 - fijo
                f"FROM passages JOIN passage_rows r ON r.rowid = passages.rowid WHERE passages MATCH ? {hidden}"
            )
            params += [*WEIGHTS, compiled.match]
        for code in compiled.codes:
            # Código completo en el título o la ruta (comparados con ``code_key``, entre separadores): el documento
            # entra arriba, con su primer pasaje.
            selects.append(
                "SELECT r.doc_id AS doc_id, r.rowid AS rid, -1000000.0 AS score FROM titles t "
                "JOIN passage_rows r ON r.doc_id = t.doc_id "
                "AND r.ordinal = 1 WHERE t.text LIKE ? ESCAPE '\\'"
            )
            key = code_key(code)
            params.append("% " + key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + " %")
        ranked = (
            f"WITH hits AS MATERIALIZED ({' UNION ALL '.join(selects)}), "  # noqa: S608 - fragmentos fijos
            "ranked AS (SELECT doc_id, rid, score, row_number() OVER (PARTITION BY doc_id ORDER BY score) AS rn, "
            "count(*) OVER (PARTITION BY doc_id) AS n FROM hits) "
        )
        visible_sql = "k.rn = 1 AND d.reason IS NULL AND dow_visible(d.output, d.source, d.context_key)"
        try:
            total, total_passages = conn.execute(
                f"{ranked} SELECT count(*), coalesce(sum(k.n), 0) FROM ranked k "  # noqa: S608 - fijo
                f"JOIN documents d ON d.doc_id = k.doc_id WHERE {visible_sql}",
                params,
            ).fetchone()
            rows = conn.execute(
                f"{ranked} SELECT d.output, d.title, d.folder, d.source, d.context_key, r.passage_id, r.ordinal, "  # noqa: S608
                "r.kind, r.section, r.pages, r.structured, r.sheet, r.body, r.content_hash, k.n, d.truncated, "
                "d.coverage, d.degraded FROM ranked k JOIN documents d ON d.doc_id = k.doc_id "
                f"JOIN passage_rows r ON r.rowid = k.rid WHERE {visible_sql} ORDER BY k.score, d.output "
                "LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc):
                raise SearchTooBroadError("Concreta más la búsqueda: añade palabras menos comunes.") from None
            raise
    hits = []
    for row in rows:
        snippet = highlight(row[12], compiled.terms)
        hits.append(
            PassageHit(
                output=row[0],
                title=row[1],
                folder=row[2],
                source=row[3],
                context_key=row[4],
                passage_id=row[5],
                ordinal=row[6],
                kind=row[7],
                section=row[8],
                page_numbers=list(json.loads(row[9])),
                structured=bool(row[10]),
                sheet=row[11],
                snippet=snippet,
                quote=quote_of(snippet),
                content_hash=row[13],
                matches=int(row[14]),
                truncated=bool(row[15]),
                coverage=row[16],
                degraded=row[17],
            )
        )
    return PassageSearchResult(hits, int(total), int(total_passages), status, generation, built_at, summary)


def passage_hashes(project_state: Path, outputs: list[str]) -> dict[str, dict[str, str]] | None:
    """``salida -> {passage_id: huella}`` en la generación publicada (solo las salidas indexadas), para revalidar las
    fuentes de un turno (§13). ``None`` si no hay índice."""
    path = current_generation(project_state)
    if path is None:
        return None
    found: dict[str, dict[str, str]] = {output: {} for output in outputs}
    with closing(_open(path, None)) as conn:
        for start in range(0, len(outputs), 500):
            chunk = outputs[start : start + 500]
            marks = ", ".join("?" for _ in chunk)
            rows = conn.execute(
                "SELECT d.output, r.passage_id, r.content_hash FROM documents d "  # noqa: S608 - marcas fijas
                f"JOIN passage_rows r ON r.doc_id = d.doc_id WHERE d.reason IS NULL AND d.output IN ({marks})",
                chunk,
            )
            for output, passage, digest in rows:
                found[output][passage] = digest
    return {output: passages for output, passages in found.items() if passages}


# --- recuperación para la IA (fase 13) -------------------------------------------------------------------------------


@dataclass(frozen=True)
class RetrievedPassage:
    """Pasaje con su **texto completo** (no solo el fragmento) y su localizador, para enviarlo al modelo (§9)."""

    output: str
    title: str
    folder: str
    source: str | None
    context_key: str | None
    passage_id: str
    ordinal: int
    kind: str
    section: str
    page_numbers: list[int]
    text: str
    content_hash: str
    score: float


@dataclass(frozen=True)
class RetrievalResult:
    """Pasajes recuperados (los más relevantes primero) con el resumen del ámbito."""

    passages: list[RetrievedPassage]
    status: IndexStatus
    generation: str | None
    summary: ScopeSummary | None


_PASSAGE_COLUMNS: Final = (
    "d.output, d.title, d.folder, d.source, d.context_key, r.passage_id, r.ordinal, r.kind, r.section, r.pages, "
    "r.body, r.content_hash"
)


def _retrieved(row: tuple[object, ...], score: float) -> RetrievedPassage:
    return RetrievedPassage(
        output=str(row[0]),
        title=str(row[1]),
        folder=str(row[2]),
        source=row[3] if isinstance(row[3], str) else None,
        context_key=row[4] if isinstance(row[4], str) else None,
        passage_id=str(row[5]),
        ordinal=int(row[6]),  # type: ignore[call-overload]
        kind=str(row[7]),
        section=str(row[8]),
        page_numbers=list(json.loads(str(row[9]))),
        text=str(row[10]),
        content_hash=str(row[11]),
        score=score,
    )


def retrieve_passages(
    project_state: Path,
    text: str,
    *,
    visible: VisibleFn | None,
    limit: int,
    per_document: int = 3,
    include_hidden: bool = False,
    expected_keys: set[str] | None = None,
) -> RetrievalResult:
    """Los ``limit`` pasajes más relevantes para ``text`` con su texto completo, como mucho ``per_document`` de cada
    documento. Mismo BM25, misma compilación de la consulta y misma visibilidad (dentro de la consulta) que
    ``search_passages``; ``index`` y ``repeated`` no salen salvo ``include_hidden``.

    Raises:
        SearchTooBroadError: la consulta pasa de ``QUERY_SECONDS``.
    """
    status, path = _status(project_state)
    if path is None:
        return RetrievalResult([], status, None, None)
    compiled = compile_query(text, "auto")
    updating = is_building(project_state)
    deadline = time.monotonic() + QUERY_SECONDS
    with closing(_open(path, visible)) as conn:
        generation, _ = _meta(conn)
        summary = scope_summary(conn, visible=visible, updating=updating, expected_keys=expected_keys)
        if compiled.match is None and not compiled.codes:
            return RetrievalResult([], status, generation, summary)
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
        hidden = "" if include_hidden else f"AND r.kind NOT IN ({', '.join(repr(k) for k in sorted(HIDDEN_KINDS))})"
        selects: list[str] = []
        params: list[object] = []
        if compiled.match is not None:
            selects.append(
                "SELECT r.doc_id AS doc_id, r.rowid AS rid, bm25(passages, ?, ?, ?) AS score "  # noqa: S608 - fijo
                f"FROM passages JOIN passage_rows r ON r.rowid = passages.rowid WHERE passages MATCH ? {hidden}"
            )
            params += [*WEIGHTS, compiled.match]
        for code in compiled.codes:
            selects.append(
                "SELECT r.doc_id AS doc_id, r.rowid AS rid, -1000000.0 AS score FROM titles t "  # noqa: S608 - fijo
                "JOIN passage_rows r ON r.doc_id = t.doc_id WHERE t.text LIKE ? ESCAPE '\\' " + hidden
            )
            key = code_key(code)
            params.append("% " + key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + " %")
        query = (
            f"WITH hits AS MATERIALIZED ({' UNION ALL '.join(selects)}), "  # noqa: S608 - fragmentos fijos
            "best AS (SELECT doc_id, rid, min(score) AS score FROM hits GROUP BY doc_id, rid), "
            "ranked AS (SELECT doc_id, rid, score, row_number() OVER (PARTITION BY doc_id ORDER BY score) AS rn "
            "FROM best) "
            f"SELECT {_PASSAGE_COLUMNS}, k.score FROM ranked k JOIN documents d ON d.doc_id = k.doc_id "
            "JOIN passage_rows r ON r.rowid = k.rid WHERE k.rn <= ? AND d.reason IS NULL "
            "AND dow_visible(d.output, d.source, d.context_key) ORDER BY k.score, d.output, r.ordinal LIMIT ?"
        )
        try:
            rows = conn.execute(query, [*params, per_document, limit]).fetchall()
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc):
                raise SearchTooBroadError("Concreta más la pregunta: añade palabras menos comunes.") from None
            raise
    return RetrievalResult([_retrieved(row[:12], float(row[12])) for row in rows], status, generation, summary)


@dataclass(frozen=True)
class DocumentPassages:
    """Pasajes de un documento en orden (resumir y comparar versiones), con la generación del índice."""

    output: str
    title: str
    source: str | None
    context_key: str | None
    passages: list[RetrievedPassage]
    generation: str | None
    truncated: bool
    coverage: str


def passage_text(
    project_state: Path,
    output: str,
    passage_ids: list[str] | None = None,
    *,
    include_hidden: bool = False,
) -> DocumentPassages | None:
    """Pasajes de la salida ``output`` en la generación publicada, en orden, con su texto completo (todos o solo los de
    ``passage_ids``). ``None`` si no hay índice o la salida no está indexada. **No comprueba la visibilidad**: quien
    llama lo hace antes con la función del ámbito."""
    path = current_generation(project_state)
    if path is None:
        return None
    with closing(_open(path, None)) as conn:
        generation, _ = _meta(conn)
        doc = conn.execute(
            "SELECT doc_id, title, source, context_key, truncated, coverage FROM documents "
            "WHERE output = ? AND reason IS NULL",
            (output,),
        ).fetchone()
        if doc is None:
            return None
        hidden = "" if include_hidden else f"AND r.kind NOT IN ({', '.join(repr(k) for k in sorted(HIDDEN_KINDS))})"
        rows = conn.execute(
            f"SELECT {_PASSAGE_COLUMNS} FROM passage_rows r JOIN documents d ON d.doc_id = r.doc_id "  # noqa: S608
            f"WHERE r.doc_id = ? {hidden} ORDER BY r.ordinal",
            (doc[0],),
        ).fetchall()
    wanted = set(passage_ids) if passage_ids is not None else None
    passages = [_retrieved(row, 0.0) for row in rows if wanted is None or row[5] in wanted]
    return DocumentPassages(
        output=output,
        title=str(doc[1]),
        source=doc[2],
        context_key=doc[3],
        passages=passages,
        generation=generation,
        truncated=bool(doc[4]),
        coverage=str(doc[5]),
    )


@dataclass(frozen=True)
class CandidateDocument:
    """Documento candidato de un análisis exhaustivo (F3): su salida, título, pasajes y si tiene avisos."""

    output: str
    title: str
    source: str | None
    passages: int
    chars: int
    truncated: bool
    unknown_coverage: bool


def candidate_documents(
    project_state: Path, text: str | None, *, visible: VisibleFn | None
) -> tuple[IndexStatus, list[CandidateDocument]]:
    """Documentos visibles con su número de pasajes (sin ``index`` ni ``repeated``), en orden de salida: todos los del
    ámbito si ``text`` es ``None``, o los que tienen algún término de ``text`` (búsqueda de alta cobertura: cualquier
    palabra, sin corte de resultados).

    Raises:
        SearchTooBroadError: la consulta pasa de ``QUERY_SECONDS``.
    """
    status, path = _status(project_state)
    if path is None:
        return status, []
    hidden = f"r.kind NOT IN ({', '.join(repr(k) for k in sorted(HIDDEN_KINDS))})"
    deadline = time.monotonic() + QUERY_SECONDS
    with closing(_open(path, visible)) as conn:
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
        where, params = "", []
        if text is not None:
            compiled = compile_query(text, "auto")
            selects: list[str] = []
            if compiled.match is not None:
                selects.append(
                    "SELECT r.doc_id FROM passages JOIN passage_rows r ON r.rowid = passages.rowid WHERE passages MATCH ?"
                )
                params.append(compiled.match)
            for code in compiled.codes:
                selects.append("SELECT t.doc_id FROM titles t WHERE t.text LIKE ? ESCAPE '\\'")
                key = code_key(code)
                params.append("% " + key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + " %")
            if not selects:
                return status, []
            where = f"AND d.doc_id IN ({' UNION '.join(selects)})"
        query = (
            "SELECT d.output, d.title, d.source, d.truncated, d.coverage, count(r.rowid), sum(length(r.body)) FROM documents d "  # noqa: S608
            f"JOIN passage_rows r ON r.doc_id = d.doc_id AND {hidden} WHERE d.reason IS NULL {where} "
            "AND dow_visible(d.output, d.source, d.context_key) GROUP BY d.doc_id ORDER BY d.output"
        )
        try:
            rows = conn.execute(query, params).fetchall()
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc):
                raise SearchTooBroadError("Concreta más la petición: añade palabras menos comunes.") from None
            raise
    return status, [
        CandidateDocument(
            output=str(o),
            title=str(t),
            source=s if isinstance(s, str) else None,
            passages=int(n),
            chars=int(c or 0),
            truncated=bool(tr),
            unknown_coverage=cov == "unknown",
        )
        for o, t, s, tr, cov, n, c in rows
    ]


@dataclass(frozen=True)
class IncompleteDocument:
    """Documento convertido con páginas sin texto o sin procesar, según el inventario de su conversión."""

    output: str
    title: str
    folder: str
    source: str | None
    pages_total: int | None
    pages_without_text: int
    pages_unknown: int


@dataclass(frozen=True)
class IncompleteDocuments:
    status: IndexStatus
    built_at: datetime | None
    documents: list[IncompleteDocument]
    total: int


def incomplete_documents(
    project_state: Path, *, visible: VisibleFn | None = None, limit: int, offset: int
) -> IncompleteDocuments:
    """Página de documentos a los que les falta alguna página, primero los que tienen más sin procesar (3.19.0).

    Un índice anterior a la 3.19.0 no guarda esos recuentos: cuenta como si no lo hubiera (``missing``) hasta que se
    actualice, para no decir que no falta nada.
    """
    status, path = _status(project_state)
    if path is None:
        return IncompleteDocuments(status, None, [], 0)
    with closing(_open(path, visible)) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(documents)")}
        if "pages_unknown" not in columns:
            return IncompleteDocuments("building" if is_building(project_state) else "missing", None, [], 0)
        _, built_at = _meta(conn)
        where = "(pages_unknown > 0 OR pages_without_text > 0) AND dow_visible(output, source, context_key)"
        total = int(conn.execute(f"SELECT count(*) FROM documents WHERE {where}").fetchone()[0])  # noqa: S608
        rows = conn.execute(
            "SELECT output, title, folder, source, page_count, coalesce(pages_without_text, 0), "  # noqa: S608
            f"coalesce(pages_unknown, 0) FROM documents WHERE {where} "
            "ORDER BY coalesce(pages_unknown, 0) DESC, coalesce(pages_without_text, 0) DESC, output LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return IncompleteDocuments("ready", built_at, [IncompleteDocument(*row) for row in rows], total)
