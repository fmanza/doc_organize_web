"""Búsqueda de texto completo sobre el Markdown convertido (mejora opcional de la Fase 5, SQLite FTS5).

Un índice por proyecto en ``/data/projects/<id>/search.db`` (volumen local, nunca en red; ADR-005). Lo escribe solo el
worker (``reindex``, al terminar un escaneo o con el run ``search_index``) y la API lo abre en solo lectura
(``search``). No es una tabla de ``config.db``: con 100 000 documentos ocupa gigas y se regenera desde las salidas, así
que va fuera de Alembic; si cambia ``SCHEMA_VERSION``, se reconstruye entero.

El índice es incremental: cada ``.md`` de ``Conversión/`` se reindexa si cambia su ``mtime`` o su tamaño, y se borra
del índice si ya no está.

Esquema 2 (web 3.8.0, chat documental fase 11): cada documento guarda la ruta de su original relativa a la carpeta de
origen (``source``, del ``source_path`` del JSON hermano, en NFC) y si se indexó solo en parte (``truncated``). La API
aplica con ellos la exclusión efectiva (ADR-017) **al consultar** y distingue «índice no disponible» o «en
construcción» de «sin resultados».
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import unicodedata
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal

from app.domain.search.errors import SearchTooBroadError

SEARCH_DB: Final = "search.db"
SCHEMA_VERSION: Final = 2
#: Texto que se indexa por documento: acota el índice ante un Markdown de cientos de MB.
MAX_INDEXED_CHARS: Final = 2_000_000
#: JSON hermano más grande que se lee para sacar ``source_path`` (más allá, modo degradado).
MAX_JSON_BYTES: Final = 64 * 1024 * 1024
BATCH: Final = 200
#: Marcas de las coincidencias en el fragmento: el cliente las pinta como texto, nunca como HTML.
MARK_START: Final = "\u0002"
MARK_END: Final = "\u0003"
_TOKEN: Final = re.compile(r"[\w]+", re.UNICODE)
#: Palabras por consulta y longitud mínima de cada una (una letra sola casa con casi todo el índice).
MAX_TOKENS: Final = 8
MIN_TOKEN: Final = 2
#: Tiempo máximo de una consulta en la API antes de pedir que se concrete.
QUERY_SECONDS: Final = 5.0
#: Presupuesto de los fragmentos de una página, dentro de ``QUERY_SECONDS``. ``snippet()`` no se puede interrumpir y
#: su coste crece con el cuadrado de las apariciones de los términos en el documento: agotado el presupuesto, el resto
#: de la página sale sin fragmento.
SNIPPET_SECONDS: Final = 2.0
#: Letras mínimas de una palabra para marcarla en el fragmento: las más cortas casan como prefijo con media lengua
#: (``"de"*`` → de, del, desde…) y disparan el coste de ``snippet()`` (medido: 3,8 s en un documento).
MIN_SNIPPET_TOKEN: Final = 4
_SCHEMA: Final = (
    "CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(path UNINDEXED, source UNINDEXED, truncated UNINDEXED, "
    "title, body, tokenize='unicode61 remove_diacritics 2')",
    "CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, mtime_ns INTEGER NOT NULL, size INTEGER NOT NULL, "
    "doc_id INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
)
#: Columna ``body`` de ``docs`` (para ``snippet``).
_BODY_COLUMN: Final = 4

IndexStatus = Literal["ready", "missing", "building"]
#: ``(ruta del .md relativa a Conversión/, source_path relativo del JSON o None) -> excluido``.
ExcludedFn = Callable[[str, str | None], bool]


@dataclass(frozen=True)
class IndexStats:
    """Resultado de un reindexado: documentos añadidos, actualizados, quitados y total en el índice."""

    added: int = 0
    updated: int = 0
    removed: int = 0
    total: int = 0
    truncated: int = 0
    unreadable: int = 0


@dataclass(frozen=True)
class SearchHit:
    """Documento que coincide: Markdown relativo a ``Conversión/``, título, fragmento con las coincidencias marcadas y
    si el documento se indexó solo en parte."""

    output_path: str
    title: str
    snippet: str
    truncated: bool = False


@dataclass(frozen=True)
class SearchResult:
    """Página de coincidencias con el estado del índice.

    ``status``: ``ready`` (se puede buscar), ``missing`` (no existe o es de un esquema anterior: hay que reindexar) o
    ``building`` (el worker lo está creando). ``truncated_total``: documentos visibles indexados solo en parte.
    """

    hits: list[SearchHit]
    total: int
    indexed_at: datetime | None
    status: IndexStatus
    truncated_total: int = 0


def search_db(project_state: Path) -> Path:
    """Índice del proyecto dentro de su carpeta de estado."""
    return project_state / SEARCH_DB


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, SCHEMA_VERSION):
        conn.executescript("DROP TABLE IF EXISTS docs; DROP TABLE IF EXISTS files; DROP TABLE IF EXISTS meta;")
    for statement in _SCHEMA:
        conn.execute(statement)
    if version != SCHEMA_VERSION:
        # Índice nuevo o reconstruido: «en construcción» hasta terminar la primera pasada completa.
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('complete', '0')")
    conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    conn.commit()
    return conn


def _title(text: str, fallback: str) -> str:
    for line in text.splitlines()[:200]:
        stripped = line.strip()
        if stripped.startswith("#"):
            return stripped.lstrip("#").strip()[:300] or fallback
    return fallback


def _markdown_files(root: Path) -> dict[str, os.stat_result]:
    """``.md`` bajo ``root`` (relativos, con ``/``), sin seguir enlaces."""
    found: dict[str, os.stat_result] = {}
    for current, _dirnames, filenames in os.walk(root, followlinks=False):
        for name in filenames:
            if not name.lower().endswith(".md"):
                continue
            path = Path(current) / name
            try:
                stat = path.lstat()
            except OSError:
                continue
            if not path.is_symlink():
                found[path.relative_to(root).as_posix()] = stat
    return found


def source_path_of(markdown: Path) -> str | None:
    """``source_path`` del JSON hermano si es **relativo** (doc_organize ≥ 0.12.0, G23), con ``/`` y en NFC.

    ``None`` si no hay JSON, no se puede leer, es demasiado grande, no lo trae o es absoluto (JSON antiguos): el índice
    queda en modo degradado para ese documento y la exclusión se aplica a la ruta del ``.md``.
    """
    sibling = markdown.with_suffix(".json")
    try:
        if sibling.is_symlink() or not sibling.is_file() or sibling.stat().st_size > MAX_JSON_BYTES:
            return None
        with sibling.open(encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    value = data.get("source_path") if isinstance(data, dict) else None
    if not isinstance(value, str) or not value.strip():
        return None
    posix = value.replace("\\", "/")
    if posix.startswith("/") or re.match(r"^[A-Za-z]:/", posix) or any(p == ".." for p in posix.split("/")):
        return None
    return unicodedata.normalize("NFC", posix.strip("/"))


def reindex(
    index: Path,
    conversion_dir: Path,
    *,
    check_cancelled: Callable[[], None] = lambda: None,
    on_progress: Callable[[int, int], None] = lambda done, total: None,
) -> IndexStats:
    """Pone el índice al día con los ``.md`` de ``conversion_dir`` (incremental por ``mtime`` y tamaño).

    Args:
        index: ``search.db`` del proyecto.
        conversion_dir: Carpeta ``Conversión/`` del proyecto (si no existe, el índice queda vacío).
        check_cancelled: Punto seguro de parada (lanza para cancelar); lo indexado hasta ahí queda guardado.
        on_progress: ``(hechos, total)`` de los ficheros revisados.
    """
    files = _markdown_files(conversion_dir) if conversion_dir.is_dir() else {}
    added = updated = removed = unreadable = 0
    with closing(_connect(index)) as conn:
        known = {
            row[0]: (row[1], row[2], row[3]) for row in conn.execute("SELECT path, mtime_ns, size, doc_id FROM files")
        }
        for gone in known.keys() - files.keys():
            conn.execute("DELETE FROM docs WHERE rowid = ?", (known[gone][2],))
            conn.execute("DELETE FROM files WHERE path = ?", (gone,))
            removed += 1
        conn.commit()
        for done, (rel, stat) in enumerate(sorted(files.items()), start=1):
            previous = known.get(rel)
            if previous is None or previous[:2] != (stat.st_mtime_ns, stat.st_size):
                markdown = conversion_dir / rel
                try:
                    with markdown.open(encoding="utf-8", errors="replace") as handle:
                        text = handle.read(MAX_INDEXED_CHARS + 1)
                except OSError:
                    unreadable += 1
                    continue
                truncated = len(text) > MAX_INDEXED_CHARS
                text = text[:MAX_INDEXED_CHARS]
                if previous is not None:
                    conn.execute("DELETE FROM docs WHERE rowid = ?", (previous[2],))
                cursor = conn.execute(
                    "INSERT INTO docs (path, source, truncated, title, body) VALUES (?, ?, ?, ?, ?)",
                    (rel, source_path_of(markdown), int(truncated), _title(text, Path(rel).stem), text),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO files (path, mtime_ns, size, doc_id) VALUES (?, ?, ?, ?)",
                    (rel, stat.st_mtime_ns, stat.st_size, cursor.lastrowid),
                )
                if previous is None:
                    added += 1
                else:
                    updated += 1
            if done % BATCH == 0:
                conn.commit()
                on_progress(done, len(files))
                check_cancelled()
        truncated_total = conn.execute("SELECT count(*) FROM docs WHERE truncated = 1").fetchone()[0]
        conn.executemany(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            [
                ("indexed_at", datetime.now(UTC).isoformat()),
                ("complete", "1"),
                ("unreadable", str(unreadable)),
            ],
        )
        conn.commit()
        on_progress(len(files), len(files))
    return IndexStats(
        added=added,
        updated=updated,
        removed=removed,
        total=len(files),
        truncated=int(truncated_total),
        unreadable=unreadable,
    )


def match_query(text: str) -> str | None:
    """Consulta FTS5 segura a partir de lo que escribe el usuario: cada palabra entre comillas y con prefijo (``*``),
    todas obligatorias. Nada de la sintaxis FTS5 (``OR``, ``NEAR``, ``column:``) llega tal cual."""
    tokens = _tokens(text)
    return " ".join(f'"{token}"*' for token in tokens) or None


def _tokens(text: str) -> list[str]:
    return [token for token in _TOKEN.findall(text) if len(token) >= MIN_TOKEN][:MAX_TOKENS]


def snippet_query(text: str) -> str | None:
    """Términos que se marcan en el fragmento: un subconjunto de ``match_query`` (todo documento que casa con esta
    también casa con aquella). Solo las palabras de ``MIN_SNIPPET_TOKEN`` letras o más, con prefijo; si no hay
    ninguna, todas sin prefijo (``"de"`` y no ``"de"*``)."""
    tokens = _tokens(text)
    long = [token for token in tokens if len(token) >= MIN_SNIPPET_TOKEN]
    if long:
        return " ".join(f'"{token}"*' for token in long)
    return " ".join(f'"{token}"' for token in tokens) or None


def _like_prefix(folder: str) -> str:
    return folder.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"


def _status(conn: sqlite3.Connection) -> tuple[IndexStatus, datetime | None]:
    """Estado del índice abierto en solo lectura (esquema, primera pasada terminada y fecha)."""
    if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        return "missing", None
    rows = dict(conn.execute("SELECT key, value FROM meta WHERE key IN ('indexed_at', 'complete')").fetchall())
    indexed_at = datetime.fromisoformat(rows["indexed_at"]) if "indexed_at" in rows else None
    if rows.get("complete") != "1" or indexed_at is None:
        return "building", indexed_at
    return "ready", indexed_at


def search(
    index: Path,
    text: str,
    *,
    folders: list[str] | None = None,
    excluded: ExcludedFn | None = None,
    limit: int,
    offset: int,
) -> SearchResult:
    """Documentos que contienen todas las palabras de ``text``, los más relevantes primero.

    Args:
        folders: Solo salidas de estas carpetas de origen (``""`` = la raíz, sin filtro); ``None`` = todas.
        excluded: Exclusión efectiva del proyecto (ADR-017), aplicada dentro de la consulta: el total, la página y el
            recuento de truncados salen ya sin lo excluido.

    Raises:
        SearchTooBroadError: La consulta pasa de ``QUERY_SECONDS``.
    """
    query = match_query(text)
    if not index.is_file():
        return SearchResult([], 0, None, "missing")
    deadline = time.monotonic() + QUERY_SECONDS
    with closing(sqlite3.connect(f"file:{index.as_posix()}?mode=ro", uri=True, timeout=10)) as conn:
        try:
            status, indexed_at = _status(conn)
        except sqlite3.OperationalError:  # el worker lo está creando o cambiando de esquema
            return SearchResult([], 0, None, "building")
        if status != "ready":
            return SearchResult([], 0, indexed_at, status)
        conditions: list[str] = []
        params: list[object] = []
        if folders is not None and "" not in folders:
            if not folders:
                return SearchResult([], 0, indexed_at, status)
            conditions.append("(" + " OR ".join("path LIKE ? ESCAPE '\\'" for _ in folders) + ")")
            params.extend(_like_prefix(folder) for folder in folders)
        if excluded is not None:
            conn.create_function("dow_excluded", 2, lambda p, s: int(excluded(p, s)), deterministic=True)
            conditions.append("NOT dow_excluded(path, source)")
        visible = " AND ".join(conditions) or "1"
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
        try:
            truncated_total = conn.execute(
                f"SELECT count(*) FROM docs WHERE truncated = 1 AND {visible}",  # noqa: S608 - fijo
                params,
            ).fetchone()[0]
            if query is None:
                return SearchResult([], 0, indexed_at, status, int(truncated_total))
            where = f"docs MATCH ? AND {visible}"
            total = conn.execute(f"SELECT count(*) FROM docs WHERE {where}", [query, *params]).fetchone()[0]  # noqa: S608
            rows = conn.execute(
                f"SELECT rowid, path, title, truncated FROM docs "  # noqa: S608
                f"WHERE {where} ORDER BY rank LIMIT ? OFFSET ?",
                [query, *params, limit, offset],
            ).fetchall()
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc):
                raise SearchTooBroadError("Concreta más la búsqueda: añade palabras menos comunes.") from None
            raise
        snippets = _snippets(conn, snippet_query(text), [r[0] for r in rows], deadline)
    hits = [SearchHit(output_path=r[1], title=r[2], snippet=snippets.get(r[0], ""), truncated=bool(r[3])) for r in rows]
    return SearchResult(hits, int(total), indexed_at, status, int(truncated_total))


def _snippets(conn: sqlite3.Connection, query: str | None, rowids: list[int], deadline: float) -> dict[int, str]:
    """Fragmento de cada fila de la página, uno a uno y dentro del presupuesto; las que no llegan, sin fragmento."""
    found: dict[int, str] = {}
    if query is None:
        return found
    stop = min(deadline, time.monotonic() + SNIPPET_SECONDS)
    for rowid in rowids:
        if time.monotonic() >= stop:
            break
        try:
            row = conn.execute(
                f"SELECT snippet(docs, {_BODY_COLUMN}, ?, ?, '…', 16) FROM docs "  # noqa: S608 - columna fija
                "WHERE docs MATCH ? AND rowid = ?",
                [MARK_START, MARK_END, query, rowid],
            ).fetchone()
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc):
                break
            raise
        if row is not None:
            found[rowid] = row[0]
    return found
