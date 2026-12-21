# Notificaciones al terminar y re-escaneos programados (mejoras opcionales del ROADMAP)

Estado: aprobado el 2026-12-11 e implementado (ver «IMPLEMENT»). Rama prevista: `feat/notificaciones-programados` desde `develop`.

## PLAN

### Objetivo

1. **Notificaciones**: quien lanza una ejecución de proyecto se entera en la app de que terminó (bien, con error o
   cancelada), aunque esté en otra página o haya cerrado la pestaña.
2. **Re-escaneos programados**: un editor guarda, por proyecto, un escaneo con sus opciones y una frecuencia (diaria
   o semanal, a una hora); el worker lo encola solo, con la misma validación que un escaneo a mano.

### Inputs

- **Módulos**: `app/db/models.py`, `app/jobs/queue.py` (`finish`, `close_orphans`), `app/jobs/worker.py`
  (`maintenance_once`), `app/domain/runs/service.py` (`enqueue`), dominio nuevo `app/domain/notifications/` y
  `app/domain/schedules/`, API `app/api/v1/notifications.py` y rutas en `projects.py`; frontend `features/notifications`
  y una sección «Programación» en el proyecto.
- **API pública (HTTP)**:
  - `GET /api/v1/notifications?unread=` (las del usuario, paginadas), `GET /api/v1/notifications/unread-count`,
    `POST /api/v1/notifications/{id}/read`, `POST /api/v1/notifications/read-all`.
  - `GET|PUT|DELETE /api/v1/projects/{id}/scan-schedule` (una programación por proyecto).
- **Contrato de entrada**: la programación guarda los mismos `ScanParams` que un escaneo a mano (carpetas guardadas,
  `force`, exclusiones, patrones), `frequency` (`daily`|`weekly`), `weekday` (0–6, solo semanal), `hour` (0–23,
  hora del servidor, `DOW_TIMEZONE` si existe; si no, UTC) y `enabled`.
- **Contrato de salida**:
  - Una notificación por run terminado de un usuario (`succeeded`, `failed`, `cancelled`), con operación, proyecto,
    estado y enlace al run; **nunca** rutas, texto de excepciones ni contenido de documentos.
  - Un disparo programado crea como mucho **un** run por franja, aunque haya varios workers.
- **Reglas de negocio**:
  - Solo notifican los runs con `created_by` y de operaciones de proyecto; los turnos del chat (cola `chat`) no, porque
    ya se ven en la conversación. El análisis exhaustivo (`analysis`) sí.
  - El run programado se lanza **en nombre de quien guardó la programación**, revalidando en cada disparo que sigue
    activo y con rol editor o superior en el proyecto, la cuota y el resto de `enqueue`. Si falla, no se encola: se
    guarda el motivo en la programación (`last_status`, `last_error_code`) y se notifica al dueño.
  - Si ya hay una escritura en cola o en marcha (`uq_runs_project_write`), la franja se **salta** (no se acumula ni se
    reintenta) y queda como `skipped_busy`.
  - Un escaneo programado notifica solo si falla o si encontró cambios (documentos nuevos, cambiados o borrados), para
    no llenar la bandeja con «sin cambios» cada noche.
  - Retención: las notificaciones leídas se purgan a los 30 días (tarea periódica con `claim_periodic`).
- **Restricciones técnicas**: sin dependencias nuevas, sin correo (no hay SMTP configurado; queda como ampliación),
  sin WebSocket: el contador se consulta cada 30 s (como `useSettings`) y al volver a la pestaña. Aviso del navegador
  (`Notification` API) opcional, solo con permiso concedido y con la pestaña abierta.
- **Motores**: SQLite y PostgreSQL (migración Alembic `3008`, reversible).
- **Archivos existentes relevantes**: sí; `queue.finish` y `close_orphans` son los dos únicos sitios donde un run
  termina (supuesto a verificar en IMPLEMENT); `claim_periodic` ya reparte tareas periódicas entre workers.

### Componentes y tipos

- Modelos: `Notification(id, user_id→users CASCADE, run_id→runs SET NULL, project_id→projects CASCADE, kind,
  status, operation, created_at, read_at)`, índice `(user_id, read_at, created_at)`.
  `ScanSchedule(project_id PK→projects CASCADE, owner_id→users SET NULL, params JSON, frequency, weekday, hour,
  enabled, next_run_at, last_run_id, last_status, last_error_code, updated_at)`.
- Dominio: `notifications.notify_finished(db, run)` (llamada desde `queue.finish` y `close_orphans`, en la misma
  transacción), `schedules.next_run(schedule, now)` (pura, con doctest) y `schedules.fire_due(db, settings, now)`.
- Disparo: en `maintenance_once`, `claim_periodic("scan_schedules", …, 1 min)`; cada programación vencida se reclama
  con un `UPDATE … SET next_run_at=:siguiente WHERE project_id=:p AND next_run_at=:vencida` (compare-and-set): solo
  el worker que actualiza una fila encola. Si el servidor estuvo parado, se dispara una vez y se salta a la siguiente
  franja futura (sin ráfagas).
- Frontend: campana en la cabecera con contador y lista (marcar leída, todas leídas, ir al run); formulario de
  programación en el proyecto (solo editor+), con la próxima ejecución y el último resultado. i18n es/en.

### Riesgos

- Funcional: escaneos programados que se pisan con escrituras manuales (mitigado: se saltan); bandeja ruidosa
  (mitigado: regla de escaneos sin cambios).
- Técnico: notificar dentro de `finish` añade una escritura en el camino crítico del worker; si falla, no debe dejar
  el run sin cerrar (se hace en la misma transacción y con prueba de fallo).
- Seguridad: un run lanzado en nombre de alguien que ya no tiene permiso (mitigado: revalidar en cada disparo);
  fuga entre usuarios o tenants en `/notifications` (filtrar siempre por `user_id` del usuario de la sesión).

## AUDIT_PLAN

- **Riesgos funcionales**:
  - Cambio de hora (DST): con `hour` en hora local, un día puede no existir la 02:00 o repetirse. `next_run` calcula
    en la zona y convierte a UTC; una franja inexistente se mueve a la hora siguiente y una repetida se dispara una
    vez (test).
  - Proyecto borrado o dueño borrado: CASCADE borra la programación; con dueño borrado (`SET NULL`) la programación
    se desactiva sola en el siguiente disparo y avisa a los administradores del proyecto.
  - Carpetas guardadas que ya no existen: lo detecta `_validate_scan` como en un escaneo a mano; queda en
    `last_error_code`.
- **Riesgos técnicos**:
  - Varios workers: `claim_periodic` + compare-and-set por fila evitan dobles disparos (test con dos reclamaciones).
  - LSP/ISP: `enqueue` ya recibe `actor` y `ctx`; el disparo construye un `RequestContext` de sistema
    (`source="schedule"`) para la auditoría, sin cambiar su firma. Interfaces pequeñas: dos funciones de dominio por
    módulo, síncronas como el resto del worker.
  - El SSE y el estado de los runs no cambian; las notificaciones son una tabla aparte.
- **Riesgos de seguridad**:
  - Las notificaciones no guardan textos libres: solo códigos (`kind`, `status`, `operation`, `error_code`) que el
    frontend traduce, así no hay XSS ni fuga de rutas.
  - Endpoints con el mismo control de sesión, CSRF y tenant que el resto; `scan-schedule` exige rol editor; auditoría
    al crear, cambiar o borrar una programación y en cada disparo.
  - Límite de una programación por proyecto y frecuencia mínima diaria: no hay forma de abusar del worker.
  - Pasar `/security-review` antes del PR.
- **Simplificaciones posibles**:
  - Sin cron libre: solo diaria o semanal a una hora (cubre el re-escaneo nocturno sin un parser de cron).
  - Sin preferencias de notificación por usuario en esta versión (todas activas); se añaden si se piden.
  - Sin correo ni push del navegador con la pestaña cerrada.
- **Veredicto: GO_CONDICIONAL**, con estas condiciones:
  1. Verificar en IMPLEMENT que `finish` y `close_orphans` son los únicos cierres de un run; si hay otros, notificar
     desde un único punto común.
  2. Tests de: doble worker (un solo run por franja), dueño sin permiso (no encola y notifica), escritura activa
     (`skipped_busy`), DST, aislamiento por usuario y tenant, y que un fallo al notificar no deja el run abierto.
  3. Migración `3008` reversible y probada en SQLite y PostgreSQL.
  4. `/security-review` sin hallazgos altos antes de abrir el PR.

## IMPLEMENT (2026-12-11)

Cambios respecto al plan, decididos al implementar:

- **Condición 1, cumplida**: un run solo se cierra en `queue.finish` (el runner, el worker y `close_orphans` pasan por
  ella) y al cancelar uno en cola (`runs.service.cancel`). La notificación va en `finish`, dentro de un *savepoint*: si
  falla, se pierde el aviso y el run se cierra igual (test).
- **Cancelaciones**: no notifican, ni las de un run en cola ni las de uno en marcha. Quien cancela ya lo sabe, y las
  paradas por tiempo agotado terminan en `failed` (sí notifican).
- **Aviso al momento**: ya existía (`RunNotifier`, Fase 10, con la pestaña abierta). Se mantiene; lo nuevo es la
  bandeja guardada en el servidor (la campana), que también cubre los escaneos programados.
- **Errores al disparar**: el código es el `code` del error o, si no tiene, el nombre de su clase en *snake_case*
  (`ProjectForbiddenError` → `project_forbidden`); el frontend lo traduce.
- **Escaneo programado**: siempre de todas las carpetas en la interfaz (la API admite un subconjunto) y con las opciones
  por omisión de un escaneo a mano; `force` y la vista previa se rechazan (422).
- **Zona horaria**: `DOW_SCHEDULE_TIMEZONE` (UTC por omisión), validada al arrancar.
