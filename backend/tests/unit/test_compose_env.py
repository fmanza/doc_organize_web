"""``docker-compose.yml`` solo pasa a los contenedores las variables que lista: las de la 3.16 deben estar (3.16.1).

También los límites y el endurecido que debe tener cada servicio."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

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


def _services() -> dict[str, dict[str, Any]]:
    services: dict[str, dict[str, Any]] = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]
    return services


def test_every_service_is_hardened_and_limited() -> None:
    for name, service in _services().items():
        assert service["cap_drop"] == ["ALL"] and "cap_add" not in service, name
        assert service["security_opt"] == ["no-new-privileges:true"], name
        assert service["pids_limit"], name
        if service["restart"] != "no":  # los de una sola vez (models-init) no llevan límite de memoria
            assert service["mem_limit"], name


def test_web_trusts_only_the_docker_gateway_by_default() -> None:
    # Vacío: entrypoint.sh pone la puerta de enlace. Con «*» valdría la IP que inventara el cliente.
    assert _services()["web"]["environment"]["FORWARDED_ALLOW_IPS"] == "${DOW_FORWARDED_ALLOW_IPS:-}"
    entrypoint = (COMPOSE.parent / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    assert "FORWARDED_ALLOW_IPS=127.0.0.1,::1\n" in entrypoint
