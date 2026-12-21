# Subida de documentos: arrastrar y soltar, subcarpetas y cuota sin candado en memoria (web 3.18)

## PLAN

### Objetivo

1. **Arrastrar y soltar** ficheros y carpetas enteras sobre la tarjeta «Subir documentos» (además del botón).
2. **Subcarpeta elegida** bajo `_subidas/` (p. ej. `_subidas/2026-12 facturas/`), y que una carpeta arrastrada
   conserve su estructura (`_subidas/Expediente 12/anexos/a.pdf`).
3. **Cuota segura con varios procesos**: sustituir el candado en memoria (`_RECEIVING`, un fichero a la vez por usuario)
   por una **reserva en la BD**, para que la web pueda correr con `uvicorn --workers N` y enviar ficheros en paralelo.

### Fuera de alcance

- Subir **fuera** de `_subidas/` (directamente en el árbol de origen). Ver D1.
- Reanudar subidas cortadas (tus/chunks) y ficheros > 2 GB.

### Decisiones propuestas

- **D1 — Dónde puede ir la subcarpeta**: solo **dentro de `_subidas/`**. Recomendado: mantiene la regla de la 3.17
  (lo subido nunca pisa ni se mezcla con lo que ya hay; se ve de un vistazo qué entró por la web) y deja intacta la
  validación de `publish`. Alternativa descartada: cualquier subcarpeta del origen (más cómoda, pero mezcla documentos
  revisados con los de otras fuentes y abre más superficie de ruta).
- **D2 — Profundidad y nombres**: ruta relativa de hasta **5 niveles**, cada segmento con la misma limpieza que los
  nombres de fichero (`safe_name` sin extensión obligatoria: NFC, sin `/ \ : * ? " < > |`, sin `.`/`..`, sin nombres
  reservados de Windows, ≤ 100 bytes por segmento, ≤ 255 la ruta).
- **D3 — Carpetas arrastradas**: el navegador da la ruta relativa de cada fichero (`webkitGetAsEntry` /
  `webkitRelativePath`); se recrea bajo la subcarpeta elegida. Ficheros no admitidos de la carpeta se listan como
  rechazados (no se envían). Límite de ficheros por subida igual (50 por omisión).
- **D4 — Reserva de cuota**: la fila `Upload` se **confirma antes** de recibir, con estado `receiving` y
  `size_bytes = Content-Length` (obligatorio; sin él, 411). La cuota cuenta lo confirmado **más lo reservado**; al
  terminar se ajusta al tamaño real (o se borra la fila si falla). Las reservas huérfanas (proceso caído) caducan con
  la limpieza horaria de la cuarentena. Con SQLite, la comprobación + reserva se hace en una transacción
  `BEGIN IMMEDIATE` (un escritor a la vez), así que dos procesos no pueden reservar la misma cuota.
- **D5 — Paralelismo en el navegador**: 3 envíos simultáneos (ajustable en código), con progreso por fichero.

### Rutas afectadas

Backend
- `app/domain/uploads/files.py`: `safe_subpath()`.
- `app/domain/uploads/service.py`: `receive` con reserva (D4), `subpath`; `publish(root, folder, subpath, name…)`
  crea `_subidas/<subpath>` validando cada nivel (sin enlaces, dentro de la raíz); `expire_quarantine` limpia reservas
  `receiving` viejas; se elimina `_RECEIVING`.
- `app/db/models.py` + migración `3010`: columna `Upload.subpath` (texto, vacía por omisión), estado `receiving` en
  el check constraint.
- `app/api/v1/uploads.py`: parámetro `subpath`; exige `Content-Length` (411 si falta, 413 si pasa del límite antes de
  leer nada).
- `app/db/session.py`: helper de transacción inmediata para SQLite (si no existe ya).

Frontend
- `features/uploads/ProjectUploadsCard.tsx`: zona de soltar (HTML5 nativo, sin dependencia nueva; `@mantine/dropzone`
  no está instalado y no hace falta), campo «Subcarpeta», recorrido de carpetas, cola con 3 en paralelo y progreso.
- `features/uploads/useUploads.ts`: `subpath`; progreso.
- i18n es/en; tests.

Docs: `guides/subidas.md`, `despliegue.md` (nota sobre `--workers`), CHANGELOG.

### Componentes implicados

Cuarentena y publicación (3.17), worker `upload_check` (publica en la subruta), limpieza horaria, cuota.

### Datos faltantes / supuestos

- Supuesto: los navegadores de uso (Chrome/Edge/Firefox actuales) soportan `webkitGetAsEntry`; Safari parcial. Sin él,
  se aceptan solo ficheros sueltos.
- Supuesto: `fetch` con `ArrayBuffer` envía `Content-Length` (sí en todos). Un proxy que lo quite rompería la subida:
  se documenta.
- Falta: confirmar si de verdad se va a correr con `--workers`. Si no, D4 igualmente quita la restricción de «uno a
  la vez» y permite el paralelismo de D5.

### Riesgos

- Ruta: una subruta mal validada escaparía de `_subidas/` (traversal, enlaces simbólicos creados por terceros en el
  recurso compartido).
- Cuota: reservas que no se liberan bloquean al usuario hasta la limpieza.
- SQLite: `BEGIN IMMEDIATE` en una petición larga bloquearía escritores: la transacción debe cubrir **solo** la
  comprobación + reserva, nunca la recepción del cuerpo.
- UX: carpetas enormes (miles de ficheros) cuelgan el navegador al recorrerlas.

## AUDIT_PLAN

### Riesgos funcionales

- **Nombres repetidos en carpetas**: dos ficheros con el mismo nombre en subcarpetas distintas no chocan; en la misma
  se aplica « (2)» como hoy. Test.
- **Subcarpeta existente con otro contenido**: se reutiliza (no se renombra la carpeta), solo se desambiguan ficheros.
- **Carpeta con ficheros no admitidos**: se informan sin enviarse; el límite de 50 cuenta solo los enviados. Indicar
  en la UI cuántos se omitieron.
- **Cuota**: con 3 en paralelo, el tercero puede quedarse sin cuota aunque el primero falle después: aceptable (la
  reserva se libera al fallar y el usuario reintenta).
- **Escanear después**: un escaneo por subida, no por fichero ni por subcarpeta (como hoy).
- **Compatibilidad**: subidas 3.17 sin `subpath` siguen igual (columna vacía = `_subidas/`).

### Riesgos técnicos

- **Migración 3010**: cambiar un check constraint en SQLite obliga a `batch_alter_table` (recrea la tabla). Reversible;
  test de ida y vuelta.
- **Transacción inmediata**: verificar que SQLAlchemy no abre ya una transacción diferida antes (sesión de la
  petición). Hacer la reserva en una conexión/sesión propia y corta.
- **Reservas huérfanas**: `receiving` de más de 1 h → borradas (fila y fichero parcial). Test.
- **Content-Length mentido**: si el cuerpo pasa del declarado se corta (413) igual que hoy con el límite; si es menor,
  se ajusta el tamaño real.
- **Recorrido de carpetas**: `readEntries` devuelve lotes de 100; hay que llamar hasta vacío. Tope de 50 ficheros
  admitidos y de 1000 entradas recorridas, para no colgar el navegador.
- **Paralelismo y orden**: la revisión (`/check`) solo cuando terminan todos los envíos de la subida.

### Riesgos de seguridad

- **Traversal en `subpath`**: rechazar segmentos `.`/`..`, absolutos, `\`, unidad Windows, NUL, controles; normalizar
  NFC; validar con `resolve_within` y `is_relative_to(root)` **después** de crear cada nivel. Tests: `../x`, `a/../../x`,
  `C:x`, `a\\b`, `%2e%2e`, segmento de 300 bytes, 6 niveles.
- **Enlaces simbólicos en el recurso**: cada nivel creado o existente se comprueba con `is_symlink()` antes de entrar;
  si alguno lo es, `publish_failed`. Test con un enlace a fuera.
- **DoS de cuota**: reservar requiere Content-Length ≤ límite por fichero y ≤ cuota restante; un atacante con rol de
  editor no puede reservar más de su cuota. Tope de reservas abiertas por usuario (p. ej. 6) → 429.
- **Fail-closed intacto**: nada nuevo se publica sin pasar `check_one`; la subruta no cambia el flujo de cuarentena.
- **Auditoría**: `project.upload` añade `subpath`.
- **Fuga de información**: los mensajes de error no muestran rutas absolutas (solo códigos).

### Veredicto

**GO_CONDICIONAL**, condiciones:
1. Decidir D1 (recomendado: solo dentro de `_subidas/`) y confirmar D2–D5.
2. Tests de traversal y enlaces de la lista anterior, y de concurrencia de cuota con dos sesiones de BD.
3. Migración `3010` reversible.
4. `/security-review` sin hallazgos altos antes del PR.

---

## IMPLEMENT (2026-12-11)

D1–D5 confirmados por el usuario.

- Migración `3010`: `uploads.subpath` y estado `receiving` (ida y vuelta probada).
- `files.safe_subpath` (doctests); `publish` crea/reutiliza cada nivel con `_enter` (sin enlaces, dentro de la raíz).
- `receive`: `_reserve` en `begin_immediate` (nuevo en `db/session.py`) comprueba lote, reservas abiertas (≤ 6),
  cuota y confirma la fila `receiving` con el `Content-Length`; recepción fuera de la transacción; `_discard` libera.
  `expire_quarantine` borra reservas de más de 1 h. Fuera el candado `_RECEIVING`.
- API: `subpath`, `Content-Length` obligatorio (411), `extensions` en las opciones, `subpath` en `UploadOut`.
- Frontend: `collectFiles.ts` (recorrido de carpetas con tope de 1000 entradas, `runPool`), zona de soltar,
  subcarpeta, 3 en paralelo, omitidos por tipo/tamaño/número antes de enviar.
- Tests: concurrencia real con dos sesiones e hilos (solo una reserva), 411, liberación de reservas, estructura de
  subcarpetas, 7 subrutas inseguras, enlace simbólico (POSIX), recorrido de carpetas en el navegador, `runPool`.

## SECURITY_REVIEW

| Sev. | Hallazgo | Estado |
|---|---|---|
| 🟢 Bajo | Un editor puede declarar un `Content-Length` grande y enviar despacio: la reserva ocupa cuota del **proyecto** hasta que termina, se corta o pasa 1 h. Limitado por el máximo por fichero, 6 reservas abiertas por usuario y su propia cuota. | Aceptado; queda en la auditoría al terminar. |
| 🟢 Bajo | `_enter`: entre `is_symlink()` y `mkdir()` alguien con escritura en el recurso podría poner un enlace. | Aceptado: se revalida tras crear (`is_symlink`, `resolve().is_relative_to(root)`). |
| ℹ️ | `begin_immediate` confirma lo pendiente de la sesión antes de abrir la transacción. | Correcto en `receive` (no hay nada pendiente); documentado en la función. |

Sin hallazgos altos ni medios: condición del AUDIT_PLAN cumplida. Traversal, `\`, `..`, niveles y longitudes cubiertos por
`safe_subpath` y tests; fail-closed intacto (nada se publica sin `check_one`).
