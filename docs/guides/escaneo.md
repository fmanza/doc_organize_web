# Escaneo y conversión

El **escaneo** busca los documentos de las carpetas de origen de un [proyecto](proyectos.md) y convierte a Markdown y
JSON los **nuevos o modificados** en su carpeta de salidas. Es una [ejecución](ejecuciones.md): sigue aunque cierres
la pestaña y su progreso se ve en vivo.

Abre el proyecto y pulsa **Escanear** (los lectores, **Ver escaneo**: ven la pantalla, pero solo los editores y
propietarios escanean).

## Carpetas

La tabla muestra las **carpetas de origen** del proyecto: si ya se escaneó cada una («escaneada»), cuándo fue el último
escaneo (enlaza a la ejecución) y si ha dejado de existir en el origen («no existe»).

- Por defecto se escanean **todas**; desmarca las que no quieras esta vez.
- **Añadir carpeta** y **Quitar** (propietarios, sin ejecuciones en marcha). Una carpeta nueva **no puede estar dentro
  de otra del proyecto ni contenerla**: cada documento se convierte a una ruta que depende de la carpeta escaneada, y
  si las carpetas se anidaran el mismo documento acabaría en dos salidas distintas.
- Quitar una carpeta **no borra nada**: si ya se escaneó, sus salidas siguen en el destino.
- **Excluir subcarpetas** (propietarios): abre el explorador limitado a esa carpeta para marcar las subcarpetas que el
  escaneo no recorre (hasta 50). Salen como «Excluida» y se pueden quitar. Lo ya convertido de ellas se conserva;
  «Forzar reconversión» lo borra, y si después dejas de excluirlas se vuelve a convertir.
- Tampoco se escanean los [nombres que excluye la ubicación de origen](ubicaciones.md#nombres-que-no-se-escanean)
  ni las [exclusiones del proyecto](#excluir-carpetas). Un escaneo en marcha sigue con las exclusiones y los patrones
  que había al lanzarlo.

## Excluir carpetas

Desde la 2.7, una carpeta excluida queda **fuera del proyecto a todos los efectos**: no se escanea y, si ya estaba
convertida, lo que siga en la caché no se usa en duplicados, contexto (ni en borradores, agentes, calidad o entrega) ni
en las exportaciones ZIP y Excel. Se suman cuatro niveles:

| Nivel | Dónde | Quién |
|---|---|---|
| **Proyecto** | Página del proyecto → «Exclusiones del proyecto»: carpetas (dentro de alguna carpeta del proyecto, hasta 100) y patrones de nombre (hasta 30, como `borradores` o `*.tmp`; no se admiten `*` ni `*.*`) | Propietario |
| **Carpeta** | «Excluir subcarpetas» en la tabla de carpetas | Propietario |
| **Ubicación** | [Nombres que no se escanean](ubicaciones.md#nombres-que-no-se-escanean) | Administrador |
| **Carpetas de sistema** | Interruptor «Excluir carpetas de sistema» del proyecto: `#recycle`, `@eaDir`, `.snapshot`, `~snapshot`, `$RECYCLE.BIN`, `System Volume Information`, `Thumbs.db`, `desktop.ini` y los temporales `~$*` de Office | Propietario. Activado en los proyectos nuevos; en los anteriores a la 2.7, desactivado |

- La pantalla de escaneo muestra, debajo de las carpetas, las exclusiones del proyecto que se suman a las de cada una.
- El detalle de cada escaneo y de cada búsqueda de duplicados dice qué exclusiones usó.
- **Lo ya convertido sigue en la caché** hasta un «Forzar reconversión»: no se usa ni aparece en el
  [listado de documentos](documentos.md) (desde la 3.13, tampoco cuenta en sus totales, tipos y subcarpetas), pero
  ocupa espacio. El índice de búsqueda de texto lo guarda hasta forzar la reconversión, aunque la búsqueda no lo
  muestra.
- Un contexto construido antes de excluir una carpeta aparece como desfasado hasta reconstruirlo.

## Opciones

Cada opción tiene un botón **?** con una explicación y un ejemplo. Las que la instancia no puede atender aparecen
desactivadas con el motivo (lo publica el worker: ver **Administración → Información → Capacidades**).

| Opción | Qué hace | Necesita |
|---|---|---|
| OCR | Reconoce el texto de imágenes y PDF escaneados (activado por defecto) | Modelos de Docling |
| Usar GPU para el OCR | OCR con EasyOCR en la GPU; el escaneo va a la cola `gpu` | Un worker con GPU y los modelos de EasyOCR |
| Incluir audio y vídeo | Transcribe grabaciones con Whisper | Whisper y ffmpeg en la imagen |
| Extraer imágenes | Guarda las imágenes de cada documento en `img/` junto a su Markdown | — |
| Describir imágenes | Añade una descripción de cada imagen con un modelo de visión (lento) | El modelo de visión descargado |
| Rehacer salidas perdidas o dañadas | Vuelve a convertir solo los documentos sin cambios cuyo Markdown o JSON [falta o está dañado](#salidas-perdidas-o-dañadas) (3.23.0) | — |

## Incremental

Un escaneo solo convierte lo **nuevo o modificado** (compara el contenido con la caché del proyecto); el resto aparece
como «Sin cambios». Repetir un escaneo sin cambios en el origen no convierte nada. Los documentos que fallaron se
reintentan solos en los escaneos siguientes, hasta un límite («no se reintenta» en la página de errores).

Con varias carpetas, la aplicación las escanea **una detrás de otra**, y cada una es independiente: tiene su propia
caché y sus salidas van a su propia subcarpeta (`Conversión/<carpeta>/…` dentro de la carpeta de salidas del
proyecto). Así, dos documentos con el mismo nombre en carpetas distintas (`2024/facturas/enero.pdf` y
`2025/facturas/enero.pdf`) nunca se pisan. Si algo falla a mitad (un corte de la red, el tiempo máximo), lo convertido
en las carpetas ya terminadas queda guardado; si falla una carpeta, se siguen escaneando las demás y la ejecución
termina como fallida indicando cuántas no se pudieron escanear.

### Salidas perdidas o dañadas

Un escaneo normal mira si el original ha cambiado, no si su Markdown y su JSON siguen en el destino. Si alguien los borró o
se quedaron cortados (por ejemplo, porque se llenó el disco), marca **Rehacer salidas perdidas o dañadas** (3.23.0): convierte
de nuevo solo esos documentos, sin reconvertir el proyecto entero.

- **Viene apagada** porque comprueba las dos salidas de cada documento: en carpetas de red alarga el escaneo (sin medir).
- **Déjala con el OCR activado.** Sin OCR, un PDF o una imagen que conserva una de sus dos salidas no se rehace, para no
  perder el texto que tenía; sale un aviso.
- **Si la carpeta de conversiones está vacía o no existe**, no se rehace nada y se avisa: suele ser un destino sin montar. Si
  la borraste a propósito, usa [«Forzar reconversión»](#forzar-reconversión).
- **No detecta** un fichero dañado por el medio ni imágenes extraídas que falten. Si el contexto sigue diciendo que no puede
  leer un `.json`, restáuralo desde una copia o usa «Forzar reconversión».
- Un Markdown corregido a mano no se toca mientras su JSON esté bien; si falta o está dañado, se convierten los dos otra vez.

Al terminar, el escaneo pone al día la [búsqueda en el contenido](documentos.md#buscar-en-el-contenido) con lo
convertido.

## Progreso y resultado

El detalle de la ejecución muestra la fase (**Buscando documentos**, **Convirtiendo**, **Aplicando OCR**), cuántos
documentos van de cuántos y el documento actual, con rutas relativas al origen. Al terminar:

| Dato | Significa |
|---|---|
| Documentos encontrados | Todos los documentos de las carpetas escaneadas |
| Nuevos / Modificados / Sin cambios | Comparados con la caché |
| Convertidos | Convertidos en esta ejecución |
| Documentos con errores | No se pudieron convertir (ver errores) |
| Convertidos a medias | Tienen salida, pero les faltan páginas o hubo errores (3.19.0) |
| Sin convertir por coincidir su salida con la de otro | Mismo nombre y distinta extensión en la misma carpeta: actívalo en el [nombre de las salidas](proyectos.md#nombre-de-las-salidas) o cambia un nombre (3.19.0) |
| Ya no están en el origen | Documentos de la caché cuyo original se borró o se movió; su conversión se conserva hasta «Forzar reconversión» (3.19.0) |
| Con la salida perdida o dañada | No habían cambiado, pero se han vuelto a convertir; solo con «Rehacer salidas perdidas o dañadas» (3.23.0) |
| Avisos | Carpetas que ya no existen y otros avisos (en «Avisos» del detalle) |

Un escaneo que convierte algo deja entre sus ficheros `tiempos_por_documento.csv`, con los segundos de cada documento en
cada pasada, y los resume en los avisos. Sirve para encontrar los documentos lentos y para que quien administra elija un
[tiempo máximo por documento](despliegue.md#tiempo-máximo-por-documento).

**Cancelar** detiene el escaneo entre dos documentos: lo ya convertido se conserva y el siguiente escaneo continúa
desde ahí.

## Escaneo programado

En el proyecto, la tarjeta «Escaneo programado» vuelve a escanear todas sus carpetas cada día o una vez por semana a
una hora (en la zona horaria del servidor, `DOW_SCHEDULE_TIMEZONE`). La crea o cambia un editor o el propietario, y
cualquier miembro la ve con la siguiente franja y cómo fue la última.

- Se lanza **en nombre de quien la guardó**, con las mismas comprobaciones que un escaneo a mano (rol, cuota, carpetas,
  exclusiones vigentes). Si ya no puede, no se lanza y se le avisa en la campana; si su cuenta se desactiva, la
  programación se apaga y se avisa a los propietarios del proyecto.
- Nunca «fuerza la reconversión»: eso pide la vista previa y la confirmación de una persona.
- Usa las opciones por defecto (con OCR). La tarjeta no deja elegir otras; la API sí (`scan`), también
  `repair_outputs` para [rehacer las salidas perdidas](#salidas-perdidas-o-dañadas).
- Si a esa hora hay otra escritura en el proyecto, esa franja se salta (no se acumula). Si el servidor estuvo parado,
  se lanza una sola vez al volver y sigue con la siguiente franja.
- Avisa solo si falla o si encontró cambios (documentos nuevos, cambiados o con errores de conversión).

## Errores

**Errores del último escaneo** (en la pantalla de escaneo) o el enlace «Ver los N documentos con errores» del detalle
de una ejecución muestran, paginados, el documento, el error y cuántas veces seguidas ha fallado.

## Forzar reconversión

En la zona roja (solo propietarios): vacía la caché del proyecto y vuelve a convertir **todos** los documentos de
**todas** las carpetas con las opciones elegidas. Además **borra las salidas de los documentos que ya no están** en el
origen. Por eso sigue los mismos pasos que mover o borrar un proyecto: una **vista previa** sin cambios (cuántos
documentos hay en la caché, cuántos ya no existen, cuántos excluidos se borrarán y el tamaño de las salidas) y después
escribir el nombre del proyecto. La vista previa caduca a los 15 minutos o si cambian las carpetas del proyecto, sus
exclusiones o los patrones de la ubicación.

Los **excluidos** son documentos ya convertidos que ahora quedan fuera del escaneo (subcarpeta excluida o patrón de la
ubicación): al forzar se borran su salida y su entrada de la caché.

Actúa carpeta a carpeta: las salidas de carpetas que quitaste del proyecto no se tocan. Por seguridad, no se fuerza
nada si alguna carpeta no se puede leer (un montaje de red caído haría creer que sus documentos ya no existen) o si la
caché tiene documentos de fuera de su carpeta; en ese caso, usa «Vaciar histórico» y vuelve a escanear.

Tampoco se fuerza una carpeta que **aparece vacía** y de la que había documentos convertidos: no se borra nada, la
carpeta cuenta como fallida y el registro lo explica. Suele ser un montaje caído. Si la has vaciado a propósito, usa
«Vaciar histórico» y vuelve a escanear.

Forzar es también lo que aplica un cambio en el [nombre de las salidas](proyectos.md#nombre-de-las-salidas).

## Modelos y GPU (administradores)

Los PDF y las imágenes necesitan los **modelos de Docling**; la aplicación no los descarga mientras convierte (el
worker trabaja sin Internet). Se descargan una vez al volumen de modelos:

```bash
docker compose --profile setup run --rm models-init
# Con el modelo de visión (describir imágenes):
docker compose --profile setup run --rm models-init download --picture-description
# Para el worker con GPU (EasyOCR), con su imagen:
docker compose --profile setup-gpu run --rm models-init-gpu
```

Sin modelos, los documentos de texto (HTML, Word, TXT…) se convierten igual y los PDF y las imágenes aparecen como
errores; la ficha de capacidades lo indica. El worker con GPU se describe en [Despliegue](despliegue.md).
