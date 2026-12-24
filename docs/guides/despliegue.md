# Despliegue

El despliegue de producción es un servidor Linux con Docker Compose (D9). Docker Desktop solo se usa para desarrollo
([entorno de desarrollo](desarrollo.md)).

## Primer arranque

```bash
git clone https://github.com/fmanza/doc_organize_web.git
cd doc_organize_web
python3 scripts/generate_secrets.py      # crea secrets/app_secret_key.txt y secrets/fernet_keys.txt (0600 recomendado)
docker compose up -d --build
curl http://127.0.0.1:8080/api/health
# primer administrador (no hay credenciales por defecto); la contraseña se pide por el terminal:
docker compose exec web python -m app.cli create-admin --username <usuario>
# modelos de Docling para PDF e imágenes (necesita red una vez; el worker trabaja sin Internet, ADR-011):
docker compose --profile setup run --rm models-init
```

Después, entra en `http://127.0.0.1:8080` con ese usuario. Gestión de usuarios y sesiones:
[usuarios y sesiones](usuarios_y_sesiones.md).

`/api/health` responde `200` con `status: ok` cuando `config.db` responde y doc_organize está instalado; si no, `503`
con `status: degraded`. El `HEALTHCHECK` de la imagen usa el mismo endpoint.

## Qué levanta

| Servicio | Proceso | Cuándo |
|---|---|---|
| `web` | API + SPA en el puerto 8080, publicado solo en `127.0.0.1` | siempre |
| `worker` | `python -m app.jobs.worker`: ejecuta las operaciones en cola (`cpu`), un subproceso por operación | siempre (desde la Fase 3); arranca cuando `web` está sano |
| `worker-analysis` | El mismo worker, cola `analysis` y concurrencia 1 (análisis exhaustivo del chat, desactivado por omisión) | siempre |
| `worker-gpu` | El mismo worker con la imagen `runtime-gpu`, cola `gpu` (escaneos con «Usar GPU») | perfil `gpu` |
| `clamav` | Antivirus de las subidas (`clamav/clamav:1.5.5`, puerto 3310 solo en la red interna) | perfil `uploads` |
| `models-init` | Descarga los modelos de Docling al volumen `models` y termina | perfil `setup`, a mano |

`web` y `worker` usan la misma imagen (`worker-gpu`, la `runtime-gpu`); todos con usuario no root (uid 10001),
sistema de ficheros de solo lectura, `tmpfs` en `/tmp`, sin capacidades y `no-new-privileges`. `clamav` corre también
sin root (su usuario `clamav`), sin capacidades y con `no-new-privileges`. Todos tienen límite de procesos e hilos, y los
que quedan en marcha, de memoria ([Variables](#variables)); de CPU no, porque depende del servidor.

Sin `worker` la aplicación funciona, pero las ejecuciones se quedan **en cola**. `/api/health` indica su estado en
`worker` (`ok`, `stale` si dejó de latir, `none` si no hay ninguno) sin cambiar el `status` general, y
**Administración → Información** lista los workers con su último latido. El worker publica también la ficha de
capacidades (GPU, audio/vídeo, LibreOffice, modelos) y sondea las ubicaciones cada
`location_probe_interval_minutes`.

### Antivirus de las subidas (3.17)

[Subir documentos](subidas.md) necesita ClamAV. Se levanta con el perfil `uploads`:

```bash
docker compose --profile uploads up -d
```

La primera vez descarga las firmas (unos minutos) y luego las actualiza solo; las guarda en el volumen `clamav`.
Usa unos 2–3 GB de memoria (`DOW_CLAMAV_MEM_LIMIT`, 3g por omisión). Su configuración es
`docker/clamav/clamd.conf` (límites de tamaño por encima del máximo de subida y aviso de macros OLE). Mientras no
responde, lo subido se queda en cuarentena: nunca se publica sin analizar. Desde la 3.18 la cuota de subida se reserva en la base
de datos, así que la web puede correr con varios procesos (`uvicorn --workers N`) sin que se pueda superar; un proxy
delante debe conservar `Content-Length` en las subidas. Después hay que activar las subidas en
**Ajustes** y en la ubicación de origen.

### Ayuda en `/docs/` (3.5)

`web` sirve también este sitio de documentación en `/docs/`, **sin iniciar sesión**, y la interfaz lo enlaza con
**Ayuda** (icono de la cabecera y enlace de la página de acceso). Va dentro de la imagen: la etapa `docs-build` del
`Dockerfile` lo construye con Zensical a partir de `docs/`, así que sigue la versión de la aplicación y no necesita
Internet (usa las fuentes del sistema). Tiene su propia CSP, que solo admite los scripts inline del tema por su hash
`sha256`. Si la imagen no lo lleva (`DOW_DOCS_DIR` sin `index.html`), `/docs/` no se sirve.

### Diagnóstico (2.0)

**Administración → Diagnóstico** (admin de instancia) ejecuta `check_environment` de doc_organize en el servidor web:
Python, docling y sus modelos, los extras (Excel, sitio con un build de prueba, audio y vídeo), la GPU y LibreOffice,
cada uno con «Correcto», «Aviso» o «Error» y qué hacer. Con «Probar también los modelos de IA» envía además un texto
sintético a los modelos de clasificar, describir y diseñar la taxonomía (y al de agentes, si tiene modelo propio) y
pide un vector al de embeddings si tiene modelo propio, con la clave de cada tarea: gasta unos pocos tokens y detecta
un alias que no existe en el proxy o un modelo sin `json_schema`. El resultado no lleva claves, la URL del proxy ni
rutas del servidor; cada diagnóstico queda en la auditoría. Como mucho uno cada 30 segundos. Tras actualizar a la 2.0,
es la forma rápida de comprobar la IA.

Comprueba el contenedor `web`; la conversión la hacen los workers, cuyas capacidades (GPU, audio y vídeo, LibreOffice,
modelos) están en **Información**.

### IA

La IA se configura en **Administración → IA → Configuración** (ver [Inteligencia artificial](ia.md)) o con las
variables de entorno de doc_organize 2.0 en `web` y `worker`: `DOC_ORGANIZE_LITELLM_BASE_URL`,
`DOC_ORGANIZE_LITELLM_VIRTUAL_KEY` y, por tarea (`CLASSIFY`, `ENRICH`, `TAXONOMY_DESIGN`, `AGENT`, `EMBED`),
`DOC_ORGANIZE_LITELLM_MODEL_<TAREA>` y `DOC_ORGANIZE_LITELLM_VIRTUAL_KEY_<TAREA>`, opcionales. Lo guardado en la página
manda sobre las variables.

- Sin modelo, cada tarea usa el alias `doc-organize-<tarea>` (`doc-organize-classify`, `doc-organize-enrich`,
  `doc-organize-taxonomy-design`, `doc-organize-agent`, `doc-organize-embed`): defínelos en el LiteLLM Proxy o pon el
  modelo de cada tarea. El de `embed` tiene que ser un modelo de embeddings.
- El plazo de cada petición es de **120 s** por defecto («Tiempo máximo por petición de IA» en **IA → Parámetros**, o
  `DOW_AI_TIMEOUT_SECONDS`); el borrador y los agentes tienen el suyo (300 s, `DOW_AI_DRAFT_TIMEOUT_SECONDS`).
- Con modelos de **Ollama**, sube su `num_ctx`: por defecto es 4096 y recorta en silencio; los agentes necesitan 32768
  (ver [Modelos locales](ia.md#modelos-locales-ollama)).
- Las variables de la 1.x (`DOC_ORGANIZE_LITELLM_CLASSIFICATION_*`, `_TAXONOMY_CLASSIFICATION_*`, `_ENRICHMENT_*`,
  `_TAXONOMY_MANIFEST_DRAFT_*`), `DOC_ORGANIZE_GITHUB_USERNAME` y `DOC_ORGANIZE_GITHUB_PAT` no
  se leen y, desde la 3.0, tampoco se avisa de ellas: quítalas (ver [Actualizar a la 3.0](#actualizar-a-la-30)).

### Modelos de Docling

Los PDF y las imágenes necesitan modelos (maquetación, tablas, OCR). El worker corre con `HF_HUB_OFFLINE=1` y los lee
del volumen `models` (solo lectura); los descarga `models-init`, que sí tiene red
([ADR-011](../adr/ADR-011-modelos-sin-internet.md)):

```bash
docker compose --profile setup run --rm models-init                                   # base (~1 GB)
docker compose --profile setup run --rm models-init download --picture-description    # + visión
docker compose restart worker                                                         # vuelve a publicar las capacidades
```

Cada descarga conserva en el manifiesto los modelos opcionales que ya estaban (visión, EasyOCR). Repítelo al actualizar la aplicación si cambia la versión de Docling (CHANGELOG). Sin modelos, el resto de formatos se
convierte y los PDF e imágenes quedan como errores del escaneo.

### Worker con GPU

Para escanear con «Usar GPU» hace falta un worker de la cola `gpu` en una máquina con GPU NVIDIA, **driver ≥ 580**
(CUDA 13.0) y [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/):

```bash
docker compose --profile setup-gpu run --rm models-init-gpu   # base + EasyOCR; construye runtime-gpu (varios GB)
docker compose --profile gpu up -d --build                     # worker-gpu
```

`models-init-gpu` usa la imagen `runtime-gpu` porque EasyOCR solo está en ella; no necesita GPU. Para añadir también
la visión: `docker compose --profile setup-gpu run --rm models-init-gpu download --easyocr --picture-description`.

La imagen `runtime-gpu` lleva torch con CUDA y EasyOCR; el CI no la construye por tamaño. Probada con una RTX 5070
(Blackwell, `sm_120`) y driver 616.92: el OCR con EasyOCR en GPU tarda la mitad que RapidOCR en CPU. EasyOCR y la caché
de kernels de torch escriben en el tmpfs `/tmp` (`EASYOCR_MODULE_PATH`, `PYTORCH_KERNEL_CACHE_PATH`), porque el
contenedor es de solo lectura. Con una sola GPU, deja
`DOW_WORKER_CONCURRENCY=1` en `worker-gpu` (valor por defecto) para no agotar su memoria.

Para probar la variante en un equipo con GPU, encima de la pila E2E (carpetas sintéticas de `dev-data/e2e`):

```bash
export COMPOSE_FILE="docker-compose.yml:docker-compose.e2e.yml:docker-compose.gpu.yml"   # «;» en Windows
docker compose --profile setup-gpu run --rm models-init-gpu
docker compose --profile gpu up -d --build
docker compose exec -T worker-gpu python - --gpu < scripts/smoke_variants.py
```

`scripts/smoke_variants.py` enseña la ficha de capacidades del contenedor y convierte un HTML y un PDF escaneado
sintéticos con OCR, primero en CPU y, con `--gpu`, con EasyOCR en la GPU; sale con error si algo no cuadra.

### LibreOffice y audio/vídeo

Las imágenes no los llevan por defecto (pesan). Se añaden al construir, en las dos variantes:

```bash
DOW_WITH_LIBREOFFICE=true DOW_WITH_AV=true docker compose build
docker compose exec -T worker python - --libreoffice --av < scripts/smoke_variants.py
```

- `DOW_WITH_LIBREOFFICE=true`: `soffice` (paquete `libreoffice-calc-nogui`) para las hojas `.xls` antiguas.
- `DOW_WITH_AV=true`: `ffmpeg` y Whisper (grupo `av` de `backend/pyproject.toml`) para «Incluir audio y vídeo». El
  modelo de Whisper se descarga la primera vez que se usa: el worker necesita salida a Internet para eso, o el modelo
  en la caché de `HF_HOME` del volumen `models`.

Las ubicaciones se montan **igual en `web` y en `worker`** (y en `worker-gpu`, si se usa; mismas rutas bajo `/mnt`):
la API valida y explora y el worker lee y escribe. Al detener el worker (`docker compose stop worker`) las operaciones en marcha se interrumpen y
quedan como fallidas («El worker se detuvo»); se pueden volver a lanzar.

## Secretos

Docker secrets montados en `/run/secrets/`:

| Secreto | Fichero | Uso |
|---|---|---|
| `dow_app_secret_key` | `secrets/app_secret_key.txt` | Firma del token CSRF de cada sesión |
| `dow_fernet_keys` | `secrets/fernet_keys.txt` | Cifrado de credenciales IA (Fase 8); lista separada por comas para rotar ([Rotar la clave de cifrado](ia.md#rotar-la-clave-de-cifrado)) |

Sin ambos, la aplicación no arranca en producción. `secrets/` nunca se versiona. Guarda una copia segura: sin
`dow_fernet_keys` no se pueden descifrar las credenciales guardadas.

## Volúmenes

| Volumen | Ruta | Contenido |
|---|---|---|
| `data` | `/data` | `config.db`, `projects/<id>/` (caché e historial de doc_organize por carpeta de origen y `passages/`, el índice de pasajes de la búsqueda y el chat) y `backups/`. Siempre en disco local, nunca NFS/CIFS |
| `workspace` | `/workspace` | Una carpeta por ejecución (`runs/<id>/`: `run.json`, `logs/run.log`, ficheros resultado); se purga según `run_retention_days` |
| `models` | `/models` | Modelos de Docling (ADR-011); solo lectura en `web` y en los workers, escritura en `models-init` (que no recibe secretos ni `config.db`) |

Las ubicaciones de documentos (carpetas locales o montajes SMB/NFS del host) se pasan al contenedor bajo `/mnt` y se
registran en la aplicación: [Montar carpetas de red](carpetas_de_red.md) y [Ubicaciones](ubicaciones.md).

## Variables

Se ajustan en un `.env` junto a `docker-compose.yml` (plantilla en `.env.example`):

| Variable | Por defecto | Uso |
|---|---|---|
| `DOW_TAG` | `dev` | Etiqueta de la imagen |
| `DOW_PORT` | `8080` | Puerto publicado en `127.0.0.1` |
| `DOW_LOG_LEVEL` | `INFO` | Nivel de log (JSON por stdout) |
| `DOW_WORKER_MEM_LIMIT` | `6g` | Límite de memoria del worker (Docling consume mucha por documento). Si un escaneo largo termina con «El worker se quedó sin memoria», súbelo (p. ej. `8g`) |
| `DOW_WORKER_GPU_MEM_LIMIT` | `8g` | Límite de memoria de `worker-gpu` |
| `DOW_WEB_MEM_LIMIT` | `2g` | Límite de memoria de `web`. Medido: unos 400 MB de pico con la suite E2E, el diagnóstico y una subida de 600 MB. Súbelo si `web` se reinicia por falta de memoria |
| `DOW_PIDS_LIMIT` | `1024` | Procesos e hilos de cada contenedor de la aplicación. Medido con 32 CPU: 81 en `web` y 131 en `worker` con OCR; crece con las CPU |
| `DOW_FORWARDED_ALLOW_IPS` | (vacío) | Proxies de los que se acepta la IP del cliente ([Detrás de un proxy TLS](#detrás-de-un-proxy-tls)). Vacío: la puerta de enlace de la red de Docker |
| `DOW_SCAN_RECYCLE_DOCUMENTS` | `200` | Documentos convertidos tras los que un escaneo sigue en un proceso nuevo (tramos, [Ejecuciones](ejecuciones.md#escaneos-largos-tramos)); 0 = nunca. Bájalo si aún se queda sin memoria |
| `DOW_SCAN_DOCUMENT_TIMEOUT_SECONDS` | `0` | Tiempo máximo por documento y pasada de conversión. 0 = sin límite. Cómo elegirlo: [Tiempo máximo por documento](#tiempo-máximo-por-documento) |
| `DOW_SCAN_IO_RETRIES` | `2` | Reintentos ante errores de lectura transitorios (cortes breves de una carpeta de red) al listar, leer, hashear y copiar, con espera de 1 s que se duplica en cada intento. Un fichero que los agota sale en «Ficheros que no se pudieron leer» |
| `DOW_SCAN_REUSE_HASHES` | `true` | No rehashear un fichero cuyo tamaño y fecha coinciden con la caché: ahorra horas en carpetas grandes de red. No detecta un cambio que conserve tamaño y fecha; «Forzar reconversión» rehashea todo |
| `DOW_WITH_LIBREOFFICE`, `DOW_WITH_AV` | `false` | Al construir: imagen con LibreOffice o con audio y vídeo |

Variables de la aplicación (se añaden a `environment:` de `web` y de cada worker —`worker`, `worker-chat`, `worker-analysis` y `worker-gpu`—, p. ej. en `docker-compose.override.yml`).
Los administradores pueden cambiarlas también desde **Administración → Ajustes** (las de IA, en **IA → Parámetros**)
sin reiniciar; lo guardado allí tiene prioridad ([ADR-012](../adr/ADR-012-ajustes-administrables.md)):

| Variable | Por defecto | Uso |
|---|---|---|
| `DOW_SESSION_IDLE_MINUTES` | `60` | Cierre de sesión por inactividad |
| `DOW_SESSION_ABSOLUTE_HOURS` | `12` | Duración máxima de una sesión |
| `DOW_LOGIN_MAX_ATTEMPTS` | `5` | Fallos seguidos que bloquean la cuenta |
| `DOW_LOGIN_LOCKOUT_MINUTES` | `15` | Duración del bloqueo |
| `DOW_PASSWORD_MIN_LENGTH` | `12` | Longitud mínima de contraseña |
| `DOW_LOCATION_PROBE_TIMEOUT_SECONDS` | `10` | Tiempo máximo de una comprobación o listado de ubicación |
| `DOW_LOCATION_LATENCY_DEGRADED_MS` | `500` | Latencia a partir de la que una ubicación está degradada |
| `DOW_LOCATION_MIN_FREE_GB` | `5` | Espacio libre mínimo de una ubicación (0 = no se comprueba) |
| `DOW_LOCATION_PROBE_INTERVAL_MINUTES` | `5` | Cada cuánto sondea el worker las ubicaciones (0 = nunca) |
| `DOW_SCHEDULE_TIMEZONE` | `UTC` | Zona horaria IANA (p. ej. `Europe/Madrid`) de la hora de los escaneos programados |
| `DOW_NOTIFICATION_RETENTION_DAYS` | `30` | Días que se guardan las notificaciones ya leídas |
| `DOW_CLAMAV_HOST` / `DOW_CLAMAV_PORT` | `clamav` / `3310` | Dónde está ClamAV (subidas) |
| `DOW_CLAMAV_TIMEOUT_SECONDS` | `300` | Tiempo máximo del análisis de un fichero |
| `DOW_RUN_RETENTION_DAYS` | `30` | Días que se guardan los ficheros de las ejecuciones terminadas (el historial se conserva) |
| `DOW_USER_QUOTA_MB` | `0` | Espacio de ficheros de ejecuciones por usuario (0 = sin límite) |
| `DOW_BACKUP_INTERVAL_HOURS` | `0` | Cada cuántas horas hace el worker una [copia de seguridad](#copias-periódicas) (0 = nunca; máximo 720) |
| `DOW_BACKUP_KEEP` | `7` | Copias periódicas que se conservan (de 1 a 365) |
| `DOW_AI_TIMEOUT_SECONDS` | `120` | Tiempo máximo de cada petición de IA |
| `DOW_AI_RETRIES` | `2` | Reintentos de una petición de IA ante fallos de conexión |
| `DOW_AI_MAX_DOCUMENTS_PER_RUN` | `500` | Documentos que una ejecución puede enviar a la IA, por tarea |
| `DOW_AI_DRAFT_TIMEOUT_SECONDS` | `300` | Tiempo máximo de las tareas largas (borrador de manifiesto y agentes) |
| `DOW_AI_DRAFT_RETRIES` | `0` | Reintentos de las tareas largas |

Límites de la API (no administrables, Fase 10):

| Variable | Por defecto | Uso |
|---|---|---|
| `DOW_RATE_LIMIT_LOGIN` | `10` | Inicios de sesión por minuto e IP; al pasarse, 429 con `Retry-After`. Se suma al bloqueo por cuenta |
| `DOW_RATE_LIMIT_WRITE` | `120` | Escrituras (`POST`, `PUT`, `PATCH`, `DELETE`) a `/api/v1` por minuto e IP |
| `DOW_MAX_REQUEST_MB` | `16` | Tamaño máximo del cuerpo de una petición (413) |

Los límites se cuentan en la memoria de la API: valen mientras sea un único proceso (como en la imagen). Detrás de un
proxy, la IP es la que el proxy pone en `X-Forwarded-For`, si es de confianza; si no, todas las peticiones parecen venir
del proxy y comparten el límite. Cómo configurarlo y comprobarlo: [Detrás de un proxy TLS](#detrás-de-un-proxy-tls).

El sitio de contexto se sirve en `/site/<token>/…` y el token es una credencial temporal
([ADR-010](../adr/ADR-010-sitio-de-contexto-aislado.md)): la aplicación no la escribe en sus registros, y el proxy
inverso de delante tampoco debería (enmascara la ruta `/site/` en su registro de accesos).

Variables del worker (en `environment:` del servicio `worker`; no son administrables):

| Variable | Por defecto | Uso |
|---|---|---|
| `DOW_WORKER_QUEUES` | `cpu` | Colas que atiende (`cpu`, `gpu`; `worker-gpu` atiende `gpu`) |
| `DOW_WORKER_CONCURRENCY` | `1` | Operaciones simultáneas (Docling consume mucha memoria) |
| `DOW_WORKER_HEARTBEAT_SECONDS` | `10` | Latido; un run sin latido durante 3 intervalos se da por huérfano |
| `DOW_JOB_TIMEOUT_SECONDS` | `21600` | Duración máxima de una operación (6 h); al vencer se pide una parada ordenada y lo hecho se guarda |
| `DOW_CANCEL_GRACE_SECONDS` | `30` | Plazo para atender una cancelación antes de terminar el subproceso |
| `DOW_CONTEXT_SITE_TIMEOUT_SECONDS` | `600` | Tiempo máximo de `zensical build` al construir el contexto y el sitio sin conexión; si se pasa, el contexto queda sin sitio y con un aviso |
| `DOW_TIMEOUT_GRACE_SECONDS` | `600` | Plazo de la parada ordenada al vencer el tiempo máximo (un PDF grande con OCR tarda minutos; si no para, se pierde la caché de la carpeta en curso) |

### Varios proyectos a la vez

Los proyectos **se turnan**: cuando queda un hueco libre, empieza la ejecución del proyecto que lleva más tiempo sin
empezar ninguna en esa cola y, dentro de él, la más antigua. El turno decide quién va después, pero **no interrumpe** lo
que está en marcha: con un solo hueco, un escaneo de horas retiene a los demás proyectos hasta que termina.

Si eso molesta, da más huecos a la cola `cpu`. Cada operación simultánea es un proceso con su propio Docling, así que
suben la memoria y el uso de CPU:

- `DOW_WORKER_CONCURRENCY: "2"` en `environment:` de `worker`. Las dos operaciones comparten `DOW_WORKER_MEM_LIMIT`:
  súbelo a la vez, en principio al doble. Si se pasa, el sistema termina una de ellas («El worker se quedó sin memoria»).
- Otro servicio igual que `worker` en `docker-compose.override.yml`. Cada uno tiene su propio límite de memoria y uno sin
  memoria no afecta al otro.

En **Administración → Información → Workers** está el pico de memoria de cada worker desde que arrancó: es la medida para
decidir el límite con tus documentos.

### Tiempo máximo por documento

Sin límite (`DOW_SCAN_DOCUMENT_TIMEOUT_SECONDS=0`, por defecto), un solo PDF problemático puede consumir las 6 horas de
la ejecución. No hay un valor recomendado: depende de los documentos, del OCR y del servidor. Para elegirlo:

1. Lanza un escaneo normal, sin límite, con documentos representativos (los más grandes y los escaneados incluidos).
2. Al terminar, los avisos de la ejecución resumen los segundos por documento y pasada (mediana, percentiles 95 y 99 y
   máximo), y entre sus ficheros está `tiempos_por_documento.csv`, con cada documento, su pasada (`conversion` u `ocr`),
   los segundos y si se convirtió.
3. Ordena el CSV por segundos. Pon el límite claramente por encima del documento más lento que quieras seguir
   convirtiendo entero.

El límite se aplica a cada pasada por separado; un documento con OCR tiene dos. El primer documento de cada pasada
incluye la carga de los modelos, y en cada tramo nuevo se vuelven a cargar: no lo tomes como referencia. Con un límite ya
puesto, los tiempos salen recortados: para revisarlo, mide sin él.

Al llegar al límite, un PDF o una imagen se queda con las páginas hechas hasta entonces y sale como **convertido a
medias** en Documentos; si no dio tiempo a ninguna, queda como error. Los demás formatos quedan como error. El escaneo
sigue con el siguiente. Una página que no responde no se puede interrumpir: se deja de esperar pasado el doble del límite
(con límites de menos de un minuto, el límite más un minuto) y acaba en segundo plano, con un pico de memoria, así que úsalo junto con los tramos.

## Copias de seguridad

`app.cli backup` copia `config.db` (usuarios, proyectos, ejecuciones, auditoría) y la caché de doc_organize de cada
carpeta de origen con la API de backup de SQLite, sin parar la aplicación, y comprueba la copia:

```bash
docker compose exec web python -m app.cli backup --keep 7          # en /data/backups/<fecha UTC>/
docker compose exec web python -m app.cli verify-backup /data/backups/20261102T030000Z
```

Cada copia lleva un `manifest.json` con el tamaño y el SHA-256 de cada base de datos; `--keep N` borra las más
antiguas y deja `N`, contando la nueva. El índice de pasajes (`passages/`) no se copia: se regenera con «Actualizar la búsqueda». Las
copias quedan en el mismo volumen `data`: llévalas fuera del servidor (p. ej. un `cron` del host que copie
`/var/lib/docker/volumes/<proyecto>_data/_data/backups`) y trátalas como datos sensibles, porque `config.db` contiene
los *hashes* de las contraseñas y las sesiones.

### Copias periódicas

La aplicación no hace copias por su cuenta hasta que lo decidas. Hay dos formas; usa una:

**Desde la aplicación**: en **Administración → Ajustes → Retención, cuotas y copias**, pon «Copia de seguridad cada
(horas)», por ejemplo `24`. La primera se hace en menos de un minuto y las siguientes, al cumplirse el intervalo. La hace
un worker, sin parar nada, en `/data/backups/auto/<fecha UTC>/`; la comprueba y solo entonces borra las que pasan de
«Copias periódicas que se conservan». Las hechas a mano no cuentan ni se borran.

- Debajo de los ajustes se ve **cómo acabó el último intento** (en marcha, correcta o fallida) y la fecha y el tamaño de la
  copia más reciente que se conserva.
- Antes de empezar comprueba que caben la copia y 512 MB más. Con `N` copias conservadas hace falta sitio para `N` + 1.
- Si no hay espacio, la copia no es correcta o falla, no se borra ninguna anterior y quienes administran la instancia
  reciben un aviso en la campana (uno por motivo hasta que lo lean). Se vuelve a intentar en el siguiente intervalo.
- Si el worker se para a mitad, esa copia queda incompleta, sin `manifest.json`: en Ajustes sale como fallida, pero no
  llega aviso a la campana, y se borra sola pasado un día. La siguiente se hace en el siguiente intervalo.

**Con `cron`** en el servidor, si prefieres una hora fija o encadenarla con la copia a otro equipo. Cada día a las 3:00,
en la carpeta de `docker-compose.yml`:

```bash
0 3 * * * cd /opt/doc_organize_web && docker compose exec -T web python -m app.cli backup --keep 7 >> /var/log/dow-backup.log 2>&1
```

`-T` es necesario: `cron` no tiene terminal. El comando termina con un código distinto de 0 si la copia falla o no pasa la
comprobación.

### Restaurar

```bash
docker compose stop web worker                                                      # nada en marcha
docker compose run --rm --no-deps web python -m app.cli restore /data/backups/20261102T030000Z    # vista previa
docker compose run --rm --no-deps web python -m app.cli restore /data/backups/20261102T030000Z --yes
docker compose up -d                                                                # aplica las migraciones
```

Sin `--yes` solo enseña qué bases de datos sustituiría. Con `--yes` comprueba la copia (como `verify-backup`), se
niega si hay ejecuciones en marcha o un worker vivo, guarda cada base de datos actual como
`<fichero>.pre-restore-<fecha UTC>` y vuelca encima la de la copia con la API de backup de SQLite. Solo escribe
`config.db` y las `projects/<id>/…/cache.db` del manifiesto; las cachés de proyectos que no estén en la copia no se
tocan. Al arrancar, la aplicación aplica las migraciones si la copia es de una versión anterior. Una copia que esté
fuera del volumen se monta antes en el contenedor (p. ej. `-v /ruta/copias:/restore:ro` y `restore /restore/<fecha>`).
Si algo sale mal, los `.pre-restore-*` son la base de datos de antes: se restauran copiándolos sobre la original con
la aplicación parada. Las salidas de los proyectos (Markdown, JSON) están en la ubicación de destino, no en la copia.

## Métricas

`GET /metrics` da métricas en formato Prometheus: peticiones y duración por ruta (la plantilla, sin ids), ejecuciones
por estado, cola y operación, fallidas por motivo (`out_of_memory`…), workers vivos y tamaño de `config.db`. Solo
existe con el secreto `dow_metrics_token` (sin él, 404):

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))" > secrets/metrics_token.txt
```

Añádelo a `secrets:` de `web` en un `docker-compose.override.yml` (`dow_metrics_token: file: ./secrets/metrics_token.txt`)
y configura Prometheus con `authorization: { credentials_file: … }`. Como el resto de la API, mejor que no salga del
servidor: el proxy puede no publicar `/metrics`.

## Detrás de un proxy TLS

Publica el puerto solo en `127.0.0.1` (por defecto) y pon delante un proxy inverso con TLS (nginx, Caddy, Traefik)
que reenvíe a `http://127.0.0.1:8080`. Fuera de `development` la aplicación responde con `Strict-Transport-Security` (un
año): sírvela siempre por HTTPS. El progreso en vivo (SSE, Fase 3) necesita el *buffering* desactivado en el proxy
para `/api/v1/runs/*/events`. Ejemplo con nginx (certificados aparte):

```nginx
server {
    listen 443 ssl;
    server_name documentos.example.internal;
    client_max_body_size 2g;                 # el límite de subida lo pone la aplicación

    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_request_buffering off;         # subidas grandes: sin copia intermedia en el proxy
    }
    location ~ ^/api/v1/runs/[^/]+/events$ {
        proxy_pass http://127.0.0.1:8080;
        proxy_buffering off;
        proxy_read_timeout 1h;
    }
}
```

### IP real de los usuarios

La auditoría y los límites por minuto usan la IP de cada usuario, que el proxy manda en `X-Forwarded-For`. La aplicación
solo la acepta de los proxies de confianza:

- **Proxy en el mismo servidor**: no hay que configurar nada. Lo que reenvía a `127.0.0.1` le llega al contenedor desde
  la puerta de enlace de su red de Docker, y al arrancar se confía solo en ella.
- **Proxy en otro contenedor o en otra máquina**: pon su IP, o la red en la que está, en `DOW_FORWARDED_ALLOW_IPS`
  (separadas por comas) y vuelve a crear `web`. Sustituye al valor por defecto. La red de un contenedor se ve con
  `docker network inspect <red>`. Si ya definías `FORWARDED_ALLOW_IPS` en un `docker-compose.override.yml`, se respeta.

**No uses nunca `*`**, ni una red en la que haya usuarios: la aplicación aceptaría la dirección que diga el propio
cliente. Por lo mismo, mantén el puerto publicado solo en `127.0.0.1`, sobre todo con Docker Desktop, donde todo lo que
entra por el puerto publicado llega desde la puerta de enlace.

**Compruébalo** entrando desde dos equipos distintos y mirando la columna IP de **Administración → Auditoría**: debe
salir la de cada equipo. Si en todas las entradas sale la misma (normalmente `172.x.0.1`), el proxy no es de confianza
o no manda la cabecera.

## Actualizar

```bash
git pull
docker compose up -d --build     # entrypoint.sh aplica las migraciones de config.db antes de arrancar
```

Antes, haz una copia (`app.cli backup`, arriba). Para volver atrás: imagen anterior y, si la versión nueva añadió
migraciones, `alembic downgrade <revisión>` dentro del contenedor antes de cambiar de imagen. El CHANGELOG avisa de las
que no se pueden deshacer: en ese caso, se vuelve atrás restaurando la copia.

### Desde qué versión se actualiza

Desde la 3.0 las migraciones parten de una **línea base** con la revisión `0033`
([ADR-018](../adr/ADR-018-linea-base-de-migraciones.md)), la de la 2.7.x y la 2.8.x. Una `config.db` de una versión
anterior a la 2.7 no arranca: el contenedor se para con el mensaje «La base de datos está en la revisión …, de una
versión de la web anterior a la 2.7». En ese caso instala antes la 2.8.x, arráncala una vez para que migre y vuelve a
instalar la versión nueva.

### Límites y proxy (después de la 3.18.6)

No hay que cambiar nada, pero vuelve a copiar `docker-compose.yml` si usas el tuyo. `web` pasa a tener límite de memoria
(`DOW_WEB_MEM_LIMIT`, 2g) y la auditoría empieza a mostrar la IP de cada usuario si el proxy está en el mismo servidor;
los límites por minuto pasan a contarse por persona. Las firmas del volumen `clamav` se conservan. Para volver atrás, el
`docker-compose.yml` y la imagen anteriores: no hay migraciones.

### Actualizar a la 3.14

Sin migraciones ni ajustes nuevos: basta con cambiar la imagen. Para volver atrás, la imagen 3.13.x.

### Actualizar a la 3.13

La migración `3006` añade la columna `chat_turns.draft` (el borrador sin verificar de una respuesta en curso; vacía
fuera de ese momento). No cambia datos existentes. Para volver atrás: `alembic downgrade 3005` dentro del contenedor con
la imagen 3.13 y después la imagen 3.12.x.

### Actualizar a la 3.11

La migración `3005` crea las tablas de asistentes del chat (`assistants`, `assistant_versions`) y la columna
`chat_turns.assistant_version_id`. No cambia datos existentes. Para volver atrás: `alembic downgrade 3004` dentro del
contenedor con la imagen 3.11 y después la imagen 3.10.x; se pierden los asistentes creados y la marca del asistente en
los turnos (el texto de los turnos se conserva).

### Actualizar a la 3.0

La 3.0 retira la compatibilidad heredada de la 1.x y la 2.x y cambia el contrato HTTP (ver el CHANGELOG):

1. Si la instancia está por debajo de la 2.7, instala la 2.8.x y arráncala una vez (arriba).
2. Haz una copia de `config.db` (`app.cli backup`).
3. Quita del entorno de `web` y `worker` las variables `DOC_ORGANIZE_LITELLM_<CLIENTE>_*` de la 1.x
   (`_CLASSIFICATION_*`, `_TAXONOMY_CLASSIFICATION_*`, `_ENRICHMENT_*`, `_TAXONOMY_MANIFEST_DRAFT_*`),
   `DOC_ORGANIZE_GITHUB_USERNAME` y `DOC_ORGANIZE_GITHUB_PAT`: no se leen y la página de IA ya no avisa de ellas.
4. Al migrar, la `3001` borra las columnas de colisiones de nombre (contextos construidos con doc_organize 0.13.0) y
   deja en el log del arranque un aviso con los ids de los proyectos que tenían alguna
   (`3001: proyectos con colisiones de nombre…`). **Reconstruye el contexto** de esos proyectos: la web ya no marca
   esos documentos.
5. En los proyectos convertidos con doc_organize anterior a 0.12.0 (web anterior a la 0.6.x), el visor muestra solo el
   nombre del fichero en el JSON: usa **«Forzar reconversión»** en [Escaneo](escaneo.md#forzar-reconversión) para
   recuperar la ruta relativa (y para que los JSON del ZIP dejen de llevar la ruta completa del servidor).
6. Si tienes clientes propios de la API, regenéralos contra el nuevo `openapi.json`.

Para volver atrás: `alembic downgrade 0033` dentro del contenedor con la imagen 3.0 y después la imagen 2.8.x. Las
columnas vuelven, pero sin sus valores (colisiones a 0 y sin el texto 1.x de las plantillas).
