# Proyectos

Un **proyecto** junta lo que necesita doc_organize para trabajar con un conjunto de documentos:

- **Origen**: una [ubicación](ubicaciones.md) de origen y una o varias de sus carpetas. Solo se lee.
- **Destino**: una carpeta **propia del proyecto** dentro de una ubicación de destino con lectura y escritura. Ahí se
  escriben las salidas (Markdown, JSON, imágenes, duplicados, sitio de contexto).
- **Miembros**: quién puede verlo y qué puede hacer.

En la ficha y en la lista de proyectos (3.4.0), el nombre de cada ubicación enlaza a su ficha en
[Ubicaciones](ubicaciones.md) y debajo va la **ruta completa** de cada carpeta: la «Ruta para mostrar» de la ubicación
más la subcarpeta, con el separador de esa ruta (`\\nas\expedientes\2024`), y un botón para **copiarla** y pegarla en
el Explorador. Si la ubicación no tiene «Ruta para mostrar», solo se ve la subcarpeta. Escanear la muestra también.

La caché y el historial de doc_organize no van al destino (que puede ser una carpeta de red): la aplicación los guarda
en su propio disco.

## Crear un proyecto

**Proyectos → Nuevo proyecto** (con el permiso «Crear proyectos», que tiene el rol «Usuario»; quien lo crea queda como
**propietario**):

1. Nombre y, si quieres, una descripción.
2. **Ubicación de origen** y sus carpetas: navega y pulsa «Elegir esta carpeta» en cada una (hasta 20). Una carpeta no
   puede estar dentro de otra de la lista: cada documento se convierte a una ruta que depende de su carpeta
   ([Escaneo](escaneo.md)).
3. **Ubicación de destino** y la carpeta de salidas, de una de estas formas:
    - **Crear carpeta nueva**: elige dónde y escribe el nombre. No puede existir ya.
    - **Usar una carpeta vacía**: tiene que estar vacía y no puede ser la raíz de la ubicación. Si la ubicación está
      vacía y no tiene subcarpetas, elige **Crear carpeta nueva** (la carpeta se crea dentro de la raíz).

La carpeta de salidas pasa a **pertenecer al proyecto**: vaciar o borrar el proyecto puede borrar todo su contenido,
por eso no se acepta una carpeta con ficheros. Tampoco puede estar dentro del origen (ni contenerlo) ni coincidir con
la de otro proyecto.

## Roles

| Rol | Puede |
|---|---|
| Lector | Ver el proyecto, sus miembros, sus ejecuciones, sus [documentos](documentos.md) y los errores de escaneo, buscar en el contenido, exportar y descargar sus ficheros |
| Editor | Lo anterior, escanear, actualizar la búsqueda, buscar [duplicados](duplicados.md) y copiarlos, construir el [contexto](contexto.md) y cancelar sus ejecuciones |
| Propietario | Todo: editar el proyecto y sus carpetas de origen (y excluir subcarpetas), gestionar miembros, cancelar cualquier ejecución, forzar la reconversión, mover duplicados fuera del origen, mover, vaciar y borrar |

Quien tiene el permiso «Todos los proyectos» (el rol «Administrador» y el administrador de la instancia) ve todos los
proyectos del tenant y actúa como propietario ([Tenants y roles](tenants_y_roles.md)). Un proyecto del que no eres
miembro no aparece y su enlace responde «Proyecto no encontrado».

**Miembros**: el propietario busca a un usuario activo (al menos dos letras), elige el rol y pulsa «Añadir». Siempre
queda al menos un propietario.

## Editar

«Editar» cambia el nombre, la descripción, «Guardar el propietario de cada fichero»
([Usuarios y sesiones](usuarios_y_sesiones.md#propietario-de-los-ficheros)), el
[nombre de las salidas](#nombre-de-las-salidas) y
[cómo se buscan las palabras clave](#palabras-clave-del-catálogo). **Cambiar el nombre no renombra la carpeta
de salidas.** Las carpetas de origen se añaden y se quitan desde la pantalla de **Escanear**, sin ejecuciones en
marcha.

La tarjeta «Contexto e IA del proyecto» (propietarios y editores) tiene la redacción de credenciales, las versiones de
un documento y la clasificación semántica ([Contexto](contexto.md)).

### Nombre de las salidas

Con **Conservar la extensión en el nombre de las salidas** (3.19.0), `acta.pdf` se convierte en `acta.pdf.md` y
`acta.docx` en `acta.docx.md`. Sin él, los dos irían a `acta.md`: solo se convierte uno y el otro queda como error.

- Está activado en los proyectos nuevos y desactivado en los anteriores a la 3.19.0. Lo cambia el propietario.
- **Lo ya convertido no cambia de nombre.** Las carpetas ya escaneadas siguen con el que tienen, también para los
  documentos nuevos, hasta que uses [«Forzar reconversión»](escaneo.md#forzar-reconversión). Mientras tanto, la página
  del proyecto muestra un aviso al propietario. Las carpetas que se escanean por primera vez usan ya el ajuste.
- Al forzar cambian las rutas de las salidas: los enlaces guardados a documentos convertidos dejan de valer, y el
  contexto hay que reconstruirlo.

### Palabras clave del catálogo

**Buscar las palabras clave del catálogo** (3.20.0) decide cómo asignan las reglas el dominio y el tipo de material:

- **También dentro de otras palabras**: `acta` se encuentra en «contacta». Es la forma de siempre, y la de todos los
  proyectos, también los nuevos, mientras el propietario no la cambie.
- **Solo palabras y frases completas**: `acta` no se encuentra en «contacta», pero `riesgo` tampoco en «riesgos».

Se aplica en la siguiente construcción del contexto. Antes de reconstruir, compara las dos en
[Calidad](contexto.md#calidad). Más detalle en
[Taxonomías](taxonomias.md#dentro-de-otras-palabras-o-completas).

## Mover, vaciar y borrar (zona de peligro)

Solo propietarios, y solo si no hay otra ejecución en marcha en el proyecto. Las tres siguen los mismos pasos:

1. **Ver vista previa**: se lanza una ejecución que **no cambia nada** y cuenta lo que se tocará (ficheros y tamaño).
2. Si estás de acuerdo, **escribe el nombre del proyecto** y confirma. La vista previa vale 15 minutos; si cambias las
   opciones o el proyecto cambia entretanto, hay que repetirla.

| Operación | Qué hace |
|---|---|
| **Mover salidas** | Lleva la carpeta de salidas a una carpeta nueva de otra ubicación de destino (o de la misma). En el mismo disco es instantáneo; entre ubicaciones distintas se copia y después se borra la carpeta anterior. Si la copia falla o la cancelas, se deshace y el proyecto no cambia |
| **Vaciar histórico** | Borra las salidas (también el manifiesto de taxonomía, que antes se guarda como [versión](contexto.md#versiones-del-manifiesto)) y la caché; el proyecto, sus miembros y su configuración se conservan, listo para volver a procesar desde cero |
| **Borrar proyecto** | El proyecto desaparece de la lista y su caché se borra. Con «Borrar también la carpeta de salidas» se borra esa carpeta; si no, se queda en el destino. El historial de ejecuciones se conserva. Desde la 2.3.1 suelta sus ubicaciones de origen y destino, que ya se pueden borrar o pasar a otro tenant |

Todas quedan en la auditoría con quién, cuándo y cuántos ficheros.

## Probar el motor

«Probar el motor» (solo el administrador de la instancia) lanza una ejecución de prueba (cinco pasos de un segundo) que no toca los
documentos: sirve para comprobar que el worker está en marcha y ver el progreso en vivo. Para convertir documentos,
**Escanear** ([Escaneo](escaneo.md)).
