# Changelog

Formato basado en [Keep a Changelog](https://keepachangelog.com/es/1.0.0/). Hasta la 1.0.0, una MINOR por fase del
ROADMAP (`0.<fase+1>.0`).

## [Unreleased]

## [3.23.1] - 2026-12-24

Sin migraciones ni cambios en la API.

### Changed

- **La imagen pasa de Debian 12 a Debian 13**, con la misma versión de Python: Debian 12 dejó su soporte normal en julio de 2026. Con las
  opciones de la imagen, ffmpeg pasa de la 5.1 a la 7.1 y LibreOffice de la 7.4 a la 26.8. No cambian los volúmenes ni los datos.

### Fixed

- **Registrar a la vez dos ubicaciones con el mismo nombre o la misma carpeta** daba a una de las dos peticiones un error 500; ahora
  recibe el aviso de siempre (409). Tampoco se pueden registrar ya a la vez dos carpetas una dentro de otra, ni dos nombres que
  solo cambian en las mayúsculas. Al cambiar el nombre a la vez, el mismo aviso.

### Security

- El CI de `develop` falla si la imagen tiene un aviso alto o crítico con corrección publicada, o uno que se esté explotando activamente. Las
  excepciones, con motivo y fecha de revisión, están en `docker/avisos-excepciones.toml` ([dependencias](docs/plan/DEPENDENCIAS.md)).

## [3.23.0] - 2026-12-24

Sin migraciones. API ampliada y compatible. La opción nueva del escaneo viene apagada.

### Added

- **Rehacer salidas perdidas o dañadas**, opción del escaneo: vuelve a convertir solo los documentos sin cambios cuyo
  Markdown o JSON falta o está dañado, sin reconvertir el proyecto entero. El resultado dice cuántos fueron. Alarga el escaneo
  en carpetas de red ([Escaneo](docs/guides/escaneo.md#salidas-perdidas-o-dañadas)). En la API es `repair_outputs`, también
  en los escaneos programados.

### Changed

- **doc_organize 4.3.0** (antes 4.2.0).
- Donde se pedía «Forzar reconversión» o volver a escanear por una salida que falta o no se puede leer, se propone la opción
  nueva.
- **Reconstruir el contexto con el destino en una carpeta de Windows montada en Docker Desktop** ya no copia todo cada vez,
  solo lo que cambió ([Contexto](docs/guides/contexto.md#construir)).

### Fixed

- Con «Solo convertidos a medias» en Documentos, los recuentos por tipo y subcarpeta contaban todos los documentos.

## [3.22.1] - 2026-12-24

Sin migraciones ni cambios en la API.

### Added

- **`run.log` lleva también los avisos de la ejecución**, con las rutas internas enmascaradas. No van al log del
  contenedor, porque pueden llevar nombres de documentos ([Ejecuciones](docs/guides/ejecuciones.md#detalle)).

### Changed

- **En pantallas estrechas** (menos de 768 px), el tenant activo se ve y se cambia en el menú de usuario. La cabecera cabe
  a 390 y a 320 px sin tapar el título ni el usuario ([Tenants y roles](docs/guides/tenants_y_roles.md)).
- La página de una ejecución guarda los 1000 últimos avisos. Si hubo más, lo dice y enlaza `run.log`.

### Fixed

- La página de una ejecución con miles de avisos se quedaba bloqueada mientras llegaban.
- Al pasar de una ejecución a otra ya no se mezclan los avisos de la primera.

## [3.22.0] - 2026-12-24

Sin migraciones. **Las respuestas del chat no cambian** con los ajustes por defecto.

### Added

- **Partes a la vez al resumir y analizar** en el chat, de 1 a 4, en Administración → Ajustes. Viene en 1 (de una en una,
  como hasta ahora): falta medirlo con un proveedor real ([Chat](docs/guides/chat.md#partes-a-la-vez)).
- **Libro para etiquetar preguntas de control**: `heldout_labeling.py template` lo crea y la guía explica cómo rellenarlo
  ([Etiquetar preguntas de control](docs/guides/etiquetado_chat.md)).
- La medida de respuestas del chat dice también cuántas fuentes esperadas se citan **contando sus copias**. Es otra forma
  de medir, no una mejora del chat, y el umbral sigue comparándose con la cifra de siempre
  ([ADR-019 §14](docs/adr/ADR-019-chat-documental.md)).

### Changed

- **doc_organize 4.2.0** (antes 4.1.0): la clasificación semántica del contexto es más rápida y se puede cancelar. Si se
  corta a medias, al repetirla solo se piden los vectores que faltan. Las asignaciones no cambian.

### Removed

- La búsqueda por documento anterior a la 3.9.0 (`domain/search/index.py`), que ya solo usaba un script de medición, y la
  opción `--engine legacy` de ese script.

## [3.21.0] - 2026-12-24

Sin migraciones. Las copias de seguridad periódicas vienen apagadas.

### Added

- **Copia de seguridad periódica**, apagada por defecto: cada cuántas horas y cuántas se conservan, en Administración →
  Ajustes, con el resultado del último intento (`GET /api/v1/admin/backup`). La hace un worker, la comprueba antes de
  borrar las antiguas y avisa en la campana si falla o no hay espacio
  ([Despliegue](docs/guides/despliegue.md#copias-periódicas)).
- **Tiempos por documento**: cada escaneo que convierte algo deja `tiempos_por_documento.csv` y un resumen en los avisos,
  para elegir el tiempo máximo por documento, que sigue sin límite por defecto.

### Changed

- **Los proyectos se turnan en la cola**: uno con muchas ejecuciones ya no hace esperar a los demás hasta terminarlas
  todas ([Despliegue](docs/guides/despliegue.md#varios-proyectos-a-la-vez)).
- **Construir el contexto solo copia lo que cambió** y **se puede cancelar mientras copia**. Al cancelar siguen el contexto
  y el sitio anteriores ([Contexto](docs/guides/contexto.md#construir)). Con el destino en una carpeta de Windows montada
  en Docker Desktop se sigue copiando todo, porque redondea las fechas (G88).
- Si construir el contexto falla al copiar, `context.json` y el historial se quedan como estaban. Antes guardaban ya la
  construcción nueva.

### Fixed

- Una copia de seguridad hecha mientras se borra un proyecto ya no vuelve a crear vacía su caché.

## [3.20.0] - 2026-12-24

Migración `3012` (automática al arrancar). **Al reconstruir, los documentos excluidos que habían vuelto al contexto por
cambiar su original quedan fuera otra vez**; «Construir» y «Revisar clasificación» dicen cuántos son.

### Added

- **doc_organize 4.1.0** (antes 4.0.0).
- **Palabras clave completas** ([ADR-021](docs/adr/ADR-021-decisiones-y-palabras-clave.md)): cada proyecto elige si las
  reglas buscan las palabras clave también dentro de otras palabras, como hasta ahora, o solo completas. Lo cambia el
  propietario; ningún proyecto cambia solo ([Proyectos](docs/guides/proyectos.md#palabras-clave-del-catálogo)).
- **Comparar las dos formas en «Calidad»**: qué documentos cambiarían y, con un Excel de referencia, cuánto acierta cada
  una. Sin IA y sin guardar el contexto (operación `context_keyword_compare`).
- El resultado de construir cuenta los excluidos y lista los documentos cuyo `.json` de conversión no se puede leer.

### Changed

- **Excluir un documento pide confirmación**, con un motivo opcional, y aclara que «Todos los convertidos» en el chat y
  en la búsqueda no mira esta decisión ([Contexto](docs/guides/contexto.md#excluir-un-documento)).
- «Sin convertir» pasa a llamarse «Conversión incompleta» y dice qué hacer en cada caso.

### Fixed

- **Un documento excluido ya no vuelve al contexto al cambiar su original**: sigue fuera y la cola avisa.
- **Decisiones ilegibles**: con `decisions.json` dañado, la web dice qué fichero es y cómo recuperarlo
  (`409 decisions_unreadable`) en vez de dar un error interno, y no construye el contexto.
- Un `gold.json` dañado ya no impide abrir «Calidad».
- Guardar a la vez dos plantillas nuevas con el mismo nombre ya no da un error interno.

## [3.19.1] - 2026-12-23

Sin migraciones ni cambios de configuración. Las búsquedas de duplicados hechas antes de actualizar hay que repetirlas.

### Changed

- **doc_organize 4.0.0** (antes 3.7.0).
- **Versiones solo dentro de la misma carpeta**: `2023/enero.pdf` y `2024/enero.pdf` ya no se toman por versiones de un
  documento. Se reconocen más marcas: `v1.2`, `rev 3`, `borrador`, `- copia` y `(1)`
  ([Duplicados](docs/guides/duplicados.md#qué-es-una-versión)).
- **Una búsqueda de duplicados anterior a esta versión no se puede aplicar** (`409 dedup_rules_changed`): agrupaba de otra
  forma. La pantalla lo avisa; vuelve a buscar.

### Fixed

- **«Recomendado» conserva la versión de número más alto** aunque su fecha sea anterior: `manual_v10` frente a `manual_v9`.
  Antes decidía solo la fecha de modificación.

## [3.19.0] - 2026-12-23

Migración `3011` (automática al arrancar). La búsqueda se rehace entera en la siguiente actualización de cada proyecto.

### Added

- **doc_organize 3.7.0** (antes 3.5.3).
- **Conservar la extensión en el nombre de las salidas** (`acta.pdf.md`), ajuste del proyecto: `acta.pdf` y `acta.docx`
  de la misma carpeta tienen cada uno su conversión. Activado en los proyectos nuevos; los existentes siguen igual. Lo
  ya convertido no cambia hasta «Forzar reconversión», y la página del proyecto avisa si hace falta
  ([Proyectos](docs/guides/proyectos.md#nombre-de-las-salidas)).
- **Páginas que faltan**: el visor dice cuántas páginas no se procesaron o no tienen texto, y Documentos lista todos los
  documentos a los que les falta alguna.
- **Convertidos a medias**: insignia y filtro en Documentos, y recuento en el resultado del escaneo.
- **Originales que ya no están**: el escaneo los cuenta y Documentos los marca. Su conversión se conserva.

### Changed

- **Duplicados**: «Conservar por defecto» empieza en «Recomendado», que conserva la versión más reciente en los
  conflictos de versión y el documento más antiguo en lo demás. Antes conservaba siempre el más antiguo.
- Buscar duplicados tarda menos: consulta varios ficheros a la vez, reintenta los cortes breves de red y no agrupa dos
  veces al incluir nombres parecidos.
- La imagen ya no instala `libmagic1`, que nada usa.

### Fixed

- **Dos documentos con el mismo nombre y distinta extensión ya no se pisan la conversión**: sin el ajuste nuevo, el
  segundo queda como error, con la explicación de cómo resolverlo.

## [3.18.8] - 2026-12-23

Sin migraciones ni cambios de configuración.

### Fixed

- **Una carpeta de red colgada ya no deja sin servicio a las demás ubicaciones.** Cada ubicación tiene su propio límite de
  operaciones a la vez; antes compartían ocho entre todas. La colgada responde «no disponible» al momento, sin agotar el
  plazo en cada petición, y se recupera sola cuando vuelve la red.
- Una operación que caduca antes de empezar ya no se ejecuta después.
- **Revisar un Office antiguo subido (`.doc`, `.xls`, `.ppt`) ya no carga el fichero entero en memoria**: la búsqueda de
  macros lo lee por tramos.

## [3.18.7] - 2026-12-23

Sin migraciones ni cambios obligatorios. Si usas un `docker-compose.yml` propio, incorpora los cambios
([guía de despliegue](docs/guides/despliegue.md#límites-y-proxy-después-de-la-3186)).

### Security

- **Cambio de contraseña**: los fallos en la contraseña actual cuentan para el bloqueo de la cuenta, con el mismo
  contador que el inicio de sesión (`DOW_LOGIN_MAX_ATTEMPTS`). El que la bloquea cierra además la sesión y lleva al
  inicio de sesión. Al cambiarla se renueva también la sesión actual, con cookies nuevas.
- Los intentos fallidos simultáneos se cuentan todos.
- **IP real de los usuarios detrás del proxy**: con el proxy en el mismo servidor, la auditoría registra la IP de cada
  usuario y los límites por minuto (inicios de sesión y escrituras) se cuentan por persona, no entre todos. Por defecto
  solo se confía en la puerta de enlace de la red de Docker; `DOW_FORWARDED_ALLOW_IPS` lo cambia si el proxy está en otro
  sitio. La guía explica cómo comprobarlo.
- **`clamav` sin root, sin capacidades y con `no-new-privileges`**. Conserva las firmas ya descargadas.
- **Límites en todos los contenedores**: memoria de `web` (`DOW_WEB_MEM_LIMIT`, 2g) y procesos e hilos
  (`DOW_PIDS_LIMIT`, 1024; 256 en `clamav`).
- Imágenes base con etiqueta y digest.

### Fixed

- La API ya no deja de responder a los demás mientras recibe un fichero subido o la referencia en Excel de la calidad
  del contexto: la base de datos, el disco y el *hash* van fuera del bucle de eventos. Una subida cortada o cancelada
  en cualquier punto sigue sin dejar reserva de cuota ni fichero a medias.

### CI

- `npm audit --audit-level=high` en el job `frontend`.
- El job `image` comprueba la IP real detrás de un proxy y publica el inventario de la imagen y sus avisos conocidos
  (informativo).

### Documentation

- [ASVS nivel 2](docs/security/ASVS_L2.md) contrastado con el código, con enlace a la evidencia de cada control. Corrige
  la subida de ficheros (existe desde la 3.17), la lista local de contraseñas frecuentes y los enlaces simbólicos.
- Al día las versiones de Python y de doc_organize y los escaneos programados en `docs/plan/`.

## [3.18.6] - 2026-12-23

**Vuelve a exportar los sitios sin conexión que hayas entregado con documentos de terceros**: los ya descargados no se
corrigen solos.

### Security

- **doc_organize 3.5.3** (antes 3.5.2): el sitio sin conexión no interpreta HTML de los documentos, y la comprobación
  previa al ZIP rechaza más contenido activo. Una página a la que no se le pueden quitar las credenciales ya no se
  publica.

### Fixed

- **«Forzar reconversión» no borra lo convertido de una carpeta que aparece vacía** (un montaje caído): esa carpeta
  cuenta como fallida y el registro dice qué hacer.
- Si una página no se puede redactar, se pierde solo el sitio: el contexto recién construido se guarda y el registro
  dice la causa.

## [3.18.5] - 2026-12-22

### Security

- **doc_organize 3.5.2** (antes 3.5.1): `Reorganizer` ya no copia ni borra fuera de la carpeta reorganizada y
  `ContextRegistry` rechaza un slug de dominio inválido antes de leer `domains/<slug>/index.json`. La web no era
  vulnerable por su API (solo reorganiza el contexto recién construido por `ContextBuilder`); sin cambios en la API
  pública ni en las dependencias de la librería.

## [3.18.4] - 2026-12-21

### Changed

- **doc_organize 3.5.1** (antes 3.5.0): refactor interno de la librería (`core/models` como paquete, `ScanCommand`
  dividido, logging perezoso), sin cambios en su API pública ni en sus dependencias.

## [3.18.3] - 2026-12-21

Deuda técnica, sin cambios de comportamiento ni de la API.

### Changed

- Tipado explícito en lugar de `type: ignore`: estado de los turnos de chat, operación del turno, estado agregado de
  las ubicaciones (`/api/health`) y tareas de los ajustes de IA. `ColorSchemeSync` usa `useEffectEvent` en vez de
  desactivar la regla de dependencias (#244).
- Las columnas JSON de `project_contexts` (dominios, ejes, procedencia IA, decisiones y grupos de versiones) y los
  resultados del contexto en la capa anticorrupción tienen tipos (`TypedDict`) comprobados contra doc_organize 3.5.0
  (#244).
- La operación `chat_answer` del worker se divide en el paquete `jobs/operations/chat/` (estado, carga, generación,
  respuesta, documentos y guardado) (#245).
- `integrations/doc_organize/context.py` pasa a ser un paquete (peticiones, plantillas, decisiones, rutas, frescura y
  construcción) y las especificaciones de los asistentes salen a `domain/chat/assistant_specs.py` (#246).

### Fixed

- Ubicaciones: la documentación de despliegue y de carpetas de red monta las ubicaciones también en `worker-chat` y
  `worker-analysis` (#221).

### Tests

- Crear un proyecto que falla a mitad deshace la fila y la carpeta nueva y no filtra el error (#244).

## [3.18.2] - 2026-12-21

### Fixed

- La campana de notificaciones y los avisos de ejecución terminada mostraban las claves (`notifications.…`,
  `runs.notify.…`) en lugar de los textos en la portada: es la única pantalla que no descarga `features.json`. Ahora
  la cabecera la descarga al montarse y se repinta al llegar.
- El aviso de «… ha terminado» se pinta debajo de los diálogos: abajo a la derecha tapaba su botón principal («Crear
  proyecto», «Guardar») hasta que se cerraba (también el origen de un fallo intermitente de `projects.spec.ts`).

## [3.18.1] - 2026-12-20

### Security

- Subidas: un envío que pasa 60 s sin mandar datos se corta con 408 (`upload_timeout`) y libera su reserva de cuota al
  momento, en lugar de retenerla hasta la limpieza de una hora.
- Subidas: en Linux la publicación recorre `_subidas/<subcarpeta>` por descriptores (`O_NOFOLLOW`, `dir_fd`): cambiar
  una carpeta por un enlace entre la comprobación y la escritura ya no la saca de la ubicación. El nombre final se
  fija con `link`, que no pisa un fichero aparecido mientras tanto.

## [3.18.0] - 2026-12-11

### Added

- **Subida de documentos**: arrastrar y soltar ficheros y **carpetas** (se conserva su estructura), **subcarpeta**
  elegida dentro de `_subidas` (hasta 5 niveles, nombres saneados, sin enlaces) y tres envíos a la vez. Lo que no es de
  un tipo admitido se omite sin enviarse. Las opciones de subida incluyen las extensiones admitidas.

### Changed

- **Cuota de subida reservada en la base de datos**: cada fichero reserva su tamaño (`Content-Length`, obligatorio)
  antes de recibirse, en una transacción de escritura (`BEGIN IMMEDIATE`), en vez del candado en memoria de la 3.17. La
  web puede correr con varios procesos sin que se pueda superar la cuota. Estado nuevo `receiving`; las reservas
  huérfanas se borran pasada una hora. Migración `3010` (`uploads.subpath`).

### Fixed

- **Ubicaciones**: «Admite subidas desde el navegador» solo aparecía al editar; ahora también al registrar una
  ubicación de origen de lectura y escritura (`uploads_allowed` en el alta, con la misma regla).
- **Notificaciones**: quien sale de un proyecto (o pasa a otro tenant) deja de ver los avisos de ese proyecto.
- **Escaneos programados**: un disparo fallido queda en la auditoría (`project.scan_schedule_fail`).

### Docs

- ROADMAP: la subida de documentos (3.17) pasa a hecha.

## [3.17.0] - 2026-12-11

### Added

- **Subir documentos desde el navegador**: un editor sube ficheros a la carpeta `_subidas` de una carpeta de origen.
  Pasan por una cuarentena: comprobación del tipo por contenido (rechaza macros y *zip bombs*) y análisis con ClamAV
  (servicio `clamav`, perfil `uploads`); sin respuesta del antivirus no se publica nada y caduca a las 24 h. Límites
  por fichero, por subida y diarios por usuario y proyecto; «escanear después» con valor por omisión administrable.
  Desactivado por omisión: ajuste `uploads_enabled` y «Admite subidas» en la ubicación (rw, de origen). Migración
  `3009`. Guía: [Subir documentos](docs/guides/subidas.md).

## [3.16.1] - 2026-12-11

### Fixed

- **Despliegue**: `docker-compose.yml` no pasaba a los contenedores `DOW_SCHEDULE_TIMEZONE` ni
  `DOW_NOTIFICATION_RETENTION_DAYS` (3.16.0): ponerlas en `.env` no tenía efecto y los escaneos programados usaban UTC.
  Ahora llegan a `web` y a todos los workers.

## [3.16.0] - 2026-12-11

### Added

- **Notificaciones**: campana en la cabecera con los avisos guardados de las ejecuciones propias terminadas (bien o con
  error), aunque la aplicación estuviera cerrada; `GET /api/v1/notifications`, `…/unread-count`, `…/{id}/read` y
  `…/read-all`. Las leídas se purgan a los `DOW_NOTIFICATION_RETENTION_DAYS` (30). Migración `3008`.
- **Escaneo programado**: por proyecto, diario o semanal a una hora (`DOW_SCHEDULE_TIMEZONE`, UTC por omisión), sin
  «forzar reconversión», en nombre de quien lo guarda y con las mismas comprobaciones que uno a mano; lo dispara el
  worker y, con varios workers, una sola vez por franja. `GET|PUT|DELETE /api/v1/projects/{id}/scan-schedule`.

- **Chat**: análisis exhaustivo (`chat_analysis_enabled`, desactivado): «Analizar todo…» estima el coste y recorre todos
  los pasajes que casan con la petición en la cola `analysis` (servicio `worker-analysis`), con cobertura y exportación
  CSV. No pasó su puerta con `gpt-4.1` (ADR-019). `scripts/analysis_labeling.py` prepara el marcado y lo mide.

## [3.15.0] - 2026-12-10

### Added

- **Chat**: modo agente de las preguntas (`chat_ai_agent`, desactivado): el modelo puede buscar más pasajes con
  `buscar_pasajes` antes de responder, con las mismas citas validadas. No mejoró las mediciones con `gpt-4.1`
  (ADR-019). `measure_chat_answers.py --agent` lo mide.
- **Chat**: ajustes de instancia `chat_ai_per_document`, `chat_ai_skip_copies`, `chat_ai_rerank_k` y
  `chat_ai_prompt_version` (prompt `answer_v3`), con el comportamiento anterior por omisión: ninguno mejoró las
  mediciones (ADR-019). `measure_chat_answers.py` mide solo la recuperación (`--retrieval-only`) y prueba cada ajuste.

## [3.14.5] - 2026-12-10

### Changed

- **Frontend**: react-router 8.5.4 y dependencias indirectas al día (`npm update`); `npm audit` sin vulnerabilidades.
  TypeScript sigue en 5.9 (7 bloqueado por openapi-typescript y typescript-eslint).
- **Herramientas**: uv 0.13.13 (antes 0.13.1) y Node 24.24.0 (antes 24.21.0) en la imagen y el CI. Las Actions ya
  estaban en su última versión.
- **Backend**: todas las dependencias a su última versión (`uv lock --upgrade`): docling 2.157.0, huggingface-hub 2.6.0,
  pandas 3.1.2, fastapi 0.166.0, httpx 0.29.0, torch 2.15.0 en la imagen CPU (la GPU sigue en 2.14.1+cu130), etc.

## [3.14.4] - 2026-12-09

### Changed

- **doc_organize 3.5.0** (antes 3.4.3): el chat con Claude por GitHub Copilot ya no falla cuando el modelo escribe una
  frase antes o después del JSON (G76). La 3.5.0 exige Python 3.14, el mismo que ya usa la web.
- **Python 3.14** (antes 3.12) en el backend, la imagen Docker (`python:3.14.11-slim-bookworm`) y el CI. Mismas
  versiones de dependencias en `uv.lock`, ahora con ruedas cp314. Formato de ruff con `py314` (PEP 758: `except A, B:`).

## [3.14.3] - 2026-12-08

### Fixed

- **Contexto**: doc_organize 3.4.3 (antes 3.4.2). Un documento que alguien excluyó del contexto ya no hace que salga
  como «desactualizado», con ese documento como nuevo sin incluir. La 3.14.1 solo lo resolvía para las versiones
  antiguas. El aviso guardado se recalcula en el siguiente escaneo o construcción del contexto.

## [3.14.2] - 2026-12-08

### Fixed

- **Chat con Claude por GitHub Copilot**: doc_organize 3.4.2 (antes 3.4.1). Claude Sonnet 4.6 ignoraba el esquema y
  escribía su propio JSON en un bloque de código, así que «Preguntar», resumir y comparar fallaban; ahora se repite con
  el esquema en el mensaje del sistema (G74). Las herramientas que pide Claude por Copilot llegan en otra `choice` y
  ahora se ven (G75, para los agentes).
- **Inicio de sesión**: un hash de contraseña guardado mal formado cuenta como contraseña incorrecta (401) en vez de
  dar un error 500. pwdlib 0.4.1 y posteriores lanzan `HashVerificationError` en lugar de devolver `False`; se
  registra sin el hash.

### Changed

- **Dependencias**: pwdlib 0.4.2, FastAPI 0.165.2, uvicorn 0.56.0, SQLAlchemy 2.1.10, cryptography 51.0.1, pydantic
  2.14.4 y pydantic-settings 2.16.4. Frontend: Vite 8.4.2, TanStack Query 5.108.7, react-hook-form 7.93.0, marked
  18.4.1, Tabler Icons 3.56.0 y typescript-eslint 8.75.0.

### Security

- **Documentación**: zensical 0.1.5 (antes 0.1.1). La 0.1.2 actualiza rustix y soupsieve por avisos de seguridad; el
  sitio del contexto de los proyectos se genera con ella.

## [3.14.1] - 2026-12-08

### Fixed

- **Contexto**: doc_organize 3.4.1 (antes 3.4.0). Un proyecto que deja fuera las versiones antiguas ya no sale como
  «desactualizado» con esas versiones como documentos nuevos sin incluir después de reconstruir.

## [3.14.0] - 2026-12-08

Chat documental, fase 15 (iteración 3): el resumen y la comparación también se ven mientras se escriben
([ADR-019](docs/adr/ADR-019-chat-documental.md) §13). G49 se cierra sin hacerse
([DOC_ORGANIZE_GAPS](docs/plan/DOC_ORGANIZE_GAPS.md)).

### Changed

- **Chat con IA**: con `chat_ai_stream`, resumir y comparar muestran lo que lleva escrito el modelo, marcado «Sin
  verificar» y solo para el autor, como ya hacía «Preguntar». En un resumen por partes, lo validado de las partes
  terminadas sigue a la vista mientras se escribe la siguiente (como mucho las 50 últimas afirmaciones). La validación,
  el reintento y lo que se guarda no cambian; sin migración ni cambios en la API.

### Dependencies

- CI: `astral-sh/setup-uv` 10.4.2 y `actions/setup-node` 7.2.0 (Dependabot, #198).
- Frontend: 19 dependencias del grupo `frontend` actualizadas (Dependabot, #204).

## [3.13.0] - 2026-12-07

doc_organize 3.4.0 (antes 3.0.0): se retiran los rodeos de G47 y G71
([DOC_ORGANIZE_GAPS](docs/plan/DOC_ORGANIZE_GAPS.md)). Chat documental, fase 15 (iteración 2): la respuesta mientras se
escribe ([ADR-019](docs/adr/ADR-019-chat-documental.md) §12), con doc_organize 3.4.0.

### Added

- **Chat con IA**: la respuesta a «Preguntar» se ve mientras el modelo la escribe, como texto plano marcado «Sin
  verificar», solo para el autor de la conversación; al terminar la sustituye la respuesta validada (mismas citas,
  reintento y validación que antes). Ajuste `chat_ai_stream` (activado por defecto) y `ChatAiOut.stream`.
- **API**: `GET /api/v1/projects/{id}/conversations/{cid}/turns/{tid}/draft` (`TurnDraftOut`: `state` y `claims`), con
  los permisos de la conversación. El borrador no va por los eventos del run.
- **Base de datos**: migración `3006`, columna `chat_turns.draft`.

### Changed

- **Documentos**: lo excluido del proyecto que siga en la caché ya no aparece en el listado ni cuenta en su total, en
  los tipos ni en las subcarpetas (doc_organize 3.2.0, G47: `exclude=` filtra en SQL). Se retira el aviso «lo que de
  ellas siga en la caché aparece aquí».
- **Exclusiones**: el filtro del worker (duplicados, contexto, exportaciones) y la vista previa de «Forzar
  reconversión» usan `CacheExclusions` de doc_organize en vez de su copia del criterio (`PathFilter`, retirado).
- **Chat con IA** (G71): si el modelo no devuelve JSON, doc_organize 3.1.0 repite una vez con el esquema en el mensaje
  del sistema; un modelo que ignora `json_schema` pero sigue el esquema así ya responde (dos peticiones en el uso del
  turno). Si sigue sin JSON, el turno termina como antes en `chat_model_incompatible`. `AiResponseError` y
  `AiStructuredOutputUnsupportedError` se importan de la API pública de doc_organize.

### Dependencies

- `doc_organize` 3.4.0 (wheel de la release v3.4.0, hash en `uv.lock`), con las mismas dependencias que la 3.0.0.

## [3.12.0] - 2026-12-07

Chat documental, fase 15 (iteración 1): reordenación de las fuentes con embeddings
([ADR-019](docs/adr/ADR-019-chat-documental.md) §11, sesión `.ai/sessions/2026-12-06-chat-fase15/`).

### Added

- Ajustes de instancia «Reordenar las fuentes con embeddings» (`chat_ai_rerank`, desactivado por defecto) y «Pasajes
  que se reordenan» (`chat_ai_rerank_candidates`, 60): las preguntas con IA combinan el orden de la búsqueda con la
  similitud de los embeddings (tarea `embed`, RRF). Misma política de destino que las respuestas; los pasajes de
  carpetas «sin IA externa» no se envían a un modelo externo; si falla, sigue el orden de la búsqueda con aviso.
- La respuesta dice «Fuentes reordenadas con embeddings» (`ai.rerank`) y los avisos `rerank_unavailable` y
  `rerank_failed`; el consumo de `embed` aparece en *IA › Consumo*.
- `scripts/measure_chat_answers.py --rerank` y las columnas «Fuentes esperadas en el contexto» y «p95 recuperación».
  Medido con `qwen3.5:9b` y `gpt-4.1`: no cumple la puerta para activarse por defecto (ADR-019 §11).

## [3.11.1] - 2026-12-06

Actualizaciones de seguridad de dependencias; sin cambios funcionales.

### Security

- `dompurify` 3.5.0 (alerta alta: bypass de `SAFE_FOR_TEMPLATES`), `minimatch` 11.0.10 y `filelock` 4.3.3
  (transitiva vía doc_organize); cierra las 32 alertas abiertas de Dependabot.

## [3.11.0] - 2026-12-06

Chat documental, fase 14: asistentes y plantillas de pregunta ([ADR-019](docs/adr/ADR-019-chat-documental.md) §10,
sesión `.ai/sessions/2026-12-06-chat-fase14/`); recuperación por raíz de la palabra y modelo incompatible en el chat con
IA (§9). Migración `3005` de `config.db` (reversible: `alembic downgrade 3004`).

### Added

- **backend**: asistentes y plantillas de pregunta por proyecto (`/api/v1/projects/{id}/assistants`): personales, del
  proyecto (editor y owner) e iniciales de solo lectura (buscar evidencias, resumir, comparar); borrador y versiones
  publicadas inmutables, conflicto de edición (409), archivar, duplicar, borrar (si se usó, archiva), vista previa sin
  modelo e importar/exportar en JSON propio (`doc_organize_web.assistant` v1, 64 KiB). Un turno puede usar uno
  (`TurnCreate.assistant`): el servidor rellena la plantilla, valida las variables y guarda la versión usada
  (`chat_turns.assistant_version_id`). Las indicaciones van al modelo delimitadas y por debajo de las reglas; el
  asistente nunca amplía ámbito, permisos ni límites. Auditoría `assistant.*`.
- **frontend**: página **Asistentes y plantillas** (lista con filtros, editor con variables tipadas, vista previa,
  importar y exportar); selector de asistente o plantilla con sus variables en el chat; el turno muestra «Asistente X
  (vN)».
- **frontend**: las tarjetas de la conversación se contraen y expanden (una a una o **Contraer todo**), con
  `aria-expanded`.

### Changed

- **backend**: la búsqueda por palabras (Buscar en el contenido, el chat sin IA y los pasajes que recibe la IA) busca
  cada palabra tal cual y por su raíz: «teletrabajar» encuentra «teletrabajo», y la forma exacta puntúa más. Sin
  reindexar.
- **backend**: si el modelo de respuestas no devuelve el JSON pedido (p. ej. un proveedor que ignora `response_format`,
  G71), el turno termina con «modelo no compatible» (`chat_model_incompatible`) en vez de un error genérico.

### Fixed

- **backend**: un turno con IA que agota su tiempo durante una llamada (p. ej. **resumir** un documento con un modelo
  local lento) decía «No se ha podido conectar con el servicio de IA»; ahora termina con `chat_turn_timeout` y el
  mensaje dice que un administrador puede subir «Tiempo por turno (s)».
- **frontend**: los ajustes del chat con IA (pasajes, tokens de contexto, llamadas y tiempo por turno, respuestas a la
  vez) salían en Administración › Ajustes sin nombre ni explicación.

## [3.10.0] - 2026-12-06

Chat documental, fase 13: consulta con IA ([ADR-019](docs/adr/ADR-019-chat-documental.md) §8,
[ADR-020](docs/adr/ADR-020-destino-de-la-ia.md), sesión `.ai/sessions/2026-12-05-chat-fase13/`). doc_organize 3.0.0.
Migración `3004` de `config.db`. Servicio nuevo `worker-chat` (cola `chat`) en `docker-compose.yml`. Veredicto
`GO_CONDICIONAL`: medido con un modelo local de 9B, dos de los cuatro umbrales de calidad no se alcanzan (§8 del
ADR-019).

### Added

- **frontend**: modo **«Responder con IA»** en el chat: respuesta con afirmaciones citadas (`S1…`), avisos de
  cobertura y de destino del modelo, progreso por fases, cancelación, fuentes y uso del turno. **Resumir** un
  documento y **comparar** dos versiones. Tarjeta «Chat con IA» del proyecto.
- **backend**: turnos con IA como jobs de la cola `chat` (`chat_answer`): recuperar pasajes, comprobar la ventana del
  modelo, generar con salida estructurada, validar las citas (cita literal en una fuente suministrada) con un reintento
  y componer el texto en el servidor. Ninguna cita inválida se publica. Presupuesto por peticiones HTTP reales y nueva
  autorización antes de cada llamada.
- **backend**: tarea `answer` en la configuración de IA con su destino (`local` o `external`, ADR-020), su huella y
  `PUT /projects/{id}/chat-ai`; las carpetas «sin IA externa» no se envían a un modelo externo.
- **backend**: `scripts/measure_chat_answers.py`, medición con cifras agregadas frente a los umbrales de la fase.

### Changed

- **backend**: doc_organize 2.17.0 (formato de conversión 2, L-23…L-27; trae docling 2.156 y docling-core 2.109).
  Resuelve G53–G57, G59, G62 y G67–G69. Con los JSON del formato 2 (`conversion.format_version >= 2`), el índice de
  pasajes usa las `labels` de Docling y las tablas en Markdown con su cabecera en vez de las heurísticas de tripletas,
  toma las descripciones automáticas de `image_descriptions`, el título de `document_title` y el número de páginas
  del inventario sin abrir el original. Los JSON anteriores siguen las reglas de la fase 12. Las reglas cambian
  (`BUILD_VERSION = 2`): el índice se rehace entero en el siguiente escaneo o con «Actualizar la búsqueda». El
  recuento de páginas de los PDF anteriores usa `doc_organize.count_pages` en vez del cerrojo interno de Docling, y
  `pypdfium2` deja de ser dependencia directa. Un test de integración compara los pasajes con `doc_organize.iter_passages`.
- **backend**: prompt `answer_v2` del chat con IA. Responde con lo que digan las fuentes aunque sea en parte y deja en
  «gaps» lo que falte; con `answer_v1` los modelos locales pequeños se abstenían aunque la fuente esperada respondiera.
  El esquema enviado limita la respuesta a 8 afirmaciones y 2 citas por afirmación, para que quepa en el tope de
  salida.

- **backend**: doc_organize 2.16.0. Trae la API que la fase 13 del chat documental (consulta con IA) necesita: la tarea
  `answer`, las respuestas fundamentadas con validación determinista de citas (`validate_citations`) y las
  capacidades del modelo (`LlmClient.model_info`). Resuelve G63–G65 (L-20…L-22). Sin cambios visibles todavía: la
  configuración y el uso de la tarea `answer` llegan con la fase 13.
- **backend**: doc_organize 3.0.0 (docling 2.156.0). El chat con IA cuenta los tokens de cada petición con el proxy
  (`LlmClient.count_tokens`, `/utils/token_counter`) antes de llamar al modelo: si no cabe en su ventana, el turno
  termina como modelo incompatible sin gastar la llamada, y el truncado se detecta frente a ese recuento. Si el proxy
  no sabe contar, sigue la estimación por caracteres. Resuelve G70. La 3.0.0 retira GitHub Copilot de la librería,
  que la web no usaba.

### Removed

- **deps**: la regla de versiones publicadas hace al menos 2 semanas ([ADR-001](docs/adr/ADR-001-stack-y-proyecto-aparte.md)
  §6, decisión del mantenedor): sin `exclude-newer` ni sus exenciones en `backend/pyproject.toml`, sin `npm run safe`
  (`--before`) y sin `cooldown` en Dependabot. Siguen los lockfiles con hash, las versiones exactas y el CI en cada PR.

## [3.9.0] - 2026-12-05

Chat documental, fase 12: consulta sin IA ([ADR-019](docs/adr/ADR-019-chat-documental.md) §7, sesión
`.ai/sessions/2026-12-04-chat-fase12/`). doc_organize sigue en 2.15.2. Migración `3003` de `config.db`
(conversaciones). La búsqueda pasa al índice de pasajes: se rehace en el siguiente escaneo o con «Actualizar la
búsqueda», y hasta entonces dice que no está preparada.

### Added

- **frontend**: **Chat** en el menú del proyecto, en modo «Buscar sin IA»: conversaciones privadas (crear, buscar,
  renombrar y eliminar con confirmación) con consultas de búsqueda (palabras, frase exacta o código), recuento exacto
  por dominio, tipo, carpeta, estado de clasificación o versión y listado paginado. El ámbito se ve siempre (contexto
  organizado o todos los convertidos, vigentes o históricas, carpetas, dominios, tipos y etiquetas) y se avisa cuando
  cambia entre consultas. Cada búsqueda muestra sus fuentes `S1…` con el fragmento resaltado, la cobertura parcial con
  sus motivos y, sin coincidencias, reformulaciones, sin presentarlo nunca como «no existe». Ninguna consulta invoca un
  modelo. Guía: [Chat](docs/guides/chat.md).
- **frontend**: el visor abre una fuente en su sección, resalta la cita (o dice que no la encuentra) y marca las
  descripciones automáticas de imágenes, que no son contenido del documento.
- **backend**: índice de pasajes por generación (`/data/projects/<id>/passages/`) con secciones, páginas y tipos
  (`text`, `table`, `generated`, `index`, `repeated`), texto repetido e índices ocultos salvo petición, tablas asociadas
  al Markdown por orden y contenido, y cobertura de páginas de los PDF (cuenta las páginas del original).
- **backend**: API de conversaciones y turnos (`/projects/{id}/conversations…`), opciones del ámbito
  (`/projects/{id}/chat/scope`), imagen del visor normalizada (`/projects/{id}/outputs/image`, referencias con `\`) y
  anotaciones del documento (`/projects/{id}/outputs/annotations`). Los turnos son idempotentes (`client_turn_id`) y se
  revalidan al leerlos con los permisos y exclusiones del momento.
- **backend**: ajustes administrables `chat_enabled` (activado) y `chat_retention_days` (0 = sin purga), en la sección
  «Chat documental» de Ajustes; el primer ajuste booleano se edita con un interruptor.
- **backend**: `scripts/measure_chat_baseline.py --engine passages` (por omisión) mide el índice de pasajes; `--engine
  legacy` conserva la medición de la fase 11.
- **backend**: prueba de integración (fuera del CI) del escaneo real al índice de pasajes con cobertura de páginas.
- **backend**: el arnés de evaluación de la recuperación acepta `superseded_sources`, las versiones anteriores de cada
  fuente esperada. No cuentan como acierto, y el informe dice en cuántas consultas una de ellas sale por delante de la
  versión vigente.
- **docs**: fase 11 del chat documental cerrada. Una persona revisó las etiquetas de las consultas, y el ADR-019 §5
  recoge los criterios y la nueva medición: recall@10 0,60 y p95 0,13 s.
- **docs**: guía del chat, ADR-019 §7 (decisiones, contratos cerrados y medición de cierre) y huecos G67–G68.

### Changed

- **backend**: «Buscar en el contenido» usa el índice de pasajes con el mismo contrato: las palabras son opcionales y
  ordenan por relevancia (antes había que tener todas), las palabras vacías no cuentan, y frases y códigos son
  obligatorios. Con las 46 consultas etiquetadas, recall@10 pasa de 0,60 a 0,89 (preguntas naturales, de 0,18 a 0,82)
  y el p95 queda en 0,12 s. El título de cada resultado es el primer encabezado del Markdown, como antes.
- **backend**: el Markdown convertido sin su JSON (versiones muy antiguas de doc_organize) ya no se indexa (motivo
  `no_json`); reconviértelo para encontrarlo.
- **backend**: `pypdfium2` pasa a dependencia de ejecución (recuento de páginas).

### Fixed

- **frontend**: el visor muestra las imágenes cuyas referencias se escribieron con `\` (salidas generadas en Windows,
  G59).

## [3.8.0] - 2026-12-04

Chat documental, fase 11: inspección y línea base ([ADR-019](docs/adr/ADR-019-chat-documental.md), sesión
`.ai/sessions/2026-12-04-chat-fase11/`). Sin migraciones de `config.db` ni cambios de doc_organize (2.15.2). El índice
de búsqueda pasa al esquema 2: se rehace en el siguiente escaneo o con «Actualizar la búsqueda», y hasta entonces la
búsqueda dice que no está preparada.

### Fixed

- **backend**: «Buscar en el contenido» aplica la exclusión efectiva del proyecto
  ([ADR-017](docs/adr/ADR-017-exclusion-efectiva.md)) al consultar: lo que está en una carpeta excluida no aparece ni
  cuenta en el total, aunque siga en el índice. Antes solo filtraba por carpeta de origen.
- **backend**: los documentos más largos que lo indexado (2 000 000 caracteres) se marcan (`truncated` en cada
  resultado y `truncated_total` en la página); antes se cortaban sin avisar.
- **backend**: la búsqueda distingue «índice no disponible» (`index_status: missing`) y «en construcción»
  (`building`) de «sin resultados».
- **backend** (hotfix): la búsqueda vuelve a respetar su tope de 5 s. El fragmento de cada resultado tardaba hasta
  3,8 s en un documento grande cuando la consulta llevaba palabras cortas como «de» o «la», y no se podía cortar; en el
  corpus de prueba, 4 de 46 consultas tardaban de 5,4 a 9,7 s. Ahora el fragmento solo marca las palabras de 4 letras o
  más, y los resultados que no llegan a tiempo salen sin fragmento: las consultas formadas solo por palabras vacías
  tardan como mucho 3 s, y las 46 consultas de prueba, menos de 0,5 s. Los resultados, su orden y el total no cambian.

### Added

- **frontend**: la página de búsqueda muestra esos estados, la marca «Buscado solo en su comienzo», un aviso con los
  documentos truncados y una nota de que las carpetas excluidas no aparecen.
- **backend**: `scripts/measure_chat_baseline.py`, medición reproducible de los artefactos de conversión y de la
  búsqueda que solo escribe cifras agregadas (con `--build-index`, un índice temporal local para carpetas sin
  `search.db`); arnés de evaluación de la recuperación
  (`app/domain/search/evaluation.py`: Recall@k, nDCG@k, MRR, latencias) y corpus sintético de los tests.
- **backend**: prueba de integración (fuera del CI) que repite la validación de PDF nativos, escaneados y mixtos del
  prompt del chat con Docling y OCR reales; pasa con doc_organize 2.15.2 y Docling 2.142.0.
- **docs**: ADR-019, sección «Chat documental» del ROADMAP (fases 11–15) y huecos G53–G66 de doc_organize.

## [3.7.3] - 2026-12-04

OCR de los PDF mixtos y revisor con nombres de fichero de macOS, con doc_organize 2.15.2 (incluye la 2.15.1). Sin
migraciones ni cambios en el contrato; se actualiza desde la 3.7.2 cambiando la imagen.

### Fixed

- **backend**: doc_organize 2.15.1. Los PDF mixtos (páginas nativas y escaneadas) pasan por OCR: antes la conversión
  solo miraba la nota global de Docling, que ignora las páginas sin texto, y el documento quedaba en la caché como
  convertido sin el texto de las páginas escaneadas (lo detectó la auditoría del chat documental). Los PDF mixtos que ya
  están en la caché no se reprocesan solos: hace falta que el fichero cambie o un escaneo con
  [«Forzar reconversión»](docs/guides/escaneo.md#forzar-reconversión).
- **backend**: doc_organize 2.15.2. «Propuestas del revisor» propone también para los documentos con tildes en el
  nombre escritas en otra forma Unicode (ficheros creados en macOS): antes el revisor rechazaba su clave y esos
  documentos se quedaban sin propuesta.

## [3.7.2] - 2026-12-04

Excel de la caché con los metadatos de cada fichero y `ia-iso42001` revisada, con doc_organize 2.15.0. Sin migraciones
ni cambios en el contrato; se actualiza desde la 3.7.1 cambiando la imagen.

### Changed

- **backend**: doc_organize 2.15.0. El Excel de la caché añade tamaño, tipo, fecha de creación, permisos y propietario de
  cada fichero; el propietario, igual que en el ZIP, solo si el proyecto lo guarda y quien exporta es owner del proyecto
  o administrador. La plantilla `ia-iso42001` reconoce mejor las evaluaciones de impacto y las fichas técnicas (mismos
  valores: las decisiones se mantienen).

## [3.7.1] - 2026-12-04

Plantilla `calidad` renombrada a `calidad-iso9001` y ampliada, con doc_organize 2.14.0, y corrección de privacidad en
«Exportar ZIP». Sin migraciones ni cambios en el contrato; se actualiza desde la 3.7.0 cambiando la imagen.

### Changed

- **backend**: doc_organize 2.14.0. La plantilla incluida `calidad` pasa a llamarse `calidad-iso9001` y añade dominios
  por bloques de ISO 9001 (Contexto y Liderazgo, Riesgos y Oportunidades, Recursos y Competencia, Operación), los tipos
  de las SGI y marcos normativos, sin quitar ningún valor: las decisiones se mantienen. `sgi-integrado` añade los marcos
  ISO/IEC 27002, ISO 45001, ISO/IEC 42001 y RIA.
- **backend**: el nombre `calidad` ya no sale en las listas, pero los proyectos que lo guardaron siguen abriendo
  `calidad-iso9001` (hasta doc_organize 3.0), y no se puede usar para una plantilla personalizada.
- **docs**: guía de plantillas con «¿Cuál elijo?» y el aviso del cambio de nombre.

### Security

- **backend**: `cache_export.json` (dentro de «Exportar ZIP») llevaba el propietario de cada fichero a cualquier
  miembro que exportara, aunque la lista de documentos solo se lo muestra a los owners del proyecto y a los
  administradores. Ahora solo lo lleva si quien lanzó la exportación es owner del proyecto o admin al ejecutarse.
  Afecta solo a proyectos con «Guardar el propietario de cada fichero» activado (desactivado por defecto).

## [3.7.0] - 2026-12-03

Plantillas de taxonomía: tres nuevas (ENS, ISO/IEC 42001 y Reglamento de IA) y `sgi-iso27001` revisada, con
doc_organize 2.13.0. Sin migraciones ni cambios en el contrato; se actualiza desde la 3.6.x cambiando la imagen.

### Added

- **backend**: doc_organize 2.13.0, con tres plantillas incluidas nuevas: `ens` (Esquema Nacional de Seguridad),
  `ia-iso42001` (ISO/IEC 42001) e `ia-reglamento-ue` (Reglamento (UE) 2024/1689 de IA). Aparecen en el catálogo
  Plantilla del paso «Taxonomía» y en Administración → Plantillas de taxonomía.

### Changed

- **backend**: con doc_organize 2.12.0, la plantilla `sgi-iso27001` añade los dominios Incidentes, Proveedores,
  Operaciones y Tecnología, Personas y Protección de Datos y seis tipos, sin quitar ni renombrar valores: las decisiones
  se mantienen. Reconstruye el contexto de los proyectos que la usan tal cual. Sin migraciones ni cambios en el
  contrato.

## [3.6.1] - 2026-12-03

### Changed

- **backend**: doc_organize 2.11.0. La plantilla incluida `sgi-integrado` añade los dominios Personas, Protección de
  Datos y Cumplimiento Legal, los tipos Acuerdo y Guía y los marcos LOPDGDD, LSSI-CE, ISO 14001 y NIST CSF, sin quitar
  ni renombrar valores: las decisiones se mantienen. Reconstruye el contexto de los proyectos que la usan tal cual.
  Sin migraciones ni cambios en el contrato.

## [3.6.0] - 2026-12-03

Taxonomías: el detalle por eje de «Comprobar manifiesto», «Comprobar plantilla» sin copiarla y las plantillas
incluidas corregidas de doc_organize 2.10.0. Sin migraciones ni cambios en el contrato; se actualiza desde la 3.5.0
cambiando la imagen. Reconstruye el contexto de los proyectos que usan una plantilla incluida tal cual para aplicar
las nuevas; las decisiones se mantienen (mismos slugs).

### Added

- **frontend**: «Comprobar manifiesto» enseña el **detalle por eje**: documentos por valor (y los valores sin
  ninguno), los empates con los términos que suma cada valor, los documentos sin valor por poco (puntuación, términos
  encontrados y los que faltan), el resto sin valor, las palabras clave que no aparecen en ningún documento y los
  términos compartidos entre valores. La tabla gana la columna «Conflictos / con valor». Sin cambios en el contrato: el
  informe ya traía estos datos.
- **frontend**: **Comprobar plantilla** en el paso «Taxonomía» con el catálogo Plantilla: mide la plantilla elegida
  contra los documentos del proyecto sin copiarla al manifiesto (`taxonomy_check` con su Markdown; rol editor).
- **docs**: guía [Taxonomías](docs/guides/taxonomias.md): qué es cada pieza (plantilla, manifiesto, perfil de la
  taxonomía y del proyecto), qué campos lee cada mecanismo (reglas, semántica, IA), cómo puntúan las reglas en el
  dominio y el tipo (aciertos ÷ términos, subcadenas) y en las etiquetas (palabras completas, términos distintos), cómo
  leer «Comprobar manifiesto» y su detalle, y cuatro ejemplos completos con su fichero, verificados con la librería.
- **docs**: guía [Plantillas de taxonomía](docs/guides/plantillas_taxonomia.md): gestionarlas, comprobarlas y usarlas
  en un proyecto, y las incluidas con su medición por reglas.

### Changed

- **backend**: doc_organize 2.9.0 → 2.10.0 (wheel por URL con hash, ADR-006), con las **plantillas incluidas
  corregidas** (G48): mismos slugs, pocas palabras clave por valor y ninguna compartida; las SGI añaden el eje de
  etiqueta `marcos` y `calidad` trae perfil para la IA. En un corpus real, los tipos incoherentes con el nombre del
  documento bajan del 82 % al 3 % (`calidad`), del 42 % al 6 % (`sgi-integrado`) y del 31 % al 1 % (`sgi-iso27001`).
  Firmas de la capa anticorrupción verificadas en `v2.10.0`.
- **frontend**: el editor del manifiesto describe su formato real (front matter YAML con `schema: 2` y `axes`; debajo,
  el perfil) y su resumen lista los ejes con su número de valores; el agente dice «No mejora en todos los ejes
  (cobertura y conflictos)»; el editor de plantillas enlaza la guía de Taxonomías.
- **docs**: `contexto.md` describe la aplicación actual paso a paso, sin marcas de versión ni historia, y remite a las
  dos guías nuevas para diseñar la taxonomía. Corrige el orden de clasificación (reglas, decisiones, semántica, IA).
  G48 pasa a resueltos; G49 sigue abierto con su medición (no pasa la puerta de la librería); G50 se descarta.

## [3.5.0] - 2026-12-01

Ayuda: la aplicación sirve su documentación en `/docs/` y la enlaza desde la cabecera y la página de acceso. Sin
migraciones ni cambios en el contrato; se actualiza desde la 3.4.0 cambiando la imagen.

### Added

- **backend, frontend, docker**: **Ayuda**. La aplicación sirve el sitio de documentación (Zensical) en `/docs/`, sin
  iniciar sesión, y la interfaz lo enlaza en una pestaña nueva (icono en la cabecera y enlace en la página de acceso).
  El sitio va dentro de la imagen (etapa `docs-build` del `Dockerfile`, `DOW_DOCS_DIR=/app/docs`) y se sirve con su
  propia CSP, que admite solo los scripts inline del tema por su hash `sha256`. Fuera de `/api` y de OpenAPI: sin
  cambios en el contrato.

### Changed

- **docs**: el sitio usa las fuentes del sistema (`font = false` en `zensical.toml`) en lugar de Google Fonts, para
  verse sin Internet y dentro de la CSP de la aplicación.

## [3.4.0] - 2026-11-30

Ubicaciones con su ruta, subcarpetas reales en Documentos, un «Ordenar por» que se nota y filtros de Contexto sobre
todos los dominios. Adopta doc_organize 2.9.0. Sin migraciones; se actualiza desde la 3.3.1 cambiando la imagen.
Reescanear un proyecto rellena el tipo de sus documentos de Office.

### Added

- **backend, frontend**: el origen y el destino de un proyecto muestran la **«Ruta para mostrar»** de su ubicación más
  la subcarpeta, con el separador de esa ruta y un botón **Copiar**, y el nombre enlaza a la ficha de la ubicación (ficha
  y lista de proyectos, Escanear). `LocationRef` gana `display_path`. El formulario de proyecto la muestra en los
  desplegables.
- **backend, frontend**: Contexto: fila **«Todos los dominios»** (por defecto) en la tabla de dominios
  (`all_domains=true` en `GET /context/documents`; 422 con `domain`), recuentos por valor de eje **con los filtros
  activos** (`GET /context/documents/axes`, sin el filtro del propio eje), «N de M» por dominio, texto de dónde se busca
  y **Quitar filtros**.
- **backend, frontend**: Documentos: filtro por **subcarpeta real** (doc_organize 2.9.0). Selector «Subcarpeta» con el
  recuento de cada una y migas para volver; `GET /documents/subfolders` y `subfolder` en `GET /documents` y
  `/documents/mime-types` (422 `subfolder_invalid` con `..` o con varias carpetas de origen sin elegir una). El filtro
  de carpeta pasa a «Carpeta de origen» y solo aparece si hay varias (con una, siempre decía «Raíz»).

### Changed

- **backend**: doc_organize 2.8.0 → 2.9.0 (wheel por URL con hash, ADR-006). Firmas de la capa anticorrupción
  verificadas en `v2.9.0`. Los documentos de Office reciben su tipo MIME al reescanear (en la imagen no había
  `/etc/mime.types`).

### Fixed

- **frontend**: Contexto: los filtros parecían no filtrar. Actuaban solo dentro del primer dominio, seleccionado por
  defecto, mientras el número de cada opción era del corpus entero. «La IA propuso otro» vacío explica por qué con
  «Todos los documentos».
- **frontend**: Documentos: «Ordenar por». El primer clic en el sentido fijaba el orden que ya se veía (parecía no
  hacer nada); la fila resalta el dato ordenado; «Tipo» sale desactivado si ningún documento lo tiene; fuera «Fecha de
  creación», que en el servidor (Linux) no existe y no cambiaba nada.

## [3.3.1] - 2026-11-29

Corrige la estimación de tiempo de «También los ejes de etiqueta vacíos». Sin cambios en el backend ni migraciones; se
actualiza desde la 3.3.0 cambiando la imagen.

### Fixed

- **frontend**: el aviso de coste de «También los ejes de etiqueta vacíos» estima unos 40 s por documento (antes 27 s,
  un 36 % más según la medición de la librería). En la construcción real de CALIDAD_VD con la 3.3.0 cada llamada tardó
  unos 40 s, frente a unos 22 s sin la casilla. La ayuda de la casilla y la guía dicen «en torno al doble».

## [3.3.0] - 2026-11-29

Adopta doc_organize 2.8.0: «Todos los documentos» puede rellenar también los ejes de etiqueta vacíos. Sin endpoints
nuevos ni migraciones; se actualiza desde la 3.2.0 cambiando la imagen.

### Added

- **backend, frontend**: doc_organize 2.8.0 y la casilla **«También los ejes de etiqueta vacíos»** con «Todos los
  documentos», al construir y en «Comparar cambios» (`ai_scope="all_axes"`): en la misma llamada, la IA rellena además
  los ejes que solo etiquetan y están vacíos (por ejemplo, uno `rules: false` como una acción de migración); no cambia
  lo que pusieron las reglas en ellos. Desmarcada por defecto. El aviso de coste estima un 36 % más y avisa de que 1
  respuesta de cada 100 se cortó en la medición de la librería. Solo con plantilla o manifiesto (422 si no).

### Changed

- **backend**: doc_organize 2.7.0 → 2.8.0 (wheel por URL con hash, ADR-006). Firmas de la capa anticorrupción
  verificadas en `v2.8.0`.

## [3.2.0] - 2026-11-29

Adopta doc_organize 2.7.0: la IA sobre todos los documentos al construir el contexto y al comparar cambios. Sin
endpoints nuevos; una migración aditiva (`3002`). Se actualiza desde la 3.1.0 cambiando la imagen (la migración se
aplica al arrancar).

### Added

- **backend, frontend**: doc_organize 2.7.0 y «Todos los documentos» (`ai_scope="all"`) al construir el contexto y en
  «Comparar cambios»: la IA clasifica dominio y tipo de material de todos los documentos y sustituye lo de las reglas
  (lo decidido por personas no se pregunta; los ejes que solo etiquetan no se piden). Solo con plantilla o manifiesto
  (422 si no). Antes de lanzar, aviso con el tiempo estimado (documentos con dominio y sin clasificar), de privacidad
  con un modelo externo y del tope de documentos por ejecución.
- **backend, frontend**: `replaced` (ejes en que la IA cambió el valor de las reglas) en el resultado de la
  construcción, en la prueba en seco y en el log de la ejecución.
- **backend, frontend**: propuesta de las reglas para el tipo de material (`rules_material_type` y su confianza) en el
  detalle del documento cuando difiere del tipo final. Migración `3002` aditiva (dos columnas nulas); los contextos
  anteriores las dejan vacías hasta reconstruir.
- **frontend**: en «Comparar cambios», columna «Siempre el más frecuente» por eje (`majority_value` y
  `majority_accuracy`), para ver si la clasificación supera asignar siempre el valor más común.

### Changed

- **backend**: doc_organize 2.5.0 → 2.7.0 (wheel por URL con hash, ADR-006). Firmas de la capa anticorrupción
  verificadas en `v2.7.0`.
- **frontend**: el dominio `sin-clasificar` (en borrador desde doc_organize 2.6.0) se muestra como «Por debajo del
  umbral» en lugar de «Borrador».

## [3.1.0] - 2026-11-27

Mejoras de la interfaz de administración y navegación, sin cambio de contrato HTTP ni migraciones. Sigue con
doc_organize 2.5.0; se actualiza desde la 3.0.0 cambiando la imagen.

### Added

- **frontend**: el menú lateral se contrae a una barra de iconos en pantallas anchas (botón en la cabecera; se recuerda
  en el navegador). Los enlaces conservan su nombre accesible y lo muestran en un aviso; los grupos «Acceso» e «IA» se
  ven como iconos seguidos. En móvil no cambia.
- **frontend**: en el formulario de un rol, los permisos se agrupan como el menú (Proyectos, Acceso, Plantillas de
  taxonomía, Auditoría), cada grupo con su leyenda.
- **frontend**: en IA › Configuración, «Duplicados por contenido» sin modelo dice «Desactivada: sin modelo» en la
  tabla y en el panel, recomienda el alias `doc-organize-dedup` y ofrece escribirlo (sin guardar solo).
- **frontend, docs**: regla del proyecto para formularios: etiqueta → campo → descripción → error, fijada en el tema
  para todos los campos, para que los de una misma fila queden alineados en formularios de varias columnas
  (`.github/instructions/frontend.instructions.md`).

### Fixed

- **frontend**: el filtro «Operación» de Ejecuciones solo ofrecía 4 de las 21 operaciones; ahora todas, en orden
  alfabético y con búsqueda (`tsc` falla si falta una). Los filtros pasan a Buscar, Operación y Estado.
- **frontend**: Plantillas de taxonomía con nombre y acciones en una línea; Ajustes con las columnas alineadas entre
  secciones (anchos fijos compartidos); Auditoría con fecha y acción en una línea y los detalles completos como lista
  `clave: valor` en una columna más estrecha.

### Changed

- **backend, frontend, docs**: sin restos de GitHub Copilot (retirado en la 2.1): fuera las menciones de los
  comentarios, los tests que comprobaban que no aparecía y las guías de IA y despliegue; nota de la 3.0 en ADR-014. Solo
  queda el paso de «Actualizar a la 3.0» que pide borrar `DOC_ORGANIZE_GITHUB_*` del entorno. Sin cambio de contrato.

## [3.0.0] - 2026-11-27

Versión **mayor**: rompe el contrato HTTP y la ruta de actualización a propósito para retirar la compatibilidad
heredada de la 1.x y la 2.x, tipar los resultados de las ejecuciones y partir de una línea base de migraciones
([plan](docs/plan/VERSION_3.0.md), [ADR-018](docs/adr/ADR-018-linea-base-de-migraciones.md)). Sigue con doc_organize
2.5.0. **Antes de actualizar**, lee «Actualizar a la 3.0» en [despliegue](docs/guides/despliegue.md):

- solo se actualiza desde la **2.7.x o la 2.8.x** (desde una anterior, instala antes la 2.8.x y arráncala una vez);
- haz una copia de `config.db`; la migración `3001` borra tres columnas heredadas y lista en el log los proyectos con
  colisiones de nombre, que hay que reconstruir;
- quita del entorno las variables de IA de la 1.x y de Copilot (`DOC_ORGANIZE_LITELLM_*`, `DOC_ORGANIZE_GITHUB_*`);
- los clientes propios de la API tienen que regenerarse contra `openapi/openapi.json` (`RunOut`, `QualityRunOut` y
  los campos retirados).

### Changed

- **frontend** (tests): jsdom 30 → 31.0.0. jsdom 31 evalúa las media queries con un ancho fijo de 1024 px, así que la
  prueba del menú en pantallas estrechas pasa a Playwright (`e2e/mobile-menu.spec.ts`, viewport de 375 px) y en Vitest
  queda el cableado ARIA del botón.
- **backend** (**incompatible**, [ADR-018](docs/adr/ADR-018-linea-base-de-migraciones.md)): las 33 migraciones de
  Alembic de la 1.x y la 2.x se sustituyen por una **línea base** con la revisión `0033`, que crea el esquema y las
  filas semilla de la 2.7/2.8 (comprobado contra `tests/fixtures/schema_0033.sql`). Solo se actualiza desde la 2.7.x o
  la 2.8.x: una `config.db` anterior se rechaza al migrar con un mensaje que pide pasar antes por la 2.8.x.
  `scripts/migration_roundtrip.py` pierde el caso especial de la `0024`.

- **backend**: `update_user` (156 líneas) se parte en pasos con nombre: plan del cambio y permisos, guardas del último
  administrador, perfil y rol, contraseña, desbloqueo, estado y auditoría. Sin cambio de comportamiento.
- **backend** (tests): `tests/fixtures/schema_0033.sql` guarda la BD que deja la cadena de migraciones en `0033`
  (DDL y filas semilla) y un test la compara; es la referencia del squash de Alembic de la 3.0
  (`docs/plan/VERSION_3.0.md`). Se regenera con `uv run --frozen python -m tests.schema_snapshot`.
- **backend** (dependencias de desarrollo): `httpx2` 2.16.0 para el `TestClient` de Starlette, que da por obsoleto
  usarlo con `httpx`; `httpx` se queda porque lo usa la IA de doc_organize.
- **backend**: resultados de las ejecuciones tipados por dentro: un modelo Pydantic por operación
  (`app/domain/runs/results.py`, campos opcionales y `extra="allow"`) que las operaciones devuelven y el runner guarda
  con `exclude_unset` (mismas claves y valores en `runs.result`); `parse_result` lee con tolerancia los guardados (si
  no validan, `None` y un aviso con el id del run). Sin cambio de contrato: la API sigue devolviendo diccionarios.
- **backend, frontend** (**incompatible**): `RunOut` (`GET /runs`, `GET /runs/{id}`, `POST /runs/{id}/cancel` y
  `POST /projects/{id}/runs`) es una **unión discriminada por `operation`** (`ScanRunOut`, `ContextBuildRunOut`…) con
  `params` (`ScanParamsOut`…) y `result` (`ScanResult`…, o `null`) tipados. Los resultados se sirven como se guardaron
  (solo las claves escritas, también las desconocidas de versiones anteriores); los informes de doc_organize
  (`EvaluationReport`, `TaxonomyRulesReport`, `TaxonomyAudit`) van enteros. Un resultado guardado que no valida se
  devuelve como `result: null` con un aviso en el log, nunca un 500; unos parámetros que no validan, tal cual.
  `QualityRunOut` se sustituye por `QualityEvaluationOut`, `QualityDryRunOut` y `QualityAuditOut`, con `result`
  tipado. El frontend deja los tipos escritos a mano y las conversiones sobre `params`/`result` (`useFollowedRun` es
  genérico por operación). Clientes propios de la API: regenerarlos contra el nuevo `openapi.json`.

### Removed

Compatibilidad heredada de la 1.x y la 2.x (`docs/plan/VERSION_3.0.md`). Clientes propios de la API: regenerarlos
contra el nuevo `openapi.json`. Pasos en [Actualizar a la 3.0](docs/guides/despliegue.md#actualizar-a-la-30).

- **backend** (**incompatible**): migración `3001`, que borra `context_documents.collision`,
  `project_contexts.collisions_count` y `taxonomy_templates.markdown_v1`. Antes deja en el log un aviso con los ids de
  los proyectos con colisiones (solo ids) para reconstruir su contexto. La bajada a `0033` recrea las columnas sin sus
  valores.
- **backend, frontend** (**incompatible**): `GET /locations/{id}/usage` sin `deleted_projects` (siempre 0 desde la
  migración `0029`) y `LocationProjects.deleted` fuera del dominio.
- **backend, frontend** (**incompatible**): rodeo de G30 (colisiones de nombre de doc_organize 0.13.0): el contexto
  sin `collisions_count`, los documentos sin `collision`, sin el filtro `only=collision`, ni su aviso, su insignia,
  su recuento y sus textos en la interfaz. En las ejecuciones antiguas, el recuento `collisions` ya no se muestra.
- **backend** (**incompatible**): rodeo de G23. El visor ya no reescribe la `source_path` absoluta de los JSON
  convertidos con doc_organize < 0.12.0: muestra solo el nombre del fichero, nunca la ruta del contenedor, hasta
  «Forzar reconversión».
- **backend, frontend** (**incompatible**): `GET /admin/ai-settings` sin `legacy_variables` (ni `AiLegacyVariableOut`)
  y la página de IA sin su aviso: las variables `DOC_ORGANIZE_LITELLM_<CLIENTE>_*` de la 1.x y
  `DOC_ORGANIZE_GITHUB_USERNAME`/`DOC_ORGANIZE_GITHUB_PAT` siguen sin leerse y ya no se avisa de ellas, ni en el error
  de «IA sin configurar».
- **backend** (**incompatible**): `front_matter` de plantillas y manifiesto sin `legacy_format`. Se mantienen
  `implicit_axes` y la migración del texto 1.x al restaurar versiones antiguas del manifiesto.

## [2.8.0] - 2026-11-26

Versión de mantenimiento: pago de la deuda técnica del informe `/tech-debt` de la 2.7.0 sin cambios funcionales.
Ficheros grandes partidos, suite del backend más rápida, dependencias al día y acciones del CI fijadas por SHA. La
única mejora visible es la cabecera en pantallas estrechas. Sigue con doc_organize 2.5.0. Sin migraciones ni
variables nuevas obligatorias. El contrato HTTP no cambia: `openapi.json` solo describe de otra forma (FastAPI 0.162)
el cuerpo de `POST /projects/{id}/runs`.

### Changed

- **frontend**: cabecera en pantallas estrechas: por debajo de `sm`, título abreviado, selector de tenant más estrecho
  y menú de usuario con iniciales (nombre y rol dentro del desplegable); el error al cambiar de tenant flota bajo la
  cabecera. `ConfirmModal` común para 7 confirmaciones, con el error dentro del diálogo; `useExclusionSet`, hooks de
  revisión y calidad en `useReview.ts`/`useQuality.ts`, y `role="alert"` en los fallos de job. Fuera
  `@tanstack/react-virtual` (sin uso).
- **frontend**: los componentes grandes (`ContextPage`, `ReviewPage`, `QualityPage`, `ManifestCard`,
  `AiSettingsPage` y `ScanPage`, de 555 a 1130 líneas) se parten en un fichero por tarjeta o modal; ninguno pasa de
  433 líneas. Sin cambios visibles.
- **backend**: un único filtro de exclusiones (`PathFilter`) también en la vista previa de «forzar»; `get_quality`
  solo trata como «sin decisiones» los errores de dominio; `affected_rows` tipado en lugar de `# type: ignore`;
  alias comunes de paginación (`LimitQuery`, `OffsetQuery`; el contrato no cambia); notas de firmas reverificadas
  con doc_organize 2.5.0.
- **backend**: `api/v1/schemas.py` (1813 líneas) pasa a un paquete con un módulo por área, que reexporta todos los
  esquemas, y `api/v1/context.py` (1024 líneas) a un paquete con un router por subdominio (plantillas, documentos,
  manifiesto, perfil, revisión y calidad). El contrato OpenAPI no cambia.
- **backend** (tests): `config.db` migrada una vez por sesión y copiada en cada test, y Argon2id con parámetros
  mínimos solo en los tests; la suite completa baja de ~26 a ~17 min en local y el job `backend` del CI, de ~11 a
  ~5 min. `test_options_reach_scan_options` ya no carga Docling (de minutos a menos de 1 s); el test de enlaces
  simbólicos se omite si el sistema no permite crearlos; `add_member` común en `conftest.py`.
- **backend** (dependencias): FastAPI 0.143.3 → 0.162.5, Starlette 1.8.0 → 1.10.0, SQLAlchemy 2.1.8, pydantic
  2.14.3, pydantic-settings 2.16.2, alembic 1.20.1; en desarrollo, ruff 0.17.5, mypy 2.4.1 y pytest 9.2.0.
  `openapi.json` describe ahora el cuerpo de `POST /projects/{id}/runs` como `oneOf` con `discriminator`
  (`operation`) en lugar de `anyOf`: mismos esquemas y misma validación; en `schema.d.ts` solo cambian comentarios.
- **frontend** (dependencias): i18next 26 → 27.1.1 y react-i18next 17 → 18.0.1.
- **ci**: acciones fijadas por SHA con la versión en un comentario (checkout v7.0.1, setup-node v7.1.0, setup-uv
  v7.6.0, setup-buildx v4.4.1, build-push v7.4.0); Dependabot las sigue actualizando.
- **docker**: entorno común de los workers en compose (`x-worker-env`); `models-init` sin el HEALTHCHECK de la
  imagen; `.env.example` con `DOW_WORKER_GPU_MEM_LIMIT` y `DOW_SCAN_*`. CI con `timeout-minutes` en cada job.
- **docs**: cabecera de `DOC_ORGANIZE_GAPS.md` al día (G47 abierto), estado del plan, y comentarios e instrucciones
  desfasados.

### Fixed

- **backend**: «Calidad» y las decisiones de revisión comprueban la carpeta `.doc_organize` del destino con el límite
  de tiempo de la ubicación (`DOW_LOCATION_PROBE_TIMEOUT_SECONDS`): un montaje de red colgado ya no bloquea la
  petición, y una carpeta ilegible o un `decisions.json` que no es un objeto JSON se tratan como «sin decisiones» en
  lugar de dar un error 500.

## [2.7.0] - 2026-11-26

Bloquear y borrar usuarios con la garantía de que siempre queda un administrador de la instancia activo, filtros de
usuarios por rol y estado, y exclusión de carpetas en todo el proyecto. Sigue con doc_organize 2.5.0. Migraciones
`0032` y `0033` (aditivas).

### Added

- **Bloquear y borrar usuarios** ([ADR-016](docs/adr/ADR-016-borrado-de-usuarios.md)). En «Administración → Usuarios»,
  cada fila tiene un menú con «Bloquear»/«Desbloquear», «Quitar bloqueo por intentos» y «Borrar».
    - Bloquear es desactivar la cuenta. En la interfaz pasa a llamarse «Bloqueado», y el bloqueo temporal, «Bloqueado
      por intentos». `PATCH /api/v1/users/{id}` admite `reason`, que solo va a la auditoría.
    - Borrar solo se permite si no deja nada huérfano. `GET /api/v1/users/{id}/deletion-check` y
      `DELETE /api/v1/users/{id}` (`204`, o `409 user_has_dependencies` con `reasons`): `self`,
      `last_instance_admin`, `last_manager`, `sole_owner` y `active_runs`.
    - Se borran sus sesiones y pertenencias. Runs y artefactos quedan sin usuario, y la auditoría conserva el nombre
      (`audit_log.actor_name`, migración `0032`, aditiva) y lo muestra como «nombre (borrado)».
- **Siempre un administrador de la instancia activo**:
    - Desactivar, quitar el admin y borrar se serializan con el bloqueo de escritura de SQLite y se vuelven a contar
      tras el cambio (`409 last_admin`).
    - `UserPage.active_instance_admins` deshabilita en la interfaz las acciones del último admin.
    - Aviso en el log al arrancar la web y el worker, y comprobación `instance_admins` en el diagnóstico.
    - Comando nuevo `python -m app.cli recover-admin --username <u> [--reset-password | --password-stdin]`.
    - `PATCH /api/v1/roles/{id}` ya no puede dejar un tenant sin gestores de usuarios (`409 last_tenant_manager`).

- **Filtros de la lista de usuarios por rol y estado**. En «Administración → Usuarios», junto a la búsqueda, se puede
  filtrar por «Rol» y por «Estado». El administrador de la instancia puede además ver solo a los administradores de
  la instancia.
    - `GET /api/v1/users` admite `role_id`, `status` (`active`, `inactive` o `locked`, con la misma regla que la
      insignia de estado) e `instance_admin`. Se pueden combinar entre sí y con `q`.
    - Un rol de otro tenant devuelve una lista vacía, no un error.
    - Los filtros quedan en la URL. Si no hay resultados, «Quitar filtros» los borra.
- **Exclusiones de carpetas en todo el proyecto** ([ADR-017](docs/adr/ADR-017-exclusion-efectiva.md)). Una carpeta
  excluida queda fuera del proyecto: no se escanea y lo que siga en la caché no se usa en duplicados, contexto (ni en
  lo que lo lee) ni en las exportaciones ZIP y Excel.
    - **Exclusiones del proyecto** (propietario), en la página del proyecto: carpetas dentro de las del proyecto (hasta
      100) y patrones de nombre (hasta 30; no se admiten `*` ni `*.*`). `GET`/`PUT /api/v1/projects/{id}/exclusions`,
      migración `0033` (aditiva), auditoría `project.exclusions`.
    - **Carpetas de sistema**: un interruptor excluye `#recycle`, `@eaDir`, `.snapshot`, `~snapshot`, `$RECYCLE.BIN`,
      `System Volume Information`, `Thumbs.db`, `desktop.ini` y `~$*`. Activado en los proyectos nuevos; los
      existentes quedan como estaban.
    - La exclusión efectiva (proyecto, carpeta guardada, ubicación y preset) se copia en el escaneo y en la búsqueda de
      duplicados. El escaneo admite ahora hasta 150 exclusiones por carpeta y 100 patrones.
    - **Duplicados**: «Excluir además en este análisis» (`extra_excluded_paths`); el resultado cuenta los `excluded`.
      Si las exclusiones cambian después de la búsqueda, la pantalla avisa (`exclusions_changed` en
      `GET /duplicates/last`) y aplicarla responde `409 exclusions_changed`.
    - La pantalla de escaneo muestra las exclusiones heredadas del proyecto; el detalle de la ejecución, las que usó; el
      listado de documentos avisa de que lo excluido sigue en la caché (hueco G47 de doc_organize).

### Changed

- **Estados de usuario en la interfaz**: «Desactivado» pasa a «Bloqueado» y «Bloqueado» pasa a «Bloqueado por
  intentos». La API no cambia (`is_active`, `locked_until`).
- **Proyectos nuevos**: se crean con «Excluir carpetas de sistema» activado.
- **`ScanParams`**: los máximos suben a 150 exclusiones por carpeta y 100 patrones. Es compatible con los `run.params`
  guardados.
- **`PATCH /api/v1/roles/{id}`**: responde `409 last_tenant_manager` si quitar `users.manage` deja el tenant sin
  gestores, salvo que actúe un admin de instancia.
- **El problem details** admite campos de extensión RFC 9457, por ejemplo `reasons` en el `409` de borrado.

### Notas

- **Índice de búsqueda**: no aplica las exclusiones, porque se construye desde `Conversión/*.md`, no desde la caché.
- **Caché**: lo excluido sigue en `cache.db` mientras doc_organize no permita borrar por ruta. Es el hueco G47 de
  [DOC_ORGANIZE_GAPS](docs/plan/DOC_ORGANIZE_GAPS.md), y hasta entonces el rodeo es filtrar al leer.

## [2.6.0] - 2026-11-25

Idioma de la interfaz por usuario (español o inglés) e i18n como requisito del frontend. Sigue con doc_organize 2.5.0.
Migración `0031` (aditiva).

### Added

- **Idioma de la interfaz por usuario: español o inglés**. En el menú de usuario, «Idioma» con «Español» (por defecto)
  y «English».
    - Se guarda en el usuario (`users.language`, migración `0031`, aditiva) y se aplica al momento, también a las
      fechas y los números (`en-GB` en inglés).
    - El inicio de sesión usa el último idioma de ese navegador o, sin él, el del navegador.
    - `Me` incluye `language`, y `PUT /api/v1/auth/me/preferences` acepta `language` y/o `color_scheme` (al menos
      uno). No se audita: es una preferencia.
    - Toda la interfaz traducida (`src/i18n/en/`); el test de i18n exige las mismas claves y marcadores en ambos
      idiomas.
    - En inglés, el título de los errores de la API se traduce por su `code` o su estado HTTP. Siguen en español el
      detalle de los errores, el mensaje y el registro de las ejecuciones, las exportaciones y el sitio del contexto.
    - Las peticiones llevan `Accept-Language`; de momento el servidor no lo usa.

### Changed

- **i18n como requisito del frontend**: el test `src/i18n/i18n.test.ts` falla si hay texto visible fuera de `t()`, una
  clave usada que no existe o una clave sin uso. El ejemplo del perfil del proyecto pasa a i18n, el locale de fechas y
  números sale de `INTL_LOCALE` (`src/i18n`) y se quitan 13 claves que no se usaban. Un error sin *problem details* ni
  `statusText` se titula «Se ha producido un error» en lugar de «Error».

## [2.5.0] - 2026-11-25

Buscar por nombre en «Revisar clasificación» y agrupar versiones de un documento aunque cambie el formato, con
doc_organize 2.5.0. Migración `0030` (aditiva y reversible).

### Added

- **Buscar por nombre en «Revisar clasificación»**: junto al motivo, un buscador que mira el título, la carpeta y la
  ruta del documento (y la clave de una decisión sin documento). El total y el número de cada motivo cuentan solo lo
  que coincide (`GET /projects/{id}/context/review?q=`).
- **Agrupar versiones aunque cambie el formato**: casilla en «Contexto e IA del proyecto» (doc_organize 2.5.0
  `version_across_extensions`), desactivada por defecto; la misma versión en varios formatos es vigente entera. La
  construcción registra si se usó (`versions_across_extensions` en `GET /projects/{id}/context`). Migración `0030`.

### Changed

- **doc_organize 2.5.0** (antes 2.4.1): incluye las correcciones de la 2.4.2 (las claves ya no salen en `repr()` y la
  cola de revisión muestra las decisiones de documentos que ya no están) y, en el consumo de LiteLLM, `product`
  `litellm` y el periodo desde que cuenta el gasto (la API de uso lo devuelve; la pantalla no lo muestra).

## [2.4.0] - 2026-11-24

Con doc_organize 2.4.1: la web importa todo desde la API pública de la librería y recoge sus dos correcciones (progreso
del escaneo entre carpetas y duplicados con la misma fecha). Sin migraciones.

### Changed

- **doc_organize 2.4.1** (antes 2.2.0): la capa anticorrupción, los tests y los scripts importan todo desde
  `from doc_organize import …`, porque desde la 2.4.0 la API pública de la librería incluye los 32 nombres que la web
  tomaba de sus submódulos. `clean_text` y `clean_keywords` siguen siendo internos de la librería: el único que los
  usaba, `scripts/bench_properties_strategies.py`, tiene ahora su propia copia. Sin migraciones.

### Fixed

- **Progreso del escaneo entre carpetas**: con doc_organize 2.4.1 la fase «done» de cada carpeta llega con sus unidades
  en lugar de «0/—».
- **Duplicados con la misma fecha**: el documento que se propone conservar ya no depende del orden del escaneo (la ruta
  menor, como en la búsqueda por contenido).

## [2.3.2] - 2026-11-24

Textos de la IA al día y documentación revisada contra el código. Sigue con doc_organize 2.2.0. Sin migraciones.

### Fixed

- **Textos de la IA al día con la 2.2**: los avisos de «sin IA» del contexto y del proyecto, la ayuda de la semántica y
  de «Documentos con IA por ejecución» ya no remiten a «Modelos de IA» (dicen la fila de «Modelos por funcionalidad» o
  IA › Configuración); el botón de guardar la conexión es «Guardar Conexión con LiteLLM»; el aviso sin cifrado ya no
  habla de «usuario» (era de GitHub Copilot), y la presentación de LiteLLM incluye los duplicados por contenido.
- Documentación revisada contra el código de la 2.3.1 (guías de uso y de operación, portadas y contexto para las IA).

## [2.3.1] - 2026-11-23

Los proyectos borrados sueltan sus ubicaciones. Sigue con doc_organize 2.2.0.
Migración `0029` (no se puede deshacer si ya hay proyectos borrados: hacer copia de seguridad antes).

### Fixed

- **Ubicación retenida por proyectos borrados** (opción (a) de C1): al borrar un proyecto, sus ubicaciones de origen y
  destino quedan libres, así que una ubicación que solo usaban proyectos borrados ya se puede borrar o pasar a otro
  tenant. El proyecto borrado conserva su historial de ejecuciones, y qué ubicaciones usaba queda en la auditoría
  (`project.delete`).
    - Migración `0029`: los proyectos ya borrados sueltan sus ubicaciones; solo un proyecto borrado puede quedarse sin
      ellas (CHECK `ck_projects_locations`). No se puede bajar de la `0029` si algún proyecto se ha quedado sin
      ubicación: hay que restaurar la copia de seguridad.
    - `LocationUsageOut.deleted_projects` queda obsoleto (siempre 0); el aviso de «solo la usan proyectos borrados»
      desaparece.

## [2.3.0] - 2026-11-23

Tema claro u oscuro por usuario. Sigue con doc_organize 2.2.0.
Migración `0028` (aditiva).

### Added

- **Tema claro u oscuro por usuario**: en el menú de usuario, «Tema» con «Como el sistema» (por defecto, lo de
  siempre), «Claro» y «Oscuro». Se guarda en el usuario (`users.color_scheme`, migración `0028`) y se aplica al
  momento; si no se puede guardar, vuelve al anterior con un aviso.
    - `Me` incluye `color_scheme`, y `PUT /api/v1/auth/me/preferences` lo guarda (solo el propio usuario; no se
      audita: es una preferencia visual).
    - Sin destello al cargar: `color-scheme.js`, fuera de línea por la CSP, aplica la copia local del navegador antes
      de que arranque la interfaz; al llegar `/me` gana el del usuario.

## [2.2.0] - 2026-11-23

IA por funcionalidad con avisos flotantes y duplicados por contenido; incluye las correcciones previstas para la 2.1.1
(ubicación en uso, volver a «6. Entregar» desde el sitio y menú del proyecto abierto). Con doc_organize 2.2.0.
Migración `0027` (aditiva).

### Added

- **Duplicados por contenido**: dos búsquedas nuevas en Duplicados, sobre el texto de la conversión de lo que no quedó
  agrupado como exacto, versión o nombre parecido:
    - **Mismo contenido**, sin IA: el mismo texto en ficheros distintos.
    - **Contenido parecido (IA)**, con un umbral (0,90 por defecto) y el modelo propio de la tarea `dedup`. Avisa de
      que se envía el texto completo.
- **Grupos por contenido**:
    - Cada grupo muestra la similitud de significado y de texto, y si un documento está contenido en otro
      (columnas nuevas en `duplicate_groups`).
    - **Ver diferencias** compara dos documentos lado a lado como texto plano, sin interpretar HTML.
    - `dedup_preview` acepta `content` y `semantic_threshold`. Si se pide «contenido parecido» sin modelo propio de
      `dedup`, responde 422 `ai_not_configured`.
- **Aplicar en modo mover** lleva también la conversión del documento descartado a `duplicados/Conversión`. Así deja
  de entrar en el contexto y se puede devolver sin volver a convertir.
- **Tarea de IA `dedup`** (Duplicados por contenido), independiente de los embeddings del contexto. Se configura con
  `DOC_ORGANIZE_LITELLM_MODEL_DEDUP` o desde la pantalla. `GET /ai/status` la da por disponible solo con modelo propio.

### Changed

- **IA › Configuración rediseñada**:
    - Arriba, la conexión con LiteLLM.
    - Debajo, una tabla con una fila por funcionalidad. Cada fila dice dónde se usa, su modelo (o el alias
      recomendado), si tiene clave propia, su presupuesto y su última prueba.
    - Cada funcionalidad se edita en un panel lateral.
    - «Probar todos los modelos» los prueba uno tras otro.
- **Resultado de las pruebas en avisos flotantes**:
    - Dicen qué modelo se probó y cuál contestó detrás del alias, la dimensión de los vectores en las de embeddings y
      el tiempo.
    - Los de error se quedan hasta cerrarlos.
    - `AiTestOut` añade `model`, `served_model` y `dimension`.
    - El límite de una prueba cada 10 s pasa a ser por modelo.
- **IA › Parámetros** dice, en cada ajuste, qué funcionalidades lo usan. Los de borrador y agentes pasan a llamarse
  «tareas largas».

### Fixed

- **Borrar una ubicación en uso**: salía «La ubicación ya existe» con «Hay proyectos que usan esta ubicación» y no decía
  cuáles. Ahora el error es «La ubicación está en uso» (`409`, `code: location_in_use`) y nombra los proyectos activos.
  Si solo la usan proyectos borrados, explica que conservan su historial y por eso no se puede borrar todavía. Nuevo
  `GET /api/v1/locations/{id}/usage` (solo admin): el modal de borrado avisa antes de confirmar y no deja borrar.
  Cambiar de tenant una ubicación en uso da el mismo error.
- **«6. Entregar» → «Ver el sitio»**: no se podía volver al paso. El visor tiene «Volver a 6. Entregar» (dirección
  fija, sin depender del historial, en el que también entra la navegación dentro del sitio) y el paso se ve como enlace,
  no como la página actual.
- **Menú «Proyectos»**: con un proyecto abierto ya no navegaba a la lista (solo quedaban sus secciones), y tras borrar
  el proyecto sus secciones seguían en el menú. Ahora «Proyectos» siempre lleva a la lista y debajo va un bloque
  «Proyecto abierto» con su nombre y secciones, que desaparece si el proyecto no existe o está borrado. La ejecución de
  un borrado terminado vuelve a «Proyectos», no al proyecto borrado.

## [2.1.0] - 2026-11-22

Contexto en pasos de trabajo, consumo de IA por ejecución y sin GitHub Copilot. Sigue con doc_organize 2.0.1.
Migraciones `0025` (borra la configuración de Copilot, sin vuelta atrás) y `0026` (tabla `ai_usage`).

### Changed

- **Contexto en pasos de trabajo**: una cabecera común (también en Revisar, Calidad y el sitio) con el estado del
  contexto, el aviso de desactualizado y los pasos **1 Taxonomía → 2 Construir → 3 Resultado → 4 Revisar →
  5 Calidad → 6 Entregar**, más Historial. Antes se pedía construir por encima de la taxonomía con la que se construía.
  Sin contexto se abre en Taxonomía y los pasos 3 a 6 se ven desactivados; con contexto, en Resultado. Cada paso tiene
  su dirección (`?paso=`).
- **Catálogo en el paso Taxonomía**, agrupado en «Sin taxonomía» (**Por carpetas**, antes «Descubrir dominios»;
  **Lista de dominios**, antes «Catálogo propio») y «Con taxonomía» (Plantilla, Manifiesto del proyecto). La API no
  cambia (`discover`, `domains`, `template`, `manifest`). «Construir» dice con qué taxonomía se construye, con
  «Cambiar», y por qué no se puede construir todavía.
- **Manifiesto en orden de trabajo**: estado → «Crear o mejorar con IA» (borrador y agente; plegado si ya hay
  manifiesto) → editor → comprobar y guardar → versiones → borrar.
- **Perfil del proyecto según el catálogo**: siempre con Plantilla; con Por carpetas o Lista de dominios, si hay IA
  configurada o ya existe; con el Manifiesto, solo un aviso si existe un perfil aparte, con «Copiar al cuerpo del
  manifiesto». doc_organize usa `profile.md` con cualquier catálogo, así que nunca se oculta uno que exista.

### Added

- Aviso al salir de la página del contexto con cambios sin guardar en el manifiesto o el perfil. Cambiar de paso no
  pierde nada.
- **Consumo de IA por ejecución** (tabla `ai_usage`, migración `0026`): al terminar cada ejecución con IA (construir
  el contexto, borrador de manifiesto, agentes, prueba de clasificación) se guarda, por tarea, el modelo, los
  documentos enviados, los resueltos con la caché y los tokens de entrada y salida. Sin texto de documentos ni prompts.
  Al actualizar se rellena con las ejecuciones anteriores (sin modelo).
- **IA › Uso rediseñado**: periodo (7 días, 30 días, este mes, todo), indicadores, gasto y **presupuesto de la clave**
  de LiteLLM (cuánto queda y cuándo se reinicia), **tokens por día** en la hora local del navegador (y como tabla), y
  tablas por tarea, modelo, proyecto y ejecuciones que más gastaron. `GET /admin/ai-usage` acepta `period` y `tz` y
  devuelve `local` y `budget`.
- **«Qué se envía a la IA» al construir** (paso Construir, con plantilla o manifiesto): «Lo que las reglas no
  clasifican» (por defecto, como antes) o «También los ejes vacíos» (`ai_scope="missing_axes"` de doc_organize), que
  rellena los ejes de etiqueta vacíos, también los `rules: false`, en documentos que las reglas ya colocaron. Campo
  `ai_scope` de `context_build` (opcional; 422 con catálogos sin ejes de etiqueta). Sale en el resultado del run.
- **Contexto a medio guardar**: si una construcción se interrumpe después de escribir `context.json` y la carpeta
  reorganizada pero antes de guardar el contexto, la página ya no dice solo «sin contexto»: avisa y ofrece «Ir a
  Construir» (reutiliza esa carpeta) y «Borrar contexto». `GET /projects/{id}/context/leftover`.
- Tarjeta **Consumo de IA** en el detalle de cada ejecución (`GET /runs/{id}` devuelve `ai_usage`).
- El borrador de manifiesto guarda sus tokens y su modelo; construir el contexto, los agentes y la semántica guardan
  el modelo de cada tarea.

### Removed

- **GitHub Copilot**: fuera la familia `github_copilot_usage` de IA › Configuración, `/admin/ai-settings` y
  `/ai/status`, y la fuente `github_copilot` de IA › Uso. La migración `0025` **borra** su configuración guardada (el
  PAT cifrado incluido) y bajar de versión no la recupera. Si `DOC_ORGANIZE_GITHUB_USERNAME`/`DOC_ORGANIZE_GITHUB_PAT`
  siguen definidas, la configuración avisa de que ya no se leen (`legacy_variables` con `replacement: null`).
- Columna «Cantidad» del uso de LiteLLM, que repetía el gasto.

## [2.0.1] - 2026-11-22

Correcciones del diagnóstico, encontradas al desplegar la 2.0.0. Sin migraciones.

### Changed

- **doc_organize 2.0.1** (antes 2.0.0): la versión de PyTorch solo CPU ya no cuenta como «soporte de GPU instalado».

### Fixed

- **«Probar el modelo» en Configuración IA** daba «No se pudo conectar con el servicio (o no respondió a tiempo)» con
  modelos locales: la prueba tenía 10 s, y Ollama tarda más en volver a cargar un modelo de 14B que llevaba un rato
  sin usarse. Ahora la prueba de un modelo tiene hasta 60 s (o el plazo de IA, si es menor); la de conexión sigue con
  10 s.
- **Insignias cortadas en las tablas**: la etiqueta de las insignias recorta su texto, así que en una celda junto a un
  texto largo el navegador la encogía hasta cortarla (el estado del diagnóstico) o dejarla sin ancho (la de «Cita no
  encontrada en el texto», que hacía fallar un E2E). Ninguna insignia baja ya del ancho de su texto.
- **Diagnóstico, comprobación `gpu`**: se ejecuta en el proceso web, que usa la imagen de CPU, así que siempre decía
  que no había GPU, aunque el worker de la cola `gpu` sí la tenga. Ahora la dicen los workers vivos de la cola `gpu`,
  con su `gpu_active`: «GPU CUDA activa en N de M worker(s)», o un aviso si ninguno la ve. Sin workers de GPU queda la
  comprobación de la web.
- **Diagnóstico, tabla**: las columnas «Comprobación» y «Estado» se ajustan a su contenido, sin partir. Antes el
  detalle largo se quedaba el ancho y la insignia del estado salía cortada aunque hubiera espacio.

## [2.0.0] - 2026-11-20

Versión MAJOR, publicada a la vez que **doc_organize 2.0.0** (plan único de 2.0, hitos W2 a W9). La web pasa a la 2.0
de la librería:
- contexto por **ejes**, con filtros, insignias, evidencia y procedencia;
- IA con un solo cliente y ajustes **por tarea**;
- editor de perfil y vista previa del prompt;
- frescura, redacción por proyecto y diagnóstico;
- «Revisar clasificación» y «Calidad»;
- versiones y semántica;
- asistente de taxonomía, propuestas del revisor e informe del auditor;
- tres entregas con su SHA-256: Excel del contexto, sitio sin conexión y paquete para IA.

**Antes de actualizar**:
- Haz una copia de seguridad: `python -m app.cli backup`.
- Las migraciones `0015` a `0024` se aplican al arrancar.
- Las variables de IA de la 1.x ya no se leen y dan error con su equivalente (D15). Ver la guía de IA.

**Validación**:
- E2E completos sobre la librería 2.0.
- Preproducción con datos reales: migraciones de ida y vuelta desde la base de datos de producción, diagnóstico sin
  errores, y contexto y entregas correctos.

### Changed

- **doc_organize 2.0.0** (antes 2.0.0rc3): misma API que la rc3, fijada por URL y SHA-256 (ADR-006).

- **Sin `ai_settings_v1`** (migración `0024`, cierre de la 2.0.0): se borra la copia de la configuración de IA de la
  1.x. Su bajada recrea la tabla vacía y la de la `0016` rehace entonces las familias de 1.x desde la de 2.0.
  `migration_roundtrip.py` da por buena esa reconstrucción (compara familias y campos de `ai_settings`, no valores).
- **Documentación de la 2.0 final**: guía de IA (tareas y alias `doc-organize-<tarea>`, claves por tarea opcionales,
  `embed`, semántica, agentes, plazo de 120 s, `num_ctx` de Ollama, variables de 1.x con D15, vuelta a 1.x), sección
  «IA» del despliegue, contexto por ejes, índices (`README`, `docs/README.md`) al día y fuera las referencias a las
  versiones candidatas. Textos de ayuda de la interfaz (plazo de IA, documentos por ejecución por tarea, catálogos por
  ejes).
- **Tiempo máximo por petición de IA: 120 s por defecto** (antes 30 s, `DOW_AI_TIMEOUT_SECONDS` o el ajuste de
  administración). En la preproducción de W9, con el modelo local de 14B, tres clasificaciones seguidas pasaron de 30 s
  y el corte por conexión dejó 33 de 39 documentos sin IA; con 120 s, 38 de 39 y ninguna parada. Es el valor por
  defecto de doc_organize. Quien lo haya fijado (variable o ajuste) conserva su valor.
- **doc_organize 2.0.0rc3** (antes 2.0.0rc2): el sitio sin conexión ya no lleva la copia de cada original ni su
  conversión (`.json`) sin redactar, la fuga que encontraron los E2E de W9. Los tests de entrega lo comprueban.
- **doc_organize 2.0.0rc2** (antes 2.0.0rc1), con lo que pidió la web en W4–W8 y sin los apaños de la rc1:
  - Excel del contexto con `write_context_documents_xlsx(roots=)`: claves relativas sin copiar el contexto, columnas
    «Grupo de versiones», «Versión» y «Vigente» y hoja «Valores» (quién asignó cada valor, confianza y cita).
  - Sitio sin conexión con `SiteGenerator.generate(work_dir=)`: la librería copia la carpeta reorganizada al workspace
    del run y construye ahí; se quitan la copia propia, el traslado de `markdown_path` y la limpieza de los problemas.
  - Agentes: progreso por paso (`on_step`) en el diseñador y el revisor; la propuesta guarda `ReviewProposal.id`
    (`proposal_key`, migración `0023`, con bajada); la cobertura del informe por reglas va en cada eje (`coverage`),
    sin el diccionario que añadía la web.
  - «Comparar cambios» pasa el contexto actual como `baseline` y el resultado trae `changes` (hasta 200) y
    `changes_total`: qué documentos cambian de valor y en qué eje, también en la página.
  - Diagnóstico: con modelo propio, la tarea `embed` se comprueba pidiendo un vector (`AiEndpoint(kind="embedding")`).
  - Construcción con semántica: el resultado añade `index_vectors` e `index_bytes` (`embedding_index_info`).
  - La clave de los grupos de versiones ya es relativa en la librería (se ve igual en la web).
- **doc_organize 2.0.0rc1** (antes 2.0.0a2): plazo y reintentos por tarea (`TaskSettings.timeout_s`/`retries`: el
  borrador y los agentes usan los «largos», `ai_draft_timeout_seconds`/`ai_draft_retries`, sin cliente aparte) y
  presupuesto por tarea (`TaskSettings.max_documents`, que la librería combina con `ai_max_documents`: clasificar y
  describir ya no comparten el menor), `default_model_alias`, `compose_profile_text` en la vista previa y en
  «Comparar cambios», y la cita de la IA también sin manifiesto.
- **doc_organize 2.0.0a2** (prerrelease, antes 1.7.1, ADR-006): la integración de IA (`integrations/doc_organize/ai.py`)
  pasa al **cliente único** de 2.0 (`LlmClient` con `AiSettings`: modelo y clave por tarea, salida `json_schema`
  estricta con caída a `json_object`, caché de resultados de IA en el proyecto). `ContextBuilder.build(llm=,
  ai_scope="unclassified", enrich=)` sustituye a los clientes de clasificación y enriquecimiento; los recuentos salen
  de `Context.ai_stats` y los modelos de `ai_provenance`. El resultado del run añade `cached`, tokens,
  `response_format` y `scope`, y el log dice cuántos documentos se resolvieron con la caché (reconstruir sin cambios no
  llama al modelo). El borrador de manifiesto usa `draft_taxonomy` (manifiesto v2 con perfil inicial).
- **Configuración IA: una familia `litellm` para todas las tareas** (migración `0016`, con bajada): las cuatro
  familias `litellm_classification`, `litellm_taxonomy_classification`, `litellm_enrichment` y
  `litellm_taxonomy_manifest_draft` pasan a `litellm`, con URL y clave generales y, por tarea (`classify`, `enrich`,
  `taxonomy_design`, `agent`, `embed`), modelo, clave propia y presupuesto opcionales. Cada tarea conserva la clave y
  el modelo que tenía. Bajar a la 1.x rehace las cuatro familias desde `litellm` (la copia de 1.x, `ai_settings_v1`,
  se borra en la `0024`). Variables de entorno
  de doc_organize 2.0 (`DOC_ORGANIZE_LITELLM_MODEL_<TAREA>`, `_VIRTUAL_KEY_<TAREA>`); las de 1.x ya no se leen y, si
  siguen definidas, el error al encolar dice cuál usar (D15/U17).
- API (**cambio de contrato**): `AiFamilyKey` es `litellm`, `litellm_usage` o `github_copilot_usage`;
  `GET /ai/status` añade `tasks`; `GET /admin/ai-settings` añade `legacy_variables` y `task` en cada campo;
  `POST /admin/ai-settings/{family}/test` acepta `task` y devuelve `task` y `response_format`. OpenAPI y
  `schema.d.ts` regenerados. La página de contexto y la de configuración usan la familia nueva (los ajustes por tarea
  con su propia pantalla llegan en W3).

### Added

- **Preproducción de la 2.0** (W9, guía `preproduccion_2_0.md`): `scripts/preprod/roundtrip.sh` (ida y vuelta de
  las migraciones sobre una copia de producción hecha con `app.cli backup`, sin escribir en su volumen),
  `scripts/preprod/up.sh`/`down.sh` (instancia aislada `dow-preprod` con `docker-compose.preprod.yml`: documentos de
  solo lectura y salidas en una carpeta vacía) y `backend/scripts/preprod_smoke.py` (diagnóstico, escaneo, contexto y
  las tres entregas por la API, con su SHA-256, sin imprimir nombres ni claves). `migration_roundtrip.py` reintenta
  borrar su copia temporal y avisa si no puede.
- **E2E de la 2.0** (W9, Playwright, LiteLLM falso con `json_schema`, herramientas y embeddings) sobre la carpeta
  sintética `w9` (`scripts/e2e_data.sh`, la misma en CI y en local): migración de un manifiesto 1.x al restaurarlo,
  ajustes de IA por tarea, diagnóstico de los modelos (también embeddings), perfil y vista previa, contexto por ejes
  con IA, semántica y versiones (evidencia y procedencia en la página), frescura, revisar clasificación, Calidad,
  revisor, auditor y diseñador, y las tres entregas descargadas con su SHA-256 y sin la credencial sintética en las
  páginas. El LiteLLM falso responde a los agentes con un guion de `tool_calls` y da cita (`evidence`).
- **Sitio sin conexión y paquete para IA** (W8, F3/F7): runs `export_site` (`SiteGenerator.generate(offline=True,
  llms_txt=, redact_credentials=<ajuste del proyecto>)`, `check_site_offline` y `write_site_zip`, reproducible) y
  `export_ai_bundle` (`write_ai_context_bundle` con `include_text`, `current_only`, `redact`, `max_file_chars`,
  `max_full_chars` y las raíces de escaneo de las claves). El sitio se construye sobre una **copia** de la carpeta
  reorganizada en el workspace del run (las rutas de conversión del contexto se trasladan a esa raíz): no escribe en el
  destino, no toca el sitio que sirve la web ni necesita el bloqueo de escritura. Si no pasa la comprobación, falla con
  `site_offline_invalid` y los problemas en el log. `redact=false` solo para administradores de la instancia
  (`redaction_required`, S-F7-1). Permisos como las exportaciones; artefactos con cuota y retención; SHA-256 en el
  resultado y en la auditoría (`project.export_site`, `project.export_ai_bundle`). Tarjeta «Entregar el contexto» en el
  resumen y aviso con la huella en el detalle de la ejecución.
- **Excel del contexto** (W8, D4): `export_xlsx` con `kind: "context_documents"` (`write_context_documents_xlsx`):
  hojas «Documentos» (una columna por eje que etiqueta, quién clasificó y la confianza) y «Ejes» (documentos por valor
  del catálogo). Las rutas de los originales van relativas a su carpeta de origen (`<carpeta>/<ruta>`), sin rutas del
  contenedor. Sin contexto construido, el encolado responde 404 `context_not_found`. Botón «Excel del contexto» en
  «Documentos → Exportar».
- **Propuestas del revisor e informe del auditor** (W7, M9): run `context_review_agent` con `ReviewAgent` (tarea
  `agent`, primeros 1–100 documentos de la cola, tope de pasos de 1 a 80, indicaciones, cancelación); las propuestas
  se guardan en la BD (tabla `context_review_proposals`, migración `0022`) **sin aplicarse** (D14) y sustituyen a las
  pendientes de la pasada anterior. `GET …/context/review/proposals` las lista con su documento; `POST
  …/proposals/{id}/accept` las guarda como decisión de quien acepta (mismas validaciones que una decisión,
  `project.proposal_accept` además de `project.decision_add`) y `…/discard` las descarta (`project.proposal_discard`);
  propietario o editor con destino `rw`. `GET …/context/review` cuenta `reviewer_proposal`. Run `context_audit`
  (`audit_taxonomy`, sin IA, también para lectores): `GET …/context/quality` añade `audit` con el último informe.
  Tarjetas «Propuestas del revisor (IA)» en «Revisar clasificación» (pasos, tokens y resumen visibles) e «Informe del
  auditor» en «Calidad».
- **Diseñar taxonomía con IA** (W7, M8): run `taxonomy_agent` con `TaxonomyDesignAgent` (tarea `agent`, plazo largo
  por tarea, tope de pasos de 1 a 60, cancelación con `CancelToken`) a partir del manifiesto, una plantilla o desde
  cero, con indicaciones; **no guarda nada**: el resultado trae la propuesta, el último borrador si no terminó, el
  mejor borrador comprobado si difiere, los informes por reglas de partida y propuesta, `improves`, la justificación,
  los pasos y los tokens; auditado (`project.taxonomy_agent`). Run `taxonomy_check` (`check_taxonomy_rules`, sin IA)
  con el texto del editor. Panel en el bloque del manifiesto con «Cargar la propuesta en el editor» (se guarda a mano,
  con `If-Match` y versiones), «Cargar el mejor borrador comprobado» y «Guardar como plantilla…» (`templates.manage`),
  y «Comprobar manifiesto».
- **Clasificación semántica** (W6, G4): `context_semantic` y `context_semantic_threshold` del proyecto llegan a
  `build(semantic=, semantic_threshold=)` con la tarea `embed` de «Modelos de IA» (el cliente se crea también sin
  alcance de IA); sin «Modelos de IA» configurado se construye sin semántica y se avisa en el log. El resultado del run
  añade `semantic` (`ai_stats.semantic_classification`: embebidos, del índice, asignados, fallidos) y una línea de log.
  «Contexto e IA del proyecto» tiene el interruptor y la similitud mínima, con aviso si falta la IA. El índice vive en
  `.doc_organize/embeddings/` del destino, como `Conversión/` (borrar el contexto no lo toca).
- **Versiones de un documento** (W6, F5): «Contexto e IA del proyecto» elige `context_versions` (`mark` por defecto,
  D8; `current_only`; `all`), que se pasa a `build(versions=)`. `PUT /projects/{id}/ai-settings` pasa a admitir cambios
  parciales de `ai_redact_credentials`, `context_versions`, `context_semantic` y `context_semantic_threshold` (columna
  nueva, migración `0021`), auditados con el valor anterior y el nuevo de cada uno. La construcción guarda el modo, los
  grupos de versiones (rutas relativas) y las versiones antiguas fuera del contexto; `GET …/context` los devuelve y
  cada documento trae `version`, `version_group` e `is_current`; filtro `current=true`. Página: tarjeta «Versiones de
  un documento» con «Marcar como vigente» (`set_current_version`), insignia «Versión antigua», «Solo vigentes» y los
  cambios `superseded` y `excluded` en el historial. La clave del grupo se guarda sin la ruta del contenedor (también en
  `context_documents.version_group`).
- **Calidad** (W5, G3): referencia en Excel (`PUT`/`DELETE …/context/quality/gold`, cuerpo `.xlsx` de hasta 5 MB con
  hoja, columna del documento y `eje:columna`; comprobada con `load_gold_xlsx`, guardada en el volumen de datos,
  auditada sin el contenido) o las decisiones del proyecto (`gold_from_decisions`). Runs `context_evaluate`
  (`evaluate_classification` del contexto guardado) y `context_dry_run` (`dry_run_classify` sin guardar, con otra
  plantilla o el manifiesto, otro modelo de clasificar, otro alcance de la IA o un perfil sin guardar, y un máximo de
  documentos con IA; comparado con la evaluación del contexto actual; auditado `project.dry_run`). `GET
  …/context/quality` da la referencia y los últimos resultados. Página «Calidad».
- **Revisar clasificación** (W5, F6): la construcción guarda la cola de `review_queue` en `context_review_items` y las
  decisiones aplicadas y no aplicadas (`decisions_applied`, `stale_decisions`, `orphan_decisions`), y cada documento su
  `document_key`, huella y versión (migración `0020`, aditiva). Las claves de las decisiones son la ruta relativa a la
  raíz de la ubicación de origen (`scan_roots`). API: `GET …/context/review` (por prioridad y motivo, con el documento
  y su decisión vigente), `GET …/context/decisions`, `POST …/context/decisions` (`confirm`, `set_axis`, `exclude`,
  `set_current_version`; validadas contra el catálogo; propietario o editor con destino `rw`; auditoría
  `project.decision_add`) y `POST …/decisions/{id}/revoke` (`project.decision_revoke`). Las decisiones se guardan con
  `ClassificationDecisionStore` en `.doc_organize/decisions.json` y se aplican al reconstruir. Página «Revisar
  clasificación».
- **Diagnóstico** (W4, F2): «Administración → Diagnóstico» (admin de instancia) y `POST /admin/diagnostics` ejecutan
  `check_environment` en un subproceso (la API no carga docling) y, con `check_ai`, prueban los modelos de clasificar,
  describir, diseñar la taxonomía y agentes de la familia `litellm`, con la clave de cada tarea (que le llega por la
  entrada estándar). La respuesta se limpia de claves, URL del proxy y rutas del contenedor; uno cada 30 s y auditado
  (`admin.diagnostics`, sin detalles).
- **Redacción de credenciales por proyecto** (W4, D7): «IA del proyecto» en la página del proyecto, con
  `PUT /projects/{id}/ai-settings` (propietario o editor, destino `rw`, auditoría `project.ai_settings_update` con el
  valor anterior y el nuevo) y `ai_redact_credentials` en `ProjectOut`. Llega a lo que sale hacia la IA (construcción y
  borrador: `AiSettings.redact_credentials`) y al sitio (`SiteGenerator.generate(redact_credentials=)`). Desactivarla
  pide confirmación.
- **Frescura del contexto** (W4, `check_context_freshness`): la construcción y cada escaneo comparan el contexto con
  la caché (sin leer originales) y guardan el resultado en `project_contexts.freshness` (migración `0019`, aditiva):
  recuentos de cambiados, nuevos, que ya no están y sin huella, sitio desfasado y unos pocos ejemplos con rutas
  relativas. `GET …/context` lo devuelve en `freshness` y la página avisa con «Ir a reconstruir»; el escaneo lo deja en
  su log. La construcción pasa a la librería la huella de cada original (`ConversionResult.source_sha256`), sin la que
  no se puede saber si cambió.
- **Perfil del proyecto y vista previa del prompt** (W3, D11): `GET`/`PUT`/`DELETE …/context/profile`
  (`.doc_organize/profile.md` en el destino; propietario o editor con destino `rw`, `If-Match`, sin seguir enlaces,
  escritura atómica, auditoría `project.profile_save`/`project.profile_delete` sin el texto) y
  `POST …/context/prompt-preview` (plantilla o manifiesto, con el perfil guardado o un borrador; `render_prompt_preview`,
  sin llamar al modelo). `POST /taxonomy-templates/prompt-preview` para la plantilla (`templates.manage`). Página:
  tarjeta «Perfil del proyecto» con su vista previa, y vista previa en el editor de plantillas.
- **Ajustes de IA por tarea** (W3): la tarjeta «Modelos de IA» agrupa por tarea el modelo (con el alias recomendado a
  la vista), la clave propia y el presupuesto, y cada tarea tiene su «Probar el modelo», que dice si el modelo admite
  `json_schema`. La página avisa de las variables de entorno de 1.x que siguen definidas, con su equivalente.
- **Contexto por ejes** (W3): `GET …/context/documents?axis=clave:slug` (repetible hasta 20; O dentro del eje, Y entre
  ejes; patrón validado, 422 si no) y `axes` en cada documento (valor, confianza, quién lo asignó, cita y si se
  verificó); `GET …/context` añade `taxonomy_axes` con el recuento de cada valor y `ai_provenance` (prompt, versión,
  origen y modelo por tarea). Página: filtro por eje con recuentos, insignias con la marca «IA», «Semántica» o
  «Persona», y evidencia y procedencia en «Cómo se clasificó». Migración `0018` (aditiva):
  `context_document_axis_values.evidence` y `project_contexts.ai_provenance`. El historial admite los cambios
  `superseded` y `excluded` de 2.0.
- **Avisos del front matter** (W3): plantillas y manifiesto devuelven `front_matter` (`axes`, `implicit_axes`,
  `ignored_keys`, `legacy_format`, de `inspect_taxonomy_front_matter`); el editor de plantillas y el del manifiesto
  avisan de las claves que no se usan y de los ejes implícitos.
- **Ejes del contexto en la BD** (migración `0017`, con bajada; U3): tabla genérica `context_document_axis_values`
  (`project_id`, `seq`, `axis`, `slug`, `name`, `confidence`, `classified_by`, `evidence_verified`; índice
  `(project_id, axis, slug)` y clave primaria que empieza por `(project_id, seq)`, `ON DELETE CASCADE` desde
  `context_documents`) y `project_contexts.taxonomy_axes`. `context_build` proyecta los valores de todos los ejes en la
  misma transacción y por lotes; los contextos ya construidos se rellenan con sus ejes de 1.x (`domains` y, con
  plantilla o manifiesto, `material_types`). `domain_slug` y `material_type` siguen como columnas derivadas.
- **Plantillas al formato 2.0** (`0017`): `taxonomy_templates.markdown` se migra con `migrate_manifest_v1` y el texto
  de 1.x queda en `markdown_v1` (la bajada lo devuelve).
- **Restaurar una versión del manifiesto de 1.x la guarda migrada a 2.0** (U4); la versión conserva el texto original.
- **Ajustes de IA por proyecto** (`0017`): `projects.ai_redact_credentials` (D7, por defecto sí; se aplica ya a lo que
  sale hacia la IA), `context_versions` (D8, por defecto `mark`; se pasa a `ContextBuilder.build(versions=)`) y
  `context_semantic` (D13, por defecto no; se usará en W6). Sin pantalla todavía (W4/W6).
- `backend/scripts/migration_roundtrip.py`: prueba de ida y vuelta de las migraciones sobre una **copia** de
  `config.db` (sube a `head`, lee todos los modelos, baja y compara las filas tabla a tabla sin imprimir valores).
- LiteLLM falso para los tests (`backend/tests/fake_litellm.py`): exige `json_schema` estricto y valida cada
  respuesta contra el esquema recibido, simula modelos sin `json_schema`, herramientas, embeddings y `/key/info`.

### Fixed

- `GET …/context/documents` respondía 500 con un documento cuyo dominio asignó la semántica (`classified_by` =
  `semantic`, W6): el esquema solo admitía `rules` y `ai`.

## [1.9.1] - 2026-11-18

Adopta doc_organize 1.7.1: el sitio del contexto ocupa mucho menos en proyectos grandes. Sin migraciones ni cambios en
la API HTTP.

### Changed

- **doc_organize 1.7.1** (antes 1.7.0, ADR-006): el sitio del contexto activa `navigation.prune` y cada página lleva
  solo la sección abierta del menú. Un proyecto de ~2600 documentos pasa de ~1,9 GB a ~170 MB de sitio en el destino;
  se aplica al reconstruir el contexto. Sin cambios en la integración.

## [1.9.0] - 2026-11-18

Adopta doc_organize 1.7.0: lo que se envía a la IA y lo que publica el sitio del contexto salen con las credenciales
redactadas (`«REDACTADO»`). Sin migraciones ni cambios en la API HTTP.

### Changed

- **doc_organize 1.7.0** (antes 1.6.0, ADR-006): redacción de credenciales (M3b del plan de 2.0.0). Sin cambios en la
  integración: está activada por defecto en la librería, así que el título y el extracto que se envían a la IA
  (clasificar, completar descripciones y borrador de manifiesto) llevan `«REDACTADO»` en lugar de contraseñas, tokens y
  claves, y el sitio del contexto y la carpeta reorganizada se publican igual de redactados (también los títulos del
  menú). Guías de IA y de contexto actualizadas.

## [1.8.0] - 2026-11-17

El manifiesto de taxonomía solo con su catálogo, «Personalizar para este proyecto» desde una plantilla y versiones del
manifiesto para deshacer (guardar, borrar, restaurar, vaciar el histórico). Migración `0015`, aditiva. Sigue
doc_organize 1.6.0. **Cambio de contrato**: guardar el manifiesto exige `If-Match`.

### Added

- **Versiones del manifiesto de taxonomía** (migración `0015`, tabla `project_manifest_versions`, aditiva): cada
  cambio guarda antes lo que había (al guardar, borrar, restaurar o vaciar el histórico) y se conservan las 5 últimas
  por proyecto. «Restaurar la versión anterior» y la lista «Versiones» («Ver», «Restaurar», «Cargar en el editor» si no
  es válida); restaurar también se puede deshacer.
- **Borrar manifiesto**, con confirmación (`DELETE …/context/taxonomy-manifest`, `manifest_not_found` si no hay);
  no sigue enlaces (`manifest_replaced`).
- **«Personalizar para este proyecto»**: con el catálogo «Plantilla», copia la plantilla elegida al editor del
  manifiesto sin guardarla y cambia a «Manifiesto del proyecto», con «Deshacer». Todas las plantillas incluidas se
  aceptan como manifiesto (test).
- API: `GET …/taxonomy-manifest/versions`, `GET …/versions/{version_id}` y `POST …/versions/{version_id}/restore`
  (`manifest_version_not_found`, `manifest_version_invalid`); auditoría `project.taxonomy_manifest_delete` y
  `project.taxonomy_manifest_restore`, sin el texto.

### Changed

- **El bloque del manifiesto solo aparece con el catálogo «Manifiesto del proyecto»** (con «Pedir borrador»); el
  borrador sin guardar se conserva al cambiar de catálogo. Quien no construye lo ve si el contexto se construyó con él
  o con el enlace «Ver el manifiesto del proyecto».
- Con cambios sin guardar en el manifiesto y su catálogo, «Construir» se desactiva y lo explica.
- Copiar una plantilla, pedir un borrador a la IA o cargar una versión piden confirmación antes de sustituir otro texto.
- **Concurrencia en el manifiesto**: `GET …/taxonomy-manifest` devuelve `etag` y `last_changed_at`; `PUT`, `DELETE` y
  `restore` exigen `If-Match` (428 `etag_required`; 409 `manifest_changed` si otro lo cambió, y la página vuelve a
  leerlo sin perder el borrador). **Cambio de contrato** para clientes de la API que guarden el manifiesto.
- «Vaciar histórico» guarda antes el manifiesto como versión, y su confirmación lo dice.
- Aviso «reconstruye para aplicarlo» si el contexto se construyó con el manifiesto antes de su último cambio.
- La ayuda y la guía describen bien «Descubrir dominios» (un dominio por carpeta, sin leer el contenido) y comparan
  ese catálogo con el manifiesto.

## [1.7.0] - 2026-11-17

Probar la conexión de la IA antes de guardarla, iconos en toda la interfaz y un menú que se puede plegar en móvil. Sin
migraciones ni cambios en doc_organize (sigue la 1.6.0); dependencia nueva en el frontend: `@tabler/icons-react`.

### Added

- **Menú plegable en pantallas estrechas**: un botón en la cabecera (`Abrir el menú` / `Cerrar el menú`, con
  `aria-expanded`) abre el menú lateral, que se pliega solo al navegar. Hasta ahora, por debajo de 768 px el menú
  ocupaba toda la pantalla y no se podía cerrar. En pantallas anchas no cambia.
- **Iconos en el menú lateral**, en todas las entradas, también en las páginas de cada grupo (`@tabler/icons-react`
  3.50.0, nueva dependencia). Los emojis y símbolos que hacían de icono (📁 y ↑ del explorador de carpetas, las flechas
  de ordenar, el semáforo de ubicaciones, los estados de las ejecuciones y la «←» de los enlaces «Volver») pasan a
  iconos de la misma librería. Todos son decorativos: el texto sigue siendo el nombre accesible y los estados no
  dependen solo del icono ni del color.
- **Probar la conexión en IA › Configuración**: cada tarjeta prueba su servicio con los valores del formulario, sin
  guardarlos (`POST /admin/ai-settings/{family}/test`, solo admin de instancia).
  - «Probar conexión» consulta `/key/info` en LiteLLM (servidor y clave, sin gastar tokens, con aviso si la clave no
    tiene acceso al modelo) o el uso del mes en GitHub Copilot.
  - «Probar el modelo» envía además una clasificación mínima al modelo (código `ai_model` si no responde).
  - La clave guardada nunca se envía a otra URL (`secret_required`). Como mucho una prueba por familia cada 10 s
    (`ai_test_too_soon`). La respuesta solo trae un código, y la auditoría (`ai_settings.test`) no guarda valores.

### Changed

- Tests del frontend estables con la máquina cargada: Mantine en modo test (sin transiciones ni portales) y esperas de
  hasta 5 s en `findBy*`/`waitFor`. Antes fallaban tests distintos en cada ejecución.

## [1.6.0] - 2026-11-17

Adopta doc_organize 1.6.0 (W2) y reorganiza el menú de Administración (W1). Migración `0014`, aditiva: los contextos
construidos antes no tienen el motivo de los sin clasificar hasta reconstruirlos.

### Added

- **Por qué no se clasificó un documento** (doc_organize 1.6.0, G42): los sin clasificar guardan su motivo
  (`ContextDocumentOut.unclassified_reason`: `incomplete_artifacts` o `below_threshold`, migración `0014`), lo que
  propusieron las reglas por debajo del umbral y su autor, descripción, palabras clave e idioma. Columna «Motivo» en
  la página del contexto; en los contextos anteriores, un aviso pide reconstruir.
- **Filtrar y ordenar los documentos por los metadatos de fichero** (doc_organize 1.6.0, G43): `GET /documents`
  admite `mime_type` (uno o varios) y `sort=mime_type|created_at|owner_name`; `GET /documents/mime-types` da los tipos
  con su recuento para el desplegable «Tipo de fichero», sumando las cachés de todas las carpetas. Ordenar por
  propietario es solo para los owners del proyecto: al resto, 403 (`owner_order_forbidden`), porque el orden dejaría
  deducir el dato.

### Changed

- **doc_organize 1.6.0** (antes 1.5.0), wheel de su release con hash en `uv.lock`. Con ella, `Context.created_at` se
  conserva entre reconstrucciones (la fecha «creado» del contexto ya no se mueve), el historial del contexto gira a los
  5 MB y no pierde líneas con varias construcciones a la vez (CLI y web, dos workers), y la construcción lee las
  propiedades de los originales en paralelo (unas 3 veces más rápido en una carpeta de red, G44). La vista previa del
  borrado del contexto incluye `unclassified.json`; el historial se sigue conservando.
- **Menú de Administración por grupos** (W1): «Acceso» (Usuarios, Roles, Sesiones, Tenants), «Plantillas de
  taxonomía», «IA» (Configuración, Parámetros, Uso), «Ajustes», «Información» y «Auditoría». Cada página conserva su
  permiso y un grupo sin ninguna página visible no se muestra (un administrador de tenant no ve «IA»). El grupo de la
  página actual se abre solo.
- **IA › Parámetros** (`/admin/ai/parameters`): los cinco ajustes `ai_*` salen de «Ajustes» a su propia página, con la
  misma tabla y el mismo `PATCH /admin/settings`. «Ajustes» se divide en secciones (sesión e inicio de sesión,
  ubicaciones, retención y cuotas) y enlaza a la página nueva.
- **Información** (`/admin/info`, solo lectura): versiones de la web y de la librería, ficha de capacidades y workers,
  que antes estaban al final de «Ajustes»; avisa si ningún worker da señales de vida.
- Las URLs `/admin/ai-settings` y `/admin/ai-usage` redirigen a `/admin/ai/settings` y `/admin/ai/usage`.
- API: `SettingOut.group` (`security`, `locations`, `storage` o `ai`) dice en qué sección va cada ajuste; lo decide el
  backend (`SETTING_GROUPS`), y un test falla si se añade una clave administrable sin sección.

## [1.5.0] - 2026-11-16

Lo que añade doc_organize 1.5.0 (la librería ya venía fijada desde la 1.4.8). Migraciones `0012` y `0013`, aditivas:
los contextos construidos antes no tienen sus metadatos ni su trazabilidad hasta reconstruirlos.

### Added

- **Metadatos del fichero** (doc_organize 1.5.0): la lista de documentos muestra el tipo MIME, la fecha de creación y
  los permisos que haya en la caché (`DocumentOut.mime_type`, `created_at`, `file_permissions`). Creación y permisos
  dependen del sistema de ficheros: en Windows no hay permisos, y en Linux la creación suele faltar.
- **Guardar el propietario de cada fichero**: ajuste del proyecto (`capture_owner`, migración `0012`, desactivado por
  defecto) que solo cambia el owner, desde «Editar», y que queda en la auditoría. El run de escaneo copia el ajuste al
  encolarse (lo que mande el cliente se ignora) y se aplica desde el siguiente escaneo; al desactivarlo, ese escaneo lo
  borra de la caché. Es un dato personal: `owner_name` solo llega a los owners del proyecto (y a los admins).
- **Metadatos y trazabilidad del contexto** (doc_organize 1.5.0, migración `0013`):
  - Cada documento clasificado guarda autor, descripción, palabras clave e idioma.
  - También guarda cómo se clasificó: el dominio y la confianza de las reglas, y la propuesta, la confianza y el motivo
    de la IA (`ContextDocumentOut`).
  - El contexto guarda la versión de doc_organize y los modelos de IA usados (`ContextOut`).
  - Nuevos filtros `language`, `keyword` y `only=ai_disagrees`; la búsqueda mira también el autor y la descripción.
  - En la página del contexto, propiedades y un detalle plegable «Cómo se clasificó».
  - Los contextos anteriores quedan sin estos datos hasta reconstruir.
- **Descripciones y palabras clave con IA** (doc_organize 1.5.0):
  - Familia nueva `litellm_enrichment` (variables `DOC_ORGANIZE_LITELLM_ENRICHMENT_*`), con su tarjeta en
    Configuración IA.
  - Casilla nueva al construir el contexto, `ai_enrichment`. Rellena lo que no declara cada documento clasificado y
    nunca sustituye lo declarado.
  - Tiene su propio presupuesto de documentos por ejecución: con clasificar y completar marcados, una construcción
    puede enviar hasta el doble.
  - Tiene su propia etapa en el progreso, «Completando descripciones con IA».
  - Su recuento va en el resultado del run (`ai_enrichment`) y en el registro.
- **Historial del contexto** (doc_organize 1.5.0):
  - `GET /api/v1/projects/{id}/context/history`, para cualquier miembro:
    - las últimas construcciones con su versión, modelos y recuentos;
    - como mucho 200 cambios por construcción, con `changes_total`;
    - rutas relativas a las carpetas de origen;
    - una línea dañada se ignora; si pasa de 16 MB, `error="history_too_large"`.
  - Exportación `export_xlsx` con `kind="context_history"`: hojas «Construcciones» y «Cambios».
  - Bloque «Historial» en la página del contexto y botón en Documentos → Exportar.
  - El historial se conserva al borrar el contexto (lo dice la vista previa del borrado). «Vaciar histórico» sí lo
    borra.

## [1.4.8] - 2026-11-16

### Changed

- **deps**: doc_organize 1.5.0 (wheel de su release, `sha256:16de8c34…d908d`; añade `py3langid` 0.4.0, unos 4,6 MB).
  Sin cambios en la web salvo lo que cambia la librería:
  - Al reconstruir el contexto, las reglas de clasificación ya no distinguen tildes: algunos documentos pueden pasar de
    «sin clasificar» (o de la IA) a un dominio por reglas.
  - Cada construcción del contexto deja una línea en `historial_contexto/CONTEXT_HISTORY.jsonl`, en la carpeta del
    proyecto en el destino. Borrar el contexto no la borra, y la carpeta reorganizada ya no puede llamarse así.
  - Construir el contexto abre cada original para leer su autor, descripción y palabras clave: en ubicaciones de red,
    una lectura más por documento. En local cuesta menos de 0,5 ms por documento (mediana 0,34 ms con un PDF de 300
    páginas, 0,14 ms con un DOCX); en red lo marca la latencia de abrir el fichero y leer unos pocos bloques, sin
    medir todavía sobre una ubicación real.
  - La caché de cada carpeta gana cuatro columnas (tipo MIME, fecha de creación, permisos y propietario) en el primer
    escaneo; la web aún no las muestra.
  - Un `context.json` dañado de cualquier forma cuenta como «sin contexto» en vez de dar un error inesperado.
- **deps**: `zensical`, `zensical-ui` y `soupsieve` quedan exentos de forma permanente de la regla de 2 semanas
  (`exclude-newer-package = { … = false }`), en lugar de las excepciones con fecha tope de la 1.4.6/1.4.7 que había
  que retirar el 2026-11-19 y el 2026-11-24. Mismas versiones en `uv.lock`. Ver `docs/plan/DEPENDENCIAS.md` y
  ADR-001 §6.

### Fixed

- **e2e**: localizadores que fallaban según el momento. Los enlaces a las secciones del proyecto (Contexto,
  Documentos, Duplicados, Escanear) se buscan en el contenido principal, porque la navegación lateral también los
  muestra, y el registro de una ubicación en paralelo admite más de una alerta en el diálogo. Bloquearon el check
  `image` de `develop` y, con él, el push a `main`.

## [1.4.7] - 2026-11-14

### Security

- **deps**: `soupsieve` 4.0.1 (GHSA-mmhr-3c5m-f64f, alta: tiempo polinómico con HTML de los documentos de origen, vía
  docling y `beautifulsoup4`), con excepción de seguridad a `exclude-newer` hasta el 2026-11-19; `opentelemetry-api`
  1.45.2 (GHSA-mf5v-w3w3-f6cg, media). La alerta de `minimatch` (solo herramientas de desarrollo del frontend) queda
  descartada como riesgo tolerable. Detalle en `docs/plan/DEPENDENCIAS.md`.

### Changed

- **backend**: el log de la IA del contexto dice sobre cuántos documentos se envió: «IA: 24 de 213 documentos enviados
  (los que las reglas no clasificaron); 24 clasificados, 0 con error.». Antes, «24 documentos enviados» parecía que
  la IA no había recibido el resto.
- **tests**: los tests que dan por hechas las rutas POSIX del contenedor llevan el marcador `posix_paths` y se saltan
  en Windows (el backend solo se despliega en Linux; el CI los sigue ejecutando). La suite local en Windows pasa sin
  fallos. Ver `docs/guides/desarrollo.md`.

## [1.4.6] - 2026-11-14

### Fixed

- **backend**: el sitio de contexto no se construía cuando un documento convertido sin títulos (p. ej. una hoja de
  cálculo grande) superaba el límite del índice de búsqueda de Zensical, y el aviso «El sitio no se pudo construir»
  mostraba el principio del traceback recortado en lugar de la causa. Con doc_organize 1.4.0 esas páginas se sacan
  del buscador (se siguen navegando) y el run lo avisa: «N página(s) del sitio no aparecen en el buscador por su
  tamaño…»; si el build falla, el aviso muestra la causa en una línea (`SiteBuildError.cause`).

### Changed

- **deps**: doc_organize 1.4.0 (wheel de la release, hash en `uv.lock`) y `zensical` 0.1.1 (+ `zensical-ui` 0.0.42),
  con excepción justificada a `exclude-newer` hasta el 2026-11-24 (ver `docs/plan/DEPENDENCIAS.md`).

## [1.4.5] - 2026-11-13

### Fixed

- **backend**: el borrador de manifiesto con IA fallaba con «No se pudo conectar con el servicio de IA» cuando el
  modelo solo era lento (un 14B local): usaba el plazo general de 30 s y lo reintentaba 2 veces. Ahora tiene sus
  propios ajustes, «Tiempo máximo del borrador de IA» (300 s) y «Reintentos del borrador de IA» (0), y un timeout
  falla con el código `ai_timeout` («no respondió a tiempo») en lugar de `ai_connection`. El log del worker registra
  la clase de la causa (`ReadTimeout`, `ConnectError`…), el plazo y los reintentos, sin URL ni clave.

## [1.4.4] - 2026-11-13

### Changed

- **backend**: al registrar una ubicación cuya carpeta choca con otra, el error dice con cuál y cómo: «La carpeta está
  dentro de la ubicación «X»» o «La carpeta contiene las ubicaciones «A», «B», «C» y N más», en lugar de «La carpeta
  se solapa con otra ubicación». Si la carpeta está dentro de un destino y la nueva también es de destino, sugiere
  usar ese destino en el proyecto con la subcarpeta como carpeta de salidas. «Ya hay una ubicación con esa carpeta»
  también nombra la ubicación. De las ubicaciones de otro tenant no se da el nombre: el error solo dice que la carpeta
  está, está dentro o contiene una de otro tenant.
- **frontend**: dependencias al día (Mantine 9.7.4, TanStack Query 5.105.0, react-router 8.5.1, vite 8.3.5,
  i18next 26.5.11, react-i18next 17.1.9, react-hook-form 7.91.0, typescript-eslint 8.72.1).

## [1.4.3] - 2026-11-12

### Changed

- **frontend**: todos los buscadores muestran la etiqueta «Buscar» (el texto concreto queda como ayuda dentro del
  campo y como nombre accesible) y un aspa para borrar lo escrito. La búsqueda de documentos, la de contenido y el
  filtro «Usuario que actuó» de la auditoría también tienen el aspa.
- **frontend**: en Escaneo, el botón «Excluir subcarpetas» de cada carpeta se resalta frente a «Quitar», y el recuento
  de subcarpetas excluidas se distingue de la insignia «escaneada».

### Fixed

- **frontend**: el aspa de los buscadores de listados no se podía pulsar: Mantine aplica `pointer-events: none` a la
  sección derecha del campo y el clic llegaba al campo.

## [1.4.2] - 2026-11-08

### Fixed

- **backend**: cuando el worker GPU se queda sin memoria, el error de la ejecución nombra su límite,
  `DOW_WORKER_GPU_MEM_LIMIT`, en lugar de `DOW_WORKER_MEM_LIMIT` (el del worker de CPU), que no le afecta. El worker
  elige la variable según su cola (`gpu` → la del worker GPU).

## [1.4.1] - 2026-11-07

Patrones de nombre también al registrar y al editar una ubicación.

### Added

- **backend**, **frontend**: el formulario de «Nueva ubicación» y el de «Editar ubicación» tienen el campo «Patrones
  (uno por línea)», con los ejemplos y el aviso de que afectan a todos los proyectos de la ubicación. Solo aparece
  si el uso es «Origen» u «Origen y destino»; en una de destino ni se muestra ni se envía (los guardados se
  conservan). La tarjeta de la ficha de la ubicación sigue igual.
  - `POST /api/v1/locations` acepta `ignore_patterns` opcional con las mismas reglas que el `PATCH` (400
    `invalid_ignore_patterns` si no se cumplen, también en una ubicación de destino) y la auditoría del alta los
    registra.

## [1.4.0] - 2026-11-07

Exclusiones en el escaneo con doc_organize 1.3.0 (G41): subcarpetas por proyecto y patrones de nombre por ubicación.

### Added

- **backend**, **frontend**: «Excluir subcarpetas» en cada carpeta guardada de «Escanear» (owner del proyecto): el
  explorador se abre limitado a esa carpeta, con casillas; lo excluido sale tachado con la etiqueta «Excluida» y se
  puede quitar, con el aviso de que lo borrado por un «forzar» se volverá a convertir.
  - `PUT /api/v1/projects/{id}/scanned-folders/exclusions?subpath=…` con `{"excluded": [...]}` (rutas relativas a la
    ubicación de origen). 400 si una es la propia carpeta, sale de ella, es un enlace o no se puede resolver, o hay
    más de 50; las redundantes se colapsan y las que ya no existen se conservan (`exists: false`).
  - `GET …/scanned-folders` devuelve `excluded: [{subpath, exists}]` en cada carpeta. Auditoría
    `project.scan_folder_exclusions` con la lista anterior y la nueva.
- **backend**, **frontend**: patrones de nombre que no se escanean en una ubicación de origen (`~$*`, `@eaDir`,
  `#recycle`, `$RECYCLE.BIN`, `System Volume Information`…), editables por un administrador en su ficha con el aviso
  de que afectan a todos los proyectos de la ubicación.
  - `PATCH /api/v1/locations/{id}` con `ignore_patterns`: hasta 30, de hasta 64 caracteres, sin vacíos ni `/` ni `\`
    (400 si no); solo en ubicaciones de origen. `GET` los devuelve (`[]` por defecto) y el cambio queda en la auditoría
    de la ubicación con la lista anterior y la nueva.
- **backend**: el run de escaneo copia al encolarse las exclusiones de cada carpeta y los patrones de la ubicación
  (`ScanParams.exclusions` e `ignore_patterns`; lo que mande el cliente se descarta) y todos sus tramos usan esa copia:
  se pueden cambiar con un escaneo en marcha. El job registra «N subcarpetas excluidas» por carpeta.
- **backend**, **frontend**: la vista previa de «Forzar reconversión» cuenta `excluded` (documentos de la caché bajo
  una exclusión o que encajan con un patrón, que se borrarán) y la confirmación lo avisa antes de escribir el nombre.
  Cambiar las exclusiones o los patrones invalida una vista previa anterior.

### Changed

- **backend**: doc_organize 1.3.0, wheel de su release en GitHub con su hash en `uv.lock`
  (`sha256:4653d93195f7ca9036f8192881221fa085c784280760c203c12fc09216b3984f`). Sin exclusiones ni patrones, el
  escaneo y su resultado son los de la 1.3.0.
- **backend**: migración `0011` (aditiva y reversible): `scanned_folders.excluded_subpaths` y
  `locations.ignore_patterns`, JSON con `[]` por defecto.

### Docs

- **docs**: G41 pasa a resueltos (L-19 ✅) y las mejoras P2 y P3 de exclusiones quedan hechas. No quedan huecos
  abiertos en doc_organize.

## [1.3.0] - 2026-11-07

Documentos ordenables por columna con doc_organize 1.2.0 (G40).

### Added

- **backend**, **frontend**: Documentos se ordena por ruta, última actualización, estado de conversión o fallos
  seguidos («Ordenar por» y el botón de sentido), con `sort` y `order` en `GET /api/v1/projects/{id}/documents`.
  - Con una carpeta, o filtrando por una, ordena doc_organize directamente.
  - Con varias, la web pide a cada caché su página ordenada y las mezcla con el mismo criterio que la librería
    (empates por ruta, vacíos al final): el orden es el mismo que si todo estuviera en una caché.

### Changed

- **backend**: doc_organize 1.2.0, wheel de su release en GitHub con su hash en `uv.lock`
  (`sha256:b59419526becc69bd3fdada6cd2898b0b82f52808cead7800ce4dc0fb89618d5`).

### Docs

- **docs**: G40 pasa a resueltos (L-18 ✅). No quedan huecos abiertos en doc_organize.

## [1.2.0] - 2026-11-06

Listados homogéneos, roles como usuarios y borrado de la auditoría por fechas.

### Added

- **backend**, **frontend**: todos los listados se pueden **ordenar por columna** y **buscar**, con 25 filas por página
  como mucho y la página, la búsqueda y el orden en la dirección.
  - En el servidor (`q`, `sort` y `order` en los endpoints de usuarios, tenants, ubicaciones, proyectos, ejecuciones,
    sesiones, auditoría, errores de escaneo, grupos de duplicados y documentos del contexto): `sort` solo admite las
    columnas de cada listado (422 con otra), los vacíos van al final y la paginación es estable.
  - En el cliente, las listas cortas: roles, miembros, plantillas, uso de IA, workers y los documentos de cada grupo de
    duplicados.
  - Los grupos de duplicados, que son tarjetas, tienen un selector «Ordenar por».
- **backend**, **frontend**: **eliminar auditoría por fechas** (`POST /api/v1/audit/purge`), solo el administrador de
  la instancia y solo en su tenant activo:
  - primero una vista previa (`dry_run`) con el número de entradas; después hay que teclear ese número
    (`confirm_count`), y si cambió entretanto responde 409;
  - nunca borra las entradas de hoy (422);
  - el borrado queda en la auditoría (`audit.purge`, con el rango y el número).

### Changed

- **frontend**: **Roles** funciona como Usuarios: listado con «Nuevo rol» y, en cada fila, «Editar» en un modal. Los
  predeterminados salen como «Predeterminado» y se abren con «Ver», en solo lectura; borrar un rol pide confirmación.
- **frontend**: 25 filas por página en todos los listados, sin selector de tamaño (Documentos iba de 50 en 50). Los
  grupos de duplicados siguen de 10 en 10.

### Docs

- **docs**: guías de usuarios y sesiones (listados y borrado de auditoría) y de tenants y roles; ASVS V7.
- **docs**: hueco **G40** y su petición **L-18** a doc_organize: los documentos solo se ordenan por ruta hasta que
  `load_cache_page` admita otro orden.

## [1.1.0] - 2026-11-06

La web usa la API nueva de doc_organize 1.1.0 (G38, G11) y la ficha de workers dice lo que hace cada uno. No quedan
huecos abiertos en doc_organize.

### Added

- **backend**: escaneos más robustos en carpetas de red (G11), con variables del worker:
  - `DOW_SCAN_DOCUMENT_TIMEOUT_SECONDS` (0 = sin límite): el documento que tarda más queda como error y el escaneo
    sigue;
  - `DOW_SCAN_IO_RETRIES` (2): reintentos ante errores de lectura transitorios al listar, leer, hashear y copiar;
  - `DOW_SCAN_REUSE_HASHES` (sí): no rehashear lo que no cambió de tamaño ni fecha («Forzar» rehashea todo).
- **backend**, **frontend**: el resultado de un escaneo cuenta los «Ficheros que no se pudieron leer» (`io_errors`).
- **backend**: `GET /api/v1/admin/workers` añade `running` (ejecuciones en marcha de cada worker) y, en `resources`,
  `slots` y los ajustes del escaneo del worker.

### Changed

- **backend**: los tramos de un escaneo largo (G38) los aplica doc_organize con `ScanOptions.max_documents`: la web ya
  no cuenta eventos ni cancela para partir. Cancelar durante el OCR conserva lo ya procesado
  ([ADR-015](docs/adr/ADR-015-endurecimiento.md), enmienda).
- **frontend**: Administración → Ajustes → Workers se entiende mejor:
  - el estado dice **Libre**, **Trabajando (1 de 1)** o **Sin latido**, en vez de «En marcha», que solo indicaba que
    el proceso tenía latido;
  - la memoria muestra el uso actual, el pico desde que arrancó el contenedor y el límite;
  - columna **Escaneo** con los tramos, el tiempo máximo por documento, los reintentos y los hashes;
  - el último latido en relativo («hace 10 s»), las versiones de cada worker y una introducción a la tabla.

### Docs

- **docs**: G38, G11 y G25 pasan a resueltos. G25 (`DocumentMetadata.from_cache_entry`) no se adopta: la vista previa
  de duplicados ya no rehashea, y su `lstat` detecta los ficheros que ya no están y da el tamaño y la fecha actuales.

## [1.0.1] - 2026-11-06

doc_organize 1.1.0, que incluye su hotfix 1.0.1 (G39). La web todavía no usa la API nueva de la 1.1.0
(`max_documents`, timeouts y reintentos, `from_cache_entry`): llegará en la 1.1.0 de la web.

### Changed

- **backend**: doc_organize 1.1.0, wheel de su release en GitHub con su hash en `uv.lock`
  (`sha256:eef6dfa70562cff70771183384452b4a67fd3f56bf2bb8e0c77de69e8bc760d8`). Con sus valores por defecto escanea
  igual que la 1.0.0. Además:
  - los documentos que no son PDF ni imagen ya no pasan por OCR ni se convierten dos veces (G39); las entradas
    `OCR_PENDING` antiguas se reprocesan una vez en el siguiente escaneo con OCR;
  - cancelar o partir en tramos durante el OCR conserva lo ya procesado (G38);
  - libera memoria durante la conversión y el OCR, y no sigue las *junctions* de Windows.

### Fixed

- **backend**, **frontend**: la ficha «Capacidades de la instancia» sumaba solo el worker de la cola `cpu` y decía «No»
  a la GPU aunque un `worker-gpu` la tuviera lista. Ahora una capacidad está si algún worker vivo la tiene, y la ficha
  dice en qué colas cuando no son todas (p. ej. «cola gpu»). `GET /api/v1/instance/capabilities` añade
  `capability_queues`.

### Docs

- **docs**: hueco G39 (los documentos que no son PDF pasan por OCR y se convierten dos veces) y su petición L-17 a
  doc_organize (hotfix 1.0.1). G12 pasa a resueltos: los detectores son públicos desde doc_organize 0.10.0.

## [1.0.0] - 2026-11-06

Primera versión estable. El código es el de [1.0.0rc1](#100rc1---2026-11-05); solo cambia doc_organize, que pasa a su
1.0.0 final (L-15), con la misma API que 1.0.0rc2.

### Changed

- **backend**: doc_organize 1.0.0, wheel de su release en GitHub con su hash en `uv.lock`
  (`sha256:632e1dbb43ee64914d61e42a03256250f265d33e1cfb8c58d7b01a0baf041034`).

## [1.0.0rc1] - 2026-11-05

Fase 10 — endurecimiento y release 1.0 ([ADR-015](docs/adr/ADR-015-endurecimiento.md),
[ASVS L2](docs/security/ASVS_L2.md)). Primera versión candidata de la 1.0, con doc_organize 1.0.0rc2; la 1.0.0 fijará
doc_organize 1.0.0 (L-15), con la misma API.

### Added

- **backend**: los escaneos largos van en **tramos** (G38). Cada `DOW_SCAN_RECYCLE_DOCUMENTS` documentos convertidos
  (200) el escaneo para de forma ordenada y el worker lo sigue en un subproceso nuevo: misma ejecución, memoria limpia.
  - El tramo nuevo salta las carpetas terminadas.
  - La carpeta a medias se retoma sin repetir «forzar».
  - El resultado suma los tramos (`segments`).
  - Si se pide cancelar o vence el tiempo entre tramos, la ejecución se cierra.
- **backend**: límite por IP. Admite 10 inicios de sesión y 120 escrituras a `/api/v1` por minuto
  (`DOW_RATE_LIMIT_LOGIN`, `DOW_RATE_LIMIT_WRITE`); al pasarse, 429 `rate_limited` con `Retry-After`.
- **backend**: `GET /metrics` en formato Prometheus, solo con el secreto `dow_metrics_token` (si no, 404). Incluye:
  - peticiones y duración por ruta (plantilla), ejecuciones por estado, cola y operación;
  - fallidas por código, workers vivos y tamaño de `config.db`.
- **backend**: `python -m app.cli restore <copia> [--yes]` restaura `config.db` y las cachés con la API de backup de
  SQLite.
  - Sin `--yes` solo enseña la vista previa.
  - Se niega con ejecuciones en marcha o un worker vivo.
  - Guarda lo de antes como `.pre-restore-<UTC>`.
- **backend**: `workers.resources` (migración `0010`) con la memoria del contenedor (límite, pico, uso), los OOM y el
  tamaño de tramo, en `GET /api/v1/admin/workers` junto con `gpu_ready`.
- **frontend**: listados por páginas con la página y el tamaño en la URL (`?page=`, `?size=` de 25, 50 o 100):
  - **Documentos** deja el scroll infinito (50 por página);
  - **Duplicados**, 10 grupos por página y los grupos de más de 5 documentos plegados;
  - Ubicaciones y Tenants pasan a ir por páginas;
  - Ejecuciones, Proyectos, Auditoría, Usuarios y Sesiones usan el mismo control.
- **frontend**: **Continuar el escaneo** en un escaneo que se quedó sin memoria, se cortó, superó el tiempo o se canceló
  (editores). Lanza otro con las mismas opciones y sin «forzar».
- **frontend**: aviso cuando termina una ejecución propia, en la aplicación y, si se da permiso desde el menú de
  usuario, también del navegador con la pestaña en segundo plano.
- **frontend**: Ajustes → Workers enseña la GPU, la memoria (pico de límite), las veces sin memoria y el tamaño de tramo
  de cada worker.
- **frontend**: con un proyecto abierto, sus secciones en el menú lateral (cambio del mantenedor en las pruebas).
- **frontend**: aviso de cómo montar carpetas cuando `/mnt` está vacía (cambio del mantenedor en las pruebas).
- **docker**: `--build-arg WITH_LIBREOFFICE=true` (`soffice`) y `WITH_AV=true` (ffmpeg y Whisper, grupo `av`), en
  compose con `DOW_WITH_LIBREOFFICE`/`DOW_WITH_AV`.
- **docker**: `docker-compose.gpu.yml` y `scripts/smoke_variants.py` para probar cada variante en su contenedor.
  Verificadas en un equipo con RTX 5070:
  - GPU: OCR con EasyOCR, 4,5 s frente a 14-30 s en CPU;
  - LibreOffice 7.4 y ffmpeg 5.1 con Whisper.
  - Imágenes: 3,2 GB la CPU, 5,8 GB con LibreOffice y AV, 11 GB la GPU.
- **backend**: `scripts/load_test.py`, prueba de carga en proceso con 100 000 documentos, 10 000 grupos y 5 000
  ejecuciones sintéticos. Todos los listados por debajo de 500 ms de p95; el más lento, la búsqueda por nombre, 273 ms.
- **frontend**: `npm run safe -- install …` instala con `--before=<hoy - 14 días>`.

### Changed

- **frontend**: en el proyecto, **Duplicados** va el primero, en los botones y en el menú.
- **backend**: cabeceras `Strict-Transport-Security` (un año, fuera de `development`) y `Cache-Control: no-store` en
  toda la API.
- **backend**: el cuerpo de las peticiones se limita a `DOW_MAX_REQUEST_MB` (16): 413 `body_too_large`, y 411 a una
  escritura sin `Content-Length`.
- **backend**: `resume`, el estado interno entre tramos, no sale en el resultado de una ejecución.
- **ia**: vuelve la regla de versiones con al menos 14 días (ADR-001 §6):
  - `exclude-newer = "2 weeks"` en uv, sin cambios en el lock;
  - `cooldown` de 14 días en Dependabot;
  - `npm run safe`.
- **docs**: guías de despliegue (restaurar, métricas, límites, variantes, GPU), ejecuciones (tramos, continuar,
  avisos), documentos y duplicados (páginas). Nuevos ADR-015 y el estado ASVS L2.

### Security

- Revisión ASVS L2 completa ([ASVS_L2.md](docs/security/ASVS_L2.md)): sin CRITICAL ni HIGH.
  - Corregidos tres MEDIUM: sin límite por IP, API sin `no-store` y cuerpo sin límite.
  - Corregido un LOW: sin HSTS.
  - Riesgos aceptados en la 1.0: sin segundo factor y sin comprobar contraseñas filtradas.

## [0.10.1] - 2026-11-05

Hotfix de lo encontrado probando la 0.10.0 con documentos reales, y doc_organize 1.0.0rc2.

### Fixed

- **frontend**: al crear un proyecto con una ubicación de destino vacía no se podía elegir carpeta. En «Usar una
  carpeta vacía» la raíz de la ubicación no vale (el backend la rechaza) y ahora se explica, con «Elegir esta carpeta»
  desactivado en ella; en «Crear carpeta nueva» elegir la raíz ya no se muestra como «Aún no has elegido una carpeta».
- **backend**: un escaneo largo que pasaba el límite de memoria del worker (`DOW_WORKER_MEM_LIMIT`, 6 GB) acababa
  como «La operación terminó de forma inesperada». El worker lee el contador `oom_kill` del cgroup y lo cierra como
  `out_of_memory`, con qué hacer: relanzar (el escaneo continúa donde quedó), subir el límite o escanear por partes.

### Changed

- **backend**: doc_organize **1.0.0rc2**, la pre-release de la librería pura (L-11…L-14): se retiran su web integrada,
  `auth/`, el `tenant_id` de `Project`/`Context`, las `*_config_from_store_or_env` y `MkDocsGenerator`. La web no usaba
  nada de eso: no cambia el código, solo el wheel fijado (hash en `uv.lock`). La 1.0.0 final se fijará al cerrar la
  Fase 10.

## [0.10.0] - 2026-11-03

Fase 9 — multi-tenant y roles ([ADR-013](docs/adr/ADR-013-multi-tenant.md),
[guía](docs/guides/tenants_y_roles.md)). Con ella, la paridad con la web integrada de doc_organize es completa.

### Added

- **backend**: tenants (admin de instancia):
  - `GET/POST /api/v1/tenants`, `PATCH/DELETE /api/v1/tenants/{id}` y `GET /api/v1/tenants/{id}/users`;
  - un tenant se crea con sus roles base y solo se borra vacío (409 `tenant_not_empty`; `default`: 409
    `tenant_protected`);
  - su auditoría pasa a `default` al borrarlo.
- **backend**: tenant activo en la sesión (`PUT /api/v1/auth/tenant`, solo admin de instancia, auditado como
  `session.tenant_switch`).
- **backend**: roles del tenant con permisos de administración:
  - catálogo: `users.manage`, `roles.manage`, `audit.read`, `templates.manage`, `projects.create` y
    `projects.all`;
  - `GET/POST /api/v1/roles`, `GET/PATCH/DELETE /api/v1/roles/{id}` y `GET /api/v1/permissions`;
  - los roles base «Administrador» y «Usuario» no cambian; un rol con usuarios no se borra;
  - nadie da un permiso que no tiene (403 `permission_escalation`);
  - quitar permisos o cambiar el rol de alguien cierra sus sesiones.
- **backend**: aislamiento entre tenants en el dominio, con 404 para lo ajeno:
  - proyectos y todo lo que cuelga de ellos, ubicaciones, plantillas, usuarios, sesiones, roles y auditoría;
  - la auditoría de cada petición va al tenant activo, y la de un job, al tenant de su proyecto.
- **backend**: usuarios con `role_id`, `is_instance_admin` y `tenant_id`:
  - mover a alguien de tenant (solo el admin de instancia) le quita sus membresías y sus sesiones;
  - siempre quedan un admin de instancia y un gestor de usuarios por tenant.
- **backend**: migración `0009_tenants_roles`:
  - crea la tabla `roles`, `users.role_id`, `users.is_instance_admin` y `sessions.acting_tenant_id`;
  - los `admin` pasan a admin de instancia con el rol «Administrador»; los `user`, a «Usuario» (decisión E4).
- **frontend**: **Administración → Tenants** y **Administración → Roles**; selector de tenant en la cabecera para el
  admin de instancia; selector de rol, «Administrador de la instancia» y tenant en el formulario de usuario.
- **docs**: guía [Tenants y roles](docs/guides/tenants_y_roles.md), ADR-013 y E2E `tenancy.spec.ts`.

### Changed

- **backend**: `GET /api/v1/auth/me` deja de devolver `role: admin|user`. Ahora trae `tenant`, `acting_tenant`,
  `is_instance_admin`, `role` (el del tenant) y `permissions` (decisión E5).
- **backend**: `POST/PATCH /api/v1/users` usan `role_id` en lugar de `role`.
- **backend**: lo que antes exigía `admin` exige ahora un permiso:
  - usuarios y sesiones: `users.manage`;
  - auditoría: `audit.read`;
  - plantillas: `templates.manage`;
  - lo que es del servidor, ser admin de instancia: ubicaciones, ajustes, IA, workers y capacidades;
  - crear proyectos: `projects.create`;
  - ver y administrar todos los proyectos: `projects.all`.
- **backend**: las ubicaciones son de un tenant y se registran en el tenant activo. Solo cambian de tenant si ningún
  proyecto las usa (decisión E1).
- **backend**: `alembic/env.py` desactiva las claves foráneas de SQLite durante las migraciones y comprueba
  `PRAGMA foreign_key_check`. Así, recrear una tabla ya no dispara los `ON DELETE` de las demás.
- **frontend**: el menú y las guardas de administración van por permisos (`RequireAccess`), no por el rol `admin`.
- **backend**: doc_organize **0.14.0** (L-3a…L-3e, L-8d…L-8f y L-10), que resuelve G30–G37. La web retira sus rodeos
  ([huecos](docs/plan/DOC_ORGANIZE_GAPS.md#resueltos)):
  - IA: fuera los clientes «vigilados»; `ContextBuilder.build(ai_max_failures=3, ai_max_documents=…)`,
    `*Config.retries` (solo errores de transporte, con espera creciente) y el recuento del run desde el `Context`;
  - borrador: muestra con `select_document_sample(roots=)`;
  - contexto: cada documento con nombre repetido conserva su copia (`<stem>-<8 hex>/`, ruta de `organized_path`), sin
    aviso ni `collisions` en el resultado; fuera `clear_temporaries` y la validación propia de `context.json` (un
    `context.json` no válido cuenta como sin contexto y reconstruir lo sustituye).
- **docs**: guía de contexto (nombres repetidos), ADR-014 y huecos G30–G37 en «Resueltos».

## [0.9.0] - 2026-11-03

Fase 8 — IA: clasificación, manifiestos y uso. Con doc_organize **0.13.0** (la fase pedía 0.10.0, L-3). Cierra la
paridad funcional con la web integrada: solo quedan las filas de roles y tenants (Fase 9).

### Added

- **backend**: configuración de IA de la instancia ([guía](docs/guides/ia.md#configuración-ia-administradores),
  [ADR-004](docs/adr/ADR-004-cifrado-secretos.md)):
  - las 5 familias de la web integrada: clasificación de dominios, clasificación por taxonomía, borrador de
    manifiesto, uso de LiteLLM y uso de GitHub Copilot;
  - tabla `ai_settings` (migración `0008_ai`) con los secretos cifrados con MultiFernet (`DOW_FERNET_KEYS`, nueva
    dependencia `cryptography`);
  - precedencia: valor guardado > variable `DOC_ORGANIZE_*`;
  - `GET /api/v1/admin/ai-settings` y `PUT /api/v1/admin/ai-settings/{family}` (admin) nunca devuelven un secreto,
    solo su origen y sus 4 últimos caracteres;
  - la `base_url` se valida (`http`/`https`, sin credenciales, *query* ni fragmento);
  - cada cambio se audita (`ai_settings.update`) sin valores secretos;
  - `GET /api/v1/ai/status` dice a cualquier usuario qué familias están configuradas;
  - `python -m app.cli rotate-secrets` vuelve a cifrar con la primera clave.
- **backend**: clasificación con IA ([guía](docs/guides/ia.md#clasificar-con-ia),
  [ADR-014](docs/adr/ADR-014-uso-de-servicios-de-ia.md)):
  - `context_build` admite `ai_classification`; se usa la familia de un eje o la de dos ejes según el catálogo, y se
    comprueba al encolar (422 `ai_not_configured`);
  - el subproceso descifra solo esa familia y construye el `*Config` de doc_organize (L-3, G3);
  - ajustes administrables nuevos: `ai_timeout_seconds` (30), `ai_retries` (2) y `ai_max_documents_per_run` (500);
  - se deja de llamar a la IA tras una clave rechazada, tras 3 fallos de conexión seguidos o al llegar al tope (G33,
    G34);
  - el run cuenta lo enviado, lo clasificado y los errores (G35); `context_documents.classified_by` marca lo que
    clasificó la IA.
- **backend**: run `taxonomy_draft` (editor; sustituye a `POST .../context/taxonomy-manifest-draft`):
  - envía una muestra de 1–60 documentos convertidos, con rutas relativas a la ubicación (G36);
  - el borrador va en el resultado del run y no se guarda;
  - se audita (`project.taxonomy_draft`) y su tamaño está acotado (256 KiB).
- **backend**: `GET /api/v1/admin/ai-usage` (admin): uso del periodo actual de LiteLLM y de GitHub Copilot.
  - Caché de 5 minutos por fuente en el proceso; `refresh` como mucho cada 30 s; timeout de 10 s.
  - Una fuente que falla no impide ver la otra. El payload original (`raw`) nunca se devuelve.
- **frontend**: **Administración → Configuración IA** y **Administración → Uso de IA**.
- **frontend**: en la página **Contexto**:
  - interruptor «Clasificar con IA», con aviso de que el contenido sale de la aplicación;
  - marca **IA** en los documentos que clasificó la IA;
  - «Pedir borrador», que carga el manifiesto propuesto en el editor sin guardarlo.
- **frontend**: el resultado de los runs muestra los datos anidados (`ai.*`) y las listas de catálogo por nombre.
- **docker**: servicio `litellm-fake` en `docker-compose.e2e.yml`, un LiteLLM Proxy falso para los E2E sin red.
- **docs**: guía [Inteligencia artificial](docs/guides/ia.md), ADR-014 y E2E `ai.spec.ts`.

### Changed

- **frontend**: el menú lateral se desplaza cuando no cabe (con todos los enlaces de administración quedaba fuera de
  pantalla en alturas de 720 px).
- **backend**: los loggers `httpx` y `httpcore` quedan en WARNING sea cual sea `DOW_LOG_LEVEL`. El cliente de uso de
  LiteLLM lleva la clave en la URL (`/key/info?key=…`) y httpx escribe cada URL en INFO (hallazgo de AUDIT_CODE; G37,
  pedido a doc_organize como L-3e).

### Security

- Las credenciales de IA nunca se escriben en claro: ni en respuestas, `config.db`, `run.json`, eventos SSE, ni
  registros. Los tests lo comprueban buscando la clave en todos esos sitios.

## [0.8.0] - 2026-11-02

Fase 7 — contexto y taxonomías. Con doc_organize **0.13.0** (L-8 y L-8a…L-8c, pedidas antes de la fase).

### Added

- **backend**: plantillas de taxonomía ([guía](docs/guides/contexto.md#plantillas-de-taxonomía)):
  - las incluidas en doc_organize (`calidad`, `sgi-integrado`, `sgi-iso27001`) se listan y leen, en solo lectura;
  - las personalizadas viven en `taxonomy_templates` (migración `0007_context`) y las gestiona el admin
    (`PUT`/`DELETE /api/v1/taxonomy-templates/{name}`, auditado), con el Markdown validado por doc_organize. No pueden
    usar el nombre de una incluida (409 `template_builtin`).
  - Mejora opcional: `GET /api/v1/taxonomy-templates/{name}/download` exporta cualquier plantilla como `.md`.
- **backend**: contexto del proyecto ([guía](docs/guides/contexto.md)):
  - run `context_build` (editor, destino `rw`): reúne los documentos convertidos cuyo original, `.md` y `.json` siguen
    ahí; clasifica por dominios (descubiertos, catálogo propio, plantilla o manifiesto del proyecto); copia a la
    carpeta reorganizada sin seguir enlaces; construye el sitio Zensical con `DOW_CONTEXT_SITE_TIMEOUT_SECONDS` (600 s
    por defecto).
    - Los documentos que no se copian y las colisiones de nombre (G30) quedan como avisos.
    - La clasificación se cancela entre documentos.
    - La plantilla se fija al encolar, con su Markdown vigente, que no se devuelve en el run.
  - run `context_delete` (propietario, con vista previa y nombre del proyecto): borra la carpeta reorganizada, el
    sitio, `context.json` y `domains/`. Solo actúa sobre la carpeta de la vista previa confirmada.
  - El resumen y los documentos se proyectan en `project_contexts` y `context_documents`.
    `GET /api/v1/projects/{id}/context` y `.../context/documents` (por dominio o sin clasificar, filtros «no copiados» y
    «nombre repetido») paginan sin leer el destino.
  - `GET`/`PUT /api/v1/projects/{id}/context/taxonomy-manifest`: el manifiesto del proyecto, validado; el `PUT` exige
    editor, destino `rw` y que no haya otra escritura en el proyecto.
- **backend**: sitio aislado ([ADR-010](docs/adr/ADR-010-sitio-de-contexto-aislado.md)):
  - `POST /api/v1/projects/{id}/context/site-session` da una URL `/site/<token>/` con un token firmado, ligado a la
    sesión y al proyecto, que caduca en una hora;
  - `/site/` sirve el sitio con una CSP `sandbox` propia (sin `allow-same-origin`), `no-referrer` y `no-store`, a
    través del resolvedor y sin seguir enlaces. El token no se escribe en los registros.
- **frontend**: pantalla «Contexto» del proyecto: construir con los cuatro catálogos, dominios y documentos paginados,
  avisos, manifiesto editable, borrar en dos pasos y visor del sitio en un iframe `sandbox`. «Plantillas de taxonomía»
  en la administración: duplicar las incluidas, crear, editar, importar y exportar `.md`.
- **docs**: guía `contexto.md` y ADR-010.

### Changed

- **backend**: doc_organize **0.13.0** con el extra `site` (zensical; la imagen no lleva mkdocs). G10 y G27–G29 pasan
  a «Resueltos».
- **backend**: vaciar el histórico del proyecto borra también la proyección del contexto.
- **docker**: uvicorn arranca con `--no-access-log`; el registro de accesos es el de la aplicación, que oculta el
  token del sitio.

### Security

- **backend**: la carpeta reorganizada que se lee de `context.json` (que se puede cambiar desde el recurso de red) se
  valida antes de copiar o borrar (G32), y los temporales `.tmp` que doc_organize escribe sin `O_NOFOLLOW` se quitan
  si no son ficheros normales (G31). Se piden a doc_organize como L-8e y L-8f.

### Notas

- Dos documentos con el mismo nombre en el mismo dominio y tipo se sobrescriben en la carpeta reorganizada (G30,
  limitación de doc_organize): la web los marca y avisa. Pedido como L-8d.
- Un script incrustado en un documento puede leer la URL del sitio con su token: es un riesgo aceptado y acotado
  (lectura del sitio de ese proyecto, una hora como mucho, mientras siga la sesión). Ver ADR-010.

## [0.7.0] - 2026-11-02

Fase 6 — duplicados. Con doc_organize **0.12.1** (L-11a: ruta relativa en `duplicados/` y movimiento sin seguir
enlaces simbólicos).

### Added

- **backend**: duplicados en dos pasos ([guía](docs/guides/duplicados.md)):
  - run `dedup_preview` (editor): busca duplicados exactos, conflictos de versión y, opcionalmente, nombres parecidos
    (umbral 50–100) con el hash de la caché del último escaneo más un `stat` de cada documento (G25), sin tocar
    ningún fichero. Los grupos se guardan en `duplicate_groups` (migración `0006_duplicates`) con rutas relativas; una
    búsqueda nueva sustituye a las anteriores del proyecto. El modo «nombre parecido» se limita a 5 000 documentos sin
    agrupar (`fuzzy_too_large`);
  - run `dedup_apply` con los grupos confirmados y el documento que se conserva en cada uno, en modo `copy` o
    `report_only` (editor) o `move` (propietario, con el origen `rw`). Exige vista previa (`dry_run`) y el nombre del
    proyecto; la vista previa de grupos caduca a los 60 min o si el proyecto cambió. Cada grupo se comprueba justo
    antes de aplicarlo (hash actual y ningún tramo de la ruta es un enlace): si cambió, se salta. Cada fichero movido o
    copiado queda en la auditoría (`duplicate.move`/`duplicate.copy`), más un resumen (`duplicate.apply`) que se
    escribe también si algo falla a mitad. El informe de doc_organize va al estado del proyecto;
  - `GET /api/v1/runs/{id}/duplicate-groups` (paginado, filtro por motivo) y
    `GET /api/v1/projects/{id}/duplicates/last` (última búsqueda y última aplicación).
- **backend**: informe Excel de los grupos (mejora opcional) como artefacto de la búsqueda, con celdas protegidas
  contra fórmulas.
- **frontend**: pantalla «Duplicados»: búsqueda con umbral difuso, grupos lado a lado por motivo, política de
  conservación (más antiguo, más reciente, ruta más corta) con elección manual por grupo, aplicar en dos pasos y aviso
  si ya se aplicaron duplicados después de la búsqueda. Las decisiones se guardan por búsqueda en la pestaña.

### Changed

- **backend**: doc_organize **0.12.1** (L-11a): en `duplicados/` cada fichero conserva su ruta relativa al origen
  (`duplicados/2024/a.pdf`, G24) y doc_organize ya no sigue enlaces simbólicos al mover o copiar (G26). La web pasa
  rutas reales (resueltas una vez por el resolvedor de ubicaciones).
- **backend**: las respuestas de un run `dedup_apply` resumen la lista de grupos en su número.
- **backend**: doc_organize **0.12.0** (L-10a…L-10e), con sus rodeos retirados:
  - la API abre la caché en solo lectura (`CacheManager(read_only=True)`, G21);
  - la búsqueda de la lista de documentos mira la ruta relativa a la carpeta, no la del servidor (G22, retira el
    riesgo aceptado en la 0.6.0), y nuevo filtro por estado de conversión (`conversion_status`);
  - las rutas de las salidas las calcula `resolve_output_paths` de la librería, sin Docling (G20);
  - el escaneo pasa la carpeta de modelos con `ScanOptions.artifacts_path` y sin descargas (G17);
  - los JSON nuevos llevan `source_path` relativa (G23); el visor sigue reescribiendo los antiguos.
  La caché se guarda durante la conversión (G16) y «forzar» no borra salidas de carpetas ilegibles (G19) sin cambios
  en la web.
- **frontend**: filtro «Estado» en la lista de documentos.
- **docs**: doc_organize 0.12.0 publicada (L-10a…L-10e): G16–G23 pasan a «Resueltos» en `DOC_ORGANIZE_GAPS.md`, con
  sus rodeos pendientes de retirar al subir la dependencia, y la deprecación de la web integrada (L-10) pasa a la
  0.13.0 en `TAREAS_DOC_ORGANIZE.md`, `PARIDAD.md`, `DECISIONES_Y_RIESGOS.md` y el README del plan.
- **docs**: guía `duplicados.md`; huecos G24 y G26 resueltos en 0.12.1 (L-11a) y G25 con rodeo en la web.

### Notas

- Una aplicación admite como mucho 10 000 grupos: con más, la pantalla avisa y hay que filtrar por motivo o buscar de
  nuevo tras aplicar una parte.
- El ZIP de exportación del proyecto no incluye el informe de duplicados de doc_organize (lleva rutas absolutas del
  contenedor).

## [0.6.0] - 2026-11-02

Fase 5 — caché, resultados y descargas. Con doc_organize **0.11.0** (L-7, `doc_organize.export`).

### Added

- **backend**: `GET /api/v1/projects/{id}/documents` ([guía](docs/guides/documentos.md)): documentos de la caché de
  doc_organize de todas las carpetas de origen, paginados en servidor (`count_entries`/`load_cache_page`), con búsqueda
  en la ruta y filtro por carpeta; rutas relativas a la carpeta y errores enmascarados.
- **backend**: visor `GET /api/v1/projects/{id}/outputs?path=`: Markdown, JSON e imágenes de `Conversión/` por el
  resolvedor de ubicaciones, leídos desde el descriptor ya abierto (un enlace simbólico no lo saca de la carpeta), con
  tipo fijo, `nosniff`, CSP `sandbox` y máx. 20 MB; el JSON se sirve con `source_path` relativa.
- **backend**: exportaciones como ejecuciones con el fichero como artefacto: `export_zip` (con `dry_run` para ver su
  tamaño; comprueba cuota y espacio libre antes de escribir) y `export_xlsx` (`cache` o `errors`), con
  `doc_organize.export`; cualquier miembro del proyecto puede exportar. Cierra G8 sin copiar código de la web
  integrada.
- **backend**: búsqueda de texto completo (mejora opcional): índice SQLite FTS5 por proyecto (`search.db`, incremental
  por `mtime` y tamaño), actualizado al terminar cada escaneo y con el run `search_index` (editor);
  `GET /api/v1/projects/{id}/search` con fragmentos, todas las palabras, sin tildes, consulta sin sintaxis FTS5 y con
  tiempo acotado (`search_too_broad`).
- **backend**: copias de seguridad (mejora opcional, adelanta parte de la Fase 10): `python -m app.cli backup
  [--dest] [--keep N]` y `verify-backup` de `config.db` y de las cachés con la API de backup de SQLite, manifiesto con
  SHA-256 y permisos solo para el usuario de la aplicación.
- **frontend**: pantalla «Documentos» con lista virtualizada (`@tanstack/react-virtual`), visor Markdown saneado
  (`marked` + DOMPurify: sin scripts, estilos, formularios, marcos ni imágenes externas) y JSON, búsqueda en el
  contenido y panel de exportaciones.

### Changed

- **backend**: doc_organize **0.11.0** con el extra `export` (`openpyxl`). La API importa `doc_organize.cache` solo al
  listar documentos, sin Docling ni torch (G15; lo comprueba el test de arquitectura).
- **backend**: `folder_state` pasa a `app/domain/scan/state.py` (lo usan el escaneo, las exportaciones y la API).
- **backend**, **ci**: regla de versiones con ≥ 2 semanas suspendida hasta la 1.0 (decisión del mantenedor): sin
  `exclude-newer` ni sus excepciones por paquete en `backend/pyproject.toml` (el `uv.lock` no cambia de versiones),
  sin `--before` en npm y sin `cooldown` en Dependabot. La Fase 10 la reactiva.

### Security

- **backend**: los JSON de `Conversión/` que escribe doc_organize llevan `source_path` con la ruta absoluta del
  servidor y el ZIP los copia tal cual (G23); la búsqueda por nombre filtra sobre la ruta absoluta (G22). Riesgos bajos
  aceptados hasta que doc_organize los corrija (L-10e); el visor ya muestra `source_path` relativa.

### Fixed

- **docker**: variante GPU probada con una GPU NVIDIA real (RTX 5070, `sm_120`, driver 616.92): EasyOCR fallaba en
  todos los documentos con OCR porque creaba `~/.EasyOCR` en el sistema de ficheros de solo lectura, y torch perdía la
  caché de kernels CUDA. `runtime-gpu` fija `EASYOCR_MODULE_PATH` y `PYTORCH_KERNEL_CACHE_PATH` en el tmpfs `/tmp`, y
  el entrypoint crea la carpeta de la caché.
- **docker**: `models-init --easyocr` no podía funcionar (la imagen CPU no trae EasyOCR): nuevo servicio
  `models-init-gpu` (perfil `setup-gpu`) con la imagen `runtime-gpu`. Las guías pasaban `python -m …` como comando de
  `models-init`, que ya lo tiene como entrypoint; ahora solo los argumentos (`download --picture-description`).
- **backend**: cada descarga de modelos reescribía `manifest.json` solo con lo pedido y «olvidaba» la visión o EasyOCR
  descargados antes; ahora conserva los grupos opcionales cuyas carpetas siguen en disco.

## [0.5.0] - 2026-11-01

Fase 4 — escaneo y conversión. Con doc_organize **0.10.0**.

### Added

- **backend**: operación `scan` ([guía](docs/guides/escaneo.md)): `ScanCommand.run_streaming` con `ScanOptions`,
  `on_progress` y `CancelToken` en la capa anticorrupción; incremental (solo nuevos o modificados); cada carpeta de
  origen es un ámbito propio (su caché y sus salidas en `Conversión/<carpeta>/`) para que documentos con el mismo
  nombre en carpetas distintas no se pisen (G18) y para no perder la caché de las terminadas (G16); si una carpeta
  falla se siguen las demás; progreso por fases (`discovery`, `conversion`,
  `ocr`) con el documento actual y rutas relativas a la ubicación; recuentos y duraciones (`ScanSummary`,
  `ScanRunReport`) en el resultado del run y errores (`ScanErrorReport`) en la tabla `scan_errors`, sin rutas del
  contenedor.
- **backend**: «forzar reconversión» (`force`): solo propietarios, todas las carpetas, vista previa (`dry_run`: caché,
  documentos que ya no existen y tamaño de las salidas; caduca si cambian las carpetas) y confirmación con el nombre;
  carpeta a carpeta; se niega si una carpeta no se puede leer o su caché tiene documentos de fuera (G19); auditado.
- **backend**: opciones del escaneo validadas contra las capacidades publicadas por los workers vivos de su cola
  (`422 option_unavailable`); «usar GPU» va a la cola `gpu`; `GET /api/v1/instance/capabilities` añade
  `scan_options` y las capacidades `models_ready`, `picture_description_ready` y `gpu_ready`.
- **backend**: carpetas guardadas (`scanned_folders`, migración `0005_scan`): `GET/POST/DELETE
  /api/v1/projects/{id}/scanned-folders` con `used`, último escaneo y disponibilidad; errores paginados en
  `GET /api/v1/runs/{id}/scan-errors` y `GET /api/v1/projects/{id}/scan-errors` (último escaneo).
- **backend**: modelos de Docling sin Internet ([ADR-011](docs/adr/ADR-011-modelos-sin-internet.md)):
  `python -m app.integrations.doc_organize.models download` escribe un manifiesto en `/models/docling` y el job usa
  `DOCLING_ARTIFACTS_PATH`.
- **docker**: variante GPU: grupos de dependencias `cpu` (por defecto) y `gpu` (torch CUDA 13.0 + EasyOCR) en el
  mismo `uv.lock`, etapa `runtime-gpu`, servicio `worker-gpu` (perfil `gpu`, driver NVIDIA ≥ 580); volumen `models` y
  servicio `models-init` (perfil `setup`). La imagen de producción corre con `HF_HUB_OFFLINE=1`.
- **frontend**: pantalla «Escanear» (carpetas con casilla, estado y último escaneo; añadir y quitar; opciones con ayuda
  contextual y desactivadas según la instancia; forzar reconversión en zona roja), página de errores paginada,
  resultado del escaneo y enlace a sus errores en el detalle del run; capacidades de modelos en Ajustes.
- **ci**: E2E de escaneo real con el worker (HTML y TXT sintéticos): progreso, resultado y segundo escaneo con 0
  conversiones. Test de integración (fuera del CI) con conversión real de un PDF generado con Pillow 13, incremental y
  cancelación entre documentos que conserva la caché.
- **docs**: guía [Escaneo y conversión](docs/guides/escaneo.md), ADR-011, notas de la Fase 4 en ADR-002 y ADR-006,
  despliegue con modelos y worker con GPU.

### Changed

- **backend**: al vencer `DOW_JOB_TIMEOUT_SECONDS` el worker pide una **parada ordenada** (`runs.cancel_reason`) y
  espera `DOW_TIMEOUT_GRACE_SECONDS` (10 min) antes de terminar el subproceso: la operación guarda lo hecho y el run
  acaba `failed`/`timeout` con el resultado parcial.
- **backend**: las carpetas de origen de un proyecto ya no pueden anidarse (`422 nested_folders`) en vez de quedarse
  con la de fuera: la ruta de cada salida depende de la carpeta escaneada.
- **frontend**: «Probar el motor» pasa a ser solo para administradores; el proyecto ofrece «Escanear».

### Security

- **backend**: el `run.log` descargable ya no lleva rutas del contenedor ni trazas de las librerías (solo registros de
  la aplicación y avisos, enmascarados, máx. 20 MB); los mensajes de `scan_errors` se enmascaran igual y se guardan
  como mucho 10 000 por run. `models-init` corre sin secretos ni `config.db`.
- **backend**: Pillow **13.0.0** (41 alertas, 5 críticas, al leer JPEG, TIFF, FlashPix y PDF) como mínimo explícito,
  con docling/docling-slim 2.142.0, docling-core 2.104.0, docling-parse 7.22.4 y docling-ibm-models 4.0.4 por
  excepción de seguridad a `exclude-newer` (levantan el límite `pillow<13`).

## [0.4.0] - 2026-11-01

Fase 3 — proyectos y motor de ejecuciones. Con doc_organize **0.10.0**.

### Added

- **backend**: migración `0004_projects_runs` (`projects`, `project_members`, `runs`, `run_events`, `artifacts`,
  `workers`, `periodic_tasks`). Proyectos con origen (ubicación + hasta 20 carpetas) y una carpeta de salidas **propia**
  en una ubicación de destino `rw` (nueva o vacía al crearla), estado de doc_organize en `/data/projects/<id>`
  (`ProjectLayout` con `state_root`, L-5); miembros `owner`/`editor`/`viewer` (cualquier usuario crea proyectos y queda
  como propietario; un admin actúa como propietario de todos); proyecto ajeno o borrado → 404.
- **backend**: motor de ejecuciones ([ADR-002](docs/adr/ADR-002-ejecucion-de-jobs.md)): cola sobre `runs` con reclamo
  atómico (`UPDATE … RETURNING`), colas `cpu`/`gpu`, un subproceso *spawn* por job que recibe solo el `run_id`,
  latido, huérfanos, cancelación cooperativa con terminación forzada fuera de las fases críticas, timeout, una
  escritura por proyecto garantizada por un índice único parcial (`409 write_locked`), tope de 5 runs activos por
  usuario, tareas periódicas (sondeo de ubicaciones, purga del workspace, capacidades) y `run.json`/`run.log` por run.
- **backend**: progreso por **SSE** en `GET /api/v1/runs/{id}/events`, reanudable con `Last-Event-ID`
  ([ADR-008](docs/adr/ADR-008-progreso-sse.md)); historial, detalle, cancelación y descarga de artefactos (adjunto,
  `nosniff`, tipo fijo; 410 tras la retención).
- **backend**: operaciones `noop` (prueba del motor), `history_clear` (`ProjectHistoryCleaner` con `state_root`),
  `project_move` (renombrado atómico o copia → cambio en la BD → borrado del origen, con vuelta atrás si la copia
  falla) y `project_delete` (con o sin las salidas). Las tres que mueven o borran exigen una **vista previa**
  (`dry_run`) de menos de 15 min sin escrituras posteriores y el nombre del proyecto tecleado, rechazan una carpeta de
  salidas sustituida por un enlace y se auditan.
- **backend**: `/api/v1/projects` (+ miembros y lanzar runs), `/api/v1/runs`, `/api/v1/users/lookup`,
  `/api/v1/admin/workers`; ajustes administrables `location_probe_interval_minutes`, `run_retention_days` y
  `user_quota_mb`; `/api/health` añade `worker` (`ok`/`stale`/`none`).
- **frontend**: «Proyectos» (lista, alta con exploradores de origen y destino, dashboard con últimas ejecuciones,
  miembros y zona de peligro con vista previa y confirmación por nombre) y «Ejecuciones» (historial con filtros,
  detalle con progreso en vivo por `EventSource`, anuncios `aria-live` por fase y cada 10 %, avisos, resultado,
  ficheros y cancelación); tarjeta de workers en Ajustes; estado del worker en Inicio.
- **ci**: el E2E levanta `web` + `worker` con un origen de solo lectura y un destino de escritura sintéticos: crea un
  proyecto, sigue el progreso en vivo y cancela una ejecución tras cerrar la pestaña.
- **docs**: ADR-008, notas de implementación en ADR-002/005/007, guías [Proyectos](docs/guides/proyectos.md) y
  [Ejecuciones](docs/guides/ejecuciones.md), despliegue con el worker.

### Changed

- **docker**: el servicio `worker` arranca por defecto (sale del perfil `worker`) y monta las mismas ubicaciones que
  `web`; publica las capacidades de su contenedor y la API deja de lanzar su propio subproceso de capacidades.
- **backend**: borrar una ubicación que usa algún proyecto responde 409.
- **frontend**: la ficha de capacidades indica si no hay worker en marcha y las colas atendidas.
- **backend**: doc_organize **0.10.0** (wheel de su release, SHA-256 `4ca73b85…6fc2` en `uv.lock`), con la API pública
  que necesitan las Fases 3 y siguientes. Sin cambios funcionales en la web.
- **docs**: `DOC_ORGANIZE_GAPS.md` pasa G1–G7, G13 y G15 a «Resueltos» por doc_organize 0.10.0 (G9 y G14 ya lo
  estaban); ADR-006 recoge el workflow de release de doc_organize.
- **ci**: la suite corre en los PR y en `develop`, no en `main`. Los PR se fusionan con squash y `main` avanza por
  fast-forward a un commit de `develop` con el CI en verde (rulesets; `docs/guides/publicar_version.md`).

### Security

- **backend**: certifi 2026.10.18 (retira los raíz de emSign con intermedias comprometidas), filelock 4.2.1 (17
  alertas) y setuptools 84.1.0, con excepción por paquete a `exclude-newer` en `backend/pyproject.toml`. Pillow
  (41 alertas) queda para antes de la Fase 4: exige subir también la familia Docling, que limitaba `pillow<13` hasta
  sus versiones del 2026-10-21/22.

## [0.3.0] - 2026-10-31

Fase 2 — ubicaciones locales/red y ajustes administrables. Sigue con doc_organize **0.9.3**.

### Added

- **backend**: migración `0003_locations_settings` (`locations`, `app_settings`). Ubicaciones registradas por un admin
  bajo `DOW_LOCATIONS_ROOT` (`/mnt`) con uso (origen/destino/ambas), acceso (`ro`/`rw`), tipo (local/red) y ruta para
  mostrar; la carpeta del contenedor es inmutable y se rechazan solapes, la propia `/mnt` y carpetas que contengan
  `data`/`workspace` ([ADR-007](docs/adr/ADR-007-ubicaciones.md)).
- **backend**: resolvedor único de rutas (`app/domain/locations/paths.py`): solo rutas relativas; rechaza absolutas,
  UNC, unidades, `\`, `..` y bytes nulos (400); `resolve(strict)` + `is_relative_to` contra enlaces simbólicos;
  mismo 404 para «fuera de la ubicación» y «no existe»; montaje caído o colgado → 503 con timeout de E/S.
- **backend**: sondeo de ubicaciones (`ok`/`degraded`/`unavailable`: existencia, lectura, latencia, espacio libre y
  escritura en `rw`) bajo demanda; `/api/health` añade el peor estado agregado (`locations`).
- **backend**: `/api/v1/locations` (CRUD admin, lectura para cualquier sesión sin la ruta del contenedor),
  `/api/v1/fs/browse` (sustituye a `/api/fs/browse`), `/api/v1/admin/mounts`, `/api/v1/admin/settings` y
  `/api/v1/instance/capabilities` + `/api/v1/admin/capabilities/refresh`.
- **backend**: ajustes administrables sin reiniciar con precedencia BD > `DOW_*` > defecto
  ([ADR-012](docs/adr/ADR-012-ajustes-administrables.md)): sesión, bloqueo, contraseña y umbrales del sondeo; auditados.
- **backend**: ficha de capacidades (GPU, Whisper + ffmpeg, LibreOffice) obtenida en un **subproceso** con caché de 1 h:
  importar los detectores de doc_organize carga Docling y torch (G15).
- **frontend**: «Ubicaciones» (lista con semáforo de estado accesible, detalle con explorador), alta/edición con el
  explorador de `/mnt`, «Comprobar» y borrado con confirmación por nombre; componentes `FolderBrowser` y `StatusLight`;
  «Administración → Ajustes» con origen de cada valor y ficha de capacidades.
- **ci**: `docker-compose.e2e.yml` monta una carpeta sintética en `/mnt/e2e` y un E2E registra y explora una ubicación.
- **docs**: ADR-007, ADR-012, guías [Ubicaciones](docs/guides/ubicaciones.md) y
  [Montar carpetas de red](docs/guides/carpetas_de_red.md); hueco G15 en `DOC_ORGANIZE_GAPS.md`; PARIDAD del
  explorador y del semáforo.

### Changed

- **backend**: las dependencias de la API y el CLI reciben los ajustes efectivos (`SettingsDep` = `Settings` con
  `app_settings` aplicado).

## [0.2.0] - 2026-10-31

Fase 1 — identidad y multiusuario. Sigue con doc_organize **0.9.3** (esta fase no usa su API).

### Added

- **backend**: migración `0002_identity` con `tenants` (fila `default`), `users` (`tenant_id`, nombre único en la
  instancia), `sessions` y `audit_log`; contraseñas Argon2id (`pwdlib[argon2]`) con política de 12–128 caracteres,
  distinta del usuario y fuera de las 10 000 más frecuentes de SecLists (también su núcleo sin dígitos ni símbolos);
  bloqueo tras 5 intentos fallidos durante 15 minutos.
- **backend**: sesión de servidor en la cookie `__Host-dow_session` (`HttpOnly; Secure; SameSite=Lax`) con caducidad
  por inactividad y absoluta, rotación al iniciar sesión y CSRF de doble envío firmado (`__Host-dow_csrf` +
  `X-CSRF-Token`); en `development`, `dow_session`/`dow_csrf` sin `Secure`.
- **backend**: `/api/v1/auth` (`csrf`, `login`, `logout`, `me`, `password`), `/api/v1/users` (alta, edición, cambio de
  rol, desactivación, restablecer contraseña y `unlock`), `/api/v1/sessions` (el admin, todas; cada usuario, las
  suyas) y `/api/v1/audit` (filtros por acción, autor y fechas con zona).
- **backend**: `python -m app.cli create-admin --username <u> [--password-stdin]` para el primer administrador.
- **frontend**: inicio de sesión, guardas de ruta, menú de usuario, cambio de contraseña, «Mis sesiones» y
  administración de usuarios (con desbloqueo), sesiones y auditoría; formularios con React Hook Form + Zod; pantallas
  en rutas lazy con `features.json` cargado bajo demanda y librerías en chunks propios (ningún chunk supera 500 kB).
- **ci**: el job `image` crea un admin con el CLI y ejecuta los E2E de login, administración y cambio de contraseña.
- **docs**: guía [usuarios y sesiones](docs/guides/usuarios_y_sesiones.md), primer admin en la guía de despliegue y notas
  de implementación en ADR-003.

### Changed

- **backend**: los errores de dominio (`AppError`) se devuelven como *problem details* con su estado HTTP.
- **docs**: `PARIDAD.md` marca las filas de la Fase 1; borrar usuarios pasa a desactivarlos (sustitución deliberada).

### Security

- Respuesta `401` única en el login (usuario inexistente, desactivado, bloqueado o contraseña errónea) con verificación
  ficticia para igualar tiempos; la auditoría no guarda el nombre probado si el usuario no existe.

## [0.1.0] - 2026-10-31

Fase 0 — fundaciones. Consume doc_organize **0.9.3**.

### Added

- **backend**: esqueleto FastAPI con capas `core`, `db`, `api`, `domain`, `integrations/doc_organize`, `jobs` y
  `workspace`. Ajustes `DOW_*` con Docker secrets (`dow_app_secret_key` y `dow_fernet_keys` obligatorios en
  producción); logs JSON con `request_id` (`X-Request-ID`); errores RFC 9457; cabeceras de seguridad y CSP; SQLite con
  WAL, `synchronous=NORMAL`, `busy_timeout` y claves foráneas; Alembic con la revisión `0001` vacía.
- **backend**: `GET /api/health` (`200 ok` / `503 degraded`) con las versiones de la aplicación y de doc_organize y el
  estado de `config.db`; SPA servida en `/` con *fallback*; `/api/docs` solo en `development` y sin
  `/api/openapi.json` en producción.
- **backend**: capa anticorrupción con test de arquitectura (solo `app/integrations/doc_organize` importa
  doc_organize o Docling; `domain` sin FastAPI); `scripts/export_openapi.py --check`; worker mínimo (`app.jobs.worker`).
- **frontend**: React 19 + TypeScript 5.9 estricto + Vite 8, Mantine 9 (tema claro/oscuro automático), React Router 8,
  TanStack Query 5, i18next en español (`core.json` / `features.json`), cliente `openapi-fetch` generado; layout con
  navegación por fases, página de salud y 404; ESLint, Prettier, Vitest y E2E de humo con Playwright.
- **docker**: Dockerfile multi-stage (`frontend-build`, `backend-build`, `backend-dev`, `runtime` CPU) con usuario no
  root, `read_only`, `tmpfs`, `cap_drop: ALL`, `no-new-privileges` y `HEALTHCHECK`; compose con `web` y `worker`
  (perfil), secretos y volúmenes `data`/`workspace`; `docker-compose.dev.yml` con ubicaciones locales de prueba;
  `scripts/generate_secrets.py`.
- **ci**: jobs `backend`, `frontend`, `docs` (`zensical build --strict`) e `image` (build, `/api/health`, import de
  Docling en la imagen y E2E); Dependabot para uv, npm, Docker y Actions con *cooldown* de 14 días.
- **docs**: sitio Zensical; ADR-001 a ADR-006; `PARIDAD.md` (inventario L-0 de la web integrada: 65 rutas HTTP,
  4 WebSocket y 20 plantillas); guías de desarrollo, despliegue y publicación; `LICENSE` (MIT), `CONTRIBUTING.md` y
  plantillas de issue.
- **ia**: configuración IA para Claude Code y GitHub Copilot (WD-0.3).

### Changed

- **docs**: `DOC_ORGANIZE_GAPS.md` con G14 y la sección «Resueltos» (G9 y G14 por doc_organize 0.9.3; G1 en parte).

### Removed

- `scripts/check_doc_links.py`: lo sustituye `zensical build --strict`.

### Notas

- doc_organize se instala desde el wheel de su release `v0.9.3` (URL + hash en `uv.lock`); torch y torchvision, desde
  el índice CPU de PyTorch.
