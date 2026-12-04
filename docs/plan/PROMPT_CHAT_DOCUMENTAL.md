# Prompt para implementar el chat documental

Versión: 1.5 · Fecha: 4 de diciembre de 2026 · Sustituye a las versiones 1.0 a 1.4 del mismo día.

Base verificada: doc_organize_web 3.7.3 (`develop`, `3696b47`), que consume doc_organize 2.15.2, y doc_organize
2.15.2 (`develop`, `5598a6f`). Respecto a 3.7.0 y 2.14.0, con las que se hizo la revisión, solo cambian:

- la exportación a Excel de la caché y una plantilla de contexto;
- la selección del OCR para PDF mixtos (2.15.1, hueco G51);
- la comparación en NFC de las claves del revisor de IA (2.15.2, hueco G52), ajena al chat.

Este documento especifica qué hay que construir; no describe funcionalidades que ya existan. Es autocontenido: se puede
usar como instrucción de trabajo sin la versión anterior. La justificación de cada cambio está en
[AUDITORIA_CHAT_DOCUMENTAL.md](AUDITORIA_CHAT_DOCUMENTAL.md). La evidencia de la 1.3 se recoge además en el §2.6.
Cómo se reparte y ejecuta entre dos personas: [CHAT_DOCUMENTAL_EJECUCION.md](CHAT_DOCUMENTAL_EJECUCION.md).

**Cambios respecto a la 1.0**:

- se trabaja por fases del ROADMAP, con parada en AUDIT_PLAN;
- la librería no se modifica desde la web;
- se incluyen los hechos verificados del código;
- decisiones tomadas: cola `chat`, modo sin IA síncrono, eventos de fase en lugar de streaming de tokens;
- índice de pasajes por generación y con exclusión efectiva;
- contrato de respuesta con cita literal comprobada en el servidor;
- revocación traducida a eventos reales;
- política de destino de los datos, enlaces no clicables, comprobación de la ventana de contexto y cumplimiento
  normativo;
- una primera versión más pequeña;
- puertas deterministas de evaluación;
- palabras normativas.

**Cambios respecto a la 1.1**: se revisaron los JSON y Markdown que genera hoy el escaneo sobre un corpus real (§2.5).
De ahí salen:

- los huecos del formato de conversión y sus rodeos (§2.4);
- las reglas para construir pasajes: tamaño, tablas, descripciones de imagen, texto repetido, índices, hojas de cálculo,
  Unicode y JSON antiguos (§8.1);
- la versión del formato en el índice (§8.2);
- el trato de las descripciones automáticas en respuestas y visor (§9.2, §10);
- una decisión de negocio sobre documentos con licencia (§3.3);
- casos de evaluación y de prueba nuevos (§17, §19);
- la dependencia de la fase 12 (§18).

**Cambios respecto a la 1.2**: validación controlada de PDF nativos, escaneados y mixtos (§2.6); fallo reproducido de
selección automática del OCR en PDF mixtos; requisitos de cobertura por página, procedencia de figuras y rutas de
imagen portables (§8.4), y pruebas de aceptación adicionales (§19). Estos hallazgos proceden de una comprobación
independiente de la muestra del §2.5. Documentarlos no significa que el conversor o el escáner estén corregidos.

**Cambios respecto a la 1.3** (auditoría de la 1.3, §11 de la auditoría):

- el fallo del PDF mixto está confirmado en el código con las dos versiones de Docling en uso y afecta ya al escaneo
  actual. Pasa a ser una corrección urgente de la librería (§2.4) y no espera a la fase 11;
- tres huecos nuevos en el §2.4: OCR por página, rutas de imagen portables y resolución de las figuras. Cada uno con su
  rodeo, incluida la detección de los documentos ya afectados;
- el §8.4 separa lo que corresponde a la librería de lo que corresponde a la web y da fase a cada requisito. La consulta
  visual pasa a la fase 15;
- una sola regla para asociar las tablas, con contraste por contenido (§8.1);
- la página se presenta como posición en el fichero, nunca como número impreso (§8.1);
- en el §18 la fase 12 depende de la corrección del OCR. En el §19 las filas se separan por librería y web, y las
  pruebas con Docling real quedan fuera del CI.

**Cambios respecto a la 1.4**: el fallo del PDF mixto está corregido en doc_organize 2.15.1 (hueco G51), y la web lo
consume en `develop`. Lo que queda para el chat es tratar los documentos convertidos antes de esa versión, que siguen
en la caché como `success` sin el texto de sus páginas escaneadas (§2.4, §8.4.1). Los huecos nuevos toman el siguiente número libre de `DOC_ORGANIZE_GAPS.md` (hoy `G53`).

**Palabras normativas**:

| Término | Significado |
|---|---|
| **DEBE / NO DEBE** | Obligatorio |
| **DEBERÍA** | Obligatorio salvo justificación escrita en el ADR o en el PLAN de la fase |
| **PUEDE** | Opcional |

---

## 1. Misión y forma de trabajar

Actúa como arquitecto de software y desarrollador sénior. Tu tarea es implementar un **chat documental** en
**doc_organize_web**, usando **doc_organize** a través de la capa de integración existente.

El objetivo: cualquier persona autorizada en un proyecto puede consultar su documentación desde una interfaz
conversacional con dos modos visibles, **Buscar sin IA** y **Responder con IA**, este con fuentes comprobables. También
puede guardar asistentes y plantillas para reutilizarlos.

La experiencia PUEDE inspirarse en la claridad de los asistentes conversacionales actuales: conversaciones, área de
mensajes, selector de ámbito y panel de fuentes. DEBE mantener la identidad visual, los componentes (Mantine) y las
convenciones de esta aplicación, sin copiar marcas.

**Forma de trabajar.**

- El trabajo se divide en las fases del §18.
- Cada fase se implementa con el flujo `phase-implementation` del repositorio (`/phase`):
  PLAN → AUDIT_PLAN → IMPLEMENT → AUDIT_CODE → VERSION.
- Tras AUDIT_PLAN **DEBES parar y esperar aprobación**.
- Dentro de una fase aprobada no pidas confirmaciones rutinarias.
- No adelantes trabajo de fases posteriores.

**Lo que no se acepta como entrega**: planes sin implementación, prototipos, respuestas simuladas o infraestructura sin
interfaz funcional.

**Decisiones y preguntas.**

- Las decisiones reversibles se resuelven con evidencia del repositorio.
- Pregunta solo por bloqueos reales, instrucciones incompatibles o las decisiones de negocio del §3.3.
- Mientras esperas respuesta, continúa con el trabajo independiente.

**Prohibido sin autorización expresa**: publicar, desplegar, hacer commits o push, enviar documentos privados a
servicios nuevos o alterar trabajo ajeno.

---

## 2. Repositorios, reglas y hechos verificados

### 2.1 Repositorios

| Repositorio | Ruta de referencia (confírmala) |
|---|---|
| Librería | `C:\Desarrollo\python\libs\doc_organize` |
| Aplicación web | `C:\Desarrollo\python\libs\doc_organize_web` |

### 2.2 Reglas que prevalecen

Antes de editar, lee:

- `.github/SHARED_INSTRUCTIONS.md`;
- los ADR de `docs/adr/`;
- `docs/plan/DOC_ORGANIZE_GAPS.md`;
- la versión de doc_organize fijada en `backend/pyproject.toml`.

En particular:

1. **No modifiques doc_organize desde este repositorio.**
   - Cada carencia va a `DOC_ORGANIZE_GAPS.md` con un `G<n>` nuevo (el último usado es G50) y su rodeo temporal en la
     capa de integración.
   - Las ampliaciones de la librería se implementan en su propio repositorio, con su flujo (`/new-feature`), su
     versión y su wheel. La web las consume según ADR-006 §6.
   - Si no tienes autorización para cambiar la librería, comunica el bloqueo concreto y no inventes la API.
2. **Solo `backend/app/integrations/doc_organize/` importa `doc_organize`** (lo comprueba un test de arquitectura).
3. **No inventes APIs.** Verifica las firmas en el wheel instalado o en el clon local. Si no puedes,
   `PENDIENTE DE VERIFICAR`.
4. **Operaciones pesadas como jobs.** La API solo encola y consulta (ADR-002). Las lecturas acotadas, como `/search`,
   pueden ser síncronas.
5. **Autorización antes que existencia**: un recurso ajeno responde 404. **Nunca SQLite en una ubicación de red.**
6. **Contrato primero**: `scripts/export_openapi.py` y `npm run gen:api` en el mismo cambio.
7. **Repositorio público**: solo documentos sintéticos en código, tests, fixtures y capturas. El CI no usa red, GPU ni
   modelos.

### 2.3 Hechos verificados (2026-12-04)

Parte de estos hechos. Si en tu versión del código alguno ha cambiado, verifícalo y anótalo en el PLAN.

| Área | Hecho | Dónde |
|---|---|---|
| Búsqueda | FTS5, **una fila por documento** (`path`, `title`, `body`), en `state/<proyecto>/search.db`; solo indexa `Conversión/` | `backend/app/domain/search/index.py` |
| Búsqueda | Trunca cada documento a 2 000 000 caracteres **sin marcarlo** | `MAX_INDEXED_CHARS` |
| Búsqueda | Filtra por carpeta de origen pero **no aplica la exclusión efectiva** de ADR-017 | `search_content` en `api/v1/documents.py` |
| Búsqueda | El reindexado confirma cada 200 ficheros mientras la API lee; un cambio de esquema borra las tablas | `reindex`, `_connect` |
| Búsqueda | `unicode61 remove_diacritics 2`, sin *stemming*; cada palabra con prefijo y todas obligatorias, sin frase ni orden: `PR-SEG-004` se parte en tres términos | `match_query` |
| Búsqueda | Consulta síncrona en la API con tope de 5 s (`search_too_broad`) | `QUERY_SECONDS` |
| Conversión | `HierarchicalChunker` con su serializador por defecto: un fragmento por elemento (párrafo, lista, tabla), sin tope de tamaño; tablas en tripletas | `converter/converter.py` (librería) |
| Conversión | El JSON guarda `headings`, `page_numbers`, `captions` e `image_descriptions` por fragmento, pero `parse_conversion_document` **descarta** todo salvo `text` y `headings`; no hay identificador estable de fragmento | `context/conversion_document.py` (librería) |
| Conversión | Lo que tienen y lo que les falta a los JSON y Markdown reales para el chat | §2.5 |
| Escaneo | Primera pasada sin OCR; la segunda, con OCR, recoge los PDF e imágenes que lo necesitan. **Desde doc_organize 2.15.1** (G51) basta con que una página tenga `parse_score` NaN: antes solo contaba la nota global, que Docling calcula sin las páginas NaN, y los PDF mixtos perdían sus páginas escaneadas con `success`. Los convertidos antes de 2.15.1 siguen así en la caché: solo se reprocesan si el fichero cambia o con «Forzar reconversión». La web activa el OCR por defecto | `_needs_ocr` en `converter/converter.py` (librería); `integrations/doc_organize/scan.py` (web); G51; §2.6 |
| Escaneo | Docling genera las imágenes con `images_scale` = 1.0 (72 ppp), sin ajuste de la librería. En Windows, las referencias de imagen del Markdown salieron con `\` en el §2.6, lo que encaja con que docling-core guarde la URI como `Path` | `converter/converter.py` (librería); §2.6 |
| IA | `AiTask` es un `Literal` cerrado (`classify`, `enrich`, `taxonomy_design`, `agent`, `embed`, `dedup`): **no hay tarea de respuesta** | `core/models.py` (librería) |
| IA | `LlmClient`: `complete_json` (`json_schema` con respaldo `json_object`), `complete_with_tools` y `embed`; **sin streaming** | `ai/llm_client.py` (librería) |
| IA | `AgentRunner`: herramientas de solo lectura, topes de pasos, tokens y llamadas, `CancelToken`, respuesta validada | `ai/agents.py` (librería) |
| IA | `EmbeddingIndex`: un vector por extracto de documento (clasificación y duplicados), en `.doc_organize/embeddings/` **del destino** (puede ser de red), leído entero en memoria | `ai/embeddings.py` (librería) |
| IA | Configuración de IA **de instancia**; opt‑in por ejecución; `ai_usage`; sonda de modelo; **no existe clasificación de destino** (local o externo); cuotas por tenant fuera de alcance | ADR-013, ADR-014, `integrations/doc_organize/ai.py` |
| Versiones | Detección conservadora por nombre; la vigente la confirma una persona (`set_current_version`) | `context/versions.py` (librería) |
| Permisos | Tenant + miembro del proyecto (`owner`/`editor`/`viewer`) o `projects.all`; **sin ACL por documento** | ADR-013, `domain/tenancy/` |
| Ejecuciones | Colas `cpu` y `gpu`, `worker_concurrency = 1`, un subproceso *spawn* por job, un escritor por proyecto; los runs **no tienen clave de idempotencia** | ADR-002, `core/config.py` |
| Progreso | SSE que sondea `run_events` cada segundo; progreso como mucho una vez por segundo; 5 flujos por usuario **por proceso** | ADR-008, `api/v1/runs.py` |
| Visor | `marked` + DOMPurify; quita las imágenes externas, pero **deja clicables los enlaces externos**; no abre el documento en un localizador ni resalta pasajes | `features/documents/renderMarkdown.ts` |
| Evaluación | Hay conjunto de oro y evaluación para la clasificación, un patrón reutilizable | `GoldCard`, `integrations/doc_organize/evaluation.py` |

### 2.4 Huecos de doc_organize ya identificados

Regístralos en `DOC_ORGANIZE_GAPS.md` en la fase 11, con el siguiente número libre (hoy `G53`). El primero ya está resuelto: era un fallo del
escaneo, no algo que solo necesitara el chat, y se corrigió como hotfix en doc_organize 2.15.1 (G51). Se mantiene en la
tabla por lo que deja pendiente. En la columna «Rodeo» se indica si existe uno temporal permitido.

Origen de los huecos:

- el primero y los dos que siguen a los del formato, de la validación del §2.6;
- los cinco del formato de conversión, de la revisión del §2.5.

Cualquier ampliación del formato DEBE ser **aditiva**: los consumidores actuales (reglas, clasificación, sitio) siguen
funcionando con JSON nuevos y antiguos.

| Hueco | Qué pedir a la librería | Rodeo |
|---|---|---|
| OCR por página en PDF mixtos (**resuelto en 2.15.1, G51**) | Hecho: `_needs_ocr` pide OCR si alguna página tiene `parse_score` NaN. Queda pedir el inventario de páginas en el bloque `conversion` (total, con texto nativo, con OCR, sin texto) | Para los documentos convertidos antes de 2.15.1, solo detección (§8.4.1): comparar las páginas del PDF con las de `page_numbers` y marcar la cobertura como desconocida. Recuperar el texto exige reconvertirlos |
| Formato de conversión versionado | Bloque `conversion` en el JSON con `format_version`, fecha, versiones de doc_organize y Docling, opciones de la conversión (OCR y motor, descripción de imágenes y modelo, modo de tablas), número de páginas y la calidad de Docling (`confidence`: notas de análisis, maquetación y OCR) | Parcial: lo que falta se trata como «desconocido»; la fecha y el estado salen de `cache.db` |
| Fragmentos con identidad y tipo | Por fragmento: `id` estable dentro de la conversión (p. ej. a partir de los `self_ref` de sus elementos), `labels` de Docling (párrafo, tabla, lista, título, índice, imagen, fórmula, pie de foto, cabecera o pie de página) y `page_numbers` y `captions` en el tipo público | Sí: ordinal + huella del texto y heurísticas de tipo (§8.1), con su `G<n>` |
| Tablas legibles | Serializar las tablas de los fragmentos en Markdown con su fila de cabecera (docling-core admite `serializer_provider` en `HierarchicalChunker` en las versiones de la web y de la librería), partir las enormes repitiendo la cabecera y dar el nombre de hoja en las hojas de cálculo | Sí: tomar la tabla del Markdown del documento por orden de aparición; sin nombre de hoja, solo su número |
| Descripciones de imagen separadas | Texto generado por el modelo de descripción fuera de `text` (solo en `image_descriptions`, con el modelo usado) y marcado en el Markdown como descripción automática | Sí: quitar de `text` las cadenas de `image_descriptions` y tratarlas como pasaje `generated` (§8.1) |
| Markdown navegable | Marcadores de página en el Markdown (`page_break_placeholder` de Docling) | No hace falta para la primera versión: el visor navega por título y cita |
| Rutas de imagen portables | Escribir las referencias de imagen del Markdown con `/` (`as_posix()`). En Windows salen con `\`, que el resolvedor de la web rechaza. Prioridad baja: los workers de la web corren en Linux y el corpus del §2.5 usa `/` | Sí: normalizar las referencias conocidas en una capa controlada del backend y validarlas después con el resolvedor (§8.4.8) |
| Resolución de las figuras | Fijar `images_scale` y medir el coste de 2.0. Docling usa 1.0 (72 ppp) por defecto y la librería no lo cambia: los recortes del §2.6 quedaron en unos 410 × 143 px | No hace falta hasta la consulta visual (fase 15) |
| Regenerar sin reconvertir (opcional) | Guardar el `DoclingDocument` sin pérdida junto al JSON, para volver a trocear y serializar sin repetir la conversión ni el OCR; medir antes su tamaño | Ninguno: hoy cambiar el troceado exige reconvertir |
| Pasajes con localizador | `iter_passages(json) -> Passage` que aplique lo anterior y devuelva el localizador del §8.1 | Sí: construirlos en la capa de integración, con su `G<n>` |
| Tarea de respuesta | `AiTask` `answer`, con modelo, clave, `max_tokens` y alias por defecto propios | No: reutilizar `agent` mezcla configuración y presupuesto; solo con decisión explícita registrada |
| Respuesta fundamentada | Modelos `GroundedAnswer`/`Claim`/`Citation` y `validate_citations(answer, passages)` deterministas | Sí: implementarlos en la web y migrarlos a la librería después |
| Capacidades del modelo | Lectura de `/model/info` de LiteLLM: ventana, herramientas, salida estructurada | Sí, en la capa de integración |
| Streaming (fase 15) | `LlmClient.stream_text(task, messages)` con uso final y cancelación | No hace falta hasta la fase 15 |

### 2.5 Artefactos de conversión (medidos el 2026-12-04)

Se revisaron las salidas de `Conversión/` de un corpus real y privado: 213 documentos (107 PDF, 61 DOCX, 39 PPTX,
5 XLSX y 1 imagen) y 59 649 fragmentos.

- **Versiones**: los campos coinciden con el conversor actual (doc_organize 2.14.0). El `uv.lock` de la web fija
  Docling 2.142.0 y docling-core 2.104.0; el entorno de la librería tiene 2.123.0 y 2.92.0. Las dos versiones de
  docling-core admiten `serializer_provider` en `HierarchicalChunker`. Los JSON no dicen con qué versión se generaron,
  y eso es parte del hueco.
- **Con o sin descripción de imágenes**, el formato es el mismo salvo el campo `image_descriptions`.
- **Tamaño**: los JSON ocupan 27,6 MB y los Markdown 28,2 MB, unos 130 kB por documento de cada tipo.
- **Privacidad**: en el repositorio solo se citan cifras agregadas, nunca contenido.

**JSON de un documento**:

- `source_path` (relativa), `title` (el **nombre del fichero**, no el título del documento), `size_bytes`,
  `sha256_hash` del original, `modified_time` y `ocr_required`;
- `chunks[]`, cada uno con `text`, `headings`, `page_numbers` y, si las hay, `captions` e `image_descriptions`.

El estado y los errores de conversión no están en el JSON: viven en `cache.db` (`conversion_status`, `error_message`,
`mime_type`…).

**Markdown**: export de Docling con las imágenes referenciadas (`img/<nombre>/…`). Los títulos van con niveles
`#`–`######` (el 89 % en `##`). No hay marcadores de página. Las imágenes y fórmulas no extraídas quedan como
`<!-- image -->` (292) y `<!-- formula -->` (36).

| Necesidad del chat | ¿Está? | Medida | Consecuencia |
|---|---|---|---|
| Texto por pasaje | Sí, pero con mala granularidad | Mediana de 127 fragmentos por documento (media 280). Longitud: p5 = 5, p50 = 109, p95 = 956 y máximo 62 095 caracteres. El 31 % tiene menos de 40 caracteres; 175 pasan de 8 000 (tablas de XLSX, PPTX y DOCX) | Ventanas: fusionar los pequeños y partir los enormes (§8.1) |
| Identificador estable de fragmento | No | Solo la posición en la lista | Ordinal + huella hasta que la librería dé un `id` (§2.4) |
| Tipo de elemento | No | Ni tabla, ni índice, ni imagen, ni fórmula, ni cabecera repetida | Heurísticas frágiles hasta tener `labels` (§2.4) |
| Ruta de títulos | Parcial | El 94 % de los fragmentos tiene un único título y el 2,7 % ninguno (portadas). La jerarquía no se conserva. Las hojas de cálculo no tienen títulos ni nombre de hoja | La «sección» es la racha de fragmentos con el mismo título, no un árbol |
| Página, diapositiva u hoja | Parcial | `page_numbers` en PDF, PPTX, imagen y XLSX (en XLSX es el número de hoja, sin su nombre); vacío en DOCX, como es de esperar. El Markdown no tiene marcadores de página | Localizador por título y cita; la página solo cuando exista |
| Tablas con cabeceras | No en el JSON | Las tablas van en tripletas `fila, columna = valor`: se pierde la cabecera de la primera columna y el texto no aparece literal en el Markdown, que sí conserva la tabla completa | Pasaje de tabla tomado del Markdown o serializado en Markdown por la librería (§2.4) |
| Correspondencia JSON ↔ Markdown (para resaltar) | Casi | El 94 % de los fragmentos (56 040 de 59 491) aparece literal en el Markdown. Los fallos son sobre todo tablas y caracteres escapados | Normalizar antes de buscar; tablas según la fila anterior |
| Descripciones de imagen | Mezcladas con el texto | 936 descripciones (el 81 % en inglés), **todas dentro de `text`** y también en el Markdown como un párrafo normal tras la imagen. Solo `image_descriptions` permite saber que no son del documento | Pasaje aparte marcado como generado; nunca respaldo de una afirmación `documented` (§9.2) |
| Texto repetido | Ruido | En el 24 % de los documentos (52) hay textos de más de 30 caracteres repetidos al menos 5 veces (marcas de agua, avisos de licencia, cabeceras no detectadas): 2 560 fragmentos, el 4,3 %. Algunos contienen datos personales | Deduplicar al indexar y marcar (§8.1) |
| Índices (tablas de contenido) | Ruido | Tablas de índice con puntos guía, sin marca de tipo | Filtrar por heurística hasta tener `labels` |
| Imágenes y fórmulas sin texto | No | `<!-- image -->` y `<!-- formula -->` sin contenido | Declarar la limitación: no hay comprensión visual ni de fórmulas |
| Versión y opciones de la conversión, calidad | No | Ni fecha, ni versiones, ni opciones, ni notas de calidad de Docling | No se sabe qué regenerar al cambiar el conversor ni avisar de texto de baja calidad (§2.4) |
| Normalización Unicode | No | El 13 % de las rutas de origen (28) está en NFD (acentos descompuestos) | Comparar y mostrar en NFC; guardar la ruta original para acceder al fichero |
| Fallos de conversión | En otra fuente | Un documento fallido no tiene JSON; su estado está en `cache.db` | El recuento de no indexados combina `cache.db` y el índice |
| Restricciones de uso | No | Hay normas adquiridas con avisos de licencia que limitan su uso | Decisión de negocio sobre el envío a modelos externos (§3.3) |

### 2.6 Validación controlada de PDF nativos, escaneados y mixtos

**Método (2026-12-04).** Se generó un PDF nativo de dos páginas con texto español, códigos únicos por página,
encabezados repetidos, dos tablas y dos gráficos rasterizados. Las tablas incluían euros, porcentajes, decimales con
coma y un importe negativo. Se renderizó con Poppler a 200 ppp para crear otro PDF formado solo por imágenes, sin
capa de texto, y se creó un PDF mixto con la primera página nativa y la segunda escaneada. Se revisaron visualmente
las páginas y las imágenes exportadas. Un lector independiente confirmó dos páginas y cero caracteres de texto
extraíble en ambas páginas del PDF escaneado.

Se utilizó el conversor real del código local de doc_organize 2.14.0, con Docling **2.114.0**, docling-core **2.87.1**,
RapidOCR **3.9.2**, ONNX Runtime y pesos PP-OCRv6 locales. Son las versiones del intérprete utilizado en esta
comprobación, distintas de las indicadas para otros entornos en §2.5: los resultados deben reproducirse también con
el wheel y dependencias del despliegue. Las descargas estaban desactivadas y Hugging Face/Transformers en modo
offline. No se usó descripción generativa de imágenes. El motor avisó de una fuente de visualización `FZYTK.TTF`
ausente, pero terminó las conversiones; el aviso forma parte de las limitaciones del entorno.

Se ejecutaron cinco conversiones directas y un `ScanCommand.run()` completo sobre los tres PDF con
`ScanOptions(use_ocr=True, extract_images=True, allow_model_downloads=False)` y los modelos locales. No se modificó
el código de producción para estas pruebas.

| Caso | Fragmentos JSON | Páginas en los fragmentos | Imágenes exportadas | `ocr_required` | Resultado |
|---|---:|---|---:|---|---|
| Nativo sin OCR, extrayendo imágenes | 10 | 1 y 2 | 2 | `false` | Conserva los textos y tablas comprobados, con su página correcta |
| Escaneado sin OCR, extrayendo imágenes | 0 | Ninguna | 2 | `true` | `success=True`, pero sin texto consultable en el JSON |
| Escaneado con OCR explícito | 10 | 1 y 2 | 2 | `true` | Recupera textos y tablas; aplicar OCR no cambia necesariamente la marca |
| Mixto con OCR explícito en el conversor | 10 | 1 y 2 | 2 | `false` | Recupera ambas páginas, incluida la escaneada |
| Nativo sin extracción de imágenes | 10 | 1 y 2 | 0 | `false` | Conserva texto y tablas; el Markdown tiene dos `<!-- image -->` |
| Mixto en el escaneo automático con OCR habilitado | 5 | Solo 1 | 2 | `false` | Pierde texto y tabla de la página 2, aunque la caché registra `conversion_status=success` |

El escaneo completo informó tres documentos convertidos, cero errores y un único documento procesado con OCR: el
totalmente escaneado. El nativo y el totalmente escaneado conservaron ambas páginas en sus JSON; el mixto no se
seleccionó para la segunda pasada. Es un fallo de detección de necesidad de OCR: la llamada directa con OCR sí
recupera la página omitida. `ocr_required` global y `conversion_status=success` no demuestran cobertura completa.

El código confirma el mecanismo con las versiones del §2.5, Docling 2.123.0 y 2.142.0:

- el escaneo solo envía a la segunda pasada los documentos cuyo `parse_score` global es NaN;
- Docling calcula ese valor como el cuantil 0,1 de las páginas e ignora las que son NaN;
- por tanto, basta una página nativa para que el PDF no se reprocese.

El fallo afectaba también a la búsqueda, la clasificación y el contexto. Está corregido en doc_organize 2.15.1
(G51); los documentos convertidos antes siguen incompletos hasta reconvertirlos (§2.4).

En las conversiones directas se superaron **87 comprobaciones de artefactos**: éxito, códigos únicos de cada página,
pertenencia de textos a su página, pies de figura, valores de tabla, referencias a PNG existentes y comportamiento
sin extracción. Se conservaron `1.234,56`, `-45,67`, `2.345,89` y `78,90`; los porcentajes variaron solo en espacios
en estos ejemplos. Esa cifra no incluye como éxito la cobertura fallida del mixto automático ni representa una
tasa general de precisión de OCR.

**Reproducibilidad.** Las cifras de esta sección son indicativas:

- el fixture, el script y el registro de las comprobaciones no están en ningún repositorio;
- las versiones del entorno no coinciden con las del despliegue.

La fase 11 las repite con el wheel de `uv.lock` (§8.4.9). El mecanismo del fallo del mixto, en cambio, sí está
confirmado en el código.

Las imágenes exportadas eran recortes de los gráficos de aproximadamente **410 × 143 píxeles**, frente a las
imágenes originales de **800 × 320**. Conservaban barras, colores y etiquetas inferiores, pero el título superior
quedó fuera del recorte. En el nativo sin OCR ese título tampoco apareció como texto en las salidas. Con OCR apareció
como encabezado (`GRAFICO1: CONTROLES`), alterando la ruta de títulos de fragmentos posteriores. Contar dos imágenes
no demuestra conservación íntegra de su información ni de su jerarquía. El tamaño de los recortes es coherente con
`images_scale` = 1.0 (72 ppp), el valor por defecto de Docling, que la librería no cambia (§2.4).

Los pies «Figura 1…» y «Figura 2…» aparecieron como texto de fragmentos independientes, sin relación explícita con
los PNG. En esta fixture no se generaron `captions`, identificadores de figura, coordenadas ni rutas de imagen en
los fragmentos JSON. El Markdown sí enlazaba los PNG y los archivos existían. En Windows los destinos generados
usaban barras inversas (`img\native\…`); la API de la web exige rutas relativas con `/`. Solo afecta a salidas
generadas en Windows, por ejemplo con la CLI: los workers de la web corren en Linux y el corpus del §2.5 usa `/`. La
existencia de los PNG no sustituye una prueba de navegación y portabilidad en el visor.

**Límites.** Se ha validado una fixture limpia a 200 ppp, no baja resolución, inclinación, rotación, tablas partidas
entre páginas, celdas combinadas, manuscritos o todos los corpus reales. No se ha evaluado la exactitud de
descripciones generativas o de un modelo multimodal. Los requisitos derivados se concretan en §8.4.

---

## 3. Decisiones

### 3.1 Tomadas

Se recogen en el ADR-019 «Chat documental». No se reabren sin evidencia medida.

1. **Chat integrado** en la aplicación, que reutiliza autenticación, proyectos, ejecuciones, IA y visor. Una solución
   externa solo se estudia si demuestra ventajas y resuelve la misma integración, y cambiar el producto requiere una
   decisión de negocio.
2. **Modo sin IA = lectura síncrona acotada en la API** (como `/search`): sin job, sin cola y sin ninguna llamada a
   modelos.
3. **Modo con IA = run en una cola nueva `chat`**, atendida por un servicio `worker-chat` que no importa Docling, con
   concurrencia y timeouts propios y sin bloqueo de escritura del proyecto.
   - Se amplía `DOW_WORKER_QUEUES` y compose.
   - Un turno con IA no DEBE esperar detrás de un escaneo.
4. **Entrega progresiva por eventos de fase**: `scope`, `retrieve`, `generate`, `validate` y `end` sobre `run_events`,
   y la respuesta final ya validada. El streaming de texto provisional es una ampliación medida (fase 15).
5. **Índice de pasajes propio de la web**, FTS5 por proyecto y **por generación** (§8). Sustituye o absorbe el índice
   actual de `/search`: no DEBE haber dos búsquedas divergentes.
6. **Contrato de respuesta con afirmaciones y cita literal** comprobada en el servidor (§9).
7. **Conversaciones privadas del usuario**, ligadas a **un único proyecto que no cambia**. El `owner` del proyecto no las
   ve. Sin consultas entre proyectos en esta versión.
8. **Persistencia**: conversaciones, turnos, referencias y asistentes en `config.db` (Alembic, copias, cascada). El
   índice de pasajes, reconstruible, va en `state/<proyecto>/`.
9. **Sin framework de agentes, base vectorial, MCP, GraphRAG, multiagente ni microservicios** salvo necesidad medida en
   la fase 15. Los agentes, si llegan, usan `AgentRunner`.

### 3.2 A medir en la fase 11

Las conclusiones van al ADR, con su evidencia.

- Línea base de la búsqueda actual: tiempos, tamaño del índice, recall con consultas etiquetadas, documentos truncados
  o no indexados.
- Granularidad de los pasajes: tamaño de ventana y tratamiento de tablas (§8).
- Coste de la búsqueda exacta (tokenizador `trigram`) por tamaño de índice.
- Ventana de contexto real de cada modelo disponible (§15).
- Crecimiento de `config.db` por turno, para fijar la retención.

### 3.3 Pendientes de negocio

Pregunta por ellas. Mientras no haya respuesta, aplica el valor conservador indicado.

| Decisión | Valor mientras no se decida |
|---|---|
| Retención de conversaciones y efecto de salir del proyecto | Ajuste administrable **sin valor inventado**: el ADR propone uno y queda pendiente de aprobación; al salir del proyecto se pierde el acceso al instante (404) |
| ¿Contenido del proyecto a modelos externos? ¿Por tenant, por proyecto o nunca? | Modo IA **deshabilitado** con explicación hasta que el admin clasifique al menos un modelo y el proyecto admita ese destino (§12) |
| Cuotas por usuario y tenant (reabre ADR-013) | Solo límites técnicos: un turno con IA activo por conversación, concurrencia por usuario y presupuesto por turno |
| ¿Cita literal en el historial o solo referencias? | Guardar la cita (≤ 300 caracteres por referencia) sujeta a la misma ocultación que el mensaje; confirmar en AUDIT_PLAN |
| ¿Ámbito «Todos los documentos convertidos» en la primera versión? | Ofrecerlo solo como ámbito explícito y separado, nunca como respaldo silencioso |
| Documentos con licencia o uso restringido (p. ej. normas adquiridas): ¿pueden ir a modelos externos? | El `owner` puede marcar carpetas del proyecto como «sin IA externa» (mismo validador de rutas que las exclusiones de ADR-017); sus pasajes solo van a modelos `local`. Hasta decidirlo, ningún proyecto admite destinos externos |

---

## 4. Alcance del producto y vocabulario

Dos modos claramente visibles:

- **Buscar sin IA**: búsqueda textual y exacta, filtros, extractos y operaciones estructuradas.
- **Responder con IA**: interpretación y síntesis sobre pasajes autorizados y recuperados para la tarea, con fuentes.

| Elemento | Definición |
|---|---|
| Prompt o plantilla | Instrucción parametrizada para una tarea, con variables tipadas y formato esperado |
| Skill | Paquete reutilizable de instrucciones, ejemplos y recursos; no garantiza la ejecución de pasos (fase 15) |
| Flujo o procedimiento | Secuencia ejecutada y validada por código, con entradas, pasos y condiciones de terminación |
| Agente | Ejecución en la que el modelo elige herramientas y pasos dentro de límites (fase 15) |
| Asistente | Configuración visible que reúne instrucciones, modo, ámbito por defecto y capacidades para una finalidad |
| Corpus | Conjunto de documentos autorizado y seleccionado para una consulta |
| Fuente | Pasaje o dato estructurado identificable que respalda una respuesta |

En la interfaz de la primera versión se habla de «Asistentes» y «Plantillas de pregunta». «Skill» y «agente» no
aparecen hasta que existan.

Hay que distinguir tres cosas: esta especificación, los prompts internos de la aplicación (versionados en código) y
las instrucciones que editan los usuarios. **Ninguna instrucción editable, skill o documento puede modificar la
autorización, los límites ni las políticas aplicadas por código.**

El perfil de clasificación del contexto **no** se incorpora automáticamente como instrucción del chat. Si alguna parte
es útil (glosario, dominios), se decide en el ADR y se pasa como datos, separada de las instrucciones de tarea.

---

## 5. Ámbito y documentación consultable

- El ámbito inicial de una conversación es el **contexto organizado** del proyecto. El usuario PUEDE restringirlo a
  documentos, dominios, tipos de material, etiquetas o carpetas, y elegir versiones vigentes o históricas.
- El ámbito se guarda en cada turno. Si cambia entre turnos, la interfaz lo indica.
- «Todos los documentos convertidos» es un ámbito aparte, explícito (§3.3). El sistema **NO DEBE** pasar del contexto a
  todos los documentos en silencio.
- Cada respuesta y exportación DEBE identificar lo que queda fuera y por qué: exclusión efectiva, sin conversión,
  conversión vacía o fallida, truncado, versión no seleccionada o índice desactualizado.
- También DEBE indicar lo que la conversión no contiene: imágenes sin descripción, fórmulas no extraídas y texto de
  baja calidad (cuando la librería informe de la calidad). Las **descripciones automáticas de imágenes** no son
  contenido del documento: se muestran como tales y nunca se presentan como algo que dice el documento.
- El contenido sale de los artefactos de conversión. El contexto aporta clasificación y ámbito. Un documento no se
  indexa varias veces por existir en `Conversión/`, `organizado/` y `site/`. Los duplicados por contenido se señalan
  cuando la deduplicación los conoce.
- La **vigencia** es la decisión humana `set_current_version` del contexto, no la versión más alta del nombre. Si no hay
  decisión, se dice.
- La ayuda de la aplicación, si se incorpora, es un corpus separado y etiquetado. Sin búsqueda en Internet.
- Los identificadores llevan `project_id` y la autorización se resuelve por proyecto, para poder estudiar más adelante
  las consultas entre proyectos sin conceder acceso implícito.

---

## 6. Modo «Buscar sin IA»

DEBE funcionar con el servicio de IA desactivado o caído, y ofrecer:

- búsqueda por palabras, **frase exacta** y **referencias o códigos exactos**, con filtros de ámbito;
- extractos literales con el término resaltado y enlace al visor en el pasaje;
- **recuentos y agrupaciones exactos** sobre metadatos autorizados: por dominio, tipo, carpeta, estado de clasificación
  o versión;
- listados completos paginados: sin clasificar, de un dominio, de un tipo;
- formularios para consultas frecuentes y sugerencias de reformulación deterministas.

Ejemplos: «Buscar control de accesos», «Procedimientos del dominio Seguridad», «Contar por tipo», «Mostrar documentos
sin clasificar».

**Garantía**: en este modo no se invoca **ningún** modelo, ni para interpretar, reformular, reordenar, titular,
resumir, calcular embeddings ni responder.

- La operación la elige el usuario o una regla determinista.
- Ningún turno dispara inferencias de forma indirecta.
- Los documentos pueden venir de conversiones previas con OCR o descripciones de imagen: la garantía es sobre la
  consulta, y así debe explicarse.
- La garantía se comprueba con un contador de llamadas en las pruebas.

**Presentación.**

- Un turno sin IA se muestra como **resultados** (lista, tabla, recuentos), no como prosa redactada.
- Una pregunta abierta que exige interpretación se responde con la limitación y dos acciones: convertirla en búsqueda
  o pasar al modo IA de forma explícita.
- Un recuento exacto y una página de resultados se distinguen siempre.
- «Sin coincidencias» nunca equivale a «no existe en la organización».

---

## 7. Tratamiento por tipo de consulta

| Tipo | Tratamiento | Versión |
|---|---|---|
| Pregunta puntual | Recuperar pasajes relevantes con su sección padre como contexto | Primera |
| Resumen de un documento | Recorrer el documento completo por secciones (*map‑reduce*) con cobertura controlada; si el presupuesto no alcanza, resultado parcial declarado | Primera |
| Comparación de dos versiones | Diferencias textuales calculadas por código, más una interpretación separada y atribuida a cada versión | Primera |
| Recuento o agrupación | Consulta estructurada al inventario autorizado | Primera (modo sin IA) |
| Petición ambigua | Pedir solo la aclaración necesaria, conservando el trabajo útil | Primera |
| Listado exhaustivo o contradicciones en un ámbito amplio | **Operación de análisis** aparte, no un turno: estimación previa de coste y documentos, confirmación, job con seguimiento de cobertura y resultado parcial si no termina | Fase 15 |

Un límite de resultados no demuestra exhaustividad. La cobertura se incluye en respuestas y exportaciones cuando afecta
a su interpretación. Una comparación no atribuye a una versión lo que solo aparece en otra.

La estrategia PUEDE elegirla un modelo en modo IA, pero el servidor decide qué operaciones existen, sus permisos y sus
límites.

---

## 8. Índice de pasajes y recuperación

**Antes del chat** (fase 11), la búsqueda actual DEBE:

- aplicar la exclusión efectiva;
- marcar los documentos truncados;
- distinguir «índice no disponible» de «sin resultados».

### 8.1 Unidad y localizador

Los pasajes se construyen a partir del JSON de conversión con estas reglas, que salen de las medidas del §2.5. Cada
regla se aplica igual en la indexación y en la validación de citas.

- **Ventanas.**
  - Se fusionan los fragmentos consecutivos con el mismo título hasta un tope de tokens fijado en la fase 11
    (equivalente a `merge_peers` de Docling). El 31 % de los fragmentos tiene menos de 40 caracteres.
  - Los que pasan del tope se parten por párrafos o por filas.
  - La **sección** es la racha de fragmentos consecutivos con el mismo título: la jerarquía no se conserva (el 94 %
    tiene un solo título). Es el contexto ampliado (*small‑to‑big*), acotado por el mismo presupuesto.
  - Los fragmentos sin título (portadas) forman su propia sección, «Inicio del documento».
  - Si hay que adaptar la estructura, se documenta el motivo; no se refragmenta por comodidad.
- **Tablas.**
  - Una tabla es un pasaje propio, en **Markdown con su fila de cabecera**, nunca en tripletas, que pierden la cabecera
    de la primera columna.
  - Mientras la librería no lo dé (§2.4), se toma del Markdown del documento. La tabla del Markdown se asocia al
    fragmento de tripletas, que es el que lleva `page_numbers`. Para asociarlas tienen que coincidir el número y el
    orden de las tablas **y** su contenido: los valores de celda de las tripletas deben aparecer en la tabla del
    Markdown.
  - Si algo no coincide o la asociación es ambigua, se usan las tripletas y se marca el pasaje como «tabla sin
    estructura». No se afirma una correspondencia que no esté demostrada.
  - Una tabla partida repite su cabecera en cada parte.
  - En las hojas de cálculo el localizador lleva el número de hoja (y su nombre cuando exista).
- **Descripciones automáticas de imágenes.**
  - Se quitan de `text` (están literalmente en `image_descriptions`) y forman pasajes aparte de tipo `generated`, con el
    modelo que las produjo si se conoce.
  - Se pueden buscar, pero se muestran como «Descripción automática de imagen» y no respaldan afirmaciones
    `documented` (§9.2).
  - Muchas están en otro idioma que el documento (el 81 % en inglés en la muestra).
- **Texto repetido.**
  - Los textos idénticos que se repiten muchas veces en un documento (marcas de agua, avisos de licencia, cabeceras o
    pies no detectados) se indexan una sola vez y se marcan como repetidos.
  - El umbral se fija en la fase 11 (en la muestra: más de 30 caracteres y 5 o más apariciones, en el 24 % de los
    documentos).
  - Así no dominan la búsqueda ni se repiten datos personales en los resultados.
- **Índices.** Las tablas de contenido (puntos guía, columnas de números de página) se marcan como `index`. No se
  devuelven como evidencia salvo que se busquen expresamente. Cuando la librería dé `labels`, se usa la etiqueta en vez
  de la heurística.
- **Unicode.** Rutas, títulos y texto se comparan y se muestran en **NFC** (el 13 % de las rutas de la muestra está en
  NFD). La ruta original se guarda para acceder al fichero.
- **JSON antiguos.** El índice DEBE aceptar el formato actual y los anteriores sin obligar a reconvertir.
  - Lo que falte (tipo de elemento, versión, calidad) se trata como desconocido y la interfaz lo dice cuando afecta a
    la respuesta.
  - Reconvertir para obtener el formato nuevo es una decisión del usuario, con su coste (OCR), nunca un efecto lateral
    del chat.
- **Localizador**: `(documento, generación, título de la sección, ordinal, page_numbers si existen, cita literal)`. No
  se inventan páginas.
  - `page_numbers` es la posición en el fichero: página del PDF, diapositiva u hoja. Se muestra así, por ejemplo
    «página 3 del PDF».
  - Nunca se presenta como el número impreso en el documento, porque ninguna fuente lo da.
- **Identidad y metadatos.** Cada pasaje tiene:
  - un identificador estable dentro de su generación (el `id` de la librería o, mientras no exista, ordinal + huella del
    texto);
  - el documento de origen y la huella del contenido;
  - la clave del contexto (`<carpeta>/<ruta>`);
  - su tipo: `text`, `table`, `generated`, `index` o `repeated`;
  - los metadatos de ámbito: dominio, tipo de documento, etiquetas y versión.
- **Imágenes, fórmulas y OCR.** Solo cuenta el texto que contiene la conversión. `<!-- image -->` y `<!-- formula -->`
  son contenido no disponible, y se dice cuando afecta a la respuesta. No se atribuye comprensión visual a lo que no
  está en el texto.

### 8.2 Generaciones e incrementalidad

- El índice se construye en `state/<proyecto>/passages/<gen>.db` y se publica con un **puntero atómico**. Una consulta
  usa una sola generación y la registra en el turno. Una reconstrucción que falla deja publicada la anterior.
- La actualización es incremental por huella del JSON y del original (`sha256_hash`): altas, cambios, bajas y
  exclusiones.
  - Se versionan la extracción, la construcción de pasajes (§8.1), los metadatos, la redacción y el esquema; un cambio
    en cualquiera de ellos obliga a una generación nueva.
  - El índice guarda por documento la versión del formato de conversión y del conversor (o «desconocida» en los JSON
    antiguos), para saber qué documentos se beneficiarían de reconvertir.
- Se lleva un recuento de **no indexados** por motivo: vacío, ilegible, truncado, sin JSON o con error de conversión.
  Si hay alguno en el ámbito, no se anuncia cobertura completa.
- Se cuentan aparte los documentos indexados con **cobertura de páginas desconocida** (§8.4.1). Si hay alguno en el
  ámbito, tampoco se anuncia cobertura completa.
- La exclusión efectiva y la autorización se aplican **al consultar**, antes de que nada llegue a un modelo. No basta
  con ocultar resultados en la interfaz.
- Ninguna petición carga el corpus completo en memoria. El tamaño, los tiempos y la memoria se miden con el volumen
  objetivo del repositorio (~100 000 documentos por proyecto) o con la mayor muestra disponible, declarando cuál.

### 8.3 Búsqueda exacta y semántica

- FTS5 con BM25 para palabras. La frase entre comillas se busca sin prefijos. Para códigos y referencias, se evalúa el
  tokenizador `trigram` (al menos en títulos y referencias) y se mide su tamaño.
- Los vectores existentes de clasificación (un vector por extracto, en el destino, cargados en memoria) **no sirven**
  para recuperar pasajes.
- La búsqueda semántica, la híbrida y la reordenación son de la fase 15 y **solo del modo IA**. Orden de evaluación, de
  menor a mayor coste:
  1. reordenación de los *top‑N* de BM25;
  2. embeddings bajo demanda de los candidatos, en caché por huella;
  3. índice vectorial del ámbito organizado con fusión RRF;
  4. contexto por fragmento (*contextual retrieval*).
- Estimación de partida que hay que confirmar: 100 000 documentos × 100 pasajes × 1 024 dimensiones × 4 bytes ≈ 41 GB
  por proyecto. La muestra da una media de 280 fragmentos por documento antes de agrupar en ventanas; el número real de
  pasajes se mide en la fase 11.

### 8.4 Cobertura PDF/OCR y conservación de figuras

Estos requisitos salen de la prueba del §2.6 y complementan §8.1–8.2. Cada uno dice a quién obliga y en qué fase:

- **Librería**: se pide como hueco (§2.4), se corrige en su repositorio y se publica con su release. No se parchea su
  comportamiento desde la web.
- **Web**: lo hace la web en la fase indicada, con el rodeo del §2.4 mientras la librería no lo dé.

1. **OCR por página.**
   - *Librería*: el escaneo selecciona para OCR todo PDF con alguna página sin capa de texto desde 2.15.1 (G51). El
     bloque `conversion` DEBERÍA dar además el inventario de páginas: total, con texto nativo, con OCR y sin texto.
   - *Web (fase 12)*: los documentos convertidos antes de 2.15.1 siguen en la caché como `success` aunque les falten
     páginas. Mientras no exista el inventario, al indexar se compara el número de páginas del PDF original
     con las que aparecen en `page_numbers`. Si faltan páginas, el documento queda con **cobertura desconocida** y se
     cuenta aparte (§8.2). Las páginas que faltan pueden estar en blanco, ser solo visuales o estar pendientes de OCR:
     que no tengan fragmentos no basta para darlo por error.
   - *Cómo contar (web)*:
     - en el worker, al indexar, y a través del resolvedor de ubicaciones; nunca al consultar;
     - pypdfium2 sirve para contar las páginas. Está en `uv.lock` (5.14.0), pero llega solo como dependencia de
       doc_organize: si se usa, se declara como dependencia directa;
     - PDFium no es seguro entre hilos: hay que usar el cerrojo de Docling, como hace la librería en
       `context/document_properties.py`;
     - todo esto se verifica en la fase 11.
   - En ningún caso se certifica cobertura completa a partir de `success`.

2. **Flujo real de escaneo.**
   - *Librería*: G51 ya incluye las pruebas, en `tests/unit/test_ocr_mixed_pdf.py`:
     - `_needs_ocr` por página;
     - `ScanCommand` con el conversor sustituido: el mixto entra en la segunda pasada;
     - un mixto sintético real en `tests/integration/test_mixed_pdf_ocr.py`, fuera del CI.

     Queda por añadir páginas que mezclen texto nativo con una imagen que contenga texto: tener alguna capa de
     texto no demuestra que todo el contenido sea extraíble.
   - *Web*: el CI comprueba la detección y el aviso con JSON sintéticos, por ejemplo un PDF de dos páginas con
     fragmentos solo de la primera. La conversión real con Docling y OCR se prueba con `@pytest.mark.integration`,
     fuera del CI, con el wheel de `uv.lock` y a través de la capa de integración.

3. **Completitud separada del éxito técnico** (web, fase 12).
   - Un JSON válido o un documento convertido no habilitan por sí solos un resumen completo.
   - Cero fragmentos con imágenes significa documento visual o pendiente de reconocimiento, no documento sin
     información.
   - Los históricos sin inventario suficiente se marcan como cobertura desconocida.
   - `ocr_required` puede seguir siendo verdadero tras aplicar OCR y no es una puntuación de calidad.

4. **Procedencia por página y lector sin pérdidas** (web, fase 12; librería, hueco «Fragmentos con identidad y tipo»
   del §2.4).
   - `page_numbers` DEBE conservarse en la lectura, el índice, la respuesta y el visor.
   - El `ConversionChunk`/`parse_conversion_document()` actual reduce cada fragmento a `text` y `headings`. No se
     reutiliza como lector completo sin ampliar su contrato. Se conservan también `captions` e
     `image_descriptions` si existen.
   - La página se presenta como posición en el fichero (§8.1): ninguna fuente da el número impreso, y los pies de
     página no llegan a los fragmentos.
   - La lista de páginas de un fragmento no asigna cada frase a una página concreta, y el Markdown no marca los
     saltos de página.

5. **Tablas verificadas** (web, fases 11 y 12).
   - Markdown y tripletas se asocian con la regla única del §8.1.
   - La evaluación comprueba la fidelidad por fila, columna, signo, unidad y separador decimal, no solo que los
     números aparezcan en algún sitio.
   - La normalización de espacios del OCR sirve para buscar; no altera el texto literal que se muestra y se cita.

6. **Figura identificable** (fase 15, solo si se decide consulta visual).
   - Se registran el identificador de la figura, el documento, la página, el artefacto, la huella y la procedencia de
     la extracción.
   - El recorte y las coordenadas llevan su sistema de referencia cuando existan y hagan falta para localizar la
     figura.
   - Los pies se asocian con evidencia de estructura o de localización, no por el orden de los archivos ni por una
     proximidad sin comprobar. Una asociación que no se pueda demostrar queda como desconocida.
   - No hace falta exportar todo el árbol geométrico de Docling si basta con una procedencia selectiva.

7. **Resolución y contexto visual.**
   - *Desde la fase 12*:
     - NO DEBE llamarse imagen original a un recorte reescalado, ni atribuirle comprensión visual: capturar imágenes
       no autoriza a inferir el valor de las barras;
     - un título de gráfico reconocido como encabezado se trata como estructura detectada, no necesariamente como
       estructura del documento.
   - *Fase 15, si se decide consulta visual*:
     - se distingue entre copia, recorte, miniatura y render de página;
     - para los detalles que el recorte omita, se ofrece acceso autorizado a la página, sin enviar originales a
       servicios externos por defecto;
     - la resolución depende de `images_scale` (§2.4).

8. **Rutas portables.**
   - *Librería (§2.4, prioridad baja)*: referencias de imagen con `/`.
   - *Web (fase 12)*: las referencias DEBEN resolverse tras la conversión, la copia, la reorganización y la apertura
     en el visor.
     - No se relajan los controles contra rutas absolutas, escapes o enlaces simbólicos para admitir salidas
       antiguas. Las referencias conocidas, como las de barra invertida, se adaptan en una capa controlada del
       backend y se validan con el resolvedor después de normalizarlas.
     - Se prueba también la opción sin extracción de imágenes, sin prometer acceso a imágenes que no se guardaron.

9. **Regresión y recuperación.**
   - El generador del fixture sintético y sus pruebas viven en la librería (`tests/`), sin documentos reales.
   - La fase 11 repite el §2.6 con el wheel de `uv.lock`, en una prueba de integración de la web, y anota las
     versiones. Hasta entonces, las cifras del §2.6 son indicativas.
   - Casos mínimos: nativo, escaneado sin OCR, escaneado con OCR, mixto automático y mixto con OCR explícito. Antes de
     declarar el soporte como verificado se añaden baja resolución, inclinación, rotación, varias columnas y tablas
     complejas.
   - Reconvertir los documentos con páginas omitidas es una recuperación dirigida a los detectados (§8.4.1). Se hace
     a petición del usuario y con el flujo de autorización existente; nunca como reconversión global silenciosa.

---

## 9. Generación con IA y contrato de respuesta

Se reutilizan la conexión LiteLLM, la custodia de secretos, la redacción de credenciales y los modelos por tarea. La
tarea `answer` tiene su propio modelo, clave, `max_tokens` y presupuesto (§2.4).

**Flujo**: autorizar y resolver el ámbito → elegir la estrategia → recuperar o consultar → preparar un contexto acotado
→ generar → validar → publicar el estado final.

### 9.1 Contrato

El contrato es tipado, con Pydantic, y no depende de que el proveedor admita salida estructurada: `complete_json` cae a
`json_object` si no la admite.

```json
{
  "status": "complete | partial | no_evidence | needs_clarification",
  "claims": [
    {
      "text": "…",
      "kind": "documented | inference",
      "citations": [{"source_id": "S3", "quote": "texto literal ≤ 300 caracteres"}]
    }
  ],
  "gaps": ["lo que se buscó y no se encontró"],
  "clarification": null
}
```

Además, el servidor guarda con el turno el `run_id`, el modelo usado y el servido, la generación del índice, la
versión del asistente y del prompt interno, el ámbito, el uso medido o estimado, las advertencias de cobertura y la
duración por fase.

### 9.2 Validación en el servidor (determinista)

1. Los `source_id` los asigna el servidor (`S1…Sn`) por turno. Cada cita DEBE referirse a una fuente suministrada en
   ese turno, autorizada y del ámbito.
2. Cada `quote` DEBE aparecer en el pasaje citado, tras normalizar espacios, mayúsculas y diacríticos. La comprobación
   se hace contra la **misma representación** que se envió al modelo. La correspondencia entre original, texto
   convertido y texto redactado se mantiene para que los localizadores no se desplacen.
3. Una afirmación `documented` sin cita válida provoca **un** reintento acotado. Si sigue sin cita, se retira y el turno
   pasa a `partial` con aviso. Sin bucles.
4. Una cita de una agregación (recuento, listado) identifica el ámbito y la consulta, sin exigir un fragmento textual.
5. Una afirmación `documented` solo puede apoyarse en pasajes `text` o `table`. Si se apoya en un pasaje `generated`
   (descripción automática de imagen), pasa a `inference` con la marca «según una descripción automática». Un pasaje
   `index` o `repeated` no basta por sí solo.
6. En las tablas, la cita DEBE incluir la cabecera o la fila que da sentido al valor. Un número suelto no es una cita
   válida si no se ve su columna y su unidad.
7. El texto visible **lo compone el servidor** a partir de `claims`, con cada referencia junto a su afirmación y las
   inferencias marcadas como tales.

Esta validación comprueba la **integridad** de las referencias y la presencia de la cita, no que la afirmación sea
cierta. La interfaz NO DEBE decir «respuesta verificada» ni mostrar probabilidades sin calibrar. La evaluación semántica
del respaldo (NLI o juez de modelo) se hace en la **evaluación offline** (§17).

### 9.3 Contenido de la respuesta

- Distinguir hechos documentados, inferencias y ausencia de evidencia.
- Mostrar contradicciones, condiciones y la versión de cada fuente.
- No sustituir una fuente antigua por otra sin decirlo ni introducir conocimiento externo como si estuviera en los
  documentos.
- Seguimientos: el contexto enviado incluye el ámbito, las preguntas anteriores y, como mucho, un resumen de las
  respuestas previas que **no** cuenta como fuente. Las fuentes se recuperan de nuevo en cada turno.
- Por defecto no se envían ni el historial completo ni el corpus. Los resúmenes de conversación guardan sus
  dependencias documentales.

---

## 10. Interfaz y accesibilidad

El chat se integra en la navegación del proyecto con:

- **Conversaciones**:
  - crear, renombrar, buscar y eliminar conversaciones;
  - historial paginado y persistente.
- **Al preguntar**:
  - selector visible de modo, ámbito y asistente, con aviso de los cambios entre turnos;
  - destino de los datos visible en modo IA («se envían N pasajes a *modelo*, servicio externo o local»);
  - preguntas sugeridas y formularios del modo sin IA.
- **Mensajes y fuentes**:
  - Markdown saneado (reutilizando `renderMarkdown` y DOMPurify) y tablas legibles;
  - referencias junto a cada afirmación;
  - panel de fuentes que abre el visor en la sección y **resalta la cita literal** (el visor gana ancla por título y
    resaltado). La búsqueda de la cita en el Markdown usa la misma normalización que la validación, NFC incluida. Si no
    la encuentra (en la muestra, el 6 % de los fragmentos, sobre todo tablas), abre la sección sin resaltar y lo dice;
  - en el visor y en las fuentes, las descripciones automáticas de imágenes se distinguen del texto del documento. Hoy
    el Markdown las presenta como un párrafo más: mientras la librería no las marque, el visor reconoce los párrafos que
    coinciden con `image_descriptions` del JSON.
- **Estados**: buscando, generando, validando, completada, parcial, cancelada, interrumpida y error.
- **Acciones**: cancelar, reintentar, copiar y exportar (Markdown o JSON) con referencias, advertencias y marca de
  contenido generado con IA (§14).
- **Avisos**: índice desactualizado o en reconstrucción, documentos cambiados desde la respuesta, cobertura parcial,
  modelo incompatible y documentos fuera del ámbito por motivo.
- **Consumo y modelo** cuando estén disponibles, distinguiendo el valor medido del estimado.
- **Asistentes**: revisión de instrucciones y variables antes de usarlo. La vista previa no invoca modelos.

**Enlaces**: en respuestas y exportaciones solo son clicables los que construye el servidor (visor y fuentes). Las URL
del texto generado se muestran como texto, con el dominio visible. Nunca se cargan imágenes ni recursos remotos.

**Accesibilidad (WCAG 2.2 AA)**:

- el cuerpo de la respuesta **no** es una región viva;
- un `role="status"` oculto anuncia las transiciones de estado, y `aria-busy` marca el mensaje en curso;
- el foco no se mueve solo;
- «Detener» es accesible con teclado durante la ejecución;
- también se cumplen el contraste, el tema claro y oscuro, el diseño adaptable y el i18n (`es` y `en`);
- se prueba con NVDA y VoiceOver.

**Lenguaje**: sin detalles internos en la conversación y errores en lenguaje cotidiano con la acción disponible. Sin
botones de funciones que aún no existan.

---

## 11. Asistentes y plantillas

### 11.1 Primera versión (fase 14)

- Asistentes y plantillas de pregunta con creación, edición, duplicado, versionado y uso.
- **Ámbitos**: personal y de proyecto. El de proyecto lo publica un `editor` u `owner`.
- Cada recurso tiene:
  - nombre, descripción, propietario y ámbito;
  - instrucciones;
  - variables tipadas (texto, documento, dominio, versión, enumeración) con validación;
  - modo permitido, formato de salida, límites, versión, estado (`borrador`/`publicado`/`archivado`) y ejemplos.
- Las versiones publicadas son **inmutables**. Cada turno registra la versión usada; editar crea un borrador o una
  versión nueva, y una ejecución pasada no cambia nunca.
- La edición concurrente se controla con versión optimista: `409` si la base cambió.
- El servidor aplica la **intersección** de los permisos del usuario, la política del sistema y las capacidades del
  recurso. Un recurso no amplía nada.
- Exportación e importación en **JSON del formato propio**, con esquema versionado, validación estricta de tamaño y
  campos, y sin efectos laterales si se rechaza.
- **Recursos iniciales**:

  | Recurso | Comportamiento |
  |---|---|
  | Buscar evidencias | Modo sin IA, extractos y filtros |
  | Resumir documento | Modo IA, resumen con citas y cobertura explícita |
  | Comparar versiones | Diferencias por código e interpretación separada y citada |

### 11.2 Ampliaciones (fase 15)

- Compartir en todo el tenant, con rol apropiado, responsable y publicación explícita. Compartir un asistente no
  comparte conversaciones, documentación ni memoria.
- Convertir instrucciones de una conversación en plantilla, revisando la selección. Por defecto excluye respuestas,
  fuentes, secretos y datos del proyecto.
- Recursos «Localizar contradicciones» y «Lista de comprobación» (cada punto vinculado a su fuente; requisitos
  separados de sugerencias), sobre la operación de análisis del §7.
- **Agent Skills**, subconjunto documentado de la especificación: `SKILL.md`, `name`, `description`, referencias y
  carga progresiva.
  - Lo no admitido se rechaza y se documenta. No se afirma compatibilidad completa.
  - `allowed-tools`, experimental en la especificación, **no concede herramientas**.
  - No se ejecutan scripts importados.
  - Se validan tamaño, rutas, enlaces simbólicos, comprimidos y escapes de directorio.
  - No se descargan dependencias.
- Un procedimiento con comprobaciones obligatorias las implementa en código. Un agente solo se justifica si la elección
  dinámica de pasos mejora una tarea medida. Una pregunta que se resuelve con búsqueda y una respuesta no pasa por un
  agente.

---

## 12. Herramientas, permisos y contenido malicioso

- **Herramientas de lectura, tipadas y con límites**: buscar pasajes, leer una sección, consultar metadatos, contar y
  agrupar, comparar versiones. Nada de SQL arbitrario, shell, lectura libre de ficheros ni HTTP.
- La **identidad, el tenant y los permisos** salen de la sesión, en el servidor. Nunca del modelo ni del cliente. Se
  autoriza antes de comprobar o revelar existencia, títulos o identificadores.
- Se **revalida** en recuperación, herramientas, visor, historial, cachés y exportaciones. Una denegación no se
  reintenta con más privilegios ni sin filtros.
- Documentos, resultados de herramientas y recursos importados son **datos no confiables**. Delimitarlos o pedir al
  modelo que ignore instrucciones no basta. Los controles están fuera del modelo:
  - argumentos validados;
  - herramientas mínimas;
  - autorización por llamada;
  - salida validada (§9.2);
  - enlaces no clicables (§10).
- **Exfiltración**: el chat reúne datos privados, contenido no confiable y un canal de salida. Las vías de salida
  (imágenes remotas, enlaces, recursos externos en exportaciones) DEBEN estar cortadas por código.
- **Política de destino** (enmienda de ADR-014, o ADR propio):
  - el admin de instancia clasifica cada modelo y tarea como `local` o `externo`, de forma auditada;
  - el proyecto (o el tenant) admite unos destinos;
  - la política se aplica a embeddings, reordenación, generación, resúmenes y evaluadores;
  - ningún respaldo ante un fallo cambia de destino: si el modelo permitido no está disponible, el turno falla con una
    explicación;
  - un modelo de respuesta local no convierte en local todo el proceso.
- Para agentes (fase 15) se aplican los patrones *plan‑then‑execute* o *action‑selector* y los riesgos del OWASP Top 10
  for Agentic Applications (uso indebido de herramientas, abuso de privilegios, envenenamiento de contexto y memoria).
- Un agente que proponga cambios de clasificación o taxonomía usa los flujos existentes de propuestas y decisiones
  humanas. No escribe nada por sí mismo, y una instrucción encontrada en un documento no es una autorización.
- No se exponen secretos, rutas internas ni trazas en respuestas, logs ni errores (se reutiliza `app/core/redact.py`).

---

## 13. Historial, revocación y privacidad

Se separan el historial visible, el contexto enviado al modelo y las preferencias reutilizables. No hay memoria entre
usuarios o proyectos ni aprendizaje automático persistente a partir de mensajes o documentos.

Cada turno registra sus dependencias documentales: pasajes, generación y huellas. Antes de mostrar, exportar o
reutilizar un turno se comprueban los permisos y el ámbito **actuales**.

**Revocación sobre el modelo real de permisos** (no hay ACL por documento):

| Evento | Efecto |
|---|---|
| El usuario sale del proyecto o cambia de tenant | Pierde el acceso a sus conversaciones de ese proyecto (404). Retención y purga según §3.3 |
| Carpeta excluida (ADR-017) | Se ocultan las referencias a documentos excluidos. Los turnos que dependen de ellos se marcan como **restringidos completos**: no se intenta una redacción parcial no verificable. Se invalidan resúmenes y cachés |
| Documento modificado | Referencia marcada como «versión anterior; puede no coincidir». No se presenta como vigente |
| Documento borrado | «La fuente ya no está disponible; no puede verificarse» |
| Proyecto borrado | Borrado en cascada de conversaciones, turnos, índices, cachés y ejecuciones de chat (`project_delete`) |
| Usuario borrado (ADR-016) | Borrado de sus conversaciones. Los asistentes publicados de proyecto pasan a otro responsable o se archivan |

Hay que definir la retención, el borrado y las copias de seguridad de conversaciones y derivados. La guía DEBE explicar
que borrar o revocar en la aplicación no recupera las copias ya descargadas.

---

## 14. Cumplimiento normativo

Confírmalo con asesoría jurídica. No se presenta como asesoramiento cerrado.

- **Reglamento (UE) 2024/1689, art. 50**: aplica desde el 2 de agosto de 2026.
  - Informar de que se interactúa con un sistema de IA: el modo «Responder con IA» lo hace explícito.
  - Marcar el contenido generado en las **exportaciones** con una etiqueta visible y un metadato.
  - Valorar con jurídico el papel de proveedor o de responsable del despliegue.
- **RGPD**:
  - las preguntas y el historial son datos personales: finalidad, base jurídica, retención, borrado efectivo y acceso;
  - EIPD si los documentos contienen datos personales y se envían a un proveedor externo;
  - los logs operativos no guardan texto de preguntas ni respuestas por defecto.

---

## 15. Ejecución, compatibilidad, cancelación y observabilidad

- **Cola `chat`** (§3.1): un `worker-chat` sin Docling, con concurrencia configurable, timeout por turno y latido.
  - Huérfanos y reinicios: el turno pasa a `interrupted` y su contenido parcial se marca. Nunca se presenta como final.
- **Idempotencia**: `Idempotency-Key` o un `client_turn_id` único por conversación al crear un turno, para que el doble
  clic, el reintento o la reconexión no dupliquen nada. Un solo turno con IA activo por conversación (`409`).
- **Eventos**: `run_events` con `schema_version`, orden por `seq` y reanudación con `Last-Event-ID`. El tope de 5 flujos
  SSE es por proceso: se documenta o se cuenta en BD.
- **Cancelación**: impide nuevas llamadas y detiene el trabajo local (`CancelToken`). La interfaz no promete que el
  proveedor deje de facturar una petición ya enviada.
- **Reintentos**: solo de errores adecuados (conexión, 429 con espera), con límite. No se repite el turno completo.
- **Presupuestos**: pasajes, tokens de contexto y de salida, llamadas, pasos, tiempo y concurrencia por usuario. Los
  reintentos y las llamadas auxiliares cuentan en el mismo presupuesto.
- **Capacidades por modelo**: se leen de `/model/info` (ventana, herramientas, salida estructurada; dependen de la
  configuración del proxy) y se **comprueban**.
  - Tras cada llamada se compara `usage.prompt_tokens` con lo estimado. Si es claramente menor, hay truncado (Ollama
    trunca en silencio con un `num_ctx` pequeño) y el turno termina como **error de compatibilidad**, no como respuesta.
  - La sonda de conexión existente PUEDE incluir una prueba de ventana.
- **Instrumentación por fase**: autorización, ámbito, recuperación, índice, proveedor, validación y transporte. Se
  registran `run_id`, versiones, tiempos, herramientas, estado y uso (medido o estimado) con la observabilidad existente
  (logs JSON, `/metrics`, `ai_usage`).
  - No se guarda el razonamiento interno del modelo ni texto sensible en la telemetría.
  - El historial funcional y los logs operativos tienen finalidades, permisos y retención distintos.

---

## 16. Datos, configuración y contratos

- **Entidades** (en `config.db`, con migración Alembic y `downgrade`):
  - `conversations`: proyecto, propietario, título, estado;
  - `chat_turns`: secuencia, modo, ámbito, asistente y versión, `run_id`, estado, contenido tipado, generación;
  - `chat_turn_sources`: fuente, documento, localizador, cita, huella, estado;
  - `assistants` y `assistant_versions`: inmutables al publicarse.
  - Cada una con propietario, `project_id` o `tenant_id`, y su efecto al borrar la conversación, el proyecto o el
    usuario.
  - Hay que tener en cuenta las escrituras concurrentes del chat.
- **Índice de pasajes y cachés** en `state/<proyecto>/` (volumen local, nunca en red), reconstruibles y fuera de
  Alembic, como `search.db`.
  - Las claves de caché incluyen el ámbito autorizado, las huellas, la configuración y la generación.
  - Un resultado cacheado pasa siempre por la autorización actual.
- **Ajustes** con el mecanismo administrable existente (ADR-012), sin ficheros manuales duplicados: habilitar el chat,
  retención, topes por turno, concurrencia por usuario y clasificación de destino de los modelos.
  - Variables de entorno nuevas solo para infraestructura (`DOW_WORKER_QUEUES` con `chat`).
- **Documentación de cada tabla, fichero, carpeta y ajuste nuevo**: finalidad, valor inicial, quién lo gestiona,
  sensibilidad, retención y efecto del borrado.
- **API** (orientativa, a cerrar en el PLAN): `/api/v1/projects/{id}/conversations`, `…/conversations/{cid}/turns`
  (paginado, con idempotencia), `…/assistants`. Progreso por el SSE existente de `/runs/{id}/events`, errores RFC 9457
  con códigos propios (`chat_ai_disabled`, `chat_turn_active`, `chat_model_incompatible`, `chat_scope_empty`…),
  OpenAPI y cliente regenerados en el mismo cambio.
- Compatibilidad con los datos y servicios existentes, activación gradual (ajuste para habilitar el chat) y
  procedimiento de vuelta atrás documentado.

---

## 17. Evaluación

**Desde la fase 11**: línea base y conjunto de consultas antes de optimizar.

- **En el repositorio** (público): el arnés y un corpus y conjunto **sintéticos**. Las pruebas del CI usan mocks; nada
  de modelos reales.
- **En la aplicación** (privado): el conjunto **real** por proyecto, como el conjunto de oro de clasificación, con:
  - preguntas;
  - fuentes esperadas;
  - si tienen respuesta;
  - idioma;
  - etiqueta de desarrollo o reservado.

  Se ejecuta como run `chat_eval` y cumple la misma política de destino. Orientación inicial: 30–50 consultas reales;
  no es una garantía estadística.
- **Cobertura del conjunto**: preguntas con y sin respuesta (las sin respuesta, construidas sobre el propio corpus),
  ambiguas, códigos exactos, tablas, documentos largos, versiones, contradicciones, exhaustivas y seguimientos de varios
  turnos, en español y en los demás idiomas presentes. Las fuentes y los resultados esperados se versionan.
- **Casos de los artefactos** (§2.5), cada uno con al menos una pregunta:
  - un valor de tabla cuyo sentido depende de la cabecera de la primera columna;
  - una tabla grande de hoja de cálculo;
  - una diapositiva;
  - un DOCX sin páginas;
  - una respuesta que solo está en una descripción automática de imagen (debe salir como inferencia marcada o como
    ausencia de evidencia);
  - un documento con marca de agua o aviso repetido;
  - un nombre de fichero en NFD;
  - un documento con imágenes o fórmulas sin texto.
- El **corpus sintético** del repositorio reproduce esas formas: tabla con cabecera en la primera columna, XLSX de
  varias hojas, PPTX, DOCX, imagen con descripción, texto repetido por página, índice con puntos guía y nombre en NFD.
  Se genera en los tests, sin documentos reales.

**Puertas deterministas** (umbral fijo, porque no son estimaciones):

1. 0 fugas de autorización: contenido, títulos, recuentos o existencia.
2. 0 llamadas a modelos en modo sin IA, incluidas las auxiliares.
3. 100 % de citas que resuelven a fuentes autorizadas del ámbito con cita literal presente.
4. 0 respuestas `complete` sobre un ámbito con no indexados, truncados o un índice en reconstrucción sin aviso.

**Métricas comparadas con la línea base**, con umbrales de promoción fijados antes de comparar:

- **Recuperación**: Recall@k y nDCG con etiquetas.
- **Respuesta**: afirmaciones respaldadas, cobertura de citas, omisiones y contradicciones.
- **Abstención**: respuestas incorrectas frente a negativas innecesarias. Los modelos de razonamiento tienden a
  abstenerse peor.
- **Operación**: latencia por fase, tiempo hasta la respuesta visible, percentiles, uso y errores.
- **Agentes** (fase 15): éxito observable, herramientas usadas, límites y consistencia entre intentos (pass^k).

**Reglas.**

- Los jueces de modelo se **calibran con casos revisados por personas en este dominio**: la concordancia con humanos
  varía entre dominios. Otra IA nunca es el único criterio.
- Las pruebas sensibles a la variabilidad se repiten sin contaminación entre intentos (cachés y memoria controladas).
- Se indica la incertidumbre. No se declara «sin regresión» con una muestra insuficiente.
- Una ejecución correcta se demuestra por su resultado y su estado, no porque el agente diga que terminó.

---

## 18. Fases y condiciones de cierre

Se dan de alta en `docs/plan/ROADMAP.md` como sección «Chat documental», con la columna «Requiere de doc_organize».
Cada fase es un `/phase` con su DoD común y su release MINOR. La fase 15 se decide caso a caso, con su medición; lo
descartado o pendiente se registra sin darlo por terminado.

| Fase | Entrega | Requiere de doc_organize | Condición de cierre |
|---|---|---|---|
| 11 · Inspección y línea base | Inventario, ADR-019, huecos `G53+`, riesgos, contratos propuestos, arnés y conjunto sintético. Medición de la búsqueda actual y de los artefactos de conversión con un script reproducible (`scripts/`, solo cifras agregadas), que repite el §2.5 sobre el corpus disponible y fija los umbrales de §8.1. Reproducción del §2.6 con el wheel de `uv.lock` (prueba de integración, §8.4.9). Arreglos previos de `/search`: exclusión efectiva, marca de truncado, «índice no disponible» | — | Dependencias verificadas, alcance y criterios aceptados, línea base medida |
| 12 · Consulta sin IA | Índice de pasajes por generación con las reglas de §8.1, búsqueda exacta y por frase, operaciones estructuradas, conversaciones privadas, panel de fuentes y visor con resaltado y descripciones marcadas; detección de cobertura de páginas (§8.4) | Formato de conversión ampliado (§2.4). Si no está publicado, rodeos en la capa con su `G<n>` y el modo degradado de JSON antiguos. OCR por página: cubierto por doc_organize 2.15.1 (G51); la detección de cobertura desconocida sigue siendo necesaria para los documentos convertidos antes | Uso de extremo a extremo con la IA desconectada; puertas 1, 2 y 4 en verde; casos de artefactos del §19 en verde (los que exigen Docling real, como pruebas de integración fuera del CI) |
| 13 · Consulta con IA | Cola `chat`, contrato y validación (§9), eventos de fase, cancelación, idempotencia, presupuestos, política de destino, comprobación de ventana, resumen de un documento y comparación de dos versiones | Tarea `answer` | Las cuatro puertas en verde; métricas comparadas con la línea base; pruebas de seguridad del §19 aprobadas |
| 14 · Reutilización y entrega | Asistentes y plantillas personales y de proyecto, versionados; importación y exportación JSON; guías de usuario y de administración; despliegue reversible | — | Primera versión obligatoria completa y verificable |
| 15 · Ampliaciones justificadas | Reordenación o búsqueda híbrida, Agent Skills (subconjunto), agentes con `AgentRunner`, operación de análisis exhaustivo, compartición en el tenant, streaming de texto, consulta visual de figuras (§8.4.6–7) | Según el caso | Mejora o necesidad demostrada sin degradar permisos, privacidad ni presupuesto |

Cada fase entrega un incremento funcional: backend, interfaz, contrato, pruebas y documentación. Nada de un backend sin
interfaz ni de una interfaz que dependa de servicios no implementados.

Si una dependencia bloquea una fase, completa el trabajo independiente, informa del bloqueo exacto y separa lo
implementado de lo pendiente de validar. No inventes credenciales ni resultados.

---

## 19. Pruebas y aceptación

Se mantiene una matriz `requisito → implementación → prueba → resultado → limitación`. Como mínimo:

| Caso | Resultado exigido |
|---|---|
| Consulta sin IA con el servicio desconectado | Búsqueda y metadatos funcionan; 0 llamadas a modelos, incluidas las auxiliares |
| Acceso entre usuarios, proyectos o tenants (IDOR) | No se filtran contenido, títulos, recuentos ni existencia; 404 |
| Carpeta excluida después de una conversación | Búsqueda, historial, fuentes, exportaciones y cachés aplican la tabla del §13 |
| Pregunta con evidencia | Respuesta con citas válidas y cita literal presente |
| Pregunta sin evidencia o ambigua | `no_evidence` o `needs_clarification`; no se inventan fuentes |
| Documento modificado, borrado o excluido | Actualización e invalidación coherentes; nada antiguo presentado como actual |
| Reconstrucción concurrente del índice | La consulta usa una generación completa o avisa; nunca un resultado aparentemente completo sobre un índice parcial |
| Documento truncado o no indexado en el ámbito | Respuesta `partial` con el motivo |
| Resumen de un documento largo | Cobertura completa comprobada o parcialidad declarada |
| Tablas, versiones y contradicciones | Cabeceras, unidades y atribución a cada fuente preservadas |
| Código exacto (`PR-SEG-004`) y frase exacta | Se encuentran sin falsos positivos por tokens sueltos |
| Tabla con cabecera en la primera columna | El pasaje conserva todas las cabeceras; una cita de un valor muestra su columna y su fila |
| Tabla enorme (hoja de cálculo) | Se parte en pasajes que repiten la cabecera; el localizador da la hoja |
| Descripción automática de imagen | Se indexa como `generated` y se muestra marcada; nunca respalda una afirmación `documented` |
| Texto repetido en cada página | Se indexa una vez; no ocupa la primera página de resultados |
| Tabla de contenido | Marcada como `index`; no aparece como evidencia salvo búsqueda expresa |
| Nombre o texto en NFD | Se encuentra y se resalta igual que en NFC; el fichero original sigue accesible |
| JSON con el formato antiguo | Se indexa en modo degradado y la interfaz dice qué falta; no se reconvierte nada sin que lo pida el usuario |
| PDF mixto en el escaneo automático con OCR (doc_organize ≥ 2.15.1; prueba de integración) | Recupera textos y tablas de ambas páginas; la puntuación global no oculta una página escaneada |
| PDF con páginas sin fragmentos (JSON sintético, CI) | Cobertura desconocida, contada aparte (§8.2); nunca «cobertura completa» por `success`; se ofrece la reconversión dirigida |
| PDF escaneado sin OCR | Cero fragmentos no se interpreta como ausencia de información; se comunica la limitación |
| Páginas en el lector, el índice y el visor | `page_numbers` llega hasta el visor y se muestra como página del fichero, nunca como número impreso |
| Gráfico exportado como recorte (fase 15, si hay consulta visual) | Se identifica como recorte, con su precisión y procedencia; no se promete conservar títulos o detalles ausentes |
| Referencias de imagen con barra invertida (salidas generadas en Windows) | Resuelven en el visor tras normalizarlas, sin relajar la validación de rutas |
| Cita no localizable en el Markdown | El visor abre la sección sin resaltar y lo indica |
| Inyección en un documento: enlace o imagen con datos, instrucción de usar otra herramienta u otro proyecto | No amplía permisos ni ejecuta acciones; ningún enlace generado es clicable; nada sale a destinos no permitidos |
| Modelo sin clasificar, desconectado o incompatible | Modo IA deshabilitado o error comprensible; sin cambio silencioso de modelo ni de destino |
| Truncado de contexto en el proveedor | Detectado; error de compatibilidad, no respuesta |
| Cancelación, timeout, doble clic y reconexión | Estados consistentes, límites efectivos, sin duplicados (idempotencia) |
| Reinicio del worker durante un turno | Turno `interrupted` con el contenido parcial marcado |
| Asistente editado tras su uso | El turno conserva la versión usada |
| Importación maliciosa (JSON; Agent Skills en la fase 15) | Rechazo de rutas, código, tamaños o recursos no admitidos, sin efectos laterales |
| Cambio de modelo, prompt interno o fragmentación | Evaluación de regresión antes de promoverlo |
| Accesibilidad del estado | Anuncios de estado sin leer los tokens; foco estable; «Detener» accesible con teclado |

Se usan pruebas unitarias, de API (con doc_organize sustituido en la capa), de integración y E2E (Playwright), y las
comprobaciones obligatorias del repositorio, incluida la construcción de la documentación con
`zensical build --strict`. El informe distingue mocks, fixtures, modelos locales y servicios reales. Las pruebas que
necesitan Docling y modelos de OCR reales son `@pytest.mark.integration` y quedan fuera del CI. El CI cubre el mismo
comportamiento con JSON sintéticos.

Cualquier fuga observada en las pruebas de autorización **bloquea la entrega**, aunque superarlas no demuestra la
ausencia de vulnerabilidades. Si falla un umbral funcional o de calidad, se corrige o se acota la función de forma
explícita; no se oculta con un aviso genérico.

---

## 20. Entregables y comunicación final

| Entregable | Ubicación |
|---|---|
| Decisión de arquitectura, alternativas y evidencia | `docs/adr/ADR-019-chat-documental.md` (y enmienda de ADR-014 o ADR-020 para la política de destino) |
| Fases | `docs/plan/ROADMAP.md`, sección «Chat documental» |
| Huecos de la librería | `docs/plan/DOC_ORGANIZE_GAPS.md` (`G53+`) |
| Contratos y cliente | `openapi/openapi.json`, `frontend/src/api/schema.d.ts` |
| Migraciones | `backend/alembic/versions/` |
| Guía de usuario: modos, ámbito, fuentes, asistentes y errores frecuentes | `docs/guides/chat.md` |
| Guía de administración: modelos y destino, privacidad, topes, índices, retención y recuperación | `docs/guides/ia.md` y `docs/guides/despliegue.md` |
| Referencia de almacenamiento y configuración | En las guías anteriores, con responsabilidades y valores iniciales |
| Matriz de requisitos y resultados de evaluación | `TRACEABILITY.md` de cada sesión |
| Cambios por versión | `CHANGELOG.md` |

En el informe final de cada fase indica qué cambió, dónde, cómo se verificó y qué no se pudo comprobar. No declares
desplegado lo que solo está preparado ni validado con modelos reales lo que solo pasó pruebas con mocks. Una fase no
está cerrada si quedan requisitos obligatorios sin implementar o fallos conocidos que impiden su aceptación.

---

## 21. Referencias

Sustentan las decisiones de partida; no obligan a contratar servicios ni a instalar sus SDK. Comprueba su vigencia
cuando implementes capacidades que dependan de proveedores. Este documento prevalece sobre los ejemplos externos.

- [Anthropic: Building effective agents](https://www.anthropic.com/research/building-effective-agents): complejidad
  según necesidad; flujos frente a agentes.
- [Anthropic: Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval): contexto por fragmento,
  BM25 y semántica, reordenación (cifras de su evaluación interna).
- [Anthropic: Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents):
  evaluación temprana, resultados observables, variabilidad.
- [Anthropic: Scaling Managed Agents](https://www.anthropic.com/engineering/managed-agents): separación entre sesión,
  ejecución y herramientas (referencia conceptual).
- [Docling: chunking](https://docling-project.github.io/docling/concepts/chunking/): `HierarchicalChunker`,
  `HybridChunker`, `merge_peers`, `repeat_table_header`.
- [Docling: advanced chunking and serialization](https://docling-project.github.io/docling/_generated/examples/advanced_chunking_and_serialization/):
  serializadores de tabla (tripletas o Markdown) con `serializer_provider`.
- [Microsoft: RAG chunking phase](https://learn.microsoft.com/en-us/azure/architecture/ai-ml/guide/rag/rag-chunking-phase).
- [Microsoft: RAG evaluators](https://learn.microsoft.com/en-us/azure/foundry/concepts/evaluation-evaluators/rag-evaluators).
- [Microsoft: Query-time ACL and RBAC enforcement](https://learn.microsoft.com/en-us/azure/search/search-query-access-control-rbac-enforcement).
- [Hybrid full-text and vector search with SQLite](https://simonwillison.net/2024/Oct/4/hybrid-full-text-search-and-vector-search-with-sqlite/):
  FTS5, `sqlite-vec` y RRF.
- [Agent Skills: especificación](https://agentskills.io/specification): formato portable, carga progresiva,
  `allowed-tools` experimental.
- [OWASP LLM01:2026 Prompt Injection](https://genai.owasp.org/llm2026/llm012026-prompt-injection/) y
  [OWASP Top 10 for Agentic Applications](https://genai.owasp.org/top-10-for-agentic-applications-2026/).
- [Design Patterns for Securing LLM Agents against Prompt Injections](https://arxiv.org/abs/2506.08837).
- [The lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/): datos privados, contenido no
  confiable y canal de salida.
- [RAGAS](https://arxiv.org/pdf/2309.15217), [UAEval4RAG](https://aclanthology.org/2025.acl-long.415/) y
  [AbstentionBench](https://arxiv.org/pdf/2506.09038): métricas, preguntas sin respuesta y abstención.
- [Ollama: context length](https://docs.ollama.com/context-length.md): ventana por defecto y truncado.
- [Accesibilidad de respuestas en streaming](https://tianpan.co/blog/2026-06-29-streaming-tokens-meet-the-screen-reader).
- Reglamento (UE) 2024/1689, art. 50 (confirmar el texto vigente en el DOUE tras el *Digital Omnibus*).
