# TRACEABILITY

## Session metadata
- id: 2026-12-24-version-3.20.0
- fecha: 2026-12-24
- rama: local, encima de `develop` (3.19.1), sin publicar
- skill: new-feature + version_closure
- fase: IMPLEMENT + AUDIT_CODE + VERSION

## Prompt issued
Web 3.20.0 (contexto y taxonomías) con doc_organize 4.1.0: exclusiones que se mantienen, decisiones ilegibles con qué
hacer, palabras clave completas por proyecto con su comparación en «Calidad», documentación y versión. La copia
incremental de la carpeta reorganizada queda para la 3.21.0. Sin push, PR ni etiquetas.

## Context supplied
- SHARED, ADR-017, ADR-019, el código de la 3.19.1 y la rama de doc_organize 4.1.0 (solo lectura).

## AI output summary
- Exclusiones: se sigue enviando la huella; la cola marca las que siguen excluidas con el original cambiado y
  `reexcluded` cuenta las que volverán a quedar fuera al reconstruir.
- `decisions_unreadable` (409, y mensaje del job): traducido en la capa anticorrupción, sin la ruta de la librería.
- `projects.keyword_match` (migración `3012`) y operación `context_keyword_compare` (editor, sin escritura).
- De paso: `gold.json` dañado, alta simultánea de plantillas y texto de «Conversión incompleta».
- ADR-021; huecos G82–G84 cerrados y G85 abierto.

## Directrices para Futuras IAs
- **[Decisiones]**: una exclusión con el original cambiado sale a la vez en `Context.excluded_documents` y en
  `stale_decisions`; mirar solo `stale_decisions` la contaría como no aplicada.
- **[Decisiones]**: sin plantilla ni manifiesto no se aplica ninguna, tampoco las exclusiones (`no_manifest`).
- **[Decisiones]**: el mensaje de `DecisionsUnreadableError` de la librería lleva la ruta absoluta; no se enseña.
- **[Palabras clave]**: `keyword_match` solo afecta al dominio y al tipo de material. Los ejes de etiqueta ya buscan
  palabras completas y «Por carpetas» no usa palabras clave.
- **[Conversión]**: un escaneo normal no recrea un `.md` o `.json` que falta o está dañado (G85): solo «Forzar
  reconversión».
- **[Frontend]**: en español `ErrorAlert` muestra el título que envía la API; `errors.code.*` solo se usa en inglés.

## Validación
- Wheel 4.1.0 de la release: el hash de `uv.lock` es el publicado.
- Suite del backend en Windows y en Linux (imagen `backend-dev`), frontend, contrato OpenAPI y documentación.
- Migración `3012` con datos, hacia delante y hacia atrás: se conservan los proyectos, sus miembros y sus ejecuciones.
- Imagen `runtime` en una pila aparte: `/api/health` y los E2E, con uno nuevo (`context-exclusion.spec.ts`).

## Veredicto final
Veredicto: GO
Pendientes al cierre:
- Sin probar: variantes GPU y con audio y vídeo, documentos reales, carpetas de red y un servicio de IA real.
- Sin medir: tiempo y memoria de comparar las palabras clave en proyectos grandes.
- Copia incremental y cancelable de la carpeta reorganizada: 3.21.0.
