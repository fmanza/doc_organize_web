"""Etiquetado del ``held_out`` ampliado (F1, M3): candidatos para marcar y paso a ``consultas_vd.json``.

Guía para la persona que etiqueta: ``docs/guides/etiquetado_chat.md``.

``template``
    Crea un libro de etiquetado vacío, con las instrucciones, ejemplos inventados y ``--count`` filas para preguntas.

Trabaja sobre el libro de etiquetado (``build/private/etiquetado_heldout.xlsx``), con tres hojas: «Instrucciones»,
«Preguntas» (``id``, ``tipo``, ``idioma``, ``pregunta``, documentos de memoria, versiones antiguas y notas) y
«Candidatos». Las preguntas las escribe una persona **antes** de ver ningún candidato (ADR-019 §5).

``candidates``
    Construye el índice de pasajes de ``--conversion`` en una carpeta temporal local y, por pregunta, rellena
    «Candidatos» con los documentos que encuentran cuatro fuentes: ``bm25`` (la búsqueda del chat), ``embeddings``
    (BM25 amplio reordenado con la tarea ``embed``, como la reordenación de la fase 15; solo con ``--embeddings``),
    ``nombre`` (palabras de la pregunta en el nombre del fichero) y ``memoria`` (lo anotado de memoria, buscado por
    nombre). Cada fila lleva sección, un fragmento y las copias (pasajes iguales) y versiones (mismo nombre salvo el
    marcador de versión, o un grupo de versiones del contexto). Si se vuelve a ejecutar, conserva las marcas y notas
    de las filas que siguen.

``convert``
    Pasa las preguntas marcadas a ``--queries`` con ``split=held_out``: «responde» y «en parte» son fuentes esperadas,
    «versión anterior» va a ``superseded_sources``. Valida (rutas en ``--conversion``, identificadores, preguntas
    repetidas, respondibles con alguna fuente y sin respuesta sin ninguna) y, si todo cuadra, reescribe el fichero
    conservando tal cual las consultas que no son de este libro (con copia ``.bak``). ``--check`` solo valida. Las
    consultas de cada libro se reconocen por ``--tag``: un libro nuevo necesita una etiqueta nueva, o sustituye a las
    del anterior.

**Privacidad**: el libro y ``consultas_vd.json`` viven en ``build/private`` (fuera de git). Por consola solo salen
recuentos, nunca preguntas, títulos ni rutas. La clave del proxy va por variable de entorno, como en
``measure_chat_answers.py``.

Uso (desde ``backend/``)::

    uv run --frozen python scripts/heldout_labeling.py candidates --workbook ../build/private/etiquetado_heldout.xlsx \\
        --conversion "C:/…/salida_vd/Conversión" --context "C:/…/salida_vd/context.json" \\
        --source-root /mnt/documentation/entrada_vd [--embeddings]
    uv run --frozen python scripts/heldout_labeling.py convert --workbook ../build/private/etiquetado_heldout.xlsx \\
        --conversion "C:/…/salida_vd/Conversión" --queries ../build/private/consultas_vd.json [--check]
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import shutil
import sys
import tempfile
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Final

BACKEND: Final = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.domain.search.evaluation import EvalQuery, QuerySet  # noqa: E402

QUESTIONS_SHEET: Final = "Preguntas"
CANDIDATES_SHEET: Final = "Candidatos"
CANDIDATE_HEADER: Final = (
    "id",
    "pregunta",
    "documento",
    "sección",
    "fragmento",
    "encontrado por",
    "copias y versiones",
    "marca",
    "notas",
)
TYPES: Final = frozenset({"natural", "keywords", "versions", "table", "pptx", "unanswerable"})
EXPECTED_MARKS: Final = frozenset({"responde", "en parte"})
SUPERSEDED_MARK: Final = "versión anterior"
MARKS: Final = frozenset({*EXPECTED_MARKS, SUPERSEDED_MARK, "no"})
#: Etiqueta por defecto de las consultas que salen de un libro (para reemplazarlas al volver a convertir).
TAG: Final = "held_out_m3"

PER_SOURCE: Final = 5  # documentos por fuente y pregunta
WIDE_BM25: Final = 40  # pasajes de BM25 que se reordenan con embeddings
SNIPPET_CHARS: Final = 450
COPY_SHARE: Final = 0.8  # parte de pasajes iguales para considerar copia
MEMORY_CUTOFF: Final = 0.45  # parecido mínimo del nombre anotado de memoria
STOPWORDS: Final = frozenset(
    "como cual cuales cuando donde quien quienes que para por con sin sobre entre desde hasta hacia segun tras "
    "este esta estos estas ese esa esos esas aquel aquella una uno unos unas los las del al lo le les se su sus "
    "hay tiene tienen debe deben puede pueden cada todo toda todos todas mas menos muy tambien pero porque".split()
)
_CONTROL: Final = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_VERSION: Final = re.compile(r"[ _.-]?(?:v(?:ersion)?[ .]?\d+(?:[.,]\d+)*|\(\d+\)|\d{4})$", re.IGNORECASE)


# --- utilidades -------------------------------------------------------------------------------------------------------


def fold(text: str) -> str:
    """Minúsculas, sin tildes y en NFC, para comparar.

    >>> fold("Política de Seguridad")
    'politica de seguridad'
    """
    decomposed = unicodedata.normalize("NFD", text.lower())
    return unicodedata.normalize("NFC", "".join(c for c in decomposed if unicodedata.category(c) != "Mn"))


def words(text: str) -> set[str]:
    """Palabras significativas (4 letras o más, sin las vacías).

    >>> sorted(words("¿Cuál es la política de teletrabajo vigente?"))
    ['politica', 'teletrabajo', 'vigente']
    """
    return {w for w in re.findall(r"[a-z0-9]+", fold(text)) if len(w) >= 4 and w not in STOPWORDS}


def version_key(output: str) -> str:
    """Carpeta y nombre sin el marcador de versión del final (``_v2``, ``v3.0``, ``_2024``, ``(1)``).

    >>> version_key("ENS/VD_Politica de Seguridad_v5.0.md") == version_key("ENS/VD_Politica de Seguridad_v4.md")
    True
    >>> version_key("ENS/Alta.md") == version_key("ENS/Baja.md")
    False
    """
    path = PurePosixPath(output)
    stem = path.stem
    while (stripped := _VERSION.sub("", stem)) != stem and stripped:
        stem = stripped
    return f"{fold(str(path.parent))}/{fold(stem).strip(' _-.')}"


def _output_of(original: str, source_root: str) -> str | None:
    """Salida (``.md`` relativa a ``Conversión/``) de un original del contexto, o ``None`` si es de otra raíz."""
    root = source_root.rstrip("/") + "/"
    if not original.startswith(root):
        return None
    return str(PurePosixPath(original[len(root) :]).with_suffix(".md"))


# --- libro vacío -------------------------------------------------------------------------------------------------------

QUESTION_HEADER: Final = (
    "id",
    "tipo",
    "idioma",
    "pregunta",
    "documentos que recuerdas",
    "versiones antiguas que recuerdas",
    "notas",
)
#: Tipos que se proponen en las filas vacías, repetidos en este orden (la persona puede cambiarlos).
SUGGESTED_TYPES: Final = (
    "natural",
    "keywords",
    "natural",
    "unanswerable",
    "natural",
    "versions",
    "table",
    "natural",
    "pptx",
    "keywords",
)
INSTRUCTIONS: Final[tuple[tuple[str, ...], ...]] = (
    ("Qué es esto", "Preguntas de control para medir el chat. Solo sirven si se escriben sin mirar lo que encuentra."),
    ("Paso 1", "Escribe tus preguntas en «Preguntas», como se las harías al chat. No toques «Candidatos» todavía."),
    ("Paso 2", "Ejecuta «candidates»: rellena «Candidatos» con documentos que podrían responder a cada pregunta."),
    ("Paso 3", "Abre los documentos y elige una marca en cada fila. Si falta uno, añade una fila con su id y su ruta."),
    ("Paso 4", "Ejecuta «convert --check» y corrige lo que diga; después, «convert» con una etiqueta propia."),
    ("Privacidad", "Este libro lleva contenido real: guárdalo en build/private, nunca en git ni en un correo."),
    ("",),
    ("Tipo", "Cuándo usarlo", "Ejemplo inventado"),
    ("natural", "Una pregunta normal, con frase completa", "¿Cada cuánto se revisa el alumbrado del faro?"),
    ("keywords", "Palabras sueltas o un código", "PR-FARO-001 revisión lámpara"),
    ("versions", "Hay varias versiones del documento", "¿Cuál es el horario vigente del faro?"),
    ("table", "La respuesta está en una tabla u hoja de cálculo", "¿Cuántas lámparas se compraron en marzo?"),
    ("pptx", "La respuesta está en una presentación", "¿Qué fases tiene el plan de visitas al faro?"),
    ("unanswerable", "Ningún documento la responde (no marques nada)", "¿Qué menú hay en la cantina del faro?"),
    ("",),
    ("Marca", "Cuándo usarla"),
    ("responde", "El documento, él solo, responde a la pregunta. Marca también todas sus copias"),
    ("en parte", "Aporta algo necesario, pero no la respuesta entera"),
    ("versión anterior", "Es una versión antigua del documento que responde (solo vale como acierto la vigente)"),
    ("no", "Trata otro tema, o el mismo sin responder"),
)


def template(args: argparse.Namespace) -> int:
    """Escribe el libro vacío. No sustituye uno que ya exista."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.worksheet.datavalidation import DataValidation

    if args.workbook.exists():
        print("El libro ya existe: no se sustituye.")  # noqa: T201
        return 1
    workbook = Workbook()
    guide = workbook.active
    guide.title = "Instrucciones"
    for row in INSTRUCTIONS:
        guide.append(list(row))
        guide.cell(guide.max_row, 1).font = Font(bold=True)
    questions = workbook.create_sheet(QUESTIONS_SHEET)
    questions.append(list(QUESTION_HEADER))
    for number in range(args.count):
        questions.append([f"{args.prefix}{number + 1:02d}", SUGGESTED_TYPES[number % len(SUGGESTED_TYPES)], "es"])
    candidates = workbook.create_sheet(CANDIDATES_SHEET)
    candidates.append(list(CANDIDATE_HEADER))
    # Listas en las columnas de tipo y de marca: un valor mal escrito no pasaría ``convert``.
    for sheet, column, values in ((questions, "B", sorted(TYPES)), (candidates, "H", sorted(MARKS))):
        validation = DataValidation(
            type="list", formula1=f'"{",".join(values)}"', allow_blank=True, showErrorMessage=True
        )
        sheet.add_data_validation(validation)
        validation.add(f"{column}2:{column}5000")
    widths = {
        guide: (18, 60, 50),
        questions: (8, 14, 8, 70, 40, 40, 30),
        candidates: (8, 40, 45, 30, 70, 18, 40, 18, 30),
    }
    for sheet, sizes in widths.items():
        for index, width in enumerate(sizes):
            sheet.column_dimensions["ABCDEFGHI"[index]].width = width
        for cell in sheet[1]:
            cell.font = Font(bold=True)
    for row in guide.iter_rows():
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    questions.freeze_panes = candidates.freeze_panes = "A2"
    args.workbook.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(args.workbook)
    print(f"Libro creado con {args.count} filas para preguntas.")  # noqa: T201
    return 0


# --- fuentes de candidatos ---------------------------------------------------------------------------------------------


@dataclass
class Candidate:
    """Un documento propuesto para una pregunta."""

    output: str
    section: str = ""
    snippet: str = ""
    found_by: list[str] = field(default_factory=list)


def _add(found: dict[str, Candidate], output: str, source: str, *, section: str = "", snippet: str = "") -> None:
    candidate = found.setdefault(output, Candidate(output))
    if source not in candidate.found_by:
        candidate.found_by.append(source)
    if not candidate.snippet and snippet:
        # El resaltado de BM25 va en caracteres de control, que una hoja de cálculo no admite.
        clean = _CONTROL.sub("", snippet)
        candidate.section, candidate.snippet = _CONTROL.sub("", section), " ".join(clean.split())[:SNIPPET_CHARS]


_SENTENCE: Final = re.compile(r"(?<=[.;:!?])\s+|\n+|\s+(?=[-*•]\s)|\s+(?=\*\*)")


def best_sentences(text: str, question: str, limit: int = SNIPPET_CHARS) -> str:
    """Las frases del pasaje que más palabras comparten con la pregunta, en su orden, hasta ``limit`` caracteres.

    Sin ninguna en común, el principio del pasaje. Las frases que no van seguidas se separan con «…».

    >>> text = "OBJETO Gestionar la demanda. Plazos de entrega. El responsable de calidad es la Dirección."
    >>> best_sentences(text, "¿Quién es el responsable de calidad?")
    '… El responsable de calidad es la Dirección.'
    >>> best_sentences("Sin relación.", "¿Quién responde?")
    'Sin relación.'
    """
    clean = _CONTROL.sub("", text)
    sentences = [" ".join(part.split()) for part in _SENTENCE.split(clean)]
    sentences = [sentence for sentence in sentences if sentence]
    asked = words(question)
    scores = [len(asked & words(sentence)) for sentence in sentences]
    if not sentences or not any(scores):
        return " ".join(clean.split())[:limit]
    chosen: set[int] = set()
    used = 0
    for index in sorted(range(len(sentences)), key=lambda i: (-scores[i], i)):
        if not scores[index] or (chosen and used + len(sentences[index]) > limit):
            break
        chosen.add(index)
        used += len(sentences[index]) + 1
    parts: list[str] = []
    previous = -1
    for index in sorted(chosen):
        if index != previous + 1:
            parts.append("…")
        parts.append(sentences[index])
        previous = index
    if previous != len(sentences) - 1:
        parts.append("…")
    return " ".join(parts)[:limit]


def by_bm25(state: Path, question: str, found: dict[str, Candidate]) -> None:
    """Los mejores documentos por BM25; el fragmento, las frases del mejor pasaje entero más cercanas a la pregunta."""
    from app.domain.passages.query import retrieve_passages, search_passages

    texts: dict[tuple[str, str], str] = {}
    for passage in retrieve_passages(state, question, visible=None, limit=WIDE_BM25).passages:
        texts.setdefault((passage.output, passage.section), passage.text)
        texts.setdefault((passage.output, ""), passage.text)
    for hit in search_passages(state, question, limit=PER_SOURCE, offset=0).hits:
        text = texts.get((hit.output, hit.section)) or texts.get((hit.output, ""))
        snippet = best_sentences(text, question) if text else hit.snippet
        _add(found, hit.output, "bm25", section=hit.section, snippet=snippet)


def by_embeddings(state: Path, question: str, found: dict[str, Candidate], *, connection: Any, cache: Path) -> None:
    """BM25 amplio (``WIDE_BM25`` pasajes) reordenado por similitud con la pregunta, como la reordenación del chat."""
    from app.domain.chat import rerank
    from app.domain.passages.query import retrieve_passages
    from app.integrations.doc_organize.embeddings import embed_texts

    passages = retrieve_passages(state, question, visible=None, limit=WIDE_BM25).passages
    if not passages:
        return
    query, *vectors = embed_texts(connection, cache, [question, *(p.text for p in passages)]).vectors
    similarity = {index: rerank.cosine(query, vector) for index, vector in enumerate(vectors)}
    seen: set[str] = set()
    for passage in rerank.fuse(passages, similarity):
        if passage.output in seen:
            continue
        seen.add(passage.output)
        _add(
            found,
            passage.output,
            "embeddings",
            section=passage.section,
            snippet=best_sentences(passage.text, question),
        )
        if len(seen) == PER_SOURCE:
            break


def fill_snippets(conversion: Path, question: str, found: dict[str, Candidate]) -> None:
    """A los candidatos sin pasaje (por nombre o de memoria), las frases del documento más cercanas a la pregunta."""
    for candidate in found.values():
        path = conversion / candidate.output
        if not candidate.snippet and path.is_file():
            candidate.snippet = best_sentences(path.read_text(encoding="utf-8", errors="replace"), question)


def by_name(outputs: Sequence[str], question: str, found: dict[str, Candidate]) -> None:
    """Documentos cuyo nombre comparte más palabras con la pregunta (al menos una)."""
    asked = words(question)
    scored = [(len(asked & words(PurePosixPath(o).stem)), o) for o in outputs]
    for score, output in sorted((s for s in scored if s[0] > 0), key=lambda s: (-s[0], s[1]))[:PER_SOURCE]:
        del score
        _add(found, output, "nombre")


def by_memory(outputs: Sequence[str], remembered: str, found: dict[str, Candidate]) -> int:
    """Cada línea anotada de memoria, buscada por parecido con el nombre de los ficheros. Devuelve cuántas no casan."""
    names = {fold(PurePosixPath(o).stem): o for o in outputs}
    missed = 0
    for line in (part.strip() for part in re.split(r"[\n;]", remembered or "")):
        if not line:
            continue
        match = difflib.get_close_matches(fold(PurePosixPath(line).stem), list(names), n=1, cutoff=MEMORY_CUTOFF)
        if match:
            _add(found, names[match[0]], "memoria")
        else:
            missed += 1
    return missed


def related(
    output: str, outputs: Sequence[str], hashes: dict[str, set[str]], context_versions: dict[str, set[str]]
) -> list[str]:
    """Copias (al menos ``COPY_SHARE`` de pasajes iguales) y versiones (mismo nombre sin marcador o grupo del contexto)."""
    own = hashes.get(output, set())
    key = version_key(output)
    found: list[str] = []
    for other in outputs:
        if other == output:
            continue
        theirs = hashes.get(other, set())
        if own and theirs and len(own & theirs) >= COPY_SHARE * min(len(own), len(theirs)):
            found.append(f"copia: {other}")
        elif version_key(other) == key or other in context_versions.get(output, set()):
            found.append(f"versión: {other}")
    return found


# --- libro -------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Question:
    id: str
    type: str
    language: str
    text: str
    remembered: str
    superseded_note: str


def read_questions(workbook: Any) -> list[Question]:
    """Filas de «Preguntas» con pregunta escrita (las vacías se ignoran)."""
    sheet = workbook[QUESTIONS_SHEET]
    questions = []
    for row in sheet.iter_rows(min_row=2, max_col=6, values_only=True):
        qid, qtype, language, text, remembered, superseded = (str(v).strip() if v is not None else "" for v in row)
        if qid and text:
            questions.append(Question(qid, qtype, language or "es", text, remembered, superseded))
    return questions


def read_marks(workbook: Any) -> dict[tuple[str, str], tuple[str, str]]:
    """``(id, documento) -> (marca, notas)`` de «Candidatos»."""
    marks: dict[tuple[str, str], tuple[str, str]] = {}
    for row in workbook[CANDIDATES_SHEET].iter_rows(min_row=2, max_col=9, values_only=True):
        qid, document, mark, notes = row[0], row[2], row[7], row[8]
        if qid and document:
            marks[(str(qid).strip(), str(document).strip())] = (str(mark or "").strip(), str(notes or "").strip())
    return marks


def write_candidates(workbook: Any, rows: Iterable[Sequence[Any]]) -> int:
    """Reescribe «Candidatos» (cabecera y validación de la marca se conservan). Devuelve las filas escritas."""
    sheet = workbook[CANDIDATES_SHEET]
    if sheet.max_row > 1:
        sheet.delete_rows(2, sheet.max_row - 1)
    count = 0
    for row in rows:
        sheet.append(list(row))
        count += 1
    return count


# --- subcomandos -------------------------------------------------------------------------------------------------------


def _index(conversion: Path, state: Path) -> list[str]:
    from app.domain.passages.store import update
    from app.integrations.doc_organize.conversion_json import read_conversion_json

    state.mkdir(parents=True, exist_ok=True)
    update(state, conversion, folders=[], read_json=read_conversion_json)
    return sorted(str(p.relative_to(conversion).as_posix()) for p in conversion.rglob("*.md"))


def _context_versions(context: Path | None, source_root: str | None) -> dict[str, set[str]]:
    if context is None or source_root is None:
        return {}
    data = json.loads(context.read_text(encoding="utf-8"))
    versions: dict[str, set[str]] = defaultdict(set)
    for group in data.get("version_groups", []):
        members = {o for o in (_output_of(m, source_root) for m in group.get("members", [])) if o}
        for member in members:
            versions[member] |= members - {member}
    return versions


def candidates(args: argparse.Namespace) -> int:
    from openpyxl import load_workbook

    from app.domain.passages.query import passage_hashes

    workbook = load_workbook(args.workbook)
    questions = read_questions(workbook)
    if not questions:
        print("No hay preguntas escritas en «Preguntas»: no se busca nada.")  # noqa: T201
        return 1
    marks = read_marks(workbook)
    connection = None
    if args.embeddings:
        from measure_chat_answers import connection_from_env  # mismo proyecto de scripts

        connection = connection_from_env("local", rerank=True)
    versions = _context_versions(args.context, args.source_root)
    rows: list[tuple[Any, ...]] = []
    missed_memory = 0
    with tempfile.TemporaryDirectory() as tmp:
        state = Path(tmp) / "state"
        outputs = _index(args.conversion, state)
        hashes = {o: set(h.values()) for o, h in (passage_hashes(state, outputs) or {}).items()}
        for question in questions:
            found: dict[str, Candidate] = {}
            by_bm25(state, question.text, found)
            if connection is not None:
                by_embeddings(state, question.text, found, connection=connection, cache=Path(tmp) / "embeddings")
            by_name(outputs, question.text, found)
            missed_memory += by_memory(outputs, question.remembered, found)
            fill_snippets(args.conversion, question.text, found)
            for candidate in found.values():
                mark, notes = marks.get((question.id, candidate.output), ("", ""))
                rows.append(
                    (
                        question.id,
                        question.text,
                        candidate.output,
                        candidate.section,
                        candidate.snippet,
                        ", ".join(candidate.found_by),
                        "\n".join(related(candidate.output, outputs, hashes, versions)),
                        mark,
                        notes,
                    )
                )
    written = write_candidates(workbook, rows)
    workbook.save(args.workbook)
    kept = sum(1 for row in rows if row[7])
    print(  # noqa: T201 - script de consola; solo recuentos
        f"Preguntas: {len(questions)} · candidatos: {written} · marcas conservadas: {kept} · "
        f"líneas de memoria sin fichero parecido: {missed_memory} · embeddings: {'sí' if connection else 'no'}"
    )
    return 0


def _marked(workbook: Any, problems: list[str]) -> dict[str, dict[str, set[str]]]:
    """``id -> {"expected": …, "superseded": …}`` según las marcas de «Candidatos»."""
    marked: dict[str, dict[str, set[str]]] = defaultdict(lambda: {"expected": set(), "superseded": set()})
    for (qid, document), (mark, _) in read_marks(workbook).items():
        if not mark:
            continue
        if mark not in MARKS:
            problems.append(f"{qid}: marca desconocida")
        elif mark in EXPECTED_MARKS:
            marked[qid]["expected"].add(document)
        else:
            marked[qid]["superseded"].add(document)
    return marked


def _check(
    question: Question, expected: list[str], superseded: list[str], conversion: Path, seen: dict[str, str]
) -> list[str]:
    """Problemas de una pregunta (identificador y motivo, sin su texto)."""
    problems = []
    if question.type not in TYPES:
        problems.append(f"{question.id}: tipo desconocido")
    folded = fold(" ".join(question.text.split()))
    if folded in seen:
        problems.append(f"{question.id}: misma pregunta que {seen[folded]}")
    seen[folded] = question.id
    answerable = question.type != "unanswerable"
    if answerable and not expected:
        problems.append(f"{question.id}: respondible sin ninguna fuente marcada")
    if not answerable and expected:
        problems.append(f"{question.id}: sin respuesta pero con fuentes marcadas")
    if any(not (conversion / document).is_file() for document in (*expected, *superseded)):
        problems.append(f"{question.id}: una fuente marcada no existe en la conversión")
    return problems


def build_queries(
    workbook: Any, conversion: Path, *, tag: str = TAG, existing: Sequence[EvalQuery] = ()
) -> tuple[list[EvalQuery], list[str]]:
    """Consultas ``held_out`` del libro y la lista de problemas (sin texto de las preguntas ni rutas). Una pregunta que
    ya está en ``existing`` es un problema: contaría dos veces o ya se habría usado para ajustar."""
    problems: list[str] = []
    marked = _marked(workbook, problems)
    seen: dict[str, str] = {fold(" ".join(query.question.split())): query.id for query in existing}
    queries: list[EvalQuery] = []
    for question in read_questions(workbook):
        expected = sorted(marked[question.id]["expected"])
        superseded = sorted(marked[question.id]["superseded"])
        answerable = question.type != "unanswerable"
        problems += _check(question, expected, superseded, conversion, seen)
        try:
            queries.append(
                EvalQuery(
                    id=question.id,
                    question=question.text,
                    expected_sources=expected,
                    superseded_sources=superseded,
                    answerable=answerable,
                    language=question.language,
                    split="held_out",
                    tags=sorted({question.type, tag}),
                )
            )
        except ValueError:
            problems.append(f"{question.id}: no es una consulta válida (longitud de la pregunta o de los campos)")
    return queries, problems


def convert(args: argparse.Namespace) -> int:
    from openpyxl import load_workbook

    workbook = load_workbook(args.workbook, read_only=True)
    existing = QuerySet.model_validate_json(args.queries.read_text(encoding="utf-8"))
    kept = [q for q in existing.queries if args.tag not in q.tags]
    new, problems = build_queries(workbook, args.conversion, tag=args.tag, existing=kept)
    clashes = {q.id for q in kept} & {q.id for q in new}
    problems += [f"{qid}: el identificador ya lo usa una consulta existente" for qid in sorted(clashes)]
    print(  # noqa: T201 - solo recuentos
        f"Consultas del libro: {len(new)} ({sum(q.answerable for q in new)} respondibles) · existentes que se "
        f"conservan: {len(kept)} · se sustituyen: {len(existing.queries) - len(kept)} · problemas: {len(problems)}"
    )
    for problem in problems:
        print(f"  - {problem}")  # noqa: T201 - identificador y motivo, sin texto
    if problems or args.check:
        return 1 if problems else 0
    merged = QuerySet(queries=[*kept, *new])
    shutil.copyfile(args.queries, args.queries.with_suffix(args.queries.suffix + ".bak"))
    args.queries.write_text(merged.model_dump_json(indent=2, exclude_defaults=False) + "\n", encoding="utf-8")
    print(f"Escrito: {len(merged.queries)} consultas (copia anterior en .bak)")  # noqa: T201
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    blank = sub.add_parser("template", help="crea un libro de etiquetado vacío")
    blank.add_argument("--workbook", type=Path, required=True)
    blank.add_argument("--count", type=int, choices=range(1, 201), default=40, metavar="N", help="Filas (40)")
    blank.add_argument("--prefix", default="c", help="Principio de los identificadores (no repitas el de otro libro)")
    cand = sub.add_parser("candidates", help="rellena «Candidatos» a partir de las preguntas escritas")
    cand.add_argument("--workbook", type=Path, required=True)
    cand.add_argument("--conversion", type=Path, required=True, help="Carpeta Conversión/ del proyecto")
    cand.add_argument("--context", type=Path, help="context.json, para sus grupos de versiones")
    cand.add_argument(
        "--source-root", help="Raíz de los originales en el contexto (p. ej. /mnt/documentation/entrada_vd)"
    )
    cand.add_argument("--embeddings", action="store_true", help="Añadir la fuente de embeddings (tarea embed)")
    conv = sub.add_parser("convert", help="pasa las marcas a consultas held_out")
    conv.add_argument("--workbook", type=Path, required=True)
    conv.add_argument("--conversion", type=Path, required=True)
    conv.add_argument("--queries", type=Path, required=True, help="consultas_vd.json (QuerySet)")
    conv.add_argument("--tag", default=TAG, help="Etiqueta de las consultas de este libro (una nueva por libro)")
    conv.add_argument("--check", action="store_true", help="Solo validar, sin escribir")
    args = parser.parse_args(argv)
    commands = {"template": template, "candidates": candidates, "convert": convert}
    return commands[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
