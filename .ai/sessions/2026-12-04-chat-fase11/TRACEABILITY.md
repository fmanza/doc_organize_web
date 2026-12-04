# TRACEABILITY

## Session metadata
- id: 2026-12-04-chat-fase11
- fecha: 2026-12-04
- rama: feat/chat-fase-11
- skill: phase + hotfix + version_closure
- fase: PLAN + AUDIT_PLAN + IMPLEMENT + AUDIT_CODE + VERSION (chat documental, fase 11); hotfix del tope de 5 s de
  `/search`; cierre de la versión 3.8.0

## Prompt issued

`/phase` — Fase 11 (Chat documental; `docs/plan/PROMPT_CHAT_DOCUMENTAL.md` v1.5, §18), alcance completo, sin mejoras
opcionales, doc_organize 2.15.2, huecos desde G53, sin GPU, commits autorizados en `feat/chat-fase-11`. Aprobación del
PLAN: «aprobado, implementa con el corpus sintético».

## Context supplied
- `docs/plan/PROMPT_CHAT_DOCUMENTAL.md` (v1.5), `docs/plan/CHAT_DOCUMENTAL_EJECUCION.md`
- `.github/skills/phase-implementation/SKILL.md`, `.github/agents/plan-architect.agent.md`
- Código: `domain/search/index.py`, `api/v1/documents.py`, `domain/projects/exclusions.py`,
  `jobs/operations/search_index.py`, `features/documents/ContentSearchPage.tsx`
- Clon de doc_organize `../doc_organize` (`5598a6f`, v2.15.2), solo lectura: `projects/layout.py`
  (`resolve_output_paths`), `converter/converter.py` (`source_path` relativo), `cache/cache_manager.py`
  (`cache_entries`)

## AI output summary
- PLAN y AUDIT_PLAN (`PLAN.md`), veredicto `GO_CONDICIONAL`; aprobado con medición solo sintética.
- `search.db` esquema 2: `source` (origen relativo del JSON, NFC) y `truncated`; `meta.complete`; `SearchResult` con
  `status` y `truncated_total`.
- `OutputExclusion` (exclusión efectiva sobre rutas relativas, NFC) aplicada como función SQLite en el `WHERE` de
  `/search`; contrato con `index_status`, `truncated_total` y `truncated`; OpenAPI y cliente regenerados.
- Arnés `app/domain/search/evaluation.py`, corpus `tests/chat_corpus.py`, script `scripts/measure_chat_baseline.py`.
- Prueba de integración del §2.6 con pypdfium2 (grupo `dev`, versión ya bloqueada 5.14.0).
- Frontend: estados del índice, marca y aviso de truncado, nota de exclusiones (es/en).
- Docs: ROADMAP «Chat documental», ADR-019 (+ nav de Zensical), G53–G66, guías `documentos.md` y `desarrollo.md`,
  CHANGELOG 3.8.0, `.ai/product.md`.

## Matriz requisito → implementación → prueba → resultado → limitación

| Requisito (prompt) | Implementación | Prueba | Resultado | Limitación |
|---|---|---|---|---|
| §8: `/search` aplica la exclusión efectiva | `OutputExclusion` + `dow_excluded` en el `WHERE` | `test_search_applies_the_effective_exclusion`, `test_output_exclusion*`, `test_exclusion_inside_the_query_keeps_total_and_pages_consistent` | Verde | JSON sin `source_path` relativo: un patrón con extensión puede no aplicarse (modo degradado, contado) |
| §8: marcar truncados | `truncated` por documento, `truncated_total` | `test_reindex_marks_truncated_and_completes`, `test_search_tells_missing_building_and_truncated_apart`, Vitest | Verde | — |
| §8: «índice no disponible» ≠ «sin resultados» | `index_status` `ready/missing/building` | Mismos tests + `test_a_cancelled_first_pass_stays_building`, Vitest `it.each` | Verde | `building` también cubre una actualización cancelada |
| Autorización / IDOR | `get_access` antes de abrir el índice | `test_search_of_another_project_is_404` | Verde (404) | — |
| §18: medición reproducible, solo agregados | `measure_chat_baseline.py` (+ `--build-index` y sonda de latencia) | `test_script_reports_only_aggregates`, `test_script_builds_a_local_index_for_a_given_conversion_folder` | Verde; ejecutado además sobre el corpus real del §2.5 (carpeta de red indicada por el usuario): repite sus cifras; informe en `build/logs/chat_baseline_vd.json` (sin rutas ni texto, comprobado) | Sin consultas etiquetadas: no hay recall de partida real |
| §17: arnés y conjunto sintético | `evaluation.py`, `chat_corpus.py` | `test_metrics_by_hand`, `test_evaluate_counts_errors_and_unanswerable`, `test_synthetic_corpus_baseline_with_the_current_search` | Verde; recall@10 = 1,0 | El sintético no mide calidad real |
| §8.4.9: §2.6 con el wheel de `uv.lock` | `tests/integration/test_pdf_coverage_real.py` | Ejecutada en `backend-dev` con el volumen `doc_organize_web_models` | **5/5** (log en `build/logs/chat_pdf_coverage.json`) | OCR explícito en el conversor no alcanzable desde la web |
| §18: ADR-019, ROADMAP, huecos G53+ | Documentos | `zensical build --strict` | Ver AUDIT_CODE | Contratos de fases 12–13 «propuestos» |

## Artefactos generados

| Artefacto | Ruta | Estado |
|---|---|---|
| PLAN + AUDIT_PLAN | `.ai/sessions/2026-12-04-chat-fase11/PLAN.md` | aprobado |
| Índice v2 y exclusión | `backend/app/domain/search/index.py`, `backend/app/domain/projects/exclusions.py` | completado |
| API y contrato | `backend/app/api/v1/documents.py`, `schemas/documents.py`, `openapi/openapi.json`, `frontend/src/api/schema.d.ts` | completado |
| Medición y arnés | `backend/scripts/measure_chat_baseline.py`, `backend/app/domain/search/evaluation.py`, `backend/tests/chat_corpus.py` | completado |
| Integración §2.6 | `backend/tests/integration/test_pdf_coverage_real.py` | ejecutada, 5/5 |
| Frontend | `frontend/src/features/documents/ContentSearchPage.tsx`, i18n | completado |
| Docs | `docs/adr/ADR-019-chat-documental.md`, `docs/plan/ROADMAP.md`, `docs/plan/DOC_ORGANIZE_GAPS.md`, guías, CHANGELOG | completado |

## AUDIT_CODE (2026-12-04)

| Comprobación | Resultado |
|---|---|
| `ruff format --check`, `ruff check`, `mypy` (backend) | Verde (260 ficheros; 177 en mypy) |
| `pytest` (backend, Windows) | 838 passed, 53 skipped (`posix_paths`, enlaces), 10 deselected (integración); un fallo inicial por la tupla antigua de `search()` en `tests/jobs/test_export_operation.py`, corregido |
| `export_openapi.py --check` + `npm run gen:api` | Al día |
| Frontend: `format:check`, `lint`, `typecheck`, `build` | Verde |
| Frontend: `npm test` | 241/242 en la suite completa; el fallo (`context/steps.test.tsx`, espera de 17 s) pasa aislado 4/4: inestable por carga, ajeno a la fase |
| `zensical build --strict` | Sin problemas |
| Integración §2.6 (`backend-dev` + modelos) | 5/5 |
| Imagen + `/api/health` | Proyecto compose aislado (`-p dow-fase11`, puerto 8091): 200, versión 3.8.0, doc_organize 2.15.2; desmontado después sin tocar el stack local |
| E2E (Playwright) | No ejecutado: la fase no añade flujos E2E nuevos y el de búsqueda se cubre con API y Vitest |

Revisión de seguridad (rutas y exclusiones): la API no abre ninguna ruta nueva (`source` es un dato del índice); el
worker lee el JSON hermano sin seguir enlaces y con tope de tamaño; autorización antes de abrir el índice (404); la
función SQLite recibe valores enlazados; los documentos excluidos no se cuentan ni se nombran (tampoco en
`truncated_total`). Sin hallazgos.

## Hotfix: tope de 5 s de `/search` (2026-12-04)

- **RCA** (medido sobre un índice local del corpus real): `count` tarda ≤ 0,03 s y `ORDER BY rank LIMIT 10` ≤ 0,08 s;
  `snippet()` tarda hasta 9 s por página y 3,8 s por fila. Su coste crece con el cuadrado de las apariciones de los
  términos, y los prefijos cortos (`"de"*`) aparecen decenas de miles de veces en un cuerpo grande. Es una sola
  llamada en C que el manejador de progreso no puede interrumpir. Sin las palabras de menos de 4 letras, la misma
  página tarda unos 20 ms.
- **Fix**: la página se pide sin fragmento, y cada fragmento después, con `snippet_query` (que solo marca palabras de
  4 o más letras, o palabras exactas si no hay ninguna) y el presupuesto `SNIPPET_SECONDS` (2 s, acotado por el tope);
  lo que no llega sale con `snippet: ""`. Sin cambios en el contrato, el orden ni el total.
- **Pruebas**: `test_snippet_query_marks_only_long_words`, `test_snippet_skips_prefixes_of_short_words` (falla con el
  código anterior, que marcaba `de` y `del`) y `test_spent_snippet_budget_keeps_the_page_without_snippets`.
- **Medido después**: 46 consultas reales y 5 solo de palabras vacías: mediana 0,08 s y máximo 3,0 s (antes 9,7 s).
  Las consultas reales tardan menos de 0,5 s, todas con fragmento.
- **Comprobaciones**:
  - backend: `ruff format --check`, `ruff check`, `mypy` y `export_openapi --check` en verde;
  - `pytest`: 846 passed y 53 skipped. El fallo de formato y el aviso S608 se corrigieron después, y se volvieron a
    pasar la comprobación estática y los tests de búsqueda.
- **Rollback**: revertir el commit del hotfix; no toca el índice ni el contrato.

## Cierre de la versión 3.8.0 (2026-12-04)

- **Versión**: 3.8.0 en `CHANGELOG.md`, `backend/pyproject.toml`, `backend/app/__init__.py` y `frontend/package.json`,
  y en sus derivados `uv.lock`, `package-lock.json`, `openapi.json` (`info.version`) y `DOW_TAG` de `.env.example`.
  Comprobado: coinciden en todos.
- **API HTTP** (`GET /api/v1/projects/{id}/documents/search`): añade los campos `index_status`, `truncated_total` y
  `truncated` por resultado. Ningún endpoint nuevo ni retirado. Con el hotfix, `snippet` puede venir vacío si se
  agota el presupuesto de los fragmentos.
- **Migraciones**:
  - ninguna en Alembic ni en `config.db`;
  - `search.db` pasa al esquema 2 y se rehace sola en el siguiente escaneo o con «Actualizar la búsqueda»;
  - sin cambios en volúmenes, secretos ni variables `DOW_*`.
- **Compatibilidad**:
  - doc_organize 2.15.2, la misma que la 3.7.3;
  - en desarrollo, `pypdfium2` en el grupo `dev`, con la versión ya bloqueada;
  - sin cambios de imagen base, Python ni Node.
- **Paridad**: sin fila en `PARIDAD.md`, porque el chat no existía en la web integrada. Huecos G53–G66 abiertos en
  `DOC_ORGANIZE_GAPS.md`.
- **Imagen y health** (con el hotfix): `docker compose -p dow-cierre up -d --build` con `DOW_TAG=3.8.0-cierre` y
  `DOW_PORT=8091`. `/api/health` devolvió 200: `version 3.8.0`, `doc_organize_version 2.15.2`, `database ok`.
  Después, `down -v` y borrado de la imagen; el stack local 3.1.0 no se tocó.
- **Rollback**:
  - volver a la imagen 3.7.3 (`DOW_TAG=3.7.3`);
  - no hay `alembic downgrade`;
  - el worker de la 3.7.3 reconstruye el `search.db` de esquema 2 al reindexar (comprobado en su `_connect`): hay que
    lanzar «Actualizar la búsqueda» o un escaneo;
  - hasta entonces, la búsqueda de la 3.7.3 encuentra los mismos documentos, pero su fragmento sale vacío, porque
    lee la columna 2, que ahora es `truncated`;
  - no hace falta restaurar `config.db`.

## Directrices para Futuras IAs
- **[search]**: `search()` devuelve `SearchResult` (no una tupla) con `status` `ready/missing/building`; un
  `user_version` distinto de `SCHEMA_VERSION` (2) se lee en la API como `missing`, y solo el worker reconstruye.
- **[search]**: la exclusión efectiva de `/search` se aplica con la función SQLite `dow_excluded(path, source)` dentro
  del `WHERE`; no filtrar en Python después de paginar (rompe total y páginas).
- **[conversión]**: la salida es `Conversión/<carpeta>/<dirs con rstrip(" .")>/<stem>.md` sin la extensión del
  original; la ruta del original sale del `source_path` del JSON hermano, relativo a la carpeta escaneada desde
  doc_organize 0.12.0 y absoluto antes.
- **[exclusiones]**: `OutputExclusion` compara en NFC; `PathFilter` (worker) compara con `os.path.normcase` sobre rutas
  absolutas. Mantener sus criterios alineados si cambia uno.
- **[evaluación]**: el script de línea base no debe emitir texto, títulos, rutas ni preguntas; el test comprueba
  cadenas del corpus sintético en la salida.
- **[integración]**: la prueba del §2.6 se ejecuta con la imagen `backend-dev` y el volumen
  `doc_organize_web_models:/models` (`DOW_MODELS_DIR=/models`); en Windows sin modelos se salta.
- **[search]**: el manejador de progreso de SQLite no interrumpe `snippet()`, cuyo coste crece con el cuadrado de las
  apariciones de los términos en el documento: `"de"*` sobre un cuerpo grande tardaba hasta 3,8 s por fila. Desde el
  hotfix, el fragmento se calcula fila a fila con `snippet_query`, que solo marca las palabras de 4 o más letras, y
  con el presupuesto `SNIPPET_SECONDS`. No volver a poner `snippet()` en la consulta paginada.
- **[evaluación]**: el arnés compara fuentes en NFC; las rutas del índice son las del disco (pueden estar en NFD).
- **[chat]**: la fase 12 se mide contra la línea base del ADR-019 §5 (etiquetas revisadas); no cambiar las etiquetas
  para que salga mejor y no ajustar nada a las consultas `held_out`.
- **[evaluación]**: solo la versión vigente es `expected_sources`; las anteriores van en `superseded_sources` y el
  informe cuenta `superseded.ranked_before_current`. Aunque las devuelva, nunca cuentan como acierto.

## Revisión humana de las etiquetas (2026-12-04)

Revisadas con el usuario en cuatro tandas, siguiendo los criterios del ADR-019 §5:
- **Versiones:** solo cuenta la vigente; las anteriores se anotan aparte.
- **Normas y guías externas:** cuentan.
- **Duplicados:** cuentan todas las copias.
- **Descripciones automáticas de imagen:** se mantienen.

Cambios:
- versiones anteriores anotadas en q03, q04, q09, q11 y q17;
- fuentes añadidas en q05, q17, q22, q32 y q42.

El arnés gana el campo `superseded_sources` (test `test_superseded_versions_do_not_count_and_are_reported_when_first`).
Medición repetida: recall@10 0,60, MRR 0,60, p95 0,13 s y versión anterior por delante de la vigente en 2 de 5 (informe
en `build/logs/chat_baseline_vd_revisada.json`, solo cifras agregadas).

## Veredicto final
Veredicto: GO (fase 11 cerrada tras la revisión humana de las etiquetas, 2026-12-04)
Pendientes al cierre:
- Línea base real **medida** y etiquetas **revisadas** (ADR-019 §5). Opcional: `cache.db` del proyecto
  (`--cache-db`) para los no indexados por estado.
- ~~Tope de 5 s de `/search` incumplido~~: **corregido con `/hotfix`** (ver «Hotfix» abajo).
- Heurística de índices (puntos guía) sin aciertos en el corpus real: rehacer en la fase 12 o con `labels` (G55).
- `PARIDAD.md`: sin fila (el chat no existía en la web integrada).
- Migración Alembic: no aplica (`search.db` fuera de Alembic; el esquema 2 se reconstruye solo).
