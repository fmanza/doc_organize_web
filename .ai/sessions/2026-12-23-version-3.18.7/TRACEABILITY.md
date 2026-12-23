# TRACEABILITY

## Session metadata
- id: 2026-12-23-version-3.18.7
- fecha: 2026-12-23
- rama: `claude/api-identidad-3-18-7-686536` (local, sin publicar)
- skill: hotfix + version_closure
- fase: IMPLEMENT + AUDIT_CODE + VERSION (plan aprobado antes de la sesión)

## Prompt issued
Implementar la 3.18.7 (API, identidad y permisos) en local, sin push, PR ni etiquetas.

## Context supplied
- Plan e informe de la auditoría del 2026-12-23 (fuera del repositorio), SHARED y el código de la 3.18.5.

## AI output summary
- F0: `tests/api/test_event_loop.py` reproduce el bloqueo (4 casos en rojo sobre la 3.18.5).
- F1: `core/threads.run_blocking`; `put_gold`, `put_file` y `uploads.service.receive` hacen lo síncrono en hilos.
- F2: `change_password` comparte contador y bloqueo con `login`, cierra la sesión que bloquea y renueva la que acierta.
- F3: ficha ASVS contrastada, con enlace a cada evidencia; ASVS 5.0 y auditoría de vulnerabilidades en `MEJORAS.md`.
- F4: versión 3.18.7. Backend 1166 pruebas pasadas y 51 saltadas (Windows), frontend 304, ruff, mypy, OpenAPI,
  cliente generado, build y `zensical build --strict` en verde.

## Artefactos generados

| Artefacto | Ruta | Estado |
|---|---|---|
| IMPLEMENT | `backend/app/core/threads.py`, `backend/app/domain/uploads/service.py`, `backend/app/domain/identity/auth.py` | completado |
| Docs | `docs/security/ASVS_L2.md`, ADR-003, guía de usuarios y sesiones | completado |

## Directrices para Futuras IAs
- **[API async]**: en una ruta `async def`, lo síncrono va con `core/threads.run_blocking`, no con `run_in_threadpool`:
  si cancelan la petición, espera al hilo antes de que la limpieza toque la sesión de BD o el fichero.
- **[Subidas]**: `_Reception.discard` no borra una subida ya confirmada; una cancelación durante el cierre la deja en
  cuarentena y caduca sola.
- **[Identidad]**: la única regla de bloqueo es `auth._count_failure`; el 400 con la cuenta ya bloqueada es igual al de
  contraseña errónea a propósito, y solo el fallo que bloquea da 401.
- **[Pruebas]**: `service.hashlib` es el módulo global: sustituir `sha256` en él rompe los tokens de sesión. Se
  sustituye el nombre `hashlib` del módulo probado.
- **[Zensical]**: las anclas conservan las tildes (`#detrás-de-un-proxy-tls`).

## Veredicto final
Veredicto: GO_CONDICIONAL
Pendientes al cierre:
- Publicar antes la versión que da a la API la IP real detrás del proxy.
- Imagen, `/api/health` en contenedor y E2E: los ejecuta el CI. La suite del backend ya pasó en Linux (`backend-dev`): 1216
  pasadas y 1 saltada.
- Conflicto esperado de versión y CHANGELOG con la 3.18.6.
