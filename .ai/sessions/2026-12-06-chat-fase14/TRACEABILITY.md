# TRACEABILITY

## Session metadata
- id: 2026-12-06-chat-fase14
- fecha: 2026-12-06
- rama: feat/chat-fase-14
- skill: phase
- fase: PLAN + AUDIT_PLAN + IMPLEMENT + AUDIT_CODE + VERSION (3.11.0)

## Prompt issued
/phase Fase: 14 · Alcance: completa · Mejoras opcionales: no · Restricciones: doc_organize 3.0.0 fijado; develop ya
contiene cambios sin publicar para la 3.11.0 (raíz, G71, tiempo del turno, revisión D4); incluir tarjetas contraíbles;
sin GPU grande en desarrollo (qwen3.5:9b).

## Context supplied
- `00_CONTEXT_SNAPSHOT.md`, `PLAN.md` (D1–D5 aprobadas por el usuario)

## AI output summary
- Backend: tablas `assistants` y `assistant_versions` (migración `3005`), `chat_turns.assistant_version_id`; dominio
  `app/domain/chat/assistants.py`; API `/api/v1/projects/{id}/assistants`; `TurnCreate.assistant`; instrucciones
  delimitadas en el mensaje de usuario; `min(instancia, asistente)` en pasajes; reasignación al borrar un usuario.
- DELETE responde 200 con `{deleted, assistant}` (FastAPI no admite 204 con cuerpo opcional).
- Frontend: página Asistentes y plantillas, editor, vista previa, importar/exportar; selector y variables en el
  compositor; marca «Asistente X (vN)»; tarjetas contraíbles con `aria-expanded` y Contraer/Expandir todo.
- Docs: `chat.md`, `ia.md`, `despliegue.md` (3.11, downgrade 3004), ADR-019 §10, CHANGELOG `[Unreleased]`.
- Validación: backend 1020 passed (ruff, mypy, contrato al día); frontend 281 passed, lint, tipos, build; Zensical
  strict sin avisos; E2E en stack aislado `dow-fase14` (8091): 30/31, falla `theme.spec.ts` (no tocado por la fase,
  reproducible en local); `chat.spec.ts` con plantilla y tarjetas contraíbles pasa.

## Artefactos generados

| Artefacto | Ruta | Estado |
|---|---|---|
| PLAN | `.ai/sessions/2026-12-06-chat-fase14/PLAN.md` | aprobado |
| IMPLEMENT | `backend/…assistants…`, `frontend/src/features/assistants/`, `frontend/src/features/chat/` | completado |
| Logs | `build/logs/fase14_build.txt`, `build/logs/fase14_e2e.txt` | — |

## Directrices para Futuras IAs
- **[api]**: FastAPI rechaza al importar una ruta con `status_code=204` que devuelve cuerpo opcional; usar 200 con un
  modelo `{deleted, …}`.
- **[tests]**: dos ficheros de test con el mismo nombre en `tests/unit` y `tests/api` rompen la colección completa;
  dar nombres distintos.
- **[frontend]**: `Collapse` y `Textarea autosize` de Mantine fallan en jsdom (`addEventListener` de undefined): usar
  `hidden` y `rows`.
- **[e2e]**: en Windows `COMPOSE_FILE` separa con `;`; usar `-f` explícitos y `-p dow-faseNN` con `DOW_PORT` aparte.
- **[chat]**: los asistentes nunca amplían ámbito, permisos ni límites; sus instrucciones van delimitadas en el
  mensaje de usuario (ADR-019 §10).

## Veredicto final
Veredicto: GO_CONDICIONAL (AUDIT_CODE)
Pendientes al cierre:
- Confirmar en CI que `theme.spec.ts` pasa (fallo local ajeno a la fase).
- VERSION hecha: 3.11.0 (CHANGELOG, versiones, ROADMAP); PARIDAD no aplica (la paridad ya era completa).
