"""Páginas de un PDF original, para la cobertura del índice de pasajes (fase 12, §8.1; G67).

Se abre con pypdfium2, la misma biblioteca que usa Docling dentro de doc_organize, y bajo el cerrojo de Docling
(``docling.utils.locks.pypdfium2_lock``): PDFium no es seguro entre hilos y el worker puede estar convirtiendo a la
vez. doc_organize tiene su propio cerrojo, pero es privado (G67). Este módulo está en la capa anticorrupción porque
importa una dependencia de doc_organize.
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def count_pdf_pages(path: Path) -> int | None:
    """Número de páginas de ``path``, o ``None`` si no se puede abrir (cifrado, dañado, inaccesible o un enlace)."""
    import pypdfium2
    from docling.utils.locks import pypdfium2_lock

    try:
        if path.is_symlink() or not path.is_file():
            return None
        with pypdfium2_lock:
            document = pypdfium2.PdfDocument(path)
            try:
                return len(document)
            finally:
                document.close()
    except (OSError, pypdfium2.PdfiumError) as exc:
        logger.info("No se pudieron contar las páginas de un PDF", extra={"exc_type": type(exc).__name__})
        return None
