"""Normalización de texto común a la indexación, la consulta y el resaltado (§8.1: NFC; misma regla en todas partes).

El plegado (``fold``) quita tildes y pasa a minúsculas carácter a carácter, conservando la longitud, para poder
resaltar en el texto literal lo que se encontró en el plegado. Es el equivalente en Python de
``unicode61 remove_diacritics 2`` de FTS5 para letras latinas.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

#: Marcas de las coincidencias en los fragmentos (el cliente las pinta como texto, nunca como HTML).
MARK_START: Final = "\u0002"
MARK_END: Final = "\u0003"

_WORD: Final = re.compile(r"\w+", re.UNICODE)
_SPACES: Final = re.compile(r"\s+")

#: Palabras vacías (español e inglés, las lenguas del corpus medido). Lista fija y versionada con el índice: cambiarla
#: cambia los resultados. Se quitan de la consulta por palabras, nunca de una frase exacta.
STOPWORDS: Final = frozenset(
    """
    a al algo algun alguna algunas alguno algunos ante antes aqui asi aun cada como con contra cual cuales cuando
    cuanto cuanta cuantos cuantas de del desde donde dos e el ella ellas ello ellos en entre era es esa esas ese eso
    esos esta estas este esto estos esta estan estar fue ha han hay hace hacen hacer hasta la las le les lo los mas me
    mi mis mucho muy ni no nos nosotros o os otra otro otros para pero poco por porque puede pueden puedo que quien
    se segun ser si sin sobre son su sus tambien tan tanto te tener tengo tiene tienen todo todos tu tus un una unas
    uno unos usted ya y yo hicimos hemos hacemos
    an and are as at be by can do does for from has have how i in is it its of on or that the their this to was
    what when where which who why will with
    """.split()
)


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _fold_char(char: str) -> str:
    base = unicodedata.normalize("NFD", char)[0]
    return base.lower() if len(base.lower()) == 1 else char


def fold(text: str) -> str:
    """Minúsculas y sin tildes, con la **misma longitud** que ``text`` (en NFC)."""
    return "".join(_fold_char(c) for c in text)


_SEPARATORS: Final = re.compile(r"[\W_]+", re.UNICODE)


def code_key(text: str) -> str:
    """Forma comparable de un código o título: plegado y con los separadores unificados
    (``CCN-STIC-817_Gestión`` → ``ccn stic 817 gestion``)."""
    return _SEPARATORS.sub(" ", fold(nfc(text))).strip()


def squash(text: str) -> str:
    """Espacios colapsados (para comparar citas y textos repetidos)."""
    return _SPACES.sub(" ", text).strip()


def words(text: str) -> list[str]:
    """Palabras de ``text`` en NFC, en su forma original."""
    return _WORD.findall(nfc(text))


def is_stopword(word: str) -> bool:
    return fold(word) in STOPWORDS


#: Terminaciones flexivas y derivativas del español (plegadas), de la más larga a la más corta. Lista fija: cambiarla
#: cambia los resultados de la búsqueda por palabras (medido en la 3.11.0 con el juego de consultas de la fase 11).
_SUFFIXES: Final = tuple(
    sorted(
        """
        amientos imientos amiento imiento aciones uciones adoras adores ancias encias
        acion ucion adora ador ancia encia mente idades idad ivas ivos iva ivo ables ibles able ible
        ando iendo ados idas idos ada ido ida ado ar er ir as es os a e o s
        """.split(),
        key=len,
        reverse=True,
    )
)
#: Letras mínimas que deja la raíz (con menos, la palabra se busca entera).
MIN_STEM: Final = 4


def stem(word: str) -> str:
    """Raíz ligera de una palabra para buscarla como prefijo: plegada y sin la terminación más larga que deje
    ``MIN_STEM`` letras. No es un lematizador: solo acerca formas de la misma familia.

    >>> stem("Teletrabajar"), stem("teletrabajo"), stem("valoración"), stem("datos"), stem("usar")
    ('teletrabaj', 'teletrabaj', 'valor', 'dato', 'usar')
    """
    folded = fold(nfc(word))
    for suffix in _SUFFIXES:
        if folded.endswith(suffix) and len(folded) - len(suffix) >= MIN_STEM:
            return folded[: -len(suffix)]
    return folded


def highlight(text: str, terms: list[str], *, width: int = 220) -> str:
    """Fragmento de ``text`` alrededor de la primera coincidencia, con las coincidencias entre marcas.

    ``terms``: palabras plegadas que casan como prefijo de palabra (``"segur"`` marca «seguridad»). Sin coincidencias,
    el comienzo del texto sin marcas. El texto devuelto es literal (salvo las marcas y los «…» de los extremos).
    """
    text = nfc(text)
    folded = fold(text)
    spans: list[tuple[int, int]] = []
    for match in _WORD.finditer(folded):
        word = match.group(0)
        if any(word.startswith(term) for term in terms if term):
            spans.append(match.span())
    if not spans:
        cut = text[:width]
        return cut + ("…" if len(text) > width else "")
    first = spans[0][0]
    start = max(0, first - width // 3)
    end = min(len(text), start + width)
    if start > 0:
        space = text.find(" ", start, first)
        start = space + 1 if space != -1 else start
    pieces: list[str] = ["…" if start > 0 else ""]
    cursor = start
    for left, right in spans:
        if left < start or right > end:
            continue
        pieces += [text[cursor:left], MARK_START, text[left:right], MARK_END]
        cursor = right
    pieces.append(text[cursor:end])
    if end < len(text):
        pieces.append("…")
    return "".join(pieces)


def quote_of(snippet: str, *, limit: int = 300) -> str:
    """Cita literal de un fragmento: sin marcas ni «…» de los extremos, como mucho ``limit`` caracteres."""
    plain = snippet.replace(MARK_START, "").replace(MARK_END, "")
    plain = plain.removeprefix("…").removesuffix("…").strip()
    return plain[:limit]


def markdown_title(markdown: str, *, max_lines: int = 200, limit: int = 300) -> str | None:
    """Primer título (``#``) del Markdown, en NFC; ``None`` si no hay. El ``title`` del JSON de doc_organize es el
    nombre del fichero, así que el título que se muestra sale de aquí (como en la búsqueda de la 3.8.0)."""
    for line in markdown.splitlines()[:max_lines]:
        stripped = line.strip()
        if stripped.startswith("#"):
            return nfc(stripped.lstrip("#").strip()[:limit]) or None
    return None
