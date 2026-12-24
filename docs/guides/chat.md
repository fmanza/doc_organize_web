# Chat

El **Chat** de cada proyecto sirve para buscar en el contenido de los documentos convertidos, contar documentos y
listarlos, guardando cada consulta en una conversación. Las consultas **sin IA** (buscar, contar, listar) no invocan
ningún modelo. Desde la 3.10.0 también se puede **responder con IA**: un modelo redacta la respuesta a partir de
pasajes del proyecto, con cada afirmación citada (ver [Responder con IA](#responder-con-ia)); y desde la 3.11.0, con
[asistentes y plantillas](#asistentes-y-plantillas) guardados. Los documentos pueden
contener texto que se obtuvo antes, al convertirlos, con OCR o con descripciones automáticas de imágenes.

Lo abre cualquier miembro del proyecto desde **Chat**, en el menú del proyecto. Un administrador puede desactivarlo
para toda la instancia (ver [Ajustes](#ajustes)).

## Conversaciones

- **Nueva conversación** crea una conversación vacía. Su nombre sale de la primera búsqueda; se cambia con
  **Renombrar** en el menú «…» de cada conversación.
- El buscador de la lista filtra tus conversaciones por nombre.
- **Eliminar conversación** pide confirmación y borra la conversación con todos sus resultados.
- **Las conversaciones son privadas**: solo las ve quien las crea. Ni el propietario del proyecto ni un administrador
  ven las de otros. Si sales del proyecto, dejas de poder abrirlas.

## Consultas

Cada consulta se hace con el formulario de abajo y se elige su **operación**:

| Operación | Qué hace | Resultado |
|---|---|---|
| **Buscar** | Busca palabras, una frase exacta o un código | Pasajes de los documentos con las coincidencias resaltadas y enlace al visor |
| **Contar** | Cuenta los documentos del ámbito por dominio, tipo de material, carpeta, estado de clasificación o versión | Tabla con el **total exacto** y un grupo por fila |
| **Listar** | Lista todos los documentos del ámbito, los de un dominio, los de un tipo o los sin clasificar | Tabla paginada de 50 en 50 con el total |

### Buscar

- **Automática** (por omisión): las palabras sueltas son opcionales y los documentos que tienen más aparecen antes; lo
  que va entre comillas (`"control de accesos"`) es una frase obligatoria y lo que parece un código o una referencia
  (`ISO-27001`, `PR-SEG-004`, `RD 311/2022`) también es obligatorio.
- **Palabras**, **Frase exacta** y **Código o referencia** fuerzan una de esas formas.
- No distingue mayúsculas ni tildes, y las palabras de 4 letras o más cuentan también como principio de palabra
  («fact» encuentra «factura»; «fac», no). Desde la 3.11.0 también se busca la raíz de cada palabra («teletrabajar»
  encuentra «teletrabajo»), aunque la forma exacta pesa más. Las palabras muy comunes («de», «la», «the») no cuentan.
- Por omisión no salen los **índices** (tablas de contenido) ni el **texto repetido** en muchas páginas (marcas de
  agua, cabeceras). Se incluyen marcando la casilla correspondiente.

Cada búsqueda muestra cuántos documentos y pasajes coinciden y, debajo, los 20 pasajes más relevantes como
**fuentes** `S1`, `S2`… Cada fuente dice su documento, su sección, sus páginas (si se conocen) y su tipo:

- **Tabla**: el pasaje sale de una tabla del documento.
- **Descripción automática de imagen**: el texto lo escribió un modelo al convertir el documento; **no es algo que diga
  el documento**.
- **El documento cambió desde esta consulta**: el pasaje ya no es igual (se reconvirtió); el enlace abre la versión
  actual.
- **Ya no disponible**: el documento ya no está en la búsqueda.

El título de cada fuente abre el [visor](documentos.md#visor) en su sección, con la cita resaltada.

**«Sin coincidencias en este ámbito» no significa que no exista en la organización**: puede estar en documentos fuera
del ámbito, sin convertir o escrito con otras palabras. La respuesta propone reformulaciones (buscar por palabras en
lugar de la frase, usar menos palabras, quitar filtros, incluir versiones históricas o buscar en todos los
convertidos).

### Contar y listar

Los recuentos y listados usan el inventario del [contexto organizado](contexto.md): necesitan que el proyecto tenga
contexto. Un recuento es **exacto**; un listado muestra una página y el total, y las páginas siguientes se recalculan
con las exclusiones de ese momento (el total puede cambiar).

## Ámbito

El ámbito decide sobre qué documentos se consulta y se ve siempre en el formulario:

- **Contexto organizado** (por omisión) o **Todos los convertidos**. El segundo incluye los convertidos que no están
  en el contexto, también los [excluidos en «Revisar clasificación»](contexto.md#excluir-un-documento); los que deja
  fuera una [exclusión del proyecto](escaneo.md#excluir-carpetas) no salen en ninguno. El chat nunca pasa de uno a otro sin que lo elijas.
- **Vigentes** (por omisión) o **Vigentes e históricas**: con «Vigentes», las versiones que el contexto marca como
  sustituidas no se consultan. La vigencia es la que se decide en el contexto, no la versión más alta del nombre.
- **Carpetas**, **Dominios**, **Tipos de material** y **Etiquetas** restringen más; vacíos, valen todos.

Cada consulta guarda su ámbito. Si cambia respecto a la anterior, la consulta lo indica.

### Lo que queda fuera

Cuando no se ha podido consultar todo, el resultado lo dice en **Cobertura parcial**, con el número de documentos por
motivo:

- excluidos del proyecto (las mismas reglas que duplicados, contexto y exportaciones; ver [Escaneo](escaneo.md));
- versiones sustituidas (con «Vigentes»);
- documentos del contexto aún sin convertir, con la conversión fallida, convertidos sin texto, solo con imágenes, sin
  el JSON de la conversión (escanea con
  [«Rehacer salidas perdidas o dañadas»](escaneo.md#salidas-perdidas-o-dañadas)) o demasiado grandes;
- documentos tan largos que solo se buscó en su comienzo (los primeros 2 000 000 caracteres);
- documentos en los que no se sabe si la conversión recogió todas las páginas (convertidos con versiones antiguas o PDF
  cuyo número de páginas no coincide);
- una actualización de la búsqueda en curso.

### Permisos y cambios posteriores

Las consultas guardadas se revisan cada vez que abres la conversación, con los permisos y exclusiones de ese momento:

- una búsqueda cuyas fuentes ya no puedes ver (se excluyó su carpeta o ya no está en el proyecto) se muestra como
  restringida, sin resultados;
- un recuento o listado se restringe entero si cambiaron las exclusiones del proyecto;
- en ambos casos, vuelve a lanzar la consulta.

## Responder con IA

En el editor de la consulta, **Responder con IA** ofrece tres operaciones:

- **Preguntar**: el chat busca los pasajes más relevantes del ámbito, se los envía al modelo y este responde citando
  cada afirmación.
- **Resumir un documento**: recorre el documento por secciones; si el presupuesto no alcanza, el resumen dice qué parte
  cubre.
- **Comparar dos versiones**: calcula las diferencias de texto y pide al modelo que las interprete, atribuyendo cada
  afirmación a su versión.

Antes de enviar, el chat dice cuántos pasajes como mucho saldrán, a qué modelo y si es **local** (servido en la propia
red) o **externo**. La respuesta tarda unos segundos: el turno muestra si está buscando, generando o validando, y
**Detener** lo cancela (lo ya enviado al proveedor puede facturarse igualmente).

Mientras el modelo escribe una respuesta a **Preguntar**, un resumen o una comparación, el turno muestra lo que lleva
escrito, marcado **«Sin verificar»**: son las afirmaciones tal como llegan, sin referencias, antes de comprobar sus
citas. Un resumen largo se hace por partes: lo de las partes ya terminadas sigue a la vista mientras se escribe la
siguiente. Al terminar las sustituye la respuesta validada, que puede tener menos afirmaciones (las que no se pudieron
comprobar se retiran y las repetidas entre partes se unen). Ese borrador solo lo ve el autor de la conversación. Un administrador puede desactivarlo (ajuste **Mostrar la respuesta
mientras se escribe**).

### Cómo leer la respuesta

- Cada afirmación lleva sus referencias (`S1`, `S2`…); al pulsarlas se abre el documento en la cita.
- Las **inferencias** del modelo se marcan como tales, y lo que solo se apoya en una descripción automática de imagen
  lleva «según una descripción automática».
- El servidor comprueba que cada cita existe en un pasaje enviado en ese turno. Una afirmación sin cita válida se
  retira y la respuesta queda **parcial**, con el aviso. Esta comprobación asegura que las referencias son reales, no
  que la afirmación sea cierta: revisa las fuentes.
- Si no hay pasajes relevantes, la respuesta queda «Sin evidencia en este ámbito» y no se llama al modelo. Si la
  pregunta es ambigua, el modelo puede pedir una aclaración.
- Una respuesta no es **completa** si el ámbito tiene documentos sin indexar o truncados, si la búsqueda se está
  actualizando o si se quitaron pasajes de carpetas «sin IA externa».
- Cada respuesta muestra el modelo, su destino y el consumo (medido o estimado). **Copiar**, **Exportar Markdown** y
  **Exportar JSON** incluyen la marca «Generado con IA».

### Cuándo está disponible

El modo IA aparece deshabilitado, con el motivo, hasta que:

1. un administrador configura la tarea **Responder (chat)** en **Administración › IA › Configuración** y elige su
   **Destino del modelo** (Local o Externo);
2. si el destino es externo, un administrador activa **Admite modelos externos** en la tarjeta **Chat con IA** de la
   página del proyecto.

En esa misma tarjeta, el propietario del proyecto puede marcar **Carpetas sin IA externa**: sus pasajes solo se envían
a modelos locales. La decisión se describe en el [ADR-020](../adr/ADR-020-destino-de-la-ia.md).

## Asistentes y plantillas

Desde la 3.11.0, **Asistentes y plantillas** (enlace en la cabecera del chat) guarda consultas que se repiten:

- Una **plantilla de pregunta** es el texto de una pregunta o búsqueda con variables (`{{tema}}`). Al usarla, el chat
  pide el valor de cada variable y el servidor rellena el texto; no lleva indicaciones.
- Un **asistente** añade **indicaciones** para el modelo («responde en tres frases», «céntrate en importes»), una
  operación (preguntar, resumir, comparar o buscar), el formato de la respuesta y, si quieres, un máximo de pasajes.

En el formulario de la consulta, el desplegable **Asistente** (con IA) o **Plantilla de búsqueda** (sin IA) ofrece los
publicados. Al elegir uno, el formulario muestra sus variables: texto, una opción de una lista, un dominio del contexto
o un documento (resumir) o dos versiones (comparar). El turno guarda qué asistente y qué versión se usó y lo muestra en
su cabecera: «Asistente Resumir documento (v1)». **Reintentar** repite el turno con la misma versión.

### Lo que un asistente no puede hacer

- **No amplía nada**: el ámbito, los permisos, las carpetas «sin IA externa» y los límites de la instancia se aplican
  igual. Un máximo de pasajes del asistente solo puede bajar el de la instancia.
- **No cambia las reglas**: sus indicaciones llegan al modelo delimitadas y por debajo de las reglas de la aplicación
  (citar cada afirmación, abstenerse sin evidencia). Si dicen lo contrario, mandan las reglas.
- **No llama a ningún modelo** al editarlo: la **vista previa** solo rellena la plantilla.

### Quién gestiona qué

| | Lo ven | Lo crean y editan |
|---|---|---|
| **Iniciales** (Buscar evidencias, Resumir documento, Comparar versiones) | Todos los miembros | Nadie: son de solo lectura; **Duplicar como personal** crea una copia editable |
| **Personales** | Solo su dueño | Cualquier miembro, los suyos |
| **Del proyecto** | Todos los miembros, cuando están publicados | Editor y propietario del proyecto |

### Versiones

Guardar cambia el **borrador**; **Publicar versión** crea una versión nueva, que ya no cambia. Los turnos guardan la
versión que usaron, así que editar un asistente no altera las respuestas anteriores. Si dos personas editan a la vez,
la segunda recibe «ha cambiado desde que lo abriste» y tiene que volver a abrirlo.

**Archivar** deja de ofrecerlo en el chat sin perder nada; **Desarchivar** lo devuelve. **Borrar** pide confirmación;
si algún turno ya lo usó, no se borra: se archiva y lo dice.

Si se borra un usuario, sus asistentes personales se borran con él; los del proyecto pasan a otro propietario del
proyecto (o, si no queda ninguno, a otro miembro, archivados).

### Importar y exportar

**Exportar JSON** descarga la versión visible en un formato propio (`doc_organize_web.assistant`, versión 1), sin dueño
ni datos del proyecto. **Importar JSON** valida el fichero (como mucho 64 KiB, formato, versión y cada campo; sin HTML)
y lo crea como **borrador personal**: nunca se publica ni se comparte solo.

## La búsqueda del proyecto

El chat y [Buscar en el contenido](documentos.md#buscar-en-el-contenido) usan la misma búsqueda, que se pone al día al
terminar cada escaneo. Si aún no está preparada (proyecto escaneado con una versión anterior), el chat lo avisa y
enlaza a «Buscar en el contenido», donde un editor la prepara con **Actualizar la búsqueda**.

## Ajustes

En **Administración › Ajustes**, sección **Chat documental**:

| Ajuste | Por omisión | Efecto |
|---|---|---|
| Chat documental | Activado | Desactivado, el chat responde «Chat desactivado» en todos los proyectos |
| Retención de conversaciones (días) | 0 | Las conversaciones sin actividad durante ese plazo se borran una vez al día; 0 = no se borran |
| Pasajes por respuesta con IA | 12 | Pasajes que como mucho se envían al modelo en un turno |
| Tokens de contexto por respuesta | 12 000 | Tope del contexto enviado; si el modelo admite menos, manda su ventana |
| Llamadas por turno | 6 | Incluye el reintento de validación y las llamadas de un resumen |
| Tiempo por turno (s) | 180 | Pasado ese tiempo, el turno se detiene |
| Respuestas con IA a la vez por usuario | 2 | Además, solo una en curso por conversación |
| Partes a la vez al resumir y analizar | 1 | De 1 a 4. Con más de 1, un resumen largo puede tardar menos; las llamadas siguen siendo las mismas como mucho |
| Mostrar la respuesta mientras se escribe | Activado | En «Preguntar», resumir y comparar, el texto aparece según llega, marcado «Sin verificar» |
| Reordenar las fuentes con embeddings | Desactivado | En las preguntas con IA, ordena los pasajes también por significado (ver abajo) |
| Pasajes que se reordenan | 60 | Pasajes de la búsqueda que se envían al modelo de embeddings en cada pregunta |

### Partes a la vez

Un documento largo se resume por partes, una llamada al modelo por cada una; un análisis, igual. Con **Partes a la vez al
resumir y analizar** en 2 o más se piden varias al mismo tiempo. El resultado sale en el mismo orden y con las mismas
comprobaciones.

Viene en **1** (de una en una) porque no se ha medido con un proveedor real. Antes de subirlo:

- Con un modelo local en una sola GPU puede no ahorrar nada, o ir peor.
- Un proveedor externo puede rechazar peticiones por exceso; se reintentan, pero gastan llamadas del turno.
- Para comprobarlo, resume el mismo documento largo con 1 y con el valor nuevo, y compara la duración de las dos
  ejecuciones y las respuestas.

### Reordenar las fuentes con embeddings

Activado, cada **pregunta** con IA (no el resumen ni la comparación, que usan el documento entero) toma los pasajes
de la búsqueda y los ordena también por parecido de significado con la pregunta, usando el modelo de la tarea
**embed** (*IA › Conexión*). Así llegan al modelo de respuestas pasajes relevantes que no repiten las palabras de la
pregunta. La búsqueda sin IA no cambia.

Viene **desactivado**: en las mediciones mejoró las fuentes que llegan al modelo en unas consultas y las empeoró en
otras, y añade tiempo a cada pregunta (sobre todo con un modelo de embeddings local en una GPU pequeña). Actívalo si
tus preguntas usan palabras distintas de las de los documentos y compruébalo con tus propias preguntas.

- La tarea **embed** necesita su **destino clasificado**, como la de respuestas. Con destino externo, el proyecto debe
  admitir IA externa, y los pasajes de las carpetas «sin IA externa» no se envían (solo cuentan por la búsqueda).
  Si no se cumple, la respuesta dice «No se reordenaron las fuentes» y no se envía nada.
- Si el modelo de embeddings falla, la respuesta sigue con el orden de la búsqueda y lo avisa.
- Los vectores se guardan en el volumen de datos del proyecto para no volver a pedirlos; se borran con el proyecto.
- El consumo aparece en *IA › Consumo* como tarea **embed**. La respuesta dice «Fuentes reordenadas con embeddings».

Vaciar el histórico de un proyecto o borrarlo borra también sus conversaciones.
