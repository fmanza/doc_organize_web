# Plantillas de taxonomía

Una **plantilla** es una taxonomía reutilizable: los mismos ejes y valores para varios proyectos. Tiene el mismo
formato que el manifiesto de un proyecto ([Taxonomías](taxonomias.md#referencia-del-formato)).

## Gestionarlas

**Administración → Plantillas de taxonomía**, con el permiso «Gestionar plantillas» de tu
[rol](tenants_y_roles.md):

- Las **incluidas** vienen con doc_organize (`calidad`, `sgi-integrado` y `sgi-iso27001`) y son de solo lectura.
  **Duplicar** crea una copia personalizada con otro nombre para adaptarla.
- Las **personalizadas** se crean, editan y borran. El nombre admite minúsculas, dígitos y guiones, y no puede ser el
  de una incluida. El Markdown se valida al guardar, que avisa de las claves que no se usan.
- **Descargar .md** exporta cualquier plantilla. **Importar .md** abre el editor con un fichero (hasta 256 KiB) para
  revisarlo antes de guardarlo.
- El editor tiene **Vista previa del prompt**, con el perfil de la plantilla solo.
- El agente que diseña taxonomías puede guardar su propuesta como plantilla («Guardar como plantilla…»).

Las plantillas personalizadas se guardan en la base de datos de la aplicación. Construir con una plantilla usa su
contenido de ese momento: cambiarla o borrarla después no afecta a los contextos ya construidos.

## Usarlas en un proyecto

En el paso «Taxonomía» del contexto, elige el catálogo **Plantilla** y la plantilla. Antes de construir, **Comprobar
plantilla** mide cómo la clasificarían las reglas los documentos del proyecto, sin copiarla
([cómo leerlo](taxonomias.md#comprobar-antes-de-construir)); la administración no la comprueba porque no tiene
documentos. Hay dos formas de usarla:

- **Tal cual**: el proyecto sigue los cambios futuros de la plantilla. Lo propio del proyecto para la IA va en la
  tarjeta «Perfil del proyecto» ([ejemplo](taxonomias.md#ejemplo-4-una-plantilla-tal-cual-con-lo-propio-del-proyecto)).
- **Personalizar para este proyecto**: copia la plantilla al manifiesto del proyecto para cambiar valores o palabras
  clave. La copia es independiente de la plantilla.

## Las plantillas incluidas

| Plantilla | Para qué | Ejes |
|---|---|---|
| `calidad` | Sistema de gestión de la calidad (ISO 9001) | Dominio (4 valores) y tipo de material (4) |
| `sgi-integrado` | Sistema de gestión integrado (ISO/IEC 27001, ISO 22301, ISO/IEC 20000-1, ISO 9001, ENS) | Dominio (7) y tipo de material (9) |
| `sgi-iso27001` | Sistema de gestión de seguridad de la información (ISO/IEC 27001) | Dominio (5) y tipo de material (4) |

!!! warning "Las plantillas incluidas en doc_organize 2.9.0 clasifican mal por reglas"

    Sus palabras clave van en contra de [cómo puntúan las reglas](taxonomias.md#cómo-puntúan-las-reglas): listas largas
    que suben el listón de cada valor (hasta 10 términos en `sgi-integrado`) y palabras que aparecen en casi cualquier
    documento de un sistema de gestión («norma», «registro», «política»), que hacen empatar los valores. Medido con
    «Comprobar manifiesto» en una colección real de unos 2500 documentos:

    | Plantilla | Dominios: cobertura / conflictos | Tipos: cobertura / conflictos | Tipos incoherentes con el nombre del documento |
    |---|---|---|---|
    | `calidad` incluida → corregida | 46,9 % / 535 → 9,2 % / 40 | 79,4 % / 1142 → 11,9 % / 73 | 81,7 % → 3,0 % |
    | `sgi-integrado` incluida → corregida | 12,6 % / 77 → 30,1 % / 169 | 61,0 % / 714 → 35,3 % / 112 | 41,7 % → 6,1 % |
    | `sgi-iso27001` incluida → corregida | 74,3 % / 582 → 29,2 % / 312 | 78,3 % / 1393 → 29,5 % / 52 | 31,4 % → 1,3 % |

    La última columna cuenta, entre los documentos cuyo nombre ya dice qué son («Política…», «Procedimiento…»,
    «Acta…»), cuántos reciben un tipo que no corresponde. La cobertura alta de las incluidas eran sobre todo empates y
    asignaciones equivocadas; las corregidas clasifican menos por reglas, pero aciertan mucho más el tipo, y dejan el
    resto a la semántica, la IA o las decisiones. Los dominios de `sgi-iso27001` siguen con bastantes empates (312 de
    unos 730 documentos con valor): ahí ayudan el perfil, la IA o las decisiones.

Hasta que doc_organize incluya las versiones corregidas, impórtalas como plantillas personalizadas:

1. Copia el bloque de la plantilla (botón de la esquina) y guárdalo como fichero `.md` en UTF-8.
2. En Administración → Plantillas de taxonomía, **Importar .md**, revisa el texto y guárdala con otro nombre, por
   ejemplo `sgi-integrado-2`.
3. En el proyecto, elige esa plantilla. Los slugs son los mismos que en la incluida, así que las decisiones ya tomadas
   siguen aplicándose. Reconstruye para aplicar el cambio.

La versión corregida de `sgi-integrado` está en
[Taxonomías, ejemplo 2](taxonomias.md#ejemplo-2-sistema-de-gestión-integrado), con el porqué de cada cambio. Las otras
dos siguen el mismo criterio.

### `calidad` corregida

```markdown
---
schema: 2
title: Calidad
description: Sistema de Gestión de la Calidad (ISO 9001) en dominios de trabajo y tipos de documento.
axes:
- key: domains
  name: Dominios
  description: Área del sistema de calidad a la que pertenece el documento. Decide la carpeta.
  organizes: folder
  entries:
  - slug: procesos
    name: Procesos
    description: Mapa de procesos, fichas de proceso y su seguimiento.
    keywords: [mapa de procesos, ficha de proceso, propietario del proceso]
  - slug: mejora-continua
    name: Mejora Continua
    description: No conformidades, acciones correctivas, auditorías internas y planes de mejora.
    keywords: [no conformidad, accion correctiva, plan de mejora]
  - slug: satisfaccion-cliente
    name: Satisfacción del Cliente
    description: Encuestas, quejas y reclamaciones y seguimiento de la satisfacción del cliente.
    keywords: [encuesta de satisfaccion, satisfaccion del cliente, quejas y reclamaciones]
  - slug: gestion-proveedores
    name: Gestión de Proveedores
    description: Selección, evaluación, homologación y seguimiento de proveedores.
    keywords: [evaluacion de proveedores, homologacion de proveedores, proveedores homologados]
- key: material_types
  name: Tipos de material
  description: Qué clase de documento es (su función, no su formato). Decide la subcarpeta.
  organizes: subfolder
  entries:
  - slug: procedimiento
    name: Procedimiento
    description: Describe cómo se realiza un proceso, quién interviene y qué registros deja.
    keywords: [este procedimiento, presente procedimiento, diagrama de flujo]
  - slug: instruccion-tecnica
    name: Instrucción Técnica
    description: Indica paso a paso cómo hacer una tarea concreta.
    keywords: [instruccion tecnica, esta instruccion, instrucciones de trabajo]
  - slug: registro
    name: Registro
    description: Formulario o acta cumplimentados que dejan constancia de una actividad.
    keywords: [este registro, acta de reunion, orden del dia]
  - slug: evidencia
    name: Evidencia
    description: Documentos que demuestran el cumplimiento ante una auditoría (informes, certificados, resultados).
    keywords: [informe de auditoria, este certificado, se certifica]
---

## Contexto del proyecto
Documentación de un sistema de gestión de la calidad conforme a ISO 9001.

## Reglas de desempate
- El dominio es el área que el documento gestiona, no las que menciona de pasada.
- Un procedimiento describe un proceso completo; una instrucción técnica, una tarea concreta.

## Ejemplos
- «Procedimiento de evaluación de proveedores» → gestion-proveedores, procedimiento
- «Informe de no conformidades 2025» → mejora-continua, evidencia
```

Los cambios principales: `procesos` ya no lleva la palabra clave «proceso», que está dentro de «procesos» y hacía
que cualquier mención contara dos veces; los tipos, que no tenían palabras clave (una sola palabra suelta bastaba),
llevan frases propias de cada clase de documento.

### `sgi-iso27001` corregida

```markdown
---
schema: 2
title: SGI ISO 27001
description: Sistema de Gestión de Seguridad de la Información (ISO/IEC 27001) en dominios de trabajo, tipos de documento y marcos normativos.
axes:
- key: domains
  name: Dominios
  description: Área del SGSI a la que pertenece el documento. Decide la carpeta.
  organizes: folder
  entries:
  - slug: gobierno-seguridad
    name: Gobierno de la Seguridad
    description: Política de seguridad, roles, responsabilidades, comité y objetivos del SGSI.
    keywords: [comite de seguridad, roles y responsabilidades, presente politica]
  - slug: gestion-riesgos
    name: Gestión de Riesgos
    description: Identificación, análisis y tratamiento de riesgos y declaración de aplicabilidad.
    keywords: [analisis de riesgos, declaracion de aplicabilidad, tratamiento de riesgos]
  - slug: control-acceso
    name: Control de Acceso
    description: Gestión de identidades, altas y bajas de usuarios, permisos y autenticación.
    keywords: [control de acceso, gestion de identidades, alta de usuarios]
  - slug: continuidad-negocio
    name: Continuidad de Negocio
    description: Planes de continuidad, contingencia y recuperación ante incidentes graves.
    keywords: [plan de continuidad, recuperacion ante desastres]
  - slug: cumplimiento
    name: Cumplimiento Normativo
    description: Requisitos legales y contractuales, auditorías y revisiones de cumplimiento.
    keywords: [requisitos legales, auditoria interna, revision por la direccion]
- key: material_types
  name: Tipos de material
  description: Qué clase de documento es (su función, no su formato). Decide la subcarpeta.
  organizes: subfolder
  entries:
  - slug: politica
    name: Política
    description: Fija principios y compromisos de la dirección.
    keywords: [presente politica, esta politica, compromiso de la direccion]
  - slug: procedimiento
    name: Procedimiento
    description: Describe cómo se ejecuta un proceso o un control.
    keywords: [este procedimiento, presente procedimiento, diagrama de flujo]
  - slug: registro
    name: Registro
    description: Formulario o acta cumplimentados que dejan constancia de una actividad.
    keywords: [este registro, acta de reunion, orden del dia]
  - slug: evidencia
    name: Evidencia
    description: Documentos que demuestran el cumplimiento ante una auditoría (informes, certificados, resultados).
    keywords: [informe de auditoria, este certificado, se certifica]
- key: marcos
  name: Marcos normativos
  description: Normas y leyes que el documento aplica o cita. Solo etiqueta, no crea carpetas.
  multiple: true
  entries:
  - slug: iso-27001
    name: ISO/IEC 27001
    keywords: [SGSI]
  - slug: iso-27002
    name: ISO/IEC 27002
  - slug: ens
    name: ENS - Esquema Nacional de Seguridad
    keywords: [311/2022]
  - slug: rgpd
    name: RGPD - Reglamento General de Protección de Datos
    keywords: [2016/679, LOPDGDD]
---

## Contexto del proyecto
Documentación de un sistema de gestión de seguridad de la información (SGSI) conforme a ISO/IEC 27001.

## Reglas de desempate
- El dominio es el área que el documento gestiona, no los controles que cita de pasada.
- La declaración de aplicabilidad es del dominio gestión de riesgos.

## Glosario
- SGSI: sistema de gestión de seguridad de la información.
- SoA: declaración de aplicabilidad.

## Ejemplos
- «Política de control de accesos» → control-acceso, politica
- «Metodología de análisis de riesgos» → gestion-riesgos, procedimiento
```

Los cambios principales: fuera las palabras sueltas como «acceso», «control», «tratamiento», «cumplimiento» o
«normativa», que aparecen en más de la mitad de los documentos de un SGSI; los tipos, que no tenían palabras clave,
llevan frases propias de cada clase de documento (con la incluida, «Política» y «Procedimiento» empataban en 4 de
cada 10 documentos); y un eje de etiqueta para los marcos normativos.
