# Subida de documentos desde el navegador (mejora opcional del ROADMAP)

Estado: PLAN + AUDIT_PLAN, pendiente de aprobación y de las decisiones D1–D4.

## PLAN

### Objetivo

Que un editor pueda añadir documentos a un proyecto desde el navegador, sin acceso a la carpeta de red, y que el
siguiente escaneo los convierta como a cualquier otro. Hoy los documentos solo entran copiándolos en la ubicación de
origen por fuera de la aplicación.

### Por qué antivirus, cuotas y validación de tipos

Subir es la primera vez que la aplicación **escribe ficheros que vienen de fuera en las carpetas de origen**. Eso abre
tres riesgos que hoy no existen:

1. **Contenido malicioso (antivirus)**. El fichero acaba en una carpeta de red que otras personas abren con Word, Excel
   o el lector de PDF, y que Docling analiza en el worker. Un documento con macros, un PDF con un exploit o un ejecutable
   renombrado a `.pdf` llegaría a todos ellos con la confianza de «está en la carpeta de calidad». El antivirus (ClamAV,
   libre, en un contenedor aparte) analiza cada fichero **antes** de que salga de la cuarentena.
2. **Llenar el disco o abusar del servicio (cuotas)**. Hoy el cuerpo de una petición está limitado a 16 MB
   (`DOW_MAX_REQUEST_MB`) y solo hay cuota para los ficheros de las ejecuciones (`DOW_USER_QUOTA_MB`). Sin límites, un
   usuario (o una sesión robada) podría llenar la ubicación de red o el volumen `/data`, o subir miles de ficheros
   pequeños que disparan escaneos enormes. Hacen falta límites por fichero, por subida, por usuario y por proyecto.
3. **Ficheros que no son lo que dicen (validación de tipos)**. La extensión la pone el cliente. Hay que comprobar el
   contenido real (los primeros bytes, «magic numbers») y que coincide con la extensión, aceptar solo los formatos que
   doc_organize convierte (`SUPPORTED_EXTENSIONS`: pdf, docx, xlsx, pptx, odt, imágenes, csv, txt, html, eml…), y
   rechazar variantes con macros (`.docm`, `.xlsm`), ejecutables y comprimidos. Los formatos Office modernos son ZIP:
   se comprueba que el contenido descomprimido no se dispare (bomba ZIP). También el **nombre**: sin rutas (`../`),
   sin caracteres de control, normalizado y sin pisar un fichero existente.

### Flujo

1. **Subir**: `POST /api/v1/projects/{id}/uploads` (multipart, editor o superior) con uno o varios ficheros y la
   carpeta de origen destino (una de las del proyecto, o su subcarpeta de subidas, D1). La API los **escribe por
   trozos** en una cuarentena en `/data/uploads/<id>/` (nunca en memoria ni en la ubicación), con los límites de
   tamaño aplicados mientras llegan, y crea un registro `uploads` por fichero en estado `quarantined`.
2. **Revisar**: un run `upload_check` (cola `cpu`) valida el tipo por contenido, comprueba la bomba ZIP y pasa el
   fichero por ClamAV (`clamd`, protocolo `INSTREAM` por TCP). Resultado por fichero: `accepted`, `rejected_type`,
   `rejected_virus` o `error`.
3. **Publicar**: los aceptados se copian a la ubicación de origen con un nombre único (`informe.pdf`,
   `informe (2).pdf`…), primero a un temporal oculto y luego `rename` atómico; la cuarentena se borra. Los rechazados
   se borran al momento (los infectados no se guardan) y quedan solo en el registro y la auditoría.
4. **Escanear**: opcionalmente, el run encola después un escaneo incremental de esa carpeta (D4). Aviso en la campana
   al terminar (notificaciones de la 3.16).

### Rutas y componentes

- Backend: modelo `Upload` (proyecto, usuario, nombre original y final, carpeta, tamaño, sha256, tipo detectado,
  estado, motivo, run, fechas) y migración `3009`; dominio `app/domain/uploads/` (límites, nombres, tipos, publicación);
  operación `upload_check` en `app/jobs/operations/`; cliente de ClamAV `app/integrations/clamav.py` (socket, sin
  dependencias nuevas); API `app/api/v1/uploads.py`; ajustes `uploads_enabled` (False), `upload_max_file_mb` (100),
  `upload_max_files` (50 por subida), `upload_user_quota_mb` y `upload_project_quota_mb` (por día), `clamav_host`/
  `clamav_port`; el límite del cuerpo sube solo en esta ruta.
- Ubicaciones: una ubicación de origen admite subidas solo si es `rw` y un administrador lo activa
  (`uploads_allowed`), D1.
- `docker-compose.yml`: servicio `clamav` (imagen oficial `clamav/clamav`, con `freshclam` actualizando firmas) en un
  perfil `uploads`, en la red interna, sin puerto publicado.
- Frontend: botón «Subir documentos» en el proyecto (arrastrar y soltar, lista con progreso y resultado por fichero),
  textos es/en y guía de usuario y despliegue.

### Decisiones pendientes (con propuesta)

- **D1. Dónde se escriben**: en una subcarpeta fija de subidas dentro de una carpeta de origen del proyecto
  (`_subidas/`, propuesto) o en cualquier carpeta de origen. Propuesta: subcarpeta fija, para que nada subido se mezcle
  con lo que mantiene la gente a mano y se pueda revisar o borrar en bloque.
- **D2. Sin antivirus disponible**: rechazar (propuesto, *fail-closed*) o publicar sin analizar. Propuesta: la subida
  queda en cuarentena hasta que ClamAV responda, y caduca a las 24 h.
- **D3. Límites por omisión**: 100 MB por fichero, 50 ficheros por subida, 1 GB por usuario y día, 5 GB por proyecto
  y día.
- **D4. Escaneo después de subir**: automático (propuesto) o a mano.

### Riesgos

- Funcional: nombres repetidos o carpetas de red lentas; subidas grandes que se cortan (se reintenta el fichero, no la
  subida entera).
- Técnico: ClamAV necesita ~1,5 GB de RAM y descargar firmas al arrancar; la imagen base no cambia (es otro
  contenedor).
- Seguridad: es la mayor superficie nueva de la aplicación (escritura de contenido ajeno en carpetas compartidas).

## AUDIT_PLAN

- **Riesgos funcionales**:
  - La ubicación de origen suele ser de solo lectura y compartida: por eso las subidas exigen `rw` más el permiso
    explícito del administrador, y la subcarpeta fija (D1).
  - Un escaneo en marcha mientras se publica: la publicación es una escritura del proyecto y respeta
    `uq_runs_project_write` (espera o se encola).
  - Borrar lo subido: fuera de alcance en esta versión (se borra en la carpeta, como hoy); se registra quién subió qué.
- **Riesgos técnicos**:
  - Memoria: la subida se escribe por trozos a disco y el antivirus recibe el fichero por *stream*; nada entero en
    memoria. Límite del cuerpo propio de la ruta, el resto sigue en 16 MB.
  - LSP/ISP: el cliente de ClamAV es una interfaz de un método (`scan(path) -> Clean | Infected(name) | Unavailable`),
    síncrona como el worker, con un doble en los tests; el run reutiliza el motor de ejecuciones.
  - Ficheros huérfanos en la cuarentena (caída a medias): purga periódica con `claim_periodic`.
- **Riesgos de seguridad**:
  - Recorrido de rutas y enlaces: nombre saneado (solo el nombre base, NFC, sin control ni reservados de Windows),
    destino resuelto con `resolve_within` y comprobado de nuevo antes del `rename`; nunca se sigue un enlace.
  - Tipos: lista blanca por contenido y extensión a la vez; sin macros, ejecutables ni comprimidos; límite de
    descompresión y de número de entradas en los ZIP de Office.
  - Antivirus *fail-closed* (D2); firmas al día (`freshclam`); el nombre del virus solo va a la auditoría y al aviso,
    nunca el contenido.
  - Abuso: rol editor, CSRF, límites por fichero, subida, usuario y proyecto, `rate_limit_write`, auditoría de cada
    subida y de cada rechazo, y `uploads_enabled` desactivado por omisión.
  - Lo publicado conserva el propietario del proceso del contenedor (uid 10001), no el del usuario: se documenta.
  - Pasar `/security-review` antes del PR.
- **Simplificaciones posibles**:
  - Sin reanudar subidas cortadas a medias (se repite el fichero).
  - Sin vista previa del documento antes de publicarlo.
  - Sin subir carpetas enteras ni ZIP para descomprimir.
- **Veredicto: GO_CONDICIONAL**, con estas condiciones:
  1. Decidir D1–D4.
  2. Tests de: recorrido de rutas, tipo que no coincide con la extensión, `.docm`, bomba ZIP, EICAR (fichero de prueba
     estándar de antivirus) rechazado, ClamAV caído (*fail-closed*), cuotas, nombres repetidos, aislamiento por
     proyecto y tenant, y que nada pasa a la ubicación sin el análisis.
  3. Migración `3009` reversible.
  4. `/security-review` sin hallazgos altos antes del PR.

---

## IMPLEMENT (2026-12-11)

- Backend: modelo `Upload` + migración `3009`, `domain/uploads` (nombres, tipos por contenido, cuarentena,
  publicación con `.part` + `os.replace`), cliente `integrations/clamav.py` (zINSTREAM), operación `upload_check`,
  caducidad de la cuarentena en el worker, API `/projects/{id}/uploads`. D4: ajuste `upload_scan_after` y parámetro
  `scan_after` por subida.
- Frontend: tarjeta «Subir documentos» en la ficha del proyecto, interruptor en la ubicación, ajustes y textos es/en.
- Despliegue: servicio `clamav` (perfil `uploads`), `docker/clamav/clamd.conf`, `DOW_CLAMAV_*` en compose.
- Docs: guía `subidas.md`, despliegue, ubicaciones, CHANGELOG.
- Verificación: backend 1135 passed / 49 skipped; frontend 295/295; ruff, mypy, tsc, eslint, prettier y
  `zensical build --strict` limpios. ClamAV real 1.5.5 probado aparte (EICAR detectado, PDF de 40 MB limpio).

## SECURITY_REVIEW

| Sev. | Hallazgo | Estado |
|---|---|---|
| 🟡 Medio | Subidas en paralelo del mismo usuario se saltaban la cuota diaria (cada PUT calculaba la cuota libre antes de que las otras confirmaran). | Corregido: un fichero a la vez por usuario (`_RECEIVING`, web en un solo proceso); 429 si hay otro en curso. Test `test_one_file_at_a_time_per_user`. |
| 🟢 Bajo | `publish`: entre `_unique` y `os.replace` otro proceso podría crear el mismo nombre en `_subidas` y se pisaría. Requiere escribir en la carpeta compartida a la vez. | Aceptado (sin `link` fiable en SMB). |
| 🟢 Bajo | `publish`: comprobación de enlace de `_subidas` y `mkdir` no atómicas (TOCTOU) frente a quien escriba en el recurso compartido. | Aceptado: el resultado se revalida con `resolve()` dentro de la raíz. |
| 🟢 Bajo | El PUT es async pero escribe en disco y en la BD de forma síncrona: bloquea el bucle mientras dura cada trozo. | Aceptado (un fichero por usuario, trozos pequeños); a vigilar. |

Sin hallazgos altos ni críticos: condición del AUDIT_PLAN cumplida. Si algún día la web usa `--workers`, el candado
pasa a la BD.
