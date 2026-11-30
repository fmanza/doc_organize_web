"""``/docs/…``: sitio de documentación (Zensical) incluido en la imagen, público y fuera de ``/api`` y de OpenAPI.

Es contenido propio y fijo (sale de ``docs/`` del repositorio en el build), no de los usuarios: se sirve en el origen de
la app con su propia CSP, que admite solo los scripts inline del tema por su hash ``sha256`` (calculados al arrancar).
"""

from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path
from typing import Final

from fastapi import APIRouter
from fastapi.responses import FileResponse, RedirectResponse, Response

from app.core.errors import problem

#: Scripts inline ejecutables (sin ``src`` y que no son bloques JSON de datos, que el navegador no ejecuta).
_INLINE_SCRIPT: Final = re.compile(
    r"<script(?![^>]*\bsrc=)(?![^>]*\btype=\"application/json\")[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE
)


def inline_script_hashes(root: Path) -> list[str]:
    """Hashes CSP (``'sha256-…'``) de los scripts inline de todas las páginas del sitio, sin repetir y ordenados."""
    hashes: set[str] = set()
    for page in root.rglob("*.html"):
        for body in _INLINE_SCRIPT.findall(page.read_text(encoding="utf-8", errors="replace")):
            digest = base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode("ascii")
            hashes.add(f"'sha256-{digest}'")
    return sorted(hashes)


def docs_csp(hashes: list[str]) -> str:
    """CSP del sitio: la de la SPA con los scripts inline del tema permitidos por hash."""
    scripts = " ".join(["'self'", *hashes])
    return (
        f"default-src 'self'; script-src {scripts}; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "font-src 'self' data:; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; "
        "form-action 'none'; frame-ancestors 'none'"
    )


def build_router(docs_dir: Path) -> APIRouter | None:
    """Router de ``/docs`` si ``docs_dir`` tiene el sitio construido (``index.html``); si no, ``None``."""
    if not (docs_dir / "index.html").is_file():
        return None
    root = docs_dir.resolve()
    headers = {"Content-Security-Policy": docs_csp(inline_script_hashes(root))}
    not_found = root / "404.html"
    router = APIRouter(prefix="/docs", include_in_schema=False)

    @router.get("", response_model=None)
    def docs_root() -> Response:
        """Sin barra final las rutas relativas del sitio no funcionarían: redirige a ``/docs/``."""
        return RedirectResponse("/docs/", status_code=308, headers=headers)

    @router.get("/{path:path}", response_model=None)
    def docs_file(path: str) -> Response:
        """Fichero del sitio; una carpeta sirve su ``index.html`` y lo que no existe, el ``404.html`` del sitio."""
        candidate = (root / path).resolve()
        if candidate.is_relative_to(root):
            if candidate.is_dir():
                candidate = candidate / "index.html"
            if candidate.is_file():
                return FileResponse(candidate, headers=headers)
        if not_found.is_file():
            return FileResponse(not_found, status_code=404, headers=headers)
        response = problem(404, "Not Found")
        response.headers.update(headers)
        return response

    return router
