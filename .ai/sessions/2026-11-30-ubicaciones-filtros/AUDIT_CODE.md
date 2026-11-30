# AUDIT_CODE · Ubicaciones visibles, orden de Documentos y filtros de Contexto (puntos 1, 3 y 4)

Alcance: lo que no depende de doc_organize 2.9.0. El punto 2 (subcarpetas) y el arreglo del tipo MIME de Office llegan
con la librería, en un cambio aparte.

## Bugs potenciales

- **Encontrado y corregido en IMPLEMENT**: `DocumentRow` recibía `list.sort` desde `DocumentList`, que no tiene `list`
  (`ReferenceError` en tiempo de ejecución; `tsc` no lo vio). Ahora `sort` baja por props. Lo cubren los tests de
  Documentos.
- `all_domains` con `domain`: 422 desde la dependencia `_document_filters` (`RequestValidationError`). Test.
- Con «Todos los dominios» se mezclan clasificados y sin clasificar: el motivo de «sin clasificar» y el aviso de
  reconstruir pasan a decidirse por documento (`doc.domain_slug == null`), no por el dominio elegido. Test existente
  (`un contexto anterior a la 1.6…`) adaptado sin cambiar lo que comprueba.

## Edge cases

- Contexto anterior a 2.0 (sin `taxonomy_axes`): `filtered_axis_counts` devuelve `{}` y no hay filtros de eje, como
  antes.
- Ubicación sin «Ruta para mostrar»: se ve la subcarpeta (`/2024`), como antes. Con `\` en la ruta se une con `\`.
- `fullPath` con subcarpeta vacía (raíz): la «Ruta para mostrar» tal cual.

## Performance

- `GET /context/documents/axes`: una consulta agrupada por eje (5 en CALIDAD_VD) sobre el índice
  `(project_id, axis, slug)`; la pantalla hace dos (todos los dominios, para «N de M», y el dominio elegido, para las
  opciones). `keepPreviousData` evita parpadeos.

## Seguridad

- Sin endpoints de escritura ni permisos nuevos: lo que ya ve un miembro. `display_path` es el campo pensado para
  mostrarse (nunca `container_path`; test).
- Los filtros siguen yendo como parámetros SQLAlchemy; el patrón `clave:slug` de los ejes no cambia.

## Tipado

- `ruff`, `mypy` (174 ficheros), `tsc` y `eslint` limpios. OpenAPI y `schema.d.ts` regenerados.

## Deuda técnica

- `fullPath` en `components/fullPath.ts` y no `locationPath.ts`: en Windows, `./LocationPath` resolvería a
  `locationPath.ts` (sistema de ficheros sin mayúsculas).
- La reproducción en navegador de los filtros de Contexto (C2) no se hizo: no hay credenciales de E2E en este equipo. El
  backend y el cableado del frontend filtraban bien; el cambio corrige la causa probable (dominio por defecto y
  recuentos del corpus). Confirmarlo con el usuario tras desplegar.

## Pruebas

- Backend: 794 passed, 49 skipped (suite completa). Nuevos: `display_path` en el proyecto, `all_domains`, recuentos
  con filtros.
- Frontend: 234 passed (32 ficheros). Nuevos: `fullPath`/`LocationPath`, sentido del orden y resaltado, «Tipo» sin
  datos, «Todos los dominios», «N de M», «Quitar filtros», «La IA propuso otro» vacío.
- `zensical build --strict` sin avisos.

**Veredicto**: sin bloqueantes.

---

## Punto 2: subcarpetas (doc_organize 2.9.0)

- **Dependencia**: 2.8.0 → 2.9.0; el hash del wheel en `uv.lock` (`77526556…74cc`) coincide con las notas de la
  release v2.9.0 (C1).
- **Bugs potenciales**: una subcarpeta es relativa a una carpeta de origen; con varias sin elegir, 422
  `subfolder_invalid` (no se mezclan árboles distintos). `..` y caracteres de control: 422 (lo valida
  `normalize_cache_folder` de la librería). `subfolder=""` no filtra. Tests de API.
- **Edge cases**: al cambiar de carpeta de origen, la subcarpeta vuelve a la raíz. El selector solo aparece si hay
  subcarpetas con los filtros activos.
- **Accesibilidad**: las migas van en un `<nav>` con nombre («Subcarpeta elegida») y la última lleva
  `aria-current="location"`.
- **Pruebas**: backend `test_documents.py` 17 passed; frontend 235 passed (suite completa).
- **Fuera de este cambio**: `src/features/admin/ai.test.tsx › sin configurar enlaza a la configuración` falla al
  ejecutarse solo y pasa en la suite completa; también en `develop` (comprobado en un worktree). Anterior a este
  cambio; queda como pendiente.

**Veredicto**: sin bloqueantes.
