"""Tipos y nombres de los ficheros subidos (web 3.17), sin antivirus."""

from __future__ import annotations

import io
import tracemalloc
import zipfile
from pathlib import Path

import pytest

from app.domain.uploads import files
from app.domain.uploads.files import OLE_MAGIC, RejectedFile, check, safe_name


def _write(tmp_path: Path, name: str, data: bytes) -> Path:
    path = tmp_path / "f"
    path.write_bytes(data)
    return path


def _zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("name", "data", "expected"),
    [
        ("a.pdf", b"%PDF-1.4\n", "pdf"),
        ("a.png", b"\x89PNG\r\n\x1a\n...", "png"),
        ("a.jpg", b"\xff\xd8\xff\xe0", "jpeg"),
        ("a.csv", b"fecha;importe\n1;2\n", "csv"),
        ("a.odt", _zip({"mimetype": b"application/vnd.oasis.opendocument.text", "content.xml": b"<x/>"}), "odt"),
        ("a.doc", OLE_MAGIC + b"\0" * 600, "doc"),
    ],
)
def test_accepted(tmp_path: Path, name: str, data: bytes, expected: str) -> None:
    assert check(_write(tmp_path, name, data), name) == expected


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("a.pdf", b"PK\x03\x04", "type_mismatch"),
        ("a.png", b"%PDF-1.4", "type_mismatch"),
        ("a.txt", b"MZ\x90\x00", "type_mismatch"),  # ejecutable renombrado
        ("a.txt", b"texto\0binario", "type_mismatch"),
        ("a.xlsx", _zip({"word/document.xml": b"<w/>"}), "type_mismatch"),  # docx renombrado
        ("a.xlsx", _zip({"xl/workbook.xml": b"<x/>", "xl/vbaProject.bin": b"vba"}), "macro"),
        ("a.odt", _zip({"mimetype": b"application/vnd.oasis.opendocument.text", "Basic/m.xml": b"<x/>"}), "macro"),
        ("a.xls", OLE_MAGIC + "_VBA_PROJECT".encode("utf-16-le"), "macro"),
        ("a.doc", b"%PDF-1.4", "type_mismatch"),
        ("a.pdf", b"", "empty"),
        ("a.zip", b"PK\x03\x04", "unsupported_type"),
    ],
)
def test_rejected(tmp_path: Path, name: str, data: bytes, code: str) -> None:
    with pytest.raises(RejectedFile) as raised:
        check(_write(tmp_path, name, data), name)
    assert raised.value.code == code


def test_legacy_office_text_mentioning_macros_is_not_a_macro(tmp_path: Path) -> None:
    text = "Guía de macros y VBA".encode("utf-16-le")
    assert check(_write(tmp_path, "a.doc", OLE_MAGIC + text), "a.doc") == "doc"


@pytest.mark.parametrize(
    ("raw", "safe"),
    [
        ("informe.pdf", "informe.pdf"),
        ("C:\\Users\\x\\informe final.PDF", "informe final.PDF"),
        ("../../etc/passwd.txt", "passwd.txt"),
        ("a\x00b\x1f.txt", "a_b_.txt"),
        ("NUL.txt", "_NUL.txt"),
        ("  acta.pdf. ", "acta.pdf"),
        ("e\u0301.pdf", "\u00e9.pdf"),  # NFC
        ("x" * 300 + ".pdf", "x" * 196 + ".pdf"),
    ],
)
def test_safe_name(raw: str, safe: str) -> None:
    assert safe_name(raw) == safe


@pytest.mark.parametrize(
    ("raw", "code"), [("", "invalid_name"), (".pdf", "invalid_name"), ("a.exe", "unsupported_type")]
)
def test_unsafe_name(raw: str, code: str) -> None:
    with pytest.raises(RejectedFile) as raised:
        safe_name(raw)
    assert raised.value.code == code


@pytest.mark.parametrize("before_cut", [0, 1, 11, 23, 24])
def test_macro_mark_across_two_chunks_is_found(tmp_path: Path, before_cut: int) -> None:
    mark = "_VBA_PROJECT".encode("utf-16-le")
    padding = files._SEARCH_CHUNK_BYTES - len(OLE_MAGIC) - before_cut
    path = _write(tmp_path, "a.doc", OLE_MAGIC + b"\0" * padding + mark + b"\0" * 100)

    with pytest.raises(RejectedFile) as info:
        check(path, "a.doc")
    assert info.value.code == "macro"


def test_big_ole_file_is_not_loaded_into_memory(tmp_path: Path) -> None:
    path = tmp_path / "a.doc"
    with path.open("wb") as handle:
        handle.write(OLE_MAGIC)
        handle.truncate(100 * 1024**2)

    tracemalloc.start()
    try:
        assert check(path, "a.doc") == "doc"
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 8 * 1024**2
