# Documentos, búsqueda y exportaciones

Después de [escanear](escaneo.md) un proyecto, la pantalla **Documentos** (botón «Documentos» en el proyecto) muestra
todo lo que hay en su caché: qué se convirtió, qué falló y el resultado de cada documento. Cualquier miembro del
proyecto la ve, incluidos los lectores.

## Lista de documentos

Una fila por documento de las carpetas de origen, con su ruta **relativa a la carpeta** (`2024/facturas/enero.pdf`),
la fecha de la última actualización y el estado de la conversión:

| Estado | Significa |
|---|---|
| Convertido | Tiene su Markdown y su JSON; «Ver» abre el visor |
| Error | No se pudo convertir; el mensaje aparece en la fila (y en [Errores del escaneo](escaneo.md#errores)) |
| Pendiente, Convirtiendo, OCR pendiente… | El escaneo no terminó con él (cancelado o en curso) |

Dos insignias completan el estado (3.19.0): **A medias**, si la conversión terminó pero le faltan páginas o hubo
errores, y **Ya no está en el origen**, si el último escaneo no encontró el original. Su conversión sigue disponible.

- **Solo convertidos a medias** deja en la lista esos documentos. Los recuentos por tipo y subcarpeta cuentan también solo
  esos (3.23.0).
- **Buscar por nombre o subcarpeta** filtra por cualquier parte de la ruta dentro de la carpeta de origen, sin
  distinguir mayúsculas.
- **Estado** muestra solo los documentos convertidos, con error, pendientes…
- **Carpeta de origen** limita la lista a una de las carpetas de origen del proyecto; solo aparece si tiene varias.
- **Subcarpeta** (3.4.0) entra en una subcarpeta real de los documentos, con cuántos hay en cada una; las migas de
  encima de la lista vuelven a un nivel anterior o a **Toda la carpeta**. Se navega nivel a nivel, y cada nivel incluye
  lo que cuelga de él. Con varias carpetas de origen, se elige antes una: cada una tiene sus subcarpetas.
- **Tipo de fichero** filtra por uno o varios tipos MIME; el desplegable dice cuántos documentos hay de cada uno (los
  escaneados antes de la 1.5 no lo tienen).
- **Ordenar por**: ruta, última actualización, estado de conversión, fallos seguidos o tipo; los propietarios del
  proyecto, también por propietario. Sin elegir nada, por carpeta y ruta (y el botón de al lado lo invierte). La fila
  resalta el dato por el que se ordena (la fecha, o los reintentos con «Fallos seguidos»). Si ningún documento tiene
  tipo, «Tipo» sale desactivado: ordenar por él no cambiaría nada. Desde la 3.4.0 no se ordena por fecha de creación:
  el servidor es Linux y ahí el sistema de ficheros no la da.
- Debajo de cada ruta, el tipo y los permisos, si el sistema de ficheros los da, y el
  propietario si el proyecto lo guarda y eres propietario del proyecto
  ([Usuarios y sesiones](usuarios_y_sesiones.md#propietario-de-los-ficheros)).
- La lista va **por páginas** de 25 y cada página la pide al servidor: funciona igual con cien documentos que con cien
  mil. La página está en la dirección (`?page=3`), así que «Atrás» y los enlaces compartidos vuelven a ella. Cambiar la
  búsqueda o un filtro vuelve a la primera.

### Documentos con páginas que faltan

El botón **Documentos con páginas que faltan** (3.19.0) lista los documentos convertidos con:

- **páginas sin procesar**: su contenido no está en la conversión, ni en la búsqueda ni en el chat. Consulta el original;
- **páginas sin texto**: pueden estar en blanco o ser solo una imagen. No siempre es un problema.

Sale de la última actualización de la búsqueda. Si un proyecto no la ha actualizado desde la 3.19.0, lo dice en lugar de
dar por hecho que no falta nada. Los documentos convertidos con versiones anteriores a la 3.10.0 de la aplicación no
guardan ese dato y no aparecen hasta reconvertirlos.

## Visor

«Ver» abre el documento convertido:

- **Markdown**: el texto con sus títulos, tablas e imágenes (las que extrajo el escaneo con «Extraer imágenes»). Por
  seguridad, el visor no ejecuta nada del documento: quita scripts, formularios, estilos y marcos, no carga imágenes de
  otros sitios y los enlaces externos se abren en otra pestaña.
- **JSON**: los fragmentos (*chunks*) con sus títulos y páginas, tal como los usan el contexto y la IA. La ruta del
  documento de origen aparece relativa a su carpeta. En los convertidos con doc_organize anterior a 0.12.0 (web
  anterior a la 0.6.x), desde la 3.0 solo aparece el nombre del fichero: usa «Forzar reconversión» para recuperar la
  ruta relativa.
- **Descargar Markdown** y **Descargar JSON** guardan el fichero.

Encima del texto avisa de las páginas que no se procesaron o no tienen texto (3.19.0).

El visor muestra ficheros de hasta 20 MB; los más grandes se obtienen con el ZIP del proyecto. Si una salida ya no
existe (se vació el histórico, se movió el proyecto o alguien borró el fichero), escanea con
[«Rehacer salidas perdidas o dañadas»](escaneo.md#salidas-perdidas-o-dañadas).

Desde la 3.9.0:

- Al abrir una fuente del [Chat](chat.md), el visor se desplaza a su sección y **resalta la cita**. Si no la encuentra
  (pasa sobre todo en tablas, que la búsqueda guarda con otro formato), muestra la sección sin resaltar y lo dice.
- Los párrafos que son **descripciones automáticas de imágenes** (las escribió un modelo al convertir el documento) se
  marcan como tales: no son contenido del documento.
- Las imágenes cuyas referencias se escribieron con `\` (conversiones hechas en Windows) también se muestran.

## Buscar en el contenido

**Buscar en el contenido** encuentra documentos convertidos con **alguna** de las palabras que escribas, y los que
tienen más (y más raras) aparecen antes, sin distinguir mayúsculas ni tildes («reunion» encuentra «Reunión»). Muestra
un fragmento con las coincidencias resaltadas. Las palabras de 4 letras o más cuentan también como principio de
palabra («fact» encuentra «factura») y se busca también su raíz («teletrabajar» encuentra «teletrabajo»). Una frase
entre comillas o un código (`ISO-27001`) son obligatorios. Para contar o listar documentos, o para guardar las
búsquedas, usa el [Chat](chat.md).

La búsqueda se pone al día sola al terminar cada escaneo. Para un proyecto escaneado antes de esta versión, un editor
pulsa **Actualizar la búsqueda** una vez (es una ejecución; tarda según el número de documentos).

Desde la 3.8.0:

- **Las carpetas excluidas del proyecto no aparecen** ni cuentan en el total, aunque se excluyeran después del último
  escaneo (las mismas reglas que duplicados, contexto y exportaciones; ver [Escaneo](escaneo.md)). En documentos
  convertidos con versiones muy antiguas de doc_organize, una exclusión por patrón con extensión (`*.tmp`) puede no
  aplicarse hasta reconvertirlos; las exclusiones de carpeta sí se aplican.
- **Documentos muy largos**: de cada documento se buscan sus primeros 2 000 000 caracteres. Si uno es más largo, su
  resultado lleva la marca «Buscado solo en su comienzo» y un aviso dice cuántos hay: lo que esté al final no se
  encuentra.
- **Estado de la búsqueda**: «no está preparada» (no hay índice o es de una versión anterior: pulsa **Actualizar la
  búsqueda**) y «se está preparando» (una actualización en curso o que no terminó) son distintos de no encontrar nada.
  Al instalar la 3.8.0 la búsqueda se rehace en el siguiente escaneo o con **Actualizar la búsqueda**.

Desde la 3.9.0 la búsqueda es la misma que la del [Chat](chat.md) y busca por pasajes, con el contexto de cada uno
(sección y páginas), en lugar de documentos enteros. Se rehace en el siguiente escaneo o con **Actualizar la
búsqueda**; mientras tanto dice que no está preparada. Los documentos convertidos sin JSON (versiones muy antiguas)
dejan de aparecer hasta reconvertirlos.

## Exportar

Desde «Documentos», cualquier miembro puede exportar. Cada exportación es una [ejecución](ejecuciones.md): sigue
aunque cierres la pestaña y, al terminar, el fichero aparece en su detalle para descargarlo. Ocupa tu cuota del
workspace y se borra según la retención de ejecuciones.

| Exportación | Contenido |
|---|---|
| **Calcular tamaño del ZIP** | Cuántos ficheros y cuánto ocuparía el ZIP, sin crearlo |
| **Exportar ZIP** | Todo `Conversión/` (Markdown, JSON e imágenes de todas las carpetas) y `cache_export.json` con el estado de cada documento |
| **Excel de la caché** | Una fila por documento: ruta, hash, estado y última actualización y, desde la 3.7.2, tamaño, tipo, fecha de creación, permisos y propietario (este, solo si el proyecto lo guarda y quien exporta es propietario del proyecto o administrador; en los demás casos, vacío) |
| **Excel de errores** | Hoja «Estado actual» (documentos que fallan ahora) e «Histórico» (los errores de cada escaneo) |
| **Excel del historial del contexto** (1.5.0) | Hoja «Construcciones» (una fila por construcción del contexto) y «Cambios» (documentos que entraron, salieron o cambiaron de dominio). Ver [Historial](contexto.md#historial) |
| **Excel del contexto** (2.0) | Hoja «Documentos» (una fila por documento con su dominio, tipo de material, quién lo clasificó y su confianza, y una columna por cada eje que solo etiqueta; los sin clasificar al final, con el motivo) y «Ejes» (cada valor del catálogo y cuántos documentos lo tienen). Rutas relativas a la carpeta de origen. Ver [Contexto](contexto.md) |

Las rutas de los documentos van relativas a su carpeta de origen y los mensajes de error, sin rutas del servidor. Los
JSON que van dentro del ZIP son los que escribió doc_organize: desde la versión 0.6.x de la aplicación llevan la ruta
del documento relativa a su carpeta (`source_path`), pero los convertidos antes conservan la ruta completa en el
servidor hasta que se reconviertan («Forzar reconversión» en [Escaneo](escaneo.md#forzar-reconversión)). Tenlo en
cuenta antes de compartir un ZIP de un proyecto antiguo fuera de la organización.

Con un proyecto grande, calcula antes el tamaño: si el ZIP no cabe en tu cuota o en el espacio libre del servidor, la
exportación falla antes de escribir nada («La exportación ocupa hasta … MB»).
