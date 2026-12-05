# PLAN — Fase 12 · Chat documental: consulta sin IA

Especificación: `docs/plan/PROMPT_CHAT_DOCUMENTAL.md` v1.5 (§5, §6, §7, §8.1–8.4, §10, §12, §13, §16, §17, §18, §19).
Punto de partida: ADR-019 (decisiones §1, contratos propuestos §4, línea base y umbrales §5). Versión objetivo: **3.9.0**.

## 1. Alcance y DoD

**Entrega del §18**: índice de pasajes por generación con las reglas del §8.1, búsqueda por palabras, frase y código
exactos, operaciones estructuradas, conversaciones privadas, panel de fuentes y visor con resaltado y descripciones
marcadas, y detección de cobertura de páginas (§8.4).

**Condición de cierre**: uso de extremo a extremo con la IA desconectada; puertas 1, 2 y 4 del §17 en verde; casos de
artefactos del §19 en verde (los que exigen Docling real, como integración fuera del CI).

**DoD común** del ROADMAP: comandos de desarrollo en verde, OpenAPI y cliente regenerados, migración con `downgrade`,
tests 401/403/404 e IDOR, imagen y `/api/health` 200, CHANGELOG, guía de usuario, `TRACEABILITY.md` y `PARIDAD.md`
(sin fila: el chat no existía en la web integrada).

**Fuera de la fase** (no se adelanta): modo IA, cola `chat` y `worker-chat`, política de destino, resumen y
comparación de versiones (fase 13); asistentes y plantillas (14); búsqueda semántica, reordenación y operación de
análisis exhaustivo (15). En la interfaz **no aparece** ningún botón de esas funciones (§10).

### Historias

| Id | Historia |
|---|---|
| CH-1 | Como miembro de un proyecto, busco en la documentación por palabras, frase exacta o código, con filtros de ámbito, y veo extractos con el término resaltado y un enlace al pasaje |
| CH-2 | Como miembro, cuento y agrupo documentos (por dominio, tipo, carpeta, estado de clasificación o versión) y listo completos los de un dominio, un tipo o sin clasificar, con recuentos exactos |
| CH-3 | Como miembro, guardo mis consultas en conversaciones privadas (crear, renombrar, buscar, eliminar, historial paginado) que nadie más ve |
| CH-4 | Como miembro, abro una fuente en el visor, en su sección y con la cita resaltada; distingo las descripciones automáticas de imagen del texto del documento |
| CH-5 | Como miembro, sé siempre qué queda fuera del resultado y por qué (no indexados por motivo, truncados, cobertura de páginas desconocida, índice en construcción, versiones no seleccionadas) |
| CH-6 | Como admin de instancia, habilito o deshabilito el chat y fijo la retención de conversaciones |

## 2. doc_organize

- **Requiere**: «formato de conversión ampliado (G53–G57)», **no publicado** en 2.15.2. Se trabaja con 2.15.2 y los
  rodeos registrados en `DOC_ORGANIZE_GAPS.md`: G53 (contar páginas), G54 (versión desconocida), G55 (id = ordinal +
  huella; tipo por heurística), G56 (tabla del Markdown por orden y contenido), G57 (quitar descripciones de `text`),
  G59 (barra invertida normalizada en el backend), G62 (pasajes construidos en la web).
- **Firmas verificadas** (wheel 2.15.2 en `backend/.venv`):
  - JSON del conversor (`converter/converter.py` L430-486): claves `source_path`, `title`, `size_bytes`,
    `sha256_hash`, `modified_time`, `ocr_required`, `chunks[]` con `text`, `headings`, `page_numbers` y, si existen,
    `captions` e `image_descriptions`. **Sin** bloque `conversion` ni versión → «desconocida» (G54).
  - `context/conversion_document.py`: `parse_conversion_document(payload) -> ConversionDocument | None` reduce a
    `text` y `headings` (G55) → **no se usa**; la web lee el JSON con un lector propio en la capa de integración.
  - Cerrojo de PDFium: `docling.utils.locks.pypdfium2_lock` (público en Docling; el de doc_organize,
    `_pdfium_lock`, es privado) → **G67** nuevo.
  - Estado de conversión por entrada: `app/integrations/doc_organize/cache.py` (`conversion_status`, `error_message`)
    ya lo da la capa; se reutiliza para contar «error de conversión».
- `pypdfium2` pasa de transitiva a **dependencia directa** (versión ya bloqueada 5.14.0, publicada hace > 2 semanas).

## 3. Índice de pasajes (backend)

### 3.1 Ficheros y generaciones (§8.2)

- `/data/projects/<id>/passages/<gen>.db` (volumen local, nunca en red) + puntero `passages/current` (texto con el
  nombre de la generación), escrito con `os.replace` (atómico). Una consulta abre **una** generación y la registra.
- Una actualización crea la generación nueva copiando la vigente con la API de backup de SQLite y aplicando altas,
  cambios y bajas por huella (`sha256_hash` del JSON y huella del propio JSON). Si falla o se cancela, el puntero no
  cambia; las generaciones viejas se borran al publicar (se conserva la anterior por si hay lecturas en curso).
- **Sustituye a `search.db`**: `/search` y el chat leen el mismo índice (ADR-019 §1.5). `search.db` se borra al
  publicar la primera generación. El run `search_index` y el paso `_index` del escaneo construyen ahora pasajes (mismo
  `kind` de run; `SearchIndexResult` gana `passages`, `not_indexed` y `unknown_coverage`).
- Versión del índice = `(esquema, extracción, pasajes, redacción)`; cualquier cambio fuerza una generación completa.
- **Los metadatos de ámbito no se copian al índice**: dominio, tipo, etiquetas y vigencia se leen de `config.db`
  (`context_documents`, `context_document_axis_values`) **al consultar** y se aplican con funciones SQLite, como la
  exclusión. Así un `context_build` no obliga a regenerar y nunca se muestra una clasificación caducada.

### 3.2 Esquema de cada generación

- `documents(doc_id PK, output TEXT UNIQUE, source TEXT NULL (NFC), context_key TEXT NULL, json_hash, sha256 NULL,
  format_version NULL, converter_version NULL, page_count NULL, pages_with_text, coverage ('complete'|'unknown'|
  'not_applicable'), truncated INT, degraded TEXT NULL)`.
- `passages` (FTS5 `unicode61 remove_diacritics 2`, columnas indexadas `title`, `section`, `body`; resto UNINDEXED):
  `passage_id` (ordinal + 12 hex de sha1 del texto), `doc_id`, `kind` (`text`, `table`, `generated`, `index`,
  `repeated`), `section`, `ordinal`, `page_numbers` (JSON), `structured` (tabla con cabecera o «sin estructura»),
  `sheet` (hojas de cálculo), `content_hash`.
- `titles` (FTS5 `trigram`): título y ruta por documento, para códigos y nombres de fichero (medido en la fase 11:
  124 kB para 213 documentos; descartado en cuerpos).
- `not_indexed(output, reason)` con `reason` ∈ `empty`, `unreadable`, `no_json`, `conversion_error`, `too_large`.
- `meta`: versión, fecha, generación, recuentos.

### 3.3 Construcción de pasajes (§8.1, umbrales del ADR-019 §5)

Módulo puro `app/domain/passages/build.py` (sin E/S), probado con el corpus sintético:

1. **Lector** (`app/integrations/doc_organize/conversion_json.py`, sin importar doc_organize): JSON → fragmentos con
   `text`, `headings`, `page_numbers`, `captions`, `image_descriptions`; JSON antiguo (`source_path` absoluto, sin
   campos) → modo **degradado** marcado en `documents.degraded`.
2. **Descripciones generadas** (G57): cada cadena de `image_descriptions` presente literalmente en `text` se quita y
   forma un pasaje `generated`.
3. **Repetidos**: texto idéntico > 30 caracteres con ≥ 5 apariciones en el documento → un solo pasaje `repeated`.
4. **Tablas** (G56): fragmentos en tripletas → se buscan las tablas del Markdown por orden; la asociación exige mismo
   número y orden **y** que los valores de celda de las tripletas estén en la tabla. Si casa: pasaje `table` en Markdown
   con cabecera (`structured=1`), partido por filas a ≤ 768 tokens repitiendo la cabecera; si no: tripletas
   (`structured=0`). En XLSX el localizador lleva la hoja (`page_numbers`).
5. **Índices** (`index`): heurística rehecha sobre el corpus real (en tripletas y con tabuladores, no con puntos guía):
   ≥ 3 líneas cuya última columna es un número de página creciente. Se mide en el corpus real antes de cerrar.
6. **Ventanas**: racha de fragmentos consecutivos con el mismo título = sección; se fusionan hasta 768 tokens
   (≈ 3 000 caracteres; tokens ≈ caracteres / 4); un fragmento > 8 000 caracteres o > ventana se parte por párrafos.
   Sin título → sección «Inicio del documento».
7. Todo en **NFC**; la ruta original (posible NFD) se guarda para abrir el fichero.

### 3.4 Cobertura de páginas (§8.4.1 y §8.4.3)

- Solo PDF, en el worker, al indexar un documento nuevo o cambiado: original = ubicación de origen + carpeta +
  `source_path`, resuelto con `resolve_within` (nunca al consultar). `count_pdf_pages(path) -> int | None` en la capa
  de integración (pypdfium2 bajo `pypdfium2_lock`; import dentro de la función).
- Páginas con fragmentos < páginas del PDF → `coverage='unknown'` (nunca «error»). Original ilegible o sin
  `source_path` relativo → `unknown`. `success` nunca implica `complete`.
- DOCX (sin páginas) → `not_applicable`. Cero fragmentos con `<!-- image -->` → `empty` con motivo «visual o pendiente
  de OCR».

### 3.5 Búsqueda (§6, §8.3)

`app/domain/passages/query.py`:

- **Palabras**: tokens sin palabras vacías (lista `es`/`en` fija y versionada), cada uno con prefijo si tiene ≥ 4
  letras, unidos con `OR` y ordenados por BM25 (`bm25(passages, 0, 2.0, 1.0)`: título y sección pesan más). Lectura 1
  del ADR-019 §5.
- **Frase exacta** (entre comillas o modo «frase»): `"…"` sin prefijos.
- **Código o referencia** (token con dígitos y separadores, p. ej. `PR-SEG-004`, `op.exp.2`): frase de sus partes
  (`"pr seg 004"`) en cuerpos y `trigram` en títulos y rutas; sin falsos positivos por partes sueltas.
- Excluye `index` y `repeated` salvo que se pidan; `generated` se devuelve marcado.
- **Ámbito** (§5): por defecto el **contexto organizado** y las versiones **vigentes** (`is_current` nulo o verdadero),
  con filtros de dominio, tipo, etiquetas y carpeta. «Todos los convertidos» es un ámbito explícito. Sin contexto
  construido → `chat_scope_empty` con la opción de elegir «Todos los convertidos».
- Exclusión efectiva y ámbito con funciones SQLite en el `WHERE` (paginación coherente); tope de 5 s; fragmento
  calculado en Python sobre el pasaje (corto: ya no hay `snippet()` sobre 2 000 000 caracteres).
- Resultado: pasajes (documento, sección, página, tipo, fragmento) **y** agrupación por documento para `/search`.
- **Resumen del ámbito** en cada resultado: no indexados por motivo, truncados, cobertura desconocida, índice en
  construcción y versiones no seleccionadas; `coverage: complete|partial` con motivos (puerta 4).

### 3.6 Operaciones estructuradas (§6, §7)

Sobre `context_documents` (autorizado + exclusión), recuentos **exactos** y listados completos paginados:

- `count` agrupando por `domain`, `document_type`, `folder`, `classification` (clasificado / sin clasificar / por
  debajo del umbral, como en Contexto) o `version` (vigente / sustituida / sin grupo).
- `list` con filtros de dominio, tipo o `unclassified`.
- Un recuento y una página de resultados se distinguen siempre en el contrato y en la interfaz.

## 4. Conversaciones (config.db)

Migración **`3003_chat_conversations`** (con `downgrade`):

| Tabla | Campos | Al borrar |
|---|---|---|
| `conversations` | `id`, `project_id` FK CASCADE, `owner_id` FK users CASCADE, `title` (≤ 200), `status` (`active`), `created_at`, `updated_at` | proyecto (borrado explícito en `project_delete` e `history_clear`, porque el borrado de proyecto es lógico) y usuario (CASCADE) |
| `chat_turns` | `id`, `conversation_id` FK CASCADE, `seq`, `client_turn_id` (único por conversación), `mode` (`search` en esta fase), `operation` (`search`/`count`/`list`), `request` JSON (texto, modo de búsqueda, ámbito), `result` JSON (resumen, recuentos, avisos), `generation`, `status` (`completed`/`error`), `created_at` | conversación: CASCADE |
| `chat_turn_sources` | `id`, `turn_id` FK CASCADE, `ordinal` (`S1…`), `output`, `context_key`, `passage_id`, `section`, `page_numbers` JSON, `kind`, `quote` (≤ 300), `content_hash` | turno: CASCADE |

- Sin IA el turno es **síncrono** (ADR-019 §1.2): se ejecuta y se guarda en la misma petición; repetir el mismo
  `client_turn_id` devuelve el turno existente (idempotencia).
- **Privadas**: acceso = `get_access(viewer)` **y** `owner_id == user.id`; si no, 404 (tampoco el `owner` del proyecto
  ni `projects.all`).
- **Revalidación al mostrar** (§13): al leer un turno se aplica la autorización y la exclusión **actuales**; un turno
  que dependa de un documento ahora excluido se marca `restricted` y no muestra sus fuentes; documento cambiado
  (huella distinta en la generación vigente) → «versión anterior; puede no coincidir»; borrado → «ya no está
  disponible».
- Los logs no guardan el texto de las consultas (§14).

## 5. Contrato HTTP

| Método y ruta | Descripción |
|---|---|
| `GET /api/v1/projects/{id}/conversations?limit&offset&q` | Mis conversaciones del proyecto (búsqueda por título) |
| `POST /api/v1/projects/{id}/conversations` | Crear (`title` opcional) → 201 |
| `GET/PATCH/DELETE /api/v1/projects/{id}/conversations/{cid}` | Ver, renombrar, borrar (204) |
| `GET /api/v1/projects/{id}/conversations/{cid}/turns?limit&offset` | Historial paginado, revalidado |
| `POST /api/v1/projects/{id}/conversations/{cid}/turns` | Turno sin IA (`client_turn_id`, `operation`, parámetros, ámbito) → 201 con el resultado |
| `GET /api/v1/projects/{id}/chat/scope` | Opciones del ámbito (dominios, tipos, ejes, carpetas) y estado del índice |
| `GET /api/v1/projects/{id}/outputs/annotations?path=` | Descripciones generadas y secciones del documento, para el visor |
| `GET /api/v1/projects/{id}/outputs/image?md=&ref=` | Imagen referenciada desde un `.md`, con la referencia normalizada (G59) y validada con el resolvedor |
| `GET /api/v1/projects/{id}/search` | **Mismo contrato**; ahora sobre pasajes, agrupado por documento |

- Errores RFC 9457 nuevos: `chat_disabled` (403), `chat_scope_empty` (422), `chat_index_unavailable` (409),
  `conversation_not_found` (404); se reutiliza `search_too_broad`.
- Sin SSE en esta fase (turno síncrono).
- **Ajustes** (ADR-012), grupo nuevo `chat`: `chat_enabled` (bool) y `chat_retention_days` (int, 0 = sin purga; ver
  D3). El esquema de ajustes solo admite enteros: se amplía a `int | bool` (contrato de admin y su pantalla).

## 6. Frontend

- Ruta `projects/:projectId/chat` y entrada «Chat» en la barra del proyecto (`Layout.tsx`, icono y `nav.chat`).
- `features/chat/`:
  - lista de conversaciones (crear, renombrar, buscar, borrar con confirmación, paginada);
  - turnos con selector de operación (Buscar / Contar / Listar), modo de búsqueda (palabras, frase, código) y ámbito
    visible (contexto o todos, vigentes o históricas, dominio, tipo, etiquetas, carpeta), con aviso si cambia entre
    turnos;
  - resultados como lista o tabla, recuento exacto distinto de la página, resumen del ámbito y avisos;
  - sugerencias deterministas al no haber coincidencias (quitar palabras, pasar de frase a palabras, otro ámbito) y
    «Sin coincidencias» nunca como «no existe»;
  - panel de fuentes `S1…` que abre el visor.
- **Visor**: ids en los títulos (slug estable y NFC), desplazamiento a `section`, resaltado de `quote` con la misma
  normalización que la indexación; si no la encuentra, abre la sección y lo dice. Párrafos que coinciden con
  `image_descriptions` → marcados «Descripción automática de imagen». Imágenes por `outputs/image` (G59).
- Accesibilidad: `role="status"` para los estados, `aria-busy` en el turno en curso, foco estable; es/en.
- `ContentSearchPage` se mantiene (mismo contrato) y gana el enlace al chat.

## 7. Rutas del sistema de ficheros

| Ruta | Acceso | Control |
|---|---|---|
| `Conversión/**.json` y `.md` (destino) | worker, lectura | `project_paths` → `resolve_within`; sin seguir enlaces; topes de tamaño |
| Original PDF (origen) | worker, lectura, solo para contar páginas | `resolve_within(origen, carpeta/source_path)`; `source_path` solo relativo y sin `..` |
| `/data/projects/<id>/passages/` | worker escribe; API lee (`mode=ro`) | estado local, nunca red |
| Imagen desde el visor | API, lectura | referencia normalizada (`\` → `/`) en el backend y validada con el resolvedor; mismos controles que `/outputs` |

Nada se mueve ni se borra en ubicaciones; solo se borran generaciones viejas del estado local.

## 8. Riesgos

| Riesgo | Mitigación |
|---|---|
| Fuga entre usuarios o proyectos (IDOR) | `get_access` + propietario antes de cualquier lectura; 404 uniforme; tests de puerta 1 |
| Llamada a un modelo en el modo sin IA | Ningún import de IA en `passages`/`chat`; `FakeLiteLLM` con 0 peticiones en todas las pruebas del chat (puerta 2) |
| «Completo» sobre un ámbito parcial | Resumen del ámbito obligatorio en el contrato; tests de puerta 4 |
| Tamaño del índice (~100 000 documentos) | Medir en el corpus real (bytes por documento, pasajes, tiempo) y extrapolar; trigram solo en títulos |
| Contar páginas por red (lento) | Solo en documentos nuevos o cambiados; tope de tiempo por fichero; si falla → `unknown` |
| PDFium entre hilos | `pypdfium2_lock`; el worker es un subproceso por job |
| Lecturas durante la publicación | Puntero atómico; la API abre la generación que lee el puntero; se conserva la anterior |
| Concurrencia de `config.db` (turnos) | Una transacción corta por turno; `client_turn_id` único |
| Esquema de ajustes solo entero | Ampliación compatible (`int | bool`) con tests de la pantalla de ajustes |

## 9. Pruebas

- **Unitarias** (`tests/unit/`): construcción de pasajes con el corpus sintético (tabla con cabecera en la primera
  columna, XLSX de varias hojas, PPTX, DOCX sin páginas, descripción generada, marca de agua, índice, NFD, JSON
  antiguo, Markdown sin JSON); consultas (palabras sin palabras vacías, frase, código sin falsos positivos);
  generaciones (fallo a mitad deja la anterior); cobertura (PDF sintético de dos páginas con fragmentos solo de la
  primera → `unknown`).
- **API** (`tests/api/`): conversaciones y turnos (CRUD, privacidad, 404 entre usuarios, proyectos y tenants;
  401/403), idempotencia, revalidación tras excluir, cambiar o borrar, recuentos exactos, `chat_disabled`,
  `chat_scope_empty`, `/search` sobre pasajes, `outputs/image` con barra invertida y escapes rechazados, contador de
  llamadas a modelos = 0.
- **Integración** (fuera del CI): contar páginas de un PDF real con pypdfium2 en `backend-dev`.
- **Frontend** (Vitest): página de chat, estados, panel de fuentes, visor con ancla y resaltado (y «no encontrada»),
  descripciones marcadas.
- **E2E** (Playwright): búsqueda desde el chat y apertura de una fuente en el visor (con la app levantada).
- **Medición**: `measure_chat_baseline.py --engine passages` con el conjunto revisado. Umbrales de promoción
  **fijados antes de comparar** (D5): recall@10 en `dev` ≥ 0,70 y en preguntas naturales ≥ 0,50; p95 ≤ 1 s; las
  `held_out` solo se informan. Tamaño del índice por documento.

---

# AUDIT_PLAN

## Contraste con la arquitectura, SHARED y ADRs

- **Capa anticorrupción**: el lector del JSON, la cuenta de páginas y los estados de conversión viven en
  `app/integrations/doc_organize/`; el dominio `passages` no importa doc_organize ni Docling (test de arquitectura).
- **Operaciones pesadas como jobs**: la construcción del índice es del worker (`search_index` y fin de `scan`). Las
  consultas sin IA son lecturas acotadas en la API (ADR-019 §1.2), como `/search` hoy.
- **Resolvedor de ubicaciones**: toda lectura de JSON, Markdown y originales pasa por `resolve_within`; autorización
  antes que existencia; el índice está en `/data` (nunca en red).
- **Secretos**: no intervienen. **Logs** sin texto de consultas.
- **Nada se mueve ni se borra** en ubicaciones.
- **Contrato primero**: OpenAPI y `gen:api` en el mismo cambio.
- **ADR-005**: el índice es estado local reconstruible; las conversaciones en `config.db` con Alembic.
- **ADR-012**: ajustes en el mecanismo administrable (con la ampliación a booleanos).
- **ADR-017**: exclusión efectiva al consultar, también al revalidar turnos.
- **ADR-019**: §1.5 (un único índice) y §1.7 (conversaciones privadas) se cumplen; los contratos del §4 quedan
  **cerrados** en esta fase para el índice, las conversaciones y la API sin IA.

## Huecos nuevos de doc_organize

- **G67**: el cerrojo de PDFium de la librería (`_pdfium_lock`) es privado → la web usa
  `docling.utils.locks.pypdfium2_lock`. Lo deseable: una función pública `count_pdf_pages(path)` (o el inventario de
  G53).
- **G68**: el JSON no incluye la huella del propio Markdown ni un orden de tablas explícito (la asociación
  tripletas↔Markdown depende del orden) → rodeo del §8.1; lo deseable lo cubre G56.

## PARIDAD

Sin fila: el chat no existía en la web integrada.

## Decisiones para aprobar

| # | Decisión | Propuesta |
|---|---|---|
| D1 | Valor inicial de `chat_enabled` | **Activado**: el modo sin IA no envía nada fuera; el admin puede desactivarlo |
| D2 | Markdown sin JSON | **No se indexa**: cuenta como `no_json` (§8.2). En el corpus real hay 0; hoy `/search` sí lo encuentra |
| D3 | Retención de conversaciones | `chat_retention_days` = 0 (sin purga) hasta la decisión de negocio (§3.3); la purga diaria se implementa ya |
| D4 | Ámbito por defecto | Contexto organizado y versiones vigentes (§5); «Todos los convertidos» explícito |
| D5 | Umbrales de promoción | recall@10 (`dev`) ≥ 0,70, preguntas naturales ≥ 0,50, p95 ≤ 1 s, fijados ahora; si no se alcanzan se informa y se acota, sin ajustar a las `held_out` |

## Riesgos de planificación

- **Tamaño**: es la fase más grande de la serie. Se entrega en commits por capas (índice → consultas → conversaciones
  y API → visor → chat en el frontend → medición y documentación) en la misma rama.
- **Reconversión dirigida** (§19, PDF sin fragmentos): el escaneo actual no reprocesa ficheros concretos sin cambios.
  En esta fase se listan los documentos con cobertura desconocida y la guía explica cómo reconvertirlos; si el
  escaneo no admite una selección, se registra como limitación (sin inventar la función).
- **Preferencia de versiones en la medición real**: la vigencia sale del contexto del proyecto, que no existe en una
  medición sobre una carpeta suelta; se prueba en la API con datos sintéticos y en el corpus real solo si hay un
  proyecto con contexto.

**Veredicto: GO_CONDICIONAL** — condicionado a aprobar D1–D5. Me detengo aquí hasta la aprobación.

**Aprobación** (2026-12-04): el usuario aprueba D1–D5 tal como están propuestas («Si»).
