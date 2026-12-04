"""Índice de búsqueda, esquema 2 (chat documental fase 11): origen del JSON, truncado, estado y exclusión."""

from __future__ import annotations

import json
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path

import pytest

from app.domain.projects.exclusions import EffectiveExclusion, OutputExclusion
from app.domain.search import index as search_index
from app.domain.search.index import reindex, search, source_path_of


def _md(root: Path, rel: str, text: str, source: object = None) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if source is not None:
        path.with_suffix(".json").write_text(json.dumps({"source_path": source}), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("sub/a.pdf", "sub/a.pdf"),
        ("sub\\a.pdf", "sub/a.pdf"),
        (unicodedata.normalize("NFD", "Café.docx"), "Café.docx"),
        ("/srv/a.pdf", None),
        ("C:\\datos\\a.pdf", None),
        ("../fuera.pdf", None),
        ("", None),
        (42, None),
    ],
)
def test_source_path_of_reads_only_relative_paths(tmp_path: Path, source: object, expected: str | None) -> None:
    markdown = _md(tmp_path, "a.md", "x", source=source)

    assert source_path_of(markdown) == expected


def test_source_path_of_without_or_with_a_broken_json(tmp_path: Path) -> None:
    alone = _md(tmp_path, "solo.md", "x")
    broken = _md(tmp_path, "roto.md", "x")
    broken.with_suffix(".json").write_text("{no es json", encoding="utf-8")

    assert source_path_of(alone) is None
    assert source_path_of(broken) is None


def test_reindex_marks_truncated_and_completes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(search_index, "MAX_INDEXED_CHARS", 10)
    root = tmp_path / "conv"
    _md(root, "a/largo.md", "luz " + "y" * 30, source="largo.pdf")
    _md(root, "a/corto.md", "luz")
    db = tmp_path / "search.db"

    stats = reindex(db, root)
    result = search(db, "luz", limit=10, offset=0)

    assert stats.truncated == 1 and stats.total == 2
    assert result.status == "ready" and result.truncated_total == 1
    assert {h.output_path: h.truncated for h in result.hits} == {"a/largo.md": True, "a/corto.md": False}
    with closing(sqlite3.connect(db)) as conn:
        assert dict(conn.execute("SELECT path, source FROM docs")) == {"a/largo.md": "largo.pdf", "a/corto.md": None}


def test_a_cancelled_first_pass_stays_building(tmp_path: Path) -> None:
    root = tmp_path / "conv"
    for i in range(search_index.BATCH + 1):
        _md(root, f"n{i:03d}.md", "luz")
    db = tmp_path / "search.db"

    def cancel() -> None:
        raise RuntimeError("cancelado")

    with pytest.raises(RuntimeError):
        reindex(db, root, check_cancelled=cancel)

    assert search(db, "luz", limit=5, offset=0).status == "building"
    reindex(db, root)
    assert search(db, "luz", limit=5, offset=0).status == "ready"


def test_missing_index_and_empty_query(tmp_path: Path) -> None:
    db = tmp_path / "search.db"

    assert search(db, "luz", limit=5, offset=0).status == "missing"
    reindex(db, tmp_path / "no-existe")
    empty = search(db, "a", limit=5, offset=0)  # una letra: no es consulta
    assert empty.status == "ready" and empty.hits == [] and empty.total == 0


def test_exclusion_inside_the_query_keeps_total_and_pages_consistent(tmp_path: Path) -> None:
    root = tmp_path / "conv"
    for i in range(6):
        folder = "fuera" if i % 2 else "dentro"
        _md(root, f"2024/{folder}/doc{i}.md", "luz", source=f"{folder}/doc{i}.pdf")
    db = tmp_path / "search.db"
    reindex(db, root)
    excluded = OutputExclusion(["2024"], EffectiveExclusion(paths=["2024/fuera"]))

    first = search(db, "luz", excluded=excluded, limit=2, offset=0)
    second = search(db, "luz", excluded=excluded, limit=2, offset=2)

    assert first.total == second.total == 3
    assert {h.output_path for h in first.hits + second.hits} == {f"2024/dentro/doc{i}.md" for i in (0, 2, 4)}


@pytest.mark.parametrize(
    ("output", "source", "excluded"),
    [
        ("2024/privado/a.md", "privado/a.pdf", True),
        ("2024/privadox/a.md", "privadox/a.pdf", False),
        ("2024/a.md", "a.tmp", True),  # patrón con extensión: necesita el origen del JSON
        ("2024/a.md", None, False),  # sin JSON no se sabe la extensión (modo degradado)
        ("2024/privado/a.md", None, True),  # el prefijo de carpeta sí funciona sin JSON
        ("2024/@eaDir/a.md", "@eaDir/a.jpg", True),
        ("2024/x/~$borrador.md", "x/~$borrador.docx", True),
        ("2025/privado/a.md", "privado/a.pdf", False),  # otra carpeta de origen
        ("otra/a.md", "a.tmp", False),  # fuera de las carpetas: lo filtra la carpeta
        (unicodedata.normalize("NFD", "2024/Ñandú/a.md"), None, True),  # NFD frente a NFC
    ],
)
def test_output_exclusion(output: str, source: str | None, excluded: bool) -> None:
    exclusion = EffectiveExclusion(paths=["2024/privado", "2024/Ñandú"], patterns=["*.tmp", "@eaDir", "~$*"])

    assert OutputExclusion(["2024", "2025"], exclusion)(output, source) is excluded


def test_output_exclusion_with_the_root_folder() -> None:
    exclusion = EffectiveExclusion(paths=["privado"], patterns=[])
    check = OutputExclusion([""], exclusion)

    assert check("privado/a.md", "privado/a.pdf") is True
    assert check("publico/a.md", "publico/a.pdf") is False
    assert OutputExclusion([""], EffectiveExclusion()).empty


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("de la seguridad", '"seguridad"*'),  # las cortas casan con media lengua como prefijo
        ("se usa el café", '"café"*'),
        ("de la", '"de" "la"'),  # solo cortas: sin prefijo
        ("a", None),
    ],
)
def test_snippet_query_marks_only_long_words(text: str, expected: str | None) -> None:
    assert search_index.snippet_query(text) == expected


def test_snippet_skips_prefixes_of_short_words(tmp_path: Path) -> None:
    """Regresión del tope de 5 s: ``"de"*`` en ``snippet()`` (coste cuadrático, no interrumpible) tardaba segundos
    en documentos grandes. El fragmento marca ``seguridad`` y no ``de``/``del``."""
    root = tmp_path / "conv"
    _md(root, "a.md", "plan de seguridad del sistema")
    db = tmp_path / "search.db"
    reindex(db, root)

    [hit] = search(db, "de seguridad", limit=5, offset=0).hits

    assert hit.snippet == f"plan de {search_index.MARK_START}seguridad{search_index.MARK_END} del sistema"


def test_spent_snippet_budget_keeps_the_page_without_snippets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "conv"
    for i in range(3):
        _md(root, f"doc{i}.md", "luz")
    db = tmp_path / "search.db"
    reindex(db, root)
    monkeypatch.setattr(search_index, "SNIPPET_SECONDS", 0.0)

    result = search(db, "luz", limit=2, offset=0)

    assert result.total == 3 and len(result.hits) == 2
    assert [h.snippet for h in result.hits] == ["", ""]
