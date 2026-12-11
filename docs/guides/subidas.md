# Subir documentos

Desde la 3.17 un editor o el propietario de un proyecto puede subir documentos desde el navegador a la carpeta de
origen del proyecto, en la ficha del proyecto (tarjeta **Subir documentos**). Está **desactivado** por omisión.

## Qué hace falta

1. **ClamAV en marcha**: el servicio `clamav` del perfil `uploads` ([Despliegue](despliegue.md#antivirus-de-las-subidas-317)).
2. **Administración → Ajustes → Almacenamiento → Subida de documentos** activada.
3. La **ubicación de origen** del proyecto, de **lectura y escritura**, con «Admite subidas desde el navegador»
   ([Ubicaciones](ubicaciones.md)). Una ubicación de destino o de solo lectura no lo admite.

Si falta algo, la tarjeta dice el motivo (o no aparece, si las subidas están desactivadas en la instancia).

## Cómo funciona

1. Se elige la carpeta de origen (si el proyecto tiene varias) y los ficheros.
2. Cada fichero se guarda en una **cuarentena** fuera de la carpeta de origen. Nada llega a la carpeta sin revisarse.
3. Al terminar el envío se lanza una ejecución **Revisar subida** que, para cada fichero:
   - comprueba que el **contenido** es del tipo que indica la extensión (un `.pdf` que no es PDF se rechaza);
   - rechaza documentos de Office **con macros** y comprimidos sospechosos (*zip bomb*);
   - lo analiza con **ClamAV**; si tiene virus se borra;
   - si todo va bien, lo **publica** en `<carpeta>/_subidas/`. Si ya hay uno con ese nombre se añade « (2)», « (3)»…
4. Si se marcó **Escanear después de publicar**, se encola un escaneo de esa carpeta con lo publicado. El valor por
   omisión es el ajuste «Escanear después de subir»; se puede cambiar en cada subida.

Si el antivirus no responde, los ficheros **siguen en cuarentena** (no se publican) y se reintentan con la siguiente
subida; pasadas las horas de «Horas en cuarentena» (24 por omisión) se borran.

## Tipos admitidos

PDF; Word, Excel y PowerPoint (`.docx`, `.xlsx`, `.pptx` y los antiguos `.doc`, `.xls`, `.ppt`); OpenDocument
(`.odt`, `.ods`, `.odp`) y `.epub`; imágenes `.png`, `.jpg`, `.jpeg`, `.tiff`, `.bmp`; texto `.txt`, `.csv`,
`.html`, `.htm`, `.xhtml`, `.adoc`, `.eml`. Los ficheros con macros (`.docm`, `.xlsm`…) no se admiten.

## Límites

Ajustes de **Administración → Ajustes → Almacenamiento**:

| Ajuste | Por omisión |
|---|---|
| Tamaño máximo por fichero | 100 MB |
| Ficheros por subida | 50 |
| Subida diaria por usuario | 1024 MB (últimas 24 h; 0 = sin límite) |
| Subida diaria por proyecto | 5120 MB (últimas 24 h; 0 = sin límite) |

Cada subida queda en la auditoría (`project.upload`) y en la lista **Últimas subidas** de la tarjeta, con su estado.
