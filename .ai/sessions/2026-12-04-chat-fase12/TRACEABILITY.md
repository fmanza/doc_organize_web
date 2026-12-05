# TRACEABILITY

## Session metadata
- id: 2026-12-04-chat-fase12
- fecha: 2026-12-04 – 2026-12-05
- rama: `feat/chat-fase-12` (desde `develop`)
- skill: phase (fase 12 del ROADMAP) + version_closure
- fase: PLAN + AUDIT_PLAN + IMPLEMENT + AUDIT_CODE + VERSION

## Prompt issued
`/phase` — Fase: 12 (Chat documental; especificación en docs/plan/PROMPT_CHAT_DOCUMENTAL.md, §18). Alcance: completa.
Mejoras opcionales: no. Restricciones: aplicar PROMPT_CHAT_DOCUMENTAL.md completo (v1.5); línea base, umbrales y
lecturas en ADR-019 §5 (etiquetas revisadas); doc_organize 2.15.2; huecos nuevos a continuación de G66; sin GPU; rama
`feat/chat-fase-12` desde `develop`; sesión en `.ai/sessions/2026-12-04-chat-fase12/`; medición con el conjunto privado
`build/private/consultas_vd.json` sin ajustar a las `held_out`.

## Context supplied
- `docs/plan/PROMPT_CHAT_DOCUMENTAL.md` v1.5 (§5–§8, §10, §13, §16–§19).
- `docs/adr/ADR-019-chat-documental.md` (§4 contratos propuestos, §5 línea base y lecturas).
- `docs/plan/DOC_ORGANIZE_GAPS.md` (G53–G66), `docs/plan/ROADMAP.md`, `.github/SHARED_INSTRUCTIONS.md`.
- Código de la fase 11 (`app/domain/search/`, `scripts/measure_chat_baseline.py`, `tests/chat_corpus.py`).
- Corpus privado de conversiones (213 documentos, carpeta de red; solo cifras agregadas salen de él).

## AI output summary
- PLAN (`PLAN.md`) con decisiones D1–D5; aprobado por el usuario («Si») con D1–D5 tal como se propusieron.
- Capa 1 (`7b7e797`): índice de pasajes (`app/domain/passages/`: texto, construcción, almacén por generación,
  consulta), lectura del JSON y recuento de páginas en la capa de integración (`conversion_json.py`, `pages.py`,
  `cache.failed_conversions`), operación `search_index` y `/search` sobre el índice. Pruebas unitarias y de jobs.
- Capa 2 (`73bafc3`): modelos y migración 3003, dominio `chat` (ámbito, recuentos y listados, servicio con
  idempotencia y revalidación), API `/conversations…`, `/chat/scope`, `/outputs/image`, `/outputs/annotations`;
  ajustes `chat_enabled`/`chat_retention_days` con purga diaria; borrado con el proyecto y el histórico. Suite backend:
  907 pasan.
- Capa 3 (`76be8ee`): página del chat, visor con ancla, cita y descripciones marcadas, interruptor de ajustes
  booleanos, i18n es/en, pruebas Vitest.
- Medición (`e9290c5`): `measure_chat_baseline.py --engine passages`; corpus real: recall@10 dev 0,886 / held_out
  0,933 / todas 0,896, naturales 0,82, p95 0,11 s, 53,4 MB (≈ 251 kB/doc), construcción 32 s. Repetida tras corregir
  el título (abajo): dev 0,886 / held_out 0,911 / todas 0,892, p95 0,12 s; umbrales D5 cumplidos.
- Docs (`00ff32e`): guía `docs/guides/chat.md`, ADR-019 §7, G67–G68, prueba de integración
  `tests/integration/test_passages_real.py` (2/2 en `backend-dev` con el volumen de modelos, 61 s).
- E2E (`46f5ae9`): `frontend/e2e/chat.spec.ts`.
- AUDIT_CODE con dos revisores independientes:
  - frontend: GO_CONDICIONAL (2 MEDIUM, 6 LOW) → todo corregido en `25e1db3`, con pruebas;
  - backend y seguridad: APROBADO CON CONDICIONES (3 MEDIUM, 4 LOW, 1 por verificar) → corregidos 1–7 en `788eb06`
    con pruebas (carpetas quitadas, errores de conversión con el origen caído, carrera de `seq`, búsquedas tras cambiar
    la exclusión, ejes con exclusión, NFC en carpetas, códigos sin letras).
- Verificación de la imagen 3.9.0 en un stack de compose aislado (`-p dow-fase12`, puerto 8091, volúmenes propios):
  `/api/health` 3.9.0 con la migración 3003. El E2E de documentos destapó una regresión: el título de cada resultado
  era el nombre del fichero (el `title` del JSON de doc_organize es `markdown_path.stem`). Corregido con
  `markdown_title` (primer encabezado del Markdown) y medición repetida.
- VERSION: 3.9.0 en `pyproject.toml`, `app/__init__.py`, `uv.lock`, `package.json`, `package-lock.json`,
  `.env.example`, `openapi.json`; CHANGELOG, ROADMAP, `.ai/product.md`, `.ai/architecture.md`, INDEX.

## Artefactos generados
| Artefacto | Ruta | Estado |
|---|---|---|
| PLAN | `.ai/sessions/2026-12-04-chat-fase12/PLAN.md` | aprobado |
| Índice de pasajes | `backend/app/domain/passages/` | completado |
| Chat (dominio y API) | `backend/app/domain/chat/`, `backend/app/api/v1/chat.py`, `alembic/versions/3003_chat_conversations.py` | completado |
| Frontend | `frontend/src/features/chat/`, `frontend/src/features/documents/renderMarkdown.ts` | completado |
| Medición | `backend/scripts/measure_chat_baseline.py --engine passages` (informe en `build/private/`, fuera del repo) | completado |
| Integración | `backend/tests/integration/test_passages_real.py` | 2/2 con Docling real |
| E2E | `frontend/e2e/chat.spec.ts` | 31/31 de la batería con la imagen 3.9.0 |
| Docs | `docs/guides/chat.md`, ADR-019 §7, DOC_ORGANIZE_GAPS G67–G68, ROADMAP, CHANGELOG | completado |

## Directrices para Futuras IAs
- **[índice]**: el `title` del JSON de doc_organize es siempre el nombre del fichero (`markdown_path.stem`); el
  título que se muestra y se pondera es `markdown_title` (primer encabezado del Markdown), con el nombre como respaldo.
- **[búsqueda]**: `/search` y el chat usan el mismo índice de pasajes (`projects/<id>/passages/g<ns>.db`, puntero
  `current`); `app/domain/search/index.py` (el `search.db` de la fase 11) solo lo usa `measure_chat_baseline.py
  --engine legacy` y sus pruebas.
- **[búsqueda]**: las palabras son opcionales (`OR` sin palabras vacías, prefijo desde 4 letras); frases entre comillas
  y códigos (`_CODE` en `passages/query.py`) son obligatorios. Con esta semántica, toda consulta sin respuesta trae
  algún resultado (4 de 4 en el conjunto privado): la abstención es de la fase 13.
- **[visibilidad]**: cualquier `visible(output, source, key)` debe empezar por `in_project(output, folders)`: las
  salidas de una carpeta quitada siguen en `Conversión/` y en el índice. `folder_of` compara en NFC.
- **[chat]**: un turno guarda la huella de la exclusión (`request.fingerprint`); si cambia, el turno entero (también
  una búsqueda) se devuelve `restricted`. Las fuentes con otra huella de pasaje salen `changed` y las de documentos
  que ya no están, `unavailable`.
- **[chat]**: las conversaciones son privadas del autor: `get_conversation` da 404 a cualquier otro, también al
  propietario del proyecto y a los administradores.
- **[índice]**: `update(..., conversion_errors=None)` conserva los errores de conversión de la generación anterior;
  `reindex_project` lo usa cuando no puede resolver el origen (si no, «todos los convertidos» parecería completo).
- **[integración]**: el recuento de páginas importa el cerrojo interno `docling.utils.locks.pypdfium2_lock` (G67):
  revisar al subir Docling.
- **[visor]**: `renderViewer` añade ids (`sec-<slug>`, `dow-quote`), `<mark>` y la etiqueta de descripción generada
  **después** de DOMPurify, que prohíbe `id` y `name` del documento; la normalización (NFC, sin tildes, minúsculas,
  espacios colapsados, por punto de código) debe seguir igual que `passages/text.py`.
- **[tests]**: en un heredoc de Bash, `\n` dentro de un literal de Python o TS acaba como salto de línea real; para
  parches con barras invertidas usar la herramienta Write o Edit.
- **[medición]**: `measure_chat_baseline.py` escribe solo cifras agregadas; el informe del corpus privado va a
  `build/private/`, nunca al repositorio, y la ruta de red no aparece en ningún fichero versionado.

## Veredicto final
Veredicto: GO
Pendientes al cierre:
- E2E y la imagen 3.9.0: hechos en el stack aislado (`/api/health` 3.9.0, migración 3003; Playwright 31/31,
  incluido `chat.spec.ts`). Falta actualizar el stack local del usuario (8080, aún 3.8.0) al publicar.
- Deuda LOW del AUDIT_CODE backend sin corregir: generación borrada entre leer el puntero y abrirla (500 improbable,
  no reproducido) y marca `building` huérfana tras un SIGKILL (dirección segura: cobertura parcial); `/outputs/image`
  y `/outputs/annotations` sin exclusión efectiva, igual que `/outputs` desde antes.
- `PARIDAD.md` no tiene fila para el chat (no existía en la web integrada).
