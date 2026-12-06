# REQUEST

## Session metadata
- id: 2026-12-06-chat-fase14
- fecha: 2026-12-06
- rama: `feat/chat-fase-14` desde `develop` (`c2b22a0`)
- skill: phase
- fase solicitada: Fase 14 del chat documental — Reutilización y entrega

## Solicitud original saneada

```text
/phase
Fase: 14
Alcance: completa
Mejoras opcionales: no
Restricciones: doc_organize 3.0.0 fijado; develop ya contiene cambios sin publicar para la 3.11.0 (raíz, G71,
tiempo del turno, revisión D4) que saldrán en la misma versión que la fase 14; incluir tarjetas contraíbles en la
conversación (añadido al ROADMAP); sin GPU grande en desarrollo (modelo local qwen3.5:9b)
```

## Objetivo operativo de esta sesión
- Asistentes y plantillas de pregunta personales y de proyecto, versionados e inmutables al publicarse (§11.1).
- Importación y exportación JSON de formato propio, con esquema versionado y validación estricta.
- Tarjetas de consulta y respuesta contraíbles en la conversación.
- Guías de usuario y de administración, y procedimiento de despliegue reversible (vuelta atrás documentada).

## Restricciones explícitas
- doc_organize 3.0.0 sin cambios (no hace falta nada nuevo de la librería).
- Una sola versión, 3.11.0, con lo que ya hay en `develop`.
- Sin adelantar la fase 15: ni compartir en el tenant, ni Agent Skills, ni agentes, ni convertir conversaciones en
  plantilla.
- Solo documentos sintéticos en tests y E2E.

## Resultado esperado
- Migración `3005`, dominio, API, cliente generado, pantallas, tests y guías.
- ROADMAP con la fase 14 cerrada, CHANGELOG 3.11.0 y `TRACEABILITY.md` con directrices.
