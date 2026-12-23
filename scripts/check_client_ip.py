"""Comprueba, contra la aplicación levantada, que detrás de un proxy se ve la IP real de cada cliente.

Inicia sesión con la cabecera ``X-Forwarded-For`` que deja un proxy que **añade** la IP real a lo que mandó el cliente y
lee la IP del inicio de sesión en la auditoría: debe ser la que añadió el proxy. Se ejecuta en el host que publica el
puerto, igual que el proxy. Solo usa direcciones de documentación (RFC 5737) y la biblioteca estándar.

Uso (lo ejecuta el job ``image`` del CI)::

    DOW_E2E_ADMIN_USER=… DOW_E2E_ADMIN_PASSWORD=… python3 scripts/check_client_ip.py http://127.0.0.1:8080
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from typing import Any

SENT_BY_CLIENT = "198.51.100.66"
ADDED_BY_PROXY = "203.0.113.7"


def _call(base: str, path: str, cookies: dict[str, str], body: dict[str, str] | None = None) -> Any:
    """Petición JSON con las cookies a mano: las de la aplicación son ``Secure`` y aquí no hay TLS delante."""
    headers = {
        "X-Forwarded-For": f"{SENT_BY_CLIENT}, {ADDED_BY_PROXY}",
        "X-Forwarded-Proto": "https",
        "Cookie": "; ".join(f"{name}={value}" for name, value in cookies.items()),
    }
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers |= {"Content-Type": "application/json", "X-CSRF-Token": next(iter(cookies.values()))}
    request = urllib.request.Request(base + path, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=15) as response:
        for header in response.headers.get_all("Set-Cookie") or []:
            name, _, value = header.split(";", 1)[0].partition("=")
            cookies[name] = value
        return json.load(response)


def main() -> int:
    base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8080"
    user = os.environ["DOW_E2E_ADMIN_USER"]
    cookies: dict[str, str] = {}
    _call(base, "/api/v1/auth/csrf", cookies)
    _call(base, "/api/v1/auth/login", cookies, {"username": user, "password": os.environ["DOW_E2E_ADMIN_PASSWORD"]})
    page = _call(base, f"/api/v1/audit?action=auth.login&actor={user}&limit=1", cookies)
    seen = page["items"][0]["ip"]
    print(f"IP en la auditoría: {seen} (esperada: {ADDED_BY_PROXY})")
    return 0 if seen == ADDED_BY_PROXY else 1


if __name__ == "__main__":
    sys.exit(main())
