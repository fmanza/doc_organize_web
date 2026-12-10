# PLAN — Lo pendiente de la fase 15 y revisión de dependencias

Pedido el 2026-12-08. Base: web 3.14.0, doc_organize 3.4.0. **Compartir conversaciones en el tenant: descartado por
el momento** (decisión del mantenedor, 2026-12-08).

## Datos de partida (verificados el 2026-12-08)

- Recuperación con BM25 (iteración 1, corpus real de 213 documentos y 46 consultas, gpt-4.1): llega al contexto el 81 %
  de las fuentes esperadas y se cita el 64 % (umbral 0,70). El diagnóstico del ADR-019 §8 atribuye casi todo lo que
  está en el contexto sin citar a copias o versiones de una fuente ya citada.
- Llamadas a herramientas por el proxy: gpt-4.1 (Copilot) y qwen3.5:9b (Ollama) piden la herramienta correctamente
  (1,4 s y 12,2 s).
- Visión por el proxy: gpt-4.1 y qwen3.5:9b aceptan una imagen (prueba con un PNG); qwen2.5 7B la rechaza (400).
- `AgentRunner` (doc_organize 3.4.0): herramientas de solo lectura, `AgentLimits`, `answer_schema`/`parse_answer`
  (herramienta `finish`), `on_step` y `CancelToken`.
- Docling 2.156 (fijada): `PdfPipelineOptions.picture_description_options` admite `PictureDescriptionApiOptions`
  (`url`, `headers`, `params`, `prompt`, `concurrency`, `timeout`, `picture_area_threshold`, filtros por clase) y
  `do_chart_extraction` con `ChartExtractionVlmEngineOptions` (`chart2csv`). doc_organize solo usa SmolVLM local
  (descripciones en inglés).
- El E2E del tema (pendiente de la fase 14) **pasa en CI**: ejecución de `develop` del 2026-12-08, `theme.spec.ts` ✓,
  31 E2E en verde.

## Revisión de dependencias

| Paquete | Instalada → última | ¿Aporta? |
|---|---|---|
| zensical (web, en ejecución: sitio del contexto) | 0.1.1 → 0.1.5 | **Sí, seguridad**: 0.1.2 actualiza rustix y soupsieve por avisos de seguridad |
| pwdlib | 0.3.1 → 0.4.2 | Mantenimiento con **cambio de comportamiento**: desde 0.4.1, un hash mal formado lanza `HashVerificationError` en vez de devolver `False`; `verify_password` no lo captura hoy |
| fastapi | 0.162.5 → 0.165.2 | Poco: límites de cuerpo y de formularios nativos (la web ya tiene su middleware, que además exige `Content-Length`); `Depends(max_concurrency=…)` (0.163) es candidato para acotar lecturas síncronas como `/search`, a medir con `load_test.py` |
| sqlalchemy | 2.1.8 → 2.1.10 | Mantenimiento: correcciones del ORM (criterios en `selectinload`/`lazyload`, `post_update`) |
| uvicorn | 0.54 → 0.56 | No: la mejora de latencia de keep-alive es solo con `--workers`/`--reload`, y la imagen no los usa |
| cryptography | 50.0.2 → 51.0.1 | Mantenimiento (OpenSSL 4.1.1). El arreglo del bloqueo de Argon2id no afecta: las contraseñas usan argon2-cffi vía pwdlib |
| pydantic, pydantic-settings | parches | Mantenimiento |
| docling / docling-core (librería) | 2.156 / 2.109 → 2.157 / 2.110 | Algo: el pipeline de PDF limita las páginas en vuelo (memoria); abre `.docm`, `.dotx` y `.dotm`, pero `SUPPORTED_EXTENSIONS` de doc_organize no las incluye y el corpus real no tiene ninguna; docling-core 2.110 solo toca DocLang. Cambia la salida de conversión: hay que pasar las pruebas del formato de conversión |
| torch, transformers, huggingface-hub, onnxruntime | por Docling | No directamente; suben con Docling |
| LiteLLM Proxy (fuera del repo) | v1.110.1 → v1.112.3 | **Sí para los agentes**: 1.111.0 da a cada llamada a herramienta en streaming de `ollama_chat` su propio índice; 1.112.0 evita que se rompa un stream con una línea `data:` que no es JSON. 1.112.0 y 1.112.1 traían regresiones con Postgres, corregidas en 1.112.2 y 1.112.3: ir directamente a 1.112.3. Un 403 del proveedor deja de reintentarse: PENDIENTE DE VERIFICAR cómo lo traduce doc_organize |
| Ollama | 0.40.21 | Ya es la última |
| Frontend (Mantine 9.9, Vite 8.4, TanStack, i18next…) | parches y menores | Mantenimiento; Mantine 9.9 solo añade componentes que no hacen falta |
| TypeScript | 5.9.3 → 7.0.2 (compilador nativo) | Posible: comprobación de tipos mucho más rápida. PENDIENTE DE VERIFICAR la compatibilidad de typescript-eslint y openapi-typescript |

## Fases

### F0 — Mantenimiento (web 3.14.1; sin cambios en la librería)

1. zensical 0.1.5; sqlalchemy, pydantic, fastapi, uvicorn y cryptography a la última; pwdlib 0.4.2 con
   `verify_password` capturando `HashVerificationError` (cuenta como contraseña incorrecta y se registra sin el hash),
   con su test; dependencias del frontend (parches y menores).
2. LiteLLM Proxy v1.112.3 (infraestructura del mantenedor, fuera del repo): antes, ninguna ejecución en marcha;
   después, `proxy_check` y `stream_schema` (scratchpad) y un turno real de chat. Vuelta atrás: la etiqueta anterior de
   la imagen.
3. Prueba aparte con TypeScript 7 en una rama: si eslint, `tsc -b` y `gen:api` funcionan, se adopta; si no, se anota
   y se espera.
4. Documentación: ROADMAP (fase 14: E2E del tema confirmado en CI; fase 15: compartición en el tenant descartada por
   el momento).
5. Opcional: limpiar la caché de compilación de Docker (unos 22 GB, compartida con otros proyectos).

**Resultado de F0 (2026-12-08)**. Como otra sesión publica la 3.14.1 (doc_organize 3.4.1), F0 sale como **3.14.2**.

- Dependencias actualizadas. pwdlib 0.4.2 lanza `HashVerificationError` con un hash argon2 corrupto, y
  `UnknownHashError` con uno irreconocible: `verify_password` captura los dos, verifica contra el hash ficticio y
  devuelve `(False, None)`. Tests unitario y de login (401, sin el hash en el log).
- LiteLLM v1.112.3 en marcha (PR doc_organize #168: override, `config.yaml.example` y guía). `gpt-4.1` y
  `qwen3.5:9b` siguen respondiendo con imagen, herramientas y `json_schema` en streaming. Los alias de Sonnet 5.5 y
  Haiku 5.5 están en `config.yaml`, pero la virtual key «Ollama-Total» no los incluye (403): **los añade el
  mantenedor** desde la UI del proxy, porque el clasificador denegó hacerlo con la clave maestra.
- **TypeScript 7.0.2: no se adopta.**
  - typescript-eslint 8.75 lo rechaza («does not support TS 7.0»; admite `<6.1.0`), y openapi-typescript pide `^5.x`.
  - TS 7 no trae la API del compilador en JS, que usa `i18n.test.ts` (`ts.forEachChild`…).
  - Revisar cuando typescript-eslint lo admita.
- **Modelos de Copilot comprobados**:
  - El plan del mantenedor no incluye Sonnet 5.5 ni Haiku 5.5, que dan HTTP 400 «The requested model is not
    supported».
  - `bench-answer-copilot-haiku` pasa a `github_copilot/claude-haiku-4.5`.
    - Imagen y herramientas bien.
    - Ignora `json_schema`, y la escalera de G71 lo resuelve: `complete_json` 2,1 s y `stream_json` con el primer
      texto a 0,6 s, una vez recordado.
  - `bench-answer-copilot-sonnet` pasa a `github_copilot/claude-sonnet-4.6`, que el plan sí incluye. Imagen bien.
    Destapa dos huecos de doc_organize:
    - **G74 (JSON en una valla que no cumple el esquema)**: Sonnet 4.6 ignora `json_schema` y devuelve **su propio**
      JSON en un bloque de código. Como es JSON, la escalera de G71 no repite, y `parse` falla con `AiResponseError`
      («no cumple su esquema»). Con el esquema en el mensaje del sistema cumple en 6 de 6 llamadas (`json_object` y
      sin formato).
      - Propuesta: con `json_schema`, una respuesta en valla que no pasa `parse` cuenta como esquema ignorado, así que
        se repite una vez con el esquema en el sistema y se recuerda.
      - En `stream_json`, una valla al empezar con `json_schema` se corta antes de entregar nada y se repite igual.
    - **G75 (herramientas en otro `choice`)**: Copilot devuelve con Claude dos `choices`: el texto en la primera y los
      `tool_calls` en la segunda. `complete_with_tools` solo lee `choices[0]`, así que `AgentRunner` no ve las
      herramientas pedidas.
      - Propuesta: unir las `choices`, con el texto de la primera que lo traiga y todos los `tool_calls`.
    - Los dos son correcciones compatibles, para doc_organize 3.4.2. Hasta entonces Sonnet 4.6 no sirve para la
      web, y Haiku 4.5, gpt-4.1 y qwen3.5:9b sí.
- **F0 cerrada (2026-12-08)**.
  - **doc_organize 3.4.2**: G74 y G75, PRs #169 y #170, con la #168 (proxy) incluida.
  - **Web 3.14.2**: PRs #215 y #216.
  - **Contra el proxy real**: con la 3.4.2, los cuatro modelos dan JSON válido, streaming y herramientas.

### F1 — Mediciones pendientes y una mejora barata del contexto (web 3.15.0 si la mejora pasa)

- **M1** «Preguntar» en streaming con el corpus real y preguntas largas: `measure_chat_answers.py --stream` registra
  el tiempo hasta el primer texto (solo cifras agregadas).
- **M2** Copias y versiones en el contexto: la selección de fuentes deja un pasaje por contenido (`content_hash`) o
  por grupo de duplicados, y deja libres esos huecos para documentos distintos. La medición cuenta como acierto citar
  una copia equivalente. Puerta: +0,05 de fuentes esperadas citadas en `held_out`, sin empeorar abstención ni
  retiradas.
- **M3** Ampliar `held_out`, de 10 a unas 30 consultas etiquetadas a mano. Con 10 consultas, ninguna puerta es fiable
  (reordenación del §11 y agentes de F2). **Lo etiqueta una persona.**
- **M4** Condición de la fase 13 («medir con un modelo mayor»): el de 27B no cabe en la GPU de 8 GB. Opciones:
  cerrarla con la medición de gpt-4.1 ya hecha, o añadir un alias de Copilot con un modelo mayor y clasificarlo.
- Con M3: volver a medir la reordenación con embeddings (§11).

### F2 — Agentes: búsqueda iterativa (web 3.16.0)

- Modo de «Preguntar» con `AgentRunner`, como ajuste de instancia **desactivado** hasta que pase su puerta.
- Herramientas, todas de solo lectura y dentro del ámbito ya autorizado, que el servidor vuelve a comprobar en cada
  llamada: `buscar_pasajes(consulta, documento?)`, `leer_seccion(documento, sección)`, `listar_documentos(filtros)`.
- Respuesta por `finish` con el esquema actual. Las fuentes las numera el servidor a partir de lo que devolvieron las
  herramientas, y se aplican la misma validación de citas y el mismo reintento.
- Topes: pasos, llamadas a herramientas y tokens dentro de los presupuestos del turno (D2), y cancelación con
  `CancelToken`. Los pasos («Buscando…») van al borrador privado, nunca a los eventos del run.
- Sin huecos nuevos en doc_organize: `AgentRunner` 3.4.0 basta.
- Puerta: fuentes esperadas citadas ≥ 0,70 en `held_out` (el de M3), sin empeorar abstención ni retiradas;
  llamadas y latencia p95 registradas. Si no pasa, se queda desactivado y se documenta, como la reordenación.

### F3 — Operación de análisis exhaustivo (web 3.17.0)

Como pide el §7 del prompt: es una **operación aparte, no un turno**.

1. **Estimación previa** sin IA: ámbito con sus filtros, más los candidatos por búsqueda léxica de alta cobertura
   (cualquier término). Da documentos, pasajes, llamadas, tokens, tiempo y destino; lo que se deja fuera queda
   declarado. El usuario confirma, y si quiere elige «todo el ámbito».
2. **Job** en una cola `analysis` con concurrencia 1, para no bloquear los turnos del chat.
   - *Map*: por documento, como el resumen, extrae elementos con su cita.
   - *Reduce*: por código, une y agrupa por documento.
   - En «Localizar contradicciones», el modelo compara solo pares ya agrupados.
3. **Cobertura** visible: documentos y pasajes procesados frente al total. Si no termina, resultado parcial
   declarado. Se puede cancelar.
4. **Resultado** como artefacto del workspace (con cuota) y exportable a XLSX/CSV; cada elemento enlaza a su fuente.
5. Misma política de destino que «Preguntar»: las carpetas «sin IA externa» se excluyen con destino externo.
6. **Medición**: preguntas exhaustivas con respuesta completa conocida en el corpus real. Se miden la cobertura de
   elementos, la precisión y el coste. Puerta: cobertura ≥ 0,90 dentro del presupuesto en ámbitos de hasta N
   documentos (N se fija en el PLAN, antes de medir).

### F4 — Agent Skills, subconjunto (web 3.18.0)

- Importar y exportar paquetes `SKILL.md`, en zip acotado:
  - `name` y `description` del frontmatter, el cuerpo y `references/` de texto;
  - carga progresiva: en modo agente (F2) el modelo solo ve `name` y `description` y pide `cargar_skill` o
    `leer_referencia`; sin agente, el usuario la elige como un asistente.
- **Seguridad**:
  - no se ejecutan scripts, y un paquete que los traiga se rechaza con su motivo;
  - `allowed-tools` no concede nada;
  - se validan tamaño, rutas, enlaces simbólicos, zips anidados y escapes de directorio;
  - no se descarga nada.
  - Lo no admitido se documenta y no se afirma compatibilidad completa.
- Recursos incluidos: «Localizar contradicciones» y «Lista de comprobación», sobre la operación de F3.
- Puerta: las pruebas de importación maliciosa del §19 en verde, y la tarea medida con la skill igual o mejor que
  sin ella. Si no mejora, solo se publican la importación y la exportación.

### F5 — Consulta visual de figuras (doc_organize 3.5.0 + web 3.19.0)

- **Ruta recomendada: describir las figuras al convertir.**
  - Huecos nuevos en doc_organize, aditivos en el formato de conversión 2:
    - **G72**: descripción de figuras por API (`PictureDescriptionApiOptions` hacia el LiteLLM Proxy, prompt en
      español, modelo en la procedencia);
    - **G73**: extracción de datos de gráficos (`chart2csv`). PENDIENTE DE VERIFICAR que su motor admita una API en
      lugar de un modelo local.
  - En la web, las descripciones se indexan como pasajes de tipo «descripción generada», se citan con esa marca y
    nunca como texto del documento.
  - Así la validación de citas actual sigue valiendo y no hay un canal nuevo de imágenes al preguntar.
- **Después, si hace falta**: enviar el recorte de la figura (`images_scale` ≥ 2) al preguntar. Exige identificar
  cada figura (§8.4.6) y una política de destino para imágenes: por defecto, solo destinos locales (ADR-020).
- Medición: una muestra de figuras del corpus real, con la calidad en español valorada por una persona y el coste por
  imagen con qwen3.5:9b, más el coste de reconvertir.

## Decisiones (mantenedor, 2026-12-08)

1. Orden F0 → F1 → F2 → F3 → F4 → F5: **aprobado**.
2. M3: **etiqueta el mantenedor**, con la guía y las herramientas de abajo.
3. M4: añadir el modelo de Copilot que se recomiende (abajo) y medir con él.
4. F5: **describir las figuras al convertir** como primer paso; imágenes solo a destinos locales por defecto.

## Modelos de Copilot (consultado el 2026-12-08)

Fuentes: tabla pública de modelos de LiteLLM (capacidades) y documentación de GitHub (precios). Desde el 2026-06-01,
Copilot factura por uso, en créditos de IA (1 crédito = 0,01 USD); Copilot Pro incluye 1 500 créditos al mes. Qué
modelos admite el plan del mantenedor no está verificado: lo dirá la prueba al añadirlos.

| Modelo | Entrada / salida (USD por 1M tokens) | Herramientas · visión · esquema JSON | Para qué |
|---|---|---|---|
| gpt-4.1 (el actual) | — | sí · sí · sí | **GitHub lo da por retirado desde el 2026-06-01** («alternativa: el último GPT»), aunque hoy aún responde: la referencia externa puede desaparecer |
| **Claude Sonnet 5.5** | 2,00 / 10,00 | sí · sí · sí | **Recomendado como modelo mayor** (condición de la fase 13) y referencia externa nueva |
| **Claude Haiku 5.5** | 0,10 / 0,50 (≤ 100K de contexto) | sí · sí · sí | **Recomendado como modelo barato** para muchas llamadas: pasos del agente (F2) y *map* del análisis (F3) |
| GPT-6.2 Sol | 2,00 / 10,00 (≤ 272K) | sí · sí · sí (según LiteLLM: PENDIENTE DE VERIFICAR) | Alternativa a Sonnet 5.5 al mismo precio |
| Claude Fable 5.x | 8,00 / 40,00 | sí · sí · sí | **No**: Anthropic conserva prompts y respuestas para sus clasificadores, fuera del acuerdo de retención de GitHub |
| Kimi K3 | 3,00 / 15,00 | sí · sí · sí | No: desactivado por defecto en empresas y sin ventaja |

Coste estimado de una medición completa (unas 70 consultas, 1,6 llamadas por consulta, unos 10 000 tokens de entrada
y 1 000 de salida por llamada): Sonnet 5.5, unos 3,3 USD (330 créditos); Haiku 5.5, unos 0,17 USD (17 créditos).
Haiku 4.5 ignoraba `response_format` (G71); los 5.5 lo declaran, y doc_organize 3.1.0 repite con el esquema en el
mensaje del sistema si hiciera falta.

Se añaden en F0, en el mismo reinicio del proxy que la subida a v1.112.3: `bench-answer-copilot-sonnet`
(`github_copilot/claude-sonnet-5.5`) y `bench-answer-copilot-haiku` (`github_copilot/claude-haiku-5.5`), en el
`config.yaml` local (no versionado) y en `config.yaml.example` de doc_organize. Prueba de cada alias: `json_schema`
estricto, streaming, herramientas e imagen.

## Etiquetado de `held_out` (M3)

Hoy: 46 consultas (42 con respuesta, 4 sin ella), 10 en `held_out`. Objetivo: **unas 22 nuevas, todas `held_out`**,
para llegar a unas 32. Los criterios son los del ADR-019 §5 (versiones, normas externas, duplicados, descripciones).

1. **Escribir las preguntas antes de buscar nada.** Si salen de lo que encuentra la búsqueda, el `held_out` premia al
   BM25 y no puede demostrar que un agente encuentra lo que el BM25 pierde. Reparto propuesto: 8 naturales (como las
   haría alguien que no sabe el título), 4 por palabras clave o códigos, 3 con versiones, 2 de tablas o Excel, 2 de
   presentaciones o figuras, 3 sin respuesta en el corpus (la abstención hoy se mide con 4).
2. **Anotar primero, de memoria, qué documentos las responden** (columna propia).
3. **Candidatos**: un script deja, por pregunta, los documentos candidatos de tres fuentes (BM25, reordenación con
   embeddings y coincidencia en el nombre del fichero), con sección y un fragmento, más sus copias y versiones. Se
   marca cada uno: responde, en parte, versión anterior o no.
4. **Conversión y validación**: otro script pasa la hoja a `consultas_vd.json` (formato `QuerySet`), comprueba rutas,
   identificadores y duplicados, y no toca las 46 existentes.
5. **Línea base**: antes de cambiar nada en F1 se mide el `held_out` nuevo con BM25 (qwen3.5:9b, gpt-4.1 y los dos
   modelos nuevos). Los umbrales de las puertas no cambian.

Todo vive en `build/private/` (ignorado por git); los informes solo llevan cifras agregadas. Tiempo estimado: unos 10
minutos por pregunta, unas 3–4 horas en total.

### Resultado (2026-12-09)

- **Etiquetado**: 22 preguntas nuevas (`held_out_m3`), 17 con respuesta y 5 sin ella; `held_out` pasa de 10 a 32
  consultas (26 con respuesta, 6 sin ella) y el conjunto a 68. Preguntas escritas antes de buscar; Claude propuso
  marcas en una columna aparte tras abrir los documentos y el mantenedor puso las definitivas. Una pregunta (categoría
  del ENS) solo encontró su documento por la columna de memoria: ninguna de las tres fuentes lo trajo.
- **Fragmentos**: el script muestra las frases del pasaje más cercanas a la pregunta (450 caracteres) y rellena las
  filas sin pasaje con las del documento; con el principio del pasaje casi ninguna fila se podía decidir sin abrirlo.
- **Línea base BM25** (`chat_f1_m3_bm25.json`, motor de pasajes):

  | Conjunto | Recall@1 | Recall@5 | Recall@10 | nDCG@10 | MRR | Versión antigua antes que la vigente |
  |---|---|---|---|---|---|---|
  | `dev` (36) | 0,53 | 0,77 | 0,85 | 0,75 | 0,74 | 2 de 4 |
  | `held_out` (32) | 0,24 | 0,67 | 0,78 | 0,58 | 0,54 | 13 de 18 |
  | solo `held_out_m3` (17) | — | — | 0,72 | — | — | — |

  El `held_out` nuevo es claramente más difícil que `dev` (Recall@1 0,24 frente a 0,53), que era lo que se buscaba.
  Las versiones antiguas salen por delante de la vigente en 13 de 18 consultas con versiones.
- **Respuestas con reordenación** (`chat_f1_m3_copilot_rerank.json`; gpt-4.1 por `bench-answer-copilot`,
  `doc-organize-embed`, 68 consultas, 110 llamadas):

  | Conjunto | Esperadas citadas (≥ 0,70) | Esperadas entregadas al modelo | Abstención (≥ 0,75) | Retiradas (≤ 0,20) | Citas inválidas |
  |---|---|---|---|---|---|
  | `dev` (36) | 0,65 | 0,84 | 2 de 3 | 0,20 | 0 |
  | `held_out` (32) | **0,40** | 0,58 | 1 de 6 | 0,22 | 0 |

  Latencia p50 6,1 s y p95 9,7 s. Ninguna puerta pasa en `held_out`. El cuello de botella es la recuperación: solo el
  58 % de los documentos esperados llega al modelo, y de esos cita unos dos tercios. La abstención falla porque el
  buscador siempre devuelve algo y el modelo contesta con ello. F15 (mismo modelo, 10 consultas en `held_out`, corpus
  de 20038 pasajes frente a 17452 hoy) daba 0,61 citadas: no es comparable, pero confirma que el conjunto nuevo es más
  difícil.
- **Pendiente**: Sonnet cuando vuelva la cuota (con 3.4.4) y qwen3.5:9b con `num_ctx` 32768.

## AUDIT_PLAN

### Riesgos funcionales

- **F0**: pwdlib 0.4 lanza `HashVerificationError` con un hash mal formado: sin capturarlo, el login daría 500 en vez de
  «credenciales incorrectas». Se captura, cuenta como fallo y se registra sin el hash, con su test. El tiempo de
  respuesta debe seguir igualado (`burn_verification`).
- **F0**: Docling 2.157 cambia la salida de conversión → se queda en la 2.156 hasta que la librería pase sus pruebas
  del formato 2 y la de cobertura real; no compensa ahora (el corpus no tiene `.docm`/`.dotx`).
- **F1 (M2)**: dejar un pasaje por contenido puede quitar una copia que el usuario espera ver citada. La medición cuenta
  como acierto una copia equivalente, y se mide antes de activarlo.
- **F1 (M3)**: etiquetas sesgadas hacia lo que encuentra el BM25 → preguntas antes de buscar y candidatos de tres
  fuentes.
- **F2**: con el modelo local cada paso cuesta unos 12 s; un turno de 4 pasos pasa del minuto → topes de pasos y del
  turno, y el borrador muestra los pasos para que la espera se entienda.
- **F3**: un ámbito grande no cabe en ningún presupuesto razonable → la estimación lo dice antes y el usuario decide;
  resultado parcial declarado si no termina.
- **F4**: una skill no garantiza pasos (glosario del prompt). Lo que deba comprobarse va en código, no en la skill.
- **F5**: una descripción generada puede ser falsa → siempre marcada como generada y nunca como texto del documento;
  no atribuir comprensión visual (§8.4.7).

### Riesgos técnicos

- **LiteLLM v1.112.x**: la 1.112.0 y la 1.112.1 traían regresiones con Postgres → directamente a la 1.112.3, con la
  etiqueta anterior para volver atrás. Un 403 deja de reintentarse: PENDIENTE DE VERIFICAR cómo lo traduce
  doc_organize (se comprueba con una clave inválida).
- **Reiniciar el proxy corta los turnos y runs con IA en marcha** → comprobar antes que no hay ninguno.
- **gpt-4.1 retirado** por GitHub: las mediciones con él pueden dejar de poder repetirse → los dos alias nuevos y las
  líneas base con ellos en F1.
- **LSP/ISP**: el modo agente es otra implementación del mismo contrato de turno (entrada, validación y resultado
  iguales). Las herramientas son funciones pequeñas en la capa anticorrupción; `AgentRunner` es asíncrono y el job
  es síncrono, como ya ocurre con `generate` (`asyncio.run` dentro del subproceso), así que sin contratos mixtos.
- **F3**: cola nueva `analysis` → cambios en compose y `DOW_WORKER_QUEUES`, y en el E2E del compose (lección de la
  3.13: todo worker que reclame el sondeo de ubicaciones necesita los montajes).
- **F5**: G72/G73 en doc_organize (MINOR 3.5.0, aditivo); reconvertir para tener descripciones cuesta horas de GPU;
  `chart2csv` por API PENDIENTE DE VERIFICAR (si no, solo G72).
- **TypeScript 7**: compatibilidad de typescript-eslint y openapi-typescript PENDIENTE DE VERIFICAR → rama aparte.

### Riesgos de seguridad y privacidad

- **Inyección en el agente (F2)**: un documento puede pedir buscar otra cosa o «ignorar reglas». Las herramientas
  solo leen, no salen del ámbito autorizado (se vuelve a comprobar en cada llamada) y la respuesta pasa la misma
  validación de citas. Los argumentos de las herramientas se validan con su esquema.
- **Pasos del agente**: contienen texto derivado de la pregunta → solo en el borrador privado, nunca en los eventos del
  run.
- **Destino externo (F2, F3)**: mucho más texto sale a Copilot → misma política de destino, carpetas «sin IA externa»
  excluidas y la estimación de F3 dice cuánto sale y adónde.
- **Importación de skills (F4)**: zips con rutas `..`, enlaces simbólicos, bombas de descompresión, scripts → se
  valida todo antes de escribir nada y se reutilizan los límites de la importación de la fase 14.
- **Imágenes (F5)**: solo a destinos locales por defecto (decisión 4).
- **Modelos**: sin Claude Fable (retención de Anthropic fuera del acuerdo de GitHub).
- **Credenciales de Copilot**: nunca se leen desde scripts; los modelos disponibles se comprueban llamando al proxy.

### Simplificaciones

- F0: no adoptar los límites de cuerpo nativos de FastAPI (el middleware propio ya cubre lo mismo y además exige
  `Content-Length`).
- F2: sin streaming de la respuesta final del agente en la primera versión (pasos sí); si la puerta pasa, se añade.
- F3: reducir por código y no pedir al modelo una síntesis global; el modelo solo en el *map* y en los pares de
  contradicciones.
- F4: solo `SKILL.md`, `name`, `description`, cuerpo y `references/` de texto; nada más del estándar.
- F5: empezar solo con G72 (descripciones); `chart2csv` después, si se verifica y aporta.

### Veredicto

- **F0 GO**.
- **F1 GO**, con M3 bloqueando las puertas de F1 y F2 hasta tener el `held_out` ampliado.
- **F2 GO_CONDICIONAL**: con el `held_out` de M3 y la línea base de los modelos nuevos.
- **F3 GO_CONDICIONAL**: N y la puerta fijados en su PLAN antes de medir; se publica solo si pasa.
- **F4 GO_CONDICIONAL**: después de F2 y F3.
- **F5 GO_CONDICIONAL**: con doc_organize 3.5.0 (G72) publicado.
