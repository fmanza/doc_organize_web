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

Medidos con `backend/scripts/measure_chat_baseline.py` (solo cifras agregadas). En la fase 11 solo se ha medido el
**corpus sintético** de los tests (decisión del revisor del PLAN): sirve para comprobar el método, no como línea base
real. Corpus sintético (10 documentos, 27 fragmentos): recall@1/@5/@10 = 1,0 en las 9 consultas con respuesta, 0
respuestas en la sin respuesta, p95 < 10 ms; tope de ventana propuesto 512 tokens.

| Umbral | Valor propuesto | Origen | Se confirma con |
|---|---|---|---|
| Tope de ventana de pasaje | **512 tokens** (≈ 2 000 caracteres) | Punto medio entre p50 y p95 de las secciones, redondeado al candidato superior; con el §2.5 real (p50 = 109, p95 = 956 caracteres por fragmento; 94 % con un solo título) cae en el mismo valor | El script sobre un corpus real, en el PLAN de la fase 12 |
| Texto repetido | **> 30 caracteres y ≥ 5 apariciones** por documento | §2.5 (24 % de los documentos, 4,3 % de los fragmentos) | La tabla `repeated` del informe, que compara con 3 y 10 apariciones |
| Fragmento corto (fusión) | < 40 caracteres | §2.5 (31 %) | — |
| Fragmento enorme (partición) | > 8 000 caracteres | §2.5 (175, tablas) | — |
| Trigram | Solo títulos, rutas y referencias en la fase 12 | El informe da el tamaño por documento de los cuerpos | Medición real antes de ampliarlo a cuerpos |

**§2.6 reproducido** con el wheel de `uv.lock` (`tests/integration/test_pdf_coverage_real.py`, 2026-12-04):
doc_organize 2.15.2, Docling 2.142.0, docling-core 2.104.0, RapidOCR 3.10.0, ONNX Runtime 1.31.0. Los cinco casos
pasan: el nativo (con y sin imágenes) conserva los dos códigos en su página; el escaneado sin OCR queda en cero
fragmentos con `success`; con OCR recupera las dos páginas; y el **mixto automático recupera la página escaneada**
(G51), que en el §2.6 original se perdía. El caso de OCR explícito en el conversor no es alcanzable desde la web y lo
cubre la librería.

**Pendiente** (condición de cierre «línea base medida»): ejecutar el script sobre un corpus real con su `search.db`
de esquema 2, sus `cache.db` y un conjunto de 30–50 consultas etiquetadas, y anotar aquí las cifras agregadas.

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
