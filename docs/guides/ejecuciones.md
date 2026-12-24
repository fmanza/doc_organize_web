# Ejecuciones

Todo lo que tarda (escanear, convertir, deduplicar, mover o borrar) se hace como una **ejecución**: la aplicación la
pone **en cola** y el *worker* la ejecuta en segundo plano. Por eso puedes **cerrar la pestaña**: la ejecución sigue y
al volver ves cómo va.

## Estados

| Estado | Significa |
|---|---|
| … En cola | Esperando a que haya un worker libre |
| ▶ En marcha | Ejecutándose; el detalle muestra el progreso en vivo |
| ✓ Terminada | Acabó bien; mira el resultado y los ficheros |
| ✕ Fallida | Acabó con un error; el detalle explica el motivo |
| ■ Cancelada | Se canceló |

En cada proyecto solo puede haber **una operación que escriba a la vez** (escanear, actualizar la búsqueda, aplicar
duplicados, construir o borrar el contexto, mover, vaciar y borrar). Si lanzas otra, la aplicación avisa de que hay una
en curso. Las vistas previas, las exportaciones y las pruebas no cuentan.

Cada usuario puede tener como mucho **5 ejecuciones en cola o en marcha** a la vez («Demasiadas ejecuciones en curso»),
para que nadie acapare la cola. Las que dejan ficheros (escaneos, exportaciones, búsquedas de duplicados) no se lanzan
si ya has llenado tu cuota del workspace, cuando el administrador ha fijado una («Cuota de espacio superada»).

Cuando hay varias en cola, los proyectos **se turnan**: aunque uno tenga muchas esperando, la primera de otro proyecto
entra en cuanto haya un hueco. Dentro de un proyecto se respeta el orden de llegada. Lo que ya está en marcha no se
interrumpe, así que una ejecución larga puede hacer esperar a las demás
([más huecos](despliegue.md#varios-proyectos-a-la-vez)).

## Historial

**Ejecuciones** lista las de tus proyectos de la más reciente a la más antigua, con búsqueda y filtros por estado y
operación;
desde un proyecto, «Ver todas» muestra solo las suyas. Cada fila es una ejecución completa: operación, proyecto,
estado, cuándo se lanzó, cuánto duró y quién la lanzó. La lista va por páginas; la página está en la dirección de la
pantalla, así que «Atrás» vuelve a la anterior y puedes compartir el enlace.

### Avisos al terminar

Cuando termina una ejecución que lanzaste tú, aparece un aviso abajo a la derecha (bien, fallida o cancelada) con un
enlace a su detalle, estés en la pantalla que estés. Si además quieres que avise el navegador con la pestaña en segundo
plano, elige «Avisarme en el navegador cuando termine una ejecución» en el menú de tu usuario y acepta el permiso.

### Notificaciones

La campana de la cabecera guarda los avisos de tus ejecuciones terminadas (bien o con error), aunque tuvieras la
aplicación cerrada cuando acabaron; el número indica cuántas no has leído. Abrir una desde su enlace la marca leída, y
«Marcar todas leídas» las marca todas. No se avisa de los turnos del chat (ya se ven en la conversación), de las vistas
previas ni de las ejecuciones canceladas. Quien administra la instancia recibe además un aviso si falla la
[copia de seguridad periódica](despliegue.md#copias-periódicas). Las leídas se borran a los 30 días (`DOW_NOTIFICATION_RETENTION_DAYS`).

## Detalle

- **Progreso**: fase, elementos procesados (de un total, si se conoce) y elemento actual. Se actualiza solo; los
  lectores de pantalla anuncian los cambios de fase y cada 10 %.
- **Avisos**: mensajes de la operación (p. ej. «Cancelación solicitada»). Se ven los 200 últimos; «Ver los N avisos
  anteriores» muestra el resto. La página guarda como mucho los 1000 últimos; al terminar, los que dejó la operación
  están también en `run.log`, que se descarga desde «Ficheros».
- **Resultado**: recuentos al terminar (ficheros, tamaños, documentos convertidos…). En un escaneo, enlace a los
  documentos con errores ([Escaneo](escaneo.md)); en una exportación, ficheros y tamaño ([Documentos](documentos.md)).
- **Consumo de IA** (2.1): en las ejecuciones que usan IA, por tarea, el modelo, los documentos enviados, los resueltos
  con la caché y los tokens de entrada y salida.
- **Ficheros**: lo que deja la ejecución (resultados y su registro, `run.log`, sin rutas internas del servidor ni
  trazas de error, con un máximo de 20 MB) para descargar. Se borran pasados
  `run_retention_days` días (30 por defecto); el historial se conserva.

### Escaneos largos: tramos

Docling usa cada vez más memoria durante un escaneo largo con OCR. Para que no se agote, el worker parte el escaneo en
**tramos**: cada 200 documentos convertidos (`DOW_SCAN_RECYCLE_DOCUMENTS`) para de forma ordenada y sigue en un
proceso nuevo, que empieza con la memoria limpia. Es la misma ejecución: el progreso, los avisos («Tramo 2: el escaneo
sigue…») y el resultado continúan, y al terminar el detalle dice en cuántos tramos se hizo. No tienes que hacer nada.

En **Administración → Información → Workers** se ve cada worker: si está **libre** o **trabajando** (y en cuántas ejecuciones de cuántas posibles), su memoria ahora y el pico desde que arrancó, y sus ajustes de escaneo (tramos, tiempo máximo por documento, reintentos de lectura y si reutiliza los hashes). «Sin latido» quiere decir que el worker está parado o caído.

Si una carpeta de red tiene ficheros que no se pueden leer, el resultado lo cuenta en «Ficheros que no se pudieron leer» y cada uno aparece entre los errores del escaneo; el resto se escanea igual.

## Cancelar

«Cancelar ejecución» (quien la lanzó, un propietario del proyecto o un administrador). Si estaba en cola, se cancela
al momento. Si estaba en marcha, se detiene en el siguiente punto seguro y lo ya hecho se conserva; si no responde en
30 segundos, el worker la termina. Construir el contexto conserva el anterior
([qué pasa al cancelar](contexto.md#construir)).

## Si algo falla

| Mensaje | Qué pasó |
|---|---|
| El worker dejó de responder | El worker se cayó con la ejecución en marcha; se marcó al volver a arrancar |
| El worker se detuvo | Se paró el worker (p. ej. en un despliegue) |
| Superó el tiempo máximo; se guardó lo hecho hasta parar | Duró más de `DOW_JOB_TIMEOUT_SECONDS` (6 h por defecto). Se pidió una parada ordenada: un escaneo conserva lo convertido y el siguiente continúa desde ahí |
| El worker no puede atender alguna de las opciones del escaneo | El worker que la reclamó no tiene GPU, audio/vídeo o el modelo pedido |
| La ubicación «…» no está disponible | El origen o el destino no respondía |
| El worker se quedó sin memoria | El sistema terminó la operación al pasar el límite de memoria del worker (`DOW_WORKER_MEM_LIMIT`, 6 GB por defecto). Un escaneo conserva lo ya convertido y continúa al relanzarlo; si se repite, sube el límite ([despliegue](despliegue.md#variables)) o escanea las carpetas de origen por separado |
| La operación terminó de forma inesperada | El proceso de la ejecución se cortó por otra causa. El detalle está en el registro de la ejecución y en `docker compose logs worker` |

Un escaneo que se quedó sin memoria, se cortó, superó el tiempo o se canceló muestra **Continuar el escaneo** en su
detalle (editores y propietarios): lanza otro con las mismas carpetas y opciones y, como la caché guarda lo convertido,
solo convierte lo que falta. Si el original usaba «Forzar reconversión», el nuevo no la repite: ya vació la caché y
volver a hacerlo empezaría de cero.

Cualquier otra operación se puede volver a lanzar. Si una ejecución se queda en cola mucho tiempo, comprueba en
**Inicio** que el worker está «en marcha».
