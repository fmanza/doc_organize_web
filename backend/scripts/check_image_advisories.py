"""Decide si los avisos conocidos de la imagen Docker bloquean el CI (job ``image``, informe JSON de Grype).

Bloquean los altos y críticos con corrección publicada, salvo las excepciones de ``docker/avisos-excepciones.toml``, y
cualquiera que conste como explotado activamente, también si está exceptuado. El resto solo informa.

Solo usa la biblioteca estándar: el CI lo ejecuta con el Python del runner (3.12), sin instalar el backend::

    python3 backend/scripts/check_image_advisories.py avisos-imagen.json docker/avisos-excepciones.toml

Sale con 1 si algún aviso bloquea y con 2 si no se puede decidir (falta el informe, o él o las excepciones no son
válidos): un análisis que no se hizo no cuenta como limpio.
"""

from __future__ import annotations

import json
import sys
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

BLOCKING_SEVERITIES = ("Critical", "High")


@dataclass(frozen=True)
class Exemption:
    """Paquete y versión exacta cuyos avisos no bloquean hasta ``review`` incluido."""

    package: str
    version: str
    review: date
    reason: str


@dataclass(frozen=True, order=True)
class Advisory:
    """Un aviso en un paquete de la imagen."""

    package: str
    version: str
    id: str
    severity: str
    fixed_in: str
    exploited: bool

    def __str__(self) -> str:
        fix = f"corregido en {self.fixed_in}" if self.fixed_in else "sin corrección"
        return f"{self.id} ({self.severity}) en {self.package} {self.version}: {fix}" + (
            ", explotado activamente" if self.exploited else ""
        )


@dataclass(frozen=True)
class Decision:
    """Avisos que bloquean, los exceptuados y las excepciones caducadas."""

    blocking: list[Advisory]
    exempted: list[Advisory]
    expired: list[Exemption]


def load_exemptions(text: str) -> list[Exemption]:
    """Lee las excepciones.

    Raises:
        ValueError: TOML no válido, falta un campo, está vacío o ``revisar`` no es una fecha.
    """
    exemptions = []
    for entry in tomllib.loads(text).get("excepcion", []):
        values = [entry.get(key) for key in ("paquete", "version", "motivo")]
        review = entry.get("revisar")
        if not all(isinstance(value, str) and value.strip() for value in values) or type(review) is not date:
            raise ValueError(f"excepción incompleta: {entry}")
        exemptions.append(Exemption(package=values[0], version=values[1], review=review, reason=values[2]))
    return exemptions


def load_advisories(report: dict[str, Any]) -> list[Advisory]:
    """Los avisos de un informe de Grype, sin repetir.

    Raises:
        ValueError: El informe no tiene la forma esperada.
    """
    try:
        return sorted(
            {
                Advisory(
                    package=match["artifact"]["name"],
                    version=match["artifact"]["version"],
                    id=match["vulnerability"]["id"],
                    severity=match["vulnerability"]["severity"],
                    fixed_in=", ".join(match["vulnerability"]["fix"]["versions"])
                    if match["vulnerability"]["fix"]["state"] == "fixed"
                    else "",
                    exploited=bool(match["vulnerability"].get("knownExploited")),
                )
                for match in report["matches"]
            }
        )
    except KeyError as exc:
        raise ValueError(f"falta {exc} en el informe") from None


def decide(advisories: Sequence[Advisory], exemptions: Sequence[Exemption], today: date) -> Decision:
    """Separa los avisos que bloquean de los exceptuados."""
    valid = {(item.package, item.version) for item in exemptions if item.review >= today}
    blocking: list[Advisory] = []
    exempted: list[Advisory] = []
    for advisory in advisories:
        fixable = advisory.severity in BLOCKING_SEVERITIES and bool(advisory.fixed_in)
        if advisory.exploited:
            blocking.append(advisory)
        elif fixable:
            is_exempt = (advisory.package, advisory.version) in valid
            (exempted if is_exempt else blocking).append(advisory)
    return Decision(blocking, exempted, [item for item in exemptions if item.review < today])


def main(argv: Sequence[str]) -> int:
    """Punto de entrada: informe y excepciones como argumentos."""
    if len(argv) != 2:
        print("Uso: check_image_advisories.py <informe de Grype> <excepciones>", file=sys.stderr)
        return 2
    try:
        report = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
        exemptions = load_exemptions(Path(argv[1]).read_text(encoding="utf-8"))
        advisories = load_advisories(report)
    except (OSError, ValueError, TypeError) as exc:
        print(f"No se pueden decidir los avisos de la imagen: {exc}", file=sys.stderr)
        return 2
    decision = decide(advisories, exemptions, datetime.now(UTC).date())
    for item in decision.expired:
        print(f"Excepción caducada el {item.review}: {item.package} {item.version}. Revísala.")
    print(f"{len(advisories)} avisos, {len(decision.exempted)} exceptuados, {len(decision.blocking)} bloquean.")
    for advisory in decision.blocking:
        print(f"- {advisory}")
    return 1 if decision.blocking else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
