# TRACEABILITY

## Session metadata
- id: 2026-12-23-version-3.19.1
- fecha: 2026-12-23
- rama: local, encima de `feat/3.19.0` (sin publicar)
- skill: hotfix + version_closure
- fase: IMPLEMENT + AUDIT_CODE + VERSION

## Prompt issued
Subir la web a doc_organize 4.0.0 sobre la 3.19.0: canónico de la librería en «Recomendado», búsquedas de duplicados
guardadas antes de actualizar, documentación y versión. Sin push, PR ni etiquetas.

## Context supplied
- Guía de migración a la 4.0 de doc_organize, SHARED, ADR-009 y el código de la 3.19.0.

## AI output summary
- «Recomendado» conserva el documento que marca doc_organize, no el más reciente por fecha.
- `dedup_rules` en el resultado de cada búsqueda; `dedup_apply` rechaza las hechas con otras reglas
  (`409 dedup_rules_changed`) y la pantalla lo avisa (`rules_changed` en `GET /duplicates/last`).
- PATCH y no MINOR: corrige qué se conserva (G81), sin migraciones ni funcionalidad nueva que aprender. La 3.20.0 está
  reservada en el plan.

## Directrices para Futuras IAs
- **[Duplicados]**: si una versión de doc_organize cambia cómo agrupa o qué canónico da, sube `DEDUP_RULES`
  (`integrations/doc_organize/dedup.py`): las búsquedas anteriores dejan de poder aplicarse.
- **[Duplicados]**: el `group_id` no cambia con el canónico (sale del motivo, las rutas y los hashes): no sirve para
  saber si una búsqueda guardada sigue valiendo.
- **[Duplicados]**: `keep` llega siempre explícito a `dedup_apply`; el canónico guardado no decide qué se mueve.

## Validación
- Wheel 4.0.0 de la release: el hash de `uv.lock` es el publicado; firmas de `find_duplicates`, `move_group` y
  `finalize_report` comprobadas en el paquete instalado.
- Suite del backend en Windows y en la imagen `backend-dev` (Linux), frontend, contrato OpenAPI y documentación.
- Imagen `runtime` en una pila aparte: `/api/health` y los E2E. A mano, sobre esa pila: `manual_v10` frente a `manual_v9`
  más reciente, y una búsqueda sin `dedup_rules` (aviso y `409`).

## Veredicto final
Veredicto: GO
Pendientes al cierre:
- Sin probar: variantes GPU y con audio y vídeo, documentos reales y carpetas de red.
- Tope de nombres parecidos (`MAX_FUZZY_DOCUMENTS`): sin volver a medir, aunque la 4.0.0 usa menos memoria.
