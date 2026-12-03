# PLAN · Taxonomías: plantillas corregidas, detalle del informe y «Comprobar plantilla»

Sesión `2026-12-03-taxonomias` · skill `new-feature` · rama `feat/taxonomias-comprobar` desde `develop` (`fb137bc`).
Versión objetivo: **web 3.6.0** con doc_organize **2.10.0** (sesión de la librería `2026-12-03-plantillas-corregidas`).

Origen: revisión de la guía de contexto (2026-12-02): la parte de Taxonomía mezclaba conceptos y la plantilla
`sgi-integrado` puntuaba muy bajo con reglas. Decisión del usuario: «todo» (G48, G49 y G50 en doc_organize; en la web,
etiqueta del editor, detalle del informe, comprobar una plantilla sin copiarla y ofrecer las corregidas), con las
recomendaciones del AUDIT_PLAN.

## Entregas

| Entrega | Repositorio | Contenido | Versión |
|---|---|---|---|
| A | web | Guías `taxonomias.md` y `plantillas_taxonomia.md`, `contexto.md` al día (PR #167) | — (docs) |
| B | doc_organize | G48 (plantillas corregidas); G49 solo si pasa la puerta de F0; G50 descartado | 2.10.0 |
| C | web | Adopción de la 2.10.0, (a) etiqueta del editor, (b) detalle del informe, (c) «Comprobar plantilla» | 3.6.0 |

## C — Alcance y rutas

- **Adopción**: `backend/pyproject.toml` (URL de la v2.10.0) y `backend/uv.lock`. Firmas de la capa anticorrupción sin
  cambios (`check_taxonomy_rules`, `TaxonomyRulesReport`, plantillas incluidas).
- **(a) Textos**: `context.manifest.markdown` dice el formato real (front matter YAML con `schema: 2` y `axes`; debajo,
  el perfil); el resumen del manifiesto cuenta por ejes con `front_matter.axes` (ya llega de la API);
  `context.agent.notImproves` dice «en todos los ejes (cobertura y conflictos)»; `templates.markdownHelp` enlaza la
  guía de Taxonomías. Etiqueta nueva en los 5 tests que la usaban.
- **(b) Detalle del informe**: `features/context/RulesReportDetail.tsx` dentro de `RulesCheck`: por eje, en un
  acordeón, documentos por valor (vacíos señalados), proporción de conflictos entre los documentos con valor, empates
  con los términos de cada valor, casi aciertos (puntuación, encontrados, que faltan), sin valor, palabras clave sin
  uso y términos compartidos. Columna «Conflictos / con valor» en la tabla del informe.
- **(c) Comprobar plantilla**: en `TaxonomyStep.tsx`, con el catálogo Plantilla y una plantilla elegida, `RulesCheck`
  recibe el Markdown de `useTemplate(name)`; `key={name}` para que el resultado de otra plantilla no se quede a la
  vista. Solo en el proyecto (Administración no tiene documentos; enlaza a la guía).
- **Documentación**: `plantillas_taxonomia.md` describe las incluidas corregidas con su medición y sin los pasos de
  importación; `taxonomias.md` y `contexto.md` con «Comprobar plantilla» y el detalle; `DOC_ORGANIZE_GAPS` (G48
  resuelto, G49 abierto con su medición, G50 descartado); CHANGELOG con nota de actualización.

## Contrato HTTP

Sin endpoints nuevos ni cambios: (c) reutiliza `GET /api/v1/taxonomy-templates/{name}` y
`POST /api/v1/projects/{id}/runs` con `{"operation": "taxonomy_check", "markdown": …}`; (b) muestra campos que el
`AxisRulesReport` de la web ya declaraba. `export_openapi.py --check` sin diferencias.

## Pantallas y permisos

| Pantalla | Cambio | Quién |
|---|---|---|
| Contexto › Taxonomía, catálogo Plantilla | «Comprobar plantilla» con el detalle | editor u owner (`taxonomy_check`); viewer no lo ve |
| Contexto › Manifiesto del proyecto | Etiqueta, resumen por ejes y detalle del informe | editor u owner (comprobar) |
| Administración › Plantillas | Ayuda con enlace a la guía; sin comprobar | permiso «Gestionar plantillas» |

## Riesgos

- R1: G49 contradice el cierre de F0 en doc_organize → solo se publica si pasa la puerta de la 2.7.0.
- R2: G48 cambia lo que lee la IA (descripciones y perfil) → medición pareada con IA antes de publicar.
- R3: los contextos ya construidos con una plantilla incluida no avisan del cambio → nota de actualización
  («reconstruye»); los slugs no cambian y las decisiones siguen valiendo.
- R4: secuencia entre repositorios → la adopción espera al wheel 2.10.0 publicado.

## AUDIT_PLAN (resumen)

| # | Hallazgo | Decisión |
|---|---|---|
| H1 | G50 («cubiertos sin conflicto») empeora en 4 de 6 ejes con las plantillas corregidas | Descartado; la web muestra la proporción de conflictos y «No mejora en todos los ejes» |
| H2 | La guía recomendaba esa métrica y un 10 % de conflictos | Reescrito antes de A |
| H3 | G49 contra F0 | Puerta de la 2.7.0 en F0 |
| H4 | G48 cambia la IA sin medir | Medición pareada; si no es no inferior, solo palabras clave y orden |
| H5 | Sembrar las corregidas como personalizadas (409 con el nombre de una incluida) | Descartado: B las sustituye |
| H6 | Comprobar desde Administración (sin proyecto ni documentos) | Solo en el proyecto |

Veredicto: **GO_CONDICIONAL**, aprobado por el usuario («implement»).

## Resultado

- **A**: fusionada (PR #167, `fb137bc`).
- **B**: G48 publicado en doc_organize 2.10.0. Con IA (qwen2.5:14b, 50 documentos por plantilla, pareado), `calidad`
  pasa (+0,14) y las SGI no (−0,04 y 0,00): las SGI cambian solo palabras clave, orden y el eje `marcos`, y conservan
  sus descripciones. G49 medido en F0 con dos variantes (`terms`, `terms_title`): el tipo mejora (0,20 → 0,54) pero no
  supera a la clase mayoritaria (0,55) y el dominio no mejora con significación; no se publica. G50 descartado.
- **C**: este PR y la release 3.6.0.
