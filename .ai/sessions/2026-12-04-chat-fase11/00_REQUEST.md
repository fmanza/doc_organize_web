# REQUEST

## Session metadata
- id: 2026-12-04-chat-fase11
- fecha: 2026-12-04
- rama: feat/chat-fase-11
- skill: phase
- fase solicitada: 11 · Chat documental — Inspección y línea base

## Solicitud original saneada

```text
/phase

Fase: 11 (Chat documental; especificación en docs/plan/PROMPT_CHAT_DOCUMENTAL.md, §18)
Alcance: completa
Mejoras opcionales: no
Restricciones: lee y aplica docs/plan/PROMPT_CHAT_DOCUMENTAL.md completo (v1.5) como especificación de la fase;
justificación en docs/plan/AUDITORIA_CHAT_DOCUMENTAL.md. doc_organize 2.15.2; huecos nuevos desde G53 en
DOC_ORGANIZE_GAPS.md. Sin GPU. Autorizo commits en la rama feat/chat-fase-11; push, PR, releases y despliegues los
hace el usuario.
```

## Objetivo operativo de esta sesión
- Dar de alta las fases 11–15 en el ROADMAP, redactar ADR-019 y registrar los huecos G53+.
- Corregir `/search`: exclusión efectiva al consultar, marca de truncado y «índice no disponible» distinto de «sin
  resultados».
- Script reproducible de medición (artefactos de conversión y búsqueda actual, solo cifras agregadas), arnés de
  evaluación y corpus sintético.
- Prueba de integración que repite el §2.6 con el wheel de `uv.lock`.

## Restricciones explícitas
- No modificar doc_organize; solo `integrations/doc_organize/` la importa.
- Parada obligatoria tras AUDIT_PLAN.
- Commits solo en `feat/chat-fase-11`; push, PR, release y despliegue los hace el usuario.
- Sin GPU. Solo documentos sintéticos y cifras agregadas en el repositorio.

## Resultado esperado
- PLAN y AUDIT_PLAN en `PLAN.md` de esta carpeta; tras aprobación, la implementación y la release 3.8.0.
