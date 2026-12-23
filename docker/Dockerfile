# syntax=docker/dockerfile:1
# doc_organize_web — imagen única para API (target "runtime") y worker (mismo target, otro comando).
# Build:  docker compose build            (o docker build -f docker/Dockerfile .)
# Variantes (D6): runtime (CPU, por defecto: es la última etapa) y runtime-gpu (CUDA 13.0, driver NVIDIA >= 580;
# Fase 4). Opcionales en las dos (Fase 10), apagadas por defecto para no engordar la imagen:
#   --build-arg WITH_LIBREOFFICE=true   soffice para las hojas .xls legadas
#   --build-arg WITH_AV=true            audio y vídeo: ffmpeg y Whisper (grupo `av` de backend/pyproject.toml)

ARG WITH_LIBREOFFICE=false
ARG WITH_AV=false

# ---------- 0. Imágenes base ----------
# Etiqueta exacta y digest (del índice multiplataforma), escritos en el FROM y una sola vez: así los actualiza
# Dependabot. En un ARG no está garantizado. Digest de una etiqueta:
#   docker buildx imagetools inspect <imagen>:<etiqueta> --format '{{.Manifest.Digest}}'
FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv
FROM node:24.24.0-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS node-base
FROM python:3.14.11-slim-bookworm@sha256:4d84f2ac464feeb211ba2fdc3e8766446938404b01ab71b16171404119d20b85 AS python-base

# ---------- 1. Frontend ----------
FROM node-base AS frontend-build
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- 2. Dependencias Python ----------
# torch y torchvision (vía docling) salen del índice CPU de PyTorch: grupo `cpu`, por defecto (backend/pyproject.toml).
FROM python-base AS backend-build
ARG WITH_AV
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev $([ "$WITH_AV" = true ] && echo --group av)

# ---------- 2b. Herramientas de desarrollo (CI y equipos sin uv local) ----------
# docker build -f docker/Dockerfile --target backend-dev -t doc_organize_web:backend-dev .
# docker run --rm -v "$PWD/backend:/src/backend" -v "$PWD/openapi:/src/openapi" doc_organize_web:backend-dev uv run --frozen pytest
FROM backend-build AS backend-dev
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen
ENV PATH=/opt/venv/bin:$PATH
CMD ["uv", "run", "--frozen", "pytest"]

# ---------- 2b'. Sitio de documentación (Zensical), servido por la API en /docs/ ----------
# Sin --strict: en el contexto de build solo está docs/ (los enlaces al código quedan fuera); el job `docs` del CI ya
# construye el sitio con --strict sobre el repositorio completo.
FROM python-base AS docs-build
COPY --from=uv /uv /bin/uv
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    UV_PROJECT_ENVIRONMENT=/opt/docs-venv
WORKDIR /src
COPY backend/pyproject.toml backend/uv.lock ./backend/
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --project backend --only-group docs --no-install-project
COPY zensical.toml ./
COPY docs/ ./docs/
RUN uv run --frozen --project backend --only-group docs --no-sync zensical build

# ---------- 2c. Dependencias de la variante GPU ----------
# Grupo `gpu`: torch del índice CUDA 13.0 de PyTorch y doc_organize[ocr-gpu] (EasyOCR). Varios GB: fuera del CI.
FROM backend-build AS backend-build-gpu
ARG WITH_AV
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-group cpu --group gpu $([ "$WITH_AV" = true ] && echo --group av)

# ---------- 3. Base común de runtime ----------
# libmagic1: python-magic (doc_organize). libgl1 y libglib2.0-0: OpenCV, que llega con RapidOCR (y EasyOCR en GPU).
# Modelos sin Internet (ADR-011): el worker no descarga nada (HF_HUB_OFFLINE=1); los modelos van al volumen /models
# con el servicio models-init (python -m app.integrations.doc_organize.models download), que sí tiene red.
FROM python-base AS runtime-base
ARG WITH_LIBREOFFICE
ARG WITH_AV
RUN apt-get update \
 && apt-get install -y --no-install-recommends libmagic1 libgl1 libglib2.0-0 \
    $([ "$WITH_LIBREOFFICE" = true ] && echo libreoffice-calc-nogui) \
    $([ "$WITH_AV" = true ] && echo ffmpeg) \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app \
 && mkdir -p /data /workspace /models /mnt \
 && chown app:app /data /workspace /models

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DOW_ENVIRONMENT=production \
    DOW_DATA_DIR=/data \
    DOW_WORKSPACE_DIR=/workspace \
    DOW_LOCATIONS_ROOT=/mnt \
    DOW_MODELS_DIR=/models \
    DOW_STATIC_DIR=/app/static \
    DOW_DOCS_DIR=/app/docs \
    HF_HOME=/models/hf \
    HF_HUB_OFFLINE=1

WORKDIR /app
COPY --chown=app:app backend/app ./app
COPY --chown=app:app backend/alembic ./alembic
COPY --chown=app:app backend/alembic.ini ./alembic.ini
COPY --chown=app:app --from=frontend-build /fe/dist ./static
COPY --chown=app:app --from=docs-build /src/site ./docs
COPY --chmod=755 docker/entrypoint.sh /usr/local/bin/entrypoint.sh

USER app
EXPOSE 8080
VOLUME ["/data", "/workspace", "/models"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import json,urllib.request,sys; r=urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=4); sys.exit(0 if json.load(r)['status']=='ok' else 1)"]
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--no-server-header", "--no-access-log"]

# ---------- 4. Runtime GPU (worker de la cola gpu) ----------
# docker build -f docker/Dockerfile --target runtime-gpu -t doc_organize_web:gpu .   (compose: perfil `gpu`)
FROM runtime-base AS runtime-gpu
COPY --from=backend-build-gpu /opt/venv /opt/venv
# Escrituras de la variante GPU al tmpfs (/app, el HOME, es de solo lectura):
# - EasyOCR crea siempre `<MODULE_PATH>/user_network` (por defecto ~/.EasyOCR). Los modelos no van ahí: Docling le pasa
#   `DOCLING_ARTIFACTS_PATH/EasyOcr` con la descarga desactivada (ADR-011).
# - torch guarda los kernels CUDA compilados (por defecto ~/.cache/torch/kernels); sin caché los recompila cada job.
#   No crea esa carpeta: la crea entrypoint.sh.
ENV EASYOCR_MODULE_PATH=/tmp/easyocr \
    PYTORCH_KERNEL_CACHE_PATH=/tmp/torch-kernels

# ---------- 5. Runtime CPU (por defecto: última etapa) ----------
FROM runtime-base AS runtime
COPY --from=backend-build /opt/venv /opt/venv
