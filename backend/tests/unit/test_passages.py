"""Índice de pasajes de la fase 12 (§8): construcción, generaciones y consulta sin IA, con el corpus sintético."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from app.domain.passages.build import (
    MAX_DOCUMENT_CHARS,
    WINDOW_CHARS,
    associate_tables,
    build_document,
    is_index,
    markdown_tables,
    split_table,
    triplets,
)
from app.domain.passages.model import Chunk
from app.domain.passages.query import compile_query, incomplete_documents, search_passages
from app.domain.passages.store import (
    BUILDING_MARK,
    LEGACY_SEARCH_DB,
    context_key,
    current_generation,
    folder_of,
    in_project,
    passages_dir,
    update,
)
from app.domain.passages.text import (
    MARK_END,
    MARK_START,
    code_key,
    fold,
    highlight,
    markdown_title,
    nfc,
    quote_of,
)
from app.domain.search.evaluation import evaluate
from app.integrations.doc_organize.conversion_json import (
    ConversionReadError,
    parse_conversion_json,
    read_conversion_json,
    relative_source,
)
from tests.chat_corpus import DESCRIPTION, NFD_NAME, WATERMARK, write_corpus

# --- texto -------------------------------------------------------------------------------------------------------


def test_fold_keeps_length_and_removes_accents() -> None:
    assert fold("Gestión ÁRBOL") == "gestion arbol"
    assert len(fold("ñandú")) == len("ñandú")


def test_code_key_unifies_separators() -> None:
    assert code_key("CCN-STIC-817_Gestión") == "ccn stic 817 gestion"
    assert code_key("op.exp.2") == "op exp 2"


def test_highlight_marks_word_prefixes_and_quote_strips_marks() -> None:
    snippet = highlight("La revisión de accesos es trimestral.", ["revis", "acces"])
    assert f"{MARK_START}revisión{MARK_END}" in snippet
    assert f"{MARK_START}accesos{MARK_END}" in snippet
    assert quote_of(snippet) == "La revisión de accesos es trimestral."


def test_highlight_without_hits_returns_the_beginning() -> None:
    assert highlight("abc " * 100, ["zzz"], width=10) == "abc abc ab…"


# --- JSON de conversión ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("dir\\doc.pdf", "dir/doc.pdf"),
        ("/srv/nas.example.internal/doc.pdf", None),
        ("C:/doc.pdf", None),
        ("../fuera.pdf", None),
        ("", None),
        (None, None),
    ],
)
def test_relative_source(value: object, expected: str | None) -> None:
    assert relative_source(value) == expected


def test_parse_conversion_json_marks_what_is_missing() -> None:
    record = parse_conversion_json(
        {"source_path": "/abs/doc.pdf", "chunks": [{"text": "Hola", "headings": ["H"]}, {"bad": 1}]}
    )
    assert record.source_path is None
    assert record.degraded == "relative_source_path,page_numbers"
    assert [chunk.text for chunk in record.chunks] == ["Hola"]


def test_parse_conversion_json_reads_the_conversion_block() -> None:
    record = parse_conversion_json(
        {
            "source_path": "a.pdf",
            "chunks": [{"text": "x", "page_numbers": [2, 1, 2, True, -1]}],
            "conversion": {"format_version": 2, "doc_organize": "2.16.0"},
        }
    )
    assert record.degraded is None
    assert record.chunks[0].page_numbers == (1, 2)
    assert (record.format_version, record.converter_version) == ("2", "2.16.0")


def test_parse_conversion_json_counts_the_pages_that_are_missing() -> None:
    def record(pages: object) -> tuple[int | None, int | None]:
        parsed = parse_conversion_json({"source_path": "a.pdf", "chunks": [], "conversion": {"pages": pages}})
        return parsed.pages_without_text, parsed.pages_unknown

    assert record({"total": 5, "native_text": [1], "ocr": [2], "without_text": [3], "unknown": [4, 5]}) == (1, 2)
    assert record({"total": 1, "native_text": [1], "ocr": [], "without_text": [], "unknown": []}) == (0, 0)
    assert record(None) == (None, None)  # un documento sin páginas (Office)
    assert record({"total": 2}) == (None, None)


def test_parse_conversion_json_rejects_other_shapes() -> None:
    with pytest.raises(ConversionReadError):
        parse_conversion_json({"chunks": "no"})


def test_read_conversion_json_reports_unreadable(tmp_path: Path) -> None:
    broken = tmp_path / "roto.json"
    broken.write_text("{", encoding="utf-8")
    with pytest.raises(ConversionReadError) as info:
        read_conversion_json(broken)
    assert info.value.reason == "unreadable"


# --- construcción ------------------------------------------------------------------------------------------------


def test_triplets_parse_cells_left_to_right() -> None:
    assert triplets("Licencias, Enero = 1.234,56 €. Soporte, Febrero = 78,90 €.") == [
        ("Licencias", "Enero", "1.234,56 €"),
        ("Soporte", "Febrero", "78,90 €"),
    ]
    assert triplets("Texto corrido sin celdas.") is None


def test_tables_are_associated_by_words_and_split_with_header() -> None:
    markdown = "Intro\n\n| A | B |\n|---|---|\n| uno | dos |\n| tres | cuatro |\n"
    tables = markdown_tables(markdown)
    assert tables == [["| A | B |", "|---|---|", "| uno | dos |", "| tres | cuatro |"]]
    chunks = [Chunk("Intro", (), (1,), (), ()), Chunk("uno, B = dos. tres, B = cuatro.", (), (1,), (), ())]
    assert associate_tables(chunks, markdown) == {1: tables[0]}
    parts = split_table(tables[0], 30)
    assert len(parts) == 2
    assert all(part.startswith("| A | B |\n|---|---|") for part in parts)


def test_index_detection() -> None:
    dotted = "\n".join(f"{i}. Capítulo {i} ........ {i * 3}" for i in range(1, 6))
    assert is_index(dotted)
    numbered = " ".join(f"{i}. Capítulo {i}, Página = {i * 4}." for i in range(1, 5))
    assert is_index(numbered)
    assert not is_index("Activo 1, Importe = 10. Activo 2, Importe = 20. Activo 3, Importe = 30.")


def test_build_document_separates_generated_repeated_and_index() -> None:
    chunks = [
        Chunk("Índice ........ 3\nAlcance ........ 4\nAnexos ........ 9", ("Índice",), (1,), (), ()),
        Chunk(f"Resumen. {DESCRIPTION}", ("Ventas",), (2,), (), (DESCRIPTION,)),
        *[Chunk(WATERMARK, (f"Página {p}",), (p,), (), ()) for p in range(1, 6)],
        Chunk("Texto propio.", ("Ventas",), (3,), (), ()),
    ]
    built = build_document(chunks, "")
    kinds = [passage.kind for passage in built.passages]
    assert kinds.count("index") == 1
    assert kinds.count("generated") == 1
    assert kinds.count("repeated") == 1
    generated = next(p for p in built.passages if p.kind == "generated")
    assert generated.text == DESCRIPTION
    assert DESCRIPTION not in "".join(p.text for p in built.passages if p.kind == "text")
    assert built.pages_seen == frozenset({1, 2, 3, 4, 5})
    assert [p.ordinal for p in built.passages] == list(range(1, len(built.passages) + 1))
    assert all(p.passage_id.startswith(f"{p.ordinal}-") for p in built.passages)


def test_build_document_merges_windows_and_truncates() -> None:
    small = [Chunk(f"Frase {i}.", ("S",), (1,), (), ()) for i in range(10)]
    merged = build_document(small, "")
    assert len(merged.passages) == 1
    paragraph = "palabra " * (WINDOW_CHARS // 8 - 2)
    huge = [Chunk(f"{paragraph}n{i}", (f"S{i}",), (), (), ()) for i in range(MAX_DOCUMENT_CHARS // len(paragraph) + 2)]
    built = build_document(huge, "")
    assert built.truncated
    assert sum(len(p.text) for p in built.passages) <= MAX_DOCUMENT_CHARS


# --- generaciones ------------------------------------------------------------------------------------------------


def test_folder_and_context_key() -> None:
    assert folder_of("a/b/doc.md", ["a", "a/b", "c"]) == "a/b"
    assert folder_of("doc.md", ["a"]) == ""
    assert context_key("a", "x/doc.pdf") == "a/x/doc.pdf"
    assert context_key("", "doc.pdf") == "doc.pdf"
    assert context_key("a", None) is None


@pytest.fixture
def corpus(tmp_path: Path) -> tuple[Path, Path]:
    conversion = tmp_path / "Conversión"
    write_corpus(conversion)
    return conversion, tmp_path / "state"


def test_update_builds_publishes_and_is_incremental(corpus: tuple[Path, Path]) -> None:
    conversion, state = corpus
    passages_dir(state).mkdir(parents=True)
    (state / LEGACY_SEARCH_DB).write_text("antiguo", encoding="utf-8")
    first = update(
        state,
        conversion,
        folders=["corpus"],
        read_json=read_conversion_json,
        conversion_errors=[("corpus", "roto.pdf")],
    )
    assert first.added == first.documents + sum(v for k, v in first.not_indexed.items() if k != "conversion_error")
    assert first.not_indexed == {"no_json": 1, "conversion_error": 1}
    assert first.documents == 9
    assert first.unknown_coverage > 0  # sin contador de páginas, los PDF tienen cobertura desconocida
    assert current_generation(state) is not None
    assert not (state / LEGACY_SEARCH_DB).exists()
    assert not (passages_dir(state) / BUILDING_MARK).exists()

    second = update(state, conversion, folders=["corpus"], read_json=read_conversion_json)
    assert (second.added, second.updated, second.removed) == (0, 0, 0)
    assert second.passages == first.passages

    changed = conversion / "corpus" / "procedimiento.md"
    changed.write_text(changed.read_text(encoding="utf-8") + "\nAñadido.\n", encoding="utf-8")
    (conversion / "corpus" / "ventas.md").unlink()
    third = update(state, conversion, folders=["corpus"], read_json=read_conversion_json)
    assert (third.added, third.updated, third.removed) == (0, 1, 1)
    generations = sorted(p.name for p in passages_dir(state).glob("g*.db"))
    assert len(generations) == 2  # la publicada y la anterior


def test_page_counter_decides_pdf_coverage(corpus: tuple[Path, Path]) -> None:
    conversion, state = corpus
    calls: list[tuple[str, str]] = []

    def counter(folder: str, source: str) -> int | None:
        calls.append((folder, source))
        return 7 if source == "norma.pdf" else 1

    stats = update(state, conversion, folders=["corpus"], read_json=read_conversion_json, page_counter=counter)
    assert ("corpus", "norma.pdf") in calls
    assert all(source.endswith(".pdf") for _, source in calls)
    # La norma tiene 7 páginas y el JSON solo cubre 6; el JSON antiguo no tiene ruta relativa (no se cuenta).
    assert stats.unknown_coverage == 1


def test_visual_and_empty_outputs_are_not_indexed_with_their_reason(tmp_path: Path) -> None:
    conversion = tmp_path / "Conversión"
    (conversion / "c").mkdir(parents=True)
    for stem, markdown in (("escaneo", "<!-- image -->\n"), ("vacio", "\n")):
        (conversion / "c" / f"{stem}.md").write_text(markdown, encoding="utf-8")
        (conversion / "c" / f"{stem}.json").write_text('{"source_path": "x.pdf", "chunks": []}', encoding="utf-8")
    (conversion / "c" / "roto.md").write_text("x", encoding="utf-8")
    (conversion / "c" / "roto.json").write_text("{", encoding="utf-8")

    stats = update(tmp_path / "state", conversion, folders=["c"], read_json=read_conversion_json)

    assert stats.not_indexed == {"visual": 1, "empty": 1, "unreadable": 1}
    assert stats.documents == 0


def test_failed_update_keeps_the_published_generation(corpus: tuple[Path, Path]) -> None:
    conversion, state = corpus
    update(state, conversion, folders=["corpus"], read_json=read_conversion_json)
    published = current_generation(state)

    def cancel() -> None:
        raise RuntimeError("cancelado")

    for i in range(120):  # pasa de un lote para que se compruebe la cancelación
        (conversion / "corpus" / f"extra{i}.md").write_text("x", encoding="utf-8")
    with pytest.raises(RuntimeError):
        update(state, conversion, folders=["corpus"], read_json=read_conversion_json, check_cancelled=cancel)
    assert current_generation(state) == published
    assert sorted(p.name for p in passages_dir(state).glob("g*.db")) == [published.name] if published else []
    assert not (passages_dir(state) / BUILDING_MARK).exists()


# --- consulta ----------------------------------------------------------------------------------------------------


def test_compile_query_drops_stopwords_and_requires_codes() -> None:
    compiled = compile_query("¿Cuál es el procedimiento PR-SEG-004 de accesos?")
    assert compiled.codes == ["PR-SEG-004"]
    assert compiled.match == '"PR SEG 004" AND ("procedimiento"* OR "proced"* OR "accesos"* OR "acces"*)'
    assert compile_query('"revisión de accesos"').match == '"revisión de accesos"'
    assert compile_query("de la").match == '("de" OR "la")'
    assert compile_query("CCN-STIC 817").codes == ["CCN-STIC 817"]


@pytest.mark.parametrize("text", ['x") OR passages MATCH ("y', "a*b OR NEAR(", "^col: -z", '"', "*", "AND OR NOT"])
def test_compile_query_never_passes_fts_syntax(text: str) -> None:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE VIRTUAL TABLE t USING fts5(body)")
    match = compile_query(text).match
    if match is not None:
        conn.execute("SELECT count(*) FROM t WHERE t MATCH ?", (match,)).fetchone()


@pytest.fixture
def indexed(corpus: tuple[Path, Path]) -> Path:
    conversion, state = corpus
    update(state, conversion, folders=["corpus"], read_json=read_conversion_json)
    return state


def test_search_recall_on_the_synthetic_corpus(corpus: tuple[Path, Path]) -> None:
    conversion, state = corpus
    queries = write_corpus(conversion)
    update(state, conversion, folders=["corpus"], read_json=read_conversion_json)
    report = evaluate(queries, lambda q: [h.output for h in search_passages(state, q, limit=10, offset=0).hits])
    assert report.recall[10] == 1.0


def test_search_returns_locator_snippet_and_summary(indexed: Path) -> None:
    result = search_passages(indexed, "revisión de accesos", limit=5, offset=0)
    hit = result.hits[0]
    assert hit.output == "corpus/procedimiento.md"
    assert hit.section == "PR-SEG-004 Control de accesos"
    assert hit.context_key == "corpus/procedimiento.docx"
    assert MARK_START in hit.snippet
    assert hit.quote and MARK_START not in hit.quote
    assert result.status == "ready" and result.generation and result.built_at
    assert result.summary is not None
    assert result.summary.not_indexed == {"no_json": 1}
    assert result.summary.coverage == "partial"


def test_code_matches_titles_with_other_separators(indexed: Path) -> None:
    result = search_passages(indexed, "PR SEG 004", mode="code", limit=5, offset=0)
    assert [h.output for h in result.hits][:1] == ["corpus/procedimiento.md"]


def test_hidden_kinds_need_to_be_asked_for(indexed: Path) -> None:
    assert search_passages(indexed, '"Copia controlada"', limit=5, offset=0).total == 0
    shown = search_passages(indexed, '"Copia controlada"', include_hidden=True, limit=5, offset=0)
    assert shown.hits and shown.hits[0].kind == "repeated"


def test_nfd_names_and_queries_match(indexed: Path) -> None:
    result = search_passages(indexed, "longitud minima", limit=5, offset=0)
    # La salida queda como está en disco (el visor la abre así); el título, que es el primer encabezado, en NFC (§8.1).
    assert nfc(result.hits[0].output) == f"corpus/{nfc(NFD_NAME)}.md"
    assert result.hits[0].title == nfc("Contraseñas")


def test_the_title_is_the_first_markdown_heading() -> None:
    """El ``title`` del JSON de doc_organize es el nombre del fichero; el visible es el primer encabezado."""
    assert markdown_title("Texto\n\n## Nota sintética\n\n# Otro") == "Nota sintética"
    assert markdown_title("sin títulos") is None


def test_visibility_is_applied_inside_the_query(indexed: Path) -> None:
    def visible(output: str, source: str | None, key: str | None) -> bool:
        return output != "corpus/procedimiento.md"

    result = search_passages(indexed, "revisión de accesos", visible=visible, limit=5, offset=0)
    assert "corpus/procedimiento.md" not in [h.output for h in result.hits]
    assert result.summary is not None and result.summary.documents == 8


def test_expected_keys_count_documents_without_conversion(indexed: Path) -> None:
    result = search_passages(
        indexed, "accesos", expected_keys={"corpus/procedimiento.docx", "corpus/falta.pdf"}, limit=5, offset=0
    )
    assert result.summary is not None
    assert result.summary.not_indexed["not_converted"] == 1


def test_missing_and_building_index(tmp_path: Path) -> None:
    assert search_passages(tmp_path, "x", limit=5, offset=0).status == "missing"
    passages_dir(tmp_path).mkdir(parents=True)
    (passages_dir(tmp_path) / BUILDING_MARK).write_text("g1.db", encoding="utf-8")
    assert search_passages(tmp_path, "x", limit=5, offset=0).status == "building"


def _paged(conversion: Path, stem: str, *, without_text: list[int], unknown: list[int]) -> None:
    folder = conversion / "c"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{stem}.md").write_text(f"# {stem}\n\nTexto de {stem}.\n", encoding="utf-8")
    payload = {
        "source_path": f"{stem}.pdf",
        "title": stem,
        "chunks": [{"text": f"Texto de {stem}.", "headings": [], "page_numbers": [1]}],
        "conversion": {
            "format_version": 2,
            "pages": {"total": 5, "native_text": [1], "ocr": [], "without_text": without_text, "unknown": unknown},
        },
    }
    (folder / f"{stem}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_incomplete_documents_come_from_the_page_inventory(tmp_path: Path) -> None:
    """3.19.0: primero las que tienen más páginas sin procesar; las completas no salen."""
    conversion, state = tmp_path / "Conversión", tmp_path / "state"
    _paged(conversion, "completo", without_text=[], unknown=[])
    _paged(conversion, "blanco", without_text=[2, 3, 4], unknown=[])
    _paged(conversion, "cortado", without_text=[], unknown=[4, 5])
    update(state, conversion, folders=["c"], read_json=read_conversion_json)

    found = incomplete_documents(state, limit=10, offset=0)
    page = incomplete_documents(state, limit=1, offset=1)
    hidden = incomplete_documents(state, visible=lambda output, *_: "blanco" not in output, limit=10, offset=0)

    assert found.status == "ready" and found.total == 2 and found.built_at is not None
    assert [(d.output, d.source, d.pages_total, d.pages_without_text, d.pages_unknown) for d in found.documents] == [
        ("c/cortado.md", "cortado.pdf", 5, 0, 2),
        ("c/blanco.md", "blanco.pdf", 5, 3, 0),
    ]
    assert page.total == 2 and [d.output for d in page.documents] == ["c/blanco.md"]
    assert hidden.total == 1 and [d.output for d in hidden.documents] == ["c/cortado.md"]


def test_an_older_index_does_not_say_that_nothing_is_missing(tmp_path: Path) -> None:
    conversion, state = tmp_path / "Conversión", tmp_path / "state"
    _paged(conversion, "cortado", without_text=[], unknown=[5])
    update(state, conversion, folders=["c"], read_json=read_conversion_json)
    published = current_generation(state)
    assert published is not None
    with closing(sqlite3.connect(published)) as conn, conn:
        conn.execute("ALTER TABLE documents DROP COLUMN pages_unknown")
        conn.execute("ALTER TABLE documents DROP COLUMN pages_without_text")
        conn.execute("UPDATE meta SET value = '1.1' WHERE key = 'index_version'")

    old = incomplete_documents(state, limit=10, offset=0)
    assert (old.status, old.total) == ("missing", 0)
    assert search_passages(state, "texto", limit=5, offset=0).status == "ready"  # se sigue pudiendo buscar

    update(state, conversion, folders=["c"], read_json=read_conversion_json)
    assert incomplete_documents(state, limit=10, offset=0).total == 1


def test_pointer_outside_the_directory_is_ignored(tmp_path: Path) -> None:
    passages_dir(tmp_path).mkdir(parents=True)
    (passages_dir(tmp_path) / "current").write_text("../config.db", encoding="utf-8")
    assert current_generation(tmp_path) is None


def test_words_match_other_forms_of_the_same_family(indexed: Path) -> None:
    """«controlar» no es prefijo de «Control»: se busca por la raíz (3.11.0, preguntas naturales)."""
    assert compile_query("controlar").match == '("controlar"* OR "control"*)'
    result = search_passages(indexed, "controlar", limit=5, offset=0)
    assert "corpus/procedimiento.md" in [hit.output for hit in result.hits]


def test_stopword_only_query_still_searches(indexed: Path) -> None:
    result = search_passages(indexed, "de la", limit=5, offset=0)
    assert result.status == "ready"
    assert result.total > 0


def test_unknown_conversion_errors_keep_the_previous_ones(corpus: tuple[Path, Path]) -> None:
    """Auditoría de la fase 12: con el origen inaccesible no se leen los errores de conversión; se conservan los de la
    generación anterior para no dar por completa la cobertura de «todos los convertidos» (puerta 4)."""
    conversion, state = corpus
    update(
        state, conversion, folders=["corpus"], read_json=read_conversion_json, conversion_errors=[("corpus", "x.pdf")]
    )

    kept = update(state, conversion, folders=["corpus"], read_json=read_conversion_json, conversion_errors=None)
    summary = search_passages(state, "presupuesto", limit=10, offset=0).summary

    assert kept.not_indexed.get("conversion_error") == 1
    assert summary is not None and summary.coverage == "partial"
    assert "not_indexed:conversion_error" in summary.reasons


def test_codes_and_phrases_without_letters_or_digits_are_ignored() -> None:
    assert compile_query("____ seguridad").match == '("seguridad"* OR "segur"*)'
    assert compile_query('"--" seguridad').match == '("seguridad"* OR "segur"*)'


def test_folders_are_compared_in_nfc() -> None:
    nfd = nfc("Año").replace("ñ", "n\u0303")
    assert folder_of(f"{nfd}/x.md", ["Año"]) == "Año"
    assert in_project(f"{nfd}/x.md", ["Año"]) and not in_project("viejo/x.md", ["Año"])
    assert in_project("viejo/x.md", ["", "Año"])


# --- Formato 2 de doc_organize 2.17.0 (L-23…L-27) -----------------------------------------------------------------


def test_format_2_json_is_read_with_identity_labels_and_inventory() -> None:
    from app.integrations.doc_organize.conversion_json import parse_conversion_json
    from tests.conversion_v2 import payload_v2, payload_xlsx_v2

    record = parse_conversion_json(payload_v2())
    sheets = parse_conversion_json(payload_xlsx_v2())

    assert (record.format_version, record.format_number, record.document_title, record.page_total) == (
        "2",
        2,
        "Informe anual 2026",
        6,
    )
    assert record.chunks[0].id == "#/texts/0" and record.chunks[0].labels == ("title",)
    assert [c.sheet_name for c in sheets.chunks] == ["Ingresos", "Gastos"] and all(c.is_table for c in sheets.chunks)
    assert sheets.page_total is None and sheets.document_title is None


def test_format_version_that_is_not_an_integer_is_ignored() -> None:
    from app.integrations.doc_organize.conversion_json import parse_conversion_json

    record = parse_conversion_json({"chunks": [], "conversion": {"format_version": "2", "pages": {"total": True}}})

    assert record.format_version is None and record.format_number is None and record.page_total is None


def test_format_2_passages_come_from_labels_without_markdown() -> None:
    from app.integrations.doc_organize.conversion_json import parse_conversion_json
    from tests.conversion_v2 import WATERMARK, payload_v2

    record = parse_conversion_json(payload_v2())
    built = build_document(record.chunks, "", format_version=record.format_number)
    kinds = [p.kind for p in built.passages]

    assert kinds[:3] == ["text", "index", "repeated"]
    assert sum(p.text == WATERMARK for p in built.passages) == 1
    generated = next(p for p in built.passages if p.kind == "generated")
    assert generated.text == "A bar chart with five bars." and generated.section == "2. Datos"
    tables = [p for p in built.passages if p.kind == "table"]
    assert len(tables) > 1 and all(p.structured for p in tables)
    assert all("| Partida | Importe | Variación |\n| - | - | - |" in p.text for p in tables)
    assert tables[0].text.startswith("Tabla 2. Gasto") and all(len(p.text) <= WINDOW_CHARS for p in tables)
    intro = next(p for p in built.passages if p.section == "1. Introducción")
    assert intro.kind == "text" and "superávit" in intro.text and "plantilla" in intro.text


def test_format_1_json_keeps_the_heuristic_rules() -> None:
    """Sin ``format_version`` las etiquetas no cuentan: una tabla en tripletas sigue asociándose con el Markdown."""
    chunk = Chunk("Enero, Importe = 100. Febrero, Importe = 200.", labels=("table",))

    built = build_document([chunk], "", format_version=None)

    assert [(p.kind, p.structured) for p in built.passages] == [("table", False)]
