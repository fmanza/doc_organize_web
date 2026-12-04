"""Línea base del chat documental (fase 11): artefactos de conversión y búsqueda actual, **solo cifras agregadas**.

Repite la revisión del §2.5 de ``docs/plan/PROMPT_CHAT_DOCUMENTAL.md`` sobre la carpeta ``Conversión/`` que se le
indique y mide la búsqueda de texto completo (§3.2): tamaño del índice, truncados, no indexados, latencias y, con un
conjunto de consultas etiquetado, Recall@k, nDCG@k y MRR. Propone los umbrales del §8.1 (tope de ventana y umbral de
texto repetido) para fijarlos en el ADR-019.

**Privacidad**: el informe solo contiene números, extensiones y nombres de métricas; nunca texto, títulos ni rutas de
los documentos (lo comprueba ``tests/unit/test_measure_chat_baseline.py``). Lee los JSON y Markdown como ficheros y
``cache.db`` en solo lectura (tabla ``cache_entries`` de doc_organize 2.15.2); no importa doc_organize ni escribe nada
fuera de ``--out``.

    uv run --frozen python scripts/measure_chat_baseline.py --conversion /ruta/salidas/Conversión \
        --search-db /ruta/estado/search.db --cache-db /ruta/estado/2024/cache.db \
        --queries consultas.json --out ../build/logs/chat_baseline.json

Sin ``--conversion`` mide el corpus sintético de los tests (``--synthetic``), útil para comprobar el script.

``--engine passages`` (fase 12, por omisión) construye el índice de pasajes del chat en una carpeta temporal local y
mide su tamaño, sus no indexados, la latencia y la evaluación con ``search_passages`` (lo mismo que ``/search`` y el
chat). ``--engine legacy`` repite la medición de la fase 11 sobre ``search.db`` (esquema 2), para comparar.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import statistics
import sys
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.domain.search.evaluation import QuerySet, evaluate, percentile  # noqa: E402
from app.domain.search.index import SCHEMA_VERSION, search  # noqa: E402

#: Formato del informe (cambia si cambian las claves).
REPORT_VERSION = 1
SHORT_CHARS = 40
LONG_CHARS = 8000
#: Estimación de tokens por caracteres (texto europeo; la ventana real de cada modelo se mide en la fase 13).
CHARS_PER_TOKEN = 4
WINDOW_CANDIDATES = (256, 384, 512, 768, 1024)
REPEAT_GRID = ((30, 3), (30, 5), (30, 10), (60, 5))
TRIGRAM_SAMPLE = 2000
_TRIPLET = re.compile(r"[^,.\n]{1,200}, [^=\n]{1,200} = [^.\n]*\.")
_LEADER = re.compile(r"(\.{5,}|…{3,}|(\s\.){4,})\s*\d+\s*$", re.MULTILINE)
_SPACES = re.compile(r"\s+")
_HEADING = re.compile(r"^(#{1,6})\s", re.MULTILINE)
_EN = frozenset({"the", "a", "an", "of", "and", "with", "showing", "is", "for", "in", "on"})
_ES = frozenset({"el", "la", "los", "las", "de", "que", "y", "con", "en", "un", "una", "por"})


# --- lectura -----------------------------------------------------------------------------------------------------


def _pairs(conversion: Path) -> Iterator[tuple[Path, Path | None]]:
    """``(markdown, json o None)`` bajo ``conversion``, sin seguir enlaces."""
    for md in sorted(conversion.rglob("*.md")):
        if md.is_symlink() or not md.is_file():
            continue
        sibling = md.with_suffix(".json")
        yield md, sibling if sibling.is_file() and not sibling.is_symlink() else None


def _load(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _normalize(text: str) -> str:
    return _SPACES.sub(" ", unicodedata.normalize("NFC", text)).strip().casefold()


def _kind(source: object) -> str:
    if not isinstance(source, str) or "." not in source.rsplit("/", 1)[-1]:
        return "desconocido"
    return source.rsplit(".", 1)[-1].lower()[:10]


def _language(text: str) -> str:
    words = re.findall(r"[a-záéíóúñü]+", text.lower())
    en = sum(w in _EN for w in words)
    es = sum(w in _ES for w in words)
    return "en" if en > es else "es" if es > en else "?"


def _pct(part: float, whole: float) -> float:
    return round(100 * part / whole, 2) if whole else 0.0


def _dist(values: Sequence[float]) -> dict[str, float]:
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "p5": round(percentile(values, 0.05), 1),
        "p50": round(percentile(values, 0.5), 1),
        "p95": round(percentile(values, 0.95), 1),
        "max": round(max(values), 1),
        "mean": round(statistics.fmean(values), 1),
    }


# --- artefactos (§2.5) -------------------------------------------------------------------------------------------


def _sections(chunks: list[dict[str, Any]]) -> list[int]:
    """Longitud en caracteres de cada racha de fragmentos consecutivos con el mismo título (§8.1)."""
    lengths: list[int] = []
    current: tuple[str, ...] | None = None
    for chunk in chunks:
        key = tuple(chunk.get("headings") or [])
        if key != current or not lengths:
            lengths.append(0)
            current = key
        lengths[-1] += len(chunk.get("text") or "")
    return lengths


def measure_artifacts(conversion: Path) -> dict[str, Any]:
    """Cifras del §2.5 sobre una carpeta ``Conversión/``."""
    docs = with_json = legacy = nfd = 0
    md_bytes = json_bytes = 0
    per_doc: list[int] = []
    lengths: list[int] = []
    section_lengths: list[int] = []
    heading_counts: Counter[str] = Counter()
    by_kind: Counter[str] = Counter()
    pages_by_kind: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # [con páginas, fragmentos]
    long_by_kind: Counter[str] = Counter()
    triplets = triplet_docs = toc_chunks = 0
    literal = literal_total = 0
    literal_miss: Counter[str] = Counter()
    descriptions = descriptions_in_text = 0
    description_lang: Counter[str] = Counter()
    md_markers: Counter[str] = Counter()
    md_levels: Counter[str] = Counter()
    repeated_docs: Counter[tuple[int, int]] = Counter()
    repeated_chunks: Counter[tuple[int, int]] = Counter()
    for md, js in _pairs(conversion):
        docs += 1
        md_bytes += md.stat().st_size
        markdown = md.read_text(encoding="utf-8", errors="replace")
        md_markers["image"] += markdown.count("<!-- image -->")
        md_markers["formula"] += markdown.count("<!-- formula -->")
        md_levels.update(f"h{len(m.group(1))}" for m in _HEADING.finditer(markdown))
        if unicodedata.normalize("NFC", md.name) != md.name:
            nfd += 1
        data = _load(js) if js else None
        if data is None:
            continue
        with_json += 1
        json_bytes += js.stat().st_size if js else 0
        source = data.get("source_path")
        if isinstance(source, str) and (source.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", source)):
            legacy += 1
        kind = _kind(source)
        by_kind[kind] += 1
        chunks = [c for c in data.get("chunks") or [] if isinstance(c, dict)]
        per_doc.append(len(chunks))
        section_lengths.extend(_sections(chunks))
        flat_md = _normalize(markdown)
        doc_has_triplets = False
        texts: Counter[str] = Counter()
        for chunk in chunks:
            text = str(chunk.get("text") or "")
            lengths.append(len(text))
            texts[text.strip()] += 1
            headings = chunk.get("headings") or []
            heading_counts["0" if not headings else "1" if len(headings) == 1 else "2+"] += 1
            pages_by_kind[kind][1] += 1
            if chunk.get("page_numbers"):
                pages_by_kind[kind][0] += 1
            if len(text) > LONG_CHARS:
                long_by_kind[kind] += 1
            is_triplet = len(_TRIPLET.findall(text)) >= 2
            if is_triplet:
                triplets += 1
                doc_has_triplets = True
            if len(_LEADER.findall(text)) >= 3:
                toc_chunks += 1
            literal_total += 1
            if _normalize(text) in flat_md:
                literal += 1
            else:
                literal_miss["triplet_table" if is_triplet else "other"] += 1
            for description in chunk.get("image_descriptions") or []:
                if isinstance(description, str) and description.strip():
                    descriptions += 1
                    description_lang[_language(description)] += 1
                    if description.strip() in text:
                        descriptions_in_text += 1
        triplet_docs += doc_has_triplets
        for min_len, min_count in REPEAT_GRID:
            hits = sum(n for t, n in texts.items() if len(t) > min_len and n >= min_count)
            if hits:
                repeated_docs[(min_len, min_count)] += 1
                repeated_chunks[(min_len, min_count)] += hits
    total_chunks = len(lengths)
    return {
        "documents": docs,
        "with_json": with_json,
        "markdown_without_json": docs - with_json,
        "legacy_absolute_source_path": legacy,
        "nfd_names": nfd,
        "bytes": {"markdown": md_bytes, "json": json_bytes},
        "documents_by_type": dict(by_kind.most_common()),
        "chunks": {
            "total": total_chunks,
            "per_document": _dist(per_doc),
            "length_chars": _dist(lengths),
            "short_pct": _pct(sum(1 for n in lengths if n < SHORT_CHARS), total_chunks),
            "long_by_type": dict(long_by_kind.most_common()),
            "headings_pct": {k: _pct(v, total_chunks) for k, v in sorted(heading_counts.items())},
            "page_numbers_pct_by_type": {k: _pct(v[0], v[1]) for k, v in sorted(pages_by_kind.items())},
        },
        "sections_chars": _dist(section_lengths),
        "tables": {"triplet_chunks": triplets, "documents_with_triplets": triplet_docs},
        "toc_chunks": toc_chunks,
        "json_markdown_literal_pct": _pct(literal, literal_total),
        "json_markdown_misses": dict(literal_miss),
        "image_descriptions": {
            "total": descriptions,
            "inside_text": descriptions_in_text,
            "language": dict(description_lang),
        },
        "markdown": {"markers": dict(md_markers), "heading_levels": dict(sorted(md_levels.items()))},
        "repeated": {
            f">{min_len}c x{min_count}": {
                "documents_pct": _pct(repeated_docs[(min_len, min_count)], with_json),
                "chunks_pct": _pct(repeated_chunks[(min_len, min_count)], total_chunks),
            }
            for min_len, min_count in REPEAT_GRID
        },
    }


def propose_thresholds(artifacts: dict[str, Any]) -> dict[str, Any]:
    """Propuesta de umbrales del §8.1 a partir de las cifras (a confirmar en el ADR-019)."""
    sections = artifacts["sections_chars"]
    midpoint_tokens = (
        (sections.get("p50", 0) + sections.get("p95", 0)) / 2 / CHARS_PER_TOKEN if sections.get("n") else 0
    )
    window = next((c for c in WINDOW_CANDIDATES if c >= midpoint_tokens), WINDOW_CANDIDATES[-1])
    return {
        "window_tokens": window,
        "window_rule": "menor candidato >= punto medio entre p50 y p95 de las secciones, en tokens (caracteres / 4)",
        "repeated": {"min_chars": 30, "min_occurrences": 5},
        "repeated_rule": "valor del §2.5; la tabla 'repeated' muestra su efecto frente a los vecinos",
    }


# --- búsqueda actual (§3.2) --------------------------------------------------------------------------------------


def _cache_statuses(cache_dbs: Iterable[Path]) -> dict[str, int]:
    statuses: Counter[str] = Counter()
    for path in cache_dbs:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as conn:
            for status, count in conn.execute(
                "SELECT coalesce(conversion_status, 'none'), count(*) FROM cache_entries GROUP BY 1"
            ):
                statuses[str(status)] += int(count)
    return dict(statuses)


def measure_search(
    index: Path, conversion: Path | None, cache_dbs: Sequence[Path], queries: QuerySet | None
) -> dict[str, Any]:
    """Tamaño, estado, truncados, no indexados y, con consultas, calidad y latencia de ``/search``."""
    result: dict[str, Any] = {"index_exists": index.is_file()}
    if index.is_file():
        sizes = [p.stat().st_size for p in (index, Path(f"{index}-wal")) if p.is_file()]
        result["index_bytes"] = sum(sizes)
        with closing(sqlite3.connect(f"file:{index.as_posix()}?mode=ro", uri=True)) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            result["schema_version"] = version
            if version == SCHEMA_VERSION:
                result["indexed"] = conn.execute("SELECT count(*) FROM docs").fetchone()[0]
                result["truncated"] = conn.execute("SELECT count(*) FROM docs WHERE truncated = 1").fetchone()[0]
                result["degraded_no_source"] = conn.execute(
                    "SELECT count(*) FROM docs WHERE source IS NULL"
                ).fetchone()[0]
                indexed_paths = {row[0] for row in conn.execute("SELECT path FROM files")}
                if conversion is not None and conversion.is_dir():
                    outputs = {md.relative_to(conversion).as_posix() for md, _ in _pairs(conversion)}
                    result["not_indexed_outputs"] = len(outputs - indexed_paths)
    if cache_dbs:
        statuses = _cache_statuses(cache_dbs)
        result["cache_conversion_status"] = statuses
        result["not_indexed_by_conversion"] = sum(n for s, n in statuses.items() if s != "success")
    if result.get("schema_version") == SCHEMA_VERSION:
        result["latency_probe"] = latency_probe(index)
    if queries is not None and result.get("schema_version") == SCHEMA_VERSION:

        def retrieve(question: str) -> list[str]:
            return [hit.output_path for hit in search(index, question, limit=10, offset=0).hits]

        result["evaluation"] = evaluate(queries, retrieve).as_dict()
    return result


PROBE_TERMS = 60


def latency_probe(index: Path, *, terms: int = PROBE_TERMS) -> dict[str, Any]:
    """Latencia de ``search()`` con términos del propio índice repartidos por frecuencia (raros, medios y comunes, y
    pares de ellos). Solo devuelve tiempos y recuentos: los términos no salen del proceso."""
    with closing(sqlite3.connect(f"file:{index.as_posix()}?mode=ro", uri=True)) as conn:
        conn.execute("CREATE VIRTUAL TABLE temp.vocab USING fts5vocab(main, docs, 'row')")
        rows = conn.execute("SELECT term, doc FROM vocab WHERE length(term) >= 4 ORDER BY doc").fetchall()
    if not rows:
        return {"measured": False}
    step = max(1, len(rows) // terms)
    picked = rows[::step][:terms]
    groups: dict[str, list[str]] = {
        "rare": [t for t, _ in picked[: len(picked) // 3]],
        "medium": [t for t, _ in picked[len(picked) // 3 : 2 * len(picked) // 3]],
        "common": [t for t, _ in picked[2 * len(picked) // 3 :]],
    }
    groups["pairs"] = [f"{a} {b}" for a, b in zip(groups["common"], groups["medium"], strict=False)]
    out: dict[str, Any] = {"measured": True, "vocabulary_terms": len(rows)}
    for name, queries in groups.items():
        seconds: list[float] = []
        totals: list[float] = []
        too_broad = 0
        for query in queries:
            start = time.perf_counter()
            try:
                found = search(index, query, limit=10, offset=0)
            except Exception:  # noqa: BLE001 - SearchTooBroadError u otro: se cuenta
                too_broad += 1
                continue
            seconds.append(time.perf_counter() - start)
            totals.append(found.total)
        out[name] = {
            "queries": len(queries),
            "too_broad": too_broad,
            "seconds_p50": round(percentile(seconds, 0.5), 4),
            "seconds_p95": round(percentile(seconds, 0.95), 4),
            "matches_p50": percentile(totals, 0.5),
        }
    return out


def measure_trigram(index: Path, *, sample: int = TRIGRAM_SAMPLE) -> dict[str, Any]:
    """Coste de un FTS5 ``trigram`` (§3.2): rutas y títulos de todo el índice y cuerpos de una muestra."""
    if not index.is_file():
        return {"measured": False}
    with closing(sqlite3.connect(f"file:{index.as_posix()}?mode=ro", uri=True)) as source:
        if source.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            return {"measured": False}
        rows = source.execute("SELECT path, title, body FROM docs").fetchall()
    if not rows:
        return {"measured": False}
    with tempfile.TemporaryDirectory() as tmp:
        out: dict[str, Any] = {"measured": True, "documents": len(rows), "body_sample": min(sample, len(rows))}
        for name, columns, data in (
            ("titles", "path, title", [(r[0], r[1]) for r in rows]),
            ("bodies_sample", "body", [(r[2],) for r in rows[:sample]]),
        ):
            target = Path(tmp) / f"{name}.db"
            start = time.perf_counter()
            with closing(sqlite3.connect(target)) as conn:
                conn.execute(f"CREATE VIRTUAL TABLE t USING fts5({columns}, tokenize='trigram')")
                marks = ", ".join("?" for _ in columns.split(","))
                conn.executemany(f"INSERT INTO t VALUES ({marks})", data)  # noqa: S608 - fijo
                conn.commit()
                build = time.perf_counter() - start
                probe = time.perf_counter()
                conn.execute("SELECT count(*) FROM t WHERE t MATCH ?", ['"SEG-004"']).fetchone()
                query = time.perf_counter() - probe
            size = target.stat().st_size
            out[name] = {"bytes": size, "build_seconds": round(build, 3), "query_seconds": round(query, 4)}
        out["bodies_bytes_per_document"] = round(out["bodies_sample"]["bytes"] / max(1, out["body_sample"]))
        return out


# --- índice de pasajes (fase 12) ---------------------------------------------------------------------------------


def measure_passages(conversion: Path, state: Path, queries: QuerySet | None) -> dict[str, Any]:
    """Construye el índice de pasajes de ``conversion`` en ``state`` (local) y lo mide. Solo cifras."""
    from app.domain.passages.query import search_passages
    from app.domain.passages.store import current_generation, update
    from app.integrations.doc_organize.conversion_json import read_conversion_json

    start = time.perf_counter()
    stats = update(state, conversion, folders=[], read_json=read_conversion_json)
    build = time.perf_counter() - start
    generation = current_generation(state)
    size = generation.stat().st_size if generation is not None else 0
    result: dict[str, Any] = {
        "engine": "passages",
        "build_seconds": round(build, 2),
        "documents": stats.documents,
        "passages": stats.passages,
        "not_indexed": stats.not_indexed,
        "truncated": stats.truncated,
        "unknown_coverage": stats.unknown_coverage,
        "bytes": size,
        "bytes_per_document": round(size / max(1, stats.documents)),
    }
    if queries is not None:

        def retrieve(question: str) -> list[str]:
            return [hit.output for hit in search_passages(state, question, limit=10, offset=0).hits]

        result["evaluation"] = evaluate(queries, retrieve).as_dict()
        for split in sorted({query.split for query in queries.queries}):
            subset = QuerySet(queries=[query for query in queries.queries if query.split == split])
            result[f"evaluation_{split}"] = evaluate(subset, retrieve).as_dict()
    return result


# --- informe -----------------------------------------------------------------------------------------------------


def build_report(
    conversion: Path,
    *,
    index: Path | None,
    cache_dbs: Sequence[Path] = (),
    queries: QuerySet | None = None,
    corpus: str,
) -> dict[str, Any]:
    artifacts = measure_artifacts(conversion)
    report: dict[str, Any] = {
        "report_version": REPORT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "corpus": corpus,
        "artifacts": artifacts,
        "thresholds": propose_thresholds(artifacts),
    }
    if index is not None:
        report["search"] = measure_search(index, conversion, cache_dbs, queries)
        report["trigram"] = measure_trigram(index)
    return report


def summary_markdown(report: dict[str, Any]) -> str:
    """Resumen legible del informe (mismas cifras)."""
    art = report["artifacts"]
    chunks = art["chunks"]
    lines = [
        f"# Línea base del chat documental ({report['corpus']}, {report['generated_at']})",
        "",
        f"- Documentos: {art['documents']} ({art['with_json']} con JSON; {art['markdown_without_json']} sin JSON; "
        f"{art['legacy_absolute_source_path']} con `source_path` absoluto; {art['nfd_names']} nombres en NFD)",
        f"- Tipos: {art['documents_by_type']}",
        f"- Fragmentos: {chunks['total']}; por documento {chunks['per_document']}; longitud {chunks['length_chars']}",
        f"- Fragmentos < {SHORT_CHARS} caracteres: {chunks['short_pct']} %; > {LONG_CHARS} por tipo: "
        f"{chunks['long_by_type']}",
        f"- Títulos por fragmento (%): {chunks['headings_pct']}; páginas por tipo (%): "
        f"{chunks['page_numbers_pct_by_type']}",
        f"- Secciones (caracteres): {art['sections_chars']}",
        f"- Tablas en tripletas: {art['tables']}; índices: {art['toc_chunks']}",
        f"- Correspondencia literal JSON↔Markdown: {art['json_markdown_literal_pct']} % (fallos "
        f"{art['json_markdown_misses']})",
        f"- Descripciones de imagen: {art['image_descriptions']}",
        f"- Markdown: {art['markdown']}",
        f"- Texto repetido: {art['repeated']}",
        f"- Umbrales propuestos: {report['thresholds']}",
    ]
    if "search" in report:
        lines += ["", f"- Búsqueda: {report['search']}", f"- Trigram: {report['trigram']}"]
    if "passages" in report:
        lines += ["", f"- Índice de pasajes: {report['passages']}"]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--conversion", type=Path, help="Carpeta Conversión/ del proyecto")
    parser.add_argument("--synthetic", action="store_true", help="Medir el corpus sintético de los tests")
    parser.add_argument("--search-db", type=Path, help="search.db del proyecto (esquema 2)")
    parser.add_argument(
        "--build-index",
        action="store_true",
        help="Construir un search.db de esquema 2 temporal y local a partir de --conversion (en lugar de --search-db)",
    )
    parser.add_argument("--cache-db", type=Path, action="append", default=[], help="cache.db de cada carpeta")
    parser.add_argument("--queries", type=Path, help="Conjunto de consultas (JSON de QuerySet)")
    parser.add_argument(
        "--engine",
        choices=("passages", "legacy"),
        default="passages",
        help="passages: índice de pasajes del chat (fase 12); legacy: search.db de la fase 11",
    )
    parser.add_argument("--out", type=Path, default=BACKEND.parent / "build" / "logs" / "chat_baseline.json")
    args = parser.parse_args(argv)
    queries = QuerySet.model_validate_json(args.queries.read_text(encoding="utf-8")) if args.queries else None
    with tempfile.TemporaryDirectory() as tmp:
        if args.engine == "passages":
            synthetic = args.synthetic or args.conversion is None
            conversion = Path(tmp) / "Conversión" if synthetic else Path(args.conversion)
            if synthetic:
                from tests.chat_corpus import write_corpus

                queries = queries or write_corpus(conversion)
            artifacts = measure_artifacts(conversion)
            report = {
                "report_version": REPORT_VERSION,
                "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "corpus": "sintético" if synthetic else "proporcionado",
                "artifacts": artifacts,
                "thresholds": propose_thresholds(artifacts),
                # Siempre en una carpeta temporal local: nunca SQLite en una ubicación de red (ADR-005).
                "passages": measure_passages(conversion, Path(tmp) / "state", queries),
            }
        elif args.synthetic or args.conversion is None:
            from app.domain.search.index import reindex
            from tests.chat_corpus import write_corpus

            conversion = Path(tmp) / "Conversión"
            synthetic_queries = write_corpus(conversion)
            index = Path(tmp) / "search.db"
            reindex(index, conversion)
            report = build_report(conversion, index=index, queries=queries or synthetic_queries, corpus="sintético")
        else:
            index = args.search_db
            if args.build_index:
                from app.domain.search.index import reindex

                # Siempre en una carpeta temporal local: nunca SQLite en una ubicación de red (ADR-005).
                index = Path(tmp) / "search.db"
                start = time.perf_counter()
                reindex(index, args.conversion)
                index_seconds = time.perf_counter() - start
            report = build_report(
                args.conversion,
                index=index,
                cache_dbs=args.cache_db,
                queries=queries,
                corpus="proporcionado",
            )
            if args.build_index:
                report["search"]["built_by_script_seconds"] = round(index_seconds, 2)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    args.out.with_suffix(".md").write_text(summary_markdown(report), encoding="utf-8")
    print(f"Informe: {args.out}")  # noqa: T201 - script de consola
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
