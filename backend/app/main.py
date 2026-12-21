"""Fábrica de la aplicación FastAPI: monta ``/api`` y sirve el build del frontend con *fallback* de SPA."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app import __version__
from app.api import docs, health, metrics, site
from app.api.v1 import router as v1_router
from app.api.v1.uploads import UPLOAD_MAX_BODY, UPLOAD_PATH
from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers, problem
from app.core.logging import configure_logging
from app.core.metrics import HttpMetrics
from app.core.middleware import BodyLimitMiddleware, RequestMiddleware
from app.core.ratelimit import RateLimitMiddleware
from app.db.session import get_engine
from app.domain.identity.users import warn_if_no_instance_admin


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Al arrancar, avisa en el log si no hay ningún admin de instancia activo (F0, 2.7)."""
    try:
        with sessionmaker(bind=get_engine())() as db:
            warn_if_no_instance_admin(db)
    except SQLAlchemyError, OSError:  # sin BD todavía: lo dirán /api/health y la migración
        pass
    yield


def create_app(settings: Settings | None = None) -> FastAPI:
    """Crea la aplicación.

    Args:
        settings: Ajustes a usar; por defecto, los del entorno.

    Returns:
        Aplicación con ``/api/health``, ``/api/v1`` y, si existe ``static_dir``, la SPA.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="doc_organize_web",
        version=__version__,
        openapi_url="/api/openapi.json" if settings.environment != "production" else None,
        docs_url="/api/docs" if settings.environment == "development" else None,
        redoc_url=None,
        lifespan=_lifespan,
    )
    install_error_handlers(app)
    http_metrics = HttpMetrics()
    app.state.http_metrics = http_metrics
    # El último que se añade es el más externo: RequestMiddleware pone request_id y cabeceras también a los 429.
    app.add_middleware(
        BodyLimitMiddleware,
        max_bytes=settings.max_request_mb * 1024 * 1024,
        # La subida de documentos (web 3.17): tope fijo (el máximo del ajuste); el del ajuste lo aplica la API al leer.
        large=((UPLOAD_PATH, UPLOAD_MAX_BODY),),
    )
    app.add_middleware(RateLimitMiddleware, login=settings.rate_limit_login, write=settings.rate_limit_write)
    app.add_middleware(RequestMiddleware, metrics=http_metrics, hsts=settings.cookie_secure)

    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    api.include_router(v1_router)
    app.include_router(api)
    app.include_router(metrics.router)
    app.include_router(site.router)  # antes de la SPA: su ruta comodín no debe tapar /site/
    docs_router = docs.build_router(settings.docs_dir)
    if docs_router is not None:
        app.include_router(docs_router)  # también antes de la SPA

    _mount_spa(app, settings.static_dir)
    return app


def _mount_spa(app: FastAPI, static_dir: Path) -> None:
    """Sirve ``static_dir`` y devuelve ``index.html`` en rutas del cliente; ``/api/*`` desconocido da 404."""
    index = static_dir / "index.html"
    if not index.is_file():
        return
    assets = static_dir / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")
    root = static_dir.resolve()

    @app.get("/{path:path}", include_in_schema=False, response_model=None)
    def spa(path: str) -> Response:
        if path == "api" or path.startswith("api/"):
            return problem(404, "Not Found")
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(index)
