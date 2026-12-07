# TRACEABILITY

## Session metadata
- id: 2026-12-06-chat-fase15
- fecha: 2026-12-06 / 2026-12-07
- rama: feat/chat-fase-15
- skill: phase
- fase: PLAN + AUDIT_PLAN + IMPLEMENT + medición + AUDIT_CODE + VERSION (3.12.0)

## Prompt issued
/phase Fase: 15 · Alcance: iteración 1 (reordenación con embeddings) · doc_organize 3.0.0 fijado · sin GPU grande en
desarrollo (qwen3.5:9b; embeddings `qwen3-embedding:0.6b` en Ollama).

## Context supplied
- `00_CONTEXT_SNAPSHOT.md`, `PLAN.md` (D1–D5 aprobadas por el usuario)

## AI output summary
- Backend: `app/domain/chat/rerank.py` (RRF k=60, coseno); `integrations/doc_organize/embeddings.py`
  (`EmbeddingIndex` + `LlmClient` con contador); `_rerank` en `jobs/operations/chat.py` con la política de destino de
  la tarea `embed`, exclusión de carpetas «sin IA externa», tope de tiempo y vuelta a BM25 con aviso.
- Ajustes `chat_ai_rerank` (desactivado) y `chat_ai_rerank_candidates` (60); `AiTurnOut.rerank`; consumo `embed`.
- Frontend: textos de ajustes, avisos `rerank_unavailable`/`rerank_failed` y meta «Fuentes reordenadas».
- `scripts/measure_chat_answers.py --rerank`, cobertura de fuentes en el contexto y p95 de la recuperación.
- Medición (corpus real, 46 consultas): no cumple la puerta → queda desactivado por defecto (ADR-019 §11).
- Validación: backend 1020 passed, ruff, mypy, contrato al día; frontend 282 passed, lint, tipos, build; Zensical
  strict. E2E no ejecutados en local (se confían al CI).

## Artefactos generados

| Artefacto | Ruta | Estado |
|---|---|---|
| PLAN | `.ai/sessions/2026-12-06-chat-fase15/PLAN.md` | aprobado |
| IMPLEMENT | `backend/app/domain/chat/rerank.py`, `backend/app/integrations/doc_organize/embeddings.py` | completado |
| Medición | `build/private/chat_f15_*` (no versionado: corpus real) | completada |
| Logs | `build/logs/f15_*.txt` | — |

## Directrices para Futuras IAs
- **[medición]**: con Ollama en una GPU de 8 GB no se miden dos modelos en paralelo: alternar el modelo de respuestas
  y el de embeddings agota el tope de 30 s y da `rerank_failed` en casi todas las consultas.
- **[medición]**: `--rerank` amplía el tope de embeddings a `DOW_MEASURE_RERANK_SECONDS` (120 s) y el turno en lo
  mismo; las cifras de p95 de la recuperación son con la caché vacía.
- **[chat]**: la reordenación aplica la política de destino de la tarea `embed`, no la de `answer`; con destino
  externo los pasajes de carpetas «sin IA externa» no se envían, solo conservan su puesto BM25.
- **[frontend]**: `ai.test.tsx` › «sin configurar enlaza a la configuración» falla de forma intermitente (busca el
  enlace «Uso» sin esperar tras la redirección).

## Veredicto final
Veredicto: GO_CONDICIONAL (AUDIT_CODE)
Pendientes al cierre:
- La reordenación no cumple la puerta: queda como opción desactivada; repetir con un `held_out` mayor o un modelo de
  embeddings mejor.
- E2E confirmados solo en CI.
- VERSION hecha: 3.12.0 (CHANGELOG, versiones, ROADMAP); PARIDAD no aplica.
