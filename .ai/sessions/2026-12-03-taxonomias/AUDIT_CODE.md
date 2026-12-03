# AUDIT_CODE · Detalle del informe por reglas, «Comprobar plantilla» y doc_organize 2.10.0

Alcance: entrega C del [PLAN](PLAN.md) (rama `feat/taxonomias-comprobar`): (a) textos del editor, (b) detalle del
informe, (c) «Comprobar plantilla», adopción de doc_organize 2.10.0 y documentación.

## Bugs potenciales

- **Resultado de otra plantilla a la vista**: `useFollowedRun` guarda el run en el estado del componente; al cambiar de
  plantilla, el informe de la anterior seguiría visible bajo el nombre de la nueva. `TemplateCheck` monta `RulesCheck`
  con `key={name}`, así que cada plantilla empieza sin resultado.
- **Plantilla aún sin cargar**: mientras llega `GET /taxonomy-templates/{name}`, el Markdown es `''` y el botón queda
  desactivado (`!markdown.trim()`); un error de la petición se muestra con `ErrorAlert` en lugar del botón. Test.
- **Fixtures sin `front_matter`**: el resumen del manifiesto lee `saved.front_matter?.axes` con acceso opcional y vuelve
  al recuento de dominios y tipos si no hay ejes.
- **«Sin valor» repetido**: un documento sin valor que también es casi acierto saldría dos veces; `uncovered` excluye
  los que están en `near_misses`. Test.

## Edge cases

- Eje que solo etiqueta (`organizes === null`): sin proporción de conflictos («—» en la tabla, texto propio en el
  detalle), porque admite varios valores y no hay empates.
- Eje sin documentos con valor: proporción «—» (sin división por cero).
- Informe sin ejes: el detalle no se pinta.
- Ejemplos: doc_organize guarda como mucho 10 por clase (`REPORT_EXAMPLES`); el detalle enseña lo que llega, sin
  paginar.

## Performance

- Sin consultas nuevas: el detalle pinta el resultado del run que ya se pedía. «Comprobar plantilla» lanza el mismo
  `taxonomy_check` que «Comprobar manifiesto» (un job en el worker, sin IA).

## Seguridad

- Sin endpoints ni permisos nuevos. «Comprobar plantilla» solo aparece si el usuario puede construir (`editable`), y
  el backend exige `editor` para `taxonomy_check` (`OperationSpec(min_role="editor")`). El Markdown de una plantilla
  personalizada solo lo lee quien ya podía leerla (`GET /taxonomy-templates/{name}`).
- Los nombres de documento del informe son rutas relativas a la ubicación, como en el resto de la interfaz.

## Tipado y contrato

- Sin cambios en el contrato: `export_openapi.py --check` sin diferencias. Los tipos salen de `schema.d.ts`
  (`TaxonomyRulesReport`, `AxisRulesReport`).
- doc_organize 2.10.0 no cambia la API (solo las tres plantillas `.md`): firmas reverificadas en `v2.10.0` y
  docstrings de la capa anticorrupción al día.

## Deuda técnica

- Los contextos construidos con una plantilla incluida no avisan de que la plantilla cambió (el aviso de desfase solo
  mira el manifiesto): nota de actualización en el CHANGELOG («reconstruye»). Fuera de alcance (H7).
- G49 sigue abierto en `DOC_ORGANIZE_GAPS.md` con su medición.

## Pruebas

- Backend, en la imagen `backend-dev` con doc_organize 2.10.0: `ruff format --check`, `ruff check`, `mypy` (176
  ficheros) limpios; `pytest` 853 passed, 1 skipped, 5 deselected; `export_openapi.py --check` sin diferencias. El hash
  del wheel en `uv.lock` coincide con el `.sha256` de la release.
- Frontend: formato, lint, `tsc` y build limpios; Vitest 240 passed (33 ficheros). Nuevo `rulesCheck.test.tsx`: detalle
  por eje (empates con sus términos, casi aciertos, sin valor sin repetir, palabras clave sin uso, términos
  compartidos, «—» en un eje de etiqueta), «Comprobar plantilla» envía el Markdown de la plantilla sin `PUT` del
  manifiesto, y un viewer no ve ningún «Comprobar». Etiqueta nueva del editor en 5 ficheros de test.
- `zensical build --strict` sin avisos.
- E2E (CI, job `image`): el primer intento falló en 3 specs (`ai`, `w9-contexto`, `w9-ia`) que buscaban la etiqueta
  antigua del editor y el resumen «2 dominios»; corregidos a «Manifiesto en Markdown» y «Dominios (2)» (el borrador
  del LiteLLM falso de los E2E tiene 2 dominios y 1 tipo).

**Veredicto**: **APROBADO**, sin bloqueantes.
