"""Generaciones del índice de pasajes (§8.2): ``/data/projects/<id>/passages/<gen>.db`` y el puntero ``current``.

Solo el worker escribe. Una actualización copia la generación vigente (API de backup de SQLite), aplica altas,
cambios y bajas y, si termina, publica la nueva con ``os.replace`` del puntero (atómico). Si falla o se cancela, el
puntero no cambia y la generación a medias se borra. Se conserva la generación anterior a la publicada, por si una
lectura la tiene abierta.

Los metadatos de ámbito (dominio, tipo, etiquetas, vigencia) **no** se guardan aquí: se leen de ``config.db`` al
consultar, así que un ``context_build`` no obliga a regenerar.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Callable, Iterable, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from app.domain.passages.build import BUILD_VERSION, build_document
from app.domain.passages.model import ConversionRecord, Coverage
from app.domain.passages.text import code_key, markdown_title, nfc

PASSAGES_DIR: Final = "passages"
POINTER: Final = "current"
BUILDING_MARK: Final = "building"
#: Índice por documento de la 3.8.0 y anteriores: se borra al publicar la primera generación.
LEGACY_SEARCH_DB: Final = "search.db"
#: 2 (3.19.0): páginas sin texto y sin procesar de cada documento.
SCHEMA_VERSION: Final = 2
#: Versión del índice: esquema y reglas de construcción. Si cambia, la generación nueva se construye desde cero.
INDEX_VERSION: Final = f"{SCHEMA_VERSION}.{BUILD_VERSION}"
BATCH: Final = 100
TOKENIZER: Final = "unicode61 remove_diacritics 2"

_SCHEMA: Final = (
    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE documents (doc_id INTEGER PRIMARY KEY, output TEXT NOT NULL UNIQUE, folder TEXT NOT NULL, "
    "source TEXT, context_key TEXT, title TEXT NOT NULL, md_mtime_ns INTEGER NOT NULL, md_size INTEGER NOT NULL, "
    "json_mtime_ns INTEGER, json_size INTEGER, sha256 TEXT, format_version TEXT, converter_version TEXT, "
    "page_count INTEGER, pages_seen INTEGER NOT NULL DEFAULT 0, pages_without_text INTEGER, pages_unknown INTEGER, "
    "coverage TEXT NOT NULL, "
    "truncated INTEGER NOT NULL DEFAULT 0, degraded TEXT, reason TEXT, passages INTEGER NOT NULL DEFAULT 0)",
    "CREATE INDEX ix_documents_reason ON documents (reason)",
    "CREATE TABLE passage_rows (rowid INTEGER PRIMARY KEY, doc_id INTEGER NOT NULL, passage_id TEXT NOT NULL, "
    "kind TEXT NOT NULL, ordinal INTEGER NOT NULL, pages TEXT NOT NULL, structured INTEGER NOT NULL, sheet INTEGER, "
    "content_hash TEXT NOT NULL, title TEXT NOT NULL, section TEXT NOT NULL, body TEXT NOT NULL)",
    "CREATE INDEX ix_passage_rows_doc ON passage_rows (doc_id)",
    f"CREATE VIRTUAL TABLE passages USING fts5(title, section, body, content='passage_rows', content_rowid='rowid', "
    f"tokenize='{TOKENIZER}')",
    # Títulos y rutas con trigram: códigos y nombres de fichero (medido en la fase 11: no en cuerpos).
    "CREATE VIRTUAL TABLE titles USING fts5(doc_id UNINDEXED, text, tokenize='trigram')",
    "CREATE TABLE conversion_errors (folder TEXT NOT NULL, source TEXT NOT NULL, PRIMARY KEY (folder, source))",
)

#: ``(carpeta, source_path) -> páginas del PDF original o None`` (lo da el worker, con el resolvedor de ubicaciones).
PageCounter = Callable[[str, str], int | None]
#: Lector del JSON (la capa de integración); lanza una excepción con ``reason`` si no se puede leer.
JsonReader = Callable[[Path], ConversionRecord]


@dataclass(frozen=True)
class UpdateStats:
    """Resultado de una actualización."""

    generation: str
    documents: int
    passages: int
    added: int
    updated: int
    removed: int
    not_indexed: dict[str, int]
    unknown_coverage: int
    truncated: int


def passages_dir(project_state: Path) -> Path:
    return project_state / PASSAGES_DIR


def current_generation(project_state: Path) -> Path | None:
    """Fichero de la generación publicada, o ``None`` si no hay ninguna."""
    root = passages_dir(project_state)
    try:
        name = (root / POINTER).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not name or "/" in name or "\\" in name or not name.endswith(".db"):
        return None
    path = root / name
    return path if path.is_file() else None


def is_building(project_state: Path) -> bool:
    return (passages_dir(project_state) / BUILDING_MARK).exists()


def folder_of(output: str, folders: Iterable[str]) -> str:
    """Carpeta de origen de una salida (la más larga que la contiene; ``""`` = la raíz). Compara en NFC: las salidas
    de un recurso SMB servido desde macOS pueden llegar en NFD."""
    output = nfc(output)
    best = ""
    for folder in folders:
        name = nfc(folder)
        if name and (output == name or output.startswith(f"{name}/")) and len(name) > len(best):
            best = folder
    return best


def in_project(output: str, folders: Sequence[str]) -> bool:
    """Si la salida cae en alguna de las carpetas **actuales** del proyecto (las de una carpeta que se quitó siguen en
    ``Conversión/`` hasta vaciar el histórico, y no se muestran)."""
    return "" in folders or folder_of(output, folders) != ""


def context_key(folder: str, source: str | None) -> str | None:
    """Clave del documento en el contexto (``<carpeta>/<ruta>``, relativa a la ubicación de origen)."""
    if source is None:
        return None
    return f"{folder}/{source}" if folder else source


def _markdown_files(root: Path) -> dict[str, tuple[Path, os.stat_result]]:
    found: dict[str, tuple[Path, os.stat_result]] = {}
    for current, _dirs, files in os.walk(root, followlinks=False):
        for name in files:
            if not name.lower().endswith(".md"):
                continue
            path = Path(current) / name
            try:
                stat = path.lstat()
            except OSError:
                continue
            if not path.is_symlink():
                found[path.relative_to(root).as_posix()] = (path, stat)
    return found


def _stat(path: Path) -> os.stat_result | None:
    try:
        return None if path.is_symlink() else path.stat()
    except OSError:
        return None


def _create(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    for statement in _SCHEMA:
        conn.execute(statement)
    conn.execute("INSERT INTO meta (key, value) VALUES ('index_version', ?)", (INDEX_VERSION,))
    conn.commit()
    return conn


def _copy_or_create(previous: Path | None, path: Path) -> sqlite3.Connection:
    if previous is not None:
        with closing(sqlite3.connect(f"file:{previous.as_posix()}?mode=ro", uri=True)) as source:
            row = source.execute("SELECT value FROM meta WHERE key = 'index_version'").fetchone()
            if row is not None and row[0] == INDEX_VERSION:
                target = sqlite3.connect(path)
                source.backup(target)
                return target
    return _create(path)


def _delete_passages(conn: sqlite3.Connection, doc_id: int) -> None:
    rows = conn.execute("SELECT rowid, title, section, body FROM passage_rows WHERE doc_id = ?", (doc_id,)).fetchall()
    conn.executemany("INSERT INTO passages (passages, rowid, title, section, body) VALUES ('delete', ?, ?, ?, ?)", rows)
    conn.execute("DELETE FROM passage_rows WHERE doc_id = ?", (doc_id,))
    conn.execute("DELETE FROM titles WHERE doc_id = ?", (doc_id,))


def _coverage(source: str | None, pages_seen: frozenset[int], page_count: int | None) -> Coverage:
    if source is None or not source.lower().endswith(".pdf"):
        return "not_applicable" if not pages_seen else "complete"
    if page_count is None or len(pages_seen) < page_count:
        return "unknown"
    return "complete"


def _index_document(
    conn: sqlite3.Connection,
    output: str,
    markdown: Path,
    md_stat: os.stat_result,
    *,
    folder: str,
    read_json: JsonReader,
    page_counter: PageCounter | None,
) -> None:
    """(Re)indexa una salida: fila en ``documents`` y sus pasajes (o el motivo de no indexarla)."""
    json_path = markdown.with_suffix(".json")
    json_stat = _stat(json_path)
    title = Path(output).stem
    row: dict[str, object] = {
        "output": output,
        "folder": folder,
        "title": title,
        "md_mtime_ns": md_stat.st_mtime_ns,
        "md_size": md_stat.st_size,
        "json_mtime_ns": json_stat.st_mtime_ns if json_stat else None,
        "json_size": json_stat.st_size if json_stat else None,
        "coverage": "not_applicable",
    }
    passages = []
    if json_stat is None:
        row["reason"] = "no_json"
    else:
        try:
            record = read_json(json_path)
            markdown_text = markdown.read_text(encoding="utf-8", errors="replace")
        except OSError:
            record, markdown_text = None, ""
            row["reason"] = "unreadable"
        except Exception as exc:  # noqa: BLE001 - el lector da el motivo (``unreadable`` o ``too_large``)
            record, markdown_text = None, ""
            row["reason"] = getattr(exc, "reason", "unreadable")
        if record is not None:
            built = build_document(record.chunks, markdown_text, format_version=record.format_number)
            passages = built.passages
            page_count = record.page_total  # inventario del formato 2: sin abrir el original
            if (
                page_count is None
                and page_counter is not None
                and record.source_path
                and record.source_path.lower().endswith(".pdf")
            ):
                page_count = page_counter(folder, record.source_path)
            row.update(
                source=record.source_path,
                context_key=context_key(folder, record.source_path),
                title=record.document_title or markdown_title(markdown_text) or record.title or title,
                sha256=record.sha256,
                format_version=record.format_version,
                converter_version=record.converter_version,
                page_count=page_count,
                pages_seen=len(built.pages_seen),
                pages_without_text=record.pages_without_text,
                pages_unknown=record.pages_unknown,
                coverage=_coverage(record.source_path, built.pages_seen, page_count),
                truncated=int(built.truncated),
                degraded=record.degraded,
                reason=None if passages else ("visual" if built.visual_only else "empty"),
                passages=len(passages),
            )
    columns = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    cursor = conn.execute(f"INSERT INTO documents ({columns}) VALUES ({marks})", list(row.values()))  # noqa: S608
    doc_id = cursor.lastrowid
    doc_title = str(row["title"])
    for passage in passages:
        values = (
            doc_id,
            passage.passage_id,
            passage.kind,
            passage.ordinal,
            json.dumps(list(passage.page_numbers)),
            int(passage.structured),
            passage.sheet,
            passage.content_hash,
            doc_title,
            passage.section,
            passage.text,
        )
        rowid = conn.execute(
            "INSERT INTO passage_rows (doc_id, passage_id, kind, ordinal, pages, structured, sheet, content_hash, "
            "title, section, body) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            values,
        ).lastrowid
        conn.execute(
            "INSERT INTO passages (rowid, title, section, body) VALUES (?, ?, ?, ?)",
            (rowid, doc_title, passage.section, passage.text),
        )
    conn.execute(
        "INSERT INTO titles (doc_id, text) VALUES (?, ?)", (doc_id, f" {code_key(doc_title)} | {code_key(output)} ")
    )


def update(
    project_state: Path,
    conversion_dir: Path,
    *,
    folders: Iterable[str],
    read_json: JsonReader,
    page_counter: PageCounter | None = None,
    conversion_errors: Iterable[tuple[str, str]] | None = (),
    check_cancelled: Callable[[], None] = lambda: None,
    on_progress: Callable[[int, int], None] = lambda done, total: None,
) -> UpdateStats:
    """Construye y publica una generación nueva con las salidas de ``conversion_dir`` (incremental por ``mtime`` y
    tamaño del ``.md`` y del JSON). ``conversion_errors``: ``(carpeta, source_path)`` con error de conversión según la
    caché de doc_organize (no tienen salida, pero cuentan como no indexados); ``None`` = no se pudieron leer (origen
    inaccesible) y se conservan los de la generación anterior, para no dar por completa una cobertura que no lo es."""
    root = passages_dir(project_state)
    root.mkdir(parents=True, exist_ok=True)
    folder_list = list(folders)
    previous = current_generation(project_state)
    generation = f"g{time.time_ns()}.db"
    target = root / generation
    marker = root / BUILDING_MARK
    marker.write_text(generation, encoding="utf-8")
    added = updated = removed = 0
    try:
        conn = _copy_or_create(previous, target)
        with closing(conn):
            files = _markdown_files(conversion_dir) if conversion_dir.is_dir() else {}
            known = {
                output: (doc_id, md_mtime, md_size, json_mtime, json_size)
                for doc_id, output, md_mtime, md_size, json_mtime, json_size in conn.execute(
                    "SELECT doc_id, output, md_mtime_ns, md_size, json_mtime_ns, json_size FROM documents"
                )
            }
            for gone in known.keys() - files.keys():
                _delete_passages(conn, known[gone][0])
                conn.execute("DELETE FROM documents WHERE doc_id = ?", (known[gone][0],))
                removed += 1
            for done, (output, (markdown, md_stat)) in enumerate(sorted(files.items()), start=1):
                json_stat = _stat(markdown.with_suffix(".json"))
                signature = (
                    md_stat.st_mtime_ns,
                    md_stat.st_size,
                    json_stat.st_mtime_ns if json_stat else None,
                    json_stat.st_size if json_stat else None,
                )
                previous_row = known.get(output)
                if previous_row is None or previous_row[1:] != signature:
                    if previous_row is not None:
                        _delete_passages(conn, previous_row[0])
                        conn.execute("DELETE FROM documents WHERE doc_id = ?", (previous_row[0],))
                        updated += 1
                    else:
                        added += 1
                    _index_document(
                        conn,
                        output,
                        markdown,
                        md_stat,
                        folder=folder_of(output, folder_list),
                        read_json=read_json,
                        page_counter=page_counter,
                    )
                if done % BATCH == 0:
                    conn.commit()
                    on_progress(done, len(files))
                    check_cancelled()
            if conversion_errors is not None:
                conn.execute("DELETE FROM conversion_errors")
                conn.executemany(
                    "INSERT OR IGNORE INTO conversion_errors (folder, source) VALUES (?, ?)", list(conversion_errors)
                )
            conn.executemany(
                "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                [("built_at", datetime.now(UTC).isoformat()), ("generation", generation)],
            )
            conn.commit()
            conn.execute("INSERT INTO passages (passages) VALUES ('optimize')")
            conn.commit()
            stats = _stats(conn, generation, added, updated, removed)
        _publish(root, generation, keep=previous)
        on_progress(len(files), len(files))
        return stats
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    finally:
        marker.unlink(missing_ok=True)


def _stats(conn: sqlite3.Connection, generation: str, added: int, updated: int, removed: int) -> UpdateStats:
    reasons = dict(conn.execute("SELECT reason, count(*) FROM documents WHERE reason IS NOT NULL GROUP BY reason"))
    errors = conn.execute("SELECT count(*) FROM conversion_errors").fetchone()[0]
    if errors:
        reasons["conversion_error"] = int(errors)
    documents, passages, unknown, truncated = conn.execute(
        "SELECT count(*), coalesce(sum(passages), 0), coalesce(sum(coverage = 'unknown'), 0), "
        "coalesce(sum(truncated), 0) FROM documents WHERE reason IS NULL"
    ).fetchone()
    return UpdateStats(
        generation=generation,
        documents=int(documents),
        passages=int(passages),
        added=added,
        updated=updated,
        removed=removed,
        not_indexed={str(k): int(v) for k, v in reasons.items()},
        unknown_coverage=int(unknown),
        truncated=int(truncated),
    )


def _publish(root: Path, generation: str, *, keep: Path | None) -> None:
    """Puntero atómico a la generación nueva; borra las generaciones que ya no son ni la nueva ni la anterior."""
    temporary = root / f"{POINTER}.tmp"
    temporary.write_text(generation, encoding="utf-8")
    os.replace(temporary, root / POINTER)
    survivors = {generation, keep.name if keep is not None else ""}
    legacy = root.parent / LEGACY_SEARCH_DB
    stale = [old for old in root.glob("g*.db") if old.name not in survivors]
    stale += [Path(f"{legacy}{suffix}") for suffix in ("", "-wal", "-shm")]
    for old in stale:
        try:
            old.unlink(missing_ok=True)
        except OSError:  # abierto por una lectura (Windows): se borra en la siguiente publicación
            continue
