"""Dónde vive el estado de doc_organize de cada carpeta de origen (Fase 4) y dónde quedan sus salidas.

Cada carpeta de origen es un ámbito propio: caché e historiales en ``/data/projects/<id>/folders/<clave>/`` y
conversiones en ``<salidas>/Conversión/<carpeta>/`` (G18). Lo usan el worker (escaneo, exportaciones, índice) y la API
(listado de documentos, visor).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Final

FOLDERS_STATE_DIR: Final = "folders"
#: ``ProjectLayout.conversion_dir`` de doc_organize (``CONVERSION_FOLDER_NAME``); lo comprueba un test de contrato.
CONVERSION_DIR: Final = "Conversión"
#: ``ProjectLayout.cache_db`` relativo a su ``state_root``; lo comprueba un test de contrato.
CACHE_DB: Final = "cache.db"
#: Con qué nombre se escribieron las salidas de la carpeta (3.19.0), junto a su caché: vive y se borra con ella.
OUTPUT_NAMING: Final = "output_naming.json"


def folder_state(project_state: Path, subpath: str) -> Path:
    """Carpeta de estado de una carpeta de origen: clave estable derivada de su ruta relativa (sin caracteres raros)."""
    return project_state / FOLDERS_STATE_DIR / hashlib.sha256(subpath.encode("utf-8")).hexdigest()[:16]


def folder_cache(project_state: Path, subpath: str) -> Path:
    """``cache.db`` de doc_organize de una carpeta de origen."""
    return folder_state(project_state, subpath) / CACHE_DB


def read_output_naming(folder_state_dir: Path) -> bool | None:
    """Si las salidas que hay en disco de esta carpeta conservan la extensión (``acta.pdf.md``), o ``None`` si no consta
    (carpeta sin escanear o escaneada antes de la 3.19.0)."""
    try:
        data = json.loads((folder_state_dir / OUTPUT_NAMING).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    value = data.get("extension_in_output") if isinstance(data, dict) else None
    return value if isinstance(value, bool) else None


def write_output_naming(folder_state_dir: Path, extension_in_output: bool) -> None:
    """Anota con qué nombre se escriben las salidas de la carpeta (escritura atómica)."""
    folder_state_dir.mkdir(parents=True, exist_ok=True)
    temporary = folder_state_dir / f"{OUTPUT_NAMING}.tmp"
    temporary.write_text(json.dumps({"extension_in_output": extension_in_output}), encoding="utf-8")
    os.replace(temporary, folder_state_dir / OUTPUT_NAMING)


def extension_in_output(project_state: Path, subpath: str) -> bool:
    """Si las salidas de una carpeta de origen conservan la extensión del original.

    No es el ajuste del proyecto (``Project.extension_in_output``), que solo se aplica al convertir de cero: mientras no
    se fuerce la reconversión, las salidas siguen en disco con el nombre anterior y sus rutas se calculan con él.
    """
    return read_output_naming(folder_state(project_state, subpath)) is True
