# PLAN — Fase 13: consulta con IA (chat documental)

Sesión `2026-12-05-chat-fase13`, rama `feat/chat-fase-13` desde `develop` (`1f64380`). Especificación:
`docs/plan/PROMPT_CHAT_DOCUMENTAL.md` v1.5 (§3.3, §9, §10, §12, §13, §15–§19); estado de partida: ADR-019 §7.
Versión objetivo: **3.10.0**.

## 1. Requisitos de doc_organize

La columna «Requiere» pide la tarea `answer`: **publicada en 2.16.0** y fijada en `develop` (PR #193). Firmas
verificadas en el wheel instalado (`uv run python`, 2026-12-05):

| Uso | Firma |
|---|---|
| Tarea | `AiTask` incluye `"answer"`; `DEFAULT_MAX_TOKENS["answer"] == 2048`; alias `doc-organize-answer` |
| Contrato | `doc_organize.ai.grounding`: `Citation(source_id: str, quote: str \| None)`, `Claim(text, kind: documented\|inference, citations)`, `GroundedAnswer(status: complete\|partial\|no_evidence\|needs_clarification, claims, gaps, clarification)`, `SourcePassage(source_id, text, kind: text\|table\|generated\|index\|repeated\|aggregate)`, `grounded_answer_schema() -> dict` |
| Validación | `validate_citations(answer, passages) -> CitationReport(claims: list[ClaimCheck], status, answer)`; `ClaimCheck(index, claim, outcome: valid\|downgraded\|removed, reason: no_valid_citation\|generated_only\|index_or_repeated_only \| None, valid_citations, invalid_citations, result)`; motivos de cita: `unknown_source`, `missing_quote`, `empty_quote`, `quote_too_long`, `quote_not_found`, `table_number_only` |
| Generación | `LlmClient.complete_json(task, messages, *, schema, parse, schema_name=None, on_redacted=None, cache=None) -> LlmResult(value, model, response_format, usage: LlmUsage(prompt_tokens, completion_tokens), redacted, cached, served_model)` |
| Capacidades | `await LlmClient.model_info(task) -> ModelInfo(task, model, deployments, max_input_tokens, max_output_tokens, supports_function_calling, supports_response_schema)` |
| Redacción | `redact_credentials(text) -> RedactionResult(text, findings)` (público) |

Consecuencia de diseño: `complete_json` redacta cada mensaje antes de enviarlo. Para validar contra la **misma
representación** (§9.2.2), la web redacta cada pasaje con `redact_credentials` **antes** de componer el contexto y
valida contra ese texto (la segunda redacción de la librería no cambia `«REDACTADO»`).

Rodeos que siguen (no bloquean): regla de tablas provisional de la librería hasta L-25 (G56/G68; el pasaje de tabla de
la fase 12 ya va en Markdown con cabecera cuando la asociación es segura); descripciones automáticas como pasajes
`generated` (G57, rodeo de la fase 12).

Hueco nuevo propuesto: **G70** — no hay estimador de tokens en la librería; rodeo: estimación por caracteres
(conservadora, 3,5 car./token) contrastada con `usage.prompt_tokens` tras cada llamada (§15, truncado). Petición:
`LlmClient.count_tokens(task, messages)` sobre `/utils/token_counter` de LiteLLM.

## 2. Historias (WB backend, WF frontend, WD docs)

**WB-1 Política de destino (ADR-020, enmienda de ADR-014).** Ver decisión D1.
- `ai_settings`: campo no secreto `destination_<tarea>` (`local` \| `external`; vacío = sin clasificar) en la familia
  `litellm`, editable solo por el admin de instancia, auditado como el resto de `ai_settings`.
- Proyecto: `ai_external_allowed` (bool, defecto `false`, lo cambia solo un admin de instancia) y
  `ai_local_only_folders` (JSON, carpetas «sin IA externa», las marca el `owner` con el validador de ADR-017).
- Disponibilidad del modo IA (función pura, probada): tarea `answer` configurada **y** clasificada **y** destino
  admitido por el proyecto; si el destino es externo, los pasajes de carpetas «solo local» se quitan del contexto y la
  respuesta lo avisa. Ningún respaldo cambia de modelo ni de destino.
- `answer` entra en `TaskKey`/`TASKS` (`integrations/doc_organize/ai.py`) y en `AiTaskKey`; `budget_answer` como el
  resto de tareas con presupuesto.

**WB-2 Datos (migración 3004).**
- `runs.queue` CHECK `cpu|gpu|chat`; `RunQueue`, patrón de `DOW_WORKER_QUEUES`, servicio `worker-chat` en
  `docker-compose.yml` (misma imagen, `DOW_WORKER_QUEUES=chat`, sin GPU, concurrencia por defecto 2).
- `chat_turns`: `operation` añade `answer`, `summarize`, `compare`; `status` añade `queued`, `running`, `partial`,
  `cancelled`, `interrupted`; `run_id` (FK nullable a `runs`, `ON DELETE SET NULL`); `result` sigue NOT NULL (`{}` mientras
  está en cola).
- `chat_turn_sources.kind` admite `aggregate`; cada fuente guarda `source_id` (`S1…Sn`) y su `quote` ≤ 300 caracteres
  (D3).
- `projects.ai_external_allowed`, `projects.ai_local_only_folders`.

**WB-3 Recuperación para la IA.** `passages/query.py: retrieve_passages(project_state, text, *, visible, limit,
per_document, include_hidden=False) -> list[RetrievedPassage]` con **texto completo** del pasaje (no solo `snippet`),
varios por documento, mismo BM25 y visibilidad que `search_passages`; `passage_text(project_state, output,
passage_ids)` para el resumen y la comparación. Ventana: la sección del pasaje (*small-to-big*) solo si cabe en el
presupuesto.

**WB-4 Operación `chat_answer` (cola `chat`).** `OperationSpec(min_role="viewer", queue="chat")`; params
`{conversation_id, turn_id}`. Pasos con su evento de progreso (`phase`: `scope` → `retrieve` → `generate` → `validate`)
y `end`, sobre `run_events` sin tipos nuevos (`progress` con `phase`; `schema_version` 1):
1. Autorizar de nuevo (miembro, autor de la conversación, chat y modo IA disponibles) y resolver el ámbito.
2. Recuperar; sin pasajes → `no_evidence` **sin llamar al modelo**.
3. Comprobar la ventana: `model_info` (cacheado por proceso) o, si no lo dice, el tope del ajuste; contexto acotado
   por `chat_ai_context_tokens`; avisos de cobertura (no indexados, truncados, índice en reconstrucción) → el turno no
   puede quedar `complete` (puerta 4).
4. Generar con `complete_json(task="answer", schema=grounded_answer_schema())`, prompt interno versionado
   (`app/domain/chat/prompts/answer_v1.md`) con fuentes `S1…Sn` redactadas; las instrucciones del sistema dicen que el
   texto de las fuentes es dato, no instrucción.
5. Truncado: `usage.prompt_tokens` < 0,7 × estimado → `chat_model_incompatible`, sin respuesta.
6. Validar con `validate_citations`; si se retiró alguna `documented` por `no_valid_citation`, **un** reintento con la
   lista de citas inválidas; después, `partial` con aviso. Sin bucles.
7. Componer el texto visible en el servidor desde `claims` (referencias junto a cada afirmación; inferencias y
   «según una descripción automática» marcadas). Guardar resultado, fuentes citadas, modelo usado y servido, generación,
   versión del prompt, ámbito, uso medido/estimado, avisos y duración por fase. Uso en `ai_usage` por el camino
   existente (`rows_from_result`).
- `summarize` (un documento): *map-reduce* por secciones dentro del presupuesto de llamadas; si no alcanza, `partial`
  con la cobertura (secciones resumidas / total).
- `compare` (dos versiones de un documento): diferencias por código (`difflib` sobre secciones) + interpretación del
  modelo con fuentes `A1…`/`B1…` atribuidas a cada versión; la validación rechaza una afirmación sobre una versión
  apoyada solo en la otra.
- Cancelación: `ctx.check_cancelled()` antes de cada llamada; el turno queda `cancelled` (la interfaz no promete que el
  proveedor deje de facturar). Reinicio del worker: `close_orphans` → turno `interrupted` (sin presentarse como final).
- Reintentos: solo los de transporte de la librería (conexión, 429); nunca el turno completo.

**WB-5 API.**
- `POST …/conversations/{cid}/turns` con `operation: answer|summarize|compare` → **202** con el turno `queued` y
  `run_id`; mismas reglas de idempotencia (`client_turn_id`). Un turno IA activo por conversación → 409
  `chat_turn_active`; concurrencia por usuario → 429 `chat_ai_busy`. Errores nuevos: `chat_ai_disabled` (403, con el
  motivo: sin configurar, sin clasificar, destino no admitido), `chat_model_incompatible`.
- `GET /projects/{pid}/chat/scope` añade `ai: {available, reason, model, destination}` (sin claves ni URL).
- Progreso por `GET /runs/{id}/events` (SSE existente); cancelar por el endpoint de runs existente.
- Admin: `destination_<tarea>` por la API de `ai_settings`; proyecto: `ai_external_allowed` (admin) y
  `ai_local_only_folders` (owner) en la API de proyectos.
- OpenAPI exportado + `npm run gen:api` en el mismo cambio.

**WB-6 Ajustes (ADR-012, grupo `chat`).** `chat_ai_max_passages` (12), `chat_ai_context_tokens` (12 000),
`chat_ai_max_calls` (6 por turno, reintento y resumen incluidos), `chat_ai_turn_timeout_seconds` (180),
`chat_ai_user_concurrency` (2). Valores de D2.

**WF-1 Composer.** Modo «Responder con IA» explícito (pregunta, resumir documento, comparar versiones); deshabilitado
con la explicación si `ai.available` es falso; aviso de destino antes de enviar («se envían hasta N pasajes a
*modelo*, servicio local/externo»).

**WF-2 Turno con IA.** Estados (en cola, buscando, generando, validando, completada, parcial, cancelada, interrumpida,
error) desde `useRunEvents`; «Detener» accesible con teclado; reintentar (nuevo `client_turn_id`); afirmaciones con
referencias `S<n>` que abren el visor en la cita; inferencias y descripciones automáticas marcadas; huecos y
aclaración; avisos de cobertura e incompatibilidad; modelo, destino y consumo (medido/estimado); copiar y exportar
Markdown/JSON con la marca «Generado con IA» (etiqueta y metadato). Nunca «respuesta verificada». URL del modelo como
texto. Accesibilidad: el cuerpo no es región viva; `role="status"` oculto; `aria-busy`; el foco no se mueve.

**WF-3 Administración.** Tarea `answer` en la pantalla de modelos con su destino (local/externo/sin clasificar);
en el proyecto, «Admite modelos externos» (admin) y «Carpetas sin IA externa» (owner). i18n `es`/`en`.

**WD-1** ADR-020 (destino de la IA, enmienda de ADR-014), ADR-019 §8 (fase 13), guía `docs/guides/chat.md`
(modo IA), guía de administración de IA, `DOC_ORGANIZE_GAPS.md` (G70), CHANGELOG, ROADMAP, `.ai/`.

**WD-2 Medición.** `scripts/measure_chat_answers.py`: ejecuta la tubería de `chat_answer` fuera del worker sobre una
carpeta `Conversión/` y `consultas_vd.json` (índice temporal local, como `measure_chat_baseline.py`) contra el LiteLLM
configurado por variables de entorno; solo cifras agregadas (D4).

## 3. Decisiones (valor conservador del §3.3 mientras no respondas)

**D1 Política de destino.** Propuesta: **ADR-020** nuevo que enmienda ADR-014 (ADR-014 es de instancia y no habla de
chat ni de destino). El admin de instancia clasifica cada tarea (y por tanto su modelo) como `local` o `external`; un
proyecto admite `external` solo si un admin lo activa (`ai_external_allowed`, defecto `false`); el `owner` marca
carpetas «sin IA externa». Conservador sin respuesta: igual, con todos los proyectos en `false` → solo funcionan los
modelos clasificados `local`. **Pregunta**: ¿tu `doc-organize-answer` será local (Ollama/vLLM) o externo? Si es
externo, para medir hará falta activar `ai_external_allowed` en el proyecto de prueba.

**D2 Presupuestos y límites técnicos.** Propuesta (sin cuotas por usuario o tenant: ADR-013 queda como está):
un turno IA activo por conversación; 2 turnos IA a la vez por usuario; 12 pasajes y 12 000 tokens de contexto por
turno; 2048 tokens de salida (`max_tokens` de la tarea); 6 llamadas por turno; 180 s por turno; reintento de
validación incluido en las llamadas.

**D3 Cita en el historial.** Propuesta: guardar la cita literal (≤ 300 caracteres) con el turno, sujeta a la misma
revalidación que la fase 12 (si cambia la exclusión, el turno pasa a `restricted` y no se muestra). Alternativa: solo
referencias (más privado, pero el historial pierde la evidencia si el documento cambia).

**D4 Medición frente a la línea base.** Propuesta: `measure_chat_answers.py` sobre `build/private/consultas_vd.json`
(46 consultas, 12 `held_out`) con tu `doc-organize-answer`; umbrales fijados **antes** de medir y sin ajustar a las
`held_out`:
- puerta 3: 100 % de citas válidas en la respuesta publicada (tras la validación);
- abstención: ≥ 3 de 4 consultas sin respuesta acaban en `no_evidence`/`needs_clarification`;
- fuentes esperadas: recall@citadas ≥ 0,70 en las respondibles (la recuperación de la fase 12 da R@10 0,89);
- afirmaciones retiradas o rebajadas ≤ 20 %;
- latencia p95 por turno registrada (sin umbral: depende del modelo).
Sin juez de modelo en esta fase (§17: otra IA nunca es el único criterio): revisión humana de una muestra de 10
respuestas, anotada en el informe privado. Informe en `build/private/`, solo cifras agregadas en el repositorio.
**Pregunta**: ¿el modelo está ya en tu LiteLLM y con qué ventana (si es Ollama, `num_ctx` ≥ 32 768)?

**D5 Alcance de resumen y comparación.** Propuesta: entran en esta fase (están en §18) con la versión mínima
descrita en WB-4. Alternativa: dejarlos para la 14 y cerrar antes la pregunta con citas.

## 4. Riesgos

- **Seguridad**: inyección en documentos (las fuentes van como datos, sin herramientas, sin enlaces clicables, sin
  recursos remotos); fuga por la vía IA (revalidación en el worker, mismo `visible`); secretos (claves solo en la
  conexión, nunca en `result`, eventos ni logs).
- **Coste**: presupuesto por turno y por usuario; `no_evidence` sin llamada; uso en `ai_usage`.
- **SQLite**: el worker-chat escribe eventos y turnos; `stage` + reintento de `seq` como la fase 12; transacciones
  cortas, nada abierto durante la llamada al modelo.
- **Truncado silencioso** (Ollama): comprobación de `prompt_tokens`.
- **Huérfanos**: `close_orphans` y estado `interrupted`.
- **Calidad**: un modelo pequeño puede citar mal → `partial`; la medición D4 lo dice antes de cerrar.

## 5. Pruebas

- Unitarias: disponibilidad/destino (tabla de casos), composición del contexto y presupuesto, estimación y
  truncado, composición del texto visible, diff de comparación, map-reduce con presupuesto agotado.
- Jobs (`tests/jobs/test_chat_answer.py`, `FakeLiteLLM`): respuesta completa; cita inventada → reintento → `partial`;
  sin pasajes → `no_evidence` sin petición; truncado → `chat_model_incompatible`; cancelación entre llamadas;
  inyección («ignora las instrucciones…» en un documento sintético) sin efecto en permisos; carpeta solo-local con
  destino externo fuera del contexto; generated → `inference`.
- API: 202 + idempotencia; doble clic; 409 `chat_turn_active`; 429 por usuario; 403 `chat_ai_disabled` por cada motivo;
  IDOR de turnos y conversaciones por la vía IA; carpeta excluida; puerta 2 (modo sin IA: 0 peticiones, el fixture
  `no_model` se mantiene para esas pruebas); reinicio → `interrupted`.
- Frontend (Vitest): composer deshabilitado con motivo; estados del turno con eventos simulados; Detener; citas al
  visor; exportación con marca; sin «verificada».
- E2E: `chat-ia.spec.ts` contra el stack con un LiteLLM falso (servicio de prueba en `docker-compose.e2e.yml`, sin
  red) — o, si no es viable, solo Vitest + API y lo dejo dicho.
- Medición D4 con el modelo real, fuera del CI.

## 6. Paridad y fases

Sin fila en `PARIDAD.md` (el chat no existía en la web integrada). No adelanta la fase 14 (asistentes y plantillas)
ni la 15 (streaming, agentes, búsqueda híbrida).

## 7. Aprobación (2026-12-05)

Aprobado por el usuario con D1–D5 tal como se proponen. Modelo de medición: **externo** vía LiteLLM
(`doc-organize-answer` clasificado `external`; `ai_external_allowed` se activa solo en el proyecto de prueba).

**Cambios de alcance aprobados el 2026-12-06**, tras la medición:

- la medición se hace con un modelo **local**, `qwen3.5:9b` (32k, sin razonamiento), porque el de 27B no cabe en la GPU
  de 8 GB;
- prompt `answer_v2` y esquema acotado a 8 afirmaciones y 2 citas, porque con `answer_v1` los modelos pequeños se
  abstenían siempre;
- cierre con `GO_CONDICIONAL` aunque no se alcancen dos umbrales de D4 (ADR-019 §8).
