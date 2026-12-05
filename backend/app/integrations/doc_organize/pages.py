"""Páginas de un PDF original, para la cobertura del índice de pasajes (fase 12, §8.1; G67).

Delega en ``doc_organize.count_pages`` (2.17.0), que abre el PDF con pypdfium2 bajo el cerrojo de PDFium de la
librería, el mismo que usa Docling: PDFium no es seguro entre hilos y el worker puede estar convirtiendo a la vez.
"""

from __future__ import annotations

from pathlib import Path


def count_pdf_pages(path: Path) -> int | None:
    """Número de páginas de ``path``, o ``None`` si no se puede abrir (cifrado, dañado, inaccesible o un enlace)."""
    from doc_organize import count_pages

    result: int | None = count_pages(path)
    return result
