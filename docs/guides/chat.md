# Chat

El **Chat** de cada proyecto sirve para buscar en el contenido de los documentos convertidos, contar documentos y
listarlos, guardando cada consulta en una conversación. Desde la 3.9.0 funciona en modo **«Buscar sin IA»**: ninguna
consulta invoca un modelo, ni para interpretar la pregunta ni para ordenar ni resumir los resultados. Los documentos sí
pueden contener texto que se obtuvo antes, al convertirlos, con OCR o con descripciones automáticas de imágenes.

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
  («fact» encuentra «factura»; «fac», no). Las palabras muy comunes («de», «la», «the») no cuentan.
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
  en el contexto; el chat nunca pasa de uno a otro sin que lo elijas.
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
  el JSON de la conversión (vuelve a escanear) o demasiado grandes;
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

Vaciar el histórico de un proyecto o borrarlo borra también sus conversaciones.
