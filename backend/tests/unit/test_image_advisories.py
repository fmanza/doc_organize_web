"""Qué avisos de la imagen Docker bloquean el CI (``scripts/check_image_advisories.py``)."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from check_image_advisories import (  # noqa: E402
    Exemption,
    decide,
    load_advisories,
    load_exemptions,
    main,
)

TODAY = date(2027, 1, 15)
FFMPEG = Exemption("ffmpeg", "9.0.2", date(2027, 1, 15), "va dentro de otra librería")
EXEMPTIONS = Path(__file__).resolve().parents[3] / "docker" / "avisos-excepciones.toml"


def _match(
    severity: str, *, package: str = "openssl", version: str = "3.0", fixed: bool = True, exploited: bool = False
) -> dict[str, Any]:
    vulnerability: dict[str, Any] = {
        "id": f"CVE-{package}-{severity}",
        "severity": severity,
        "fix": {"versions": ["9.9"] if fixed else [], "state": "fixed" if fixed else "not-fixed"},
    }
    if exploited:
        vulnerability["knownExploited"] = [{"cve": "CVE-0000-0000"}]
    return {"vulnerability": vulnerability, "artifact": {"name": package, "version": version}}


@pytest.mark.parametrize(
    ("match", "blocks"),
    [
        (_match("Critical"), True),
        (_match("High"), True),
        (_match("High", fixed=False), False),
        (_match("Medium"), False),
        (_match("Low", fixed=False, exploited=True), True),
        (_match("High", package="ffmpeg", version="9.0.2"), False),
        (_match("High", package="ffmpeg", version="9.0.3"), True),  # la excepción es de una versión exacta
        (_match("High", package="ffmpeg", version="9.0.2", exploited=True), True),
    ],
)
def test_what_blocks(match: dict[str, Any], blocks: bool) -> None:
    decision = decide(load_advisories({"matches": [match, match]}), [FFMPEG], TODAY)
    assert len(decision.blocking) == (1 if blocks else 0)  # repetido en el informe, una vez


def test_expired_exemption_blocks_again() -> None:
    advisories = load_advisories({"matches": [_match("High", package="ffmpeg", version="9.0.2")]})
    assert len(decide(advisories, [FFMPEG], TODAY).exempted) == 1  # el último día todavía vale
    decision = decide(advisories, [FFMPEG], date(2027, 1, 16))
    assert (len(decision.blocking), decision.expired) == (1, [FFMPEG])


@pytest.mark.parametrize(
    "text",
    [
        '[[excepcion]]\npaquete = "x"\nversion = "1"\nrevisar = 2027-01-01',
        '[[excepcion]]\npaquete = "x"\nversion = "1"\nrevisar = "pronto"\nmotivo = "y"',
        '[[excepcion]]\npaquete = "x"\nversion = " "\nrevisar = 2027-01-01\nmotivo = "y"',
        "[[excepcion",
    ],
)
def test_incomplete_exemption_is_rejected(text: str) -> None:
    with pytest.raises(ValueError):
        load_exemptions(text)


def test_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    report, exemptions = tmp_path / "avisos.json", tmp_path / "excepciones.toml"
    exemptions.write_text("", encoding="utf-8")
    assert main([str(report), str(exemptions)]) == 2  # sin informe no se da por limpia
    report.write_text("{}", encoding="utf-8")
    assert main([str(report), str(exemptions)]) == 2
    report.write_text(json.dumps({"matches": [_match("Medium")]}), encoding="utf-8")
    assert main([str(report), str(exemptions)]) == 0
    report.write_text(json.dumps({"matches": [_match("High")]}), encoding="utf-8")
    assert main([str(report), str(exemptions)]) == 1
    assert "CVE-openssl-High (High) en openssl 3.0: corregido en 9.9" in capsys.readouterr().out


@pytest.mark.skipif(not EXEMPTIONS.exists(), reason="solo está backend/ (imagen backend-dev)")
def test_repository_exemptions_are_valid() -> None:
    assert load_exemptions(EXEMPTIONS.read_text(encoding="utf-8"))
