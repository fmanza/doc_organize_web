# PLAN — Fase 14: reutilización y entrega (chat documental)

Sesión `2026-12-06-chat-fase14`, rama `feat/chat-fase-14` desde `develop` (`c2b22a0`). Especificación:
`docs/plan/PROMPT_CHAT_DOCUMENTAL.md` v1.5 (§4, §10, §11.1, §13, §16, §19, §20); estado de partida: ADR-019 §8–§9.
Versión objetivo: **3.11.0** (junto con lo que ya está en `develop`: raíz, G71, tiempo del turno y revisión D4).

## 1. Requisitos de doc_organize

La columna «Requiere» de la fase 14 está vacía: no hace falta nada nuevo. Se sigue con 3.0.0. Los asistentes solo
cambian lo que la web ya envía (texto de la pregunta, instrucciones como mensaje de usuario, ámbito, operación);
ninguna API nueva de la librería. Sin huecos nuevos.

## 2. Historias (WB backend, WF frontend, WD docs)

**WB-1 Datos (migración `3005`, con `downgrade`).**
- `assistants`: `id`, `project_id` (FK `CASCADE`), `owner_id` (FK `users`), `kind` (`assistant` | `template`),
  `scope` (`personal` | `project`), `status` (`draft` | `published` | `archived`), `lock_version` (entero, control
  optimista), `current_version` (entero, nullable: la última publicada), `created_at`, `updated_at`.
- `assistant_versions`: `id`, `assistant_id` (FK `CASCADE`), `version` (entero, único por asistente), `published`
  (bool; las publicadas son **inmutables**), `name`, `description`, `instructions` (≤ 4 000 caracteres),
  `variables` (JSON, ≤ 10), `operation` (`search` | `answer` | `summarize` | `compare`), `default_scope` (JSON),
  `output_format` (`text` | `list` | `table`), `limits` (JSON: pasajes y llamadas, nunca por encima de los ajustes),
  `examples` (JSON, ≤ 5), `created_by`, `created_at`. El borrador es la versión con `published = false` (como mucho
  una por asistente).
- `chat_turns`: `assistant_version_id` (FK a `assistant_versions`, `SET NULL`) y en `request` una copia de nombre,
  versión y variables usadas, para que el turno diga siempre con qué se hizo aunque el asistente se borre.

**WB-2 Dominio `domain/chat/assistants.py`.**
- Crear, editar borrador (con `lock_version`: `409 assistant_conflict` si cambió), duplicar, publicar (copia el
  borrador a una versión nueva inmutable), archivar, desarchivar y borrar (solo si no tiene versiones usadas en
  turnos; si las tiene, se archiva).
- Visibilidad: `personal` solo su dueño; `project` todos los miembros. Crear personal: cualquier miembro. Publicar,
  editar o archivar uno de proyecto: `editor` u `owner` del proyecto.
- **Variables tipadas** (`text`, `document`, `domain`, `version`, `enum`) con nombre `[a-z_]{1,32}`, etiqueta,
  obligatoria, valores (enum) y longitud; la plantilla usa `{{nombre}}`. Render en el servidor, sin evaluación de
  código ni plantillas anidadas. `document` y `version` se validan contra el ámbito **actual** del usuario (mismo
  resolvedor que la fase 12); `domain` contra los dominios del contexto.
- **Intersección** al usar: operación permitida por el asistente ∩ modo IA disponible (ADR-020) ∩ permisos; límites
  = mínimo de los del asistente y los ajustes; el ámbito por defecto se recorta al autorizado. Un asistente nunca
  amplía nada.
- **Instrucciones**: van como mensaje de **usuario** delimitado («Instrucciones del asistente: …»), nunca en el
  mensaje de sistema; las reglas del prompt interno (`answer_v2`, citas, fuentes como dato) mandan. Sin IA solo se
  usan la plantilla, la operación y el ámbito.
- **Recursos iniciales** (§11.1) definidos en código, de solo lectura y con versión: «Buscar evidencias» (sin IA),
  «Resumir documento» (variable `document`) y «Comparar versiones» (variables `document` A y B). Se pueden duplicar
  para crear uno propio.
- Usuario borrado (ADR-016): sus asistentes personales se borran; los de proyecto publicados pasan al `owner` del
  proyecto (o se archivan si no hay otro). Proyecto borrado: cascada.

**WB-3 Importación y exportación.** Formato propio `doc_organize_web.assistant` con `schema_version: 1`: una versión
(nombre, descripción, tipo, instrucciones, variables, operación, ámbito por defecto **sin rutas de documento**,
formato, límites, ejemplos). Importar crea un **borrador personal** (nunca publica ni cambia ámbito), con validación
estricta (Pydantic `extra="forbid"`, ≤ 64 KiB, longitudes, sin HTML) y sin efectos si se rechaza (`422
assistant_import_invalid` con el campo). Exportar no incluye dueño, ids, proyecto ni turnos.

**WB-4 API** (`/api/v1/projects/{id}/assistants`, RFC 9457, auditoría de crear/publicar/archivar/borrar/importar):
- `GET …/assistants?kind=&status=&q=&limit=&offset=` (visibles para el usuario, incluidos los iniciales);
- `POST …/assistants` (crea borrador), `GET …/assistants/{aid}` (con borrador y versiones),
  `PUT …/assistants/{aid}/draft` (con `lock_version`), `POST …/{aid}/publish`, `…/archive`, `…/unarchive`,
  `…/duplicate`, `DELETE …/{aid}`;
- `GET …/assistants/{aid}/versions/{n}`, `GET …/assistants/{aid}/export`, `POST …/assistants/import`;
- `POST …/assistants/{aid}/preview` (render de la plantilla con variables y ámbito resultante, **sin llamar al
  modelo**);
- `TurnCreate` gana `assistant: {id, version, variables}` opcional: el servidor renderiza el texto, aplica la
  intersección y guarda la versión usada. Errores: `assistant_not_found`, `assistant_conflict`,
  `assistant_variable_invalid`, `assistant_operation_unavailable`.
- `scripts/export_openapi.py` + `npm run gen:api` en el mismo cambio.

**WF-1 Asistentes.** Página «Asistentes» en el menú del proyecto: lista (filtros tipo/estado/búsqueda, 25 filas),
editor (nombre, descripción, instrucciones, variables con su tipo, operación, ámbito, formato, límites, ejemplos),
vista previa sin modelo, publicar con confirmación, duplicar, archivar, exportar e importar. Estados de carga, vacío,
error y sin permiso; i18n `es`/`en`.

**WF-2 Uso en el chat.** Selector de asistente en el editor de la consulta: muestra instrucciones y variables antes
de usarlo; formulario de variables con validación; aviso si el asistente cambia entre turnos; el turno muestra
«Asistente X (v3)».

**WF-3 Tarjetas contraíbles.** Cada consulta y respuesta de la conversación se contrae y se expande (botón con
`aria-expanded` y `aria-controls`, teclado, estado anunciado); «Contraer todo / Expandir todo»; la preferencia no se
guarda en el servidor.

**WD-1 Guías.** `docs/guides/chat.md` (asistentes y plantillas, variables, versiones, importar/exportar, errores
frecuentes); guía de administración en `docs/guides/ia.md` y `docs/guides/despliegue.md`: modelos y destino,
privacidad, topes, índices, retención, tablas nuevas (finalidad, quién las gestiona, sensibilidad, retención y efecto
del borrado) y **despliegue reversible**: copia `app.cli backup`, subir `DOW_TAG`, comprobar, y vuelta atrás
(`alembic downgrade 3004`, `DOW_TAG` anterior, restaurar copia si hiciera falta) probada en local.

## 3. Decisiones (valor conservador mientras no respondas)

| # | Pregunta | Propuesta |
|---|---|---|
| D1 | ¿Los asistentes personales son del usuario (en todos sus proyectos) o de cada proyecto? | **De cada proyecto**: sus variables (documentos, dominios) dependen del proyecto y la revocación del §13 es la del proyecto. Llevarlo a otro proyecto = exportar e importar |
| D2 | Plantilla de pregunta frente a asistente | Una sola tabla con `kind`; la plantilla es un asistente sin instrucciones (solo texto con variables) |
| D3 | Recursos iniciales | En código, solo lectura y versionados; se duplican para personalizarlos |
| D4 | Borrar un asistente usado | Se archiva (los turnos conservan su versión); solo se borra si nunca se usó |
| D5 | Instrucciones del asistente en el prompt | Como mensaje de usuario delimitado, por debajo del sistema; las reglas de citas no se pueden cambiar |

## 4. Riesgos

- **Inyección por instrucciones**: el asistente de proyecto lo escribe un `editor`; se trata como texto de usuario y
  la validación de citas no cambia. Pruebas con instrucciones hostiles («ignora las fuentes»).
- **Variables con rutas**: `document`/`version` se resuelven contra el ámbito autorizado actual; nunca se acepta una
  ruta que no salga del índice (sin `..`, sin absolutas).
- **Concurrencia**: dos editores en el mismo borrador → `409` por `lock_version`; publicar es atómico.
- **Importación**: tamaño, profundidad y longitud acotados antes de parsear; nada se escribe si falla.
- **Migración**: `3005` añade tablas y una columna nullable; `downgrade` probado (vuelta atrás reversible).
- **Volumen**: listados paginados; sin efecto en el índice ni en el worker.

## 5. Pruebas

- Unitarias: render de variables, validación por tipo, intersección de límites y operación, esquema de import.
- API: CRUD y permisos por rol (viewer/editor/owner, otro tenant 404), versiones inmutables, `409`, archivado al
  borrar uno usado, importación maliciosa sin efectos, turno con asistente que guarda la versión, asistente editado
  tras su uso (el turno conserva la versión), usuario y proyecto borrados, instrucciones hostiles con LiteLLM falso.
- Migración: `upgrade`/`downgrade` de `3005` (`scripts/migration_roundtrip.py`).
- Frontend (Vitest): lista, editor, vista previa, selector y variables en el chat, tarjetas contraíbles (teclado y
  `aria-expanded`).
- E2E: crear y publicar una plantilla, usarla en el chat sin IA, contraer y expandir una tarjeta.
- Docs: `zensical build --strict`.

## 6. Paridad y fases

La web integrada no tenía chat: sin filas nuevas en `PARIDAD.md`. Fase 15 fuera: compartir en el tenant, Agent
Skills, agentes, convertir conversaciones en plantilla, «Localizar contradicciones» y «Lista de comprobación».
