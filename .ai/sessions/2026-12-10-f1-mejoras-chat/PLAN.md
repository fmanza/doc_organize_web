# F1 — Mejoras del chat documental guiadas por M3

Sesión: 2026-12-10 · Flujo: `/new-feature` (PLAN → AUDIT_PLAN → IMPLEMENT → AUDIT_CODE → VERSION) · Versión
objetivo: web 3.15.0 si alguna mejora pasa su puerta.

## Entradas

| Campo | Valor |
|---|---|
| Objetivo | Que las preguntas con IA citen las fuentes esperadas (≥ 0,70 en `held_out`) y se abstengan cuando no hay respuesta (≥ 0,75), sin empeorar retiradas (≤ 0,20) ni publicar citas inválidas (0) |
| Módulos | `app/jobs/operations/chat.py` (`_answer`), `app/domain/chat/answer.py` (`select_sources`), `app/domain/chat/rerank.py`, `app/core/config.py`, `scripts/measure_chat_answers.py` y sus tests |
| API pública | Sin cambios de endpoints ni de esquemas. Solo ajustes de instancia nuevos en `Settings`, todos con el comportamiento actual por omisión |
| Contrato de entrada | Pasajes de `retrieve_passages` ya filtrados por el ámbito del turno (`visible`, `expected_keys`) |
| Contrato de salida | Mismo `_Outcome`; `no_evidence` también cuando la evidencia no llega al umbral (C), con su aviso |
| Reglas de negocio | Nunca mostrar documentos fuera del ámbito; no inventar versiones (solo se usan los grupos del contexto); umbrales calibrados en `dev`, nunca en `held_out` |
| Restricciones técnicas | Sin dependencias nuevas; síncrono como hoy; sin cambios en doc_organize; los informes solo con cifras |
| Formatos | Índice de pasajes (SQLite) y contexto (`context.json` / `config.db`); sin cambios de esquema |
| Ficheros existentes | Sí: los de arriba y `.ai/sessions/2026-12-08-plan-pendientes/PLAN.md` (resultados de M3) |

## Datos de partida (M3, gpt-4.1 con reordenación)

| | `dev` (36) | `held_out` (32) |
|---|---|---|
| Fuentes esperadas citadas | 0,65 | 0,40 |
| Fuentes esperadas entregadas al modelo | 0,84 | 0,58 |
| Abstención | 2 de 3 | 1 de 6 |
| Retiradas o rebajadas | 0,20 | 0,22 |

## PLAN

### Paso 0 — Medir con el ámbito de producción (antes de cambiar nada)

`measure_chat_answers.py` mide hoy con `visible=None`: todos los convertidos y **todas las versiones**. En la web, el
ámbito por omisión es el contexto organizado con **solo las vigentes** (`scope.py`). La cifra de «versión antigua
antes que la vigente» (13 de 18) puede venir en parte de esto.

- `--context context.json --source-root …`: construye `visible` como el ámbito por omisión (documentos del contexto
  y, en cada grupo de versiones, solo la vigente), con la misma regla que `scope.resolve`, sin base de datos.
- Repetir la medición de gpt-4.1 con ese ámbito: es la **línea base real** de F1. Si con ella ya se cumplen
  puertas, se documenta y se descarta la mejora que sobre.

### Mejora A — Más documentos distintos en el contexto (M2 ampliado)

Hoy `per_document=3` y `max_passages=12`: el contexto puede quedarse en cuatro documentos. Las copias del mismo
texto (manuales casi iguales) ocupan huecos.

- A1: `chat_ai_per_document` (1–5, por omisión 3): pasajes como mucho por documento.
- A2 (M2): `select_sources` salta un pasaje cuyo `content_hash` ya está en la selección y deja el hueco a otro
  documento. La medición cuenta como acierto citar una copia equivalente.
- Medir 3, 2 y 1 por documento, con y sin A2, sobre `dev`; aplicar la mejor una sola vez a `held_out`.

### Mejora B — Versión vigente por delante

Solo si el paso 0 deja casos: cuando entran dos versiones del **mismo grupo del contexto**, la sustituida va detrás
de la vigente (reordenación estable, no la oculta, porque el usuario pudo pedir todas las versiones). Fuera de los
grupos del contexto no se infiere nada por el nombre del fichero.

### Mejora C — Abstenerse sin evidencia suficiente

- `chat_ai_min_similarity` (0–1, por omisión desactivado): con la reordenación activa, si el coseno del mejor pasaje
  con la pregunta no llega al umbral, el turno termina en `no_evidence` con el aviso `weak_evidence` **sin llamar al
  modelo**.
- Calibración solo en `dev`: el umbral más alto que no pierde ninguna consulta con respuesta de `dev`. Después se
  aplica una vez a `held_out`.
- Alternativa si el coseno no separa: instrucción del prompt (`answer_v3`) para abstenerse cuando las fuentes solo
  tratan el tema sin responder; se mide igual.

### Orden y puertas

1. Paso 0 (solo script): nueva línea base.
2. A → medir. B → medir (si aplica). C → medir. Cada mejora en su commit, con su ajuste.
3. Puerta final en `held_out`, con gpt-4.1 y con qwen3.5:9b: citadas ≥ 0,70, abstención ≥ 0,75, retiradas ≤ 0,20,
   0 citas inválidas. Lo que no pase se queda desactivado y documentado, como la reordenación en F15.

### Rutas afectadas

- `backend/scripts/measure_chat_answers.py`, `backend/tests/unit/test_measure_chat_answers.py`
- `backend/app/core/config.py` (ajustes nuevos), `backend/app/jobs/operations/chat.py`, `backend/app/domain/chat/answer.py`,
  `backend/app/domain/chat/rerank.py` (devolver la similitud máxima)
- Tests: `tests/unit/test_chat_answer*.py`, `tests/unit/test_chat_rerank.py`, integración del job de chat
- Docs: ADR-019 (umbral y su calibración), guía de configuración del chat, CHANGELOG, ROADMAP

### Tipos

- `RerankResult` (pasajes reordenados + similitud máxima) en `rerank.py`, o un `float | None` añadido a lo que ya
  devuelve `_rerank`. Sin tipos públicos nuevos.

## Resultado del paso 0 (2026-12-10)

`chat_f1_p0_copilot_rerank.json`: gpt-4.1, reordenación, ámbito `context_current` (212 documentos del contexto, 1
sustituido).

| | `dev` antes → paso 0 | `held_out` antes → paso 0 |
|---|---|---|
| Esperadas entregadas al modelo | 0,84 → 0,84 | 0,58 → 0,58 |
| Esperadas citadas | 0,65 → 0,57 | 0,40 → 0,35 |
| Abstención | 2/3 → 2/3 | 1/6 → 1/6 |
| Retiradas | 0,20 → 0,24 | 0,22 → 0,20 |

- El ámbito de la web **no cambia la recuperación** (entregadas idénticas): el contexto solo marca una versión
  sustituida, así que la mejora B no puede apoyarse en los grupos del contexto tal como están. Hay que ver por qué
  doc_organize no agrupa las ediciones (guías CCN, Guía de Procesos TI v1/v2).
- **Las citadas varían de una pasada a otra** con la misma entrada (−0,08 en `dev`): el ruido del modelo es del
  orden de la puerta de M2 (+0,05). Consecuencias: las mejoras de recuperación (A) se deciden con «entregadas»
  (determinista) y la puerta de «citadas» se mide con 3 pasadas y su media.
- La latencia (p50 64–103 s) no vale: la medición compartió la GPU con la de qwen3.5:9b.
- **qwen3.5:9b** (`chat_f1_m3_qwen_rerank.json`, todos los convertidos, `num_ctx` 32768): `dev` citadas 0,57,
  abstención 2/3, retiradas 0,27; `held_out` citadas 0,33, abstención 2/6, retiradas 0,19; 0 citas inválidas.
  Entregadas iguales que gpt-4.1 (0,84 y 0,58). Un error `search_too_broad` en `dev`. Queda a la par de gpt-4.1 en
  citadas, con más reintentos (54 frente a 44).

## Resultado de la mejora A (2026-12-10, solo `dev`)

`chat_f1_a_pd*.json`: `--retrieval-only`, ámbito `context_current`, reordenación, gpt-4.1 sin llamar.

| Pasajes por documento | Sin saltar copias | Saltando copias |
|---|---|---|
| 3 (actual) | 0,84 | 0,82 |
| 2 | 0,84 | 0,82 |
| 1 | 0,80 | 0,80 |

- **Ninguna combinación mejora `dev`**: la mejora A no se pasa a `held_out` y los ajustes se quedan en su valor actual
  (3 y desactivado). El código queda, con los valores de siempre por omisión.
- Saltar copias baja 0,02 porque la medición aún no da por buena una copia equivalente (lo pedía M2): si la copia que
  se queda es de otro documento, la esperada cuenta como no entregada. Falta ese criterio antes de descartarla del todo.
- ~~Lo que falta no es sitio en el contexto: los documentos esperados que no llegan no están entre los
  candidatos.~~ Corregido por el diagnóstico de abajo: sí están entre los candidatos.

## Diagnóstico de la recuperación (2026-12-10, solo `dev`, `--retrieval-only`)

`chat_f1_d_*.json`:

| Configuración | Esperadas entre los candidatos | Entregadas | Entregadas o copia equivalente |
|---|---|---|---|
| BM25 sin reordenar (24 candidatos) | 0,88 | 0,82 | 0,82 |
| Reordenación, 60 candidatos (actual) | 0,94 | 0,84 | 0,84 |
| Reordenación, 120 candidatos | 1,00 | 0,84 | 0,84 |
| Reordenación, 60, saltando copias | 0,94 | 0,82 | 0,84 |

- Con 120 candidatos están **todas** las esperadas, pero solo llega el 84 %: se pierden al **ordenar y recortar a
  12 pasajes**. La mejora siguiente es de orden (cómo se combinan BM25 y embeddings, o el orden por documento), no de
  candidatos ni de reparto de huecos.
- Saltar copias, contando la copia equivalente, queda igual (0,84): ni mejora ni empeora. Se queda desactivado.
- La reordenación aporta +0,02 frente a BM25 solo en `dev` (una consulta): dentro del ruido.

## Pruebas de orden (2026-12-10, solo `dev`, `--retrieval-only --order`)

`chat_f1_o_*.json`, 60 candidatos, `doc-organize-embed` (qwen3-embedding 0.6b):

| Orden | Entregadas |
|---|---|
| Solo embeddings | 0,76 |
| RRF con doble peso a embeddings | 0,80 |
| BM25 sin reordenar (24 candidatos) | 0,82 |
| RRF k=60 (actual) | 0,84 |
| RRF k=10 | 0,86 |
| Un pasaje por documento por turnos | 0,86 |

- Más peso a los embeddings **empeora**: el modelo de embeddings actual ordena peor que BM25 en este corpus.
- Las dos mejores suben una sola consulta (+0,02): por debajo del criterio (más de una), no se adoptan.
- `dev` está cerca de su techo (0,84–0,86 con 1,00 entre los candidatos) mientras `held_out` está en 0,58: `dev` no
  representa las preguntas difíciles, así que ajustar con él no puede mostrar mejoras para `held_out`.

## AUDIT_PLAN

### Riesgos funcionales

- **Sobreajuste**: calibrar con `held_out` invalida la puerta. Mitigación: umbrales y opciones solo con `dev`; a
  `held_out` se le pasa una sola configuración por mejora.
- **C deja sin respuesta preguntas que sí la tienen**: es peor que contestar «en parte». Mitigación: la calibración
  no admite perder ninguna consulta con respuesta de `dev`; el aviso `weak_evidence` dice al usuario que pruebe a
  ampliar el ámbito.
- **A1 con 1 por documento** pierde contexto dentro de un documento largo (respuestas repartidas en secciones).
  Mitigación: medir 1, 2 y 3; no bajar si sube la tasa de retiradas.
- **`held_out` pequeño** (26 con respuesta): una consulta son ~0,04. Diferencias menores de 0,05 no cuentan.

### Riesgos técnicos

- C depende de la reordenación (`chat_ai_rerank`, hoy desactivada por omisión): sin embeddings no hay similitud y el
  umbral no se aplica (se documenta; nunca abstenerse por no tener embeddings).
- Los ajustes nuevos amplían `Settings` y la página de ajustes de instancia: valores por omisión = comportamiento
  actual, así que no hay migración. Contratos síncronos sin cambios (LSP/ISP: `select_sources` gana un argumento
  opcional; `_rerank` devuelve un dato más, interno).
- El paso 0 duplica en el script la regla de versiones de `scope.resolve`: un test compara ambas sobre el mismo
  contexto para que no se separen.

### Riesgos de seguridad

- Ninguno nuevo: no cambia quién ve qué (el filtro de ámbito va antes que todo esto). C reduce llamadas a un
  proveedor externo. Los informes siguen siendo solo cifras.

### Simplificaciones

- B puede sobrar entera si el paso 0 muestra que el ámbito por omisión ya quita las versiones antiguas.
- A2 (copias) reutiliza `content_hash`, que ya está en el índice.
- C empieza por el coseno, que ya se calcula; el cambio de prompt solo si no basta.

### Veredicto

**GO_CONDICIONAL**: primero el paso 0 (solo el script de medición) y su línea base. Las mejoras A, B y C entran
detrás de ajustes desactivados o con el valor actual, cada una con su medición, y solo se activan por omisión si
pasan su puerta en `held_out`.

## Reparto nuevo y orden k=10 (2026-12-10)

- **Reparto**: 11 de las 22 preguntas de M3 pasan a `dev` (semilla 20261210, por tipo y con/sin respuesta; etiqueta
  `m3_dev`). `dev` 47 consultas (42 con respuesta), `held_out` 21 (17 con respuesta). Copia previa:
  `consultas_vd.json.pre-reparto`.
- **`dev` nuevo** (`chat_f1_r_*.json`, solo recuperación): entregadas 0,73 con k=60; 0,77 con k=10 y con un pasaje
  por documento por turnos (+3 fuentes). Esperadas entre los candidatos: 0,86.
- **Comprobación única en `held_out`** con k=10: entregadas 0,69 con k=60 y 0,69 con k=10 (todas las esperadas entre
  los candidatos). **No pasa**: `chat_ai_rerank_k` queda en 60 por omisión; el ajuste existe para probarlo.
- En el `held_out` nuevo, todo lo esperado está entre los candidatos y se pierde al recortar a 12 pasajes.

## Más pasajes para el modelo (2026-12-10, solo recuperación)

`chat_f1_p_*.json`, k=60, contexto = pasajes × 1000 tokens:

| Pasajes | `dev` entregadas | `held_out` entregadas |
|---|---|---|
| 12 (actual) | 0,73 | 0,69 |
| 16 | 0,77 | — |
| 20 | 0,80 | **0,76** |
| 24 | 0,81 | — |

- Elegido 20 con `dev` (24 solo añade una fuente). **Pasa en `held_out`**: +0,07 (2 fuentes de 29).
- Falta: coste (tokens y latencia por pregunta) y las respuestas completas con gpt-4.1 en 3 pasadas antes de cambiar
  los valores por omisión (`chat_ai_max_passages` 12 → 20, `chat_ai_context_tokens` 12000 → 20000).

## Respuestas completas, 12 frente a 20 pasajes (2026-12-10, gpt-4.1, 3 pasadas cada una)

`chat_f1_p12_copilot_{1,2,3}.json` y `chat_f1_p20_copilot_{1,2,3}.json` (media; reparto nuevo):

| | `dev` 12 | `dev` 20 | `held_out` 12 | `held_out` 20 |
|---|---|---|---|---|
| Entregadas | 0,73 | 0,80 | 0,69 | 0,76 |
| Citadas (≥ 0,70) | 0,52 | **0,49** | 0,51 | 0,59 |
| Abstención (≥ 0,75) | 0,40 | 0,40 | 0,25 | 0,25 |
| Retiradas (≤ 0,20) | 0,20 | 0,22 | 0,22 | 0,25 |
| Citas inválidas | 0 | 0 | 0 | 0 |
| Tokens de entrada por pregunta | 7.200 | 11.800 | 7.700 | 12.900 |
| Latencia p50 / p95 (s) | 7,6 / 11,0 | 7,6 / 11,2 | 7,1 / 9,6 | 7,7 / 11,5 |

- Llegan más fuentes, pero en `dev` el modelo **cita menos** (−0,03) y retira más; en `held_out` cita más (+0,08).
  Con `dev` como conjunto de decisión, **no se adopta**: los valores por omisión siguen en 12 pasajes y 12000 tokens.
- Coste: +63 % de tokens de entrada por pregunta; la latencia casi no cambia.
- Ninguna configuración se acerca a las puertas (citadas 0,70, abstención 0,75). El límite ya no es solo la
  recuperación: con 0,73–0,80 entregadas, el modelo cita unas dos terceras partes. Siguiente: mejora C (abstención) y
  cómo cita el modelo (prompt), medidos igual.

## Mejora C: umbral de similitud (2026-12-10, solo `dev`)

`chat_f1_c_sim.json` (`doc-organize-embed`, 42 con respuesta y 5 sin ella):

| Umbral | Sin respuesta que se abstendrían | Con respuesta que se perderían |
|---|---|---|
| 0,375 | 0 | 0 |
| 0,40 | 1 | 0 |
| 0,425 | 2 | 1 |
| 0,45 | 3 | 2 |
| 0,55 | 5 | 11 |

- El coseno del mejor pasaje **no separa**: con la regla fijada (no perder ninguna con respuesta) el umbral es 0,40 y
  solo se abstiene 1 de 5 más. No compensa un ajuste nuevo; la mejora C por similitud se descarta y queda la
  alternativa del plan: instrucción de abstención en el prompt (`answer_v3`).

## Mejora C: prompt answer_v3 (2026-12-10, gpt-4.1, 3 pasadas, solo `dev`)

`chat_f1_v3_copilot_{1,2,3}.json` frente a `chat_f1_p12_copilot_*` (answer_v2), 12 pasajes:

| `dev` (media) | answer_v2 | answer_v3 |
|---|---|---|
| Citadas | 0,52 | 0,51 |
| Abstención | 0,40 (2/5) | 0,60 (3/5) |
| Retiradas | 0,20 (0,19–0,23) | 0,24 (0,22–0,26) |
| `no_evidence` en total | 4 | 7 |
| Citas inválidas | 0 | 0 |

- Abstención +1 de 5 en las tres pasadas, pero 2 preguntas con respuesta pasan también a `no_evidence` y las
  retiradas suben 0,04. No cumple el criterio fijado (mejorar la abstención sin empeorar citadas ni retiradas):
  **no se comprueba en `held_out` y queda `chat_ai_prompt_version=2`**.
