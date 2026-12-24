# Librerías y dependencias

Política: `uv.lock` y `package-lock.json` con versiones exactas y hash, imágenes base con etiqueta exacta y digest. **Sin plazo
mínimo desde la publicación** desde el 2026-12-05 (ADR-001 §6): se retiran `exclude-newer`, sus exenciones, `npm run
safe` (`--before`) y el `cooldown` de Dependabot. La regla de ≥ 2 semanas estuvo suspendida del 2026-11-01 a la Fase 10
y vigente del 2026-11-05 al 2026-12-05; lo de abajo sobre exenciones y excepciones es histórico. Grupo `av`
(`doc_organize[av]`: Whisper y sus dependencias), solo en la imagen con `WITH_AV=true`.
Las versiones concretas se fijan en la Fase 0 a partir de las de util_bbdd_web 1.10.1 para no divergir.

**Exenciones permanentes (2026-11-14 a 2026-12-05, histórico)**: `zensical`, `zensical-ui` y `soupsieve`
están exentos de la regla de 2 semanas (`exclude-newer-package = { … = false }`): reciben cualquier versión nueva sin
espera, y el resto de dependencias sigue con la regla. Sustituyen a las excepciones con fecha tope de abajo, que
había que retirar el 2026-11-19 y el 2026-11-24. Riesgo aceptado: una versión comprometida recién publicada de esos
tres paquetes entraría en el siguiente `uv lock`; el lock sigue con hash y cada subida pasa por PR y CI.

**Exenciones de Docling (2026-12-05, histórico: la regla se retiró ese mismo día)**: `docling`, `docling-core`,
`docling-slim` y `docling-parse` también están exentos. doc_organize fija su cota mínima de Docling por motivos de
corrección: 2.17.0 exige `docling>=2.156` y `docling-core>=2.109`, porque con la cota anterior pip podía mezclar
docling 2.146 o anterior con docling-core 2.106 o posterior, y esa mezcla pega palabras con formato en DOCX y HTML.
Una release de doc_organize no podría entrar en la web hasta que su Docling cumpliera las 2 semanas.
`docling-slim` y `docling-parse` van con `docling`: `docling` 2.156 exige `docling-slim==2.156` y este,
`docling-parse>=7.28`. Riesgo aceptado: el mismo que en las exenciones anteriores, para la familia de Docling, que el
worker ejecuta sobre ficheros de usuarios. Las dependencias transitivas (torch, rapidocr, transformers…) siguen con la
regla.

**Excepción (1.4.6, 2026-11-14; sustituida por la exención)**: `zensical` 0.1.1 y `zensical-ui` 0.0.42 (publicados el
2026-11-10), con fecha tope fija `2026-11-11` en `exclude-newer-package`. doc_organize 1.4.0 exige `zensical>=0.1.1`:
con 0.0.71–0.0.74 el índice de búsqueda limitaba cada sección por bytes y el sitio de contexto de un proyecto real no
se construía.

**Excepción de seguridad (1.4.7, 2026-11-14; sustituida por la exención)**: `soupsieve` 4.0.1 (publicada el
2026-11-04), con fecha tope fija `2026-11-05`. Corrige GHSA-mmhr-3c5m-f64f (alta, tiempo polinómico en el combinador descendiente) y otros casos
cuadráticos; llega a la imagen con docling vía `beautifulsoup4`, que la usa con el HTML de los documentos de origen.
Es MAJOR (3 → 4: no entra en `<template>`, `iframe` como elementos normales); una conversión HTML con docling da el
mismo Markdown con 3.0.3 y con 4.0.1. En la misma versión,
`opentelemetry-api` 1.45.2 (GHSA-mf5v-w3w3-f6cg, media) entra sin excepción. La alerta de `minimatch` (solo
herramientas de desarrollo del frontend, no llega a la imagen) se descarta como riesgo tolerable hasta que eslint y
typescript-eslint la suban dentro de la regla.

**Actualización completa (2026-12-10)**: `uv lock --upgrade` (91 cambios), frontend, uv 0.13.13 y Node 24.24.0, en tres
PR. Saltos de major revisados: huggingface-hub 2 (descarga de modelos probada en la imagen), python-dateutil 4
(transitivo), pymdown-extensions 13 (sitio Zensical) y websockets 17 (uvicorn; la app usa SSE). Decisiones: **torch GPU
sigue en `pytorch-cu130` (2.14.1)**, porque torch 2.15 solo está en cu132 y exige otro driver; la imagen CPU pasa a 2.15.0.
Node se queda en la major 24 (la 26 LTS, aparte). TypeScript 7 sigue bloqueado (ADR-001 §5).

**Controles (2026-12-23)**: el CI ejecuta `npm audit --audit-level=high` (bloquea) y publica como artefactos el
inventario SPDX de la imagen (Syft) y sus avisos conocidos (Grype). Las imágenes base van escritas en el `FROM` y no en un
`ARG`: el código de Dependabot (consultado ese día) actualiza la etiqueta y el digest de un `FROM`, pero los de un `ARG`
solo con una opción experimental que no se puede comprobar desde fuera. La imagen de `clamav` va solo con etiqueta: el
proyecto la vuelve a publicar con firmas nuevas, y Dependabot vigila `docker/`, no el compose de la raíz.

**Avisos de la imagen que bloquean (2026-12-24)**: los altos y críticos con corrección publicada y los que consten como
explotados activamente, de cualquier gravedad. El resto informa. En un PR el paso solo avisa; en `develop` tumba el job
`image`, y sin él `main` no avanza. Si el análisis falla, también. Las excepciones van en `docker/avisos-excepciones.toml`, con la versión
exacta, el motivo y una fecha de revisión: pasada esa fecha vuelven a bloquear, y nunca cubren un aviso explotado activamente. Decide
`backend/scripts/check_image_advisories.py`. Solo se analiza la imagen CPU sin LibreOffice ni ffmpeg: la de GPU no se construye en el CI.

## Backend (`backend/pyproject.toml`)

| Paquete | Para qué | Fase |
|---|---|---|
| `fastapi`, `uvicorn[standard]` | API y servidor ASGI; SSE nativo (`EventSourceResponse`) | 0 |
| `pydantic>=2`, `pydantic-settings` | Contratos HTTP y ajustes `DOW_*` + secretos | 0 |
| `sqlalchemy>=2.1`, `alembic` | `config.db` portable a otra BD | 0 |
| `doc_organize[rapidocr,ai,context,export,site]==X.Y.Z` | Librería fijada por URL del wheel + hash (ADR-006) | 0 |
| `pwdlib[argon2]` | Contraseñas | 1 |
| `cryptography` | MultiFernet para las credenciales IA de `ai_settings` (dependencia directa desde la 0.9.0) | 8 |
| `prometheus-client` | `/metrics` | 10 |
| `httpx` | Llega con `doc_organize[ai]`; también tests | 8 |
| `openpyxl` | Llega con `doc_organize[export]` | 5 |
| `pyyaml` | Llega con `doc_organize[context]` | 7 |
| `zensical` | Llega con `doc_organize[site]` (sitio de contexto, L-8). **Sin mkdocs** en ninguna imagen | 7 |
| Opcional `ocr-gpu`: `torch`, `torchvision`, `opencv-python-headless`, `easyocr` | Variante GPU | 4 |
| Opcional `av`: `docling[asr]` | Variante audio/vídeo | 4 |
| dev: `pytest`, `pytest-cov`, `pytest-asyncio`, `httpx`, `ruff`, `mypy` | Calidad | 0 |
| docs: `zensical` | Sitio de documentación (como util_bbdd_web) | 0 |

Nota: `python-multipart` solo si se aprueba la subida de documentos desde el navegador (mejora opcional).

## Frontend (`frontend/package.json`)

| Paquete | Para qué | Fase |
|---|---|---|
| `react`, `react-dom` 19, `react-router` | SPA y rutas | 0 |
| `@tanstack/react-query` | Datos de servidor | 0 |
| `@mantine/core`, `@mantine/hooks` | UI, tema claro/oscuro | 0 |
| `@mantine/notifications`, `@mantine/dropzone` (si hay subida) | Avisos de fin de run; subida | 3 / opc. |
| `openapi-fetch` + `openapi-typescript` (dev) | Cliente tipado desde OpenAPI | 0 |
| `react-hook-form`, `zod` | Formularios (ubicaciones, escaneo, ajustes IA) | 1 |
| `i18next`, `react-i18next` | Textos en español | 0 |
| `@tanstack/react-virtual` | Tablas de caché y duplicados con miles de filas | 5 |
| `marked` + `dompurify` | Visor Markdown **saneado** de documentos convertidos | 5 |
| `highlight.js` | JSON / YAML del manifiesto | 5/7 |
| `diff` | Comparar duplicados difusos lado a lado | 6 |
| `@tabler/icons-react` (MIT, versión exacta) | Iconos del menú, estados, carpetas, orden y «Volver»; solo se importa en `src/components/icons.ts` (regla de ESLint) | 1.7 |
| dev: `typescript` 5.9, `vite`, `@vitejs/plugin-react`, `eslint` + `typescript-eslint` + plugins React, `prettier`, `vitest`, `jsdom`, `@testing-library/*`, `@playwright/test` | Calidad | 0 |

## Sistema (Dockerfile)

| Paquete | Imagen | Para qué |
|---|---|---|
| `python:3.14.11-slim-trixie` (etiqueta y digest) | runtime (CPU y GPU) | Base |
| `libgl1`, `libglib2.0-0t64` | runtime | OpenCV/Docling (PENDIENTE DE VERIFICAR con `-headless`) |
| `cifs-utils` / `nfs-common` | **host**, no imagen | Los montajes se hacen fuera del contenedor (ADR-007) |
| `libreoffice-calc-nogui` | `WITH_LIBREOFFICE` | `.xls` legado |
| `ffmpeg` | `WITH_AV` | Audio/vídeo |
| torch con CUDA 13.0 (grupo `gpu` de `backend/pyproject.toml`) | `runtime-gpu` | OCR en GPU, sobre la misma base de Python; host con NVIDIA Container Toolkit |
| `node:24.24.0-alpine` (etiqueta y digest) | `frontend-build` | Build de la SPA |
