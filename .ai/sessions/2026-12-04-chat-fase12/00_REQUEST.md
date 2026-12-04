# REQUEST

## Session metadata
- id: 2026-12-04-chat-fase12
- fecha: 2026-12-04
- rama: feat/chat-fase-12
- skill: phase
- fase solicitada: 12 · Chat documental — Consulta sin IA

## Solicitud original saneada

```text
/phase

Fase: 12 (Chat documental; especificación en docs/plan/PROMPT_CHAT_DOCUMENTAL.md, §18)
Alcance: completa
Mejoras opcionales: no
Restricciones: lee y aplica docs/plan/PROMPT_CHAT_DOCUMENTAL.md completo (v1.5) como especificación; línea base,
umbrales y lecturas para la fase 12 en docs/adr/ADR-019-chat-documental.md §5 (etiquetas revisadas). doc_organize
2.15.2; huecos nuevos a continuación de G66 en DOC_ORGANIZE_GAPS.md. Sin GPU. Rama feat/chat-fase-12 desde develop y
sesión en .ai/sessions/2026-12-04-chat-fase12/. Medición con el conjunto privado build/private/consultas_vd.json (no
ajustar a las held_out).
```

## Objetivo operativo de esta sesión
- Índice de pasajes por generación (§8.1–8.2) con puntero atómico, que sustituye a `search.db`.
- Consulta sin IA de extremo a extremo: búsqueda por palabras, frase y código exactos, operaciones estructuradas,
  conversaciones privadas, panel de fuentes y visor con resaltado y descripciones marcadas.
- Cobertura de páginas (§8.4) y modo degradado de JSON antiguos.
- Puertas 1, 2 y 4 del §17 en verde y recall comparado con la línea base del ADR-019 §5.

## Restricciones explícitas
- doc_organize 2.15.2 (sin modificarla); huecos nuevos desde G67.
- Sin GPU. Sin modelos en el modo sin IA (0 llamadas).
- Conjunto real privado fuera del repositorio; no ajustar a las consultas `held_out`.
- Detenerse tras AUDIT_PLAN hasta la aprobación.

## Resultado esperado
- PLAN + AUDIT_PLAN (`PLAN.md`), implementación con tests, OpenAPI y cliente regenerados, guía de usuario,
  `TRACEABILITY.md` con «Directrices para Futuras IAs» y release MINOR (3.9.0).
