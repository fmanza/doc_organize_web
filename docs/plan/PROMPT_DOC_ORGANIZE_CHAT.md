# Prompt para doc_organize: API del chat documental (L-20…L-22)

Prompt para lanzar en el repositorio **doc_organize** (no en la web), con su `/new-feature`. Cubre la prioridad 1 de
[`TAREAS_DOC_ORGANIZE.md`](TAREAS_DOC_ORGANIZE.md) (huecos G63–G65), que bloquea la fase 13 de doc_organize_web. La
prioridad 2 (L-23…L-27, formato de conversión) va en un lanzamiento aparte cuando esta esté publicada.

Verificado en doc_organize 2.15.2 (2026-12-05): `AiTask = Literal["classify", "enrich", "taxonomy_design", "agent",
"embed", "dedup"]` y `AI_TASKS` en `core/models.py`; `TaskSettings` ya tiene `model`, `virtual_key`, `max_tokens` y
`timeout_s`; `DEFAULT_MAX_TOKENS` y `default_model_alias` por tarea; `ai/settings.py` lee `…MODEL_<TAREA>` y
`…VIRTUAL_KEY_<TAREA>` recorriendo `AI_TASKS`; `ai/prompts` rechaza tareas fuera de `AI_TASKS`; `LlmClient` tiene
`complete_json`, `complete_with_tools` y `embed`, y no lee `/model/info`.

---

```text
/new-feature

Objetivo: API de la librería para la consulta con IA del chat documental de doc_organize_web (su fase 13), en una
MINOR 2.16.0 aditiva: tarea de IA `answer` (L-20, G63), modelos de respuesta fundamentada con validación determinista
de citas (L-21, G64) y lectura de capacidades del modelo desde LiteLLM (L-22, G65). Especificación del consumidor:
doc_organize_web/docs/plan/PROMPT_CHAT_DOCUMENTAL.md §2.4, §9 y §15 (léela del clon local de la web, solo lectura).

Módulo(s) o clase(s) afectadas:
- src/doc_organize/core/models.py: AiTask, AI_TASKS, DEFAULT_MAX_TOKENS (y los modelos nuevos de L-21 o un módulo propio, p. ej.
  src/doc_organize/ai/grounding.py; decídelo en el PLAN).
- src/doc_organize/ai/llm_client.py: LlmClient.model_info (L-22).
- src/doc_organize/ai/settings.py y src/doc_organize/ai/prompts/: comprobar que `answer` entra sin cambios o ajustarlos.
- src/doc_organize/__init__.py (__all__), documentación de la API pública, CHANGELOG.

API pública esperada:
1. L-20 — `AiTask` y `AI_TASKS` incluyen "answer". `default_model_alias("answer") == "doc-organize-answer"`;
   `DEFAULT_MAX_TOKENS["answer"]` con un valor propuesto y justificado en el PLAN; `settings_from_env` lee
   `…MODEL_ANSWER` y `…VIRTUAL_KEY_ANSWER`. La tarea tiene modelo, clave, `max_tokens` y timeout propios: no reutiliza
   `agent`. Decide en el PLAN si la librería empaqueta un prompt `answer` (la web compone el suyo y versiona su prompt
   interno; si no hay prompt empaquetado, `get("answer")` debe dar un error claro y documentado).
2. L-21 — Modelos Pydantic v2 públicos:
   - `Citation(source_id: str, quote: str | None)`; `quote` ≤ 300 caracteres; None solo para fuentes de agregación.
   - `Claim(text: str, kind: Literal["documented", "inference"], citations: list[Citation])`.
   - `GroundedAnswer(status: Literal["complete", "partial", "no_evidence", "needs_clarification"], claims: list[Claim],
     gaps: list[str], clarification: str | None)`, utilizable como `schema`/`parse` de `complete_json`.
   - Entrada de la validación: un tipo para la fuente suministrada en el turno, p. ej. `SourcePassage(source_id, text,
     kind)` con `kind` en text | table | generated | index | repeated | aggregate.
   - `validate_citations(answer, passages) -> CitationReport`, pura y determinista (sin IA ni E/S): por afirmación, sus
     citas válidas e inválidas con un motivo enumerado, y la afirmación resultante.
3. L-22 — `await LlmClient.model_info(task) -> ModelInfo`: ventana de entrada, salida máxima, herramientas
   (function calling) y salida estructurada (response_schema) del modelo de `task`, cada campo `None` si el proxy no lo
   dice. Lee `GET /model/info` de LiteLLM con la clave de la tarea en la cabecera (nunca en la URL, como L-3e) y busca
   el alias configurado. PENDIENTE DE VERIFICAR contra el código de LiteLLM los nombres exactos de los campos
   (`max_input_tokens`, `max_output_tokens`, `supports_function_calling`, `supports_response_schema`) y el filtro por
   modelo; documenta lo verificado.

Contrato de entrada:
- validate_citations recibe exactamente las fuentes enviadas al modelo en ese turno (source_id S1…Sn asignados por la
  web) y en la misma representación de texto que se le envió.

Contrato de salida:
- CitationReport dice, por afirmación: válida, rebajada a inference, o retirada; y el estado propuesto del conjunto
  (`partial` si se retiró alguna). La web decide el reintento único y compone el texto visible: la librería no
  reintenta ni llama a la IA.

Reglas de negocio (PROMPT_CHAT_DOCUMENTAL §9.2):
1. Toda cita debe referirse a un source_id suministrado; si no, inválida («fuente desconocida»).
2. `quote` debe aparecer en el texto de su fuente tras normalizar: NFC; sin diacríticos y en minúsculas carácter a
   carácter conservando la longitud (primer punto de código de su NFD y `lower()` solo si da un carácter; no
   `casefold`); espacios colapsados. Es la normalización de la web (`nfc`, `fold` y `squash` en
   doc_organize_web/backend/app/domain/passages/text.py): expónla como función pública y pruébala con NFD, tildes, ñ,
   «ß», saltos de línea y espacios no separables.
3. Una afirmación `documented` sin ninguna cita válida se marca para retirar (motivo «sin cita válida»).
4. Una cita a una fuente `aggregate` no exige quote.
5. `documented` solo se apoya en fuentes text o table. Si sus citas válidas son solo de `generated`, pasa a
   `inference` con el motivo «descripción automática». Solo `index` o `repeated` no basta: se retira.
6. Tablas: una cita que sea solo un número no es válida en una fuente `table`; propón en el PLAN una regla determinista
   para exigir la cabecera o la fila (p. ej. que la cita contenga además texto no numérico de la misma fila o de la
   cabecera) o déjala como PENDIENTE con su motivo.
7. `quote` vacía, de más de 300 caracteres o con solo espacios: inválida.

Restricciones:
- MINOR aditiva: ninguna firma existente cambia; un consumidor de 2.15.2 sigue funcionando sin tocarlo.
- Nombres nuevos en `__all__` (el test de la API pública debe cubrirlos); `mypy --strict` y docstrings con ejemplos
  ejecutables como el resto de `src/doc_organize/core/models.py`.
- Sin secretos en logs, errores ni repr (`virtual_key` con repr=False, como hoy).
- Pruebas solo con datos sintéticos y `httpx.MockTransport`; nada depende de red, GPU ni modelos.
- Sin dependencias nuevas.
- Release 2.16.0 con wheel y SHA-256, como las anteriores. Al terminar, deja en el CHANGELOG la nota para la web:
  G63–G65 resueltos y nombres públicos nuevos.

Motores o formatos afectados: ninguno de conversión; solo IA (LiteLLM Proxy).

Migraciones necesarias: ninguna (los ajustes guardados sin `answer` usan el alias por defecto).

Archivos existentes: src/doc_organize/core/models.py, src/doc_organize/ai/llm_client.py, src/doc_organize/ai/settings.py, src/doc_organize/ai/prompts/__init__.py, src/doc_organize/__init__.py,
tests de la API pública, de AiSettings y de LlmClient; documentación de la API y de la configuración de IA.
```

---

Tras la release, en la web: fijar 2.16.0 en `backend/pyproject.toml` (ADR-006), mover G63–G65 a «Resueltos» en
[`DOC_ORGANIZE_GAPS.md`](DOC_ORGANIZE_GAPS.md) y marcar L-20…L-22 con ✅ en
[`TAREAS_DOC_ORGANIZE.md`](TAREAS_DOC_ORGANIZE.md).
