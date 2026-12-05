# Prompt para doc_organize: formato de conversión del chat (L-23…L-27)

Prompt para lanzar en el repositorio **doc_organize** (no en la web), con su `/new-feature`. Cubre la prioridad 2 de
[`TAREAS_DOC_ORGANIZE.md`](TAREAS_DOC_ORGANIZE.md) (huecos G53–G57, G59, G62, G67–G69). No bloquea ninguna fase de la
web: retira rodeos de la fase 12 y permite que la validación de citas de la fase 13 aplique completa la regla de
tablas (§9.2.6) y la de descripciones automáticas (§9.2.5). Solo afecta a lo que se convierta después de publicarla:
los JSON anteriores se siguen leyendo.

Verificado en doc_organize 2.16.0 (2026-12-05), `src/doc_organize/converter/converter.py`:

- `_write_outputs` escribe el `.json` con `source_path`, `title` (= `markdown_path.stem`, no el título del documento),
  `size_bytes`, `sha256_hash`, `modified_time`, `ocr_required` y `chunks`; no hay bloque de versión ni de opciones.
- `_build_chunks` usa `HierarchicalChunker()` con su serializador por defecto (tablas en tripletas
  `fila, columna = valor`) y da por fragmento `text`, `headings`, `page_numbers`, `captions` (si hay) e
  `image_descriptions` (si se aplicó la descripción de imágenes); el texto de la descripción también acaba en `text`.
- `HierarchicalChunker` admite `serializer_provider` (docling-core instalado).
- El Markdown con imágenes se escribe con `save_as_markdown(..., artifacts_dir=Path("img") / stem,
  image_mode=ImageRefMode.REFERENCED)`: en Windows las referencias salen con `\`.
- La descripción de imágenes es local (`smolvlm_picture_description`); `images_scale` no se fija.
- `context/conversion_document.py`: `ConversionChunk` público solo tiene `text` y `headings`.

Lo que la web ya lee si existe (`backend/app/integrations/doc_organize/conversion_json.py`): un bloque `conversion`
con `format_version` y `doc_organize`. Mantén esos dos nombres.

---

```text
/new-feature

Objetivo: formato de conversión versionado y apto para citar, en una MINOR 2.17.0 aditiva (L-23…L-27 de
doc_organize_web/docs/plan/TAREAS_DOC_ORGANIZE.md; huecos G53–G57, G59, G62, G67–G69 de DOC_ORGANIZE_GAPS.md).
Especificación del consumidor: doc_organize_web/docs/plan/PROMPT_CHAT_DOCUMENTAL.md §2.4, §2.5, §8.1 y §9.2 (léela
del clon local de la web, solo lectura).

Módulo(s) o clase(s) afectadas:
- src/doc_organize/converter/converter.py: _write_outputs, _build_chunks, _collect_picture_descriptions, _get_docling.
- src/doc_organize/context/conversion_document.py: ConversionChunk, ConversionDocument, parse_conversion_document.
- Módulo nuevo para los pasajes (p. ej. src/doc_organize/context/passages.py; decídelo en el PLAN).
- src/doc_organize/__init__.py (__all__), documentación del formato JSON y de la API pública, CHANGELOG.

API pública esperada:
1. L-23 — Bloque `conversion` en el JSON (G53, G54, G67, G68, G69):
   - `format_version` (entero, empieza en 2; ausente = formato anterior) y `doc_organize` (versión de la librería),
     más `docling`, `converted_at` (UTC ISO 8601) y las opciones efectivas: OCR (sí/no, motor, pase automático por
     `ocr_required`), descripción de imágenes (sí/no y modelo), extracción de imágenes, modo de tablas.
   - Calidad: `confidence` de Docling (nota global y por página, sin NaN en el JSON: null).
   - Inventario de páginas en PDF: total, con texto nativo, con OCR y sin texto. Decide en el PLAN cómo distinguirlas
     con lo que da Docling (`confidence.pages` del primer pase y del pase con OCR) y documenta los límites.
   - `markdown_sha256`: huella del Markdown hermano tal como se escribió.
   - `document_title`: título del documento (primer encabezado de sección o título de Docling), distinto de `title`,
     que se queda como está (nombre del fichero) por compatibilidad.
   - `count_pages(path) -> int | None` público, que cuenta páginas de un PDF con pypdfium2 bajo el cerrojo de PDFium
     dentro de la librería (hoy la web importa `docling.utils.locks.pypdfium2_lock`, interno de Docling).
2. L-24 — Fragmentos con identidad (G55, G57): por fragmento, `id` estable dentro de la conversión (p. ej. a partir de
   los `self_ref` de sus elementos) y `labels` de Docling (párrafo, tabla, lista, título, índice, imagen, fórmula, pie
   de foto, cabecera o pie de página). Las descripciones automáticas solo en `image_descriptions`, que pasa a ser una
   lista de objetos con texto y modelo (decide en el PLAN cómo conservar la compatibilidad con la lista de cadenas de
   hoy), fuera de `text`, y marcadas en el Markdown como descripción automática. `ConversionChunk` público con `id`,
   `labels`, `page_numbers`, `captions` e `image_descriptions`.
3. L-25 — Tablas legibles (G56, G68): el texto de los fragmentos de tabla en Markdown con su fila de cabecera
   (`serializer_provider`), las tablas enormes partidas repitiendo la cabecera, el nombre de hoja en las hojas de
   cálculo, y en cada fragmento de tabla el ordinal de esa tabla en el Markdown del documento.
4. L-26 — Referencias de imagen POSIX (G59): las referencias del Markdown con `/` también en Windows.
5. L-27 — Pasajes públicos (G62): `iter_passages(document) -> Iterator[Passage]` sobre un `ConversionDocument`, con
   tipo (text, table, generated, index, repeated), texto, sección (racha de fragmentos con el mismo título; sin título,
   «Inicio del documento») y localizador del §8.1: título de la sección, ordinal, `page_numbers` y el `id` del
   fragmento. Aplica las reglas del §8.1 que dependen solo del documento; los umbrales (tope de la ventana, texto
   repetido) son parámetros con los valores de la web por defecto (léelos de
   doc_organize_web/backend/app/domain/passages/ y cítalos en el PLAN).

Contrato de entrada:
- Lo de hoy: un `DoclingDocument` convertido y el resultado de Docling; las opciones de `convert_document`.

Contrato de salida:
- Un JSON que sigue siendo válido para cualquier lector de 2.16.0: no cambia ni quita ninguna clave existente ni su
  tipo (`title`, `chunks[].text`, `headings`, `page_numbers`, `captions` siguen igual). Si `image_descriptions` cambia
  de forma, el PLAN debe demostrar que la web 3.9.0 y `parse_conversion_document` siguen leyéndolo.
- `parse_conversion_document` lee el formato nuevo y los anteriores; lo que falta queda en None o vacío, nunca se
  inventa.

Reglas de negocio:
- Determinismo: convertir dos veces el mismo original con las mismas opciones da el mismo JSON salvo `converted_at`.
- Las tablas en Markdown se generan desde la estructura de Docling, no reparseando el Markdown.
- Una descripción automática nunca se mezcla con texto del documento, ni en `text` ni sin marca en el Markdown.
- `document_title` sale del documento; si no hay ninguno, null (la web usa el nombre del fichero).
- Sin datos personales ni rutas absolutas nuevas en el JSON (el `source_path` sigue con su opción `json_source_path`).

Restricciones:
- MINOR aditiva; mypy --strict; nombres públicos nuevos en __all__ y en el test de la API pública.
- Pruebas solo con documentos sintéticos generados por los tests (PDF nativo, escaneado y mixto, DOCX con tabla de
  cabecera, XLSX con dos hojas, documento con imagen y descripción simulada); lo que exija Docling real va a pruebas de
  integración fuera del CI.
- Medir el coste: tiempo de conversión y tamaño del JSON antes y después sobre el conjunto sintético; si alguno sube más
  de un 10 %, justificarlo en el PLAN.
- Sin dependencias nuevas; `images_scale` (G60) y marcadores de página (G58) quedan fuera (fase 15).
- Release 2.17.0 con wheel y SHA-256. En el CHANGELOG, la nota para la web: huecos resueltos, `format_version` nuevo y
  qué pasa con los JSON anteriores.

Motores o formatos afectados: JSON y Markdown de conversión (PDF, DOCX, PPTX, XLSX, imágenes).

Migraciones necesarias: ninguna; los JSON anteriores no se reescriben. Reconvertir es decisión del usuario.

Archivos existentes: src/doc_organize/converter/converter.py, src/doc_organize/context/conversion_document.py,
src/doc_organize/__init__.py, tests del conversor, del documento de conversión y de la API pública; documentación del
formato JSON.
```

---

Tras la release, en la web (PR `chore/doc-organize-2.17.0`): fijar 2.17.0 en `backend/pyproject.toml` (ADR-006),
cambiar los rodeos de `integrations/doc_organize/` (`conversion_json.py`, `pages.py`) y de `domain/passages/` por lo
nuevo cuando `format_version` lo traiga, mover los huecos a «Resueltos» en [`DOC_ORGANIZE_GAPS.md`](DOC_ORGANIZE_GAPS.md)
y marcar L-23…L-27 con ✅ en [`TAREAS_DOC_ORGANIZE.md`](TAREAS_DOC_ORGANIZE.md).
