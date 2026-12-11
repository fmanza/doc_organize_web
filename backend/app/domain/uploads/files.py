"""Nombres y tipos de los ficheros subidos: todo lo que se comprueba sin el antivirus.

El tipo se decide por el **contenido** (los primeros bytes y, en los formatos de Office y OpenDocument, las entradas del
ZIP), y debe coincidir con la extensión. Solo se aceptan los formatos que convierte doc_organize, sin macros,
ejecutables ni comprimidos.
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Final

#: Carpeta, dentro de cada carpeta de origen, donde se publica lo subido (D1).
UPLOAD_DIR: Final = "_subidas"
#: Prefijo de los temporales de la publicación: su extensión (``.part``) no la escanea doc_organize.
PART_PREFIX: Final = ".~dow-"

_OOXML: Final = {
    "docx": "word/document.xml",
    "xlsx": "xl/workbook.xml",
    "pptx": "ppt/presentation.xml",
}
_ODF: Final = {
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "epub": "application/epub+zip",
}
_OLE: Final = frozenset({"doc", "xls", "ppt"})
_IMAGES: Final[dict[str, tuple[bytes, ...]]] = {
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "tiff": (b"II*\x00", b"MM\x00*"),
    "bmp": (b"BM",),
}
_TEXT: Final = frozenset({"txt", "csv", "html", "htm", "xhtml", "adoc", "asciidoc", "asc", "eml"})
#: Extensiones aceptadas: las de ``doc_organize.core.constants.SUPPORTED_EXTENSIONS`` (sin audio ni vídeo).
ALLOWED_EXTENSIONS: Final = frozenset({"pdf", *_OOXML, *_ODF, *_OLE, *_IMAGES, *_TEXT})

OLE_MAGIC: Final = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
#: Límites del ZIP de un documento de Office (bomba ZIP): tamaño descomprimido, proporción y número de entradas.
MAX_UNZIPPED_BYTES: Final = 1024**3
MAX_ZIP_RATIO: Final = 100
MAX_ZIP_ENTRIES: Final = 10_000
_TEXT_SNIFF_BYTES: Final = 64 * 1024
_WINDOWS_RESERVED: Final = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.IGNORECASE)
_FORBIDDEN_CHARS: Final = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
MAX_NAME_BYTES: Final = 200


class RejectedFile(Exception):
    """El fichero no se acepta; ``code`` es estable (lo traduce el cliente)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def extension(name: str) -> str:
    """Extensión en minúsculas, sin el punto (``""`` si no tiene)."""
    return name.rsplit(".", 1)[1].lower() if "." in name.strip(".") else ""


def safe_name(name: str) -> str:
    """Nombre de fichero seguro a partir del que manda el navegador.

    Solo el último componente (sin rutas), en NFC, sin caracteres de control ni reservados de Windows, sin puntos ni
    espacios al principio o al final y como mucho ``MAX_NAME_BYTES`` bytes, conservando la extensión.

    Raises:
        RejectedFile: ``invalid_name`` si no queda nada o ``unsupported_type`` si la extensión no se acepta.

    Example:
        >>> safe_name("..\\\\..\\\\etc/Informe: final?.PDF")
        'Informe_ final_.PDF'
        >>> safe_name("CON.txt")
        '_CON.txt'
    """
    base = re.split(r"[/\\\\]", name)[-1]
    base = unicodedata.normalize("NFC", base)
    base = _FORBIDDEN_CHARS.sub("_", base).strip(" .")
    if _WINDOWS_RESERVED.match(base):
        base = f"_{base}"
    ext = extension(base)
    if not base or not ext or base.lower() == f".{ext}":
        raise RejectedFile("invalid_name")
    if ext not in ALLOWED_EXTENSIONS:
        raise RejectedFile("unsupported_type")
    stem = base[: -(len(ext) + 1)]
    while len(f"{stem}.{ext}".encode()) > MAX_NAME_BYTES:
        stem = stem[:-1]
    if not stem.strip(" ."):
        raise RejectedFile("invalid_name")
    return f"{stem.rstrip(' .')}.{base[-len(ext) :]}"


def _check_zip(path: Path, expected: str) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ZIP_ENTRIES:
                raise RejectedFile("zip_bomb")
            unzipped = sum(entry.file_size for entry in entries)
            packed = max(path.stat().st_size, 1)
            if unzipped > MAX_UNZIPPED_BYTES or unzipped > packed * MAX_ZIP_RATIO:
                raise RejectedFile("zip_bomb")
            names = {entry.filename for entry in entries}
            if any(n.lower().endswith("vbaproject.bin") or "macrosheets/" in n.lower() for n in names):
                raise RejectedFile("macro")
            if expected in _OOXML:
                if _OOXML[expected] not in names:
                    raise RejectedFile("type_mismatch")
                types = archive.read("[Content_Types].xml") if "[Content_Types].xml" in names else b""
                if b"macroEnabled" in types:
                    raise RejectedFile("macro")
            else:
                mimetype = archive.read("mimetype").strip() if "mimetype" in names else b""
                if mimetype.decode("ascii", "replace") != _ODF[expected]:
                    raise RejectedFile("type_mismatch")
                if any(n.lower().startswith("basic/") for n in names):
                    raise RejectedFile("macro")
    except zipfile.BadZipFile, KeyError, OSError:
        raise RejectedFile("type_mismatch") from None


def _check_ole(head: bytes, path: Path) -> None:
    """Office antiguo (OLE2): todo proyecto VBA tiene un flujo ``_VBA_PROJECT`` (nombre en UTF-16 en el directorio del
    fichero). Las macros de PowerPoint antiguo van comprimidas en otro flujo: esas las detecta el antivirus."""
    if not head.startswith(OLE_MAGIC):
        raise RejectedFile("type_mismatch")
    data = path.read_bytes()
    if "_VBA_PROJECT".encode("utf-16-le") in data:
        raise RejectedFile("macro")


def _check_text(head: bytes) -> None:
    if b"\x00" in head[:_TEXT_SNIFF_BYTES] or head.startswith((b"MZ", b"\x7fELF", b"PK\x03\x04", OLE_MAGIC, b"%PDF")):
        raise RejectedFile("type_mismatch")


def check(path: Path, name: str) -> str:
    """Comprueba que el contenido de ``path`` es del tipo que dice la extensión de ``name``; devuelve el tipo.

    Raises:
        RejectedFile: ``unsupported_type``, ``type_mismatch``, ``macro``, ``zip_bomb`` o ``empty``.
    """
    ext = extension(name)
    if ext not in ALLOWED_EXTENSIONS:
        raise RejectedFile("unsupported_type")
    with path.open("rb") as handle:
        head = handle.read(_TEXT_SNIFF_BYTES)
    if not head:
        raise RejectedFile("empty")
    if head.startswith(b"MZ") or head.startswith(b"\x7fELF"):
        raise RejectedFile("type_mismatch")
    if ext == "pdf":
        if b"%PDF-" not in head[:1024]:
            raise RejectedFile("type_mismatch")
    elif ext in _OOXML or ext in _ODF:
        if not head.startswith(b"PK\x03\x04"):
            raise RejectedFile("type_mismatch")
        _check_zip(path, ext)
    elif ext in _OLE:
        _check_ole(head, path)
    elif ext in _IMAGES:
        if not head.startswith(_IMAGES[ext]):
            raise RejectedFile("type_mismatch")
    else:
        _check_text(head)
    return "jpeg" if ext == "jpg" else ext
