"""``docker-compose.yml`` solo pasa a los contenedores las variables que lista: las de la 3.16 deben estar (3.16.1)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

COMPOSE = Path(__file__).resolve().parents[3] / "docker-compose.yml"


def _block(text: str, anchor: str) -> str:
    """Texto del bloque YAML que empieza en ``anchor`` hasta la siguiente clave de primer nivel."""
    start = text.index(anchor)
    following = re.search(r"\n\S", text[start + len(anchor) :])
    return text[start : start + len(anchor) + (following.start() if following else len(text))]


@pytest.mark.parametrize("variable", ["DOW_SCHEDULE_TIMEZONE", "DOW_NOTIFICATION_RETENTION_DAYS"])
@pytest.mark.parametrize("anchor", ["x-app: &app", "x-worker-env: &worker-env"])
def test_compose_passes_the_variable(anchor: str, variable: str) -> None:
    block = _block(COMPOSE.read_text(encoding="utf-8"), anchor)

    assert f"{variable}: ${{{variable}:-" in block
