# TRACEABILITY

## Session metadata
- id: 2026-12-23-version-3.19.0
- fecha: 2026-12-23
- rama: `feat/3.19.0` (local, sin publicar)
- skill: new-feature + version_closure
- fase: IMPLEMENT + AUDIT_CODE + VERSION (plan aprobado antes de la sesión)

## Prompt issued
Implementar la 3.19.0 (integración con doc_organize 3.7.0 y duplicados) en local, sin push, PR ni etiquetas. Lo que
depende de la 4.0.0 queda para cuando se publique.

## Context supplied
- Plan e informe de la auditoría del 2026-12-23 (fuera del repositorio), SHARED, el código de la 3.18.8 y el wheel 3.7.0.

## AI output summary
- F0: doc_organize 3.7.0 con hash; suite en verde antes de cambiar nada más (con la 3.6.0, que era la publicada).
- F1: páginas sin procesar y sin texto en `passages.db`, en el visor y en `GET /projects/{id}/documents/incomplete`.
- F2: conversiones a medias, colisiones de salida y originales borrados en Documentos y en el resultado del escaneo.
- F3: `projects.extension_in_output` (migración `3011`) y nombre real de las salidas por carpeta.
- F4: una sola pasada de agrupado, `lstat` en hilos y política por motivo (ADR-009).
- Fuera `libmagic1` de la imagen.

## Artefactos generados

| Artefacto | Ruta | Estado |
|---|---|---|
| IMPLEMENT | `backend/app/`, `backend/alembic/versions/3011_extension_in_output.py`, `frontend/src/features/` | completado |
| Docs | ADR-009, guías, `CHANGELOG.md`, `docs/plan/` | completado |

## Directrices para Futuras IAs
- **[Salidas]**: la ruta de una salida se pide a `ProjectOutputs` (o a `extension_in_output(estado, carpeta)`), nunca al
  ajuste del proyecto: el ajuste dice lo que se quiere, y `output_naming.json`, junto a la caché de cada carpeta, con qué
  nombre están las que hay en disco.
- **[Salidas]**: `output_naming.json` se escribe en el evento `SCANNED`. Con `force`, doc_organize ya ha borrado ahí las
  salidas anteriores; antes sería mentira si el escaneo se para, y al terminar llegaría tarde si se corta a mitad.
- **[Escaneo]**: los mensajes de doc_organize que nombran una opción suya pasan por `cache.web_message`.
- **[Escaneo]**: `ScanSummary.output_collisions` se vuelve a contar en cada llamada: al retomar un tramo no se suma.
- **[Búsqueda]**: un índice sin las columnas de páginas responde `missing`, no «no falta nada».
- **[Duplicados]**: en doc_organize 3.x `canonical` es el documento más antiguo también entre versiones (G81).

## Veredicto final
Veredicto: GO_CONDICIONAL
Pendientes al cierre:
- Con doc_organize 4.0.0 publicada: fijarla, usar su documento canónico en «Recomendado» y revisar que las versiones
  solo se agrupan dentro de la misma carpeta (guía, ADR-009 y G81).
- Sin probar: modelos de Docling (PDF y OCR reales), GPU, carpetas de red y volúmenes grandes.

Comprobado en local: suite completa, imagen sin `libmagic1` y los 31 E2E en una pila aparte.
