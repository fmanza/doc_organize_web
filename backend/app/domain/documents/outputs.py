"""Ruta de las salidas de un documento convertido.

La regla (ruta relativa a la carpeta escaneada bajo ``Conversión/<carpeta>/``, ``rstrip(" .")`` de cada segmento,
``<stem>.md``/``<stem>.json`` e imágenes en ``img/<stem>/``) es la de doc_organize: desde 0.12.0
``resolve_output_paths`` y ``resolve_images_dir`` viven en ``doc_organize.projects.layout``, sin Docling (G20), y la API
las usa a través de la capa anticorrupción.

Desde la 3.19.0 la salida puede conservar la extensión (``<nombre>.pdf.md``). Lo decide cada carpeta de origen, según cómo se
escribieron las que hay en disco: por eso las rutas se piden a ``ProjectOutputs``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.domain.scan.state import extension_in_output
from app.integrations.doc_organize import cache as library_cache


@dataclass(frozen=True)
class OutputPaths:
    """Salidas de un documento, relativas a la carpeta ``Conversión/`` del proyecto (con ``/``).

    Attributes:
        markdown: ``<carpeta>/<ruta>/<stem>.md``.
        json: ``<carpeta>/<ruta>/<stem>.json``.
        images: ``<carpeta>/<ruta>/img/<stem>`` (puede no existir).
    """

    markdown: str
    json: str
    images: str


def output_paths(folder: str, relative: str, *, include_extension: bool) -> OutputPaths:
    """Salidas del documento ``relative`` (ruta dentro de la carpeta de origen ``folder``; ``""`` = la raíz).

    Example:
        >>> output_paths("2024", "facturas/enero .pdf", include_extension=False).markdown
        '2024/facturas/enero.md'
        >>> output_paths("2024", "facturas/enero.pdf", include_extension=True).markdown
        '2024/facturas/enero.pdf.md'
    """
    markdown, json_path, images = library_cache.output_paths(folder, relative, include_extension=include_extension)
    return OutputPaths(markdown=markdown, json=json_path, images=images)


class ProjectOutputs:
    """Salidas de los documentos de un proyecto, con el nombre que tienen en disco las de cada carpeta de origen.

    Lee el estado de cada carpeta una vez: se crea por petición o por job, no se guarda.
    """

    def __init__(self, project_state: Path) -> None:
        self._state = project_state
        self._extension: dict[str, bool] = {}

    def paths(self, folder: str, relative: str) -> OutputPaths:
        """Salidas del documento ``relative`` de la carpeta de origen ``folder``."""
        if folder not in self._extension:
            self._extension[folder] = extension_in_output(self._state, folder)
        return output_paths(folder, relative, include_extension=self._extension[folder])
