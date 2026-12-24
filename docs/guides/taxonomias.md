# Taxonomías: cómo configurar la clasificación

Esta guía explica cómo se configura la clasificación del [contexto](contexto.md) y cómo hacerlo para que funcione:
qué es cada pieza, qué lee cada mecanismo, cómo puntúan las reglas, cómo comprobar una taxonomía antes de construir y
cuatro ejemplos completos con su fichero.

## Las piezas

```text
Catálogo (se elige en el paso «1. Taxonomía» del contexto)
├── Sin taxonomía
│   ├── Por carpetas ........... un dominio por carpeta
│   └── Lista de dominios ...... solo los dominios que escribes
└── Con taxonomía: un fichero Markdown (configuración YAML + cuerpo)
    ├── Plantilla .............. compartida por varios proyectos; la gestionan los administradores
    └── Manifiesto del proyecto  propia del proyecto: taxonomy_manifest.md

Perfil que recibe la IA = perfil del cuerpo de la plantilla o del manifiesto
                        + perfil del proyecto (.doc_organize/profile.md), si existe
```

| Pieza | Qué es | Dónde se edita | Quién la usa |
|---|---|---|---|
| **Taxonomía** | Los **ejes** (preguntas que se hacen a cada documento) y sus **valores** (respuestas permitidas) | Una plantilla, en Administración → Plantillas de taxonomía; un manifiesto, en el paso «Taxonomía» del contexto | Reglas, semántica, IA, Revisar y Calidad |
| **Eje** | Una pregunta: «¿de qué área trata?» (dominio), «¿qué clase de documento es?» (tipo de material) o una etiqueta («¿qué normas cita?») | Dentro de la taxonomía (`axes`) | — |
| **Valor** | Una respuesta posible de un eje: «Finanzas», «Factura», «ISO 9001» | Dentro de cada eje (`entries`) | — |
| **Plantilla** | Una taxonomía reutilizable. Desde el proyecto se usa tal cual o se copia | [Plantillas de taxonomía](plantillas_taxonomia.md) (administradores) | Los proyectos que la eligen |
| **Manifiesto del proyecto** | La taxonomía propia del proyecto, con el mismo formato que una plantilla | Paso «Taxonomía» → catálogo «Manifiesto del proyecto» | Solo ese proyecto |
| **Perfil de la taxonomía** | El cuerpo del fichero, después de la configuración: contexto, reglas de desempate, glosario y ejemplos | El mismo editor que la plantilla o el manifiesto | Solo la IA |
| **Perfil del proyecto** | Lo mismo, pero guardado aparte, para añadir lo propio del proyecto a una plantilla sin copiarla | Tarjeta «Perfil del proyecto» del paso «Taxonomía» | Solo la IA; se añade detrás del perfil de la taxonomía |
| **Decisión** | Lo que una persona confirma o corrige en «Revisar clasificación» | Paso «Revisar» | Gana a las reglas, la semántica y la IA |

### Lo que suele confundir

- **Plantilla y manifiesto tienen el mismo formato.** Cambia dónde viven y quién los edita. Elegir el catálogo
  «Plantilla» usa la plantilla tal cual; para retocarla en un proyecto, **Personalizar para este proyecto** la copia
  al manifiesto. La copia es independiente: si la plantilla cambia después, el manifiesto no.
- **Cambiar de catálogo no copia nada.** Si eliges una plantilla y después cambias a «Manifiesto del proyecto», el
  editor muestra el manifiesto del proyecto (o está vacío), no la plantilla. Para partir de ella, usa «Personalizar
  para este proyecto» o, en el agente, «Partir de: Una plantilla».
- **«Desde cero» es el punto de partida del agente** («Crear o mejorar con IA» → «Diseñar taxonomía con IA»): el
  agente no tiene en cuenta ni la plantilla ni el manifiesto y propone una taxonomía nueva. No borra ni guarda nada:
  su propuesta se carga en el editor.
- **El perfil no cambia lo que hacen las reglas ni la semántica.** Solo lo lee la IA. Sin IA, el perfil no tiene
  efecto: lo que cuenta son los valores, sus palabras clave y sus descripciones.
- **La tarjeta «Perfil del proyecto» depende del catálogo.** Con «Plantilla» aparece siempre, porque es la forma de
  añadir lo propio sin copiar la plantilla. Con «Manifiesto del proyecto» no aparece: el perfil se escribe en el cuerpo
  del manifiesto (si ya existe un perfil aparte, un aviso ofrece copiarlo allí). Con «Por carpetas» o «Lista de
  dominios», aparece si hay IA configurada o si ya existe.
- **El formato actual es `schema: 2` con `axes`.** Los ficheros antiguos, con `domains` y `material_types` en el
  primer nivel, se siguen leyendo, pero no permiten describir los ejes ni añadir ejes de etiqueta con nombre propio.

## Qué lee cada mecanismo

Al construir, cada documento se clasifica en este orden:

1. **Reglas**: palabras del catálogo en el nombre y el texto del documento. Siempre se aplican y no salen de la
   aplicación.
2. **Decisiones** de personas (las de «Revisar clasificación»): sustituyen lo que dieron las reglas en los ejes
   decididos, y nada posterior las cambia.
3. **Semántica**, si el proyecto la activa: parecido de significado entre el documento y cada valor. Solo rellena lo
   que sigue vacío.
4. **IA**, si se pide al construir. Rellena lo que sigue vacío o, con «Todos los documentos», decide el dominio y el
   tipo de todos.

Cada mecanismo lee campos distintos de la taxonomía:

| Campo | Reglas de dominio y tipo | Reglas de etiquetas | Semántica | IA |
|---|---|---|---|---|
| `slug` del valor | Sí: cada palabra (separada por guiones) es un término | Sí, como frase | No | Es la respuesta que devuelve |
| `name` del valor | No | Sí (también sus siglas y partes) | Sí | Sí |
| `description` del valor | No | No | Sí | Sí |
| `keywords` del valor | Sí | Sí | Sí | Sí: eligen qué fragmentos del documento se envían |
| `examples` del valor | No | No | No | No |
| `name` y `description` del eje | No | No | El nombre | Sí |
| Carpeta del documento | Sí, en el dominio: +0,25 si se llama como el valor | No | No | Sí: sus dos últimos niveles |
| Perfil (cuerpo del fichero y perfil del proyecto) | No | No | No | Sí |

En la práctica: para las reglas importan el `slug` y las `keywords`; para la semántica y la IA, el `name` y la
`description`. El campo `examples` de un valor solo documenta el catálogo; los ejemplos que sí recibe la IA son los
de la sección «Ejemplos» del perfil.

## Cómo puntúan las reglas

El dominio y el tipo de material (los ejes que crean carpetas) y los ejes que solo etiquetan siguen **criterios
distintos**. Conviene conocer los dos, porque una buena palabra clave en uno puede ser mala en el otro.

### Dominio y tipo de material

1. Los **términos** de un valor son las palabras de su `slug` más cada una de sus `keywords`.
2. Se busca cada término como texto, sin distinguir mayúsculas ni tildes, en el **nombre del fichero y todo su texto
   convertido**. Por defecto se encuentra también dentro de otras palabras: «riesgo» está en «riesgos»
   ([se puede cambiar](#dentro-de-otras-palabras-o-completas)).
3. **Puntuación = términos encontrados ÷ términos del valor.** En el dominio se suman 0,25 si la carpeta inmediata
   del documento se llama como el `slug`.
4. Gana el valor con más puntuación, si llega al **umbral** de la construcción (0,5 por defecto). Si dos empatan, gana
   el primero del catálogo. Si ninguno llega, el eje queda «sin-clasificar».

#### Dentro de otras palabras o completas

Desde la 3.20.0 cada proyecto elige cómo se buscan los términos en estos dos ejes:

| Forma | Qué encuentra | Inconveniente |
|---|---|---|
| **También dentro de otras palabras** (por defecto) | `acta` en «acta» y en «contacta»; `riesgo` en «riesgos» | Encuentra palabras que no tienen que ver |
| **Solo palabras y frases completas** | `acta` en «acta», no en «contacta» | `riesgo` no encuentra «riesgos»: hay que añadir cada variante, y cada término añadido sube el listón |

La forma de siempre se mantiene por defecto porque las plantillas están escritas para ella: con palabras completas,
algunos documentos bien clasificados pueden dejar de estarlo. Antes de cambiarla, compara las dos con tus documentos en
[Calidad](contexto.md#calidad). La cambia el propietario en
[«Editar» del proyecto](proyectos.md#palabras-clave-del-catálogo) y se aplica en la siguiente construcción.

Con las dos formas, por ejemplo, con este valor:

```yaml
- slug: continuidad
  keywords: [plan de continuidad, continuidad de negocio, recuperacion ante desastres]
```

los términos son cuatro: `continuidad`, `plan de continuidad`, `continuidad de negocio` y
`recuperacion ante desastres`.

| Documento | Términos encontrados | Puntuación | ¿Llega a 0,5? |
|---|---|---|---|
| «Plan de continuidad de negocio» | `continuidad`, `plan de continuidad`, `continuidad de negocio` | 3 ÷ 4 = 0,75 | Sí |
| Una política que dice «garantizar la continuidad del servicio» | `continuidad` | 1 ÷ 4 = 0,25 | No |
| La misma política, guardada en la carpeta `Continuidad` | `continuidad` | 0,25 + 0,25 = 0,50 | Sí |

De ahí salen las reglas para escribir valores de dominio y tipo que funcionen:

- **Cada palabra clave añadida sube el listón.** Con 4 términos basta con 2; con 7 hacen falta 4. Una lista larga de
  sinónimos no amplía la búsqueda: la restringe.
- **Usa 2 o 3 palabras clave por valor, que sean frases de 2 a 4 palabras e incluyan la palabra del slug.** Si
  aparece «plan de continuidad», aparece también «continuidad»: con 4 términos, una sola frase basta.
- **Evita las palabras que salen en casi todos los documentos** de la colección, como «seguridad», «gestión»,
  «norma», «plan», «política» o «procedimiento». Puntúan en todos los valores y producen empates. En una colección real
  de un sistema de gestión, «seguridad» aparecía en el 77 % de los documentos y «política» en el 51 %.
- **Cuidado con las palabras cortas**, porque por defecto se encuentran dentro de otras: «acta» en «contacta», «norma» en
  «normal», «plan» en «plantilla», «ley» en «leyenda». Prefiere frases.
- **Las palabras del slug también cuentan.** `compromiso-mejora-continua` son tres términos. Un prefijo numérico como
  `01-gobernanza` añade el término «01», que está en cualquier fecha. Usa slugs de una o dos palabras con significado.
- **Usa la forma más corta que cubra las variantes**: `riesgo` encaja en «riesgos»; `riesgos` no encaja en «riesgo».
- **Para el tipo de material, busca cómo se nombra el documento a sí mismo**: «este procedimiento», «el presente
  informe», «esta política». La palabra suelta también aparece cuando otro documento lo cita.
- **Ordena el catálogo de lo más específico a lo más general**, porque en un empate gana el primero. Un manual suele
  incluir la política: pon `manual` antes que `politica`.
- **Si puedes, nombra las carpetas como los slugs.** Solo cuenta la carpeta inmediata: un documento en
  `Calidad/Procedimientos/` no recibe el extra de `calidad`.

### Ejes que solo etiquetan

1. Los términos de un valor son su `slug` como frase (`iso-27001` → «iso 27001»), su `name` (y sus partes: «ENS -
   Esquema Nacional de Seguridad» da «ens» y «esquema nacional de seguridad»; una parte de una sola palabra solo cuenta
   si es una sigla) y sus `keywords`.
2. Se buscan **palabras o frases completas** («ens» no encaja en «ensayo») en el nombre del fichero y los primeros
   6000 caracteres del texto.
3. Un término que tienen dos o más valores del mismo eje **no cuenta**.
4. La confianza depende de cuántos términos distintos aparecen: 1 → 0,6; 2 → 0,8; 3 o más → 1,0. El umbral es el del
   eje (`threshold`) o, si no lo tiene, el de la construcción. Con `threshold: 0.75`, hacen falta dos términos.

Aquí **más palabras clave sí ayudan**: cada una es una forma más de encontrar el valor. Con `multiple: true`, un
documento recibe hasta 5 valores. Con `rules: false`, el eje no se rellena por reglas: lo rellenan la semántica, la IA
(con «También los ejes vacíos») o una decisión.

## Comprobar antes de construir

**Comprobar manifiesto**, en el bloque del manifiesto, clasifica por reglas todos los documentos convertidos con el
texto del editor (aunque no esté guardado), sin IA, sin guardar nada y con el umbral 0,5. **Comprobar plantilla**, con
el catálogo «Plantilla», hace lo mismo con la plantilla elegida, sin copiarla al manifiesto. Los dos necesitan permiso
para construir el contexto. Buscan las palabras clave como diga el
[ajuste del proyecto](proyectos.md#palabras-clave-del-catálogo).

El resultado da, por eje:

| Columna | Qué significa |
|---|---|
| **Cobertura** | Porcentaje de documentos que reciben algún valor por reglas |
| **Conflictos** | Documentos en los que dos valores llegan al umbral casi empatados (a menos de 0,1). Las reglas eligen el primero del catálogo, así que es una asignación **casi al azar** |
| **Conflictos / con valor** | Los conflictos en proporción a los documentos con algún valor (en los ejes que organizan) |
| **Entradas vacías** | Valores que no recibe ningún documento: revisa sus palabras clave o quítalos |

Debajo, **Detalle por eje** abre cada eje con:

| Apartado | Qué ver |
|---|---|
| **Documentos por valor** | Cuántos documentos recibe cada valor; «ninguno» marca los vacíos |
| **Documentos en conflicto** | Algunos documentos empatados, con los valores empatados y los términos que encajan en cada uno: quita o cambia los que no los distinguen |
| **Sin valor por poco** | De algunos documentos sin valor, el valor que más se acercó al umbral, con los términos que aparecen y los que faltan |
| **Documentos sin valor** | Otros ejemplos de documentos que las reglas dejan vacíos |
| **Palabras clave que no aparecen** | En ningún documento; en los ejes que organizan, además, bajan la puntuación de su valor |
| **Términos compartidos** | Los que tienen varios valores a la vez: provocan empates |

Los ejemplos son como mucho diez por apartado, los que guarda la comprobación.

Cómo leerlo:

- **Mira los conflictos en proporción a los documentos con valor.** Cada conflicto es un documento clasificado casi al
  azar. Por ejemplo, con unos 2500 documentos, «material_types: 61 %, 714 conflictos» son unos 1530 documentos con
  tipo, de los que casi la mitad están empatados: ese eje necesita otras palabras clave.
- **Más cobertura no es mejor.** Una palabra clave genérica («norma», «seguridad») sube a la vez la cobertura y los
  conflictos, y reparte valores sin motivo. Las reglas no tienen que clasificarlo todo: lo que dejan vacío lo pueden
  rellenar la semántica, la IA o las decisiones. Es mejor que acierten poco pero bien.
- **Ni la cobertura ni los conflictos dicen si las reglas aciertan.** Una taxonomía que clasifica menos documentos
  puede acertar mucho más: las [plantillas incluidas](plantillas_taxonomia.md#las-plantillas-incluidas) clasifican
  por reglas entre un 9 y un 35 % de los documentos de una colección real, y en algún eje con bastantes conflictos,
  pero dan un tipo equivocado a muy pocos. Para saber si aciertan, abre una muestra en [Resultado](contexto.md#resultado) o mide con
  [Calidad](contexto.md#calidad) con un Excel etiquetado a mano.
- Para encontrar la causa de los empates, abre el eje en «Detalle por eje»: los términos de cada valor empatado dicen
  qué palabra clave sobra o es demasiado genérica. El [agente](ia.md#agentes) trabaja con ese mismo detalle.
- El agente indica «Mejora el de partida» solo si en ningún eje baja la cobertura ni suben los conflictos. Una
  propuesta que cambia cobertura dudosa por precisión aparece como «No mejora en todos los ejes»: júzgala con una
  muestra de lo que clasifica, no solo por esas dos cifras.

## Flujo recomendado

1. **Escanea** el proyecto y comprueba que los documentos se han convertido.
2. **Elige un punto de partida**:
    - Las carpetas ya son temáticas → «Por carpetas» para un primer contexto rápido, o un manifiesto cuyos slugs se
      llamen como las carpetas ([ejemplo 3](#ejemplo-3-carpetas-que-ya-son-temáticas)).
    - Un sistema de gestión (calidad, seguridad, integrado) → una [plantilla](plantillas_taxonomia.md), tal cual o
      personalizada ([ejemplo 2](#ejemplo-2-sistema-de-gestión-integrado)).
    - Otra colección → un manifiesto propio, a partir de un ejemplo de esta guía, del
      [borrador con IA](ia.md#borrador-de-manifiesto) o del agente ([ejemplo 1](#ejemplo-1-administración-de-una-empresa)).
3. **Comprueba** y ajusta las palabras clave hasta que haya pocos conflictos en proporción y una muestra de lo
   clasificado sea correcta. Guarda el manifiesto.
4. **Construye**. Si quieres completar lo que las reglas dejan vacío, activa la semántica en «Contexto e IA del
   proyecto» o [clasifica con IA](ia.md#clasificar-con-ia); con IA, escribe el perfil.
5. **Revisa** los dudosos en «Revisar clasificación»: confirma o corrige. Las decisiones se aplican al reconstruir.
6. **Mide** con Calidad y prueba cambios con «Comparar cambios» antes de aplicarlos.

## Ejemplos

Cada ejemplo trae el fichero completo. Para usarlo, cópialo (botón de la esquina del bloque) en el editor del
manifiesto, o guárdalo como `.md` e impórtalo como plantilla en Administración → Plantillas de taxonomía. Los
resultados por reglas que se muestran se han obtenido con documentos de prueba sintéticos.

### Ejemplo 1: administración de una empresa

**Cuándo**: no hay plantilla que encaje y el vocabulario es pequeño y conocido. Tres áreas, cuatro tipos de documento
y un eje que etiqueta los impuestos.

```markdown
---
schema: 2
title: Administración de la empresa
description: Documentos económicos, de personal y comerciales de una empresa de servicios.
axes:
- key: domains
  name: Áreas
  description: Área de la empresa que gestiona el documento. Decide la carpeta.
  organizes: folder
  entries:
  - slug: finanzas
    name: Finanzas
    description: Facturas, cobros, pagos, presupuestos e impuestos.
    keywords: [factura, base imponible, forma de pago]
  - slug: personal
    name: Personal
    description: Contratos de trabajo, nóminas, vacaciones y formación de la plantilla.
    keywords: [nomina, contrato de trabajo, trabajador]
  - slug: comercial
    name: Comercial
    description: Ofertas, pedidos y contratos con clientes.
    keywords: [oferta, pedido, cliente]
- key: material_types
  name: Tipos de documento
  description: Qué clase de documento es, por su función. Decide la subcarpeta.
  organizes: subfolder
  entries:
  - slug: factura
    name: Factura
    keywords: [numero de factura, base imponible]
  - slug: nomina
    name: Nómina
    keywords: [total devengado, liquido a percibir]
  - slug: contrato
    name: Contrato
    keywords: [reunidos, clausulas]
  - slug: oferta
    name: Oferta
    keywords: [validez de la oferta, propuesta economica]
- key: impuestos
  name: Impuestos
  description: Impuestos que menciona el documento. Solo etiqueta.
  multiple: true
  entries:
  - slug: iva
    name: IVA
    keywords: [impuesto sobre el valor añadido]
  - slug: irpf
    name: IRPF
    keywords: [retencion a cuenta]
---

## Contexto del proyecto
Documentación administrativa de una empresa de servicios de unas 40 personas.

## Reglas de desempate
- Una factura recibida de un proveedor es de finanzas aunque mencione un pedido.
- Un contrato con un cliente es comercial; un contrato con una persona de la plantilla es de personal.

## Glosario
- TC2: relación nominal de trabajadores de la Seguridad Social.

## Ejemplos
- «Factura de servicios de limpieza» → finanzas, factura
- «Contrato de trabajo indefinido» → personal, contrato
```

Cómo está pensado:

- Cada dominio tiene 4 términos (el slug y 3 palabras clave): basta con que aparezcan 2.
- Los tipos tienen 3 términos, con palabras clave propias de cada clase de documento («base imponible» en una
  factura, «reunidos» y «cláusulas» en un contrato): un contrato que dice «se pagará contra factura» no es una factura.
- El eje `impuestos` solo etiqueta: sirve para filtrar en Resultado sin crear más carpetas.
- El cuerpo es el perfil: solo lo lee la IA, para los casos que las reglas no resuelven.

Resultado por reglas con seis documentos de prueba:

| Documento | Dominio | Tipo | Impuestos |
|---|---|---|---|
| `Facturas/Factura_2025-031_limpieza.pdf` | finanzas (0,75; comercial 0,50) | factura (1,0) | iva |
| `Personal/Nomina_2025_03_ejemplo.pdf` | personal (0,75) | nomina (1,0) | irpf |
| `Personal/Contrato_trabajo_indefinido.pdf` | personal (0,75) | contrato (1,0) | — |
| `Comercial/Oferta_mantenimiento_2025.pdf` | comercial (0,75) | oferta (1,0) | iva |
| `Comercial/Contrato_mantenimiento_cliente.pdf` | comercial (0,75; personal 0,25) | contrato (1,0) | — |
| `Varios/Acta_reunion_comite.pdf` | sin clasificar | sin clasificar | — |

La factura también puntúa en «comercial» porque menciona un cliente y un pedido, pero gana «finanzas» por 0,25 y no
cuenta como conflicto. El acta no encaja en ningún valor: si las actas son habituales, añade un valor `acta` a los
tipos; si no, quedará para la IA o para una decisión.

### Ejemplo 2: sistema de gestión integrado

**Cuándo**: documentación de un sistema de gestión que combina varias normas (seguridad de la información,
continuidad, servicios TI, calidad). Son los ejes, los valores y las palabras clave de la plantilla incluida
`sgi-integrado` (las decisiones tomadas con ella siguen valiendo), con descripciones más precisas y un perfil para la
IA. Para usarlo como plantilla, duplica la incluida y sustituye su texto por este.

```markdown
---
schema: 2
title: SGI Integrado
description: Sistema de Gestión Integrado (ISO/IEC 27001, ISO 22301, ISO/IEC 20000-1, ISO 9001, ENS) en 7 dominios transversales, con el tipo de documento y los marcos normativos que aplica.
axes:
- key: domains
  name: Dominios
  description: Área del sistema de gestión a la que pertenece el documento. Decide la carpeta.
  organizes: folder
  entries:
  - slug: gobernanza
    name: Gobernanza
    description: Política del sistema, alcance, roles y responsabilidades, comités, partes interesadas, formación y concienciación.
    keywords: [presente politica, comite de seguridad, partes interesadas]
  - slug: riesgos
    name: Riesgos
    description: Análisis, evaluación y tratamiento de riesgos, declaración de aplicabilidad, amenazas y vulnerabilidades.
    keywords: [analisis de riesgos, declaracion de aplicabilidad, tratamiento de riesgos]
  - slug: incidencia
    name: Incidencia
    description: Registro, gestión y respuesta a incidentes de seguridad o de servicio y sus indicadores.
    keywords: [incidente, gestion de incidentes, respuesta a incidentes]
  - slug: continuidad
    name: Continuidad
    description: Continuidad de negocio, planes de contingencia, recuperación ante desastres y disponibilidad del servicio.
    keywords: [plan de continuidad, continuidad de negocio, recuperacion ante desastres]
  - slug: cadena-suministro
    name: Cadena de Suministro
    description: Evaluación, homologación y seguimiento de proveedores, subcontratistas y terceros, incluida su seguridad.
    keywords: [evaluacion de proveedores, homologacion de proveedores]
  - slug: tecnologia
    name: Tecnología
    description: Infraestructura, arquitectura de red, inventario de activos y controles técnicos de los sistemas.
    keywords: [inventario de activos, arquitectura de red, centro de datos]
  - slug: compromiso-mejora-continua
    name: Compromiso y Mejora Continua
    description: Indicadores, auditoría interna, revisión por la dirección, no conformidades, acciones correctivas y sostenibilidad.
    keywords: [no conformidad, accion correctiva, revision por la direccion]
- key: material_types
  name: Tipos de material
  description: Qué clase de documento es (su función, no su formato). Decide la subcarpeta.
  organizes: subfolder
  entries:
  - slug: normativa-legal
    name: Normativa Legal
    description: Textos legales y normas de referencia (leyes, reales decretos, directivas, normas ISO/UNE) publicados por terceros.
    keywords: [entrada en vigor, disposicion final, boletin oficial]
  - slug: manual
    name: Manual
    description: Manual del sistema de gestión que describe su alcance y funcionamiento global.
    keywords: [este manual, presente manual, manual del sistema]
  - slug: politica
    name: Política
    description: Política corporativa que fija principios y compromisos de la dirección.
    keywords: [presente politica, esta politica, compromiso de la direccion]
  - slug: procedimiento
    name: Procedimiento
    description: Procedimiento o instrucción técnica que detalla cómo se ejecuta un proceso.
    keywords: [este procedimiento, presente procedimiento, instruccion tecnica]
  - slug: plan-estrategia
    name: Plan y Estrategia
    description: Planes, hojas de ruta y documentos de estrategia y planificación.
    keywords: [hoja de ruta, plan estrategico, plan director]
  - slug: declaracion
    name: Declaración
    description: Declaraciones formales del sistema, como la declaración de aplicabilidad.
    keywords: [declaracion de aplicabilidad, declaracion responsable]
  - slug: registro-evidencia
    name: Registro y Evidencia
    description: Registros, actas, indicadores, mediciones e inventarios que evidencian la ejecución del sistema.
    keywords: [este registro, acta de reunion, orden del dia]
  - slug: informe-auditoria
    name: Informe de Auditoría
    description: Informes, cuestionarios y autoevaluaciones de auditoría interna o externa.
    keywords: [informe de auditoria, auditoria interna, hallazgos]
  - slug: certificado
    name: Certificado
    description: Certificados y acreditaciones emitidos por organismos de certificación.
    keywords: [este certificado, se certifica, entidad de certificacion]
- key: marcos
  name: Marcos normativos
  description: Normas y leyes que el documento aplica o cita. Solo etiqueta, no crea carpetas.
  multiple: true
  entries:
  - slug: iso-27001
    name: ISO/IEC 27001
    keywords: [SGSI]
  - slug: iso-22301
    name: ISO 22301
    keywords: [SGCN]
  - slug: iso-20000
    name: ISO/IEC 20000-1
    keywords: [SGSTI, 20000-1]
  - slug: iso-9001
    name: ISO 9001
  - slug: ens
    name: ENS - Esquema Nacional de Seguridad
    keywords: [311/2022]
  - slug: rgpd
    name: RGPD - Reglamento General de Protección de Datos
    keywords: [2016/679, LOPDGDD]
---

## Contexto del proyecto
Documentación de un Sistema de Gestión Integrado que combina varias normas (seguridad de la información,
continuidad, servicios TI y calidad) en dominios de trabajo transversales.

## Reglas de desempate
- El dominio es el área que el documento gestiona, no las normas que cita.
- La declaración de aplicabilidad es del dominio riesgos y del tipo declaración.
- Un texto publicado por terceros (ley, real decreto, norma ISO/UNE) es normativa legal aunque hable de procedimientos.

## Glosario
- SoA: declaración de aplicabilidad.
- SGCN: sistema de gestión de la continuidad del negocio.
- SGSTI: sistema de gestión de servicios TI.

## Ejemplos
- «Política de seguridad de la información» → gobernanza, política
- «Procedimiento de gestión de incidentes» → incidencia, procedimiento
- «Plan de continuidad de negocio» → continuidad, plan-estrategia
```

Cómo está pensado:

- **Dominios**: cada valor tiene el slug y 2 o 3 frases específicas. Con 7 o 10 términos por valor, casi ningún
  documento llegaría a la mitad.
- **Tipos**: frases con que el documento se nombra a sí mismo («este procedimiento», «esta política», «se
  certifica»). Palabras como «norma», «ley» o «registro» aparecen en casi cualquier documento de un sistema de gestión
  y harían empatar los valores.
- **Orden**: `manual` va antes que `politica`, porque un manual contiene la política y en empate gana el primero.
- **Marcos normativos**: eje de etiqueta de varios valores. Las siglas («SGSI», «ENS») y los números de la norma bastan
  para encontrarlos.

Medido con «Comprobar manifiesto» en una colección real de unos 2500 documentos de un sistema de gestión:

| Eje | Resultado |
|---|---|
| Dominios: cobertura / conflictos | 30,1 % / 169 |
| Tipos: cobertura / conflictos | 35,3 % / 112 |
| Tipos en documentos cuyo nombre dice qué son: coherentes / incoherentes | 59,3 % / 6,1 % |
| Marcos normativos: cobertura | 63,0 % |

Lo que queda sin valor lo pueden completar la semántica, la IA o las decisiones. Con la IA clasificando el tipo en esa
colección, estas descripciones y este perfil no acertaron más que los de la plantilla incluida (diferencia no
significativa en 50 documentos): escribe los de tu proyecto y mídelos con «Comparar cambios» en
[Calidad](contexto.md#calidad).

### Ejemplo 3: carpetas que ya son temáticas

**Cuándo**: cada carpeta ya corresponde a un área. Hay dos opciones:

- **Por carpetas**, sin fichero: un dominio por carpeta inmediata. Es lo más rápido, pero no da tipo de material ni
  etiquetas, y cada subcarpeta crea su propio dominio.
- **Un manifiesto con slugs que se llaman como las carpetas**: la carpeta suma 0,25 y con un solo término más el
  documento queda clasificado. Además da tipos, etiquetas y la posibilidad de decidir y medir.

```markdown
---
schema: 2
title: Prevención, calidad y medio ambiente
description: Departamento con una carpeta por sistema de gestión.
axes:
- key: domains
  name: Sistemas
  description: Sistema de gestión al que pertenece el documento. Decide la carpeta.
  organizes: folder
  entries:
  - slug: calidad
    name: Calidad
    description: Sistema de gestión de la calidad (ISO 9001).
    keywords: [no conformidad, satisfaccion del cliente, control de calidad]
  - slug: medio-ambiente
    name: Medio ambiente
    description: Sistema de gestión ambiental (ISO 14001).
    keywords: [residuos, aspectos ambientales]
  - slug: prevencion
    name: Prevención de riesgos laborales
    description: Seguridad y salud en el trabajo (ISO 45001).
    keywords: [riesgos laborales, equipos de proteccion, accidente de trabajo]
- key: material_types
  name: Tipos de documento
  description: Qué clase de documento es, por su función. Decide la subcarpeta.
  organizes: subfolder
  entries:
  - slug: procedimiento
    name: Procedimiento
    keywords: [este procedimiento, presente procedimiento, diagrama de flujo]
  - slug: registro
    name: Registro
    keywords: [este registro, firma del responsable, fecha de revision]
  - slug: informe
    name: Informe
    keywords: [este informe, presente informe, conclusiones]
- key: confidencialidad
  name: Confidencialidad
  description: Quién puede leer el documento. No sale del texto, así que la ponen la IA o una persona.
  rules: false
  entries:
  - slug: publico
    name: Público
    description: Se puede compartir fuera de la empresa.
  - slug: interno
    name: Uso interno
    description: Solo para la plantilla.
  - slug: restringido
    name: Restringido
    description: Solo para la dirección y las personas autorizadas.
---

## Contexto del proyecto
Documentación de los tres sistemas de gestión de una planta industrial: cada uno tiene su carpeta.

## Reglas de desempate
- Un documento de prevención que cita la norma ISO 9001 sigue siendo de prevención.
```

Resultado por reglas con seis documentos de prueba:

| Documento | Dominio | Tipo |
|---|---|---|
| `Calidad/PR-01_Control_documental.pdf` | calidad (0,25 + 0,25 de la carpeta) | procedimiento (0,75) |
| `Calidad/Informe_no_conformidades_2025.pdf` | calidad (0,25 + 0,25) | informe (0,50) |
| `Medio ambiente/Registro_residuos_2025.pdf` | medio-ambiente (0,25 + 0,25) | registro (0,75) |
| `Prevencion/PR-PRL-03_Equipos_proteccion.pdf` | prevencion (0,50 + 0,25) | procedimiento (0,50) |
| `Prevencion/Informe_accidente_2025-02.pdf` | prevencion (0,25 + 0,25) | informe (0,50) |
| `Calidad/Procedimientos/PR-02_Compras.pdf` | sin clasificar | procedimiento (0,50) |

El último no recibe el extra de la carpeta porque su carpeta inmediata es `Procedimientos`. El eje
`confidencialidad` tiene `rules: false`: queda vacío tras las reglas y lo rellena la IA (con «También los ejes vacíos»)
o una decisión; «Comprobar manifiesto» lo muestra con sus tres entradas vacías, y es lo esperado.

### Ejemplo 4: una plantilla tal cual, con lo propio del proyecto

**Cuándo**: la plantilla sirve y no quieres mantener una copia, pero la IA necesita saber cosas del proyecto. Elige
el catálogo «Plantilla» y escribe en la tarjeta «Perfil del proyecto»:

```markdown
## Contexto del proyecto
Documentación del SGSI de una empresa de desarrollo de software con dos centros de trabajo.

## Reglas de desempate
- Los documentos del comité de seguridad son de gobierno de la seguridad aunque traten un riesgo concreto.
- Los contratos con proveedores de nube son de cumplimiento normativo.

## Glosario
- CPD-2: centro de proceso de datos de respaldo.
- PSI: política de seguridad de la información.

## Ejemplos
- «Acta del comité de seguridad de marzo» → gobierno-seguridad, registro
- «Cláusulas de seguridad para proveedores cloud» → cumplimiento, procedimiento
```

Se guarda en `.doc_organize/profile.md` de la carpeta del proyecto y la IA lo recibe **detrás** del perfil de la
plantilla. Usa en los ejemplos los slugs de la plantilla. **Vista previa del prompt** enseña lo que recibiría
el modelo sin llamarlo. Se envían como mucho 8000 caracteres y 20 ejemplos entre los dos perfiles.

Si además necesitas cambiar los valores (añadir un dominio, ajustar palabras clave), la plantilla ya no basta:
«Personalizar para este proyecto» la copia al manifiesto y, desde ese momento, el perfil va en el cuerpo del manifiesto.

## Referencia del formato

El fichero tiene dos partes: la **configuración YAML**, entre dos líneas `---`, y el **cuerpo** Markdown. YAML usa la
sangría para saber qué pertenece a cada bloque: usa espacios, no tabuladores.

| Campo | Qué significa |
|---|---|
| `schema` | Versión del formato: `2` |
| `title`, `description` | Título y resumen de la taxonomía; opcionales |
| `axes` | Lista de ejes; hasta 10. Exactamente uno con `organizes: folder` y uno con `organizes: subfolder` |
| `key` | Identificador del eje: empieza por minúscula; minúsculas, números o `_`; hasta 41 caracteres. Identifica el eje en las exportaciones |
| `name`, `description` del eje | Nombre visible y explicación (hasta 500 caracteres); la descripción la lee la IA |
| `organizes` | `folder`: decide la carpeta (dominio). `subfolder`: la subcarpeta (tipo de material). Sin él, el eje solo etiqueta |
| `multiple` | `true`: hasta 5 valores por documento (solo en ejes que etiquetan). Por defecto, `false` |
| `threshold` | Umbral propio del eje, de 0 a 1; si se omite, el de la construcción. En el dominio y el tipo, las reglas usan siempre el de la construcción |
| `rules` | `false`: el eje que etiqueta no se rellena por reglas. Por defecto, `true`; el dominio y el tipo deben tenerlo |
| `entries` | Valores del eje; de 1 a 150 |
| `slug` | Identificador del valor (`control-accesos`). En el dominio y el tipo es además el nombre de la carpeta, y sus palabras son términos de las reglas |
| `name` | Nombre visible del valor |
| `description` | Qué documentos encajan; hasta 500 caracteres. La leen la semántica y la IA |
| `keywords` | Términos de las reglas (ver [cómo puntúan](#cómo-puntúan-las-reglas)) |
| `examples` | Títulos de ejemplo del valor. Solo documentan: ningún mecanismo los usa |

El **cuerpo** forma el perfil con cuatro secciones, que se reconocen sin distinguir mayúsculas ni tildes:
`## Contexto del proyecto`, `## Reglas de desempate`, `## Glosario` y `## Ejemplos` (una línea por ejemplo,
«título» → slug del dominio, slug del tipo). Cualquier otro texto, tabla o título es para personas: la IA no lo recibe.
Las reglas de desempate son instrucciones para la IA, no reglas automáticas.

Al guardar se avisa de las claves que no se usan y de los ejes implícitos del formato antiguo. Usa identificadores
estables: cambiar un `slug` o quitar un valor deja sin efecto las decisiones que lo usaban.
