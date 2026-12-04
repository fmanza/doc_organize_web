# Plantillas de taxonomía

Una **plantilla** es una taxonomía reutilizable: los mismos ejes y valores para varios proyectos. Tiene el mismo
formato que el manifiesto de un proyecto ([Taxonomías](taxonomias.md#referencia-del-formato)).

## Gestionarlas

**Administración → Plantillas de taxonomía**, con el permiso «Gestionar plantillas» de tu
[rol](tenants_y_roles.md):

- Las **incluidas** vienen con doc_organize (`calidad-iso9001`, `ens`, `ia-iso42001`, `ia-reglamento-ue`,
  `sgi-integrado` y `sgi-iso27001`) y son de solo lectura.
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
| `calidad-iso9001` | Sistema de gestión de la calidad (ISO 9001) | Dominio (8 valores), tipo de material (11) y marcos normativos (4, solo etiqueta) |
| `sgi-integrado` | Sistema de gestión integrado (ISO/IEC 27001, ISO 22301, ISO/IEC 20000-1, ISO 9001, ENS y protección de datos) | Dominio (10), tipo de material (11) y marcos normativos (14, solo etiqueta) |
| `sgi-iso27001` | Sistema de gestión de seguridad de la información (ISO/IEC 27001) | Dominio (10), tipo de material (10) y marcos normativos (7, solo etiqueta) |
| `ens` | Esquema Nacional de Seguridad (Real Decreto 311/2022) | Dominio (13, grupos de medidas del Anexo II), tipo de material (12), categoría del sistema y marcos normativos (5) (solo etiqueta) |
| `ia-iso42001` | Sistema de gestión de la inteligencia artificial (ISO/IEC 42001) | Dominio (10), tipo de material (11) y marcos normativos (6, solo etiqueta) |
| `ia-reglamento-ue` | Cumplimiento del Reglamento (UE) 2024/1689 de Inteligencia Artificial | Dominio (10), tipo de material (10), nivel de riesgo, rol y marcos normativos (8) (solo etiqueta) |

Sus palabras clave están escritas para [cómo puntúan las reglas](taxonomias.md#cómo-puntúan-las-reglas): pocas por
valor, frases propias del tema o del tipo de documento («este procedimiento», «evaluacion de proveedores») y ninguna
compartida entre valores. Por eso las reglas clasifican solo una parte de los documentos, pero con pocos errores.
Medido con «Comprobar plantilla» en una colección real de unos 2500 documentos:

| Plantilla | Dominios: cobertura / conflictos | Tipos: cobertura / conflictos | Tipos incoherentes con el nombre del documento |
|---|---|---|---|
| `calidad-iso9001` | 11,1 % / 126 | 43,5 % / 112 | 6,6 % |
| `sgi-integrado` | 37,4 % / 377 | 46,7 % / 193 | 6,3 % |
| `sgi-iso27001` | 29,6 % / 196 | 45,5 % / 160 | 6,2 % |
| `ens` | 10,9 % / 108 | 47,4 % / 219 | 9,6 % |

La última columna cuenta, entre los documentos cuyo nombre ya dice qué son («Política…», «Procedimiento…»,
«Acta…»), cuántos reciben por reglas un tipo que no corresponde. Lo que las reglas dejan sin valor lo completan la
semántica, la IA o las decisiones. Los empates de dominio los resuelven el perfil, la IA o las decisiones.

Desde doc_organize 2.11.0, `sgi-integrado` añade los dominios Personas, Protección de Datos y Cumplimiento Legal,
los tipos Acuerdo y Guía (guías CCN-STIC, INCIBE…) y los marcos LOPDGDD, LSSI-CE, ISO 14001 y NIST CSF, sin quitar ni
renombrar ninguno: las decisiones tomadas siguen valiendo, y un contexto ya construido tiene carpetas nuevas al
reconstruirlo. En la misma colección, con la IA, el dominio acertado pasó de 0,56 a 0,92 y el tipo de 0,70 a 0,79
(60 documentos). Los empates de dominio suben porque hay más valores; los resuelven la IA o las decisiones.

Desde doc_organize 2.12.0, `sgi-iso27001` añade los dominios Incidentes, Proveedores, Operaciones y Tecnología, Personas
y Protección de Datos, y los tipos Normativa Legal, Guía, Manual, Acuerdo, Plan e Informe de Auditoría (Evidencia queda
para certificados), también sin quitar ni renombrar ninguno. En la misma colección, por reglas, los dominios
incoherentes con el nombre del documento bajan del 17,2 % al 7,5 %; con la IA, el tipo acertado pasó de 0,43 a 0,96 y el
dominio de 0,33 a 0,78 (60 documentos).

Desde doc_organize 2.13.0 hay tres plantillas más:

- `ens`: sus dominios son los grupos de medidas del Esquema Nacional de Seguridad, y los códigos de las medidas
  («op.exp», «mp.per»…) son palabras clave. Por reglas clasifica el dominio de pocos documentos, porque esos códigos
  suelen estar en el nombre del fichero y no en el texto, pero casi sin errores; con la IA acertó el dominio de 35 de
  36 documentos y el tipo de 23 de 26.
- `ia-iso42001` e `ia-reglamento-ue`: medidas en una colección real de 91 documentos de IA, con la IA aciertan el tipo
  de todos y el dominio de unos 6 de cada 10; por reglas clasifican el dominio de pocos.

Desde doc_organize 2.14.0, `calidad` se llama `calidad-iso9001` y añade los dominios Contexto y Liderazgo, Riesgos y
Oportunidades, Recursos y Competencia y Operación, los tipos de las SGI (Normativa Legal, Guía, Manual, Política,
Acuerdo, Plan e Informe de Auditoría; Evidencia queda para certificados) y los marcos ISO 9001, ISO 14001, ISO 45001 e
ISO/IEC 33000, sin quitar ninguno de antes. En la misma colección, con la IA, el tipo acertado pasó de 0,31 a 0,85 y el
dominio de 0,45 a 0,91 (60 documentos). `sgi-integrado` añade los marcos ISO/IEC 27002, ISO 45001, ISO/IEC 42001 y RIA;
ampliar también sus dominios empeoraba la IA, así que no se hizo.

Desde doc_organize 2.15.0, `ia-iso42001` reconoce mejor las evaluaciones de impacto (algorítmico, ético) y las fichas
técnicas: por reglas, Evaluación de Impacto pasa de ningún documento a 4 y Ficha del Sistema o Modelo de 3 a 26 en la
colección de 91 documentos de IA; con la IA, el dominio acertado pasó de 26 a 28 de 44 y el tipo sigue en todos.

!!! note "Cambio de nombre: `calidad` → `calidad-iso9001`"

    Ya no aparece `calidad` en las listas, pero un proyecto que la usaba sigue funcionando: ese nombre abre
    `calidad-iso9001` hasta doc_organize 3.0. Al reconstruir el contexto clasificará distinto (hay dominios y tipos
    nuevos); las decisiones tomadas siguen valiendo. Elige `calidad-iso9001` en el paso «Taxonomía» para dejar de
    depender del nombre antiguo.

### ¿Cuál elijo?

| Si la documentación es de… | Usa |
|---|---|
| Un sistema de gestión de la calidad solo (ISO 9001) | `calidad-iso9001` |
| Seguridad de la información (ISO/IEC 27001) | `sgi-iso27001` |
| El Esquema Nacional de Seguridad | `ens` |
| Varios referenciales a la vez (seguridad, continuidad, servicios, calidad, protección de datos) | `sgi-integrado` |
| Un sistema de gestión de la IA (ISO/IEC 42001) | `ia-iso42001` |
| Cumplimiento del Reglamento europeo de IA | `ia-reglamento-ue` |

Si dudas entre `calidad-iso9001` y `sgi-integrado`, prueba las dos con **Comprobar plantilla** en tu proyecto.

Para la IA:

- `calidad-iso9001` trae un perfil (contexto, reglas de desempate y ejemplos).
- Las demás no traen perfil: escribe lo propio del proyecto en la tarjeta «Perfil del proyecto»
  ([ejemplo 4](taxonomias.md#ejemplo-4-una-plantilla-tal-cual-con-lo-propio-del-proyecto)) o duplica la plantilla y
  añádele uno. El [ejemplo 2](taxonomias.md#ejemplo-2-sistema-de-gestión-integrado) es `sgi-integrado` con
  descripciones y perfil.

Para ver una entera, **Descargar .md** en Administración → Plantillas de taxonomía.
