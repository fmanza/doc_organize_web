# Auditoría de la propuesta «Chat documental»

- **Objeto**: `PROMPT_CHAT_DOCUMENTAL.md` v1.0 (4 de diciembre de 2026). Las mejoras de esta auditoría están
  integradas en la [versión vigente](PROMPT_CHAT_DOCUMENTAL.md) (1.4), que sustituye a las anteriores en este mismo
  fichero.
  - La 1.2 añade la revisión de los JSON y Markdown del escaneo (§10 de esta auditoría).
  - La 1.3, de otra autoría, añade una validación controlada de PDF nativos, escaneados y mixtos.
  - La 1.4 corrige la 1.3 tras auditarla (§11).
  - La 1.5 recoge que el fallo del PDF mixto está corregido en doc_organize 2.15.1 (G51).
- **Fecha**: 2026-12-04.
- **Base verificada**: doc_organize_web 3.7.0 (`develop`, `e870080`) y doc_organize 2.14.0 (`develop`, `fdeef07`),
  leídos en solo lectura. Solo se han modificado este fichero y el prompt; el código, en ninguno de los dos
  repositorios. El §11 usa una base posterior.
- **Método**: cada supuesto de la propuesta se ha contrastado con el código, los ADR y las reglas del repositorio, y
  con buenas prácticas publicadas (fuentes al final). Donde algo no se ha podido verificar, se dice.

---

## 1. Veredicto

**APROBADO CON CONDICIONES.**

La dirección es correcta. La propuesta pide un chat integrado con dos modos explícitos y autorización resuelta en el
servidor. Las citas las asigna y valida el servidor, la evaluación empieza el primer día y los agentes y las skills
quedan como ampliaciones con utilidad por demostrar. Todo ello coincide con la literatura actual y con la arquitectura
del repositorio.

Como **prompt de implementación** no está listo. Hay cuatro bloqueantes que harían que un agente tomara malas
decisiones o se saltara reglas del repositorio:

| # | Bloqueante | Por qué bloquea |
|---|---|---|
| B1 | Choca con el flujo del repositorio | Pide encadenar las fases 0–3 sin confirmaciones; las reglas exigen `PLAN → AUDIT_PLAN` y parar a esperar aprobación, y una fase del ROADMAP por flujo |
| B2 | Pide ampliar doc_organize «cuando corresponda» | La regla 1 de `SHARED_INSTRUCTIONS` prohíbe modificar la librería desde este repositorio; los huecos van a `DOC_ORGANIZE_GAPS.md` y a una release propia |
| B3 | No resuelve la latencia de la cola | Un turno con IA encolado como hoy esperaría detrás de escaneos de horas (cola `cpu`, concurrencia 1) |
| B4 | No resuelve el streaming | El SSE actual lee `run_events` cada segundo y limita el progreso a una escritura por segundo; no sirve para tokens tal cual |

Además asume **permisos por documento** que la aplicación no tiene. No tiene en cuenta huecos verificados de la
búsqueda y de la librería. Carga la primera versión con funciones de fase 4. Omite el art. 50 del Reglamento de IA,
el RGPD de las conversaciones, la política de destino de los datos (hoy inexistente), la exfiltración por enlaces y el
truncado silencioso del contexto en modelos locales.

---

## 2. Lo que conviene conservar

- **Dos modos visibles y garantía real del modo sin IA**: cero inferencias, incluidas las auxiliares (títulos,
  reformulación, embeddings). Es verificable con un contador y la exigencia está bien planteada.
- **Autorización antes de recuperar**: se aplica a recuperación, herramientas, visor, historial, cachés y
  exportaciones, y la respuesta es 404 sin revelar existencia. Es el patrón que ya sigue la aplicación (ADR-013 §2).
- **El servidor asigna los identificadores de fuente**: el modelo solo puede citar lo suministrado.
- **Separar integridad de referencias y respaldo** de la afirmación, sin «respuesta verificada» ni probabilidades sin
  calibrar.
- **Tratamiento por tipo de consulta**: no todo se resuelve con los *top‑k* fragmentos, y un límite de resultados no
  demuestra exhaustividad.
- **Vigencia distinta de «versión más alta»**: la librería ya lo modela así. Propone la vigente y la confirma una
  persona con la decisión `set_current_version` (`context/versions.py`).
- **Complejidad mínima**: sin framework de agentes, base vectorial, MCP ni multiagente por moda. Coincide con
  *Building effective agents* y con los patrones de diseño contra la inyección de prompts.
- **Versiones inmutables de asistentes** registradas en cada ejecución.
- **Fuentes de la auditoría previa verificadas**: los enlaces de OWASP LLM01:2026, *Scaling Managed Agents*,
  *Contextual Retrieval* y *Demystifying evals* existen.

---

## 3. Hechos verificados que la propuesta no recoge

Son el punto de partida real. Conviene que el prompt los incluya para que el agente no los redescubra o, peor, los
suponga al revés.

### 3.1 Búsqueda actual (`backend/app/domain/search/index.py`)

| Hecho | Evidencia | Consecuencia para el chat |
|---|---|---|
| Una fila FTS5 **por documento**, no por pasaje | `_SCHEMA`: `docs(path, title, body)` | No hay localizador de pasaje; `snippet()` es lo único que señala dónde |
| Texto truncado a 2 000 000 caracteres **sin marca** | `MAX_INDEXED_CHARS` (l. 30) | Un documento grande puede no aparecer por su final y nada lo dice: incumple «no anuncies cobertura completa» |
| Solo filtra por **carpeta de origen** | `search(..., folders=)` y `search_content` en `api/v1/documents.py` | **No aplica la exclusión efectiva** (ADR-017 §4 enumera duplicados, contexto y exportaciones, no la búsqueda): hoy `/search` devuelve contenido de carpetas excluidas |
| Reindexado con `commit` cada 200 ficheros mientras la API lee | l. 160 | Una consulta durante un reindexado ve una mezcla de generaciones |
| Cambio de esquema: `DROP TABLE` y reconstrucción | l. 80 | Mientras tanto la búsqueda responde «0 resultados» en vez de «índice no disponible» |
| `unicode61 remove_diacritics 2`, sin *stemming*; cada palabra con prefijo `*`, todas obligatorias y sin orden | l. 43, `match_query` | `PR-SEG-004` se parte en tres términos sueltos: no hay búsqueda exacta de códigos ni de frases |
| Indexa solo `Conversión/` | `reindex_project` | Bien: no se triplica el documento por `organizado/` y `site/`, aunque sí puede haber duplicados por contenido |
| Consulta con tope de 5 s y error `search_too_broad` | `QUERY_SECONDS` | Ya es una lectura síncrona acotada en la API: el modo sin IA puede seguir ese patrón sin pasar por la cola |

### 3.2 Fragmentos de conversión (doc_organize)

- El conversor usa `HierarchicalChunker`: **un fragmento por elemento** (párrafo, lista o tabla), sin tope de tamaño ni
  fusión de fragmentos pequeños (`converter/converter.py`, `_build_chunks`). La documentación de Docling describe
  `HybridChunker` con `merge_peers` y `repeat_table_header` justo para esto.
- El JSON **sí guarda `page_numbers` y `captions`** por fragmento (l. 473–480), pero la API pública
  `parse_conversion_document` los **descarta**: `ConversionChunk` solo tiene `text` y `headings`. No hay identificador
  estable de fragmento: solo su posición.
- Las tablas salen en el JSON con la serialización por defecto de Docling, y en el Markdown, como tabla Markdown. Para
  preservar cabeceras y unidades, cada caso puede necesitar una fuente distinta.

### 3.3 IA (doc_organize y capa de integración)

- `AiTask` es un `Literal` **cerrado**: `classify`, `enrich`, `taxonomy_design`, `agent`, `embed` y `dedup`
  (`core/models.py`, l. 1937). No hay tarea `answer`/`chat`, así que «configuración específica de chat» exige una release
  de la librería. Reutilizar `agent` mezclaría el modelo, la clave y el presupuesto de dos funciones.
- `LlmClient` ofrece `complete_json` (con `json_schema` y respaldo `json_object`), `complete_with_tools` y `embed`.
  **No hay streaming.**
- `AgentRunner` existe y es sólido: herramientas de solo lectura, topes de pasos, tokens y llamadas, `CancelToken`,
  respuesta validada con `finish` y redacción de credenciales. Sirve para la fase 4 sin añadir framework.
- `EmbeddingIndex` guarda **un vector por texto** (extractos de documento para clasificar y deduplicar) en
  `.doc_organize/embeddings/` **del destino**, que puede ser una ubicación de red. Lo lee entero en memoria
  (`np.fromfile`, l. 101). No sirve para recuperar pasajes (la propuesta lo intuye bien) ni escala a pasajes.
- La web ya tiene `ai_usage`, opt‑in por ejecución, tope de documentos por run, cortes por fallos y una sonda de
  modelo (`_ModelProbe` en `integrations/doc_organize/ai.py`).
- La configuración de IA es **de instancia**. ADR-013 dejó fuera de alcance las cuotas por tenant y la IA por tenant.
  **No existe ninguna clasificación de destino** (modelo local u externo).

### 3.4 Permisos, ejecuciones y visor

- **No hay ACL por documento.** El acceso es tenant + miembro del proyecto (`owner`/`editor`/`viewer`) o
  `projects.all`. Lo que puede «revocar» una fuente es la exclusión efectiva, el borrado o cambio del fichero, la
  salida del proyecto, el borrado del proyecto o un cambio de tenant.
- Las colas son `cpu` y `gpu` (`config.py`, l. 101), con `worker_concurrency = 1` por defecto, un subproceso *spawn*
  por job y un escritor por proyecto. Los runs no tienen **clave de idempotencia**.
- El SSE sondea `run_events` cada segundo y el progreso se publica como mucho una vez por segundo (ADR-008). Hay un
  tope de 5 flujos por usuario, que es un contador en memoria **por proceso**.
- El visor (`renderMarkdown.ts`) sanea con DOMPurify y quita las imágenes externas, pero **los enlaces externos siguen
  siendo clicables** (abren en otra pestaña). No admite abrir el documento en un localizador ni resaltar un pasaje.
- Ya hay infraestructura de **conjunto de oro y evaluación** para la clasificación (`GoldCard`,
  `integrations/doc_organize/evaluation.py`). Su patrón sirve para el chat.
- El repositorio es **público**: solo documentos sintéticos, y el CI no usa red ni modelos.

---

## 4. Hallazgos y mejoras propuestas

Severidad: **B** bloqueante · **A** alta · **M** media · **b** baja.

### B1 · Flujo de trabajo del repositorio

**Problema.** §1 y §17 piden trabajar «hasta entregar la primera versión obligatoria completa» sin «confirmaciones
rutinarias». `SHARED_INSTRUCTIONS` exige una fase del ROADMAP por flujo `phase-implementation` y parar tras
AUDIT_PLAN.

**Propuesta.** Dar de alta el chat como fases del ROADMAP (§6 de esta auditoría), cada una con `/phase`, su columna
«Requiere de doc_organize», su DoD común y su parada en AUDIT_PLAN. El prompt pasa a ser la especificación de producto
que esas fases citan, no una orden de ejecución continua.

### B2 · Cambios en doc_organize

**Problema.** §2 pide ampliar la librería cuando haga falta. Eso solo puede hacerse en el repositorio de doc_organize,
con su flujo (`/new-feature`), su versión y su wheel. Después la web sube la dependencia siguiendo ADR-006 §6.

**Propuesta.** Enumerar ya los huecos conocidos como tareas `L-*` y `G-*` en `DOC_ORGANIZE_GAPS.md`. Todos son
genéricos, sin usuarios, tenants ni HTTP, así que encajan en una «librería pura»:

| Hueco | Qué pedir a la librería |
|---|---|
| Tarea de respuesta | `AiTask` `answer` con su modelo, clave, `max_tokens` y alias por defecto |
| Pasajes con localizador | `ConversionChunk` con `page_numbers`, `captions`, ordinal y huella; o `iter_passages(json) -> Passage` |
| Contrato de respuesta fundamentada | Modelos `GroundedAnswer`/`Claim`/`Citation` y `validate_citations(answer, passages)` deterministas |
| Streaming (opcional, fase 2b) | `LlmClient.stream_text(task, messages)` con uso final y cancelación |
| Capacidades del modelo | Lectura de `/model/info` de LiteLLM (ventana, herramientas, `json_schema`) como `ModelCapabilities` |

Lo que es del producto se queda en la web: conversaciones, ámbito, autorización, retención, índice por proyecto,
colas y UI.

### B3 · Latencia: cola dedicada para el chat

**Problema.** Un run de chat en la cola `cpu` espera a cualquier escaneo en curso: hay concurrencia 1 y los escaneos
duran horas. Además, el *spawn* por job arranca un intérprete completo.

**Propuesta** (decisión para el ADR del chat):

- **Modo sin IA = lectura síncrona en la API**, como `/search` hoy: con tope de tiempo, paginada y sin job. Cumple la
  regla 4, porque no es una operación pesada.
- **Modo con IA = run en una cola nueva `chat`** que atiende un servicio `worker-chat`. No importa Docling y tiene su
  propia concurrencia (p. ej. 4), timeouts cortos y nada de bloqueo de escritura (es de solo lectura). Hay que ampliar
  el patrón de `DOW_WORKER_QUEUES`.
- Los análisis largos (listado exhaustivo, resumen de muchos documentos) son **otra operación**, en `cpu` o `chat`
  según su coste. Llevan estimación previa y confirmación, no se resuelven en un turno.

### B4 · Entrega progresiva

**Problema.** Escribir tokens en `run_events` inundaría `config.db`. Con lectura cada segundo, el «streaming» llega a
saltos. Además, una respuesta en JSON con citas no se puede mostrar parcialmente con seguridad.

**Propuesta.** Primera versión: **eventos de fase** (`scope`, `retrieve`, `generate`, `validate`, `end`) y la respuesta
final ya validada. Es coherente con §9, «diferencia contenido provisional y respuesta final». El streaming de texto
provisional se trata como mejora medida de la fase 2b: deltas agrupados como mucho una vez por segundo y compactados
al terminar, o un canal en memoria del `worker-chat`. Solo se adopta si el tiempo hasta la respuesta visible lo
justifica en la medición.

### A1 · Permisos y revocación sobre el modelo real

**Problema.** §8, §12 y §13 hablan de fuentes que «pierden autorización» y de permisos que cambian por documento. Aquí
no hay ACL por documento, así que el agente diseñaría una maquinaria sin requisitos reales o se inventaría un modelo de
permisos.

**Propuesta.** Traducir la revocación a eventos concretos y testeables:

| Evento | Efecto en conversaciones |
|---|---|
| Usuario sale del proyecto o cambia de tenant | Pierde el acceso a sus conversaciones de ese proyecto (404); retención y purga según política |
| Carpeta excluida (ADR-017) | Las referencias a documentos excluidos se ocultan. Los mensajes que dependan de ellos se marcan como restringidos: el texto completo, sin redacción parcial (§13 ya lo pide) |
| Documento modificado | La referencia queda como «versión anterior; puede no coincidir»; el índice guarda la huella |
| Documento borrado | «La fuente ya no está disponible; no puede verificarse» |
| Proyecto borrado | Borrado en cascada de conversaciones, índices y cachés (lo añade `project_delete`) |

Las conversaciones son **privadas del usuario**: el `owner` del proyecto no las ve. Si un día se ofrece compartirlas,
será una decisión aparte. Hay que diseñar identificadores (`project_id` en cada entidad) que permitan una ACL por
documento en el futuro sin implementarla ahora.

### A2 · La búsqueda actual necesita arreglos antes del chat

**Problema** (§3.1): no aplica la exclusión efectiva, mezcla generaciones, trunca sin avisar y no busca códigos ni
frases exactas.

**Propuesta.**

1. **Ya, como hotfix independiente del chat**: aplicar la exclusión efectiva en `/search`, con el `PathFilter` de
   ADR-017 sobre las rutas de origen o, mejor, sin indexar lo excluido y filtrando en la consulta.
2. **Índice de pasajes por generación**. Se construye `search.<gen>.db` aparte y se publica con un puntero atómico
   (`os.replace` de un fichero `current` o fila en `meta`). Las consultas abren una generación y la usan entera. La
   generación se registra en cada turno.
3. Marca `truncated` por documento y recuento de **no indexados**: vacíos, ilegibles, truncados o sin JSON.
4. **Búsqueda exacta**: frase entre comillas (`"..."` sin prefijo) y, para códigos, una segunda tabla con el
   tokenizador `trigram` de FTS5 limitada a títulos y referencias. Hay que medir su tamaño antes de extenderla al
   cuerpo.
5. Relación explícita `pasaje → documento de origen → entrada del contexto` (claves `<carpeta>/<ruta>`, como las
   decisiones). Sin ella, el ámbito «contexto organizado» no se puede resolver con un `JOIN`.

### A3 · Granularidad y localizadores

**Propuesta.**

- **Unidad de recuperación** = ventana de fragmentos consecutivos con la misma ruta de títulos, con un tope de tokens
  (lo que hace `merge_peers`). El **padre** es la sección completa, para dar «contexto suficiente» (patrón
  *small‑to‑big*). Esto adapta la estructura existente sin refragmentar «por comodidad» (§8 de la propuesta) y queda
  documentado.
- **Localizador** = `(documento, generación, ruta de títulos, ordinal, page_numbers si existen, cita literal)`. Nunca se
  inventa una página.
- **Visor**: abrir en la sección (ancla por título) y **resaltar la cita literal** buscándola en el Markdown
  renderizado. Es robusto frente a desplazamientos entre JSON y Markdown y no exige mapear posiciones.
- **Tablas**: medir con fixtures si el texto del JSON conserva cabeceras y unidades. Si no, tomar la tabla del Markdown
  para el pasaje.

### A4 · Contrato de respuesta verificable sin juez

**Propuesta.** El modelo responde con `complete_json` (que ya cae a `json_object` si el modelo no admite `json_schema`)
en esta forma:

```json
{
  "status": "complete | partial | no_evidence | needs_clarification",
  "claims": [
    {"text": "…", "kind": "documented | inference", "citations": [{"source_id": "S3", "quote": "texto literal ≤ 300 car."}]}
  ],
  "gaps": ["lo que no se encontró"],
  "clarification": null
}
```

El servidor comprueba en código:

1. Cada `source_id` está entre los suministrados en ese turno, autorizado y en el ámbito.
2. Cada `quote` aparece en el pasaje, tras normalizar espacios, mayúsculas y diacríticos.
3. Una afirmación `documented` sin cita válida se descarta o pasa a `partial`, con **un** reintento acotado.

El texto visible lo compone el servidor a partir de `claims`, con cada cita junto a su afirmación. Es el mismo patrón
que el `cited_text` de la API de citas de Anthropic, pero independiente del proveedor. La cita literal da una señal de
respaldo **determinista y barata**. La evaluación del respaldo semántico (NLI o juez) se queda en la **evaluación
offline**: hay que precisar §18, porque «respaldo evaluado» no puede depender en tiempo de ejecución de otra IA sin
calibrar.

### A5 · Política de destino de los datos

**Problema.** §12 exige aplicar una «política de destino» que no existe. ADR-014 solo avisa de que el contenido sale y
pide opt‑in por run, y ADR-013 excluyó la IA por tenant.

**Propuesta** (ADR nuevo o enmienda de ADR-014):

- El admin de instancia clasifica cada modelo o tarea como `local` o `externo` (declarativo, auditado).
- El proyecto (o el tenant) indica qué destinos admite.
- El selector de modo muestra el destino («los pasajes elegidos se envían a *nombre del modelo*, servicio externo»).
- Ningún respaldo cambia de destino. Si el modelo permitido no está disponible, el turno falla con una explicación.
- Las cuotas por usuario y tenant son una **decisión nueva** que reabre el alcance de ADR-013. Hay que decidirla, no
  suponerla.

### A6 · Canales de exfiltración

**Problema.** El chat reúne los tres elementos de la *lethal trifecta*: datos privados, contenido no confiable (los
documentos) y un canal de salida. La propuesta cubre las imágenes remotas pero no los **enlaces**. Un enlace generado
por el modelo con datos en la *query* exfiltra con un clic, y el visor actual deja clicables los externos.

**Propuesta.** En las respuestas del chat **solo son clicables los enlaces que construye el servidor** (visor, fuentes).
Las URL del texto del modelo se muestran como texto plano, con el dominio visible. En las exportaciones, lo mismo y sin
imágenes remotas. Hay que añadir un caso de prueba: un documento con una instrucción para generar un enlace con datos.
Para la fase 4 (agentes), aplicar el patrón *plan‑then‑execute* o *action‑selector*, que encaja con `AgentRunner`, y el
OWASP Top 10 for Agentic Applications (ASI02 *tool misuse*, ASI06 *memory and context poisoning*).

### A7 · Ventana de contexto y truncado silencioso

**Problema.** Con Ollama detrás de LiteLLM, un `num_ctx` pequeño trunca el prompt **sin error para el cliente**: el
servidor lo registra y la respuesta llega igual. Este proyecto ya lo sufrió con los agentes. En RAG eso significa
responder sin las fuentes y abstenerse o inventar.

**Propuesta.** El presupuesto de contexto se calcula con la ventana **declarada** (`/model/info`: `max_input_tokens`,
que depende de la configuración del proxy) y se **comprueba**: tras cada llamada se compara `usage.prompt_tokens` con
lo estimado. Si es mucho menor, el turno termina como error de compatibilidad, no como respuesta. La sonda de conexión
existente puede incluir una prueba de ventana (un marcador al final de un prompt largo).

### A8 · Primera versión sobrecargada

**Problema.** Las fases 0–3 incluyen compartir en el tenant con publicación y responsable, convertir conversaciones en
plantillas, importar y exportar con validación de comprimidos, cinco recursos iniciales, estrategias exhaustivas y
cuotas por tenant. Y §11 mezcla skills portables (fase 4 en §17) con requisitos de la primera versión.

**Propuesta.** Primera versión obligatoria = **conversaciones + modo sin IA + modo IA de un paso (con resumen de un
documento y comparación de dos versiones) + asistentes y plantillas personales y de proyecto, versionados, con
exportación e importación JSON del formato propio**. Se llevan a la fase 4 la compartición en todo el tenant, la
plantilla desde conversación, Agent Skills (`SKILL.md`, subconjunto documentado), los análisis exhaustivos y los
agentes. Los cinco recursos iniciales se reducen a los que la primera versión ejecuta: «Buscar evidencias», «Resumir
documento» y «Comparar versiones».

### M1 · Evaluación con datos reales en un repositorio público

**Problema.** §16 pide 30–50 consultas reales, pero el repositorio es público y el CI no usa modelos.

**Propuesta.** El **arnés** y un conjunto **sintético** van en el repositorio (CI con mocks). El conjunto **real** vive
en la aplicación, por proyecto, como el conjunto de oro de clasificación: preguntas, fuentes esperadas, si tiene
respuesta y casos reservados. Se ejecuta como run `chat_eval`, con resultados en el run y la misma política de destino.

Las puertas **deterministas** sí admiten umbral fijo, porque no son porcentajes inventados:

- 0 fugas de autorización;
- 0 inferencias en modo sin IA;
- 100 % de citas que resuelven a fuentes autorizadas del ámbito y con cita literal presente;
- 0 turnos «completos» sobre un índice incompleto o truncado sin aviso.

El resto (Recall@k, respaldo, abstención) se compara contra la línea base, con repeticiones y una muestra declarada,
como pide la propuesta. Los jueces de modelo se calibran con casos revisados por personas en **este** dominio: la
concordancia de RAGAS con humanos varía entre dominios. Para la abstención, conviene incluir preguntas sin respuesta
construidas sobre el propio corpus (enfoque UAEval4RAG): los modelos de razonamiento se abstienen peor
(AbstentionBench).

### M2 · Embeddings y búsqueda híbrida: escala

**Estimación** (supuestos explícitos, por medir en la fase 0): 100 000 documentos × 100 pasajes × 1 024 dimensiones ×
4 bytes ≈ **41 GB** de vectores por proyecto, y además el coste de calcularlos con el servicio de embeddings. Con
`int8` serían ~10 GB. El `EmbeddingIndex` actual, que carga la matriz entera en memoria, no sirve.

**Propuesta para la fase 4**, en orden de coste:

1. BM25 → **reordenación** de los *top‑N* con un modelo de *rerank*, sin índice vectorial.
2. Embeddings **bajo demanda** de los candidatos BM25, en caché por huella.
3. Índice vectorial (p. ej. `sqlite-vec`) **solo del ámbito organizado** y fusión RRF con FTS5.
4. Contexto por fragmento (*contextual retrieval*): Anthropic midió −49 % de fallos de recuperación y −67 % con
   reordenación, en su evaluación interna, no en este corpus.

La búsqueda híbrida y la reordenación solo existen en **modo IA**. El modo sin IA es FTS5 puro, siempre.

### M3 · Cumplimiento: Reglamento de IA y RGPD

- **Art. 50 del Reglamento (UE) 2024/1689**: aplica desde el 2 de agosto de 2026. Fuentes secundarias indican que el
  *Digital Omnibus* no lo aplazó. Hay que informar de que se interactúa con IA (el nombre del modo ayuda) y valorar el
  marcado de contenido generado en las **exportaciones**: etiqueta visible y metadato. Conviene que lo confirme la
  asesoría jurídica, porque el reparto proveedor/responsable del despliegue depende de cómo se ofrezca la aplicación.
- **RGPD**: las preguntas y el historial son datos personales (pueden nombrar a personas). Hacen falta finalidad,
  retención por defecto, borrado efectivo y una posible EIPD si los documentos contienen datos personales y se envían a
  un proveedor externo. ADR-016 (borrado de usuarios) debe cubrir conversaciones, asistentes compartidos (traspaso de
  responsable) y ejecuciones de chat.

### M4 · Reutilizar la búsqueda existente

`ContentSearchPage` y `/search` ya existen. El modo sin IA debe **sustituirlos o reutilizarlos**, no crear una segunda
búsqueda divergente. Un turno sin IA se pinta como **resultados** (tabla, recuentos, filtros), no como prosa: así no
parece una conclusión redactada (§6).

### M5 · Persistencia

- **Conversaciones, mensajes, turnos, referencias y asistentes en `config.db`** (Alembic, copias, cascada con proyecto y
  usuario). El índice de pasajes, reconstruible, va en `state/<proyecto>/`, como `search.db`.
- Decisión que hay que tomar: **qué texto de las fuentes se guarda** en el mensaje. Guardar la cita literal permite
  auditar lo que vio el modelo, pero duplica contenido que la revocación debe ocultar. Guardar solo referencias obliga
  a mostrar «ya no verificable» cuando cambie el documento. Recomendación: guardar la cita (≤ 300 caracteres por
  referencia) y aplicarle la misma política de ocultación que al mensaje.
- Límite de crecimiento: medir el tamaño medio de un turno y fijar la retención antes de abrir el chat a todos.

### M6 · Idempotencia y concurrencia

Hay que añadir `Idempotency-Key` (o `client_turn_id` único por conversación) al crear turnos, porque los runs no la
tienen hoy. Un solo turno con IA activo por conversación: `409` si llega otro. El tope de 5 flujos SSE es **por
proceso**; con varios procesos `web`, contarlo en BD o aceptarlo como límite aproximado y documentarlo.

### M7 · Accesibilidad del estado

Concretar §10. El cuerpo de la respuesta **no** es una región viva. Un `role="status"` oculto anuncia las fases
(«Buscando», «Generando», «Respuesta lista», «Error») y `aria-busy` marca el mensaje mientras se genera. El foco no se
mueve. «Detener» es accesible por teclado durante la generación. Se prueba con NVDA y con VoiceOver.

### Hallazgos menores (redacción del prompt)

- §5 «pertenece **inicialmente** a un proyecto» sugiere que puede moverse. Mejor: «pertenece a un único proyecto, que
  no cambia».
- §11 mezcla requisitos de la primera versión con skills portables y validación de comprimidos (fase 4 en §17).
- §18 «respaldo evaluado» debe decir si es en ejecución (determinista, A4) u offline (juez calibrado).
- 370 líneas con muchas prohibiciones sin jerarquía. Conviene marcar **DEBE / DEBERÍA / PUEDE** (RFC 2119), separar
  «decisiones tomadas» de «decisiones por tomar» y añadir un mapa de entregables: ADR-019, guía `guides/chat.md`,
  filas del ROADMAP y `PARIDAD.md`.
- Añadir a las referencias el OWASP Top 10 for Agentic Applications (dic. 2025), *Design Patterns for Securing LLM
  Agents against Prompt Injections* (2025) y la *lethal trifecta*.
- En la UI no conviene exponer «skill» en la primera versión: «Asistentes» y «Plantillas de pregunta» bastan para el
  usuario.

---

## 5. Arquitectura recomendada (resumen)

```text
Navegador ──POST /projects/{p}/conversations/{c}/turns (Idempotency-Key)──▶ API
  │                                                         │
  │  modo sin IA: lectura síncrona acotada (≤5 s)           │  autoriza (tenant, miembro) → resuelve ámbito
  │  ◀── turno con resultados (FTS5 por generación) ────────┤  (contexto/carpetas, exclusión efectiva)
  │                                                         │
  │  modo IA: 202 + run en cola «chat»                      ▼
  │                                         worker-chat (sin Docling, concurrencia N)
  │  ◀── SSE: scope → retrieve → generate → validate → end   │  recupera pasajes autorizados → contexto acotado
  │                                                         │  → LlmClient(task="answer") → validate_citations
  └── GET turno final (claims + citas resueltas)             │  → persiste mensaje, referencias, uso, generación
```

| Capa | Responsabilidad |
|---|---|
| doc_organize | Pasajes con localizador, contrato `GroundedAnswer` y su validador, tarea `answer`, capacidades del modelo, (opcional) streaming |
| `integrations/doc_organize/` | Única que importa la librería (ADR-006) |
| `domain/chat/` | Conversaciones, turnos, ámbito, revocación, retención, asistentes y versiones |
| `domain/search/` | Índice de pasajes por generación, consultas exactas, operaciones estructuradas (recuento, agrupación, listado) |
| `jobs/operations/chat_turn.py` | Turno con IA en la cola `chat`; `chat_eval` |
| Frontend `features/chat/` | Conversaciones, selector de modo, ámbito y asistente, panel de fuentes, visor con resaltado |

---

## 6. Fases propuestas para el ROADMAP

Numeración orientativa; la v1.1 del prompt las numera como fases 11–15 del ROADMAP (C0 = 11 … C4 = 15). Cada fase es
un `/phase` con AUDIT_PLAN y su release.

| Fase | Entrega | Requiere de doc_organize | Cierre |
|---|---|---|---|
| C0 | Medición de `/search` sobre un corpus real (privado) y sintético; ADR-019 «Chat documental»; huecos `L-*`; arnés de evaluación y conjunto sintético; **hotfix de exclusión en `/search`** (independiente) | — | ADR aceptado, huecos registrados, línea base medida |
| C1 | Índice de pasajes por generación; modo sin IA (búsqueda exacta y por frase, filtros, recuento, agrupación, listado); conversaciones privadas; panel de fuentes y visor con resaltado | Pasajes con localizador | Uso de extremo a extremo con la IA desconectada; 0 inferencias; pruebas de IDOR y exclusión |
| C2 | Modo IA de un paso: cola `chat`, contrato A4, validación, eventos de fase, cancelación, presupuestos, política de destino, resumen de un documento con cobertura y comparación de dos versiones | Tarea `answer`, `GroundedAnswer` y capacidades | Puertas deterministas de M1 en verde; resto comparado con la línea base |
| C3 | Asistentes y plantillas versionados (personal y proyecto); versión registrada en cada turno; exportación e importación JSON propia; guías | — | Primera versión completa |
| C4 | Ampliaciones medidas: reordenación, embeddings bajo demanda o índice híbrido, Agent Skills (subconjunto), agentes con `AgentRunner`, análisis exhaustivos como jobs, compartición en el tenant, streaming de texto | Según el caso | Mejora demostrada sin degradar permisos, privacidad ni presupuesto |

---

## 7. Enmiendas concretas al prompt

Texto listo para sustituir o añadir en `PROMPT_CHAT_DOCUMENTAL.md`.

**§1, sustituir el último párrafo por:**

> Trabaja por fases del ROADMAP con el flujo `phase-implementation` del repositorio: PLAN → AUDIT_PLAN (para y espera
> aprobación) → IMPLEMENT → AUDIT_CODE → VERSION. Dentro de una fase aprobada, no pidas confirmaciones rutinarias.
> No publiques, despliegues, hagas commits ni push sin autorización.

**§2, sustituir el párrafo de la frontera de integración por:**

> No modifiques doc_organize desde este repositorio. Cada carencia va a `docs/plan/DOC_ORGANIZE_GAPS.md` con su rodeo.
> Las ampliaciones de la librería se implementan en su repositorio con su propio flujo y release, y la web las consume
> según ADR-006. Huecos ya conocidos: tarea `answer` en `AiTask`; `page_numbers`, `captions` y ordinal en
> `ConversionChunk`; contrato y validador de respuestas con citas; capacidades del modelo; streaming opcional.

**§2, añadir «Hechos verificados (2026-12-04)»:** la tabla y las viñetas de §3 de esta auditoría.

**§8, añadir:**

> Antes de construir el chat, la búsqueda debe aplicar la exclusión efectiva (ADR-017), publicar generaciones
> completas de forma atómica, marcar los documentos truncados o no indexados y admitir búsqueda exacta por frase y
> código.

**§9, sustituir el contrato por** el de A4 (afirmaciones con cita literal verificada en el servidor) y añadir:

> La comprobación en ejecución es determinista (existencia, autorización, ámbito y cita literal presente). La
> evaluación semántica del respaldo es offline y con jueces calibrados.

**§12, añadir:**

> En las respuestas y exportaciones solo son clicables los enlaces que construye el servidor; las URL del texto
> generado se muestran como texto. La política de destino clasifica cada modelo como local o externo, la decide el
> admin y la muestra el selector de modo.

**§13, sustituir «Si una fuente pierde autorización…» por** la tabla de eventos de A1.

**§14, añadir:**

> El modo sin IA es una lectura síncrona acotada en la API. El modo IA corre en una cola `chat` con worker propio y sin
> Docling. La primera versión entrega eventos de fase y la respuesta final validada; el streaming de texto es una
> mejora medida. Comprueba la ventana efectiva comparando `usage.prompt_tokens` con lo enviado; un truncado es un error
> de compatibilidad.

**§16, añadir:** las puertas deterministas de M1 y la ubicación del conjunto real (en la aplicación, no en el
repositorio).

**§17, sustituir la tabla por** la de §6 de esta auditoría.

**Nuevo §13 bis, «Cumplimiento»:** art. 50 del Reglamento de IA (aviso y marcado en exportaciones, con revisión
jurídica), RGPD (retención, borrado, EIPD si procede) y extensión de ADR-016 a conversaciones y asistentes.

---

## 8. Decisiones que corresponden a negocio

1. **Retención** de conversaciones por defecto y qué ocurre al salir del proyecto: ocultar y purgar a los N días, o
   borrar en el acto.
2. **IA externa** con contenido del proyecto: ¿por tenant, por proyecto o solo con modelos locales?
3. **Cuotas** por usuario y tenant (reabre ADR-013).
4. **Citas literales** en el historial: sí con ocultación, o solo referencias.
5. **Ámbito «Todos los documentos convertidos»** en la primera versión, o solo el contexto organizado.

---

## 9. Fuentes consultadas

- [Agent Skills — especificación](https://agentskills.io/specification): `allowed-tools` es experimental y su soporte
  varía; carga progresiva en tres niveles.
- [OWASP LLM01:2026 Prompt Injection](https://genai.owasp.org/llm2026/llm012026-prompt-injection/) y
  [OWASP Top 10 for Agentic Applications](https://genai.owasp.org/top-10-for-agentic-applications-2026/).
- [Design Patterns for Securing LLM Agents against Prompt Injections](https://arxiv.org/abs/2506.08837) y
  [comentario de S. Willison](https://simonwillison.net/2025/Jun/13/prompt-injection-design-patterns/).
- [The lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/) y
  [EchoLeak](https://simonwillison.net/2025/Jun/11/echoleak/) (exfiltración por imágenes Markdown).
- [Anthropic — Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval).
- [Anthropic — Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents).
- [Anthropic — Scaling Managed Agents](https://www.anthropic.com/engineering/managed-agents).
- [Docling — Chunking](https://docling-project.github.io/docling/concepts/chunking/) e
  [hybrid chunking](https://docling-project.github.io/docling/_generated/examples/hybrid_chunking/).
- [Hybrid full-text and vector search with SQLite (RRF)](https://simonwillison.net/2024/Oct/4/hybrid-full-text-search-and-vector-search-with-sqlite/).
- [RAGAS](https://arxiv.org/pdf/2309.15217), [UAEval4RAG (ACL 2025)](https://aclanthology.org/2025.acl-long.415/) y
  [AbstentionBench](https://arxiv.org/pdf/2506.09038).
- [Ollama — context length](https://docs.ollama.com/context-length.md) (por defecto pequeño; truncado sin error para
  el cliente).
- LiteLLM: [notas de la v1.108.0](https://docs.litellm.ai/release_notes/v1.108.0/v1-108-0) (`/model/info` con
  `max_input_tokens` y `supports_function_calling`; los valores dependen de la configuración del proxy).
- Accesibilidad del streaming: [tianpan.co](https://tianpan.co/blog/2026-06-29-streaming-tokens-meet-the-screen-reader)
  y [MUI X Chat](https://mui.com/x/react-chat/accessibility/).
- Reglamento de IA, art. 50: [resumen tras el Digital Omnibus](https://usercentrics.com/knowledge-hub/eu-ai-act-high-risk-delay-article-50-transparency-consent/)
  (fuente secundaria; confirmar con el DOUE).

---

## 10. Addendum: JSON y Markdown del escaneo (2026-12-04)

**Pregunta**: ¿contienen las salidas actuales del escaneo todo lo que necesita el chat?

**Respuesta**: no del todo. Sirven para una primera versión con rodeos en la capa de integración, pero les faltan
identidad y tipo de fragmento, tablas con cabecera, separación de las descripciones automáticas y versión de la
conversión.

**Método**:

- muestra: un corpus real y privado de 213 documentos (107 PDF, 61 DOCX, 39 PPTX, 5 XLSX y 1 imagen) y 59 649
  fragmentos;
- revisión del código del conversor (`converter/converter.py`) y del tipo público `ConversionDocument`;
- scripts de medición de un solo uso, fuera del repositorio;
- aquí solo se recogen cifras agregadas.

| Hallazgo | Medida | Severidad |
|---|---|---|
| Las descripciones automáticas de imágenes van dentro del texto del fragmento y del Markdown, sin marca | 936; el 81 % en inglés | **A**: el chat podría citar como contenido del documento algo que generó un modelo |
| Las tablas del JSON van en tripletas y pierden la cabecera de la primera columna; no aparecen literalmente en el Markdown | Visto en las muestras | **A**: valores sin columna ni unidad; no se pueden resaltar |
| Fragmentos diminutos o enormes | El 31 % tiene menos de 40 caracteres; 175 pasan de 8 000; máximo 62 095 | **M**: hace falta agrupar en ventanas y partir |
| Sin identificador estable ni tipo de elemento | — | **M**: localizadores frágiles; índices y cabeceras sin filtrar |
| Jerarquía de títulos plana; hojas de cálculo sin título ni nombre de hoja | El 94 % de los fragmentos tiene un título | **M**: sección = racha de títulos iguales |
| Texto repetido (marcas de agua, avisos de licencia), a veces con datos personales | 24 % de los documentos; 4,3 % de los fragmentos | **M**: ruido y exposición innecesaria |
| Sin versión, opciones ni calidad de la conversión | — | **M**: no se sabe qué regenerar ni cuándo avisar de baja calidad |
| Rutas en NFD | 13 % | **b**: comparar y mostrar en NFC |
| Sin marcadores de página en el Markdown | — | **b**: el visor navega por título y cita |
| Documentos con licencia de uso restringida | Presentes en la muestra | Decisión de negocio sobre modelos externos |

**Ya funciona**:

- el 94 % de los fragmentos aparece literalmente en el Markdown;
- hay `page_numbers` en PDF, PPTX, XLSX e imagen;
- `sha256_hash` del original permite detectar cambios;
- el estado de conversión está en `cache.db`;
- docling-core (2.104.0 en la web y 2.92.0 en la librería) permite cambiar el serializador de tablas del troceador y
  añadir marcadores de página al Markdown.

Las reglas, los huecos (`G53+` desde la 1.5), las pruebas y la dependencia de la fase 12 están en el
[prompt](PROMPT_CHAT_DOCUMENTAL.md) desde la 1.2: §2.4, §2.5, §8.1, §9.2, §17, §18 y §19.

---

## 11. Auditoría de la versión 1.3 (2026-12-04)

**Objeto**: lo que la 1.3 añadió a la 1.2:

- la validación controlada de PDF nativos, escaneados y mixtos (§2.6);
- los requisitos de cobertura PDF/OCR y de figuras (§8.4);
- cinco filas nuevas en el §19.

**Base**: doc_organize_web 3.7.2 (`83883d1`) y doc_organize 2.15.0 (`2654e04`). Desde la base de las secciones
anteriores no cambian ni la conversión ni el escaneo.

**Veredicto**: aprobado con condiciones. La evidencia es valiosa y está bien acotada: fixture sintético, sin conexión,
solo cifras agregadas, límites explícitos y sin parchear la librería desde la web. El hallazgo principal es real, pero
la 1.3 lo trataba como un requisito del chat y no lo llevaba a §2.4, §8.1, §18 ni §19. Todas las condiciones se
resuelven en la 1.4.

**Estado posterior**: el fallo del PDF mixto se corrigió en doc_organize 2.15.1 (`ecd6732`, hueco G51, con pruebas
unitarias, de `ScanCommand` y de integración). doc_organize_web lo consume desde la 3.7.3 (`3696b47`, con doc_organize 2.15.2). Los documentos
convertidos antes siguen incompletos en la caché hasta reconvertirlos; eso es lo que la 1.5 deja al chat (§8.4.1).

**Verificación en el código**:

- *PDF mixto*: la primera pasada del escaneo convierte sin OCR, y `_needs_ocr` solo marca para la segunda los PDF o
  imágenes cuyo `parse_score` global es NaN. Docling, tanto en la 2.123.0 (librería) como en la 2.142.0 (web), calcula
  ese valor con `np.nanquantile(q=0.1)` sobre las páginas, que ignora las NaN. La web activa el OCR por defecto
  (`integrations/doc_organize/scan.py`). Por tanto, el fallo afecta hoy al escaneo real.
- *Barras invertidas*: docling-core guarda la URI de la imagen como `Path`, y el resolvedor de la web rechaza `\`
  (`domain/locations/paths.py`).
- *Recortes pequeños*: Docling usa `images_scale` = 1.0 por defecto y la librería no lo cambia.
- *No reproducido*: las cifras del §2.6 (5 fragmentos, 87 comprobaciones, 410 × 143 px). Se obtuvieron con Docling
  2.114.0 y docling-core 2.87.1, que no coinciden con ningún entorno del despliegue.

| Hallazgo | Severidad | Corrección en la 1.4 |
|---|---|---|
| El fallo del PDF mixto pierde datos en el escaneo actual (búsqueda, clasificación, contexto), no solo en el chat, y no estaba en `DOC_ORGANIZE_GAPS.md` | **A** | Primer hueco del §2.4 como corrección urgente de la librería; nuevo hecho «Escaneo» en el §2.3 |
| La fase 12 cerraba con una fila del §19 que solo cumple la librería, y el §18 no lo decía | **A** | Dependencia en el §18, con cierre alternativo (detección y aviso); fila del §19 separada por librería y web |
| Faltaban en el §2.4 los huecos de OCR por página, rutas portables y resolución de figuras, y un rodeo para detectar documentos ya afectados | **A** | Tres filas nuevas; el rodeo compara las páginas del PDF con las de `page_numbers` (§8.4.1), pendiente de verificar en la fase 11 |
| Evidencia no reproducible y versiones distintas de las del despliegue | **M** | Nota de reproducibilidad en el §2.6; la fase 11 la repite con el wheel de `uv.lock` (§8.4.9) |
| Figuras y consulta visual sin fase; fila del recorte incondicional | **M** | §8.4.6–7 repartidos entre la fase 12 (no llamar original a un recorte) y la 15; fila del §19 condicionada |
| Dos reglas distintas para asociar tablas (§8.1 frente a §8.4.5) | **M** | Una sola regla en el §8.1, con contraste por contenido |
| «Página física frente a número impreso» no se puede probar | **M** | La página se muestra como posición en el fichero (§8.1) |
| Las pruebas con Docling real no pueden correr en el CI | **M** | `@pytest.mark.integration` fuera del CI; el CI usa JSON sintéticos (§8.4.2, §19) |
| Requisitos con DEBE que la web no puede cumplir (§8.4.1–2) | **M** | Cada requisito dice si obliga a la librería o a la web, y en qué fase |
| Tamaño de los recortes descrito sin su causa | **b** | `images_scale` en el §2.4 y el §2.6 |
| Barras invertidas sin acotar: solo afectan a salidas generadas en Windows | **b** | Precisado en el §2.4 y el §2.6 |
| «Marcadores de página» ambiguo (el Markdown no los tiene) | **b** | «Códigos únicos de cada página» |
| Separadores `---` dentro de secciones; justificación y versión vigente desactualizadas | **b** | Corregidos |
