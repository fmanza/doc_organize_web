# Contexto

La pantalla **Contexto** (botón «Contexto» del proyecto) convierte los documentos del proyecto en una biblioteca
ordenada y consultable: clasifica cada documento en los **ejes** de una taxonomía, copia los documentos a una **carpeta
reorganizada** (`organizado/<dominio>/<tipo>/<documento>/`) y genera un **sitio** navegable. Todo se escribe en la
carpeta del proyecto, en la ubicación de destino: los originales y las conversiones no cambian.

No hace falta IA ni escribir ficheros para empezar: elige «Por carpetas» y construye. Para clasificar con un catálogo
propio, cómo diseñarlo y ejemplos completos, consulta [Taxonomías](taxonomias.md).

Por ejemplo, `Factura_servicios.pdf` podría recibir el dominio **Finanzas**, el tipo **Factura** y la etiqueta
**IVA**. Su copia quedaría en `organizado/finanzas/factura/Factura_servicios/`; la etiqueta IVA sirve para filtrar,
sin crear otra carpeta. Sin taxonomía, el segundo nivel es el formato del fichero. Es un ejemplo de resultado, no una
asignación garantizada: depende del catálogo, del contenido y de las opciones elegidas.

Necesita que el proyecto esté [escaneado](escaneo.md): solo entran los documentos convertidos con éxito cuyo original
sigue en el origen. Los que se movieron a `duplicados` (con su conversión) o se borraron desde el último escaneo no
entran, y el resultado los cuenta en «Originales que ya no están».

## Conceptos

| Concepto | Qué es | Ejemplo |
|---|---|---|
| **Contexto** | El resultado de organizar los documentos del proyecto: clasificación, carpeta reorganizada y sitio | La biblioteca de documentación de una empresa |
| **Taxonomía** | El catálogo de ejes y valores permitidos para clasificar. Es una plantilla o el manifiesto del proyecto | Finanzas, Personal y Comercial; Factura y Contrato |
| **Eje** | Una pregunta que se hace a cada documento | «¿De qué área trata?», «¿Qué clase de documento es?» |
| **Dominio** | El eje del área temática; decide la primera carpeta | Finanzas |
| **Tipo de material** | El eje de la función del documento (no su formato PDF, Word o Excel); decide la subcarpeta | Factura, procedimiento o acta |
| **Etiqueta** | El valor de cualquier otro eje: permite filtrar sin crear carpetas | Impuestos: IVA |
| **Plantilla** | Una taxonomía compartida por varios proyectos; la gestionan los administradores | [Plantillas de taxonomía](plantillas_taxonomia.md) |
| **Manifiesto** | La taxonomía propia del proyecto, en el fichero `taxonomy_manifest.md` | Una plantilla adaptada al proyecto |
| **Perfil** | Texto para la IA: contexto, reglas de desempate, glosario y ejemplos. No influye en las reglas | Qué significa una sigla y cómo resolver una duda |
| **Construir / reconstruir** | Aplicar la configuración guardada y generar un contexto nuevo | Volver a organizar tras añadir documentos |

## Para empezar

1. Escanea el proyecto y comprueba que los documentos se han convertido.
2. En **Taxonomía**, elige cómo clasificarlos: carpetas actuales, lista de dominios, plantilla o manifiesto propio.
3. En **Construir**, revisa la carpeta de salida, el umbral y si quieres generar el sitio; pulsa **Construir**.
4. Consulta **Resultado** y corrige los casos dudosos en **Revisar**. Reconstruye para aplicar las decisiones.
5. Usa **Calidad** si quieres medir los aciertos y **Entregar** para consultar o descargar el resultado.

**Guardar una configuración no reconstruye el contexto.** Hasta la siguiente construcción, Resultado y el sitio
siguen mostrando la clasificación anterior. La vista previa del prompt y las propuestas de IA tampoco aplican cambios.

## Los pasos

La pantalla sigue el orden de trabajo. Una cabecera común, también en Revisar, Calidad y el sitio, muestra el estado
del contexto, el aviso si está desactualizado y los pasos:

| Paso | Qué se hace |
|---|---|
| **1. Taxonomía** | Cómo se clasifican los documentos: catálogo, plantilla o [manifiesto](#manifiesto-del-proyecto), y el [perfil del proyecto](#perfil-del-proyecto-y-vista-previa-del-prompt) |
| **2. Construir** | Carpeta, umbral, sitio e IA; «Construir» o «Reconstruir» |
| **3. Resultado** | Resumen, dominios y documentos, versiones de un documento y «Borrar contexto» |
| **4. Revisar** | [Revisar clasificación](#revisar-clasificación) y decisiones |
| **5. Calidad** | [Medir los aciertos](#calidad) y comparar configuraciones |
| **6. Entregar** | [Sitio](#sitio) y [entregas](#entregas) |
| **Historial** | [Historial](#historial) de las construcciones |

- Sin contexto, la página se abre en «Taxonomía» y los pasos 3 a 6 están desactivados. Con contexto, se abre en
  «Resultado».
- «Construir» solo lo ven los editores y propietarios con el destino de lectura y escritura. Los demás ven la
  taxonomía en solo lectura.
- Cada paso tiene su dirección (`…/context?paso=construir`, por ejemplo).
- Cambiar de paso no pierde nada de lo que no esté guardado. Salir de la página con cambios sin guardar en el
  manifiesto o en el perfil pide confirmación.

## Taxonomía

En el paso **Taxonomía**, los editores y propietarios eligen el **catálogo**:

| Grupo | Catálogo | Qué hace | Cuándo usarlo |
|---|---|---|---|
| Sin taxonomía | **Por carpetas** | Un dominio por cada carpeta: cada documento va al de la carpeta que lo contiene (los de la raíz, al de la carpeta escaneada). No lee el contenido | Las carpetas ya son temáticas; primer contexto rápido |
| Sin taxonomía | **Lista de dominios** | Solo los dominios que escribas, un eje. Cada dominio puntúa por las palabras de su nombre en el texto | Pocas áreas claras, sin tipos ni etiquetas |
| Con taxonomía | **Plantilla** | Los ejes de una [plantilla](plantillas_taxonomia.md): dominio, tipo de material y los que solo etiquetan | Un catálogo común que ya encaja con el proyecto |
| Con taxonomía | **Manifiesto del proyecto** | Los ejes del [manifiesto](#manifiesto-del-proyecto) del proyecto | Un vocabulario propio, o una plantilla adaptada |

Con «Plantilla», **Comprobar plantilla** mide por reglas cómo clasificaría la plantilla elegida los documentos del
proyecto, sin copiarla ([cómo leerlo](taxonomias.md#comprobar-antes-de-construir)), y **Personalizar para este
proyecto** la copia al manifiesto y cambia al catálogo «Manifiesto del proyecto». Cambiar de catálogo, en cambio, no
copia nada. «Siguiente: Construir» lleva al paso siguiente.

| | Por carpetas | Plantilla o manifiesto |
|---|---|---|
| Dominios | Uno por carpeta (nombre de la carpeta inmediata) | Lista cerrada del catálogo |
| Ejes | Dominio | Dominio, tipo de material y los que solo etiquetan |
| Asignación | Por carpeta, sin puntuación | [Reglas](taxonomias.md#cómo-puntúan-las-reglas) con umbral, eje por eje; lo que queda vacío, con semántica o IA si se activan |
| Dominios nuevos | Sí, uno por carpeta | No |
| Estado | Borrador | Confirmado |
| Decisiones de «Revisar» | No se aplican | Se aplican |

Con «Por carpetas» solo quedan sin clasificar los documentos que no están bien convertidos o cuya carpeta no tiene
letras ni números.

### Manifiesto del proyecto

El **manifiesto de taxonomía** (`taxonomy_manifest.md` en la carpeta del proyecto) es el catálogo propio del proyecto.
Tiene el mismo formato que una plantilla: una configuración YAML con los ejes y sus valores y, después, el perfil para
la IA. El formato, cómo escribirlo para que las reglas funcionen y ejemplos completos están en
[Taxonomías](taxonomias.md).

**Solo se usa al construir con el catálogo «Manifiesto del proyecto»**, y su bloque solo aparece al elegir ese
catálogo (el borrador sin guardar se conserva si cambias de catálogo y vuelves). Quien no construye (lectores, o
destino de solo lectura) lo ve si el contexto se construyó con él y, si no, con el enlace «Ver el manifiesto del
proyecto».

El bloque sigue el orden de trabajo: estado del manifiesto → **Crear o mejorar con IA** (abierto si aún no hay
manifiesto y plegado si lo hay) → editor → «Comprobar manifiesto» y «Guardar manifiesto» → versiones → «Borrar
manifiesto».

Hay cuatro formas de partir de algo:

- **Escribirlo** en el editor, por ejemplo a partir de un [ejemplo](taxonomias.md#ejemplos).
- **Partir de una plantilla**: «Personalizar para este proyecto» copia su Markdown al editor. No se guarda hasta que
  pulses «Guardar manifiesto»; «Deshacer» vuelve a lo que había. Es una copia: si la plantilla cambia después, el
  manifiesto no, y el contexto construido con él dice «Manifiesto del proyecto», no el nombre de la plantilla.
- **Pedir un borrador a la IA** («Pedir borrador»): propone uno a partir de una muestra de documentos y lo carga en el
  editor sin guardarlo ([borrador de manifiesto](ia.md#borrador-de-manifiesto)).
- **Diseñar taxonomía con IA (agente)**: un agente (fila «Agentes» de «Modelos por funcionalidad») explora los
  documentos y propone cambios pequeños, que comprueba con las reglas contra todos los documentos, siguiendo tus
  indicaciones si las das. «Partir de» elige su punto de partida: el manifiesto, una plantilla o «Desde cero» (una
  taxonomía nueva). El «Tope de pasos» limita las llamadas al modelo. Al terminar enseña si mejora el de partida en
  todos los ejes (cobertura y conflictos por eje, antes y después), su justificación y el coste. «Cargar la propuesta en el editor»
  la pone en el editor; si un borrador anterior era mejor, «Cargar el mejor borrador comprobado»; si no termina (tope
  o cancelación), se puede cargar su último borrador. Quien gestiona las plantillas puede «Guardar como plantilla…».
  El texto de los documentos sale hacia el servicio de IA y queda en la auditoría.

Si el editor ya tiene otro texto, cualquiera de ellas pide confirmación antes de sustituirlo. Ni el borrador ni el
agente guardan nada.

**Comprobar manifiesto** clasifica por reglas, sin IA, todos los documentos convertidos con el texto del editor
(aunque no esté guardado) y da por eje la cobertura, los conflictos y las entradas vacías, con el detalle de cada eje:
los documentos empatados y sus términos, los que se quedan sin valor por poco y las palabras clave que sobran. Cómo
leerlo: [Comprobar antes de construir](taxonomias.md#comprobar-antes-de-construir).

**Guardar manifiesto** lo valida y avisa de las claves que no se usan y de los ejes implícitos del formato antiguo.
No se puede guardar mientras haya otra escritura en el proyecto (un escaneo, otra construcción…). «Construir» usa el
manifiesto **guardado**: con cambios sin guardar y este catálogo, «Construir» se desactiva hasta que guardes.

Si dos personas lo cambian a la vez (o alguien lo edita en la carpeta compartida), la segunda recibe «Otro usuario lo
ha cambiado: recarga para ver su versión»: la página vuelve a leerlo y conserva tu borrador.

### Versiones del manifiesto

Cada cambio del manifiesto guarda antes **lo que había**, para poder deshacerlo: al guardar, al borrar, al restaurar
una versión y al [vaciar el histórico](proyectos.md) del proyecto. Se conservan las **5 últimas** por proyecto.

- **Restaurar la versión anterior** recupera la más reciente, con confirmación. El texto actual se guarda a su vez como
  versión: restaurar también se puede deshacer. Funciona tras recargar la página, así que deshace una copia de
  plantilla ya guardada.
- **Versiones** lista fecha, quién hizo el cambio, qué cambio fue y el catálogo de cada una. «Ver» muestra su texto;
  «Restaurar» la recupera. Una versión «Sin manifiesto» borra el manifiesto al restaurarla; una «No válida» no se
  restaura: «Cargar en el editor» la lleva al editor para arreglarla.
- **Borrar manifiesto** lo borra, con confirmación; se puede recuperar desde «Versiones».

Restaurar o borrar no cambia el contexto ya construido: si se construyó con el manifiesto antes del último cambio, la
página avisa de que hay que reconstruir.

Las versiones viven en la base de datos de la aplicación (`config.db`) y viajan en sus copias de seguridad; restaurar
una copia trae las versiones de ese momento, que pueden no coincidir con el manifiesto actual del destino.

### Perfil del proyecto y vista previa del prompt

El **perfil** es lo que el modelo debe saber del proyecto al clasificar con IA: contexto, reglas de desempate,
glosario y ejemplos, cada uno en su sección. Solo lo lee la IA: no cambia lo que hacen las reglas ni la semántica.

- El de la **plantilla** o el **manifiesto** va en su cuerpo, tras la configuración; el de una plantilla lo editan
  quienes gestionan plantillas.
- El **perfil del proyecto** (tarjeta «Perfil del proyecto») se guarda en `.doc_organize/profile.md` de la carpeta del
  proyecto y se **añade** detrás del de la plantilla o el manifiesto. Se usa con **cualquier** catálogo, al clasificar
  y al describir con IA. Lo pueden cambiar el propietario y los editores, con el destino de lectura y escritura; queda
  en la auditoría sin el texto.
- **Vista previa del prompt** muestra lo que recibiría el modelo (instrucciones, perfil compuesto y catálogo con sus
  descripciones) con la plantilla elegida o el manifiesto, y con el perfil que hay en el editor aunque no esté guardado.
  **No llama al modelo** ni gasta nada. El editor de plantillas tiene la misma vista previa, con el perfil de la
  plantilla solo.
- Se envían como mucho 8000 caracteres y 20 ejemplos del perfil compuesto.

La tarjeta «Perfil del proyecto» se muestra según el catálogo:

| Catálogo | Perfil del proyecto |
|---|---|
| Plantilla | Siempre: es la forma de añadir lo propio del proyecto a una plantilla, que no se edita desde el proyecto |
| Por carpetas, Lista de dominios | Si hay IA configurada (clasificar o describir) o si ya existe; no hay perfil de taxonomía, así que es todo lo que recibe la IA |
| Manifiesto del proyecto | No se muestra: el perfil va en el cuerpo del manifiesto. Si ya existe un perfil aparte, sale un aviso con «Ver el perfil» y «Copiar al cuerpo del manifiesto», que lo añade al final del borrador sin guardar nada. Después de guardar el manifiesto, borra el perfil aparte para tenerlo en un solo sitio |

## Construir

El paso **Construir** dice con qué taxonomía se va a construir («Cambiar» vuelve al paso 1). Allí se elige:

- **Carpeta reorganizada** (`organizado` por defecto), solo la primera vez. Para cambiarla, borra antes el contexto.
  No puede ser una carpeta que ya use el proyecto (`Conversión`, `duplicados`, `site`…).
- **Umbral de clasificación**: la puntuación mínima, entre 0 y 1, para aceptar un valor de las reglas. No es un
  porcentaje de aciertos: subirlo exige más evidencia y deja más documentos sin clasificar; bajarlo acepta más
  asignaciones, incluidas posibles equivocaciones. No afecta a «Por carpetas», donde todo documento con carpeta puntúa
  1,0.
- **Palabras clave**: la página dice si las reglas las buscan también dentro de otras palabras o solo completas. Es un
  [ajuste del proyecto](proyectos.md#palabras-clave-del-catálogo) que cambia el propietario.
- **Construir el sitio**: si lo desmarcas, se borra el sitio anterior.
- **IA**, si un administrador la ha configurado: [clasificar con IA](ia.md#clasificar-con-ia) y
  [completar descripciones](ia.md#completar-descripciones-con-ia). En «Qué se envía a la IA»:
    - **Lo que las reglas no clasifican**: solo los documentos sin dominio o sin tipo de material.
    - **También los ejes vacíos**: además, los documentos con algún eje de etiqueta vacío.
    - **Todos los documentos**: la IA decide el dominio y el tipo de todos y sustituye lo de las reglas, respetando las
      decisiones humanas. Su casilla **También los ejes de etiqueta vacíos** amplía esa misma llamada a las etiquetas
      pendientes.

**Construir** es una [ejecución](ejecuciones.md) con varias fases: reunir documentos, clasificar, copiar a la carpeta
reorganizada y construir el sitio. Reconstruir sustituye el contexto anterior.

**Solo se copia lo que cambió**: la web compara el tamaño y la fecha de cada copia con los de su origen y conserva las que
coinciden. Un origen que cambie sin cambiar de tamaño ni de fecha no se detecta: para copiarlo todo de nuevo,
[borra el contexto](#borrar-el-contexto) y construye. Desde la 3.23.0 también
se ahorra la copia con el destino en una carpeta de Windows montada en Docker Desktop, que guarda las fechas sin fracciones
de segundo. No se ha medido en carpetas de red: si alguna guarda las fechas con otra precisión, se copia todo cada vez.

**Se puede cancelar** mientras reúne, clasifica (también en la fase semántica) y copia, no mientras construye el sitio y guarda. Al cancelar siguen el
contexto y el sitio anteriores, pero la carpeta reorganizada puede quedar con copias nuevas y antiguas, también de algún
documento que acabas de excluir. Cada documento queda entero, y la construcción siguiente lo pone todo al día.

El resultado de la ejecución dice cuántos documentos quedaron fuera por una exclusión, en cuántos de ellos cambió el
original, cuántos estaban en el contexto anterior y ya no, y a cuáles no se les puede leer el `.json` de su conversión
(la lista muestra como mucho 100).

Cada documento se clasifica en este orden:

1. Las **reglas**: palabras del catálogo en el nombre y el texto ([cómo puntúan](taxonomias.md#cómo-puntúan-las-reglas)).
2. Las **decisiones** de personas (de [Revisar clasificación](#revisar-clasificación)), con plantilla o manifiesto:
   sustituyen lo de las reglas en los ejes decididos y nada posterior las cambia.
3. La **semántica**, si el proyecto la activa: solo rellena lo que sigue vacío.
4. La **IA**, si se pide: rellena lo que sigue vacío o, con «Todos los documentos», decide el dominio y el tipo de
   todos.

Con plantilla o manifiesto, un documento puede quedar en una carpeta `sin-clasificar` en uno de los ejes: sigue
formando parte del resultado. Es distinto de un documento excluido por conversión incompleta.

Los ajustes del proyecto que afectan a la construcción están en **Contexto e IA del proyecto** (página del proyecto;
propietario o editor): [versiones de un documento](#versiones-de-un-documento), agrupar versiones entre formatos,
[clasificación semántica](#clasificación-semántica) y su similitud mínima, y redacción de credenciales. Se aplican al
reconstruir.

### Clasificación semántica

Con «Clasificación semántica» activada en «Contexto e IA del proyecto» (desactivada por defecto), cada construcción
rellena, **antes de la IA**, los ejes que las reglas y las decisiones dejaron vacíos comparando el texto de cada
documento con el nombre, la descripción y las palabras clave de cada valor (embeddings). Los valores que asigna llevan
la marca «Semántica» y la «Similitud mínima» (0,75 por defecto) decide cuándo se asigna. Con la IA activada, además,
los documentos parecidos ya clasificados con fiabilidad le sirven de ejemplo.

Necesita la IA configurada (fila «Embeddings (semántica)» de «Modelos por funcionalidad»; sin modelo propio, el alias
`doc-organize-embed`): si no lo está, la construcción se hace sin semántica y lo avisa. El texto de los documentos sale
hacia el servicio de embeddings (redactado si la redacción está activada). Los vectores se guardan en
`.doc_organize/embeddings/` de la carpeta del proyecto: reconstruir no vuelve a pedir los que no han cambiado, y borrar
el contexto no los borra. El resultado de la construcción dice cuántos textos se embebieron, cuántos salieron del
índice y cuántos documentos recibieron algún valor.

## Resultado

El paso **Resultado** muestra los dominios con sus documentos y los **sin clasificar**, paginados. Cada documento
enlaza a su conversión en el [visor](documentos.md#visor) y muestra sus valores como insignias. Las que no salen de
las reglas llevan quién las puso: **IA**, **Semántica** o **Persona** (una decisión).

Hay dos avisos posibles:

- **No copiados**: documentos que no se pudieron copiar. Por ejemplo, el original, su Markdown o sus imágenes pasan por
  un enlace simbólico: doc_organize nunca copia lo que hay al otro lado de un enlace. El resto se copia igual.
- **Sin sitio**: no se pidió o falló (por ejemplo, superó el tiempo máximo de `DOW_CONTEXT_SITE_TIMEOUT_SECONDS`, 600 s
  por defecto). La ejecución dice por qué.

El resumen indica con qué versión de doc_organize se construyó y qué modelos de IA se usaron. Un contexto construido
con una versión anterior de la aplicación puede no tener algunos de los datos de este apartado (metadatos, motivo de
los sin clasificar, huella de los originales, cita de la IA): reconstrúyelo.

### Cómo se clasificó cada documento

Cada documento clasificado muestra:

- **Autor**, **descripción** y **palabras clave** que declara el propio fichero (propiedades del PDF u Office).
    - Si el documento no las declara y se activó [completar con IA](ia.md#completar-descripciones-con-ia), las
      rellena la IA y llevan la marca **IA**.
    - El autor nunca lo pone la IA.
- **Idioma**, detectado en el texto convertido. Si no es seguro, no se muestra.
- **Cómo se clasificó** (plegable):
    - el dominio que propusieron las reglas y su confianza, y la confianza del tipo de material;
    - si se preguntó a la IA, su propuesta, su confianza, su motivo y su **cita** del documento, con el aviso «Cita no
      encontrada» si no aparece en el texto enviado (su confianza queda bajo el umbral y conviene revisarlo);
    - el **prompt y el modelo** con los que se clasificó.

    «No aplicada» marca una propuesta de la IA que no se usó, porque las reglas ya habían decidido ese eje.

### Filtros

La tabla empieza en **Todos los dominios**, así que los filtros buscan en todo el contexto; elegir un dominio los
limita a él. Se puede filtrar por:

- **Idioma** (código de dos letras, como `es`), **palabra clave** (alguna la contiene) o **La IA propuso otro**. La
  búsqueda también mira el autor y la descripción.
- **Cada eje** (salvo el dominio, que se elige en la tabla), con el número de documentos de cada valor **entre los
  filtrados** (el dominio elegido y los demás filtros, salvo el del propio eje), para ver cuántos saldrían al añadir
  otro valor. Valores del mismo eje se combinan con O («Marco A o Marco B») y ejes distintos con Y. Como mucho 20
  valores a la vez.

Con algún filtro activo, la columna de documentos de cada dominio dice cuántos cumplen los filtros («3 de 57»), el
total dice dónde se busca («12 documentos de «Todos los dominios» con estos filtros») y **Quitar filtros** los borra
todos. Con un contexto construido con «Todos los documentos» (la IA decide siempre el dominio), **La IA propuso otro**
sale vacío: no puede haber desacuerdo con lo aplicado.

### Sin clasificar y su motivo

En **Sin clasificar**, la columna **Motivo** dice por qué cada documento se quedó fuera:

- **Conversión incompleta**: la conversión falló, o su Markdown o su JSON falta o no se puede leer. Si falló, vuelve a
  escanear la carpeta. Si es el fichero el que falta o está dañado, un escaneo normal no lo vuelve a crear: escanea con
  [«Rehacer salidas perdidas o dañadas»](escaneo.md#salidas-perdidas-o-dañadas), que convierte solo esos documentos.
- **Por debajo del umbral**: las reglas no llegaron al umbral y la IA (si se usó) no le asignó dominio. «Cómo se
  clasificó» muestra el dominio que propusieron las reglas y con qué confianza: bajar el umbral o ajustar las palabras
  clave puede bastar.

Los sin clasificar muestran también su autor, descripción, palabras clave e idioma (la IA no los completa).

### ¿Está al día?

Cada escaneo (y cada construcción) compara el contexto con la caché: si un original **cambió**, si hay documentos
**nuevos** convertidos que el contexto no tiene, si alguno **ya no está**, o si el sitio es anterior a la última
construcción, la página lo avisa con los recuentos, unos ejemplos e «Ir a reconstruir». No se leen los originales: la
comparación usa la huella que guarda la caché del escaneo, así que solo es tan reciente como el último escaneo.

### Versiones de un documento

Los documentos con marcador de versión en el nombre (`v1.2`, `rev2`, `versión 3`, `ed. 2`; las fechas no cuentan), en
la misma carpeta, con la misma extensión y el resto del nombre igual, son **versiones** del mismo documento. Qué hacer
con ellas se elige en «Contexto e IA del proyecto»:

- **Marcar la vigente** (por defecto): todas entran en el contexto y las antiguas llevan la insignia «Versión
  antigua»; «Solo vigentes» las oculta de la lista.
- **Solo la vigente**: las antiguas quedan fuera del contexto (la tarjeta «Versiones de un documento» las lista) y el
  historial lo anota como «Versión antigua», no como documento que sale.
- **Todas, sin marcar**: no se agrupan.

La vigente es la versión más alta, salvo que una persona elija otra con «Marcar como vigente» (en la tarjeta de
versiones o en «Revisar clasificación»), que se guarda como decisión y se aplica al reconstruir.

**Agrupar versiones aunque cambie el formato** (debajo del modo de versiones; desactivado por defecto): con la
casilla, `Manual_v2.docx` y `Manual_v3.pdf` también son versiones del mismo documento. La misma versión en varios
formatos (`Manual_v3.docx` y `Manual_v3.pdf`) es vigente entera: «Solo la vigente» no deja fuera ninguno de los dos.
Actívala solo si en el proyecto el mismo nombre en otro formato es el mismo documento (no, por ejemplo, unos datos en
Excel y su informe en PDF).

### Borrar el contexto

Solo los propietarios, con el destino de lectura y escritura, y en dos pasos como el resto de operaciones que borran
ficheros:

1. Vista previa: cuántos ficheros y cuánto ocupan.
2. Escribir el nombre del proyecto y confirmar.

Se borran la carpeta reorganizada, el sitio, `context.json` y `domains/`. Las conversiones, los originales, el
manifiesto y el [historial](#historial) se conservan.

Si una construcción se interrumpe (por ejemplo, porque se reinicia el worker) después de escribir en el destino y
antes de guardar el contexto, la página dice que no hay contexto pero en la carpeta del proyecto quedan `context.json`
y la carpeta reorganizada. La página lo detecta y avisa «Hay un contexto a medio guardar», con **Ir a Construir** (la
construcción reutiliza esa carpeta y sustituye lo que hay) y **Borrar contexto** (propietarios, con el destino de
lectura y escritura). Construir de nuevo aprovecha la caché de IA de lo que ya se había clasificado o descrito.

Vaciar el histórico del proyecto también borra el contexto, su historial y el manifiesto (este se puede restaurar
desde [Versiones](#versiones-del-manifiesto)).

## Revisar clasificación

«Revisar clasificación» (paso «4. Revisar») lista lo que conviene mirar tras la última construcción, de lo más urgente
a lo menos: decisiones desfasadas, documentos sin clasificar, reglas e IA que no coinciden en el dominio, citas de la
IA no encontradas en el texto, valores con confianza baja, versiones cuya vigente no se ha confirmado y decisiones de
documentos que ya no están.

Se filtra por **motivo** y por **nombre**: el buscador mira el título, la carpeta y la ruta del documento (también la
clave de una decisión sin documento). El total y el número de cada motivo del desplegable cuentan solo lo que coincide
con la búsqueda.

Sobre cada documento, el propietario y los editores (con el destino de lectura y escritura) pueden **decidir**:

- **Confirmar** la clasificación que tiene (todos sus ejes).
- **Cambiar…** los valores de un eje, solo entre los del catálogo (uno en el dominio y el tipo de material).
- **Excluir** el documento del contexto, con un motivo opcional ([hasta dónde llega](#excluir-un-documento)).
- **Marcar como vigente** una versión de un grupo de versiones.

Las decisiones se guardan en `.doc_organize/decisions.json` de la carpeta del proyecto, con quién decidió y cuándo, y
quedan en la auditoría. Se aplican en la **siguiente construcción**, sobre lo que dieron las reglas y antes de la
semántica y la IA, que no las cambian (en el contexto aparecen con la marca «Persona»). Si el original cambia, la
decisión deja de aplicarse y vuelve a la cola como «Decisión desfasada», salvo la de excluir; si el documento desaparece o el valor ya no está en el catálogo, la tarjeta
«Decisiones» lo avisa. «Revocar» la retira (pasa al historial). Las decisiones solo se aplican con plantilla o
manifiesto.

Si `decisions.json` está dañado, la página lo dice y no se construye el contexto: hacerlo sin las decisiones recuperaría
los documentos excluidos. Restaura el fichero desde una copia; el contexto anterior no cambia.

### Excluir un documento

Un documento excluido queda fuera del contexto **hasta que se revoque la decisión, aunque cambie el original**. Cuando
cambia, la cola lo muestra como «Excluido, el original cambió»: «Mantener excluido» confirma la exclusión para el
original nuevo, y «Revocar», en la tarjeta «Decisiones», lo devuelve al contexto en la siguiente construcción.

Antes de la 3.20.0 un documento excluido volvía al contexto al cambiar su original. Si hay alguno así, «Construir» y la
tarjeta «Decisiones» dicen cuántos quedarán fuera otra vez al reconstruir. Si quieres alguno dentro, revoca antes su
decisión.

Esta exclusión solo afecta al contexto. El chat y la búsqueda con el ámbito **«Todos los convertidos» no miran estas
decisiones** y siguen encontrando el documento. Para que no salga en ningún sitio, usa las
[exclusiones del proyecto](escaneo.md#excluir-carpetas).

### Propuestas del revisor

La tarjeta **Propuestas del revisor (IA)** pide a un agente (fila «Agentes» de «Modelos por funcionalidad») que repase
los primeros documentos de la cola (20 por defecto, hasta 100) y proponga una decisión para cada uno, con su motivo y
una cita del texto. Es una ejecución con progreso y cancelación; el **tope de pasos** (llamadas al modelo, 40 por
defecto) acota el gasto y el resultado dice cuántos pasos, herramientas y tokens usó. El texto de esos documentos sale
hacia el servicio de IA.

Las propuestas **no se aplican**: cada una se **acepta** (se guarda como decisión de quien la acepta, con las mismas
comprobaciones que una decisión hecha a mano, y se aplica al reconstruir) o se **descarta**. Una nueva pasada sustituye
las propuestas pendientes. Lanzar el revisor, aceptar y descartar: propietario o editor con el destino de lectura y
escritura; todo queda en la auditoría.

## Calidad

«Calidad» (paso «5. Calidad») mide cuánto acierta la clasificación contra una **referencia**:

- **Excel etiquetado a mano** (hasta 5 MB): una fila por documento, con su clave en la columna `documento` (carpeta y
  ruta, como en «Revisar clasificación») y, por eje, el valor correcto en su columna (por defecto `dominio_ok` para el
  dominio y `tipo_ok` para el tipo de material; se pueden indicar otras, `eje:columna`). Varios valores separados por
  coma; `ninguno` si ninguno encaja; vacía = sin etiquetar. Se guarda en la aplicación, no en el destino.
- **Decisiones del proyecto**: cada «Confirmar» y «Cambiar eje» cuenta como etiqueta.

**Evaluar** compara el contexto construido con la referencia: por eje, exactitud, cobertura, precisión y *recall*, la
exactitud según quién clasificó (reglas, IA, semántica, persona) y las confusiones más frecuentes.

Para interpretar el informe: la **exactitud** indica cuánto coincide con las respuestas de referencia; la
**cobertura**, cuánto se ha conseguido clasificar; la **precisión**, cuántas asignaciones a una categoría son
correctas; y el **recall** (recuperación), cuántos de los documentos que deberían estar en esa categoría se han
encontrado. Por ejemplo, si había 10 facturas y se identificaron correctamente 8, la recuperación es del 80 %.
Estos datos describen la muestra etiquetada: para que sean útiles, incluye documentos variados y casos difíciles.

**Comparar cambios** clasifica los documentos de la referencia con otra configuración (otra plantilla o el
manifiesto, la IA con otro modelo o alcance, o un perfil sin guardar) **sin guardar nada**, y enseña la exactitud de
cada eje frente a la del contexto actual. Con IA, el contenido de esos documentos sale hacia el servicio y el máximo de
documentos acota el gasto. Ambas son ejecuciones (con progreso y cancelación) que pueden lanzar el propietario y los
editores; la comparación queda en la auditoría.

**Palabras clave: dentro de otras o completas** clasifica todos los documentos con el catálogo y el umbral de la última
construcción, buscando las palabras clave de las [dos formas](taxonomias.md#dentro-de-otras-palabras-o-completas), y dice
por eje cuántos documentos pierden, ganan o cambian de valor y cuáles son. Aplica las decisiones, así que lo decidido
por personas no cambia; no usa IA ni semántica y no guarda el contexto. Con un Excel de referencia da también la exactitud de cada forma. La lanzan el
propietario y los editores; no está disponible con «Por carpetas», que no usa palabras clave.

**Informe del auditor** (sin IA, cualquier miembro): por eje, cuántos documentos tienen valor, cuántos hay de cada
valor, cuántos con confianza baja o con la cita sin verificar, y lo que conviene revisar en el catálogo (valores sin
documentos, valores que acaparan casi todo…). Se calcula sobre el último contexto construido.

## Entregar

### Sitio

**Ver el sitio** lo abre dentro de la aplicación. El sitio se genera a partir del contenido de los documentos, que
puede traer HTML o scripts, así que se muestra **aislado** ([ADR-010](../adr/ADR-010-sitio-de-contexto-aislado.md)):

- Sus scripts no pueden usar tu sesión ni leer datos de la aplicación.
- La dirección lleva un acceso temporal que caduca en una hora o al cerrar tu sesión. **Renovar acceso** pide otro.
- **Abrir en otra pestaña** mantiene el mismo aislamiento.
- **Volver a 6. Entregar** regresa al paso, aunque se haya navegado dentro del sitio.

El sitio y la carpeta reorganizada se publican con las **credenciales** (contraseñas, tokens, claves) sustituidas por
`«REDACTADO»`, también en los títulos del menú. `Conversión/` y los originales no cambian.

### Entregas

La tarjeta **Entregar el contexto** prepara el contexto para quien no tiene cuenta en la aplicación o para un chat de
IA. Cada entrega es una ejecución (con progreso y cancelación) que puede lanzar cualquier miembro, como las
[exportaciones](documentos.md); el fichero se descarga desde su detalle y caduca con la retención de siempre.

- **Excel del contexto**: los documentos con sus ejes (también desde Documentos → Exportar).
- **Sitio sin conexión (ZIP + SHA-256)**: el sitio para abrirlo desde el disco (doble clic en `sitio/index.html`; si el
  navegador limita la búsqueda, `start_server.py` lo sirve en `127.0.0.1`). No pide nada a terceros y el HTML de los
  documentos se **neutraliza** (se ve como texto), porque fuera de la aplicación no hay aislamiento. Las credenciales
  se redactan según «Contexto e IA del proyecto». Antes de empaquetarlo se comprueba (sin recursos de terceros,
  enlaces que existen, búsqueda sin conexión); si no pasa, la ejecución falla y el log dice por qué. Se construye sobre
  una copia en el espacio de trabajo: **el sitio que ves aquí no cambia**. Opción: `llms.txt` en la raíz.
- **Paquete para IA**: `llms.txt`, un `.md` por documento con su ficha (ejes, quién lo clasificó, versión, ruta del
  original relativa a su carpeta) y `context.json`, para subirlo a un proyecto de un chat o a un agente. Opciones: sin
  el texto, también las versiones antiguas, un tope de caracteres por documento y `llms-full.txt`. Las credenciales se
  redactan **siempre**; solo un administrador de la instancia puede desactivarlo.

El detalle de la ejecución enseña la **huella SHA-256** del ZIP (el mismo contexto da el mismo ZIP) para comprobar
que el fichero que recibe el destinatario es el mismo, y queda en la auditoría junto con las opciones. Ambos ZIP
llevan el texto de los documentos: sale de la aplicación y puede ser confidencial.

El sitio sin conexión lleva solo las páginas (redactadas y neutralizadas), sus imágenes, `llms.txt` y los recursos
del tema: ni la copia de cada original ni su conversión (`.json`), que no se pueden redactar. Las imágenes de los
documentos sí van tal cual.

## Historial

Cada construcción del contexto deja una línea en `historial_contexto/CONTEXT_HISTORY.jsonl`, en la carpeta del
proyecto. Lo escribe doc_organize y la web solo lo lee.

El paso **Historial** muestra las últimas 10 construcciones, la más reciente primero. Cada una indica la fecha, los
documentos clasificados y sin clasificar, el número de cambios, la versión de doc_organize y los modelos de IA. Al
desplegar una construcción se ven sus cambios:

- **Entra**: un documento nuevo en el contexto.
- **Sale**: un documento que ya no está.
- **Cambia**: un documento que pasa de un dominio o tipo de material a otro; también si pasa de clasificado a sin
  clasificar, o al revés.

La página muestra como mucho los primeros 200 cambios de cada construcción. **Descargar Excel** genera el historial
completo, con las hojas «Construcciones» y «Cambios». Lo mismo está en [Documentos → Exportar](documentos.md), con el
botón «Excel del historial del contexto».

- El historial se ve aunque se haya borrado el contexto.
- Una línea dañada del fichero se ignora.
- Si el fichero pasa de 16 MB, la página no lo muestra y remite al Excel.

## Ficheros y configuración: dónde se guarda cada cosa

En esta referencia, **raíz del proyecto** significa su carpeta en la ubicación de **destino**, no la carpeta de
originales. **Datos de la aplicación** significa la ruta del servidor indicada por `DOW_DATA_DIR` (`/data` por
defecto). Son ubicaciones distintas, aunque ambas estén en el mismo equipo. No todos los ficheros existen al crear
el proyecto: se generan cuando se utiliza la función correspondiente.

### Configuración que controla el resultado

| Fichero o ubicación | Contenido y función | Dónde se modifica / cuándo se aplica |
|---|---|---|
| `<raíz>/taxonomy_manifest.md` | Catálogo de ejes y valores, con el perfil opcional en su cuerpo | Taxonomía → Manifiesto del proyecto. Se guarda validado y se aplica al construir con ese catálogo |
| `<raíz>/.doc_organize/profile.md` | Contexto, desempates, glosario y ejemplos propios del proyecto | Taxonomía → Perfil del proyecto. Se añade al perfil de la plantilla o manifiesto en las siguientes operaciones de IA |
| `<raíz>/.doc_organize/decisions.json` | Decisiones humanas activas y su historial: confirmar, cambiar, excluir o elegir vigente | Revisar → acciones y tarjeta Decisiones. Se aplica al reconstruir con plantilla o manifiesto; conviene gestionarlo desde la web |
| `<raíz>/.doc_organize/prompts/*.md` | Instrucciones avanzadas para cada tarea de IA; sustituyen las incluidas en la librería | Edición técnica en el destino. No son necesarios para el uso normal; se utilizan en las siguientes llamadas de esa tarea |
| `<datos>/config.db` | Base de datos de la web: ajustes de proyecto e IA, plantillas personalizadas y versiones del manifiesto, entre otros datos | Pantalla del proyecto y Administración. Se gestiona desde la aplicación, no editando la base de datos |
| `<datos>/projects/<id>/quality/gold.xlsx` | Excel con clasificaciones correctas indicadas por una persona; referencia para medir calidad | Calidad → subir referencia. Se usa al evaluar o comparar; no clasifica los documentos automáticamente |
| `<datos>/projects/<id>/quality/gold.json` | Descripción de esa referencia, incluida la selección de hoja y columnas | Lo guarda la aplicación al subir el Excel; no necesita edición manual |

Las plantillas incluidas (`calidad-iso9001`, `ens`, `ia-iso42001`, `ia-reglamento-ue`, `sgi-integrado`, `sgi-iso27001`)
vienen con la librería. Las personalizadas de **esta web** se guardan en `config.db`; al descargar una obtienes un
`.md` con el mismo formato del manifiesto.
La carpeta `~/.doc_organize/taxonomy_templates/` corresponde al registro de plantillas de la librería usada por
separado: no es el almacén de las plantillas personalizadas de la web.

La elección de catálogo en la pantalla determina qué se usa. Tener un `taxonomy_manifest.md` en el destino no obliga a
usarlo. Personalizar una plantilla crea un borrador de manifiesto independiente; no modifica la plantilla compartida.

### Prompts: configuración avanzada de IA

Un *prompt* es el conjunto de instrucciones y datos que se entrega al modelo. El perfil permite añadir información
del negocio sin reemplazar esas instrucciones. Solo es necesario personalizar un prompt si se quiere cambiar el
comportamiento técnico de una tarea.

Estos son los nombres de fichero admitidos para las tareas de este apartado, dentro de `.doc_organize/prompts/`:

| Fichero | Tarea |
|---|---|
| `classify.md` | Clasificar documentos en los valores del catálogo |
| `enrich.md` | Completar descripciones y palabras clave que faltan |
| `taxonomy_design.md` | Proponer un borrador de manifiesto a partir de una muestra |
| `taxonomy_agent.md` | Guiar al agente que diseña y comprueba una taxonomía |
| `review_agent.md` | Guiar al agente que propone decisiones de revisión |

Cada fichero tiene un bloque inicial entre `---` con `id` y `version`, seguido de `## system` y `## user`.
Las variables `$nombre` son huecos que rellena la aplicación. Para personalizarlo, parte del fichero correspondiente
de `src/doc_organize/ai/prompts/` de la versión instalada y conserva las variables necesarias; una variable
desconocida provoca un error. Si no hay fichero propio, se usa el incluido. El contexto registra el identificador,
la versión, el origen y la huella del prompt utilizado. La vista previa permite revisar el de clasificación.

### Ajustes de la web y del servicio de IA

Las opciones **versiones de documentos**, **agrupar entre formatos**, **clasificación semántica**, **similitud mínima**
y **redacción de credenciales** se gestionan en **Contexto e IA del proyecto**. La selección de catálogo, el umbral,
la generación del sitio y el alcance de IA se revisan en los pasos Taxonomía y Construir. No se configuran añadiendo
claves al YAML del manifiesto.

El administrador configura la conexión y los **modelos por funcionalidad** en la web: clasificar, describir,
diseñar taxonomía, agentes y embeddings pueden utilizar modelos distintos. Una plantilla no configura conexiones
ni credenciales. Véase [Inteligencia artificial](ia.md) para el detalle de esos controles.

Los límites del proceso se configuran mediante variables de entorno en el despliegue. Los relacionados con este
apartado son:

| Variable | Valor inicial | Para qué sirve |
|---|---|---|
| `DOW_DATA_DIR` | `/data` | Guarda la base de datos y el estado local de los proyectos |
| `DOW_WORKSPACE_DIR` | `/workspace` | Guarda artefactos de ejecuciones, como informes y ZIP de entregas |
| `DOW_CONTEXT_SITE_TIMEOUT_SECONDS` | `600` | Tiempo máximo para construir el sitio, en segundos |
| `DOW_AI_TIMEOUT_SECONDS` | `120` | Tiempo máximo de una petición ordinaria de IA |
| `DOW_AI_RETRIES` | `2` | Reintentos por timeout o error de conexión |
| `DOW_AI_MAX_DOCUMENTS_PER_RUN` | `500` | Valor inicial del límite de documentos enviados a IA por ejecución |
| `DOW_AI_DRAFT_TIMEOUT_SECONDS` | `300` | Tiempo máximo por petición larga de borrador o agentes |
| `DOW_AI_DRAFT_RETRIES` | `0` | Reintentos iniciales para el borrador |

Los ajustes de IA administrables desde la web pueden sustituir los valores iniciales del entorno. El fichero de
despliegue que suministra estas variables depende de la instalación; consulta [Despliegue](despliegue.md).
Si se usa LiteLLM Proxy, su configuración de modelos pertenece al servicio de IA y la gestiona su administrador:
no se guarda en el manifiesto del proyecto.

### Ficheros generados: resultados y datos reutilizables

Estos ficheros ayudan a entender y recuperar el funcionamiento, pero no son formularios de configuración.
Modificar a mano un resultado no cambia las reglas y puede perderse en la siguiente construcción.

| Fichero o carpeta | Qué contiene / quién lo genera |
|---|---|
| `<datos>/projects/<id>/cache.db` | Inventario y estado de conversión que deja el escaneo; permite seleccionar los documentos disponibles |
| `<raíz>/Conversión/` | Markdown (`.md`), datos estructurados (`.json`) e imágenes de las conversiones. La clasificación lee el JSON convertido |
| `<raíz>/context.json` | Resultado y estado de la última construcción, con clasificación, opciones y procedencia |
| `<raíz>/unclassified.json` | Detalles de documentos que no se pudieron clasificar y sus motivos |
| `<raíz>/domains/` | Información generada de los dominios del contexto |
| `<raíz>/organizado/` | Copias organizadas de originales, conversiones e imágenes; el nombre puede elegirse en la primera construcción |
| `<raíz>/zensical.toml` | Configuración generada del sitio, con su navegación. Reconstruir puede sobrescribirla |
| `<raíz>/site/` | Sitio construido que se abre desde Entregar |
| `<raíz>/.cache/` | Caché de construcción del sitio |
| `<raíz>/.doc_organize/ai_cache/` | Respuestas de IA reutilizables en ficheros JSON; evita repetir llamadas equivalentes |
| `<raíz>/.doc_organize/embeddings/` | Índice de representaciones numéricas del texto para la clasificación semántica |
| `<raíz>/historial_contexto/CONTEXT_HISTORY.jsonl` | Una entrada por construcción, con sus cambios; puede tener copias rotadas |
| `<workspace>/…` | Informes, referencias de comparación y paquetes descargables generados por las ejecuciones, sujetos a retención |

Para conservar la configuración completa, ten en cuenta tanto el destino del proyecto como los datos de la
aplicación: copiar solo `taxonomy_manifest.md` no incluye las decisiones, el perfil separado, las plantillas de la
web ni sus versiones guardadas. Las copias de seguridad de la aplicación se describen en [Despliegue](despliegue.md).

## Dudas habituales

| Situación | Qué hacer |
|---|---|
| He cambiado la plantilla o el manifiesto y veo lo mismo | Guarda los cambios, selecciona el catálogo correspondiente y reconstruye |
| He elegido una plantilla, he pasado a «Manifiesto del proyecto» y no está | Cambiar de catálogo no copia nada: vuelve a «Plantilla» y pulsa «Personalizar para este proyecto» |
| Una plantilla da poca cobertura o muchos conflictos al comprobarla | Abre el «Detalle por eje» y revisa sus palabras clave con [las reglas de puntuación](taxonomias.md#cómo-puntúan-las-reglas). Las [incluidas](plantillas_taxonomia.md#las-plantillas-incluidas) clasifican por reglas solo una parte, a propósito |
| He aceptado una propuesta y el documento no cambia | La aceptación guarda una decisión; reconstruye para aplicarla |
| Quiero dejar de encontrar un documento también en el chat | Excluirlo en «Revisar clasificación» solo lo quita del contexto: usa las [exclusiones del proyecto](escaneo.md#excluir-carpetas) |
| Un eje está vacío | Revisa sus valores, palabras clave y umbral. Si tiene `rules: false`, necesita semántica, IA con alcance que incluya etiquetas o una decisión humana |
| La IA no sigue una nota del manifiesto | Colócala bajo una de las cuatro secciones reconocidas del perfil y revisa la vista previa del prompt |
| He escrito el perfil y las reglas siguen igual | El perfil solo lo lee la IA. Para las reglas, cambia las palabras clave |
| No quiero que un cambio afecte a otros proyectos | Personaliza la plantilla para este proyecto y guarda el manifiesto local |
| Quiero mejorar la clasificación sin cambiar el resultado actual | Usa «Comprobar manifiesto» (o «Comprobar plantilla») para las reglas, o Calidad → Comparar cambios para probar otra configuración |
| Hay clasificación pero no sitio | Revisa si se pidió construirlo y los avisos o errores de la ejecución |
