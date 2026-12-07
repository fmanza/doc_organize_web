# CONTEXT SNAPSHOT

## Contexto del repositorio revisado

- `docs/plan/ROADMAP.md` (fase 15, lista abierta), `docs/adr/ADR-019-chat-documental.md` §8–§10, ADR-020
- `backend/app/jobs/operations/chat.py` (`_answer`), `backend/app/domain/passages/query.py` (`retrieve_passages`)
- doc_organize `v3.0.0`: `doc_organize/ai/embeddings.py` (`EmbeddingIndex`), `LlmClient.embed`
- `backend/scripts/measure_chat_answers.py` y los informes privados de la 3.11.0

## Estado actual observado

- `develop` y `main` en 8950f12 (v3.11.1), CI en verde. Fase 14 cerrada (3.11.0).
- ADR-019 §9: 8 de 51 fuentes esperadas (`dev`) se pierden por el orden de BM25; RRF con embeddings dio 0,86 de
  cobertura frente a 0,80/0,82.

## Estado Git relevante

- Rama activa: `feat/chat-fase-15` (desde `develop` 8950f12)
- Último tag: `v3.11.1`

## Clasificación metodológica

- Tipo principal: phase (fase 15, iteración 1: reordenación con embeddings)
- Consecuencia: PLAN con D1–D5 aprobado por el usuario antes de IMPLEMENT

## Gate G0 · Context Ready

Veredicto: GO
