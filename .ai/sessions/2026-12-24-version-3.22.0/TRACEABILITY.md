# TRACEABILITY

## Session metadata
- id: 2026-12-24-version-3.22.0
- fecha: 2026-12-24
- rama: local, encima de la 3.21.0, sin publicar
- skill: new-feature + version_closure
- fase: IMPLEMENT + AUDIT_CODE + VERSION

## Prompt issued
Web 3.22.0 (chat, búsqueda e IA): medida de citas que reconoce copias, retirada de la búsqueda antigua, preparación de más
preguntas de control y llamadas en paralelo apagadas por defecto, con doc_organize 4.2.0. Sin push, PR ni etiquetas.

## Context supplied
- SHARED, ADR-019, ADR-020, el código de la 3.21.0 y doc_organize 4.2.0 (solo lectura).

## AI output summary
- `measure_chat_answers.py` da `expected_cited_or_copy_recall` junto a `expected_cited_recall`. El umbral no cambia.
- `heldout_labeling.py template` y la guía `etiquetado_chat.md`, para que una persona etiquete.
- `chat_ai_parallel_calls` (1 a 4, por defecto 1) en resumir y analizar.
- Retirados `domain/search/index.py`, sus pruebas y `--engine legacy`.
- doc_organize 4.2.0: cancelar el contexto corta también la fase semántica. Hay una prueba, que falla con la 4.1.0.
- El número de versión (3.22.0 y no 3.21.1) lo eligió la persona usuaria (2026-12-24).
- Valores del plan, sin decisión de la persona usuaria ni medidas: 1 a 4 partes, dos llamadas reservadas por parte y la
  puerta del 30 % para activarlo.

## Pendiente
- Etiquetar unas 40 preguntas: lo hace una persona que conozca los documentos. Hasta entonces no se prueba un reordenador.
- Medir con un proveedor de IA real: cifra nueva de citas y partes a la vez. Necesita permiso, tope de gasto y documentos.
- PENDIENTE DE VERIFICAR: la búsqueda del chat con unos 100 000 documentos. No se ha cambiado.
- Sugerir el umbral semántico (`suggest_semantic_threshold`): anotado en `MEJORAS.md`, sin hacer.

## Directrices para Futuras IAs
- **[Chat]**: los identificadores `S1…` de las partes se reparten antes de lanzarlas (`jobs/operations/chat/documents.py`);
  repartirlos dentro de cada hilo mezclaría las citas.
- **[Chat]**: cada parte trabaja con su propio `_State` y se suma al final (`absorb`). Las llamadas salen de un
  `_CallPool` común: ninguna petición sale sin reserva, tampoco los reintentos.
- **[Medida]**: `expected_cited_or_copy_recall` no se compara con cifras anteriores; el umbral usa `expected_cited_recall`.
- **[Etiquetado]**: `heldout_labeling.py convert` sustituye las consultas que ya tengan la etiqueta de `--tag`: cada libro
  necesita la suya.
- **[Pruebas]**: para probar con otra versión de doc_organize, instalarla con `uv pip install --no-deps --target <carpeta>`
  y ponerla en `PYTHONPATH`; comprobar `doc_organize.__file__` antes de fiarse del resultado.
