# TRACEABILITY

## Session metadata
- id: 2026-12-05-chat-fase13
- fecha: 2026-12-05
- rama: feat/chat-fase-13
- skill: phase
- fase: PLAN + AUDIT_PLAN + IMPLEMENT + AUDIT_CODE + VERSION

## Prompt issued
`/phase` de la fase 13 del chat documental (consulta con IA). Texto completo en `00_REQUEST.md`.

## Context supplied
- `docs/plan/PROMPT_CHAT_DOCUMENTAL.md` v1.5
- ADR-014, ADR-017 y ADR-019 §7
- `DOC_ORGANIZE_GAPS.md`
- Wheel de doc_organize 2.16.0, y después 3.0.0
- `build/private/consultas_vd.json` (privado; solo para la medición)

## AI output summary
- **PLAN** (`PLAN.md`, 5134acd), con las decisiones D1–D5; el usuario las aprueba tal como se propusieron.
- **Backend** (0224ce5 … 53745c8):
  - cola `chat` y servicio `worker-chat`;
  - migración 3004;
  - tarea `answer` en la configuración de IA, con su destino y la huella del destino;
  - `PUT /projects/{id}/chat-ai`;
  - turnos con IA (202) y operación `chat_answer`: recuperar, ventana, generar, validar con un reintento y componer
    el texto en el servidor;
  - `summarize` por secciones y `compare` con `difflib`;
  - presupuesto por peticiones HTTP reales y nueva autorización antes de cada llamada.
- **Documentación** (ff062db):
  - ADR-020 (destino de la IA);
  - sección «Responder con IA» y 5 ajustes en `docs/guides/chat.md`;
  - G70 en `DOC_ORGANIZE_GAPS.md`.
- **Frontend** (91e3f23, d7f5e90): modo «Responder con IA», aviso de destino, progreso por fases, cancelación, fuentes
  y uso, y la tarjeta «Chat con IA» del proyecto. Etiquetas corregidas en 25627e5.
- **Script de medición** `backend/scripts/measure_chat_answers.py` y sus 3 tests (b9d6ae0). Solo escribe cifras
  agregadas y los umbrales de D4.
- **AUDIT_CODE**: hallazgos del backend (H1–H3, M1–M3, L1–L5) y del frontend (M1–M3, L4–L9) corregidos con tests:
  - backend: 248466c, f8bcc38, 766eeda, be5da74, 6a1cf61;
  - frontend: a0c437d, a736817;
  - contrato: `AiFieldOut.stale`, `info_requests`, `passages {sent,total}`, `chat_turn_conflict` y 422 al comparar
    dos salidas idénticas.
- **doc_organize 3.0.0 y regla de 2 semanas** (901e88f), por decisión del usuario:
  - doc_organize 3.0.0 exige docling 2.156.0, publicado hace 3 días, y la regla de 2 semanas lo impedía;
  - se retira la regla en todo el proyecto: `exclude-newer` y sus exenciones, `npm run safe` y el `cooldown` de
    Dependabot;
  - ADR-001 §6, SHARED, la guía de desarrollo, `DEPENDENCIAS.md` y ASVS actualizados.
- **Recuento de tokens del proxy** (5e3c9c0, G70 resuelto):
  - `count_tokens` antes de cada llamada, en `info_requests`;
  - una petición que no cabe en la ventana → `chat_model_incompatible` sin llamar al modelo;
  - truncado si `prompt_tokens` < 0,5 × recuento;
  - si el proxy no sabe contar, estimación por caracteres;
  - 3 tests nuevos.
- **Validaciones**:
  - backend: 978 passed, 53 skipped; ruff, mypy (200 ficheros) y `export_openapi --check` limpios;
  - frontend: format, lint, typecheck y vitest (276/277; el único fallo es un test inestable con carga que pasa solo);
  - E2E: 31/31 (un timeout con carga pasó al repetirlo);
  - `zensical build --strict` OK;
  - imagen Docker con `/api/health` `ok`, doc_organize 3.0.0 y los dos workers en marcha.
- **Medición con `doc-organize-agent`** (Ollama, local) desde el equipo de desarrollo:
  - las 28 consultas medidas acabaron en `ReadTimeout`; una petición mínima tampoco respondió en 10 minutos;
  - se paró y se repetirá desde otro equipo, con 300 s por llamada.
- **Medición en el equipo de desarrollo** (2026-12-06):
  - `doc-organize-agent` (`qwen3.8:27b`, 17 GB) no cabe en la GPU de 8 GB: solo ≈ 5 GB en VRAM, todo `ReadTimeout`;
  - entradas `bench-answer-qwen35-9b` (32k, `think: false`) y `bench-answer-qwen25-7b` (32k) en el `config.yaml` de
    LiteLLM (repositorio de doc_organize, solo despliegue);
  - con `answer_v1` y `qwen3.5:9b`: 0 respuestas de 46 (31 `no_evidence`, 9 errores, 6 aclaraciones). Diagnóstico con
    3 consultas: la fuente esperada llega y el modelo la ve, pero se abstiene; `qwen2.5` 7B igual o peor;
  - **prompt `answer_v2` y esquema acotado** (3b6e038): responde con lo que haya y limita a 8 afirmaciones y 2 citas;
  - **NFC en el script de medición** (07ec96c): los nombres en NFD no contaban como fuente esperada citada;
  - resultado con `answer_v2`: citas inválidas 0, abstención 0,75, fuentes esperadas citadas 0,55 (umbral 0,70),
    retiradas o rebajadas 0,25 (umbral 0,20), p95 79 s. Cifras en ADR-019 §8.
- **Versión 3.10.0**: `pyproject`, `__init__`, `.env.example`, lockfiles, `package.json` y `openapi.json`.

## Artefactos generados

| Artefacto | Ruta | Estado |
|---|---|---|
| PLAN | `.ai/sessions/2026-12-05-chat-fase13/PLAN.md` | aprobado |
| ADR-020 | `docs/adr/ADR-020-destino-de-la-ia.md` | aceptado |
| IMPLEMENT | `backend/app/{domain/chat,jobs/operations/chat.py,integrations/doc_organize/answer.py}`, `frontend/src/features/chat/` | completado |
| Script de medición | `backend/scripts/measure_chat_answers.py` | completado |
| Medición | `build/private/chat_fase13_answers.{json,md,log}` (privado) | completada (`GO_CONDICIONAL`) |
| ADR-019 §8 | `docs/adr/ADR-019-chat-documental.md` | completado |

## Directrices para Futuras IAs
- **[deps]**: desde el 2026-12-05 no hay plazo mínimo desde la publicación (ADR-001 §6). `uv lock` y `npm install`
  toman la última versión que resuelva; ya no existen `exclude-newer` ni `npm run safe`.
- **[deps]**: doc_organize 3.0.0 trae `torchaudio` y `mlx-audio` solo por el extra ASR de docling (imagen `av`). Las
  imágenes CPU y GPU no cambian.
- **[ia]**: `LlmClient.count_tokens` con un modelo de Ollama suele contar con el tokenizador de OpenAI
  (`count_source = local_estimate`). Por eso el umbral de truncado sigue en 0,5 y no se ajusta como si fuera exacto.
- **[ia]**: el recuento y `/model/info` no son facturables. Cuentan en `info_requests`, no en el presupuesto de
  llamadas del turno. Si `/utils/token_counter` falla, el proceso no vuelve a preguntar (`_NO_COUNTER`).
- **[medición]**: con Ollama, una entrada de LiteLLM sin `num_ctx` carga el contexto máximo del modelo (262 144 en
  `qwen3.5:9b`, 13 GB) y lo saca de la GPU. Toda entrada de medición lleva `num_ctx: 32768`.
- **[medición]**: un modelo nuevo en el `config.yaml` de LiteLLM no basta: la clave virtual solo da acceso a una lista
  de modelos y hay que añadirlo en la interfaz (`key_model_access_denied` si no).
- **[ia]**: los modelos pequeños ignoran los límites de longitud escritos en el prompt. El límite que cuenta es el del
  esquema (`MAX_CLAIMS`, `MAX_CITATIONS_PER_CLAIM` en `integrations/doc_organize/answer.py`).
- **[medición]**: `measure_chat_answers.py` compara rutas en NFC; cualquier comparación nueva de rutas esperadas con
  citadas debe normalizar igual.
- **[ia]**: Claude por `github_copilot/` en LiteLLM ignora `response_format` sin dar error y devuelve Markdown: con
  la tarea `answer` (y cualquier otra con salida estructurada) todo acaba en `ai_error`. `github_copilot/gpt-4.1`
  sí respeta el esquema; para Claude, Anthropic directo por LiteLLM. Hueco G71 en `DOC_ORGANIZE_GAPS.md`.
- **[ia]**: el proveedor `github_copilot` de LiteLLM no puede iniciar sesión dentro del proxy. El token se obtiene
  una vez con `docker exec -it … Authenticator().get_access_token()` y vive fuera del repositorio
  (`%USERPROFILE%\.litellm-copilot`, montado en `/copilot` con `GITHUB_COPILOT_TOKEN_DIR`). Copilot es un destino
  `external`.
- **[medición]**: ajustar el prompt mirando solo `dev` y comprobar `held_out` una vez: con `answer_v3`, `dev` subió
  0,59 → 0,63 y `held_out` bajó 0,56 → 0,50. Con 3–4 consultas sin respuesta, cada una mueve la abstención 0,25–0,33.
- **[medición]**: antes de medir con un modelo local, comprueba con una petición mínima que responde. Con Ollama
  colgado, todas las consultas acaban en `ReadTimeout` y no hay cifras.

## Veredicto final
Veredicto: GO_CONDICIONAL (aprobado por el mantenedor el 2026-12-06)
Medición posterior con `gpt-4.1` por Copilot (ADR-019 §8): 0 citas inválidas y retiradas 0,19, pero fuentes esperadas
citadas 0,58 y abstención 0,25. Claude Haiku 4.5 por Copilot no se pudo medir (G71).
Diagnóstico posterior: llega al contexto el 80 % de las fuentes esperadas; las que faltan son de preguntas naturales
mal recuperadas. `answer_v3` (más citas y regla 6 más estricta) se probó y se descartó (ADR-019 §8).
Pendientes para la siguiente versión:
- Recuperación de preguntas naturales (variantes de palabra y sinónimos).
- Probar solo la regla 6 de `answer_v3`, sin pedir más citas, con los dos modelos.
- Revisión humana de una muestra de 10 respuestas (D4): hecha el 2026-12-06 para la 3.11.0 (ADR-019 §9): 7 de 7 correctas y con citas válidas, 5 de 7 completas, 2 de 2 abstenciones.
- E2E específico del chat con IA contra el LiteLLM falso: no se hizo (cubierto por los tests de API).
