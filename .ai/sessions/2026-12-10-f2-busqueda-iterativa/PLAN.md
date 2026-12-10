# F2 — «Preguntar» con búsqueda iterativa (agente)

Flujo `new_feature`. Origen: `.ai/sessions/2026-12-08-plan-pendientes/PLAN.md` (§F2) y el cierre de F1
(`2026-12-10-f1-mejoras-chat`, ADR-019).

## PLAN

### Objetivo

Un modo de «Preguntar» en el que el modelo, además de las fuentes de la búsqueda de siempre, puede **buscar otra vez**
con sus propias consultas antes de responder. Se activa con un ajuste de instancia **desactivado** hasta que pase su
puerta.

### Qué nos dice F1

- Con 120 candidatos están todas las fuentes esperadas; las que no llegan se pierden por el orden y el corte a 12
  pasajes. Una consulta reformulada (otros términos, un documento concreto) puede subirlas sin ampliar el corte.
- Lo que más falla es citar lo que sí llega (0,52 en `dev`). El agente no lo arregla por sí solo: se mide igual.

### Diseño

1. **Semilla = búsqueda de siempre.** El agente empieza con las mismas fuentes que hoy (`_answer` hasta la
   selección), así que nunca parte de menos. Las fuentes se numeran en el servidor (`S1`…).
2. **Herramienta `buscar_pasajes(consulta, documento?)`**, de solo lectura: `retrieve_passages` con el ámbito ya
   resuelto del turno (`visible`), el mismo corte por documento y el filtro «sin IA externa». Devuelve como mucho
   `chat_ai_agent_passages` (6) pasajes nuevos, ya numerados y redactados; los repetidos vuelven como «ya en S3».
   `leer_seccion` y `listar_documentos` del plan quedan fuera de la primera versión: se añaden si la medición muestra
   que hacen falta.
3. **Respuesta por `finish`** con el esquema actual (`GroundedAnswer`). Se valida con `library.validate` contra todas
   las fuentes numeradas y, si hace falta, el mismo reintento de hoy (una llamada normal, sin herramientas).
4. **Topes**: `chat_ai_agent_max_steps` (4) llamadas del agente, dentro de las llamadas y el tiempo del turno (D2);
   tokens con el presupuesto de contexto; cancelación con `CancelToken` enlazado a `ctx.cancelled`. Si el agente no
   termina, se responde de forma normal con las fuentes reunidas (nunca peor que hoy).
5. **Progreso**: fase `search` en el progreso del run (sin texto). Sin streaming de la respuesta final (simplificación
   ya aprobada en el plan de pendientes).
6. **Medición**: `measure_chat_answers.py --agent` (pasa por `_answer`, así que no hay otra ruta) más llamadas, pasos,
   consultas por turno y latencia p95.

### Rutas

- `app/integrations/doc_organize/answer.py`: `agent_answer(connection, messages, tools, limits, …)` (`AgentRunner`,
  `asyncio.run`, mismo mapeo de errores).
- `app/domain/chat/agent.py` (nuevo): registro de fuentes y la herramienta, sin IA (probable sin red).
- `app/jobs/operations/chat.py`: rama en `_answer` con el ajuste.
- `app/domain/chat/prompts/answer_agent_v1.md`: instrucciones del modo agente.
- Ajustes `chat_ai_agent` (False), `chat_ai_agent_max_steps` (4, 1–8), `chat_ai_agent_passages` (6, 1–12) en
  `config.py`, `settings/service.py` e i18n.
- Script de medición, tests, ADR-019, CHANGELOG.

### Puerta (fijada antes de medir)

- `dev`, 3 pasadas con `gpt-4.1`: fuentes esperadas citadas mejor que 0,52 por más de una consulta, sin empeorar
  abstención (0,40) ni retiradas (0,20), 0 citas inválidas.
- Si pasa en `dev`: `held_out` una vez. Activable solo con citadas ≥ 0,70 en `held_out`; si mejora sin llegar,
  queda desactivado y documentado. Se registran llamadas, tokens y latencia p95.

## AUDIT_PLAN

- **Funcional**: más llamadas y latencia por turno → topes y caída a la respuesta normal. El agente puede gastar los
  pasos sin `finish` → caída igual.
- **Técnico**: `AgentRunner` es asíncrono y el job síncrono → `asyncio.run` como `generate`. El contrato del turno
  (entrada, validación, resultado guardado) no cambia (LSP). Modelos que escriben las llamadas en el texto: lo cubre la
  librería (`calls_in_text`).
- **Seguridad**: inyección desde los documentos → una sola herramienta de solo lectura, ámbito comprobado en el
  servidor en cada llamada (el `visible` del turno y `recheck`), argumentos validados con su esquema y la misma
  validación de citas. Las consultas del agente no se guardan en el run ni en los logs (solo recuentos).
- **Destino externo**: sale más texto → misma política y filtro «sin IA externa» en cada búsqueda.

Veredicto: **GO** con el ajuste desactivado por defecto.
