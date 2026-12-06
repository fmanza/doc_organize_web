# Producto — doc_organize_web

- **Qué es**: aplicación web multiusuario (FastAPI + React) que expone la funcionalidad de la librería doc_organize y
  sustituye a su web integrada.
- **Versión actual**: 3.10.0 con doc_organize 3.0.0 (chat documental, fase 13: «Responder con IA» con citas
  validadas, resumen y comparación, cola `chat` y destino de la IA por tarea), sobre la 3.9.0 (chat documental, fase 12: «Buscar sin IA» con índice de pasajes,
  conversaciones privadas, recuentos y listados exactos, y visor con cita y descripciones de imagen marcadas), sobre la
  3.8.0 (chat documental, fase 11: búsqueda con exclusión efectiva, truncados y estado del índice; medición, arnés y ADR-019), sobre la 3.7.3 (OCR de PDF mixtos; revisor con claves NFC/NFD), sobre la 3.7.2 (Excel de la caché con metadatos; `ia-iso42001` revisada), sobre la 3.7.1 (`calidad` pasa a `calidad-iso9001`; propietario fuera del ZIP para quien no es owner), sobre la 3.7.0 (plantillas `ens`, `ia-iso42001` e `ia-reglamento-ue`; `sgi-iso27001` revisada), la 3.6.1 (`sgi-integrado` con dominios y tipos nuevos), la 3.6.0 (detalle por eje de «Comprobar manifiesto», «Comprobar
  plantilla» y plantillas incluidas corregidas), sobre la 3.5.0 (ayuda: la documentación servida en `/docs/`), la
  3.4.0 (ubicaciones con su ruta, subcarpetas en Documentos, orden que se ve y filtros de Contexto sobre todos los
  dominios), la 3.3.1 (estimación de los ejes de etiqueta), la 3.3.0
  («Todos los documentos» también con los ejes de etiqueta vacíos), la 3.2.0 («Todos los documentos» con
  la IA, ejes sustituidos, propuesta de las reglas por eje y la mayoría en «Comparar cambios»), la 3.1.0 (menú
  contraíble a iconos y filtros de
  ejecuciones completos), la 3.0.0 (línea base de migraciones, sin compatibilidad heredada y ejecuciones tipadas),
  la 2.8.0 (mantenimiento), la 2.7.0 (bloquear y borrar usuarios con siempre un administrador activo,
  filtros de usuarios por rol y estado, y exclusión de carpetas en todo el proyecto), la 2.6.0 (idioma de la
  interfaz por usuario, español o inglés, e i18n como requisito), la 2.5.0 (buscar por nombre en la revisión y versiones entre formatos), la 2.4.0 (todo desde la API pública de la librería), la 2.3.2 (textos
  de IA al día y documentación revisada), la 2.3.1
  (los proyectos borrados sueltan sus ubicaciones), la 2.3.0 (tema claro u oscuro por usuario), la 2.2.0 (IA por
  funcionalidad con avisos flotantes y duplicados por contenido) y la 2.1.0 (contexto en pasos de trabajo, consumo de
  IA por ejecución y sin GitHub Copilot). Historial completo en `CHANGELOG.md`; siguiente: lo que quede en `docs/plan/MEJORAS.md`. Plan: `docs/plan/ROADMAP.md`.
- **Usuarios**: equipos que organizan grandes fondos documentales en una red interna, en tenants aislados; admin de
  instancia, roles del tenant con permisos y miembros de proyecto `owner`/`editor`/`viewer` (ADR-013).
- **Despliegue**: servidor Linux (producción, con montajes SMB/NFS y GPU opcional); Docker Desktop solo para desarrollo.
- **Escala de diseño**: ~100 000 documentos / ~1 TB por proyecto.

## Capacidades objetivo (paridad completa con la web integrada, por fases)

1. Identidad: usuarios, sesiones, auditoría (F1); tenants y roles (F9).
2. Ubicaciones locales y de red con sondeo, explorador de carpetas y ajustes administrables (F2).
3. Proyectos con miembros y motor de ejecuciones con progreso en vivo y cancelación (F3).
4. Escaneo y conversión con OCR, GPU, audio/vídeo, imágenes y descripción de imágenes; carpetas guardadas (F4).
5. Caché, resultados, visor y exportaciones (F5); duplicados en dos pasos (F6), también por contenido (2.2).
6. Contexto por ejes, en pasos de trabajo, y sitio aislado (F7, 2.x); IA por funcionalidad: clasificación,
   manifiestos, agentes, embeddings y consumo por ejecución (F8, 2.x).

## Fuera de alcance (por ahora)

- Subida de documentos desde el navegador (mejora opcional, P3).
- Credenciales o montaje de carpetas de red desde la app.
- Modificar doc_organize desde este repositorio.
- Exposición directa a Internet sin proxy TLS.
- Idiomas distintos del español (i18n preparado).
