"""Etiquetado del ``held_out`` ampliado (``scripts/heldout_labeling.py``, F1 M3) con el corpus sintético."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from tests.chat_corpus import write_corpus
from tests.fake_litellm import FakeLiteLLM

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import heldout_labeling as script  # noqa: E402

KEY = "sk-labeling"
#: (id, tipo, pregunta, de memoria). La pregunta de h03 no tiene respuesta en el corpus.
QUESTIONS = [
    ("h01", "table", "soporte febrero presupuesto", "presupuesto.pdf"),
    ("h02", "keywords", "PR-SEG-004 revisión de accesos", ""),
    ("h03", "unanswerable", "teletrabajo internacional en verano", ""),
    ("h04", "natural", "", ""),  # sin escribir: se ignora
]


def _workbook(path: Path) -> Path:
    workbook = Workbook()
    workbook.active.title = "Instrucciones"
    questions = workbook.create_sheet(script.QUESTIONS_SHEET)
    questions.append(["id", "tipo", "idioma", "pregunta", "documentos", "versiones", "notas"])
    for qid, qtype, text, remembered in QUESTIONS:
        questions.append([qid, qtype, "es", text or None, remembered or None, None, None])
    candidates = workbook.create_sheet(script.CANDIDATES_SHEET)
    candidates.append(list(script.CANDIDATE_HEADER))
    candidates.append(["(la rellena el script)", None, None, None, None, None, None, None, None])
    workbook.save(path)
    return path


@pytest.fixture
def corpus(tmp_path: Path) -> tuple[Path, Path, Path]:
    conversion = tmp_path / "Conversión"
    existing = write_corpus(conversion)
    queries = tmp_path / "consultas.json"
    queries.write_text(existing.model_dump_json(), encoding="utf-8")
    return conversion, _workbook(tmp_path / "etiquetado.xlsx"), queries


def _rows(workbook: Path) -> list[tuple[object, ...]]:
    sheet = load_workbook(workbook)[script.CANDIDATES_SHEET]
    return [row for row in sheet.iter_rows(min_row=2, values_only=True) if row[0]]


def _mark(workbook: Path, marks: dict[tuple[str, str], str]) -> None:
    book = load_workbook(workbook)
    for row in book[script.CANDIDATES_SHEET].iter_rows(min_row=2):
        if (mark := marks.get((row[0].value, row[2].value))) is not None:
            row[7].value = mark
    book.save(workbook)


def test_candidates_fill_the_sheet_from_three_sources(
    corpus: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    conversion, workbook, _ = corpus
    assert script.main(["candidates", "--workbook", str(workbook), "--conversion", str(conversion)]) == 0
    rows = _rows(workbook)
    assert {row[0] for row in rows} <= {"h01", "h02", "h03"}  # h04 sin pregunta no busca nada
    table = {row[2]: row for row in rows if row[0] == "h01"}
    assert "corpus/presupuesto.md" in table
    found_by = str(table["corpus/presupuesto.md"][5])
    assert "bm25" in found_by
    assert "nombre" in found_by
    assert "memoria" in found_by
    assert all(row[7] in (None, "") for row in rows)  # nadie ha marcado aún
    out = capsys.readouterr().out
    # La consola solo da recuentos.
    assert "presupuesto" not in out
    assert "soporte" not in out


def test_candidates_with_embeddings_and_kept_marks(
    corpus: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    conversion, workbook, _ = corpus
    monkeypatch.setenv("DOC_ORGANIZE_LITELLM_BASE_URL", "https://litellm.example.internal")
    monkeypatch.setenv("DOC_ORGANIZE_LITELLM_VIRTUAL_KEY", KEY)
    litellm = FakeLiteLLM(keys={KEY}).install(monkeypatch)
    args = ["candidates", "--workbook", str(workbook), "--conversion", str(conversion)]
    assert script.main(args) == 0
    _mark(workbook, {("h01", "corpus/presupuesto.md"): "responde"})
    assert script.main([*args, "--embeddings"]) == 0
    assert litellm.sent(path="/embeddings")
    rows = {(row[0], row[2]): row for row in _rows(workbook)}
    assert rows[("h01", "corpus/presupuesto.md")][7] == "responde"  # la marca se conserva
    assert any("embeddings" in str(row[5]) for row in rows.values())


def test_convert_adds_held_out_queries_and_keeps_existing(corpus: tuple[Path, Path, Path]) -> None:
    conversion, workbook, queries = corpus
    before = json.loads(queries.read_text(encoding="utf-8"))["queries"]
    assert script.main(["candidates", "--workbook", str(workbook), "--conversion", str(conversion)]) == 0
    _mark(
        workbook,
        {
            ("h01", "corpus/presupuesto.md"): "responde",
            ("h02", "corpus/procedimiento.md"): "en parte",
        },
    )
    # Una versión antigua que la búsqueda no propuso: la persona la añade a mano.
    book = load_workbook(workbook)
    book[script.CANDIDATES_SHEET].append(["h02", None, "corpus/antiguo.md", None, None, None, None, "versión anterior"])
    book.save(workbook)
    args = ["convert", "--workbook", str(workbook), "--conversion", str(conversion), "--queries", str(queries)]
    assert script.main(args) == 0
    data = json.loads(queries.read_text(encoding="utf-8"))["queries"]
    backup = json.loads(queries.with_suffix(".json.bak").read_text(encoding="utf-8"))["queries"]
    assert [q["id"] for q in data[: len(before)]] == [q["id"] for q in before] == [q["id"] for q in backup]
    new = {q["id"]: q for q in data[len(before) :]}
    assert set(new) == {"h01", "h02", "h03"}
    assert all(q["split"] == "held_out" and script.TAG in q["tags"] for q in new.values())
    assert new["h01"]["expected_sources"] == ["corpus/presupuesto.md"]
    assert new["h02"]["superseded_sources"] == ["corpus/antiguo.md"]
    assert new["h03"]["answerable"] is False
    assert new["h03"]["expected_sources"] == []
    # Volver a convertir reemplaza las del libro, no las duplica.
    assert script.main(args) == 0
    assert len(json.loads(queries.read_text(encoding="utf-8"))["queries"]) == len(before) + 3


def test_convert_reports_problems_without_writing(
    corpus: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    conversion, workbook, queries = corpus
    original = queries.read_text(encoding="utf-8")
    assert script.main(["candidates", "--workbook", str(workbook), "--conversion", str(conversion)]) == 0
    # h01 y h02 sin marcar (respondibles sin fuente); h03, sin respuesta, con una fuente marcada a mano.
    book = load_workbook(workbook)
    book[script.CANDIDATES_SHEET].append(["h03", None, "corpus/manual.md", None, None, None, None, "responde", None])
    book.save(workbook)
    args = ["convert", "--workbook", str(workbook), "--conversion", str(conversion), "--queries", str(queries)]
    assert script.main(args) == 1
    out = capsys.readouterr().out
    assert "h01: respondible sin ninguna fuente marcada" in out
    assert "h03: sin respuesta pero con fuentes marcadas" in out
    assert "teletrabajo" not in out
    assert queries.read_text(encoding="utf-8") == original


def test_version_key_and_words() -> None:
    assert script.version_key("ISO/Manual_v1.md") == script.version_key("ISO/Manual_V3.0.md")
    assert script.version_key("ISO/Manual_v1.md") != script.version_key("ENS/Manual_v1.md")
    assert script.words("¿Qué dice la política?") == {"dice", "politica"}


def test_fill_snippets_uses_the_document_closest_sentences(tmp_path: Path) -> None:
    from heldout_labeling import Candidate, fill_snippets

    (tmp_path / "ENS").mkdir()
    (tmp_path / "ENS" / "doc.md").write_text(
        "# Manual\n\nIntroducción general.\n\nEl responsable de seguridad es la Dirección.\n", encoding="utf-8"
    )
    found = {"ENS/doc.md": Candidate("ENS/doc.md", found_by=["nombre"]), "x.md": Candidate("x.md", snippet="ya")}
    fill_snippets(tmp_path, "¿Quién es el responsable de seguridad?", found)
    assert "El responsable de seguridad es la Dirección." in found["ENS/doc.md"].snippet
    assert found["x.md"].snippet == "ya"


def test_template_creates_a_blank_workbook_that_the_other_commands_accept(
    corpus: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    conversion, _, queries = corpus
    before = json.loads(queries.read_text(encoding="utf-8"))["queries"]
    book = tmp_path / "nuevo" / "control.xlsx"

    assert script.main(["template", "--workbook", str(book), "--count", "12", "--prefix", "k"]) == 0

    workbook = load_workbook(book)
    assert workbook.sheetnames == ["Instrucciones", script.QUESTIONS_SHEET, script.CANDIDATES_SHEET]
    rows = list(workbook[script.QUESTIONS_SHEET].iter_rows(min_row=2, values_only=True))
    assert [rows[0][0], rows[-1][0], len(rows)] == ["k01", "k12", 12]
    assert {row[1] for row in rows} <= script.TYPES
    assert script.read_questions(workbook) == []  # los ejemplos están en «Instrucciones», no cuentan como preguntas
    workbook[script.QUESTIONS_SHEET]["D2"] = "soporte febrero presupuesto"
    workbook[script.QUESTIONS_SHEET]["B2"] = "table"
    workbook.save(book)
    base = ["--workbook", str(book), "--conversion", str(conversion)]
    assert script.main(["candidates", *base]) == 0
    _mark(book, {("k01", "corpus/presupuesto.md"): "responde"})
    assert script.main(["convert", *base, "--queries", str(queries), "--tag", "control_2"]) == 0
    after = json.loads(queries.read_text(encoding="utf-8"))["queries"]
    assert after[:-1] == before and after[-1]["tags"] == ["control_2", "table"]


def test_template_never_replaces_a_workbook(corpus: tuple[Path, Path, Path]) -> None:
    _, workbook, _ = corpus
    before = workbook.read_bytes()

    assert script.main(["template", "--workbook", str(workbook)]) == 1
    assert workbook.read_bytes() == before


def test_a_second_workbook_with_its_own_tag_keeps_the_first(
    corpus: tuple[Path, Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    conversion, first, queries = corpus
    marks = {("h01", "corpus/presupuesto.md"): "responde", ("h02", "corpus/procedimiento.md"): "responde"}
    args = ["--conversion", str(conversion)]
    assert script.main(["candidates", "--workbook", str(first), *args]) == 0
    _mark(first, marks)
    assert script.main(["convert", "--workbook", str(first), *args, "--queries", str(queries)]) == 0
    total = len(json.loads(queries.read_text(encoding="utf-8"))["queries"])
    second = tmp_path / "segundo.xlsx"
    assert script.main(["template", "--workbook", str(second), "--count", "2"]) == 0
    book = load_workbook(second)
    book[script.QUESTIONS_SHEET]["B2"] = "unanswerable"
    book[script.QUESTIONS_SHEET]["D2"] = "cantina del faro"
    book.save(second)
    convert = ["convert", "--workbook", str(second), *args, "--queries", str(queries), "--tag", "control_2"]
    assert script.main(convert) == 0
    assert len(json.loads(queries.read_text(encoding="utf-8"))["queries"]) == total + 1

    # Una pregunta que ya está en el conjunto no se admite otra vez.
    book[script.QUESTIONS_SHEET]["D2"] = "Teletrabajo internacional"
    book.save(second)
    assert script.main(convert) == 1
    assert "c01: misma pregunta que q-none" in capsys.readouterr().out
