# PLAN — Fase 15, iteración 3: resumir y comparar mientras se escriben; G49; triaje del resto de la fase 15

Aprobado por el mantenedor el 2026-12-08 («Si a todo»).

## A. Streaming de resumir y comparar (web 3.14.0)

**Objetivo**: el borrador «Sin verificar» de la iteración 2 (ADR-019 §12) también en resumir y comparar; validación,
reintento y lo guardado, sin cambios.

- `backend/app/jobs/operations/chat.py`: `_compare` y cada parte de `_summarize` llaman a `_generate_and_validate(...,
  stream=True)`. En el resumen, `_accumulating` antepone al borrador de la parte en curso lo ya validado de las
  anteriores (tope `MAX_DRAFT_CLAIMS`: las últimas; `MAX_DRAFT_CHARS` por afirmación).
- `frontend/src/features/chat/ChatPage.tsx`: el borrador se pide en `answer`, `summarize` y `compare`.
- Sin cambios en doc_organize (3.4.0), base de datos, ajustes ni contrato de la API.
- Tests: borrador acumulado de un resumen de 3 partes, borrador de comparar, tope del acumulado; frontend: borrador de
  un resumen en curso.
- Medición: tiempo hasta el primer texto frente al total con documentos reales (ADR-019 §13).

## B. G49 — no se hace

Solo documentación: la librería lo descartó tras medirlo (DECISIONS_LOG de doc_organize, 2026-12-03). La fila pasa a
«Resueltos» como «No se hace», igual que G50 y G61.

## C. Resto de la fase 15 — triaje con medición

Sin implementación. Medir con los datos disponibles qué limita la respuesta (recuperación o cita) y qué modelos del
proxy aceptan imágenes; compartición en el tenant, a la espera de decisión de negocio.

## AUDIT_PLAN

- Riesgos funcionales: el borrador puede mostrar afirmaciones que la validación retira o que se unen entre partes
  (mismo caso que en «Preguntar», marcado «Sin verificar»); un resumen con más de 50 afirmaciones muestra las últimas.
- Riesgos técnicos: como mucho 2 escrituras por segundo y turno; `stream` ya existía con valor por defecto (sin cambio
  de firma). Ninguna llamada nueva a LiteLLM: la de la 3.4.0, verificada con los dos modelos.
- Seguridad y privacidad: el borrador sigue fuera de los eventos del run, solo por el endpoint privado; fuentes
  redactadas antes de enviarlas; si falla el guardado, solo el tipo de error en el registro.
- Simplificaciones: sin «parte k de n» en el borrador; sin ajuste nuevo (`chat_ai_stream`).

**Veredicto**: A GO; B GO (documentación); C NO_GO a implementar, GO_CONDICIONAL a la medición.
