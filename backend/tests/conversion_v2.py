"""JSON de conversión sintéticos en el formato 2 de doc_organize 2.17.0 (L-23…L-27), para los tests de pasajes."""

from __future__ import annotations

from typing import Any

_ROWS = "\n".join(f"| Partida {n} | {n * 100},00 EUR | {n} % |" for n in range(1, 120))
BIG_TABLE = f"Tabla 2. Gasto\n\n| Partida | Importe | Variación |\n| - | - | - |\n{_ROWS}"
WATERMARK = "Documento controlado: copia impresa sin validez"


def payload_v2() -> dict[str, Any]:
    """Un PDF sintético: portada, texto, imagen con descripción, tabla enorme, índice, marca de agua repetida."""
    chunks: list[dict[str, Any]] = [
        {"text": "Informe anual 2026", "headings": [], "page_numbers": [1], "id": "#/texts/0", "labels": ["title"]},
        {
            "text": "1. Introducción ........ 2\n2. Datos ........ 3\n3. Conclusiones ........ 5",
            "headings": ["Índice"],
            "page_numbers": [1],
            "id": "#/tables/0",
            "labels": ["document_index"],
        },
    ]
    for page in range(2, 7):
        chunks.append(
            {
                "text": WATERMARK,
                "headings": [],
                "page_numbers": [page],
                "id": f"#/texts/{page}0",
                "labels": ["page_footer"],
            }
        )
    chunks += [
        {
            "text": "El año cerró con superávit.\nLos ingresos crecieron.",
            "headings": ["1. Introducción"],
            "page_numbers": [2],
            "id": "#/texts/7",
            "labels": ["text"],
        },
        {
            "text": "Se mantuvo la plantilla.",
            "headings": ["1. Introducción"],
            "page_numbers": [2],
            "id": "#/texts/8",
            "labels": ["list_item"],
        },
        {
            "text": "",
            "headings": ["2. Datos"],
            "page_numbers": [3],
            "id": "#/pictures/0",
            "labels": ["picture"],
            "image_descriptions": ["A bar chart with five bars."],
            "image_description_details": [
                {"text": "A bar chart with five bars.", "model": "SmolVLM", "picture": "#/pictures/0"}
            ],
        },
        {
            "text": BIG_TABLE,
            "headings": ["2. Datos"],
            "page_numbers": [3, 4],
            "id": "#/tables/1",
            "labels": ["table"],
            "table_ordinal": 1,
        },
        {
            "text": "Cifras en euros.",
            "headings": ["2. Datos"],
            "page_numbers": [4],
            "id": "#/texts/9",
            "labels": ["text"],
        },
        {
            "text": "Seguiremos así.",
            "headings": ["3. Conclusiones"],
            "page_numbers": [5],
            "id": "#/texts/10",
            "labels": ["text"],
        },
    ]
    return {
        "source_path": "Informes/informe.pdf",
        "title": "informe",
        "sha256_hash": "a" * 64,
        "conversion": {
            "format_version": 2,
            "doc_organize": "2.17.0",
            "document_title": "Informe anual 2026",
            "pages": {"total": 6, "native_text": [1, 2, 3, 4, 5, 6], "ocr": [], "without_text": [], "unknown": []},
        },
        "chunks": chunks,
    }


def payload_xlsx_v2() -> dict[str, Any]:
    """Una hoja de cálculo con dos hojas: cada tabla con su hoja y su ordinal."""
    return {
        "source_path": "datos.xlsx",
        "title": "datos",
        "conversion": {"format_version": 2, "doc_organize": "2.17.0", "document_title": None, "pages": None},
        "chunks": [
            {
                "text": "| Mes | Importe |\n| - | - |\n| Enero | 100 |",
                "headings": [],
                "page_numbers": [1],
                "id": "#/tables/0",
                "labels": ["table"],
                "table_ordinal": 1,
                "sheet": "Ingresos",
            },
            {
                "text": "| Mes | Importe |\n| - | - |\n| Enero | 40 |",
                "headings": [],
                "page_numbers": [2],
                "id": "#/tables/1",
                "labels": ["table"],
                "table_ordinal": 2,
                "sheet": "Gastos",
            },
        ],
    }
