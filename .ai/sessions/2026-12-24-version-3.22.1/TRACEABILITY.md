# TRACEABILITY

## Session metadata
- id: 2026-12-24-version-3.22.1
- fecha: 2026-12-24
- rama: local, encima de la 3.22.0, sin publicar
- skill: new-feature + version_closure
- fase: IMPLEMENT + AUDIT_CODE + VERSION

## Prompt issued
Web 3.22.1 (frontend): registro en vivo acotado, cabecera en pantallas estrechas, y datos y presentación separados en el
chat, los duplicados y el contexto. Sin push, PR ni etiquetas.

## Context supplied
- SHARED, ADR-002, ADR-008 y el código de la 3.22.0. Sigue con doc_organize 4.2.0.

## AI output summary
- Avisos en vivo: se guardan los 1000 últimos y se pintan cada 100 ms. Con la API simulada, en Chromium, 20 000 avisos
  seguidos tardan 0,5 s; con el tope pero sin agrupar, 199 s.
- Avisos también en `run.log`. `JobContext.log` solo los guardaba en la base de datos.
- Por debajo de 768 px, el tenant activo está en el menú de usuario. Entre 768 y 992 px se recorta el nombre de usuario.
- `ChatPage.tsx`, `DuplicatesPage.tsx` y `useContext.ts` repartidos en ficheros nuevos, sin tocar sus pruebas.

## Decisiones de la persona usuaria (2026-12-24)
- Guardar los avisos en `run.log`: eligió «Guardarlos en run.log» y, al volver a preguntarle, «Mantenerlos». Sustituye a
  «Deja los avisos como están en la 3.22.1», dicho en otra sesión.
- Valores del plan, sin decisión suya: el tope de 1000. Los 100 ms y el recorte del nombre de usuario los puso esta sesión.

## Validación
- Backend: Windows (1273 pruebas) y Linux (1329, en la imagen `backend-dev`). Frontend: 337 en Windows y en Linux.
- Imagen `runtime` en una pila aparte: 34 E2E, IP real detrás del proxy y `/api/health`.
- En esa pila, los 94 avisos de los E2E están en su `run.log`, sin rutas del contenedor ni claves, y ninguno en el log de
  los contenedores.

## Pendiente
- PENDIENTE DE VERIFICAR: la cabecera y el menú con un lector de pantalla real. Solo se han revisado nombres y roles.
- `run.log` no lleva «Cancelación solicitada» (la escribe la API) ni los avisos de ejecuciones anteriores a la 3.22.1.
- El servidor manda los avisos de 500 en 500, un lote por vuelta del SSE: abrir una ejecución con 20 000 tarda unos 41 s en
  llegar al último, con la página usable. No se ha cambiado.

## Directrices para Futuras IAs
- **[Avisos]**: el logger `app.run_notices` no propaga a propósito: sus mensajes pueden llevar nombres de documentos y no
  deben llegar al log del contenedor. `runner.py` le engancha el fichero de cada run y lo suelta al terminar.
- **[Avisos]**: el número de un evento del SSE solo crece dentro de su run. Al cambiar de run hay que vaciar lo recibido
  (`useRunEvents`), o los avisos nuevos se descartan por tener un número menor.
- **[Cabecera]**: en un menú de Mantine, las opciones ocultas con `hiddenFrom` cortan las flechas del teclado. Lo que
  depende del ancho se quita del árbol con `useMediaQuery`.
- **[Pruebas]**: `caplog` escucha también los loggers que no propagan. Para comprobar qué llega al log del contenedor hay
  que poner un handler propio en el logger raíz.
- **[Contexto]**: `useContext.ts` reexporta `contextModel`, `useManifest` y `useTemplates`; las pantallas importan de él.
