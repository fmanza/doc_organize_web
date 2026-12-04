"""Corpus sintético del chat documental (fase 11; §17 del prompt): salidas con la forma de ``Conversión/``.

Reproduce las formas medidas en el §2.5 sin contenido real: tabla con la cabecera en la primera columna (en tripletas
en el JSON y completa en el Markdown), hoja de cálculo de varias hojas con una tabla enorme, presentación, DOCX sin
páginas, imagen con descripción automática (dentro de ``text`` y en ``image_descriptions``), texto repetido en cada
página, índice con puntos guía, nombre en NFD, JSON antiguo con ``source_path`` absoluto y un Markdown sin JSON.
Los servidores y códigos son ficticios.
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from typing import Any

from app.domain.search.evaluation import EvalQuery, QuerySet

FOLDER = "corpus"
WATERMARK = "Copia controlada. Prohibida su distribución fuera de la organización ficticia."
DESCRIPTION = "A bar chart showing quarterly sales growth for the fictional company."
NFD_NAME = unicodedata.normalize("NFD", "Política de contraseñas")


def _chunk(
    text: str, headings: list[str] | None = None, pages: list[int] | None = None, **extra: Any
) -> dict[str, Any]:
    return {"text": text, "headings": headings or [], "page_numbers": pages or [], **extra}


def _write(root: Path, stem: str, source: str, markdown: str, chunks: list[dict[str, Any]] | None) -> str:
    md = root / FOLDER / f"{stem}.md"
    md.parent.mkdir(parents=True, exist_ok=True)
    md.write_text(markdown, encoding="utf-8")
    if chunks is not None:
        payload = {
            "source_path": source,
            "title": stem,
            "size_bytes": 1000,
            "sha256_hash": "0" * 64,
            "modified_time": "2026-01-01T00:00:00",
            "ocr_required": False,
            "chunks": chunks,
        }
        md.with_suffix(".json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return f"{FOLDER}/{stem}.md"


def write_corpus(conversion_root: Path) -> QuerySet:
    """Escribe el corpus en ``conversion_root/corpus/`` y devuelve su conjunto de consultas etiquetado."""
    out: dict[str, str] = {}

    table_md = (
        "## Presupuesto de mantenimiento\n\n"
        "| Concepto | Enero | Febrero |\n|---|---|---|\n"
        "| Licencias | 1.234,56 € | 2.345,89 € |\n| Soporte | -45,67 € | 78,90 € |\n"
    )
    out["table"] = _write(
        conversion_root,
        "presupuesto",
        "presupuesto.pdf",
        table_md,
        [
            _chunk(
                "El presupuesto de mantenimiento recoge licencias y soporte.", ["Presupuesto de mantenimiento"], [1]
            ),
            _chunk(
                "Licencias, Enero = 1.234,56 €. Licencias, Febrero = 2.345,89 €. "
                "Soporte, Enero = -45,67 €. Soporte, Febrero = 78,90 €.",
                ["Presupuesto de mantenimiento"],
                [1],
            ),
        ],
    )

    rows = "\n".join(f"| Activo {i:04d} | Servidor ficticio {i} | Ubicación {i % 7} |" for i in range(300))
    sheet_two = "| Activo | Responsable |\n|---|---|\n| Activo 9999 | Equipo de inventario |"
    out["xlsx"] = _write(
        conversion_root,
        "inventario",
        "inventario.xlsx",
        f"| Activo | Descripción | Sala |\n|---|---|---|\n{rows}\n\n{sheet_two}\n",
        [
            _chunk(
                " ".join(f"Activo {i:04d}, Descripción = Servidor ficticio {i}." for i in range(300)),
                pages=[1],
            ),
            _chunk("Activo 9999, Responsable = Equipo de inventario.", pages=[2]),
        ],
    )

    out["pptx"] = _write(
        conversion_root,
        "formacion",
        "formacion.pptx",
        "## Formación en seguridad\n\nObjetivos del curso.\n\n## Phishing\n\nNo abras adjuntos inesperados.\n",
        [
            _chunk("Objetivos del curso.", ["Formación en seguridad"], [1]),
            _chunk("No abras adjuntos inesperados.", ["Phishing"], [2]),
        ],
    )

    out["docx"] = _write(
        conversion_root,
        "procedimiento",
        "procedimiento.docx",
        "## PR-SEG-004 Control de accesos\n\nAlta.\n\nBaja.\n\nLa revisión de accesos es trimestral.\n",
        [
            _chunk("Alta.", ["PR-SEG-004 Control de accesos"]),
            _chunk("Baja.", ["PR-SEG-004 Control de accesos"]),
            _chunk("La revisión de accesos es trimestral.", ["PR-SEG-004 Control de accesos"]),
        ],
    )

    out["generated"] = _write(
        conversion_root,
        "ventas",
        "ventas.pdf",
        f"## Ventas\n\nResumen comercial.\n\n![Image](img/ventas/image_000000.png)\n\n{DESCRIPTION}\n\n"
        "<!-- image -->\n\n<!-- formula -->\n",
        [
            _chunk("Resumen comercial.", ["Ventas"], [1]),
            _chunk(DESCRIPTION, ["Ventas"], [1], image_descriptions=[DESCRIPTION]),
        ],
    )

    pages = [f"## Página {p}\n\n{WATERMARK}\n\nContenido propio de la página {p}.\n" for p in range(1, 7)]
    out["repeated"] = _write(
        conversion_root,
        "norma",
        "norma.pdf",
        "\n".join(pages),
        [
            chunk
            for p in range(1, 7)
            for chunk in (
                _chunk(WATERMARK, [f"Página {p}"], [p]),
                _chunk(f"Contenido propio de la página {p}.", [f"Página {p}"], [p]),
            )
        ],
    )

    toc = "\n".join(f"{i}. Capítulo {i} ........................ {i * 3}" for i in range(1, 6))
    out["index"] = _write(
        conversion_root,
        "manual",
        "manual.pdf",
        f"## Índice\n\n{toc}\n\n## Capítulo 1\n\nIntroducción al manual.\n",
        [_chunk(toc, ["Índice"], [1]), _chunk("Introducción al manual.", ["Capítulo 1"], [2])],
    )

    out["nfd"] = _write(
        conversion_root,
        NFD_NAME,
        f"{NFD_NAME}.pdf",
        "## Contraseñas\n\nLa longitud mínima es de doce caracteres.\n",
        [_chunk("La longitud mínima es de doce caracteres.", ["Contraseñas"], [1])],
    )

    out["legacy"] = _write(
        conversion_root,
        "antiguo",
        "/srv/nas.example.internal/antiguo.pdf",
        "## Antiguo\n\nDocumento convertido con una versión anterior.\n",
        [_chunk("Documento convertido con una versión anterior.", ["Antiguo"], [1])],
    )

    out["no_json"] = _write(conversion_root, "huerfano", "", "## Huérfano\n\nMarkdown sin JSON.\n", None)

    queries = [
        EvalQuery(id="q-table", question="soporte febrero", expected_sources=[out["table"]], tags=["table"]),
        EvalQuery(id="q-xlsx", question="Activo 9999 responsable", expected_sources=[out["xlsx"]], tags=["xlsx"]),
        EvalQuery(id="q-pptx", question="adjuntos inesperados", expected_sources=[out["pptx"]], tags=["pptx"]),
        EvalQuery(id="q-docx", question="revisión de accesos", expected_sources=[out["docx"]], tags=["docx"]),
        EvalQuery(id="q-code", question="PR-SEG-004", expected_sources=[out["docx"]], tags=["code"]),
        EvalQuery(
            id="q-generated",
            question="quarterly sales growth",
            expected_sources=[out["generated"]],
            language="en",
            tags=["generated"],
        ),
        EvalQuery(id="q-repeated", question="página 4", expected_sources=[out["repeated"]], tags=["repeated"]),
        EvalQuery(id="q-nfd", question="longitud mínima", expected_sources=[out["nfd"]], tags=["nfd"]),
        EvalQuery(id="q-legacy", question="versión anterior", expected_sources=[out["legacy"]], tags=["legacy"]),
        EvalQuery(
            id="q-none",
            question="teletrabajo internacional",
            answerable=False,
            split="held_out",
            tags=["unanswerable"],
        ),
    ]
    return QuerySet(queries=queries)
