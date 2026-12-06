"""Construcción de pasajes a partir del JSON de conversión y del Markdown (§8.1; umbrales del ADR-019 §5).

Puro y sin E/S. Orden de las reglas:

1. Descripciones automáticas de imagen (G57): se quitan de ``text`` y forman pasajes ``generated``.
2. Texto repetido (> 30 caracteres, ≥ 5 apariciones en el documento): un solo pasaje ``repeated``.
3. Tablas en tripletas (G56): se sustituyen por la tabla del Markdown con su cabecera si la asociación por orden y
   contenido es inequívoca; si no, quedan en tripletas marcadas como «tabla sin estructura».
4. Índices (tabla de contenido): pasaje ``index``.
5. Ventanas: rachas de fragmentos con el mismo título fusionadas hasta ``WINDOW_CHARS``; lo que pasa del tope se parte
   por párrafos (o por filas en las tablas, repitiendo la cabecera).

Formato 2 (doc_organize ≥ 2.17.0, ``format_version >= 2``): las descripciones ya no van en ``text`` (cada una es un
pasaje ``generated``), los índices llevan la etiqueta ``document_index`` y los fragmentos de tabla (etiqueta
``table``) traen la tabla en Markdown con su cabecera, así que no hace falta asociarlos con el Markdown (regla 3) ni
adivinar índices en tripletas. Mismas reglas que ``doc_organize.iter_passages``, que el dominio no importa: un test
de integración compara las dos (``tests/integration/test_passages_vs_library.py``).
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from app.domain.passages.model import BuiltDocument, Chunk, Passage, PassageKind
from app.domain.passages.text import fold, nfc, squash

#: Versión de las reglas de construcción: cambiarla obliga a una generación nueva completa.
#: 2: formato 2 de doc_organize 2.17.0 (etiquetas y tablas en Markdown).
BUILD_VERSION: Final = 2
#: Tope de ventana: 768 tokens (≈ 4 caracteres por token), fijado en la fase 11.
WINDOW_CHARS: Final = 768 * 4
#: Texto que se indexa por documento (como el índice anterior): más allá, el documento se marca truncado.
MAX_DOCUMENT_CHARS: Final = 2_000_000
REPEATED_MIN_CHARS: Final = 30
REPEATED_MIN_COUNT: Final = 5
START_SECTION: Final = "Inicio del documento"
#: Asociación tripletas ↔ tabla del Markdown: fracción de palabras del fragmento que deben estar en la tabla, y de la
#: tabla en el fragmento (la cabecera de la primera columna no está en las tripletas).
TABLE_CHUNK_IN_TABLE: Final = 0.9
TABLE_TABLE_IN_CHUNK: Final = 0.6
_WORD: Final = re.compile(r"\w+", re.UNICODE)

#: Celda en tripletas (``fila, columna = valor.``), leída de izquierda a derecha. Fila, columna y valor pueden estar
#: vacíos y llevar puntos («2. Participantes,  = .»), como se mide en el corpus real: un valor termina en el primer
#: «. » seguido de otra celda completa, o al final del texto.
_CELL: Final = re.compile(
    r"(?P<row>[^=]*?),[ \t]*(?P<col>[^=,]*?)[ \t]*=[ \t]*(?P<val>[^=]*?)(?:\.\s+(?=[^=]*?,[^=,]*?=)|\.?\s*$)",
    re.DOTALL,
)
_TOC_LINE: Final = re.compile(r"^\s*(?P<entry>\S.{2,}?)(?:\s*\.{3,}\s*|\t+\s*|\s{3,})(?P<page>\d{1,4})\s*$")
_NUMBERED_ENTRY: Final = re.compile(r"^\s*\d{1,2}(\.\d{1,2})*\.?\s+\S")
_PAGE_COLUMN: Final = re.compile(r"(?i)\b(p[aá]g(ina)?s?|page|pp?)\b\.?")
_TABLE_LINE: Final = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEPARATOR: Final = re.compile(r"^\s*\|?\s*:?-{3,}")
#: Separador de cabecera del Markdown que escribe doc_organize 2.17.0 (``| - | - |``, guiones sueltos).
_MD_SEPARATOR: Final = re.compile(r"^\s*\|(\s*:?-+:?\s*\|)+\s*$")
#: Primer formato del JSON de conversión con etiquetas y tablas en Markdown.
FORMAT_WITH_LABELS: Final = 2


@dataclass
class _Piece:
    kind: PassageKind
    section: str
    text: str
    pages: tuple[int, ...]
    structured: bool = True
    sheet: int | None = None
    #: Pieza unitaria (tabla, generada…): no se fusiona con sus vecinas.
    atomic: bool = False


def _section(headings: Sequence[str]) -> str:
    return " › ".join(h.strip() for h in headings if h.strip()) or START_SECTION


def triplets(text: str) -> list[tuple[str, str, str]] | None:
    """Celdas de un fragmento de tabla serializado en tripletas (``fila, columna = valor.``), o ``None``."""
    if "=" not in text:
        return None
    source = text.strip()
    cells: list[tuple[str, str, str]] = []
    position = 0
    while position < len(source):
        match = _CELL.match(source, position)
        if match is None or match.end() == position:
            return None
        cells.append((match.group("row").strip(), match.group("col").strip(), match.group("val").strip()))
        position = match.end()
    return cells or None


def markdown_tables(markdown: str) -> list[list[str]]:
    """Tablas del Markdown en orden: cada una como sus líneas (cabecera, separador y filas)."""
    tables: list[list[str]] = []
    current: list[str] = []
    for line in markdown.splitlines():
        if _TABLE_LINE.match(line):
            current.append(line.strip())
            continue
        if len(current) >= 2 and _TABLE_SEPARATOR.match(current[1]):
            tables.append(current)
        current = []
    if len(current) >= 2 and _TABLE_SEPARATOR.match(current[1]):
        tables.append(current)
    return tables


def _word_set(text: str) -> set[str]:
    return {word for word in _WORD.findall(fold(nfc(text))) if len(word) >= 2}


def _matches(chunk_words: set[str], table_words: set[str]) -> bool:
    """El contenido casa en los dos sentidos: casi todo el fragmento está en la tabla y la mayoría de la tabla está en
    el fragmento (una tabla grande no «contiene» por casualidad a una pequeña)."""
    if not chunk_words or not table_words:
        return False
    common = len(chunk_words & table_words)
    return common >= TABLE_CHUNK_IN_TABLE * len(chunk_words) and common >= TABLE_TABLE_IN_CHUNK * len(table_words)


def associate_tables(chunks: Sequence[Chunk], markdown: str) -> dict[int, list[str]]:
    """Regla del §8.1, adaptada a lo medido: fragmento en tripletas → tabla del Markdown **en orden** (monótona) y
    **por contenido**.

    La adaptación (fase 12): en el corpus real el Markdown tiene más tablas que el JSON en 142 de 171 documentos con
    tripletas (hay tablas que el conversor no serializa como tripletas), y los valores de celda no se pueden recortar
    con fiabilidad (contienen puntos y saltos de línea). Por eso se exige el orden y que las palabras casen en los dos
    sentidos (``_matches``), y se buscan las tablas hacia delante. Si una tabla casa también con el fragmento
    siguiente, la asociación es ambigua y ese fragmento se queda en tripletas («tabla sin estructura»).
    """
    tables = markdown_tables(nfc(markdown))
    if not tables:
        return {}
    table_words = [_word_set("\n".join(table)) for table in tables]
    positions = [i for i, chunk in enumerate(chunks) if triplets(chunk.text)]
    pairs: dict[int, list[str]] = {}
    cursor = 0
    for n, position in enumerate(positions):
        words = _word_set(chunks[position].text)
        found = next((t for t in range(cursor, len(tables)) if _matches(words, table_words[t])), None)
        if found is None:
            continue
        following = positions[n + 1] if n + 1 < len(positions) else None
        if following is not None and _matches(_word_set(chunks[following].text), table_words[found]):
            continue  # ambigua: dos fragmentos casan con la misma tabla
        pairs[position] = tables[found]
        cursor = found + 1
    return pairs


def is_index(text: str) -> bool:
    """Tabla de contenido: ≥ 3 entradas con número de página final no decreciente (puntos guía, tabuladores o columna
    de números), también en tripletas (``Capítulo, Página = 7.``)."""
    lines = [line for line in text.splitlines() if line.strip()]
    pages = [int(m.group("page")) for line in lines if (m := _TOC_LINE.match(line))]
    if len(pages) >= 3 and len(pages) >= 0.6 * len(lines) and pages == sorted(pages):
        return True
    cells = triplets(text)
    if cells and len(cells) >= 3:
        # Columna de páginas con nombre: una columna de años o importes crecientes no es un índice.
        numbers = [int(v) for _, col, v in cells if v.isdigit() and _PAGE_COLUMN.search(col)]
        if len(numbers) == len(cells) and numbers == sorted(numbers):
            return True
        # Forma medida en el corpus real: «2. Participantes, 4 = 4.» (entrada numerada y página como valor; la
        # cabecera de la columna de páginas sale como un número). Celdas vacías intercaladas se ignoran.
        entries = [(row, int(v)) for row, _, v in cells if v.isdigit()]
        numbered = [page for row, page in entries if _NUMBERED_ENTRY.match(row)]
        return len(numbered) >= 3 and len(numbered) >= 0.6 * len(entries) and numbered == sorted(numbered)
    return False


def _split_paragraphs(text: str, limit: int) -> list[str]:
    parts: list[str] = []
    current = ""
    for paragraph in re.split(r"\n{2,}|\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        while len(paragraph) > limit:
            cut = paragraph.rfind(" ", 0, limit)
            cut = cut if cut > limit // 2 else limit
            if current:
                parts.append(current)
                current = ""
            parts.append(paragraph[:cut].strip())
            paragraph = paragraph[cut:].strip()
        if current and len(current) + len(paragraph) + 2 > limit:
            parts.append(current)
            current = ""
        current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        parts.append(current)
    return parts


def split_table(lines: list[str], limit: int) -> list[str]:
    """Tabla en Markdown partida por filas, repitiendo la cabecera (§8.1)."""
    header = lines[:2]
    head_len = sum(len(line) + 1 for line in header)
    parts: list[str] = []
    rows: list[str] = []
    size = head_len
    for row in lines[2:]:
        if rows and size + len(row) + 1 > limit:
            parts.append("\n".join(header + rows))
            rows, size = [], head_len
        rows.append(row)
        size += len(row) + 1
    if rows or not parts:
        parts.append("\n".join(header + rows))
    return parts


def split_table_text(text: str, limit: int) -> list[str]:
    """Fragmento de tabla del formato 2 partido por filas repitiendo la cabecera (pie en la primera parte, notas en la
    última); ``[text]`` si cabe, y por párrafos si no tiene separador de cabecera."""
    if len(text) <= limit:
        return [text]
    lines = text.split("\n")
    separator = next((i for i, line in enumerate(lines) if _MD_SEPARATOR.match(line)), None)
    if not separator:
        return _split_paragraphs(text, limit)
    start = separator - 1
    while start > 0 and lines[start - 1].lstrip().startswith("|"):
        start -= 1
    end = separator + 1
    while end < len(lines) and lines[end].lstrip().startswith("|"):
        end += 1
    prefix, header, suffix = lines[:start], lines[start : separator + 1], lines[end:]
    head_len = sum(len(line) + 1 for line in header)
    groups: list[list[str]] = []
    current: list[str] = []
    size = head_len
    for row in lines[separator + 1 : end]:
        if current and size + len(row) + 1 > limit:
            groups.append(current)
            current, size = [], head_len
        current.append(row)
        size += len(row) + 1
    groups.append(current)
    parts = []
    for n, group in enumerate(groups):
        part = header + group
        if n == 0:
            part = prefix + part
        if n == len(groups) - 1:
            part = part + suffix
        parts.append("\n".join(part).strip("\n"))
    return parts


def _labelled_pieces(chunks: Sequence[Chunk]) -> list[_Piece]:
    """Reglas 1, 2, 4 y tablas para el formato 2: lo dicen las etiquetas, sin heurísticas sobre tripletas."""
    pieces: list[_Piece] = []
    texts = [squash(chunk.text) for chunk in chunks]
    counts = Counter(text for text in texts if len(text) > REPEATED_MIN_CHARS)
    repeated = {text for text, n in counts.items() if n >= REPEATED_MIN_COUNT}
    seen_repeated: set[str] = set()
    for chunk, key in zip(chunks, texts, strict=True):
        section = _section(chunk.headings)
        for description in chunk.image_descriptions:
            pieces.append(_Piece("generated", section, description, chunk.page_numbers, atomic=True))
        if not key:
            continue
        text = chunk.text.strip() if "\n" in chunk.text else key
        if key in repeated:
            if key not in seen_repeated:
                seen_repeated.add(key)
                pieces.append(_Piece("repeated", section, text, chunk.page_numbers, atomic=True))
            continue
        sheet = chunk.page_numbers[0] if len(chunk.page_numbers) == 1 else None
        if "document_index" in chunk.labels:
            pieces.append(_Piece("index", section, text, chunk.page_numbers, atomic=True))
        elif chunk.is_table:
            for part in split_table_text(text, WINDOW_CHARS):
                pieces.append(_Piece("table", section, part, chunk.page_numbers, sheet=sheet, atomic=True))
        else:
            pieces.append(_Piece("text", section, text, chunk.page_numbers))
    return pieces


def _pieces(chunks: Sequence[Chunk], markdown: str) -> list[_Piece]:
    """Aplica las reglas 1–4 y devuelve las piezas en orden del documento."""
    tables = associate_tables(chunks, markdown)
    stripped: list[tuple[Chunk, str]] = []
    pieces_before: dict[int, list[_Piece]] = {}
    for i, chunk in enumerate(chunks):
        text = chunk.text
        generated: list[_Piece] = []
        for description in chunk.image_descriptions:
            if description and description in text:
                text = text.replace(description, " ")
                generated.append(
                    _Piece("generated", _section(chunk.headings), description, chunk.page_numbers, atomic=True)
                )
        pieces_before[i] = generated
        stripped.append((chunk, squash(text) if "\n" not in text else text.strip()))
    counts = Counter(squash(text) for _, text in stripped if len(squash(text)) > REPEATED_MIN_CHARS)
    repeated = {text for text, n in counts.items() if n >= REPEATED_MIN_COUNT}
    seen_repeated: set[str] = set()
    pieces: list[_Piece] = []
    for i, (chunk, text) in enumerate(stripped):
        section = _section(chunk.headings)
        pieces.extend(pieces_before[i])
        if not text:
            continue
        key = squash(text)
        if key in repeated:
            if key not in seen_repeated:
                seen_repeated.add(key)
                pieces.append(_Piece("repeated", section, text, chunk.page_numbers, atomic=True))
            continue
        sheet = chunk.page_numbers[0] if len(chunk.page_numbers) == 1 else None
        if is_index(text):
            pieces.append(_Piece("index", section, text, chunk.page_numbers, atomic=True))
            continue
        if i in tables:
            for part in split_table(tables[i], WINDOW_CHARS):
                pieces.append(_Piece("table", section, part, chunk.page_numbers, sheet=sheet, atomic=True))
            continue
        if triplets(text):
            for part in _split_paragraphs(re.sub(r"\.\s+", ".\n", text), WINDOW_CHARS):
                pieces.append(
                    _Piece("table", section, part, chunk.page_numbers, structured=False, sheet=sheet, atomic=True)
                )
            continue
        pieces.append(_Piece("text", section, text, chunk.page_numbers))
    return pieces


def _windows(pieces: Iterable[_Piece]) -> list[_Piece]:
    """Regla 5: fusiona las piezas de texto consecutivas de la misma sección hasta el tope y parte las grandes."""
    out: list[_Piece] = []
    for piece in pieces:
        if piece.atomic:
            out.append(piece)
            continue
        for part in _split_paragraphs(piece.text, WINDOW_CHARS) if len(piece.text) > WINDOW_CHARS else [piece.text]:
            last = out[-1] if out else None
            if (
                last is not None
                and not last.atomic
                and last.section == piece.section
                and len(last.text) + len(part) + 2 <= WINDOW_CHARS
            ):
                last.text = f"{last.text}\n\n{part}"
                last.pages = tuple(sorted(set(last.pages) | set(piece.pages)))
            else:
                out.append(_Piece("text", piece.section, part, piece.pages))
    return out


def passage_id(ordinal: int, text: str) -> str:
    """Identificador estable dentro de la generación (G55: ordinal + huella del texto)."""
    return f"{ordinal}-{hashlib.sha1(text.encode('utf-8'), usedforsecurity=False).hexdigest()[:12]}"


def build_document(chunks: Sequence[Chunk], markdown: str, *, format_version: int | None = None) -> BuiltDocument:
    """Pasajes de un documento. Si el texto pasa de ``MAX_DOCUMENT_CHARS``, se indexa el comienzo y se marca.

    ``format_version``: el del JSON de conversión (``None`` en los anteriores al formato 2, que siguen las reglas
    heurísticas de la fase 12).
    """
    labelled = format_version is not None and format_version >= FORMAT_WITH_LABELS
    pieces = _windows(_labelled_pieces(chunks) if labelled else _pieces(chunks, markdown))
    passages: list[Passage] = []
    total = 0
    truncated = False
    for piece in pieces:
        if total + len(piece.text) > MAX_DOCUMENT_CHARS:
            truncated = True
            break
        total += len(piece.text)
        ordinal = len(passages) + 1
        passages.append(
            Passage(
                passage_id=passage_id(ordinal, piece.text),
                ordinal=ordinal,
                kind=piece.kind,
                section=piece.section,
                text=piece.text,
                page_numbers=piece.pages,
                structured=piece.structured,
                sheet=piece.sheet,
                content_hash=hashlib.sha256(piece.text.encode("utf-8")).hexdigest(),
            )
        )
    pages = frozenset(page for chunk in chunks for page in chunk.page_numbers)
    visual = not passages and "<!-- image -->" in markdown
    return BuiltDocument(passages=passages, truncated=truncated, pages_seen=pages, visual_only=visual)
