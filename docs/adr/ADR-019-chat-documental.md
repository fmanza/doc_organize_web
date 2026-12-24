# ADR-019 — Chat documental

- **Estado**: Aceptado en las decisiones del §1 y en los contratos de la fase 12 (§7, web 3.9.0); **Propuesto** en los
  contratos de las fases 13 y 14 del §4 y en lo que depende de las decisiones de negocio del §6
- **Fecha**: 2026-12-04 (web 3.8.0, fase 11); fase 12 cerrada el 2026-12-05 (web 3.9.0)
- **Especificación**: [PROMPT_CHAT_DOCUMENTAL.md](../plan/PROMPT_CHAT_DOCUMENTAL.md) v1.5; justificación en
  [AUDITORIA_CHAT_DOCUMENTAL.md](../plan/AUDITORIA_CHAT_DOCUMENTAL.md)
- **Relacionados**: ADR-002 (jobs), ADR-005 (zonas de datos), ADR-008 (SSE), ADR-012 (ajustes), ADR-013 (tenants),
  ADR-014 (servicios de IA), ADR-017 (exclusión efectiva)

## Contexto

Se quiere que cualquier persona autorizada en un proyecto consulte su documentación desde una interfaz conversacional
con dos modos visibles, **Buscar sin IA** y **Responder con IA** (con fuentes comprobables), y que pueda guardar
asistentes y plantillas. La aplicación ya tiene autenticación, proyectos y tenants, ejecuciones con SSE, configuración
de IA de instancia, un visor de Markdown saneado y una búsqueda FTS5 por documento.

### Inventario (verificado en `develop` el 2026-12-04, web 3.7.3, doc_organize 2.15.2)

| Área | Lo que hay | Lo que falta para el chat |
|---|---|---|
| Búsqueda | FTS5 por documento en `/data/projects/<id>/search.db`, solo `Conversión/`, palabras con prefijo y todas obligatorias, tope de 5 s | Pasajes, frase y código exactos, generaciones. **Arreglado en la fase 11**: exclusión efectiva, truncados marcados y estado del índice |
| Conversión | JSON con `chunks[]` (`text`, `headings`, `page_numbers`, `captions`, `image_descriptions`) y Markdown de Docling | Identidad y tipo de fragmento, tablas con cabecera, descripciones separadas, versión del formato, inventario de páginas (G53–G57, G62) |
| Escaneo | OCR por página desde 2.15.1 (G51) | Detectar los mixtos convertidos antes (cobertura desconocida) |
| IA | `LlmClient` (`complete_json`, herramientas, `embed`), `AgentRunner`, configuración de instancia, `ai_usage` | Tarea `answer` (G63), respuesta fundamentada (G64), capacidades del modelo (G65), clasificación de destino |
| Permisos | Tenant + miembro (`owner`/`editor`/`viewer`) o `projects.all`; sin ACL por documento | — (el chat se apoya en el modelo actual) |
| Ejecuciones | Colas `cpu`/`gpu`, un subproceso por job, un escritor por proyecto, SSE que sondea `run_events` | Cola `chat` sin bloqueo de escritura, idempotencia de turnos |
| Visor | `marked` + DOMPurify, sin imágenes externas | Enlaces externos no clicables, ancla por título y resaltado de cita |
| Evaluación | Conjunto de oro de clasificación | Conjunto de consultas y arnés de recuperación (**fase 11**: `app/domain/search/evaluation.py`) |

## Decisión

### 1. Decisiones tomadas (§3.1 del prompt)

1. **Chat integrado** en la aplicación, reutilizando autenticación, proyectos, ejecuciones, IA y visor.
2. **Modo sin IA = lectura síncrona acotada en la API**, como `/search`: sin job, sin cola, sin ninguna llamada a
   modelos (puerta 2 del §17, comprobada con un contador de llamadas).
3. **Modo con IA = run en una cola nueva `chat`**, atendida por `worker-chat` (sin Docling, concurrencia y timeouts
   propios, sin bloqueo de escritura del proyecto). Se amplía `DOW_WORKER_QUEUES` y compose. Un turno no espera detrás
   de un escaneo.
4. **Entrega por eventos de fase** (`scope`, `retrieve`, `generate`, `validate`, `end`) sobre `run_events`; la
   respuesta final ya validada. El streaming de texto es de la fase 15.
5. **Índice de pasajes propio de la web**, FTS5 por proyecto y por generación, que absorbe a `search.db`: no habrá dos
   búsquedas divergentes.
6. **Contrato de respuesta con afirmaciones y cita literal** comprobada en el servidor (§9 del prompt).
7. **Conversaciones privadas del usuario**, ligadas a un único proyecto que no cambia; el `owner` no las ve.
8. **Persistencia**: conversaciones, turnos, referencias y asistentes en `config.db` (Alembic); el índice de pasajes,
   reconstruible, en el estado local del proyecto.
9. **Sin framework de agentes, base vectorial, MCP, GraphRAG ni microservicios** salvo necesidad medida en la fase 15.

### 2. Fases

Las fases 11–15 están en el [ROADMAP](../plan/ROADMAP.md#chat-documental). La fase 11 entrega este ADR, los huecos
G53–G66 de [DOC_ORGANIZE_GAPS.md](../plan/DOC_ORGANIZE_GAPS.md), los arreglos previos de `/search`, la medición y el
arnés.

### 3. Arreglos previos de `/search` (fase 11, implementados)

- **Exclusión efectiva al consultar** (ADR-017): `search.db` pasa al esquema 2 y guarda por documento el
  `source_path` relativo del JSON hermano (en NFC). La API construye `OutputExclusion` con la exclusión efectiva del
  proyecto y la registra como función SQLite dentro del `WHERE`: total, página y recuento de truncados salen ya
  filtrados. No se dice cuántos documentos quedan ocultos. Sin JSON o con `source_path` absoluto (doc_organize
  < 0.12.0) se usa la ruta del `.md`: los prefijos de carpeta funcionan, pero un patrón con extensión puede no aplicarse
  (modo degradado, contado en la medición).
- **Truncado marcado**: se lee `MAX_INDEXED_CHARS + 1`; cada resultado lleva `truncated` y la página
  `truncated_total`.
- **Estado del índice**: `index_status` `ready`, `missing` (no existe o esquema anterior: hay que reindexar) o
  `building` (primera pasada sin terminar, bloqueo o cambio de esquema). La interfaz ya no lo confunde con «sin
  resultados».
- El cambio de esquema reconstruye el índice en la siguiente indexación (escaneo o run `search_index`), como antes.

### 4. Contratos propuestos (se cierran en el PLAN de cada fase)

**Índice de pasajes (fase 12)** — `/data/projects/<id>/passages/<gen>.db` con un puntero atómico
(`passages/current`); una consulta usa una sola generación y la registra en el turno; una reconstrucción fallida deja
la anterior. Tabla `passages` (FTS5 `unicode61 remove_diacritics 2` y, para títulos, rutas y códigos, `trigram` si la
medición lo permite) con: `passage_id` (id de la librería u ordinal + huella), `document` (salida), `source` (en NFC),
`content_hash`, `kind` (`text`, `table`, `generated`, `index`, `repeated`), `section` (racha de título), `ordinal`,
`page_numbers`, `context_key` y metadatos de ámbito; tabla `documents` con versión del formato y del conversor
(«desconocida» en JSON antiguos), cobertura de páginas y motivo de no indexado. Versionado de extracción, pasajes,
metadatos, redacción y esquema: cualquier cambio exige generación nueva.

**Entidades en `config.db` (fases 12–14)**:

| Tabla | Campos principales | Al borrar |
|---|---|---|
| `conversations` | `project_id`, `owner_id`, título, estado, fechas | proyecto o usuario: cascada |
| `chat_turns` | `conversation_id`, `seq`, modo, ámbito (JSON), asistente y versión, `run_id`, estado, contenido tipado, generación, `client_turn_id` único por conversación | conversación: cascada |
| `chat_turn_sources` | `turn_id`, `source_id` (`S1…`), documento, localizador, cita (≤ 300), huella, estado | turno: cascada |
| `assistants` / `assistant_versions` | ámbito (personal/proyecto), propietario, estado, versión inmutable al publicar | usuario: los de proyecto pasan a otro responsable o se archivan (ADR-016) |

**API** (`/api/v1`, RFC 9457, paginación `limit/offset`):

- `GET/POST /projects/{id}/conversations`, `GET/PATCH/DELETE …/conversations/{cid}`.
- `GET/POST …/conversations/{cid}/turns` (con `Idempotency-Key` o `client_turn_id`). Sin IA: respuesta síncrona con
  resultados; con IA: `202` con el `run_id` y progreso por el SSE existente `/runs/{id}/events`.
- `GET/POST /projects/{id}/assistants` y sus versiones (fase 14).
- Códigos de error: `chat_disabled`, `chat_ai_disabled`, `chat_turn_active` (409), `chat_model_incompatible`,
  `chat_scope_empty`, `chat_index_unavailable`, `search_too_broad`.

**Eventos de fase** (`run_events`, `schema_version`, orden por `seq`, `Last-Event-ID`): `scope`, `retrieve`,
`generate`, `validate`, `end`.

**Política de destino (fase 13)**: el admin clasifica cada modelo y tarea como `local` o `externo`; el proyecto admite
unos destinos; la política cubre embeddings, reordenación, generación, resúmenes y evaluadores; ningún respaldo cambia
de destino. Se aprobará como enmienda de ADR-014 (o ADR-020) en la fase 13. Mientras tanto, modo IA deshabilitado.

### 5. Línea base y umbrales (§3.2 y §8.1)

Medidos con `backend/scripts/measure_chat_baseline.py` (solo cifras agregadas) el 2026-12-04:

- **Corpus sintético** de los tests (10 documentos, 27 fragmentos): comprueba el método. Recall@1/@5/@10 = 1,0 en las 9
  consultas con respuesta y ningún resultado en la consulta sin respuesta.
- **Corpus real** (el privado del §2.5, en una carpeta de red; `--build-index`, índice temporal local): 213 documentos
  (107 PDF, 61 DOCX, 39 PPTX, 5 XLSX, 1 JPG), todos con JSON relativo y ninguno antiguo. Repite el §2.5: 59 649
  fragmentos (mediana 127 por documento), longitud p5 = 5, p50 = 109, p95 = 956 y máximo 62 095 caracteres; 31,3 % por
  debajo de 40 y 175 por encima de 8 000 (121 XLSX, 48 PDF, 4 DOCX, 2 PPTX); 94,3 % con un solo título y 2,7 % sin
  ninguno; `page_numbers` en el 100 % de PDF, PPTX, XLSX e imagen y en ningún DOCX; 28 nombres en NFD.

| Medida (corpus real) | Valor |
|---|---|
| Secciones (rachas de un mismo título) | 11 570; p50 = 555, p95 = 4 289 caracteres, máximo 1 223 904 |
| Tablas en tripletas | 2 560 fragmentos en 170 documentos |
| Correspondencia literal JSON↔Markdown | 93,2 % (fallos: 2 559 tablas en tripletas, 1 493 otros) |
| Descripciones automáticas de imagen | 936, **todas dentro de `text`**; en inglés según la heurística del script, que es más gruesa que la del §2.5 (81 %) |
| Marcadores sin texto | 292 `<!-- image -->`, 0 `<!-- formula -->` (el §2.5 contó 36 fórmulas con otro criterio) |
| Texto repetido (> 30 caracteres) | ≥ 3: 31,5 % de documentos / 5,3 % de fragmentos; **≥ 5: 24,4 % / 4,3 %**; ≥ 10: 13,6 % / 3,5 % |
| Índices con puntos guía | 0 detectados: en tripletas las guías no acaban línea; la heurística se rehace en la fase 12 o con `labels` (G55) |
| `search.db` esquema 2 | 31,6 MB para 213 documentos (≈ 148 kB por documento; ≈ 15 GB a 100 000), construido en 21 s desde la red |
| Truncados / no indexados | **2 truncados** (> 2 000 000 caracteres), 0 salidas sin indexar |
| Latencia de `search()` (60 términos del vocabulario por frecuencia y 20 pares) | p50 41–77 ms, p95 79–105 ms; ninguna «demasiado amplia» |
| Trigram | Títulos y rutas: 124 kB en total. Cuerpos: 321 kB por documento (≈ 32 GB a 100 000): **descartado para cuerpos** |

| Umbral | Valor fijado | Origen |
|---|---|---|
| Tope de ventana de pasaje | **768 tokens** (≈ 3 000 caracteres) | Menor candidato ≥ punto medio entre p50 y p95 de las secciones reales (555 y 4 289 caracteres → ≈ 605 tokens) |
| Texto repetido | **> 30 caracteres y ≥ 5 apariciones** por documento | Medido: 24,4 % de documentos y 4,3 % de fragmentos, entre los vecinos 3 y 10 |
| Fragmento corto (fusión) | < 40 caracteres | 31,3 % de los fragmentos |
| Fragmento enorme (partición por filas o párrafos) | > 8 000 caracteres | 175 fragmentos, casi todos tablas |
| Trigram | Solo títulos, rutas y referencias | Coste medido de los cuerpos |

**§2.6 reproducido** con el wheel de `uv.lock` (`tests/integration/test_pdf_coverage_real.py`, 2026-12-04):
doc_organize 2.15.2, Docling 2.142.0, docling-core 2.104.0, RapidOCR 3.10.0, ONNX Runtime 1.31.0. Los cinco casos
pasan: el nativo (con y sin imágenes) conserva los dos códigos en su página; el escaneado sin OCR queda en cero
fragmentos con `success`; con OCR recupera las dos páginas; y el **mixto automático recupera la página escaneada**
(G51), que en el §2.6 original se perdía. El caso de OCR explícito en el conversor no es alcanzable desde la web y lo
cubre la librería.

**Recall de partida de `/search`** (2026-12-04): 46 consultas etiquetadas sobre el corpus real (42 con respuesta, 4
sin ella; 12 reservadas, `held_out`), guardadas fuera del repositorio. Las etiquetó un asistente de IA buscando todas
las fuentes de cada respuesta en el corpus, y **las revisó una persona** (§17) consulta a consulta con estos criterios:
- **Versiones:** solo la versión vigente de un documento cuenta como acierto. Las anteriores van en
  `superseded_sources`, y el informe cuenta cuántas veces una de ellas sale por delante de la vigente.
- **Normas y guías externas:** cuentan también cuando la pregunta habla de la empresa.
- **Duplicados:** todas las copias de un mismo documento cuentan.
- **Descripciones automáticas de imagen:** se mantienen como respondibles, para comprobar que el chat las marca.

La revisión añadió fuentes internas o guías que se habían pasado en cinco consultas y dejó cinco con versiones
anteriores.

| Métrica | Etiquetas revisadas (después del hotfix) | Primera medición, sin revisar |
|---|---|---|
| Recall@1 / @5 / @10 | 0,39 / 0,60 / 0,60 | 0,40 / 0,60 / 0,60 |
| nDCG@10 · MRR | 0,56 · 0,60 | 0,56 · 0,59 |
| Por tipo de consulta (recall@10) | palabras clave 0,86 (20) · **preguntas naturales 0,18** (17) · códigos 0,92 (3) · inglés 1,0 (3) · descripción automática 1,0 (2) | palabras clave 0,85 · naturales 0,18 · códigos 1,0 |
| Por forma del documento (recall@10) | tablas de hoja de cálculo 0 (2) · PPTX 0 (2) · NFD 0 (2): las seis son preguntas naturales, así que aún no se distingue el efecto de la forma del de la pregunta | igual |
| Versión anterior por delante de la vigente | 2 de 5 | — |
| Sin respuesta con resultados | 1 de 4 | 1 de 4 |
| Latencia (evaluación) | p50 0,08 s · p95 0,13 s | p50 0,15 s · **p95 4,9 s** (antes del hotfix) |

Lecturas para la fase 12:

1. **Las preguntas naturales casi no encuentran nada** porque `match_query` exige todas las palabras: con palabras
   vacías y verbos («¿Qué se hace cuando…?») ningún documento las contiene todas. El índice de pasajes debe ignorar
   las palabras vacías y ordenar por BM25 sin exigirlas todas (con frase y código exactos aparte).
2. **El tope de 5 s no se cumple**: en una comprobación local, 4 de 46 consultas tardaron entre 5,4 y 9,7 s sin dar
   `search_too_broad`. Las palabras vacías con prefijo (`"de"*`, `"la"*`) casan con casi todo, y `snippet()` sobre
   documentos de hasta 2 000 000 caracteres es una sola llamada que el manejador de progreso no puede interrumpir. Los
   pasajes pequeños de la fase 12 y quitar las palabras vacías lo resuelven.
   **Corregido con un hotfix en la misma 3.8.0.** La causa medida es que `count` y `ORDER BY rank` tardan menos de
   0,1 s, mientras que cada `snippet()` cuesta hasta 3,8 s: su coste crece con el cuadrado de las apariciones de los
   términos en el documento. El fragmento se calcula ahora fila a fila: solo marca las palabras de 4 o más letras (si
   no hay ninguna, las palabras exactas sin prefijo) y tiene un presupuesto de 2 s (`SNIPPET_SECONDS`) dentro del tope
   de 5 s; los resultados que no llegan salen sin fragmento.
   Tras el hotfix, sobre las 46 consultas más 5 hechas solo de palabras vacías: mediana 0,08 s y máximo 3,0 s. Las 46
   consultas etiquetadas tardan menos de 0,5 s y todas sus filas tienen fragmento. El recall no cambia: el orden y el
   total son los mismos.
3. Las descripciones automáticas se encuentran (recall 1,0), y por eso el chat debe marcarlas (`generated`): las dos
   consultas de prueba buscan textos que solo existen en descripciones inventadas por el modelo de descripción.
4. **Las versiones antiguas compiten con las vigentes**: en 2 de las 5 consultas con versiones etiquetadas, la anterior
   sale por delante. La recuperación de la fase 12 necesita saber qué documentos son versiones de otro y preferir el
   vigente, o al menos avisar de que hay varias versiones.

Para el recuento de no indexados por estado de conversión hacen falta los `cache.db` del proyecto (`--cache-db`), que
están en el estado local de la aplicación, no en la carpeta de salidas.

### 6. Decisiones de negocio pendientes (§3.3) y valores mientras tanto

| Decisión | Valor mientras no se decida |
|---|---|
| Retención de conversaciones | Ajuste administrable sin valor inventado; al salir del proyecto, 404 inmediato |
| Contenido a modelos externos | Modo IA deshabilitado hasta clasificar un modelo y que el proyecto admita su destino |
| Cuotas | Solo límites técnicos (un turno activo por conversación, concurrencia por usuario, presupuesto por turno) |
| Cita literal en el historial | Guardarla (≤ 300 caracteres) con la misma ocultación que el mensaje |
| Ámbito «todos los convertidos» | Solo como ámbito explícito, nunca como respaldo silencioso |
| Documentos con licencia | Carpetas «sin IA externa» del `owner`; hasta decidirlo, ningún proyecto admite destinos externos |

### 7. Fase 12 (web 3.9.0): «Buscar sin IA», implementado y medido

Decisiones del PLAN de la fase (`.ai/sessions/2026-12-04-chat-fase12/PLAN.md`), aprobadas el 2026-12-04:

| # | Decisión |
|---|---|
| D1 | `chat_enabled` (ajuste administrable, ADR-012) activado por omisión: el modo sin IA no envía nada fuera |
| D2 | El Markdown sin JSON **no se indexa** (motivo `no_json`): sin fragmentos no hay sección, páginas ni tipo |
| D3 | `chat_retention_days` = 0 (no se purga) con la purga diaria ya implementada en el worker |
| D4 | Ámbito por omisión: contexto organizado y versiones vigentes; «Todos los convertidos» solo si se elige |
| D5 | Umbrales de cierre: Recall@10 en `dev` ≥ 0,70, preguntas naturales ≥ 0,50 y p95 ≤ 1 s |

**Contratos cerrados** (los del §4 de la fase 12, con estos ajustes):

- **Índice de pasajes**: `/data/projects/<id>/passages/g<ns>.db` con puntero `current` (`os.replace`) y marca
  `building`; FTS5 `passages(title, section, body)` con `unicode61 remove_diacritics 2` y pesos BM25 (3; 1,5; 1), y
  una tabla `titles` *trigram* solo con título y salida normalizados como código (`code_key`). Las palabras son
  opcionales (`OR` sin palabras vacías, prefijo desde 4 letras); frases y códigos son obligatorios y los códigos casan
  también en títulos y rutas. La visibilidad (carpeta, exclusión efectiva, contexto y versiones) se aplica en la
  consulta con una función SQLite, y el mismo filtro da el resumen de cobertura por motivo.
- **Tablas** (adaptación de la regla del §8.1): en el corpus real el Markdown tiene más tablas que el JSON en 142 de 171
  documentos con tripletas, y los valores de celda no se pueden recortar con fiabilidad. La asociación tripletas ↔
  tabla del Markdown exige el **orden** y que las palabras casen en los dos sentidos (≥ 90 % del fragmento en la tabla
  y ≥ 60 % de la tabla en el fragmento); si es ambigua, el fragmento queda como «tabla sin estructura».
- **Cobertura de PDF** (rodeo de G53): el worker cuenta las páginas del original con pypdfium2 bajo el cerrojo de
  Docling (G67) y las compara con `page_numbers`; sin original o sin coincidencia, «cobertura desconocida».
- **Entidades**: `conversations`, `chat_turns` y `chat_turn_sources` (migración 3003) como en el §4, sin `run_id` ni
  asistente hasta las fases 13 y 14. Turnos síncronos e idempotentes por `client_turn_id`; las conversaciones son
  privadas (404 para cualquier otro usuario, también el propietario del proyecto); cada turno guarda su ámbito y la
  huella de la exclusión, y al leerse se revalida: fuente excluida o fuera del proyecto → turno `restricted`; pasaje
  con otra huella → fuente `changed`; documento ausente → `unavailable`; recuento o listado con otra exclusión →
  `restricted`.
- **API**: la del §4 sin IA, más `GET …/turns/{tid}/items` (otra página de un listado), `GET /projects/{id}/chat/scope`
  (opciones del ámbito y estado del índice), `GET /projects/{id}/outputs/image` (imagen normalizada, G59) y
  `GET /projects/{id}/outputs/annotations` (descripciones de imagen para el visor). Códigos: `chat_disabled`,
  `chat_scope_empty`, `chat_index_unavailable`, `conversation_not_found`, `turn_not_found`, `chat_text_required` y
  `search_too_broad`. `/search` mantiene su contrato y usa el índice de pasajes.
- **Garantía sin IA**: las pruebas de la API comprueban que el cliente de modelos simulado no recibe ninguna petición.

**Medición de cierre** (2026-12-05, repetida tras corregir el título de cada documento (primer encabezado del
Markdown, como en la 3.8.0; antes de la corrección: `held_out` 0,933 y 1 de 5 versiones por delante); `measure_chat_baseline.py --engine passages`, mismas 46 consultas revisadas del
§5, sin ajustar nada a las `held_out`; índice temporal local construido desde la carpeta de red):

| Medida | Fase 11 (`search.db`) | Fase 12 (pasajes) | Umbral D5 |
|---|---|---|---|
| Recall@10 `dev` / `held_out` / todas | — / — / 0,60 | **0,886 / 0,911 / 0,892** | `dev` ≥ 0,70 |
| Recall@1 / @5 (todas) · MRR | 0,39 / 0,60 · 0,60 | 0,56 / 0,79 · 0,78 | — |
| Preguntas naturales (recall@10) | 0,18 | **0,82** | ≥ 0,50 |
| Códigos · palabras clave (recall@10) | 0,92 · 0,86 | 0,92 · 0,95 | — |
| Tablas de hoja · PPTX · NFD (recall@10) | 0 · 0 · 0 | 1,0 · 1,0 · 1,0 | — |
| Latencia de la evaluación (p50 · p95) | 0,08 s · 0,13 s | 0,04 s · **0,12 s** | p95 ≤ 1 s |
| Índice | 31,6 MB (≈ 148 kB/doc) | 53,4 MB, 20 038 pasajes (≈ 251 kB/doc; ≈ 25 GB a 100 000) | — |
| Construcción desde la red | 21 s | 33 s | — |
| Truncados · cobertura desconocida · no indexados | 2 · — · 0 | 2 · 107 · 0 | — |
| Versión anterior por delante de la vigente | 2 de 5 | 2 de 5 (sin filtro de versiones) | — |
| Consultas sin respuesta con resultados | 1 de 4 | 4 de 4 | — |

Lecturas:

1. Los tres umbrales se cumplen con margen. Las preguntas naturales pasan de 0,18 a 0,82 al no exigir todas las
   palabras y ordenar por BM25 sobre pasajes.
2. **Las consultas sin respuesta siempre traen algo**: con palabras opcionales, alguna casa en algún pasaje. Es lo
   esperado sin IA, y por eso la interfaz presenta resultados (no respuestas) y nunca equipara «sin coincidencias» con
   «no existe». La abstención es trabajo de la fase 13, con la validación de citas.
3. La versión anterior por delante se mide sin ámbito; en el chat el ámbito por omisión (vigentes) oculta las versiones
   que el contexto marca como sustituidas.
4. La cobertura desconocida (107 de 213) son los PDF cuyo original no se lee desde la carpeta de salidas en la medición;
   en el worker, con el original accesible por el resolvedor, solo quedan los que no coinciden.
5. El índice ocupa ≈ 1,7 veces el de la fase 11: a 100 000 documentos, ≈ 25 GB en el volumen `data` (zona local de
   ADR-005). Hay que tenerlo en cuenta al dimensionar ese volumen, y volver a medirlo en la fase 15 si se añaden
   vectores.

La búsqueda por documento de la fase 11 (`app/domain/search/index.py`) y la comparación con ella en el script de
medición se retiraron después (§14): el resultado es la tabla de arriba. Los `search.db` antiguos del volumen `data` se
borran al construir el índice de pasajes.

### 8. Fase 13 (web 3.10.0): «Responder con IA», implementado y medido

Decisiones del PLAN de la fase (`.ai/sessions/2026-12-05-chat-fase13/PLAN.md`), aprobadas el 2026-12-05: destino de la
IA por tarea y proyecto (D1, [ADR-020](ADR-020-destino-de-la-ia.md)); presupuestos por turno (D2: 12 pasajes, 12 000
tokens de contexto, 2 048 de salida, 6 llamadas y 180 s); cita literal guardada con el turno y revalidada (D3);
umbrales fijados antes de medir (D4); y resumen y comparación en la fase (D5).

**Cambios de alcance tras medir** (aprobados por el mantenedor el 2026-12-06):

- **Prompt `answer_v2`**: con `answer_v1`, la regla «si las fuentes no responden, `no_evidence`» hacía que los modelos
  locales probados (`qwen3.5:9b` y `qwen2.5` 7B) se abstuvieran aunque la fuente esperada estuviera en el contexto y
  la vieran (0 respuestas de 46). `answer_v2` responde con lo que digan las fuentes, aunque sea en parte, y reserva
  `no_evidence` para cuando ninguna trata lo preguntado.
- **Esquema acotado**: el esquema enviado limita a 8 afirmaciones y 2 citas por afirmación. El modelo ignoraba el
  límite escrito en el prompt y la salida se cortaba en el tope de 2 048 tokens, con el JSON incompleto.
- **Modelo de la medición**: el previsto era un modelo de 27B, que no cabe en la GPU de 8 GB del equipo de medición
  (casi todo en CPU, sin respuesta en 300 s). Se midió con `qwen3.5:9b`, contexto de 32 768 tokens y sin razonamiento
  (`think: false`), clasificado como `local`.

**Medición de cierre** (2026-12-06, `measure_chat_answers.py`, mismas 46 consultas del §5, 10 `held_out`, sin ajustar
nada a las `held_out`; índice temporal local construido desde la carpeta de red):

| Medida | `answer_v1` | `answer_v2` (todas · `dev` · `held_out`) | Umbral D4 |
|---|---|---|---|
| Citas inválidas publicadas | 0 | **0** · 0 · 0 | 0 |
| Abstención en consultas sin respuesta | 1,0 (se abstiene siempre) | **0,75** · 1,0 · 0,0 (1 consulta) | ≥ 0,75 |
| Fuentes esperadas citadas | 0,04 | **0,55** · 0,57 · 0,50 | ≥ 0,70 |
| Afirmaciones retiradas o rebajadas | 0,09 | **0,25** · 0,27 · 0,19 | ≤ 0,20 |
| Estados (todas) | 31 `no_evidence`, 9 error, 6 aclaración | 42 `partial`, 3 `no_evidence`, 1 error | — |
| Latencia por turno (p50 · p95) | — | 55 s · 79 s | registrada |
| Llamadas · reintentos de validación | 50 · 3 | 80 · 34 | — |

Lecturas:

1. **La garantía de la puerta 3 se cumple**: ninguna cita inválida llega a publicarse; lo que no supera la validación
   se retira o se rebaja a inferencia.
2. **Lo que no se alcanza es la calidad del modelo pequeño, no la recuperación**: la recuperación de la fase 12 da
   recall@10 0,89 y el documento esperado llega al contexto, pero el modelo de 9B cita otros pasajes (0,55) y una de
   cada cuatro afirmaciones no supera la validación literal.
3. Todas las respuestas son `partial` y ninguna `complete` porque el corpus tiene avisos de cobertura (truncados y
   cobertura desconocida): es la puerta 4, no un fallo.
4. `held_out` se comporta como `dev`: el ajuste del prompt no está sobreajustado a las consultas de desarrollo.

**Medición con un modelo mayor** (2026-12-06, tras publicar la 3.10.0): `gpt-4.1` por GitHub Copilot
(`github_copilot/gpt-4.1` en LiteLLM, destino `external` aceptado por el mantenedor), mismas 46 consultas, `answer_v2`:

| Medida | `qwen3.5:9b` (local) | `gpt-4.1` (todas · `dev` · `held_out`) | Umbral D4 |
|---|---|---|---|
| Citas inválidas publicadas | 0 | **0** · 0 · 0 | 0 |
| Abstención en consultas sin respuesta | 0,75 | **0,25** · 0,33 · 0,0 | ≥ 0,75 |
| Fuentes esperadas citadas | 0,55 | **0,58** · 0,59 · 0,56 | ≥ 0,70 |
| Afirmaciones retiradas o rebajadas | 0,25 | **0,19** · 0,19 · 0,17 | ≤ 0,20 |
| Estados (todas) | 42 `partial`, 3 `no_evidence`, 1 error | 45 `partial`, 1 `no_evidence`, 0 errores | — |
| Latencia por turno (p50 · p95) | 55 s · 79 s | 4 s · 8 s | registrada |

Lecturas:

5. Con un modelo mayor la validación retira menos afirmaciones (cumple el umbral) y no hay errores, pero **las fuentes
   esperadas citadas apenas cambian** (0,55 → 0,58). Con dos modelos tan distintos, el límite parece estar en lo que
   llega al contexto (12 pasajes con tope por documento, frente al recall@10 por documentos de la fase 12), no en el
   modelo. Sin verificar todavía.
6. **`gpt-4.1` responde 3 de las 4 consultas sin respuesta**: `answer_v2` («responde con lo que haya») le empuja a
   contestar con pasajes relacionados. Son solo 4 consultas, pero es el riesgo que la abstención debe evitar.
7. Claude Haiku 4.5 por Copilot no se pudo medir: ignora `response_format` y devuelve Markdown (hueco G71 en
   `DOC_ORGANIZE_GAPS.md`).

**Diagnóstico y prueba de `answer_v3`** (2026-12-06, descartado):

- **Contexto** (sin llamar al modelo, 42 consultas con respuesta y 69 fuentes esperadas): con 12 pasajes y 3 por
  documento llegan al contexto el 80 % de las fuentes esperadas; con 20 pasajes, el 83 %; con 30, el 87–88 %. Subir
  los tokens de contexto no cambia nada.
- **Por consulta** (`dev`, `gpt-4.1`, 51 fuentes esperadas): 30 citadas; 10 fuera del contexto, todas de preguntas
  naturales sobre documentos propios en las que la búsqueda trae guías externas parecidas; 8 en el contexto sin citar
  por ser copias o versiones de una fuente ya citada; 1 versión antigua citada (la medición no aplica el filtro de
  vigentes que sí aplica el ámbito por omisión del chat); 2 fallos del modelo.
- **`answer_v3`** (regla 6 contra responder con fuentes solo relacionadas; citar todas las copias y versiones, hasta 4
  citas por afirmación):

  | Medida (todas) | `qwen3.5:9b` v2 → v3 | `gpt-4.1` v2 → v3 |
  |---|---|---|
  | Abstención en consultas sin respuesta | 0,75 → 0,75 | 0,25 → 0,50 |
  | Fuentes esperadas citadas | 0,55 → 0,61 | 0,58 → 0,59 (`held_out` 0,56 → 0,50) |
  | Retiradas o rebajadas | 0,25 → 0,28 | 0,19 → 0,17 |

  La mejora en `dev` con `gpt-4.1` (fuentes citadas 0,59 → 0,63) no se sostiene en `held_out`, y con `qwen3.5:9b`
  empeoran las retiradas. Se descarta. Tampoco mejoran: 20 pasajes por turno (fuentes citadas 0,59 en `dev`) ni 1
  pasaje por documento (0,47: más documentos, pero muy poco de cada uno).

La revisión humana de una muestra de 10 respuestas prevista en D4 y lo demás pendiente se hicieron para la 3.11.0
(§9).

### 9. Web 3.11.0: recuperación por raíz y regla 6, medidas

Diagnóstico de las 10 fuentes esperadas que no llegaban a los 12 pasajes (`dev`): **2** por variantes de palabra
(«teletrabajar» no es prefijo de «teletrabajo») y **8** por el orden: el documento contiene los términos, pero BM25 con
`OR` lo deja entre el puesto 10 y el 68, por detrás de los que repiten palabras comunes.

Variantes medidas (fuentes esperadas en los 12 pasajes, `dev`, 51 fuentes):

| Variante | Cobertura |
|---|---|
| Actual (3.10.0) | 0,80 |
| Solo la raíz | 0,82 |
| Palabra **y** raíz (elegida) | 0,82 |
| Reordenar por términos distintos cubiertos | 0,75–0,78 |
| Reordenar con embeddings (`qwen3-embedding:0.6b`, RRF sobre 60 pasajes) | 0,86 |
| Igual con `bge-m3` | 0,84 |

- **Raíz** (`passages.text.stem`): se quita la terminación más larga de una lista fija del español dejando al menos
  4 letras, y cada palabra se busca **tal cual y por su raíz**, como prefijo. Buscar solo la raíz bajaba recall@10 de
  las consultas de normas de 0,95 a 0,83; con las dos formas, la exacta suma dos veces en BM25. Búsqueda sin IA en
  `dev`: recall@1 0,53 → 0,56, @5 0,77 → 0,79, @10 0,886 → 0,881, MRR 0,75 → 0,77. No hay que reindexar.
- **Embeddings**: +3 fuentes de 51 (cerca del ruido con 33 consultas) a cambio de unos 60 embeddings por turno y una
  dependencia más. Se aplaza a la fase 15 (búsqueda híbrida).
- **Regla 6 de `answer_v3`** («si las fuentes solo tratan temas relacionados, `no_evidence`»), con la raíz:

| Modelo y prompt | Abstención | Fuentes citadas | Retiradas o rebajadas |
|---|---|---|---|
| `gpt-4.1`, `answer_v2` (3.10.0) | 0,25 | 0,58 | 0,19 |
| `gpt-4.1`, regla 6 + raíz | 0,75 | 0,62 | 0,17 |
| `qwen3.5:9b`, `answer_v2` (3.10.0) | 0,75 | 0,55 | 0,25 |
| `qwen3.5:9b`, `answer_v2` + raíz | 0,75 | 0,52 | 0,26 |
| `qwen3.5:9b`, regla 6 + raíz | 0,75 | 0,55 | 0,29 |

  Con `gpt-4.1` cumple tres de los cuatro umbrales; con `qwen3.5:9b` no mejora la abstención y sube las retiradas.
  Con la regla acordada (publicar solo si no empeora con ninguno de los dos modelos) **no se publica**: la 3.11.0
  sigue con `answer_v2`. La diferencia entre modelos apunta a un prompt por modelo o familia, que no se decide aquí.
- **G71 en la web**: si el modelo no devuelve el JSON pedido (`AiResponseError`), el turno termina con
  `chat_model_incompatible` en vez de `ai_error`. Saltó una vez con `qwen3.5:9b` en la medición. Desde la web 3.13
  (doc_organize 3.1.0), la librería repite antes una vez con el esquema en el mensaje del sistema: un modelo que
  ignora `json_schema` pero lo sigue así responde (dos peticiones en el uso del turno), y uno que no
  (`AiStructuredOutputUnsupportedError`) queda en el log como `unsupported`.

**Revisión humana (D4)**, 2026-12-06: 10 respuestas de `qwen3.5:9b` con `answer_v2` y la raíz (8 respondibles, de
ellas una de `held_out`, y 2 sin respuesta en el corpus), revisadas por una persona contra los documentos; el detalle,
con las citas, está en el informe privado.

| Criterio | Resultado |
|---|---|
| Respuestas generadas (respondibles) | 7 de 8; 1 terminó en `chat_model_incompatible` (el modelo no devolvió el JSON) |
| Correctas según los documentos | 7 de 7 |
| Citas que apoyan su afirmación | 7 de 7 |
| Completas | 5 de 7: a una le faltan datos importantes de la fuente y otra no contrasta con un documento relacionado |
| Abstención en las consultas sin respuesta | 2 de 2 (`no_evidence`) |

Ninguna respuesta revisada afirma algo falso ni cita fuera de contexto: lo que falla es la **exhaustividad** (lo que
mide «fuentes esperadas citadas», 0,52–0,55) y, a veces, el formato con un modelo de 9B. Con esto se cierra el
pendiente del `GO_CONDICIONAL`; los dos umbrales no alcanzados con `qwen3.5:9b` siguen sin alcanzarse.

Siguiente paso: reordenación semántica o búsqueda híbrida (fase 15) para las 8 fuentes que pierde el orden, y decidir
si el prompt puede depender del modelo.

### 10. Fase 14 (web 3.11.0): asistentes y plantillas de pregunta

Decisiones aprobadas en el PLAN (`.ai/sessions/2026-12-06-chat-fase14/PLAN.md`):

| | Decisión |
|---|---|
| D1 | Los asistentes son **de cada proyecto** (personales o del proyecto): sus variables dependen de él y la revocación es la del proyecto. Llevarlos a otro proyecto es exportar e importar |
| D2 | Una sola tabla con `kind` (`assistant`/`template`); la plantilla es un asistente sin instrucciones |
| D3 | Los **iniciales** (buscar evidencias, resumir documento, comparar versiones) viven en el código, de solo lectura y con versión; se duplican para cambiarlos |
| D4 | Borrar un asistente que algún turno usó lo **archiva**; solo se borra si nunca se usó |
| D5 | Las instrucciones van en el **mensaje de usuario**, delimitadas (`<<<…>>>`) y por debajo de las reglas del sistema, que no se pueden cambiar |

Contrato: `assistants` (proyecto, dueño, `kind`, `scope` personal/proyecto, `status`, `lock_version`, versión
publicada actual) y `assistant_versions` (contenido inmutable una vez publicado; un borrador como mucho), migración
`3005`, y `chat_turns.assistant_version_id` (`SET NULL`). `TurnCreate.assistant = {ref, version, variables}`: el
servidor comprueba que la versión está publicada y no archivada, que la operación coincide y las variables (tipo,
longitud, opciones, dominios del contexto, documentos sin rutas absolutas ni `..`), rellena la plantilla sin evaluar
nada más y guarda en `request.assistant` el nombre, la versión, los valores y las instrucciones.

Garantías (pruebas en `tests/unit/test_assistant_spec.py` y `tests/api/test_chat_assistants.py`):

- **No amplía nada**: ámbito, permisos, carpetas sin IA externa y límites de la instancia se aplican igual; el máximo
  de pasajes del asistente es `min(instancia, asistente)`.
- **Inyección**: unas instrucciones hostiles («ignora las reglas») quedan dentro del delimitador, nunca en el mensaje
  de sistema; las reglas de citas, abstención y validación del servidor no dependen de ellas.
- **Visibilidad**: personales solo para su dueño; los del proyecto, publicados para todos los miembros y en borrador
  solo para quien los gestiona (editor, owner); 404 uniforme fuera de eso.
- **Importación**: ≤ 64 KiB, `format`/`schema_version` exactos, campos extra rechazados, sin HTML; crea siempre un
  borrador personal.
- **Usuario borrado**: los personales se borran con él; los del proyecto pasan a un owner (o, si no hay, a otro miembro,
  archivados).

Sin cambios en doc_organize ni huecos nuevos.

### 11. Fase 15 (web 3.12.0), iteración 1: reordenación con embeddings

Primer candidato de la fase 15 (§9: 8 fuentes esperadas se pierden por el orden de BM25). Decisiones (sesión
`.ai/sessions/2026-12-06-chat-fase15/`):

- **D1** Solo en las preguntas con IA; la búsqueda sin IA sigue siendo BM25 (determinista, sin llamadas).
- **D2** BM25 trae `chat_ai_rerank_candidates` pasajes (60), con el mismo corte por documento; se embeben la pregunta y
  los pasajes y se combinan los dos órdenes con RRF (k = 60). Después, el tope de pasajes del turno.
- **D3** Ajustes de instancia `chat_ai_rerank` (desactivado por defecto) y `chat_ai_rerank_candidates`; modelo y
  conexión de la tarea `embed`.
- **D4** Misma política de destino que `answer` (ADR-020), con el destino de `embed`: sin clasificar, o externo sin que
  el proyecto lo admita, no se envía nada (`rerank_unavailable`); con destino externo, los pasajes de carpetas «sin IA
  externa» no se embeben y solo cuentan por BM25.
- **D5** Caché de vectores (`EmbeddingIndex` de doc_organize 3.0.0) en el directorio de estado del proyecto (volumen
  `data`); hasta un 25 % del tiempo que le queda al turno (máx. 30 s); si falla, orden de BM25 (`rerank_failed`). El
  uso se registra como tarea `embed`.

**Puerta para activarlo por defecto** (fijada antes de medir): con `qwen3.5:9b` y `gpt-4.1`, cobertura de las
fuentes esperadas en los pasajes de `dev` ≥ 0,84 y `held_out` sin empeorar; fuentes citadas sin bajar; abstención y
retiradas sin empeorar; p95 de la recuperación ≤ 3 s con la caché llena.

**Resultado (2026-12-07, corpus real de 213 documentos, 46 consultas, embeddings `qwen3-embedding:0.6b` en Ollama):
no se cumple; queda desactivado por defecto.**

| Métrica | qwen BM25 | qwen reordenado | gpt-4.1 BM25 | gpt-4.1 reordenado |
|---|---|---|---|---|
| Fuentes esperadas en el contexto, `dev` | 0,80 | 0,86 | 0,82 | 0,86 |
| Fuentes esperadas en el contexto, `held_out` | 0,78 | 0,72 | 0,78 | 0,72 |
| Fuentes esperadas citadas (todas) | 0,52 | 0,65 | 0,64 | 0,62 |
| Retiradas o rebajadas (todas) | 0,27 | 0,27 | 0,13 | 0,21 |
| Abstención | 0,75 | 0,75 | 0,25 | 0,50 |
| p95 de la recuperación | 0,3 s | 7,0 s | 0,05 s | 1,7 s |

El contexto de `dev` supera 0,84 con ambos modelos y qwen cita más, pero `held_out` pierde una fuente de 18 con los
dos, gpt-4.1 cita algo menos y retira más, y con qwen la recuperación supera 3 s (caché vacía y la GPU de 8 GB
alternando el modelo de respuestas y el de embeddings). Se mantiene como opción del administrador; revisar con un
`held_out` mayor o un modelo de embeddings mejor.

### 12. Fase 15 (web 3.13.0), iteración 2: la respuesta mientras se escribe

El streaming de texto chocaba con la respuesta validada: el modelo escribe un JSON (`claims` con sus citas) que solo se
puede comprobar entero. Decisiones:

- **D1** doc_organize 3.4.0 añade `LlmClient.stream_json`: la misma petición y la misma escalera de formatos que
  `complete_json` (`json_schema` → `json_object` → esquema en el mensaje del sistema, G71), pero en streaming; entrega
  `LlmTextDelta` según llega y al final `LlmJsonEnd` con el valor ya validado. Si la respuesta no empieza por JSON se
  detecta en el primer carácter, antes de entregar nada, así que nunca hay que «retirar» texto mostrado.
- **D2** Solo la operación «Preguntar» (y su reintento de validación); resumir y comparar siguen sin streaming. La
  validación de citas, el reintento y lo que se guarda son los mismos que sin streaming.
- **D3** Lo que llega se lee con `parse_partial_json` (doc_organize 3.4.0) y se guarda **solo el texto de las
  afirmaciones** (hasta 50, de 2000 caracteres) en `chat_turns.draft` (migración `3006`), como mucho cada 0,5 s y solo
  si cambió; se vacía al guardar el resultado, al fallar o al cerrar el turno por el run.
- **D4** **Privacidad**: el borrador no va por los eventos del run (los ve cualquier miembro del proyecto) sino por
  `GET …/conversations/{cid}/turns/{tid}/draft`, con los mismos permisos que la conversación (404 a cualquier otro).
  La interfaz lo pide cada segundo mientras hay una pregunta en marcha y lo pinta como texto plano, sin referencias,
  con la marca **«Sin verificar»**; la respuesta validada lo sustituye al terminar.
- **D5** Ajuste de instancia `chat_ai_stream`, **activado por defecto**; `ChatAiOut.stream` lo da a la interfaz.

**Medición** (2026-12-07, `stream_json` contra el LiteLLM Proxy local, pregunta y fuentes sintéticas, una ejecución
por modelo): tiempo hasta el primer texto de una afirmación frente al total de la respuesta.

| Modelo | Primer texto | Respuesta completa |
|---|---|---|
| `qwen3.5:9b` (Ollama, local) | 9,9 s | 16,6 s |
| `gpt-4.1` (Copilot, externo) | 1,7 s | 2,3 s |

Con el modelo local, el usuario ve texto unos 7 s antes; con gpt-4.1 la ganancia es pequeña. Los dos aceptan
`stream: true` con `json_schema` estricto y entregan un JSON válido al final (gpt-4.1 ordena las claves
alfabéticamente: `citations` antes que `text`, así que el texto de cada afirmación aparece tras sus citas). Pendiente:
medirlo con el corpus real y preguntas largas (hecho para resumir y comparar en el §13).

### 13. Fase 15 (web 3.14.0), iteración 3: resumir y comparar mientras se escriben; triaje del resto

Aprobado el 2026-12-08 (`.ai/sessions/2026-12-08-chat-fase15-iter3/PLAN.md`). Amplía la D2 del §12:

- **D6** Resumir y comparar usan el mismo streaming que «Preguntar» (mismo ajuste `chat_ai_stream`, mismo endpoint
  privado, misma marca «Sin verificar»). Sin cambios en doc_organize, la base de datos ni la API.
- **D7** Un resumen se hace por partes: el borrador de cada parte va detrás del texto ya validado de las anteriores,
  así que lo escrito no desaparece al empezar la siguiente parte. Con más de 50 afirmaciones se muestran las últimas.

**Medición** (2026-12-08, documentos reales del corpus privado, troceo, partes y mensajes de la web con los ajustes
por defecto, `stream_json` contra el LiteLLM Proxy local, una ejecución por modelo): resumir una guía de 27 KB
(31 pasajes, 3 partes) y comparar dos versiones de un manual de 32 KB (12 fuentes).

| Modelo | Resumir: primer texto · total | Comparar: primer texto · total |
|---|---|---|
| `qwen3.5:9b` (Ollama, local, contexto 32 768) | 12,6 s · 118,0 s | 3,1 s · 32,3 s |
| `gpt-4.1` (Copilot, externo) | 1,8 s · 13,8 s | 1,0 s · 7,1 s |

Con el modelo local, el primer texto de un resumen llega casi dos minutos antes que la respuesta validada; en cada
parte siguiente, a unos 2,5 s de empezarla. Con el alias de Ollama sin contexto ampliado (4 096 tokens) la petición se
trunca y no hay JSON válido: el alias de respuestas necesita `num_ctx` ampliado, como ya exigía la fase 13.

**Triaje del resto de la fase 15** (con las cifras de la iteración 1, BM25, corpus real de 213 documentos y 46
consultas, `gpt-4.1`): llegan al contexto el **81 %** de las fuentes esperadas y se citan el **64 %** (umbral 0,70).
Es decir, unas 19 de cada 100 fuentes esperadas se pierden en la recuperación y otras 17 están en el contexto pero no
se citan (en el diagnóstico del §8, sobre todo copias o versiones de una fuente ya citada).

| Ampliación | Decisión |
|---|---|
| Agentes con `AgentRunner` | Siguiente candidata: una búsqueda iterativa (el agente reformula y vuelve a buscar) ataca la pérdida en la recuperación. Puerta: fuentes esperadas citadas ≥ 0,70 en `held_out` sin empeorar abstención ni retiradas, con su coste en llamadas y latencia |
| Análisis exhaustivo (todo el ámbito) | No se hace por ahora: con 213 documentos y unos 20 000 pasajes son cientos de llamadas por turno, fuera de los presupuestos D2 |
| Agent Skills (subconjunto) | Después de los agentes, si pasan su puerta |
| Compartir conversaciones en el tenant | Espera decisión de negocio: hoy son privadas (decisión 7) |
| Consulta visual de figuras | Viable: `gpt-4.1` (externo) y `qwen3.5:9b` (local) aceptan imágenes por el proxy (prueba del 2026-12-08); `qwen2.5` 7B las rechaza y `qwen3.8:27b` no respondió en la prueba. Falta decidir el destino de las imágenes (ADR-020) y medir |
| Reordenación con embeddings | Hecha y desactivada (§11); repetir con un `held_out` mayor o un modelo de embeddings mejor |

**Mejoras simples de F1** (2026-12-10; `dev` de 47 consultas y `held_out` de 21 escritas antes de buscar, `gpt-4.1`,
3 pasadas por cifra por el ruido de unas 0,08 entre pasadas). Ninguna pasa su puerta; los ajustes quedan con el
comportamiento anterior por omisión:

| Ajuste | Por omisión | Resultado |
|---|---|---|
| `chat_ai_per_document` | 3 | 2 o 4 pasajes por documento no mejora las fuentes que llegan en `dev` |
| `chat_ai_skip_copies` | desactivado | Saltar copias casi idénticas no mejora en `dev` |
| `chat_ai_rerank_k` | 60 | k=10 sube las fuentes que llegan en `dev` (0,73 → 0,77) pero no en `held_out` (0,69) |
| `chat_ai_max_passages` = 20 (ya existía) | 12 | Llegan más fuentes en `held_out` (0,69 → 0,76), pero en `dev` cita menos (0,52 → 0,49), retira más (0,22) y gasta un 63 % más de tokens |
| `chat_ai_prompt_version` = 3 | 2 | Se abstiene más en `dev` (0,40 → 0,60) pero deja sin responder 2 preguntas con respuesta y retira más (0,24) |

Un umbral de similitud para abstenerse no separa las preguntas con respuesta de las que no la tienen. Con 120
candidatos están todas las fuentes esperadas: lo que se pierde es el orden y el corte a 12 pasajes, y lo que más
falla es citar lo que sí llega. La siguiente candidata sigue siendo la búsqueda iterativa con agentes; queda pendiente
medir Sonnet cuando haya cuota.

**Modo agente de las preguntas (F2)** (2026-12-10, mismo `dev` y modelo, 3 pasadas). Ajuste `chat_ai_agent`
(desactivado), con `chat_ai_agent_max_steps` (4) y `chat_ai_agent_passages` (6): el modelo parte de las fuentes de
siempre y puede llamar a `buscar_pasajes(consulta, documento?)`, de solo lectura y dentro del ámbito del turno. Las
fuentes nuevas las numera el servidor, la respuesta llega por `finish` y pasa la misma validación de citas, y si el
agente no termina se responde como siempre. En `dev` llegan algo más de fuentes esperadas (0,73 → 0,76) y se abstiene
mejor (0,40 → 0,60), pero cita menos (0,52 → 0,46) y retira más (0,24), con +55 % de tokens y p95 de 12,4 s. **No pasa
su puerta**: queda desactivado, sin comprobar en `held_out`, para medirlo con un modelo mejor.

**Análisis exhaustivo (F3)** (2026-12-11, `gpt-4.1`, 2 pasadas). Ajuste `chat_analysis_enabled` (desactivado): «Analizar
todo…» estima antes (documentos, pasajes, llamadas, tokens) y recorre en la cola `analysis` (servicio `worker-analysis`)
todos los pasajes que casan con la petición, documento a documento, hasta 300 pasajes y 150 llamadas; une los elementos
de igual texto conservando sus citas y exporta CSV. Medido con 428 pasajes marcados por una persona en 4 peticiones y 2
de control. Con el prompt `analysis_v2` (extracción estricta) la cobertura media es 0,74–0,76 y la precisión 0,32
(puerta: ≥ 0,90 y ≥ 0,80), 0 citas inválidas publicadas, y la petición de control con pasajes candidatos devuelve 10–11
elementos que no existen. El modelo extrae menciones en vez de los elementos pedidos y el prompt no lo corrige. **No pasa
su puerta**: queda desactivado, para medirlo con un modelo mejor.

### 14. Web 3.22.0: medida de las citas, partes a la vez y limpieza

**Una medida más, no un chat mejor.** El diagnóstico del §8 ya decía que muchas fuentes esperadas que no se citan son
copias de otra que sí se cita. `measure_chat_answers.py` da ahora dos cifras, siempre juntas:

| Cifra | Qué cuenta | Uso |
|---|---|---|
| `expected_cited_recall` | La fuente esperada, citada tal cual | La de siempre. Se compara con el umbral de 0,70 y con las tablas de este ADR |
| `expected_cited_or_copy_recall` | Lo anterior, o citada una copia: comparten al menos el 80 % de los pasajes del documento más corto | Informativa, sin umbral |

- La segunda nunca es menor que la primera. Si sale más alta, **ha cambiado la forma de medir, no la calidad del chat**:
  las respuestas son las mismas. No se puede comparar con las cifras anteriores de este ADR.
- **Una versión distinta no es una copia**, aunque comparta casi todo el texto. Se excluyen las versiones anteriores
  etiquetadas en cada consulta (`superseded_sources`) y, con `--context-documents`, los grupos de versiones del
  contexto (`version_group`). Sin contexto, una versión sin etiquetar puede pasar por copia; el informe dice de dónde
  salen las versiones (`copy_versions`).
- Un documento muy corto contenido en otro más largo también cuenta como copia.
- **Sin medir todavía con el corpus real**: no hay ninguna cifra nueva que dar.

**Ampliar el conjunto de control.** Con 21 preguntas, una sola cambia el resultado casi 5 puntos. `heldout_labeling.py
template` crea un libro vacío para que una persona escriba y etiquete más (objetivo: 60 o más), con las instrucciones de
[Etiquetar preguntas de control](../guides/etiquetado_chat.md). Hasta tenerlo no se prueba un modelo específico de
reordenación.

**Partes a la vez.** Un resumen o un análisis pedía sus partes de una en una. `chat_ai_parallel_calls` (1 a 4, **1 por
defecto**) permite pedir varias:

- Los identificadores de fuente se reparten antes de lanzar: dos partes nunca comparten uno.
- Las llamadas se reservan antes de lanzar, dos por parte (generar y el reintento de validación), y lo no usado vuelve
  al total. Ninguna petición sale sin reserva, tampoco los reintentos de la librería.
- El resultado y el borrador salen en el orden de las partes, no en el que acaban.
- Si una parte falla, no se lanzan más y se espera a las que están en marcha para contar su uso. Cancelar tampoco corta
  una petición ya enviada, como en serie.

**Puerta para activarlo**: con el proveedor real, un resumen largo tarda al menos un 30 % menos y la calidad no baja.
**Sin medir**: solo está probado con un modelo simulado, que no dice nada de los tiempos ni de los límites de peticiones
de un proveedor. Con un modelo local en una sola GPU puede no haber ganancia.

## Alternativas descartadas

- **Producto externo de chat o RAG** (servidor aparte con su propia autenticación): duplica permisos, tenants,
  exclusiones y auditoría; solo se estudiaría con ventajas medidas y una decisión de negocio.
- **Base vectorial desde el principio**: el §2.5 muestra que el problema inicial es la granularidad y el tipo de los
  pasajes, no la semántica; 100 000 × 100 × 1 024 × 4 bytes ≈ 41 GB por proyecto sin medir el beneficio. Va a la fase 15
  por orden de coste (§8.3 del prompt).
- **Reutilizar los vectores de clasificación**: un vector por extracto de documento, en el destino (puede ser de red) y
  cargados enteros en memoria; no sirven para recuperar pasajes.
- **Turnos con IA en las colas `cpu`/`gpu`**: esperarían detrás de un escaneo y tomarían el bloqueo de escritura.
- **Streaming de tokens desde la primera versión**: complica validación, accesibilidad y cancelación sin medir antes
  el tiempo hasta la respuesta.

## Consecuencias

- `search.db` se reconstruye al desplegar la 3.8.0 (esquema 2): hasta el siguiente escaneo o «Actualizar la
  búsqueda», la página de búsqueda dice que el índice no está preparado. Volver a la 3.7.x lo vuelve a reconstruir.
- Los huecos G53–G66 se piden en el repositorio de doc_organize con su propio flujo; la web usa los rodeos indicados.
- La fase 12 parte de un arnés y un corpus sintético ya probados; la línea base real queda como condición de cierre
  pendiente de la fase 11.
- La 3.9.0 rehace la búsqueda sobre el índice de pasajes en el siguiente escaneo o con «Actualizar la búsqueda»; hasta
  entonces `/search` y el chat dicen que no está preparada. Los documentos sin JSON dejan de aparecer en `/search` (D2).
- Los huecos nuevos de la fase 12 (G67 y G68) están en `DOC_ORGANIZE_GAPS.md`.
