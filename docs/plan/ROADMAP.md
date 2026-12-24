# ROADMAP — doc_organize_web (parte web)

Mismo formato que `util_bbdd_web/docs/plan/ROADMAP.md`: cada fase se implementa con `/phase <n>` y se cierra con una
MINOR `0.<n+1>.0`. Orden: de **solo lectura** a **escritura** (escaneo → duplicados → reorganización), para que roles,
ubicaciones `ro`, confirmaciones y auditoría estén probados antes de mover ficheros.

| Fase | Nombre | Versión | Requiere de doc_organize |
|---|---|---|---|
| 0 | Fundaciones ✅ (2026-10-31) | 0.1.0 | 0.9.3 (wheel de la release) |
| 1 | Identidad y multiusuario ✅ (2026-10-31) | 0.2.0 | — |
| 2 | Ubicaciones locales/red y ajustes ✅ (2026-10-31) | 0.3.0 | — |
| 3 | Proyectos y motor de ejecuciones ✅ (2026-11-01) | 0.4.0 | 0.10.0 (L-1, L-4, L-5) |
| 4 | Escaneo y conversión ✅ (2026-11-01) | 0.5.0 | 0.10.0 (L-2, L-6b) |
| 5 | Caché, resultados y descargas ✅ (2026-11-02) | 0.6.0 | 0.11.0 (L-7) |
| 6 | Duplicados ✅ (2026-11-02) | 0.7.0 | 0.12.1 (L-6, L-11a) |
| 7 | Contexto y taxonomías ✅ (2026-11-02) | 0.8.0 | 0.13.0 (L-8, L-8a…L-8c) |
| 8 | IA: clasificación, manifiestos y uso ✅ (2026-11-03) | 0.9.0 | 0.10.0 (L-3); cerrada con 0.13.0 |
| 9 | Multi-tenant y roles ✅ (2026-11-03) | 0.10.0 | — |
| 10 | Endurecimiento y release ✅ (2026-11-05, 1.0.0rc1; 2026-11-06, 1.0.0) | 1.0.0 | 1.0.0 (rc1 con 1.0.0rc2; la 1.0.0 fija la final, L-15) |

**DoD común**: comandos de desarrollo en verde (backend y frontend), OpenAPI exportado y cliente regenerado, migración
Alembic con `downgrade`, tests de autorización (401/403/404 e IDOR), imagen construida y `/api/health` 200, CHANGELOG,
guía de usuario de lo implementado, `TRACEABILITY.md` de la sesión y fila de `PARIDAD.md` marcada.

---

## Fase 0 — Fundaciones

> **Cerrada el 2026-10-31 (0.1.0)** con doc_organize 0.9.3, publicada para esta fase (G9 y G14). Sesión:
> `.ai/sessions/2026-10-31-fase0/`.

**Backend**
- WB-0.1 Estructura `backend/app` (capas de `ARQUITECTURA_PROPUESTA.md`), `pyproject.toml` con uv, `exclude-newer`.
- WB-0.2 `core/`: ajustes `DOW_*` con pydantic-settings + Docker secrets, logging JSON con `request_id`, RFC 9457.
- WB-0.3 `db/`: engine SQLite (WAL, `synchronous=NORMAL`, `busy_timeout`, `foreign_keys`), Alembic `0001` vacía.
- WB-0.4 `/api/health` (BD, worker, ubicaciones y modelos en fases siguientes) y SPA servida en `/`.
- WB-0.5 `integrations/doc_organize/` con `version.py` y test de arquitectura «solo esta carpeta importa doc_organize».
- WB-0.6 `scripts/export_openapi.py --check`.

**Frontend**
- WF-0.1 Vite + React + TS estricto, Mantine (tema claro/oscuro), React Router, TanStack Query, i18next `es`.
- WF-0.2 Cliente `openapi-fetch` + `schema.d.ts` generado; layout con navegación por fases; 404; página de salud.
- WF-0.3 ESLint, Prettier, Vitest + Testing Library, Playwright con un E2E de humo.

**Infra / gobierno**
- WD-0.1 Dockerfile multi-stage (`frontend-build`, `runtime`, `backend-dev`), compose `web` + `worker`, secretos,
  endurecimiento, healthcheck.
- WD-0.2 CI (backend, frontend, imagen + health), Dependabot con *cooldown* 14 días.
- WD-0.3 Configuración IA completa (ver `INSTRUCCIONES_IA.md`), ADR-001…006, ROADMAP, `DOC_ORGANIZE_GAPS.md`,
  `PARIDAD.md` (L-0); documentación con Zensical (`zensical.toml`, `zensical build --strict` en CI).
- WD-0.4 **Repositorio público** (adelantado el 2026-10-31: ramas protegidas, *secret scanning*, Dependabot, CodeQL, `SECURITY.md` y CI `docs` ya activos; queda añadir `backend`/`frontend`/`image` como checks obligatorios): `.gitignore` de secretos desde el primer commit, *secret scanning* + *push
  protection*, CodeQL (Python y TS), Dependabot *alerts*, `SECURITY.md` con reporte privado, protección de
  `main`/`develop`, fixtures sintéticos (detalle en `DECISIONES_Y_RIESGOS.md`).
- WD-0.5 `docker-compose.dev.yml` para Docker Desktop con carpetas locales como ubicaciones de prueba.

## Fase 1 — Identidad y multiusuario

> **Cerrada el 2026-10-31 (0.2.0).** Sesión: `.ai/sessions/2026-10-31-fase1/`.

**Historias**: como admin creo, desactivo y reactivo usuarios y asigno `admin`/`user`; como usuario inicio y cierro
sesión y cambio mi contraseña; como admin veo y revoco sesiones y consulto la auditoría.

- WB-1.1 Modelos `tenants` (fila `default`), `users`, `sessions`, `audit_log`; `pwdlib[argon2]`; cookie `__Host-` +
  CSRF (ADR-003); bloqueo por intentos; contraseñas comunes; `app.cli create-admin`.
- WB-1.2 Dependencias `current_user` / `require_admin`; endpoints `/api/v1/auth/*`, `/users`, `/sessions`, `/audit`.
- WF-1.1 Login (sustituye `login.html.j2`), guardas de ruta, menú de usuario, cambio de contraseña
  (`change_password.html.j2`), admin de usuarios (`admin_users.html.j2`) y sesiones.
- Tests: hash, bloqueo, CSRF, flags de cookie, IDOR, E2E de login.

## Fase 2 — Ubicaciones locales/red y ajustes administrables

> **Cerrada el 2026-10-31 (0.3.0).** Sesión: `.ai/sessions/2026-10-31-fase2/`. Sondeo bajo demanda (el periódico pasa
> al worker en la Fase 3); capacidades en subproceso por G15.

**Historias**: como admin registro ubicaciones (origen/destino, local/red, `ro`/`rw`), las pruebo y veo su estado;
como usuario exploro carpetas dentro de las ubicaciones a las que tengo acceso; como admin cambio ajustes sin reiniciar.

- WB-2.1 Modelo `locations` + validación contra `DOW_LOCATIONS_ROOT`, resolución segura de rutas (enlaces, `..`,
  autorización antes que existencia), sondeo `ok/degraded/unavailable` (lectura, escritura temporal, latencia, espacio).
- WB-2.2 `GET /api/v1/fs/browse?location=&path=` (sustituye `/api/fs/browse`, ya no parte de `Path.home()`), paginado.
- WB-2.3 `app_settings` con precedencia BD > entorno > defecto (ADR-012 de util_bbdd_web); ficha «capacidades de la
  instancia» (GPU, AV, LibreOffice, modelos presentes) desde `doc_organize.diagnostics` (L-9b).
- WF-2.1 Admin de ubicaciones con semáforo de estado; componente **explorador de carpetas** reutilizable
  (sustituye `_folder_browser_macros`); admin de ajustes; ficha de capacidades.
- Docs: guía «Montar carpetas de red» en el servidor Linux (`/etc/fstab` con CIFS/NFS, credenciales en fichero
  `0600` del host, *bind mount* bajo `/mnt`); en desarrollo (Docker Desktop) solo carpetas locales.
- Tests: escape de raíz con enlace simbólico, ruta UNC/relativa rechazada, ubicación caída → 503 problem details.

## Fase 3 — Proyectos y motor de ejecuciones

> **Cerrada el 2026-11-01 (0.4.0)** con doc_organize 0.10.0. Sesión: `.ai/sessions/2026-11-01-fase3/`. Decisiones del
> mantenedor: cualquier usuario crea proyectos (queda como propietario); la carpeta de salidas es nueva o vacía y
> pertenece al proyecto; renombrar solo cambia la BD; la vista previa es un run `dry_run`; el worker arranca por
> defecto y publica las capacidades; `noop` visible para editores. «Impacto» (`/impact`) se sustituye por la vista
> previa y «vaciar histórico» (`/clear-history`) llega en esta fase como run `history_clear`.

**Historias**: creo proyectos eligiendo origen(es) y destino; invito miembros; lanzo una ejecución, sigo su progreso
aunque cierre la pestaña, la cancelo y veo el historial **agrupado por ejecución**.

- WB-3.1 `projects` (origen = ubicación + subrutas; destino = ubicación `rw` + subruta), `project_members`; layout de
  estado en `/data/projects/<id>/` con `ProjectLayout` (L-4).
- WB-3.2 Cola sobre `runs` (`queue` cpu/gpu), worker con subproceso *spawn*, latido, cancelación, timeouts,
  huérfanos; SSE `GET /api/v1/runs/{id}/events` con `Last-Event-ID`; bloqueo de una escritura por proyecto.
- WB-3.3 Workspace por ejecución (`run.json`, `logs/run.log`, `outputs/`), `artifacts`, retención y cuotas; job `noop`.
- WB-3.4 Mover/renombrar/borrar proyecto (equivalente a `move_project_root`, `delete_project`) como runs auditados.
- WF-3.1 Selector y lista de proyectos (`project_selector.html.j2`), dashboard de proyecto (`dashboard.html.j2`),
  miembros, historial de ejecuciones, detalle con progreso en vivo (`aria-live`) y cancelación.

## Fase 4 — Escaneo y conversión

> **Cerrada el 2026-11-01 (0.5.0)** con doc_organize 0.10.0. Sesión: `.ai/sessions/2026-11-01-fase4/`. Requisito de
> entrada cumplido con una excepción de seguridad por paquete a `exclude-newer` (docling/docling-slim 2.142.0,
> docling-core 2.104.0, docling-parse 7.22.4, docling-ibm-models 4.0.4) y Pillow 13.0.0; conversión real probada.
> Decisiones del mantenedor: las carpetas guardadas son las carpetas de origen del proyecto, sin anidar; «forzar»
> exige propietario, todas las carpetas, vista previa y confirmación; quitar una carpeta ya escaneada se permite con
> aviso; modelos en el volumen `/models` con `models-init` (ADR-011). Mejora opcional incluida: variante GPU
> (grupos `cpu`/`gpu` en el lock, imagen `runtime-gpu`, `worker-gpu`), probada después con una GPU real (RTX 5070,
> 2026-11-01): EasyOCR y la caché de kernels de torch pasaron al tmpfs y `--easyocr` se descarga con `models-init-gpu`.
> Huecos nuevos: G16 (caché solo al final), G17 (carpeta de modelos), G18 (salidas sin el nombre de la carpeta: cada
> carpeta de origen es un ámbito propio, decisión del mantenedor) y G19 (listado fallido = carpeta vacía).

> **Requisito de entrada (seguridad)** ✅: Pillow ≥ 13.0.0 (41 alertas, 5 críticas) con docling-slim 2.142.0,
> docling-core 2.104.0, docling-parse 7.22.4 y docling-ibm-models 4.0.4, que levantan `pillow<13`. Cumplido en la
> 0.5.0 con excepciones por paquete a `exclude-newer`, retiradas el 2026-11-01 al suspenderse la regla de 14 días
> hasta la 1.0.

**Historias**: escaneo una o varias carpetas del origen con las opciones actuales (OCR, GPU, audio/vídeo, extraer
imágenes, descripción de imágenes, forzar); guardo carpetas frecuentes; veo errores de escaneo y el historial.

- WB-4.1 Operación `scan` → `ScanCommand.run_streaming` con `on_progress` y `cancel_token` (L-2); la opción GPU
  enruta a la cola `gpu`; validación de opciones contra las capacidades de la instancia.
- WB-4.2 Carpetas guardadas (`scanned_folders` en BD, sustituye `ScannedFoldersStore` JSON para la web).
- WB-4.3 Historial de escaneos y errores (`ScanRunReport`, `ScanErrorReport`) leídos de los ficheros que escribe la
  librería y resumidos en `runs`; endpoint de errores paginado.
- WF-4.1 Pantalla de escaneo (`folder_selector.html.j2`) con explorador, opciones con ayuda contextual
  (`_example_modal_macros`), progreso por documento y fase; página de errores (`scan_errors.html.j2`).
- Tests: escaneo incremental (sin cambios = 0 conversiones), cancelación a mitad, documento que supera el timeout.

## Fase 5 — Caché, resultados y descargas

> **Decisión del mantenedor (2026-11-01)**: antes de la fase se implementa L-7 en doc_organize (`doc_organize.export`)
> y se publica la **0.11.0**; la web la consume sin el rodeo de G8 (copiar `web/routes/downloads.py`).
>
> **Cerrada el 2026-11-02 (0.6.0)** con doc_organize 0.11.0. Sesión: `.ai/sessions/2026-11-02-fase5/`. Mejoras
> opcionales incluidas: búsqueda de texto completo (SQLite FTS5, `search.db` por proyecto) y copia de seguridad de
> `config.db` y de las cachés (`app.cli backup`/`verify-backup`; la restauración sigue en la Fase 10). Decisiones del
> mantenedor: la API importa `doc_organize.cache` solo al listar (sin Docling ni torch, test de arquitectura);
> exportar es de cualquier miembro y reindexar, de editor. Huecos nuevos G20–G23.

- WB-5.1 Lectura paginada y con búsqueda de `cache.db` (`CacheManager.count_entries`/`load_cache_page`).
- WB-5.2 Vista de un documento convertido (Markdown/JSON/imágenes) servida con rutas seguras y `Content-Type` fijo.
- WB-5.3 Exportaciones como runs: ZIP del proyecto (vista previa de tamaño), Excel de caché y de errores (L-7).
- WF-5.1 Tabla virtualizada de caché con filtros, visor Markdown saneado (DOMPurify) y JSON, descargas.

## Fase 6 — Duplicados

> **Cerrada el 2026-11-02 (0.7.0)** con doc_organize 0.12.1, publicada para esta fase (L-11a: ruta relativa en
> `duplicados/` y movimiento sin seguir enlaces, G24 y G26). Sesión: `.ai/sessions/2026-11-02-fase6/`. Mejora opcional
> incluida: informe Excel de los grupos. Decisiones del mantenedor: la búsqueda usa el hash de la caché más un `stat`
> y se rehashean solo los grupos que se aplican (G25); buscar, copiar y «solo informe» son de editor, mover de
> propietario; el modo «nombre parecido» se limita a 5 000 documentos sin agrupar.

**Historias**: veo los grupos de duplicados detectados (exactos y difusos), elijo qué conservar por grupo y aplico
con confirmación; si el origen es `ro` solo puedo generar informe o copiar a cuarentena.

- WB-6.1 `dedup_preview` (artefacto con grupos e id estable) y `dedup_apply` con los grupos revisados (L-6); modo seco
  obligatorio y caducidad de la vista previa (si el origen cambió, se recalcula); auditoría por fichero movido.
- WF-6.1 Resolutor de duplicados (`duplicates_resolver.html.j2`): comparación lado a lado, umbral difuso, política
  de conservación, confirmación explícita, informe final; aviso si la última ejecución ya resolvió los duplicados (hoy la página de revisión dice «no se detectaron duplicados» cuando el escaneo ya los movió).

## Fase 7 — Contexto y taxonomías

> **Cerrada el 2026-11-02 (0.8.0)** con doc_organize 0.13.0, publicada para esta fase (L-8: sitio con Zensical;
> L-8a…L-8c: reorganizar sin seguir enlaces, rutas del contexto públicas y plantillas como texto). Sesión:
> `.ai/sessions/2026-11-02-fase7/`. Mejora opcional incluida: exportar e importar plantillas como `.md`.
> Decisiones del mantenedor: sitio con token firmado y CSP `sandbox` en el mismo host (ADR-010); las plantillas
> personalizadas no usan nombres de las incluidas; contexto proyectado en `config.db`; G30 avisado (L-8d).

- WB-7.1 `taxonomy_templates` (incluidas + personalizadas en BD), CRUD admin de instancia.
- WB-7.2 Runs `context_build` / `context_delete`; contexto del proyecto (`GET/DELETE`).
- WB-7.3 Sitio Zensical (L-8) servido **aislado** (ADR-007 de util_bbdd_web: subdominio o `iframe sandbox` + CSP propia),
  sin ejecutar scripts del sitio en el origen de la app.
- WF-7.1 Página de contexto (`context.html.j2`), admin de plantillas (`taxonomy_templates_admin.html.j2`), visor del
  sitio.

## Fase 8 — IA: clasificación, manifiestos y uso

> **Cerrada el 2026-11-03 (0.9.0)** con doc_organize 0.13.0 (pedía 0.10.0, L-3). Huecos nuevos con rodeo: G33–G37
> (L-3a…L-3e). Paridad funcional cerrada; L-10 (deprecar la web integrada) se puede pedir ya (decisión D1). Sesión:
> `.ai/sessions/2026-11-02-fase8/`.

- WB-8.1 `ai_settings` por familia (LiteLLM uso, clasificación de dominio, clasificación de taxonomía, borrador de
  manifiesto, GitHub Copilot) cifrado con Fernet, nunca devuelto en claro (solo «configurado» + últimos 4).
- WB-8.2 Integración con los clientes `ai/` pasando `*Config` (L-3); timeouts, reintentos y presupuesto por run.
- WB-8.3 Panel de uso (LiteLLM, Copilot) con caché corta.
- WF-8.1 Configuración IA (`ai_settings.html.j2`), lanzamiento de clasificaciones y borradores de manifiesto, panel
  de uso.
- **Cierre de paridad** → doc_organize L-10 (deprecar la web integrada).

## Fase 9 — Multi-tenant y roles

> **Cerrada el 2026-11-03 (0.10.0)** con doc_organize 0.14.0 (la fase no pedía nada de la librería). Decisiones del
> mantenedor: roles = permisos de administración del tenant (los miembros de proyecto no cambian), usuarios únicos en
> la instancia, ubicaciones del admin de instancia (E1), tenant activo en la sesión (E2), solo se borran tenants vacíos
> (E3), los `admin` pasan a admin de instancia (E4) y `/auth/me` sin `role` (E5). Paridad completa ([ADR-013](../adr/ADR-013-multi-tenant.md)).
> Sesión: `.ai/sessions/2026-11-03-fase9/`.

- WB-9.1 Tenants activos (la columna `tenant_id` ya existe desde F1), admin de instancia, aislamiento en todas las
  consultas (test IDOR entre tenants), ubicaciones por tenant.
- WB-9.2 Roles personalizados con permisos (`admin_roles.html.j2`), migración de `admin`/`user` a roles base.
- WF-9.1 Admin de tenants (`admin_tenants.html.j2`), usuarios por tenant, roles; selector de tenant para el admin de
  instancia.

## Fase 10 — Endurecimiento y release 1.0

> **Cerrada el 2026-11-05 (1.0.0rc1)** con doc_organize 1.0.0rc2. La **1.0.0 (2026-11-06)** fija doc_organize 1.0.0
> (L-15), con la misma API. Mejoras opcionales incluidas: continuar un escaneo (M1), avisos al terminar (M2) y recursos de los
> workers (M3). También, por petición del mantenedor tras probar con documentos reales:
>
> - escaneos en tramos contra el OOM (G38, L-16);
> - listados paginados con la página en la URL;
> - Duplicados el primero en el proyecto;
> - sus cambios de prueba (menú del proyecto, aviso de `/mnt` vacía).
>
> GPU, LibreOffice y AV, verificadas en el equipo de desarrollo (RTX 5070, Docker Desktop + WSL2): en el servidor
> Linux queda como paso del despliegue. Carga: 100 000 documentos con todos los p95 por debajo de 500 ms
> ([ADR-015](../adr/ADR-015-endurecimiento.md), [ASVS L2](../security/ASVS_L2.md)). Sesión:
> `.ai/sessions/2026-11-05-fase10/`.

- OWASP ASVS L2 (`/security-review` completo) y remediación; cabeceras, CSP, rate limiting, `/metrics`.
- Backup/restauración de `config.db` y de `data/projects/*/cache.db` (`sqlite3 .backup`).
- E2E de todos los flujos; prueba de carga con el objetivo de diseño (100 000 documentos, listados paginados de
  caché y duplicados a ese tamaño); variantes GPU, LibreOffice y AV verificadas en el servidor Linux.
- doc_organize 1.0.0 publicada (L-11…L-15) y fijada en `uv.lock`.
- Reactivar la regla de versiones con ≥ 2 semanas (suspendida el 2026-11-01): `exclude-newer` en
  `backend/pyproject.toml` + `uv lock`, `--before` en npm, `cooldown: default-days: 14` en Dependabot; SHARED
  § «Dependencias», ADR-001 §6, `docs/guides/desarrollo.md` y `DEPENDENCIAS.md`.

## Chat documental

Especificación: [PROMPT_CHAT_DOCUMENTAL.md](PROMPT_CHAT_DOCUMENTAL.md) (v1.5, §18); justificación en
[AUDITORIA_CHAT_DOCUMENTAL.md](AUDITORIA_CHAT_DOCUMENTAL.md); reparto y flujo en
[CHAT_DOCUMENTAL_EJECUCION.md](CHAT_DOCUMENTAL_EJECUCION.md); decisión en
[ADR-019](../adr/ADR-019-chat-documental.md). Cada fase es un `/phase` con el DoD común y una MINOR de la serie 3.x
(la numeración `0.<n+1>.0` terminó con la 1.0).

| Fase | Nombre | Versión | Requiere de doc_organize |
|---|---|---|---|
| 11 | Inspección y línea base — **cerrada** (2026-12-04, 3.8.0; etiquetas revisadas por una persona) | 3.8.0 | — (consume 2.15.2) |
| 12 | Consulta sin IA — **cerrada** (2026-12-05, 3.9.0) | 3.9.0 | — (consume 2.15.2; rodeos de G53–G57, G59, G62, G67 y G68) |
| 13 | Consulta con IA — **cerrada** (2026-12-06, 3.10.0, `GO_CONDICIONAL`) | 3.10.0 | Tarea `answer` (G63), 3.0.0 (G70) |
| 14 | Reutilización y entrega — **cerrada** (2026-12-06, 3.11.0, `GO_CONDICIONAL`) | 3.11.0 | — (consume 3.0.0) |
| 15 | Ampliaciones justificadas — iteración 1 (reordenación, desactivada, 3.12.0); iteración 2 (respuesta mientras se escribe, 3.13.0); iteración 3 (resumir y comparar mientras se escriben, triaje, 3.14.0) | 3.12.0, 3.13.0, 3.14.0 | Según el caso (G58, G60, G61, G66…); consume 3.4.2 desde 3.14.2 (G74, G75) y 3.4.3 desde 3.14.3; 3.5.0 (G76); 3.5.1 (refactor interno, sin cambios de API); 3.5.2 (seguridad: tramos de ruta en `Reorganizer`); 3.5.3 (seguridad: sitio sin conexión; `force` con carpeta vacía) |

### Fase 11 — Inspección y línea base

> **Implementada el 2026-12-04 (3.8.0)** con doc_organize 2.15.2. Sesión: `.ai/sessions/2026-12-04-chat-fase11/`.
> Línea base medida sobre el corpus real del §2.5 (213 documentos; cifras agregadas y umbrales en el §5 del ADR-019:
> ventana de 768 tokens, repetido > 30 caracteres × 5, trigram solo en títulos y referencias). El §2.6 se reprodujo con
> el wheel de `uv.lock` (5/5 casos). Recall de partida con 46 consultas etiquetadas: recall@10 = 0,60 (preguntas
> naturales 0,18; palabras clave 0,85); p95 4,9 s, y el tope de 5 s no se cumplía en consultas con palabras vacías
> (corregido con un hotfix en la misma 3.8.0: máximo medido 3,0 s; ADR-019 §5).
> Una persona revisó las etiquetas el 2026-12-04. Desde entonces solo cuenta la versión vigente de cada documento, y
> con las etiquetas revisadas el recall@10 sigue en 0,60 y el p95 baja a 0,13 s. En 2 de las 5 consultas con versiones
> etiquetadas, la antigua sale antes que la vigente.

- WD-11.1 Esta sección del ROADMAP con las fases 11–15.
- WD-11.2 [ADR-019](../adr/ADR-019-chat-documental.md): decisiones, inventario, riesgos, contratos propuestos para las
  fases 12–13 y umbrales del §8.1.
- WD-11.3 Huecos G53–G66 en [DOC_ORGANIZE_GAPS.md](DOC_ORGANIZE_GAPS.md).
- WB-11.1 Arreglos previos de `/search`: exclusión efectiva al consultar (ADR-017), marca de documentos truncados y
  estado del índice (`ready`/`missing`/`building`) distinto de «sin resultados» (índice de esquema 2).
- WB-11.2 Medición reproducible `backend/scripts/measure_chat_baseline.py` (solo cifras agregadas), arnés de
  evaluación (`app/domain/search/evaluation.py`) y corpus sintético (`tests/chat_corpus.py`).
- WB-11.3 Prueba de integración del §2.6 con el wheel de `uv.lock` (`tests/integration/test_pdf_coverage_real.py`).
- WF-11.1 Búsqueda: estados del índice, aviso de truncados y nota de carpetas excluidas.
- **Cierre**: dependencias verificadas, alcance y criterios aceptados, línea base medida.

### Fase 12 — Consulta sin IA

> **Implementada el 2026-12-05 (3.9.0)** con doc_organize 2.15.2. Sesión: `.ai/sessions/2026-12-04-chat-fase12/`.
> Índice de pasajes por generación, chat «Buscar sin IA» (buscar, contar y listar) con conversaciones privadas y
> revalidación, y visor con sección, cita y descripciones automáticas marcadas. Puertas 1, 2 y 4 cubiertas por las
> pruebas de la API; casos de artefactos con JSON sintéticos en el CI y con Docling real en
> `tests/integration/test_passages_real.py`. Medición de cierre con las 46 consultas revisadas: recall@10 `dev` 0,886
> y `held_out` 0,911 (antes 0,60), preguntas naturales 0,82 (antes 0,18), p95 0,12 s (ADR-019 §7).

- WB-12.1 Índice de pasajes (`app/domain/passages/`) con las reglas del §8.1, cobertura de páginas de PDF y `/search`
  sobre él.
- WB-12.2 Conversaciones, turnos sin IA (buscar, contar, listar), ámbito y revalidación (`app/domain/chat/`,
  migración 3003); ajustes `chat_enabled` y `chat_retention_days`; imagen y anotaciones para el visor.
- WF-12.1 Página del chat, visor con ancla, cita y descripciones generadas; interruptor de ajustes booleanos.
- WD-12.1 Guía [Chat](../guides/chat.md), ADR-019 §7 y huecos G67–G68.

Índice de pasajes por generación con las reglas del §8.1, búsqueda exacta y por frase, operaciones estructuradas,
conversaciones privadas, panel de fuentes y visor con resaltado y descripciones marcadas; detección de cobertura de
páginas (§8.4). **Cierre**: uso de extremo a extremo con la IA desconectada; puertas 1, 2 y 4; casos de artefactos del
§19 (los que exigen Docling real, como pruebas de integración fuera del CI).

### Fase 13 — Consulta con IA

Cola `chat`, contrato y validación (§9), eventos de fase, cancelación, idempotencia, presupuestos, política de destino,
comprobación de ventana, resumen de un documento y comparación de dos versiones. **Cierre**: las cuatro puertas;
métricas frente a la línea base; pruebas de seguridad del §19.

> **Cerrada el 2026-12-06 (3.10.0)** con doc_organize 3.0.0 y veredicto `GO_CONDICIONAL`: medida con un modelo local de
> 9B (`qwen3.5:9b`), sin citas inválidas publicadas y con la abstención en el umbral, pero con las fuentes esperadas
> citadas en 0,55 (umbral 0,70) y las afirmaciones retiradas o rebajadas en 0,25 (umbral 0,20). Pendiente: medir con
> un modelo mayor. Cifras en [ADR-019 §8](../adr/ADR-019-chat-documental.md).

### Fase 14 — Reutilización y entrega

Asistentes y plantillas personales y de proyecto, versionados; importación y exportación JSON; guías de usuario y de
administración; despliegue reversible. En la conversación, las tarjetas de cada consulta y respuesta se pueden
**contraer y expandir** (accesibles con teclado y con el estado anunciado), para recorrer conversaciones largas.
**Cierre**: primera versión obligatoria completa y verificable.

> **Cerrada el 2026-12-06 (3.11.0)** con veredicto `GO_CONDICIONAL`: asistentes y plantillas versionados, importación y
> exportación, tarjetas contraíbles y migración reversible `3005`. Pendiente: confirmar en CI el E2E del tema, que
> falla en local sin relación con la fase.
>
> **Condición cumplida el 2026-12-08**: el E2E del tema (`theme.spec.ts`) pasa en CI, en la ejecución de `develop`.

### Fase 15 — Ampliaciones justificadas

Reordenación o búsqueda híbrida, Agent Skills (subconjunto), agentes con `AgentRunner`, análisis exhaustivo,
compartición en el tenant, streaming de texto, consulta visual de figuras. Se decide caso a caso con su medición; lo
descartado o pendiente se registra. **Cierre**: mejora demostrada sin degradar permisos, privacidad ni presupuesto.

> **Iteración 1 (2026-12-07, 3.12.0)**: reordenación de los pasajes con embeddings (RRF) como ajuste de instancia
> **desactivado**. Medida con `qwen3.5:9b` y `gpt-4.1`: sube las fuentes en el contexto de `dev` a 0,86, pero no
> cumple la puerta (`held_out` pierde una fuente; con gpt-4.1 cita menos y retira más; con qwen la recuperación pasa de
> 3 s). Cifras en [ADR-019 §11](../adr/ADR-019-chat-documental.md).

> **Iteración 2 (2026-12-07, 3.13.0)**: la respuesta a «Preguntar» se ve mientras se escribe, marcada «Sin verificar»
> y solo para el autor (doc_organize 3.4.0: `stream_json` y `parse_partial_json`), **activada** por defecto. Primer
> texto a 9,9 s de 16,6 s con `qwen3.5:9b` y a 1,7 s de 2,3 s con `gpt-4.1`
> ([ADR-019 §12](../adr/ADR-019-chat-documental.md)).

> **Iteración 3 (2026-12-08, 3.14.0)**: resumir y comparar también se ven mientras se escriben. Con `qwen3.5:9b`, el
> primer texto de un resumen de 3 partes llega a 12,6 s de 118 s; con `gpt-4.1`, a 1,8 s de 13,8 s. Triaje del resto
> ([ADR-019 §13](../adr/ADR-019-chat-documental.md)): la siguiente candidata son los agentes (búsqueda iterativa);
> el análisis exhaustivo no se hace por ahora; compartir en el tenant espera decisión de negocio; la consulta visual es
> viable con los modelos actuales, a falta de decidir el destino de las imágenes.

> **Plan del resto (2026-12-08)**: compartir conversaciones en el tenant **se descarta por el momento** (decisión del
> mantenedor). Orden aprobado: mantenimiento de dependencias (3.14.2), mediciones con un `held_out` ampliado a mano,
> agentes, análisis exhaustivo como operación aparte, Agent Skills (subconjunto) y consulta visual describiendo las
> figuras al convertir (imágenes solo a destinos locales). Como `gpt-4.1` está retirado en Copilot, las mediciones
> pasan a usar también Claude Sonnet 5.5 y Claude Haiku 5.5.

## Mejoras opcionales (decidir al planificar)

Ejecuciones programadas (re-escaneo nocturno por proyecto), notificaciones al terminar, subida de documentos desde el
navegador (con antivirus), tokens de API personales, búsqueda de texto completo (SQLite FTS5) sobre el Markdown
convertido, migración de `config.db` a PostgreSQL.

> **Hechas (web 3.16)**: notificaciones guardadas al terminar una ejecución (la campana de la cabecera, además del aviso
> al momento de la Fase 10) y re-escaneo programado por proyecto, diario o semanal.
>
> **Hecha (web 3.17)**: subida de documentos desde el navegador, con cuarentena, comprobación del tipo por contenido y
> antivirus (ClamAV); ver [Subir documentos](../guides/subidas.md).
>
> **Hecha (web 3.19, requiere doc_organize 3.7.0)**: páginas que faltan, conversiones a medias, originales borrados y
> extensión en el nombre de las salidas, por proyecto.
>
> **Hecha (web 3.19.1, requiere doc_organize 4.0.0)**: de los conflictos de versión se conserva la más nueva por su
> número, y solo se agrupan dentro de la misma carpeta (G81).
>
> **Hecha (web 3.20, requiere doc_organize 4.1.0)**: exclusiones que se mantienen aunque cambie el original, palabras
> clave completas por proyecto con su comparación en «Calidad», y aviso de decisiones y conversiones ilegibles (G82–G84).
>
> **Hecha (web 3.21, requiere doc_organize 4.1.0)**: turno entre proyectos en la cola, copia de seguridad periódica con su
> estado en Ajustes, contexto que se cancela y solo copia lo que cambió (G86), y tiempos de conversión por documento.
>
> **Hecha (web 3.22, con doc_organize 4.2.0)**: medida de citas que reconoce las copias, libro para que una persona
> etiquete más preguntas de control, y partes a la vez al resumir y analizar, apagadas por defecto
> ([ADR-019 §14](../adr/ADR-019-chat-documental.md)). Quedan para cuando haya medidas reales: activar las partes a la vez,
> un modelo de reordenación y la búsqueda en proyectos muy grandes.
>
> **Hecha (web 3.22.1)**: avisos en vivo acotados y guardados también en `run.log`, y cabecera adaptada a pantallas
> estrechas. Por dentro, datos y presentación separados en el chat, los duplicados y el contexto.
>
> **Hecha (web 3.23, requiere doc_organize 4.3.0)**: rehacer solo las salidas perdidas o dañadas (G85), recuentos por tipo y
> subcarpeta con «Solo convertidos a medias» (G80), y copia del contexto que también ahorra en Docker Desktop (G88). Por
> dentro, el contexto se guarda con `ContextBuilder.save` (G87).
>
> **Hecha (web 3.23.1)**: la imagen pasa a Debian 13, los avisos de la imagen con corrección publicada bloquean el CI de
> `develop` y se corrige el alta simultánea de ubicaciones.
