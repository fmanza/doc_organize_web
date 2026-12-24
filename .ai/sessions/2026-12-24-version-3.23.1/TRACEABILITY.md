# TRACEABILITY

## Session metadata
- id: 2026-12-24-version-3.23.1
- fecha: 2026-12-24
- rama: local, encima de `develop` (3.23.0), sin publicar
- skill: hotfix + version_closure
- fase: IMPLEMENT + AUDIT_CODE + VERSION

## Prompt issued
Corregir el alta simultánea de ubicaciones, pasar la imagen a Debian 13 y activar el bloqueo del CI por avisos de la imagen, con
una excepción para FFmpeg. Sin push, PR ni etiquetas.

## Context supplied
- SHARED, `docker/Dockerfile`, `ci.yml`, `domain/locations` y el inventario y los avisos de la 3.23.0 que publica el CI.

## AI output summary
- Ubicaciones: el nombre y la carpeta se vuelven a comprobar con la escritura de SQLite ya reservada.
- Imagen: `python:3.14.11-slim-trixie`. `libglib2.0-0` pasa a llamarse `libglib2.0-0t64`.
- CI: `backend/scripts/check_image_advisories.py` decide qué avisos bloquean; excepciones en `docker/avisos-excepciones.toml`.

## Validación
- Backend: 1357 pruebas en Linux con Debian 13 (1 omitida) y 1300 en Windows (58 omitidas). Los 34 E2E, con la imagen 3.23.1.
- Con documentos sintéticos, dentro de cada variante: conversión y OCR con CPU y con GPU, y una hoja `.xls` con LibreOffice. De
  ffmpeg y Whisper solo se ha comprobado que están y responden: no se ha transcrito ningún audio.
- Avisos altos y críticos de Debian, sin repetir: de 46 a 38 (críticos, de 6 a 3); salen 20 y entran 12. Ninguno tiene corrección
  publicada en Debian 13. Con la excepción de FFmpeg no bloquea ninguno.

## Pendiente
- PENDIENTE DE VERIFICAR: si `libgl1` y `libglib2.0-0t64` siguen haciendo falta con `opencv-python-headless`.
- El paso «Avisos que bloquean» solo se ha probado fuera de GitHub, con el informe real de la 3.23.0 y Python 3.12.
- La imagen de GPU no se analiza en el CI, que no la construye.

## Directrices para Futuras IAs
- **[Docker]**: al cambiar de versión de Debian, los paquetes con sufijo `t64` cambian de nombre: comprobar con `apt-cache policy` en
  la base nueva.
- **[CI]**: Grype repite un aviso por cada paquete binario. Para comparar dos imágenes hay que contar avisos únicos, no líneas.
- **[CI]**: una excepción de avisos vale para una versión exacta y caduca; al subir OpenCV hay que retirar la de FFmpeg o ponerla al día.
