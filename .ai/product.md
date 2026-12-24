# Producto — doc_organize_web

- **Qué es**: aplicación web multiusuario (FastAPI + React) que expone la funcionalidad de la librería doc_organize y
  sustituye a su web integrada.
- **Versión actual**: la de `backend/pyproject.toml`, que fija también la de doc_organize (3.22.1 con doc_organize 4.2.0 el
  2026-12-24). Qué trae cada una: `CHANGELOG.md`. Plan: `docs/plan/ROADMAP.md`; siguiente: lo que quede en
  `docs/plan/MEJORAS.md`.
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
7. Chat documental: búsqueda sin IA y respuestas, resúmenes y análisis con citas (F11-F15, 3.8 en adelante; ADR-019).
8. Subida de documentos desde el navegador, desactivada por defecto (3.17), y escaneos programados (3.16).

## Fuera de alcance (por ahora)

- Credenciales o montaje de carpetas de red desde la app.
- Modificar doc_organize desde este repositorio.
- Exposición directa a Internet sin proxy TLS.
- Idiomas distintos del español y el inglés.
