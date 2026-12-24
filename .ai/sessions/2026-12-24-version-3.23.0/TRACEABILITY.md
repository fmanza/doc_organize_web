# TRACEABILITY

## Session metadata
- id: 2026-12-24-version-3.23.0
- fecha: 2026-12-24
- rama: local, encima de `develop` (3.22.1), sin publicar
- skill: new-feature + version_closure
- fase: IMPLEMENT + AUDIT_CODE + VERSION

## Prompt issued
Web 3.23.0: consumir doc_organize 4.3.0 y aprovechar lo que cierra (G80, G85, G87 y G88). Sin push, PR ni etiquetas.

## Context supplied
- SHARED, ADR-002, el código de la 3.22.1 y doc_organize 4.3.0 (solo lectura).

## AI output summary
- «Rehacer salidas perdidas o dañadas» (`repair_outputs`): opción de cada escaneo, apagada. También en la API de los
  escaneos programados; su tarjeta no muestra ninguna opción de escaneo, así que tampoco esta. Al forzar no se pasa.
- Los avisos nuevos de la librería pasan por `web_message` y `PathMasker`, como los demás. El consejo «escanea con `force`»
  se traduce a «Forzar reconversión».
- `partial` en los recuentos por tipo y subcarpeta de Documentos.
- `_PublishingRegistry` sustituido por `build(persist=False)`, copia, sitio y `ContextBuilder.save`. La línea del historial
  se escribe ahora dentro de `critical()`; antes, justo después.
- G88 llega con la dependencia: solo se documenta.

## Validación
- Con el wheel de la release 4.3.0 (hash contrastado con el de GitHub). Backend: 1337 pruebas en Linux (imagen
  `backend-dev`, con el wheel en `PYTHONPATH`) y 1280 en Windows. Frontend: 338.
- Conversión real con Docling (tres HTML sintéticos): un escaneo normal no rehace nada; con la opción, solo lo
  perdido.
- Las pruebas de la opción, los recuentos y el guardado fallan con el código de la 3.22.1. Las de cancelar o fallar la copia
  pasan en las dos versiones: el comportamiento no cambia.

## Pendiente
- PENDIENTE DE VERIFICAR: cuánto alarga `repair_outputs` un escaneo en carpetas de red (SMB, NFS), y si la copia incremental
  ahorra ahí.
- PENDIENTE DE VERIFICAR: la copia incremental desde la web con el destino en Docker Desktop. La medida es de la librería.
- La opción no se ha visto en un navegador; la cubren las pruebas de componentes. Los E2E no se han ejecutado.

## Directrices para Futuras IAs
- **[Escaneo]**: con tramos, la librería vuelve a contar en cada uno los documentos que faltan por rehacer: `broken_outputs`
  está en `DISCOVERY_COUNTS` para sumarlo solo en el primero. El aviso sí se repite, con los que quedan.
- **[Escaneo]**: `repair_outputs` no detecta un JSON dañado por el medio. El contexto puede seguir diciendo que no lo lee.
- **[Contexto]**: `ContextBuilder.save` va dentro de `critical()` y después de copiar. Con `build()` a secas, cancelar la
  copia dejaría un contexto nuevo sin copiar.
- **[Pruebas]**: el Markdown que genera Docling escapa los guiones bajos (`sin\_md`): no usarlos en los textos que se buscan.
