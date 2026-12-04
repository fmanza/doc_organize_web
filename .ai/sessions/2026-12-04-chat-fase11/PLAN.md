# PLAN — Fase 11 · Chat documental: inspección y línea base

Especificación: `docs/plan/PROMPT_CHAT_DOCUMENTAL.md` v1.5 (§18, fila 11). Versión de cierre propuesta: **3.8.0**
(MINOR sobre 3.7.3). Requiere de doc_organize: **—** (se consume 2.15.2, publicada y fijada).

## 1. Hechos del §2.3 contrastados con el código (2026-12-04)

| Hecho del prompt | Estado en `develop` (`7faf737`) |
|---|---|
| FTS5 una fila por documento, solo `Conversión/` | Confirmado (`domain/search/index.py`, `jobs/operations/search_index.py`) |
| Ubicación `state/<proyecto>/search.db` | Es `state_dir(settings, id)/search.db` = `/data/projects/<id>/search.db` (ADR-005). Mismo volumen local; solo cambia el nombre en el prompt |
| Trunca a 2 000 000 sin marcar | Confirmado: `handle.read(MAX_INDEXED_CHARS)` |
| Sin exclusión efectiva | Confirmado: `search_content` solo filtra por carpeta de origen |
| Commit cada 200; cambio de esquema borra tablas | Confirmado (`BATCH`, `_connect`) |
| `match_query`: prefijo, todas obligatorias, sin frase | Confirmado |
| Tope de 5 s | Confirmado (`QUERY_SECONDS`, `SearchTooBroadError`) |
| «Índice no disponible» = «sin resultados» | Confirmado: `indexed_at=None` sirve para fichero ausente, esquema en cambio y tabla bloqueada |
| `.md` de salida | `Conversión/<carpeta>/<dirs saneados>/<stem>.md` (`resolve_output_paths`, sin extensión del original, `rstrip(" .")` por tramo) |
| `source_path` del JSON | Relativo a la carpeta escaneada desde doc_organize 0.12.0 (G23); absoluto en JSON anteriores |
| pypdfium2 | 5.14.0 en `uv.lock`, solo transitiva |

## 2. Tareas

**Gobierno**
- WD-11.1 `docs/plan/ROADMAP.md`: sección «Chat documental» con las fases 11–15 (tabla con «Requiere de
  doc_organize», entregas y condiciones de cierre del §18).
- WD-11.2 `docs/adr/ADR-019-chat-documental.md`: decisiones del §3.1, alternativas descartadas, inventario
  (búsqueda, conversión, IA, permisos, ejecuciones, visor), riesgos, **contratos propuestos** para las fases 12–13
  (entidades del §16, endpoints, códigos de error, eventos de fase, layout del índice por generación) y la evidencia
  medida del §3.2 con los umbrales del §8.1. La política de destino (§12) queda **propuesta** en el ADR; su enmienda de
  ADR-014 o ADR-020 se aprueba en la fase 13. Estado: «Aceptado» en lo decidido y «Propuesto» en lo pendiente de §3.3.
- WD-11.3 `docs/plan/DOC_ORGANIZE_GAPS.md`: huecos **G53–G66** del §2.4 (todos menos el ya resuelto G51), con rodeo
  y fase que lo necesita: G53 inventario de páginas · G54 formato versionado · G55 fragmentos con identidad y tipo ·
  G56 tablas en Markdown · G57 descripciones de imagen separadas · G58 Markdown con marcadores de página · G59 rutas
  de imagen con `/` · G60 `images_scale` · G61 `DoclingDocument` sin pérdida · G62 `iter_passages` · G63 tarea
  `answer` · G64 `GroundedAnswer`/`validate_citations` · G65 capacidades del modelo · G66 `stream_text`.

**Backend: arreglos previos de `/search` (§8)**
- WB-11.1 `domain/search/index.py`, `SCHEMA_VERSION = 2` (se reconstruye solo, fuera de Alembic):
  - columnas nuevas en `files`: `source_rel` (ruta del original relativa a la ubicación, en NFC, tomada del
    `source_path` relativo del JSON hermano; si falta o es absoluto, la del `.md` sin extensión: modo degradado
    marcado con `source_exact = 0`) y `truncated` (se lee `MAX_INDEXED_CHARS + 1` para saberlo);
  - `meta.complete`: `0` mientras corre la primera pasada completa tras crear el esquema, `1` al terminar;
  - recuentos en `meta`: indexados, truncados, ilegibles.
- WB-11.2 Exclusión efectiva **al consultar**: `search(..., exclusion: EffectiveExclusion)` registra en la conexión de
  solo lectura una función SQLite `excluded(source_rel)` que aplica el mismo criterio que `PathFilter` (prefijo de
  ruta y patrones `fnmatch` por tramo bajo la carpeta), dentro del `WHERE`: el total y la paginación salen ya
  filtrados. Con `source_exact = 0` se aplica a la ruta del `.md` (los prefijos de carpeta funcionan; un patrón con
  extensión puede no aplicarse, y se documenta).
- WB-11.3 Estado del índice: `search()` devuelve `index_status: "ready" | "missing" | "building"` (`missing`: no
  existe o esquema antiguo; `building`: `complete = 0` u `OperationalError` por bloqueo/cambio). Sigue siendo una
  lectura síncrona acotada.
- WB-11.4 `api/v1/schemas.py` + `documents.py`: `SearchPage` añade `index_status` y `truncated_total` (truncados del
  índice entero, sin depender de la consulta); `SearchHitOut` añade `truncated`. Sin códigos de error nuevos. Los
  documentos excluidos no se cuentan ni se nombran (no hay recuento de ocultos: evita revelar existencia).

**Medición, arnés y corpus sintético (§3.2, §17)**
- WB-11.5 `backend/scripts/measure_chat_baseline.py --project-output <dir Conversión> [--cache-db] [--search-db]
  [--queries <json>] --out build/logs/…`: lee JSON y Markdown como ficheros (sin importar doc_organize) y escribe solo
  **cifras agregadas** (JSON + resumen Markdown):
  - artefactos (§2.5): documentos por tipo, fragmentos por documento, percentiles de longitud, % < 40 y > 8000
    caracteres, títulos por fragmento, `page_numbers` por tipo, tablas en tripletas, correspondencia literal
    JSON↔Markdown, descripciones de imagen (y cuántas dentro de `text`), texto repetido con umbrales variables,
    índices con puntos guía, rutas NFD, `<!-- image -->`/`<!-- formula -->`, tamaños;
  - búsqueda (§3.2): tamaño de `search.db`, latencias p50/p95 de las consultas, truncados y no indexados (cruzando
    `cache.db` con el índice), Recall@k y nDCG si las consultas traen fuentes esperadas, y coste de un FTS5 `trigram`
    sobre títulos y rutas (tamaño y tiempo en un fichero temporal);
  - propuesta de umbrales del §8.1: tope de ventana en tokens (estimación por caracteres) y umbral de repetición.
- WB-11.6 `app/domain/evaluation/retrieval.py`: arnés puro (conjunto de consultas versionado con `question`,
  `expected_sources`, `answerable`, `language`, `split`), métricas Recall@k, nDCG@k, MRR, percentiles de latencia; lo
  usan el script y los tests. Sin modelos.
- WB-11.7 `tests/fixtures/chat_corpus.py`: generador del corpus sintético (JSON + Markdown con la forma de
  `Conversión/`): tabla con cabecera en la primera columna, XLSX de varias hojas, PPTX, DOCX sin páginas, imagen con
  descripción automática, texto repetido por página, índice con puntos guía, nombre en NFD, JSON antiguo con
  `source_path` absoluto, documento truncable; más su conjunto de consultas con fuentes esperadas.
- WB-11.8 `tests/integration/test_pdf_coverage_real.py` (`@pytest.mark.integration`, fuera del CI): repite el §2.6
  con el wheel de `uv.lock` a través de `run_scan`: PDF nativo de 2 páginas (bytes PDF escritos por el test, códigos
  únicos por página y una tabla), escaneado (render con pypdfium2 a 200 ppp + Pillow), mixto (`import_pages`). Casos:
  nativo, escaneado sin OCR, escaneado con OCR, mixto automático y mixto con OCR explícito; comprueba códigos y
  `page_numbers` de ambas páginas y deja las versiones (Docling, docling-core, RapidOCR) en `build/logs/`.
  pypdfium2 se declara en el grupo `dev` con la versión ya bloqueada (5.14.0): sin versión nueva.

**Frontend**
- WF-11.1 `ContentSearchPage.tsx` + `useDocuments.ts`: estados distintos para «índice no disponible» (con el botón de
  reindexar para editores), «índice en construcción» y «sin resultados»; marca «Indexado solo en parte (documento muy
  largo)» por resultado; aviso si `truncated_total > 0`; nota de que las carpetas excluidas no aparecen. Textos en
  `es` y `en`.

**Contrato y docs**
- `scripts/export_openapi.py` + `npm run gen:api`.
- `docs/guides/documentos.md` (búsqueda: exclusiones, truncado, estados del índice); `docs/guides/desarrollo.md`
  (cómo ejecutar la medición y la prueba de integración); CHANGELOG 3.8.0.

## 3. Contrato HTTP

`GET /api/v1/projects/{id}/search` (sin cambios en parámetros ni errores):

```text
SearchPage   { items: SearchHitOut[], total: int, indexed_at: datetime|null,
               index_status: "ready"|"missing"|"building", truncated_total: int }
SearchHitOut { output_path: str, title: str, snippet: str, truncated: bool }
```

Compatibilidad: solo campos añadidos. Sin SSE nuevos (el reindexado sigue siendo el run `search_index`).

## 4. Modelo de datos

- Sin migración Alembic: no cambia `config.db`. `search.db` está fuera de Alembic y se reconstruye al subir
  `SCHEMA_VERSION` (DoD «migración con downgrade»: no aplica, se justifica en TRACEABILITY).
- Vuelta atrás: una versión anterior ve `user_version = 2`, borra las tablas y reindexa (comportamiento actual).

## 5. doc_organize

Ningún uso nuevo en `app/`. Firmas verificadas en el clon `../doc_organize` (`5598a6f`, v2.15.2), solo lectura:
`resolve_output_paths(full_path, output_dir, scan_roots=(), *, include_root_name=False)`, `source_path` relativo por
defecto (`json_source_path="relative"`). La prueba de integración usa `run_scan`/`ScanRequest` de la capa
(`integrations/doc_organize`), como `test_scan_real.py`. El script lee los JSON como datos.

## 6. Rutas del sistema de ficheros

- El índice lo escribe el worker con `ProjectPaths` (ubicación resuelta); la API solo abre `state_dir` en modo `ro`.
- `source_rel` es un dato del índice, nunca se abre desde la API. La exclusión se calcula con `exclusions.effective`
  (BD), sin tocar la ubicación.
- El script de medición recibe rutas locales del operador (fuera de la app) y escribe solo en `build/logs/`.
- Nada mueve ni borra ficheros del usuario.

## 7. Riesgos

| Riesgo | Mitigación |
|---|---|
| La reconstrucción por esquema 2 deja la búsqueda «en construcción» un rato en proyectos grandes | Estado `building` visible; el escaneo y el run `search_index` la rehacen; se documenta en CHANGELOG |
| Función Python por fila en SQLite (coste con 100 000 documentos) | Solo se evalúa sobre las filas que ya casan con `MATCH`; prefijos resueltos antes en SQL; medido en la línea base y con el tope de 5 s |
| Patrones con extensión no aplican a JSON antiguos (`source_exact = 0`) | Documentado; el recuento de degradados sale en la medición |
| Fuga de contenido real en la medición | El script solo emite números; test que comprueba que la salida no contiene texto del corpus sintético |
| Prueba de integración sin modelos OCR locales | Se salta con motivo si faltan; el resultado real se anota en TRACEABILITY |
| SQLite concurrente (worker escribe, API lee) | Sin cambios: WAL y lectura `ro`; generaciones en la fase 12 |

## 8. Pruebas

- Unit: `match_query` intacta; `excluded()` contra `PathFilter` (mismos casos); truncado; `source_rel` desde JSON
  relativo, absoluto, ausente y NFD; estados del índice; métricas del arnés (casos a mano).
- API: `/search` con carpeta excluida (no aparece, total coherente), patrón de ubicación, índice ausente →
  `missing`, esquema 1 → `missing`, `complete = 0` → `building`, truncado marcado; IDOR 404 (otro proyecto, otro
  tenant) y 401.
- Script: sobre el corpus sintético, cifras esperadas y ningún texto del corpus en la salida.
- Integración (fuera del CI): §2.6 con Docling real.
- Frontend (Vitest): los tres estados y la marca de truncado.
- E2E: el de búsqueda existente, si lo hay; si no, uno mínimo con la app levantada.

## 9. Fuera de alcance (fases 12+)

Índice de pasajes por generación, búsqueda por frase o código exacto, `trigram` en producción, conversaciones, cola
`chat`, modelos, cobertura de páginas en el índice (se **mide** aquí, se implementa en la 12).

---

# AUDIT_PLAN

- **Arquitectura y reglas**: sin imports de doc_organize fuera de la capa; sin jobs nuevos (el reindexado ya es run);
  autorización antes que existencia (`get_access` primero); SQLite solo en el volumen local; contrato regenerado en
  el mismo cambio; sin secretos. Cumple ADR-002, ADR-005, ADR-008 y ADR-017 (la búsqueda pasa a aplicar la exclusión
  efectiva, como ya hacían duplicados, contexto y exportaciones).
- **Discrepancia de documentos**: `CHAT_DOCUMENTAL_EJECUCION.md` §3 pide registrar huecos en un PR propio; el prompt
  (que manda) los asigna a la fase 11. Se registran en el PR de esta fase y no hay otro PR abierto que toque
  `DOC_ORGANIZE_GAPS.md`.
- **Huecos nuevos**: G53–G66 (§2.4). Ninguno bloquea la fase 11.
- **PARIDAD.md**: el chat no existía en la web integrada; **sin fila** que marcar (se anota en TRACEABILITY).
- **Dependencias**: ninguna nueva (pypdfium2 pasa a `dev` con la versión bloqueada).

**Veredicto: `GO_CONDICIONAL`**

Condiciones:
1. **Corpus para la línea base**: la condición de cierre pide la línea base **medida**. Necesito la ruta local de una
   carpeta `Conversión/` (y su `cache.db`/`search.db`) fuera del repositorio. Sin ella, la fase se implementa y se mide
   solo sobre el corpus sintético, y la medición real queda pendiente (la fase no se cierra).
2. **Modelos OCR** para la prueba de integración del §2.6 (`DOW_MODELS_DIR`, o la imagen `backend-dev` con el volumen
   `/models`). Sin ellos queda escrita y sin ejecutar.
3. **Responsable de negocio** nombrado (requisito de entrada de la fase 11): confirmado por el usuario.
