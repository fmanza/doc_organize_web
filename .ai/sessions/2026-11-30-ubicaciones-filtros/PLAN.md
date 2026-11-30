# PLAN · Ubicaciones visibles, subcarpetas, orden y filtros de Contexto

Sesión `2026-11-30-ubicaciones-filtros` · skill `new-feature` + `hotfix` (tres defectos) · rama
`feat/ubicaciones-filtros` desde `develop` (`fa8ac27`). Versión objetivo: **web 3.4.0** con doc_organize **2.9.0**
(sesión de la librería `2026-11-30-cache-subcarpetas`).

Origen: revisión de uso (2026-11-30). Decisiones del usuario: ubicaciones **A+C**, **subcarpetas reales**, manual en
`/ayuda` (sesión aparte, 3.5.0).

## 1. Origen y destino: «Ruta para mostrar» y enlace a la ubicación (A+C)

**Hoy**: la ficha y el listado de proyectos enseñan solo `location.name`. `LocationRef` no lleva `display_path`, aunque
`LocationPublic` (visible para cualquier usuario) sí. `/locations/:id` existe para todos.

**Cambio**
- `LocationRef` + `display_path: str | None` (aditivo).
- Componente `LocationPath`: nombre enlazado a `/locations/:id`, debajo la ruta completa (`display_path` + subcarpeta)
  en monoespaciada con botón **Copiar** (`CopyButton` de Mantine). Sin `display_path`, solo nombre y subcarpeta.
- Dónde: ficha del proyecto (origen y destino), listado de proyectos, cabecera de Escanear y selector de carpetas,
  formulario de proyecto (opciones «nombre — ruta»), destino en «Entregar el contexto».

## 2. Documentos: filtro por subcarpeta real

**Hoy**: el filtro «Carpeta» lista `source_subpaths` (carpetas de origen); CALIDAD_VD tiene `['']`, solo «Raíz».

**Cambio** (necesita doc_organize 2.9.0)
- API: `GET /projects/{id}/documents/subfolders?folder=&parent=` → `[{name, path, count}]` (subcarpetas inmediatas,
  con los mismos filtros que la lista salvo la propia subcarpeta). `GET /documents` y `/documents/mime-types` aceptan
  `subfolder` (prefijo, incluye lo que cuelga).
- Interfaz: el filtro pasa a llamarse **«Carpeta de origen»** y se oculta con una sola; al lado, un selector
  **«Subcarpeta»** que navega por niveles (migas: Raíz › A › B) con el recuento de cada una. La subcarpeta va en la URL.

## 3. Documentos: «Ordenar por» sin efecto visible

**Diagnóstico** (comprobado en el servidor): la API ordena bien (ruta y fecha cambian el orden). No se ve porque:
1. En CALIDAD_VD `mime_type` y `created_time` están vacíos en las 215 entradas (también en copias del 22-nov):
   ordenar por ellos no cambia nada.
2. La fila no muestra el campo por el que se ordena (estado, reintentos, creación).
3. Defecto: sin orden en la URL el selector muestra «Ruta» y el primer clic en la dirección fija «Ruta ascendente», lo
   mismo que ya había (`SortSelect`, `components/listing.tsx`).

**Cambio**
- Corregir 3: sin orden explícito, el botón de dirección pasa a descendente al primer clic.
- Cada fila resalta el valor del campo de orden (p. ej. «Creado: …» en negrita cuando se ordena por creación).
- Opciones sin datos en el proyecto: deshabilitadas con «(sin datos)»; la API de tipos MIME ya da el recuento; para
  `created_at`, un campo `has_metadata` en `DocumentPage` (cuenta de entradas con metadatos).
- **Investigar 1** (antes de IMPLEMENT): por qué un reescaneo no rellena los metadatos de entradas antiguas; si es la
  librería, issue o arreglo aparte.

## 4. Contexto: los filtros «no filtran»

**Diagnóstico**: el backend filtra bien (en «01 Contexto y gobernanza», 138 documentos: `accion:archivar` 17,
`normas:iso-27001` 41, búsqueda «politica» 55, idioma «es» 127). Pendiente de reproducir en pantalla; hipótesis:
- Los filtros actúan **dentro del dominio seleccionado** (el primero por defecto) y el número de cada opción es del
  **corpus entero**: al elegir «archivar (17)» se ven otros números o ninguno.
- Con «Sin clasificar» seleccionado (0 documentos) nada se ve.
- Idioma: no filtra hasta 2 letras.

**Cambio**
- Reproducir con Playwright contra la API real (e2e) antes de tocar nada.
- Fila **«Todos los dominios»** (por defecto) en la tabla de dominios; API: `domain=*` (o `all_domains=true`) en
  `GET /context/documents`.
- Recuentos de las opciones de los ejes relativos al dominio y a los demás filtros (endpoint `context/axis-counts` o
  campo en la página).
- Texto «N documentos con estos filtros» y chips de filtros activos con **Quitar filtros**.

## Rutas afectadas

| Capa | Ficheros |
|---|---|
| Backend | `api/v1/schemas/projects.py` (`LocationRef`), `api/v1/documents.py`, `domain/documents/service.py`, `integrations/doc_organize/cache.py`, `api/v1/context/documents.py`, `domain/context/service.py`, `pyproject.toml` + `uv.lock` (2.9.0) |
| Frontend | `features/projects/{ProjectDetailPage,ProjectsPage,ProjectFormModal}.tsx`, `features/scan/{ScanPage,ScanFolderModals}.tsx`, `features/context/{DeliveryCard,ContextDomains,Axes}.tsx`, `features/documents/{DocumentsPage,useDocuments}.ts(x)`, `components/listing.tsx`, componente nuevo `LocationPath`, i18n es/en |
| Contrato | `openapi.json`, `schema.d.ts` regenerados |
| Docs | `docs/guides/{proyectos,documentos,contexto}.md`, CHANGELOG |

## Riesgos

| Riesgo | Mitigación |
|---|---|
| Depende de doc_organize 2.9.0, cuyo CI está bloqueado por lxml 6.2.1 | Los puntos 1, 3 y 4 no dependen de ella: se pueden hacer antes; el 2 espera |
| «Todos los dominios» con 100 000 documentos | Paginado en servidor como hoy; índice por `project_id` ya existe |
| `display_path` puede revelar rutas del servidor | Es el campo pensado para mostrarse (no `container_path`); lo rellena un admin |

## AUDIT_PLAN

**Riesgos funcionales**
- Cambiar el dominio por defecto a «Todos» cambia lo que se ve al entrar: aceptable, es lo esperado al filtrar.
- La subcarpeta en la URL debe resetear la página (como los demás filtros).

**Riesgos técnicos**
- LSP: `LocationRef` y las respuestas solo ganan campos; los parámetros nuevos son opcionales.
- La capa anticorrupción gana `list_subfolders`; firmas a verificar en `v2.9.0`.

**Riesgos de seguridad**
- `subfolder` y `parent` vienen del usuario: validar (sin `..`, longitud) en la API además de la librería; nunca tocan el
  sistema de ficheros.
- Sin permisos nuevos: lo que ya ve un miembro.

**Simplificaciones posibles**
- Punto 4 solo con «Todos los dominios» y el texto de resultados, sin recuentos relativos: menos código; si la
  reproducción confirma la hipótesis, puede bastar. Decidir tras el e2e.

### Auditoría independiente (2026-11-30)

Comprobado contra el código y el servidor; corrige partes de arriba:

| # | Hallazgo | Corrección |
|---|---|---|
| W1 | **Fecha de creación imposible en el despliegue**: la librería no la da en Linux (no hay `st_birthtime`) y el worker es Linux. No es un dato que falte en CALIDAD_VD: falta siempre | Punto 3: quitar «Fecha de creación» del orden y de los metadatos de la fila (no `has_metadata`). Documentarlo |
| W2 | **Tipo MIME de Office vacío**: el contenedor no tiene `/etc/mime.types`; `.docx/.xlsx/.pptx` salen sin tipo. En CALIDAD_VD son 105 de 215 | Arreglo en doc_organize 2.9.0 (A4 de su PLAN) + reescanear. Alternativa inmediata en la imagen: paquete `media-types` (Debian) en el `Dockerfile`; preferible la librería |
| W3 | Los 107 PDF tampoco tienen tipo (último escaneo 13-nov) | Reescanear CALIDAD_VD tras 2.9.0 y comprobar; lo investiga la librería (A6) |
| W4 | `display_path` es una ruta de Windows (ayuda: `\\nas…\expedientes`): unir la subcarpeta con `/` daría una ruta que no se puede pegar en el Explorador | `LocationPath` une con el separador que use `display_path` (`\` si contiene `\`). Test con UNC y con `/` |
| W5 | Varias carpetas de origen (`source_subpaths`) | `LocationPath` lista una ruta por carpeta, cada una con su Copiar |
| W6 | `domain=*` es un valor mágico en un parámetro de slug | Parámetro explícito `all_domains: bool = False` (incompatible con `domain`: 422) |
| W7 | Con «Todos los documentos» (`ai_scope="all"`/`"all_axes"`), el filtro «La IA no coincide» da siempre 0 (no hay «No aplicada»): parece otro filtro roto | Con contexto `all*`, ocultarlo o explicar por qué está vacío |
| W8 | Escanear ya usa `LocationRef` (`schemas/scan.py:83`): el campo nuevo llega sin cambio de backend | Solo frontend en Escanear |
| W9 | La ficha `/locations/:id` la ve cualquier usuario (`get_location` con `CurrentUser`, `LocationPublic`) | Enlace válido para todos los roles, sin comprobación extra |

**Veredicto: GO_CONDICIONAL**
- **C1**: doc_organize 2.9.0 publicada (wheel con hash, ADR-006) antes de fusionar el punto 2 y el arreglo del tipo MIME.
- **C2**: punto 4 reproducido en e2e antes de cambiarlo.
- **C3**: suites backend y frontend en verde, OpenAPI y `schema.d.ts` regenerados, `zensical build --strict`.
- **C4**: sin ejecuciones activas antes de desplegar.

## Fuera de esta sesión: manual en `/ayuda` (3.5.0)

Sitio Zensical de usuario servido en `/ayuda` (generado al construir la imagen), botón «Ayuda» por pantalla que abre su
sección y «?» en los controles difíciles de Contexto. Escrito desde cero para quien no conoce el proyecto: qué es, qué
necesitas, paso a paso con capturas (Playwright), qué significa cada dato, problemas frecuentes; Contexto con conceptos,
recorrido completo con un proyecto de ejemplo y guía de decisión del alcance de la IA. Glosario y «Por dónde empiezo».
Test que comprueba que cada enlace de ayuda apunta a una sección existente. PLAN propio.
