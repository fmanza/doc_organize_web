# PLAN · Fase 15 (iteración 1) — Reordenación híbrida con embeddings

## Alcance
La fase 15 es una lista abierta («se decide caso a caso con su medición»). Esta iteración solo aborda el primer
candidato, el que ADR-019 §9 deja como siguiente paso: **reordenar con embeddings los pasajes de BM25** en los turnos
con IA. El resto (Agent Skills, AgentRunner, análisis exhaustivo, compartición, streaming G66, figuras G58/G60/G61,
prompt por modelo) queda fuera; la fase **no** se cierra con esta iteración.

### Historias
- WB-15.1 Como admin de instancia, activo la reordenación con embeddings para el chat con IA, eligiendo cuántos
  candidatos de BM25 se reordenan.
- WB-15.2 Como miembro, mis turnos con IA reciben las fuentes reordenadas (BM25 + embeddings con RRF) sin cambiar
  permisos, ámbito ni presupuesto; si los embeddings fallan, el turno sigue con BM25 y lo avisa.
- WB-15.3 Como mantenedor, mido la variante con las 46 consultas antes de activarla por defecto.

### DoD
Puerta de medición (fijada antes de medir): con `qwen3.5:9b` y `gpt-4.1`, cobertura de fuentes esperadas en los
pasajes (`dev`) ≥ 0,84 y `held_out` sin empeorar; fuentes citadas sin bajar; abstención y retiradas sin empeorar; p95
del paso de recuperación ≤ 3 s con caché caliente. Si no pasa, se deja desactivado por defecto y se registra.

## doc_organize
Nada nuevo: 3.0.0 (publicada). Firmas verificadas en el clon `v3.0.0`:
- `EmbeddingIndex(project_root, *, model, redacted)`; `await index.matrix(llm, texts, *, batch_size, task="embed")`
  (caché por texto en `<root>/.doc_organize/embeddings/<huella>/`).
- `LlmClient.embed(texts, *, task="embed")`; errores `AiError`/`AiResponseError`.
Se usan solo desde `app/integrations/doc_organize/`. Sin huecos nuevos.

## Decisiones (para aprobar)
- **D1 Dónde**: solo turnos con IA (`answer`, y los pasos de resumen/comparación que recuperan). La búsqueda sin IA
  sigue siendo BM25 puro (determinista, sin llamadas externas).
- **D2 Cómo**: BM25 trae `candidates` pasajes (por defecto 60, máx. 200) con la misma visibilidad; se embeben consulta
  y pasajes; RRF (k = 60) entre el orden BM25 y el coseno; después `per_document` y `max_passages` como hoy. Igual
  que el experimento de la 3.11.0 (0,86 en `dev`).
- **D3 Ajustes** (instancia, admin): `chat_ai_rerank: off | embeddings` (por defecto `off` hasta pasar la puerta) y
  `chat_ai_rerank_candidates`. Usa el modelo y la conexión de la tarea `embed` existente.
- **D4 Privacidad**: la tarea `embed` debe tener destino clasificado; con `external`, solo si el proyecto admite IA
  externa, y los pasajes de carpetas «sin IA externa» se quitan **antes** de embeber (como hoy antes de responder).
  Si no se cumple, no se reordena (aviso `rerank_unavailable`), nunca se envía.
- **D5 Caché y fallo**: caché de vectores en `data/projects/<id>/embeddings/` (volumen local, ADR-005; no la
  ubicación destino); se borra con el proyecto y al reconstruir el índice si cambia el modelo. Fallo o tiempo agotado
  del embedding → BM25 con aviso `rerank_failed`; cuenta en el tiempo del turno y en el registro de uso (`embed`).

## Contrato HTTP
- `GET/PUT /api/v1/settings` (o el recurso de ajustes de chat existente): `chat_ai_rerank`, `chat_ai_rerank_candidates`.
- Turno: `warnings` admite `rerank_unavailable` y `rerank_failed`; `result.retrieval = {rerank: "bm25"|"embeddings"}`.
- Sin endpoints nuevos ni eventos SSE nuevos (la fase `retrieve` ya existe). Contrato regenerado.

## Datos
Sin migración de `config.db` (ajustes en el almacén de ajustes existente). Caché de vectores en ficheros.

## Ficheros del sistema
Solo `state_dir(settings, project_id)/embeddings` (volumen `data`, resuelto por la app, no por el usuario); ninguna
ruta de ubicación nueva.

## Frontend
- Ajustes de instancia del chat: selector de reordenación y número de candidatos (con aviso si `embed` no tiene
  modelo o destino).
- Tarjeta del turno: «Fuentes reordenadas con embeddings» o el aviso correspondiente. i18n es/en.

## Riesgos
- Fuga a destino externo (mitigado por D4 y tests). Latencia (60 embeddings por turno; caché por texto).
- Tamaño de la caché (≈ 4 KB por pasaje con 1024 dimensiones): se informa en el estado del proyecto si hace falta.
- Concurrencia: dos turnos escribiendo la caché a la vez (la de doc_organize escribe por lote; verificar en tests).

## Pruebas
- Unit: RRF, corte por documento, fallback.
- API/worker: con `LlmClient` sustituido en la capa anticorrupción; destino externo bloqueado; carpetas locales
  quitadas antes de embeber; avisos; uso registrado.
- Frontend: ajustes y avisos. E2E: sin cambios (sin modelo en CI).
- Medición local (fuera del CI) con el harness de la fase 13; resultado en ADR-019 §11.

## Versión
3.12.0 (MINOR), con la fase 15 abierta.

## AUDIT_PLAN
- Arquitectura: doc_organize solo en la capa anticorrupción; el trabajo pesado sigue en el worker `chat`; ningún
  secreto en avisos, `run.json` ni registro de uso; sin SQLite en red (la caché va al volumen `data`).
- Los ajustes `chat_ai_*` ya son ajustes de instancia editables (`domain/settings/service.py`, grupo `chat`): los
  nuevos se añaden ahí, con su variable `DOW_CHAT_AI_RERANK*`.
- ADR-019 (§9 deja este paso) y ADR-020 (destino de la IA): D4 aplica la misma política a `embed` que a `answer`.
- Huecos nuevos en doc_organize: ninguno. PARIDAD: no aplica.
- Riesgo residual: la puerta de medición puede no pasar; en ese caso se publica desactivado y se documenta.

**Veredicto: GO** — a la espera de aprobación de D1–D5.
