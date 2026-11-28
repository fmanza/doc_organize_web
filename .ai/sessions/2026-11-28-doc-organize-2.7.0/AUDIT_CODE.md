# AUDIT_CODE · Web con doc_organize 2.7.0 (`ai_scope="all"`)

Revisión del diff `644c5b0..be2ce07` (IMPLEMENT) y de la corrección posterior. Veredicto: **sin bloqueantes** tras
corregir B1.

## Bugs

| Id | Dónde | Qué | Estado |
|---|---|---|---|
| B1 | `frontend/src/features/context/BuildCard.tsx` (aviso de «Todos los documentos») | La estimación de tiempo usaba `documents_count`, que solo cuenta los documentos con dominio (`jobs/operations/context.py:162`); con `"all"` van también los sin clasificar, así que se quedaba corta | Corregido: `allScopeEstimate` (`useContext.ts`) suma `unclassified_count`; test unitario en `ai.test.tsx` |

## Edge cases

- **`"all"` sin `ai_classification`**: se manda `ai_scope="off"` a la librería (`jobs/operations/context.py:357`) y el
  validador no lo rechaza, igual que `missing_axes`: los parámetros guardados de antes siguen valiendo.
- **Tope de documentos**: si corta, el contexto sale mixto; el log lo dice (`AI_STOPPED["budget"]`, ya existía) y la
  interfaz avisa antes de lanzar.
- **Contextos anteriores**: `rules_material_type[_confidence]` nulos hasta reconstruir; «Cómo se clasificó» no pinta la
  línea si es nulo o coincide con el tipo final.
- **Confianza nula** en la propuesta de tipo: se muestra «0 %», como ya pasaba con `rules_confidence`. Nit, no se cambia
  para no tocar lo existente.
- **Historial tras volver a la 3.1**: una ejecución con `ai_scope="all"` no valida con los parámetros de la 3.1, pero
  `params_out` (`api/v1/runs.py:97`) la devuelve sin validar: no hay 500.

## Autorización y seguridad

- Sin endpoints nuevos ni cambios de permisos: construir y comparar siguen exigiendo editor u owner.
- El dato nuevo que sale del equipo es el corpus entero (con un modelo externo): avisado en las dos pantallas; la
  redacción de credenciales del proyecto se sigue aplicando (la librería la aplica igual con cualquier alcance).
- Los mensajes nuevos del log no llevan rutas ni claves (recuentos).
- Wheel por URL con hash (ADR-006); el hash coincide con las notas de la release v2.7.0 (C2).

## Tipado y contrato

- `Literal` ampliados (aceptan más), nunca estrechados: ninguna ejecución guardada deja de validar con la 3.2.
- `results.py` mantiene `extra="allow"`; campos nuevos con valor por defecto `None`. El test de informes servidos enteros
  se actualizó con `majority_value`/`majority_accuracy`.
- OpenAPI exportado y `schema.d.ts` regenerado en el mismo cambio (C3).

## Tests

- Backend: construir con `"all"` (sustituye, guarda la propuesta del tipo, cuenta `replaced`, no pide los ejes que solo
  etiquetan, log), 422 sin plantilla ni manifiesto, prueba en seco con `"all"` y mayoría. 788 en verde.
- Frontend: opción y aviso en Construir, mayoría y sustituciones en Comparar cambios, propuesta del tipo, insignia de
  `sin-clasificar`, estimación. 224 en verde.
- Migración `3002`: la cubre `test_upgrade_and_downgrade` (sube a la cabeza y baja).

## Deuda y pendientes

- **Rollback con contextos `"all"`**: un `context.json` construido con `"all"` necesita doc_organize 2.7.0 para leerse;
  volver a la 3.1 obliga a reconstruir el contexto de esos proyectos. Va en las notas de VERSION.
- **C4** (al desplegar): construcción real con «Todos los documentos» en CALIDAD_VD; comprobar `replaced`, la cola, la
  propuesta por eje y que «No aplicada» no salga en los documentos que la IA sí aplicó.
- Fuera de alcance (2.6.0): F1 por valor, matriz de confusión y exactitud por tramo de confianza llegan al JSON sin
  mostrarse.
