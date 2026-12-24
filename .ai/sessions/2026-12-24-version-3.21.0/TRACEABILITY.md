# TRACEABILITY

## Session metadata
- id: 2026-12-24-version-3.21.0
- fecha: 2026-12-24
- rama: local, encima de la 3.20.0, sin publicar
- skill: new-feature + version_closure
- fase: IMPLEMENT + AUDIT_CODE + VERSION

## Prompt issued
Web 3.21.0 (ejecuciones y worker): turno entre proyectos en la cola, copia de seguridad periódica, tiempo de conversión
por documento y contexto cancelable e incremental con doc_organize 4.1.0. Sin push, PR ni etiquetas.

## Context supplied
- SHARED, ADR-002, ADR-012, el código de la 3.20.0 y doc_organize 4.1.0 (solo lectura).

## AI output summary
- Reclamo por turnos en una sola sentencia SQL, igual en SQLite y PostgreSQL.
- Copia periódica en `/data/backups/auto` (hilo del worker) y su estado en `GET /admin/backup` y en Ajustes. Mostrar el
  estado lo pidió la persona usuaria (2026-12-24).
- `tiempos_por_documento.csv` en cada escaneo que convierte algo.
- La copia del contexto es incremental y se cancela entre documentos. La copia incremental la aprobó la persona usuaria
  (2026-12-23). G86 cerrado; G87 y G88 abiertos.
- Valores elegidos sin medidas ni decisión de la persona usuaria: 7 copias conservadas y 512 MB libres de margen.

## Pendiente
- `scan_document_timeout_seconds` sigue en 0: falta un escaneo real con documentos representativos.
- G88: en una carpeta de Windows montada en Docker Desktop, la copia incremental no ahorra nada, porque redondea las
  fechas a segundos. En disco de Linux conserva todo.
- PENDIENTE DE VERIFICAR: la copia incremental en SMB y NFS.

## Directrices para Futuras IAs
- **[Contexto]**: `ContextBuilder.build` guarda `context.json` y el historial como último paso. Todo lo que tenga que
  ocurrir antes de publicar va en `save_context` del registro que se le pasa (`context/build.py`), no después de `build`.
- **[Contexto]**: `cancel_token` en `Reorganizer.reorganize`, solo con `incremental=True`: en la copia completa, cancelar
  deja la carpeta a medias.
- **[Cola]**: `+project_id` en el reclamo evita que SQLite elija el índice por proyecto, más lento aquí. PostgreSQL exige
  agrupar por la misma expresión que se selecciona.
- **[Worker]**: `os.umask` es de todo el proceso; un hilo que lo cambie afecta a los jobs que se lancen mientras tanto.
- **[Copias]**: `sqlite3.connect` crea el fichero si falta; para copiar se abre con `mode=rw`.
