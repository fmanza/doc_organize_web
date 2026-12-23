# TRACEABILITY

## Session metadata
- id: 2026-12-23-version-3.18.8
- fecha: 2026-12-23
- rama: `fix/3.18.8` (local, sin publicar)
- skill: hotfix + version_closure
- fase: IMPLEMENT + AUDIT_CODE + VERSION (plan aprobado antes de la sesión)

## Prompt issued
Implementar la 3.18.8 (ubicaciones y subidas) en local, sin push, PR ni etiquetas.

## Context supplied
- Plan e informe de la auditoría del 2026-12-23 (fuera del repositorio), SHARED y el código de la 3.18.7.

## AI output summary
- F0: reproducido sobre la 3.18.7: con 8 llamadas colgadas en una ubicación, otra sana agota su plazo y da 503.
- F1: `run_with_timeout(func, timeout, *, root)`: 8 llamadas por ubicación, por orden de
  llegada, y 64 en total (antes, 8 para todas). Con 4 y `threading.Semaphore`, el p95 de 30 peticiones a la vez con 100 ms
  de latencia pasaba de 0,4 s a 1,8 s.
- F2: `uploads.files._contains` busca la marca de macros por tramos de 1 MiB con solape.
- F3: ADR-007, CHANGELOG y versión 3.18.8.

## Artefactos generados

| Artefacto | Ruta | Estado |
|---|---|---|
| IMPLEMENT | `backend/app/domain/locations/paths.py`, `backend/app/domain/uploads/files.py` y quienes llaman a `run_with_timeout` | completado |
| Docs | ADR-007, `CHANGELOG.md` | completado |

## Directrices para Futuras IAs
- **[Ubicaciones]**: `root` de `run_with_timeout` es la carpeta de la **ubicación** (`container_path`), nunca la del
  proyecto: con la del proyecto habría un límite por proyecto y un NAS colgado agotaría el total.
- **[Ubicaciones]**: solo se rechaza al momento si las 8 llamadas agotaron ya su plazo; si están vivas, la siguiente
  espera su turno dentro de su propio plazo.
- **[Ubicaciones]**: la función que ejecuta `run_with_timeout` no puede llamar a su vez a `run_with_timeout`.

## Veredicto final
Veredicto: GO_CONDICIONAL
Pendientes al cierre:
- Imagen, `/api/health` en contenedor y E2E: los ejecuta el CI del PR.
- Sin probar con un montaje SMB/NFS colgado de verdad: la prueba simula la llamada que no vuelve.
