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
| `sgi-integrado` | Sistema de gestión integrado (ISO/IEC 27001, ISO 22301, ISO/IEC 20000-1, ISO 9001, ENS y protección de datos) | Dominio (10), tipo de material (11) y marcos normativos (10, solo etiqueta) |
| `sgi-iso27001` | Sistema de gestión de seguridad de la información (ISO/IEC 27001) | Dominio (5), tipo de material (4) y marcos normativos (4, solo etiqueta) |

Sus palabras clave están escritas para [cómo puntúan las reglas](taxonomias.md#cómo-puntúan-las-reglas): pocas por
valor, frases propias del tema o del tipo de documento («este procedimiento», «evaluacion de proveedores») y ninguna
compartida entre valores. Por eso las reglas clasifican solo una parte de los documentos, pero con pocos errores.
Medido con «Comprobar plantilla» en una colección real de unos 2500 documentos:

| Plantilla | Dominios: cobertura / conflictos | Tipos: cobertura / conflictos | Tipos incoherentes con el nombre del documento |
|---|---|---|---|
| `calidad` | 9,2 % / 40 | 11,9 % / 73 | 3,0 % |
| `sgi-integrado` | 37,4 % / 377 | 46,7 % / 193 | 6,3 % |
| `sgi-iso27001` | 29,2 % / 312 | 29,5 % / 52 | 1,3 % |

La última columna cuenta, entre los documentos cuyo nombre ya dice qué son («Política…», «Procedimiento…»,
«Acta…»), cuántos reciben por reglas un tipo que no corresponde. Lo que las reglas dejan sin valor lo completan la
semántica, la IA o las decisiones. Los dominios de `sgi-iso27001` tienen bastantes empates (312 de unos 730 documentos
con valor): ahí ayudan el perfil, la IA o las decisiones.

Desde doc_organize 2.11.0, `sgi-integrado` añade los dominios Personas, Protección de Datos y Cumplimiento Legal,
los tipos Acuerdo y Guía (guías CCN-STIC, INCIBE…) y los marcos LOPDGDD, LSSI-CE, ISO 14001 y NIST CSF, sin quitar ni
renombrar ninguno: las decisiones tomadas siguen valiendo, y un contexto ya construido tiene carpetas nuevas al
reconstruirlo. En la misma colección, con la IA, el dominio acertado pasó de 0,56 a 0,92 y el tipo de 0,70 a 0,79
(60 documentos). Los empates de dominio suben porque hay más valores; los resuelven la IA o las decisiones.

Para la IA:

- `calidad` trae un perfil (contexto, reglas de desempate y ejemplos).
- `sgi-integrado` y `sgi-iso27001` no traen perfil: escribe lo propio del proyecto en la tarjeta «Perfil del proyecto»
  ([ejemplo 4](taxonomias.md#ejemplo-4-una-plantilla-tal-cual-con-lo-propio-del-proyecto)) o duplica la plantilla y
  añádele uno. El [ejemplo 2](taxonomias.md#ejemplo-2-sistema-de-gestión-integrado) es `sgi-integrado` con
  descripciones y perfil.

Para ver una entera, **Descargar .md** en Administración → Plantillas de taxonomía.
