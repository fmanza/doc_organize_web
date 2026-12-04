# ADR-019 — Chat documental

- **Estado**: Aceptado en las decisiones del §1; **Propuesto** en los contratos del §4 (se cierran en el PLAN de las
  fases 12 y 13) y en lo que depende de las decisiones de negocio del §6
- **Fecha**: 2026-12-04 (web 3.8.0, fase 11)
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
