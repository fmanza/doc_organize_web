# CONTEXT SNAPSHOT

## Contexto del repositorio revisado
- `.ai/product.md`
- `.ai/architecture.md`
- `.ai/standards.md`
- `.ai/runtime.md`
- `.ai/glossary.md`
- `docs/plan/PROMPT_CHAT_DOCUMENTAL.md` (v1.5): §3.3, §9, §12, §15, §18 y §19
- `docs/adr/ADR-019-chat-documental.md` (§7: estado de la fase 12)
- `docs/adr/ADR-014-uso-de-servicios-de-ia.md`
- `docs/adr/ADR-017-exclusion-efectiva.md`
- `docs/plan/DOC_ORGANIZE_GAPS.md` (G53–G69)
- `docs/plan/ROADMAP.md`
- `backend/app/integrations/doc_organize/ai.py`
- `backend/app/domain/chat/`
- `backend/app/domain/passages/`
- `backend/app/jobs/`
- Wheel de doc_organize 2.16.0 (y después 3.0.0) instalado: firmas de `doc_organize.ai.grounding`,
  `LlmClient.complete_json`, `model_info` y `count_tokens`

## Estado actual observado
- **develop**: web 3.9.0 (fase 12 publicada) con doc_organize 2.16.0 fijado (PR #193).
- **Validaciones** heredadas de la 3.9.0: CI en verde.
- **Cambios locales**: ninguno ajeno a la sesión.
- **Fase 12**: búsqueda sin IA sobre el índice de pasajes. Huecos G53–G62 y G66–G69 abiertos, con rodeos.

## Estado Git relevante
- Rama activa: `feat/chat-fase-13` (desde `develop`, 1f64380)
- Cambios locales pre-existentes: ninguno
- Último tag / versión publicada: `v3.9.0`

## Clasificación metodológica
- Tipo principal: phase
- Estado real de alcance: acotado (fase 13 del ROADMAP)
- Consecuencia: PLAN → AUDIT_PLAN → aprobación → IMPLEMENT → AUDIT_CODE → VERSION

## Gate G0 · Context Ready
Veredicto: GO
Condiciones pendientes (si aplica):
- Ninguna: doc_organize 2.16.0 trae la tarea `answer`, `grounding` y `model_info` (G63–G65 resueltos).
