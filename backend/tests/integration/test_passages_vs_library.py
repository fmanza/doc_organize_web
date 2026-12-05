"""Pasajes de la web frente a ``doc_organize.iter_passages`` (2.17.0, L-27) sobre JSON del formato 2.

El dominio no importa doc_organize (capa anticorrupción), así que ``build_document`` reimplementa las reglas del §8.1
para el formato 2. Este test comprueba que dan los mismos pasajes que la librería: tipo, sección, páginas y texto (con
los espacios normalizados, que la web aplana en el texto de una línea). Si la librería cambia una regla, falla aquí.
Fuera del CI (``-m integration``) porque importa doc_organize.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.domain.passages.build import build_document
from app.domain.passages.text import squash
from app.integrations.doc_organize.conversion_json import parse_conversion_json
from tests.conversion_v2 import payload_v2, payload_xlsx_v2

pytestmark = pytest.mark.integration


def _web(payload: dict[str, Any]) -> list[tuple[str, str, tuple[int, ...], str]]:
    record = parse_conversion_json(payload)
    built = build_document(record.chunks, "", format_version=record.format_number)
    return [(p.kind, p.section, p.page_numbers, squash(p.text)) for p in built.passages]


def _library(payload: dict[str, Any]) -> list[tuple[str, str, tuple[int, ...], str]]:
    from doc_organize import iter_passages, parse_conversion_document

    document = parse_conversion_document(payload)
    assert document is not None and document.format_version == 2
    return [(p.kind, p.section, p.locator.page_numbers, squash(p.text)) for p in iter_passages(document)]


@pytest.mark.parametrize("payload", [payload_v2(), payload_xlsx_v2()], ids=["pdf", "xlsx"])
def test_web_passages_match_iter_passages(payload: dict[str, Any]) -> None:
    web = _web(payload)

    assert web == _library(payload)
    assert {kind for kind, *_ in web} >= (
        {"table"} if "xlsx" in payload["source_path"] else {"text", "table", "generated", "index", "repeated"}
    )


def test_library_locator_adds_what_the_web_reads_from_the_chunk() -> None:
    from doc_organize import iter_passages, parse_conversion_document

    document = parse_conversion_document(payload_xlsx_v2())
    assert document is not None
    locators = [p.locator for p in iter_passages(document)]
    assert [(loc.chunk_ids, loc.table_ordinal, loc.sheet) for loc in locators] == [
        (("#/tables/0",), 1, "Ingresos"),
        (("#/tables/1",), 2, "Gastos"),
    ]
    record = parse_conversion_json(payload_xlsx_v2())
    assert [(c.id, c.table_ordinal, c.sheet_name) for c in record.chunks] == [
        ("#/tables/0", 1, "Ingresos"),
        ("#/tables/1", 2, "Gastos"),
    ]
