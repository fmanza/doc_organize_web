# AUDIT_CODE · Web con doc_organize 2.8.0 (`ai_scope="all_axes"`)

Revisión del diff de IMPLEMENT. Veredicto: **sin bloqueantes**.

## Bugs

Ninguno encontrado.

## Edge cases

- **Casilla marcada y luego otro alcance**: `sentScope` solo es `all_axes` con «Todos los documentos»; al cambiar de
  alcance se manda el elegido aunque la casilla siga marcada (oculta). Al volver a «Todos los documentos» aparece
  marcada como se dejó: es el estado que el usuario eligió.
- **Catálogo por carpetas o propio**: el selector no aparece (`scopable`) y se manda `unclassified`; el validador
  rechaza `all_axes` con 422 igual que `all` (test parametrizado).
- **Ejecuciones guardadas con `all`**: siguen validando; el `Literal` solo se amplía.
- **Construcción sin contexto previo**: el aviso usa el texto sin estimación (`allCost`), más el del corte si la casilla
  está marcada.

## Autorización y seguridad

- Sin endpoints ni permisos nuevos. Sale lo mismo que con «Todos los documentos» (todo el corpus con un modelo
  externo), ya avisado; la redacción de credenciales se aplica igual.
- Wheel por URL con hash; coincide con las notas de la release v2.8.0 (C2: `4927c963…c092`).

## Tipado y contrato

- `ContextBuildParams.ai_scope` y `ContextDryRunParams.ai_scope` con `"all_axes"`; OpenAPI y `schema.d.ts`
  regenerados en el mismo cambio (C3). `results.py` guarda `scope` como texto: sin cambios.

## Tests

- Backend: construir con `all_axes` (las mismas 4 llamadas que `all`, `accion` en el esquema de cada petición y relleno
  por la IA, dominio de la IA, línea del log), 422 con `all` y `all_axes` sin plantilla, prueba en seco con los dos.
  791 en verde.
- Frontend: la casilla desmarcada por defecto, marcada pide `all_axes` y muestra el aviso del corte (Construir y
  Comparar cambios); estimación con +36 %. 227 en verde.

## Deuda y pendientes

- **C4** al desplegar: reconstruir CALIDAD_VD con la casilla.
- La estimación de 27 s por documento sale de una sola medición (F0, 100 documentos, modelo local).
