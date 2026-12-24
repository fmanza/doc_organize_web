# Entorno de desarrollo

## Requisitos

- [uv](https://docs.astral.sh/uv/) 0.13.13 o superior (descarga Python 3.14 si hace falta).
- Node.js 24 o superior (la imagen y el CI usan 24.24.0) con npm 11.
- Docker (Docker Desktop en Windows) para la imagen y los E2E.

Sin uv local, la imagen `backend-dev` contiene las mismas herramientas que el CI:

```bash
docker build -f docker/Dockerfile --target backend-dev -t doc_organize_web:backend-dev .
docker run --rm -v "$PWD/backend:/src/backend" -v "$PWD/openapi:/src/openapi" doc_organize_web:backend-dev uv run --frozen pytest
```

## Backend

Desde `backend/`:

```bash
uv sync --frozen                                   # instala doc_organize, Docling y torch (CPU): tarda la primera vez
uv run --frozen ruff format --check .
uv run --frozen ruff check .
uv run --frozen mypy
uv run --frozen pytest
uv run --frozen python scripts/export_openapi.py --check   # contrato al día (lo comprueba el CI)
uv run --frozen python scripts/export_openapi.py   # tras cambiar la API: actualiza openapi/openapi.json
```

En Windows, los tests marcados `posix_paths` se saltan (aparecen como *skipped* con el motivo): dan por hechas las
rutas con `/` del contenedor, y el backend solo se despliega en Linux. Para ejecutarlos todos, usa la imagen
`backend-dev` de arriba; el CI (Linux) los ejecuta siempre. Un test nuevo que compare rutas del contenedor lleva
`@pytest.mark.posix_paths`.

### Línea base del chat documental

`scripts/measure_chat_baseline.py` mide los artefactos de conversión y la búsqueda de un proyecto (fases 11 y 12 del
chat, [ADR-019](../adr/ADR-019-chat-documental.md)). Solo escribe **cifras agregadas** (JSON y resumen Markdown), nunca
texto, títulos ni rutas de los documentos, así que el informe se puede adjuntar a un PR:

```bash
uv run --frozen python scripts/measure_chat_baseline.py --synthetic        # corpus sintético de los tests
uv run --frozen python scripts/measure_chat_baseline.py --conversion "//nas.example.internal/salidas/Conversión" \
  --queries consultas.json --out ../build/logs/chat_baseline.json
```

El script construye el índice de pasajes en una carpeta temporal local (nunca junto a las salidas, que pueden estar en
red) y mide recall@k, MRR, latencia y tamaño.

`consultas.json` es un `QuerySet` (`app/domain/search/evaluation.py`): `{"version": 1, "queries": [{"id", "question",
"expected_sources": [".md relativos a Conversión/"], "answerable", "language", "split", "tags"}]}`. Guárdalo fuera
del repositorio si sale de documentos reales. Para que una persona escriba y etiquete preguntas nuevas:
[Etiquetar preguntas de control](etiquetado_chat.md).

`scripts/measure_chat_answers.py` mide las respuestas con IA. Con `--synthetic` usa el corpus de los tests, pero también
llama al modelo configurado en `DOC_ORGANIZE_LITELLM_*`: con un proveedor externo cuesta dinero, y con `--conversion` le
envía texto de los documentos. Con `--retrieval-only` no se llama al modelo de respuestas (con `--rerank` sí se llama al
de embeddings). El informe da dos cifras de fuentes citadas: `expected_cited_recall`, la que se compara con el umbral, y
`expected_cited_or_copy_recall`, que también acepta la cita de una copia
([ADR-019 §14](../adr/ADR-019-chat-documental.md)).

La prueba del §2.6 (PDF nativo, escaneado y mixto con Docling y OCR reales) va fuera del CI y necesita los modelos;
con el volumen `models` de compose:

```bash
docker run --rm -v "$PWD/backend:/src/backend" -v "$PWD/build:/src/build" -v doc_organize_web_models:/models:ro \
  -e DOW_MODELS_DIR=/models doc_organize_web:backend-dev \
  uv run --frozen pytest -m integration tests/integration/test_pdf_coverage_real.py
```

Deja las versiones y lo encontrado por caso en `build/logs/chat_pdf_coverage.json`.

Para levantar la API en local (puerto 8000, el que usa el proxy de Vite):

```bash
DOW_ENVIRONMENT=development DOW_DATA_DIR=../build/dev/data DOW_WORKSPACE_DIR=../build/dev/workspace \
  uv run --frozen uvicorn app.main:create_app --factory --reload --port 8000
```

`DOW_ENVIRONMENT` vale `production` por defecto: así la aplicación nunca arranca en producción sin secretos por
descuido. En `development` se habilita `/api/docs`.

## Frontend

Desde `frontend/`:

```bash
npm ci
npm run dev            # http://127.0.0.1:5173, con /api hacia 127.0.0.1:8000
npm run format:check
npm run lint
npm run typecheck
npm test
npm run gen:api        # tras exportar openapi/openapi.json
npm run build
```

Las dependencias nuevas se instalan con versión exacta
([ADR-001 §6](../adr/ADR-001-stack-y-proyecto-aparte.md)): `npm install --save-exact <paquete>@<versión>`. `npm ci`
instala lo fijado en el lock.

## Con Docker Desktop

`docker-compose.dev.yml` levanta la API con recarga sobre el código montado, publicada en `127.0.0.1:8000` (la del
proxy de Vite: el frontend corre en el host con `npm run dev`), y el worker con el mismo código (lo recoge al
reiniciarlo, sin recarga). Los dos montan dos ubicaciones de prueba bajo `/mnt`: `dev-data/locations/origen` en solo
lectura y `dev-data/locations/destino`. Pon ahí solo documentos sintéticos.

```bash
python scripts/generate_secrets.py
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build web worker
```

## Documentación

Sitio con [Zensical](https://zensical.org) (`zensical.toml`):

```bash
uv run --frozen --project backend --only-group docs zensical serve            # http://127.0.0.1:8000
uv run --frozen --project backend --only-group docs zensical build --strict   # lo que comprueba el CI
```

La aplicación lo sirve en `/docs/` (enlace **Ayuda**) si `DOW_DOCS_DIR` apunta a un sitio construido; en la imagen lo
construye la etapa `docs-build` del `Dockerfile`. En desarrollo, el proxy de Vite pasa `/docs` a la API: tras
`zensical build`, arranca la API con `DOW_DOCS_DIR=../site`.

## E2E

Como en el CI: carpetas sintéticas de `dev-data/e2e` como ubicaciones (`docker-compose.e2e.yml`, que añade un
LiteLLM Proxy falso) y un admin creado por la CLI, con la contraseña en `DOW_E2E_ADMIN_PASSWORD`. Desde la raíz:

```bash
sh scripts/e2e_data.sh                                                  # datos sintéticos
docker compose -f docker-compose.yml -f docker-compose.e2e.yml up -d --build
printf '%s
' "$DOW_E2E_ADMIN_PASSWORD" | docker compose -f docker-compose.yml -f docker-compose.e2e.yml     exec -T web python -m app.cli create-admin --username e2e-admin --password-stdin
```

Después, desde `frontend/` (sin `DOW_E2E_ADMIN_USER` y `DOW_E2E_ADMIN_PASSWORD`, las pruebas se saltan):

```bash
npx playwright install chromium   # la primera vez
DOW_E2E_URL=http://127.0.0.1:8080 DOW_E2E_ADMIN_USER=e2e-admin npm run e2e
```
