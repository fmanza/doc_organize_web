# Trazabilidad — Fase 15, iteración 3

| Artefacto | Ruta | Estado |
|---|---|---|
| PLAN | `.ai/sessions/2026-12-08-chat-fase15-iter3/PLAN.md` | aprobado (2026-12-08) |
| IMPLEMENT | `backend/app/jobs/operations/chat.py`, `frontend/src/features/chat/ChatPage.tsx` | completado |
| Tests | `backend/tests/api/test_chat_ai.py`, `frontend/src/features/chat/chatAi.test.tsx` | verdes |
| Medición | ADR-019 §13 (script fuera del repo: documentos privados) | completada |
| G49 | `docs/plan/DOC_ORGANIZE_GAPS.md` | cerrado: no se hace |

## Directrices para Futuras IAs
- **[medición]**: medir con el alias `bench-answer-qwen35-9b` (contexto 32 768), no con `qwen3.5:9b` a secas: con 4 096
  tokens la petición de resumir se trunca y el modelo no devuelve JSON (`AiResponseError`).
- **[medición]**: `gpt-4.1` por Copilot ya no aparece con ese nombre para la clave de medición; el alias es
  `bench-answer-copilot`.
- **[visión]**: `/model/info` del proxy solo declara `supports_vision` en Copilot; los modelos de Ollama se comprueban
  enviando una imagen.

## Veredicto final
A GO (implementado y medido), B GO (documentación), C triaje registrado en ADR-019 §13.
