# F3 — Operación de análisis exhaustivo

Flujo `new_feature`. Origen: `.ai/sessions/2026-12-08-plan-pendientes/PLAN.md` (§F3, `GO_CONDICIONAL`: N y la puerta
se fijan aquí, antes de medir; se publica activado solo si pasa).

## PLAN

### Objetivo

Responder a peticiones del tipo «todo lo que dicen los documentos sobre X» o «lista de todos los X» recorriendo **todo
el ámbito** (o los candidatos de una búsqueda de alta cobertura), no los 12 pasajes de un turno. Es una **operación
aparte, no un turno**: se estima, se confirma, corre como job y deja un resultado con cobertura declarada.

### Flujo

1. **Estimación (sin IA, síncrona)** — `POST …/conversations/{id}/analysis/estimate` con la petición y el ámbito de
   la conversación:
   - Candidatos: búsqueda léxica de alta cobertura (cualquier término de la petición, sin corte por documento) dentro
     del ámbito, o «todo el ámbito» si el usuario lo elige.
   - Devuelve documentos, pasajes, llamadas, tokens estimados, tiempo estimado y destino; y lo que se deja fuera
     (carpetas «sin IA externa» con destino externo, documentos sin indexar o truncados).
   - Por encima del presupuesto (`analysis_max_calls`, `analysis_max_documents`) la estimación lo dice y no deja
     lanzar.
2. **Job `chat_analysis`** en una cola nueva `analysis`, con su propio servicio `worker-analysis` (concurrencia 1),
   para no quitar huecos a los turnos del chat.
   - *Map*: por documento, grupos de pasajes dentro del presupuesto (como el resumen, `plan_groups`); el modelo
     extrae **elementos** (texto breve + cita literal) con un prompt `analysis_v1` y el mismo esquema `GroundedAnswer`
     (cada afirmación es un elemento). Las citas se validan igual que en el chat; lo que no valida se descarta.
   - *Reduce* por código, sin IA: une por documento, quita duplicados exactos (texto normalizado + misma cita) y
     ordena por documento y página.
   - Progreso: documentos procesados / total. Cancelable; si se corta (cancelación, tiempo, llamadas), resultado
     **parcial** con lo procesado.
3. **Resultado**: artefacto del run (`outputs/analysis.json`, con cuota del workspace) y un resumen sin texto en el
   resultado del run (recuentos). Vista en la conversación: tabla por documento con cada elemento enlazado al visor
   de su fuente, cobertura arriba y exportación CSV/XLSX.
4. **Privacidad**: como el chat — la petición y los elementos solo los ve el autor de la conversación; el run solo
   lleva recuentos. Misma política de destino y filtro «sin IA externa».

Fuera de esta versión: «Localizar contradicciones» (pares ya agrupados, va con F4) y síntesis global por el modelo
(simplificación aprobada: reduce solo por código).

### Rutas

- Backend: `app/domain/chat/analysis.py` (estimación, plan de llamadas, reduce), `app/jobs/operations/analysis.py`,
  `app/domain/chat/prompts/analysis_v1.md`, API en el router del chat, `OperationSpec("chat_analysis",
  queue="analysis")`, ajustes `chat_analysis_enabled` (False), `analysis_max_documents`, `analysis_max_calls`,
  resultados `ChatAnalysisResult`.
- Compose: servicio `worker-analysis` (`DOW_WORKER_QUEUES: analysis`) con los mismos montajes de ubicaciones que
  `worker-chat` (lección de la 3.13 y del PR #221), y el E2E del compose.
- Frontend: botón «Analizar todo» en la conversación → diálogo con la estimación → vista del resultado.
- Script `scripts/measure_analysis.py` y tests.

### Medición y puerta (fijadas antes de medir)

- **Conjunto**: 6–8 peticiones exhaustivas sobre el corpus real (proyecto 44), cada una con la **lista completa** de
  elementos esperados. La lista la marca una persona (como en M3): yo preparo candidatos con búsquedas amplias y tú
  marcas cuáles son elementos de verdad. Se guarda en `build/private`.
- **N = 60 documentos** de ámbito como máximo para la puerta.
- **Puerta** (gpt-4.1, 2 pasadas): cobertura de elementos esperados ≥ 0,90 de media, precisión (elementos con cita
  válida que el etiquetado da por buenos) ≥ 0,80, dentro de `analysis_max_calls` y con 0 citas inválidas publicadas.
  Se registran llamadas, tokens y duración.
- Si no pasa: `chat_analysis_enabled` queda desactivado y se documenta, como F1 y F2.

## AUDIT_PLAN

- **Funcional**: un ámbito grande no cabe → la estimación lo dice antes y bloquea por encima del presupuesto; resultado
  parcial declarado. Elementos duplicados entre copias de un documento → reduce por texto y cita; se declara.
- **Técnico**: cola y servicio nuevos (compose, `DOW_WORKER_QUEUES`, E2E, montajes). El job reutiliza `_State`/`call`
  del chat (llamadas, tiempo, truncados, recheck) → extraer lo común a un módulo compartido sin cambiar el
  comportamiento del chat (los tests del chat lo cubren). Artefacto con cuota del workspace.
- **Seguridad**: inyección desde los documentos → el modelo solo extrae y cita, las citas se validan y el reduce es
  código. Mucho más texto sale a un destino externo → la estimación dice cuánto y adónde; carpetas «sin IA externa»
  excluidas. Elementos visibles solo para el autor; export solo para él.
- **Dependencia humana**: el etiquetado de las listas completas bloquea la puerta, no la implementación.

Veredicto: **GO_CONDICIONAL** — implementar detrás de `chat_analysis_enabled` (desactivado); activar solo si pasa la
puerta con el etiquetado de una persona.

## Cambios tras implementar (2026-12-11, aprobados)

- **Turno, no operación aparte**: el análisis es un turno `analyze` de la conversación en la cola `analysis` (su
  propio worker y presupuesto). Reutiliza privacidad, validación de citas, visor, detener y reintentar; el resultado
  vive en la conversación (no como artefacto del workspace) y se exporta a CSV.
- **Pasajes coincidentes, no documentos enteros**: en el corpus real cualquier petición tocaba 178–210 de 212
  documentos (~1500 llamadas). Ahora se recorren solo los pasajes que coinciden con la petición, agrupados por
  documento; si la petición tiene frases entre comillas, solo ellas eligen los pasajes (el resto dice qué extraer).
  «Todo el ámbito» recorre todos los pasajes del ámbito.
- **Tope por pasajes**: `chat_analysis_max_passages` (300) en lugar de 60 documentos; `chat_analysis_max_calls` (150)
  sigue. La puerta de calidad no cambia (cobertura ≥ 0,90, precisión ≥ 0,80, 0 citas inválidas).
- **Conjunto de medición** (en `build/private/etiquetado_analisis.xlsx`): 5 peticiones (ANS, indicadores,
  notificación de incidentes, normas UNE-EN ISO y una sin elementos), ~430 pasajes que marca una persona.
