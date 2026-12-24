"""Exclusión efectiva aplicada a las salidas (``OutputExclusion``): la usan la búsqueda, los documentos y el chat."""

from __future__ import annotations

import unicodedata

import pytest

from app.domain.projects.exclusions import EffectiveExclusion, OutputExclusion


@pytest.mark.parametrize(
    ("output", "source", "excluded"),
    [
        ("2024/privado/a.md", "privado/a.pdf", True),
        ("2024/privadox/a.md", "privadox/a.pdf", False),
        ("2024/a.md", "a.tmp", True),  # patrón con extensión: necesita el origen del JSON
        ("2024/a.md", None, False),  # sin JSON no se sabe la extensión (modo degradado)
        ("2024/privado/a.md", None, True),  # el prefijo de carpeta sí funciona sin JSON
        ("2024/@eaDir/a.md", "@eaDir/a.jpg", True),
        ("2024/x/~$borrador.md", "x/~$borrador.docx", True),
        ("2025/privado/a.md", "privado/a.pdf", False),  # otra carpeta de origen
        ("otra/a.md", "a.tmp", False),  # fuera de las carpetas: lo filtra la carpeta
        (unicodedata.normalize("NFD", "2024/Ñandú/a.md"), None, True),  # NFD frente a NFC
    ],
)
def test_output_exclusion(output: str, source: str | None, excluded: bool) -> None:
    exclusion = EffectiveExclusion(paths=["2024/privado", "2024/Ñandú"], patterns=["*.tmp", "@eaDir", "~$*"])

    assert OutputExclusion(["2024", "2025"], exclusion)(output, source) is excluded


def test_output_exclusion_with_the_root_folder() -> None:
    exclusion = EffectiveExclusion(paths=["privado"], patterns=[])
    check = OutputExclusion([""], exclusion)

    assert check("privado/a.md", "privado/a.pdf") is True
    assert check("publico/a.md", "publico/a.pdf") is False
    assert OutputExclusion([""], EffectiveExclusion()).empty
