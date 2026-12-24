# Mejoras propuestas (buenas prácticas)

Prioridad: **P1** entra en el plan base · **P2** recomendable en su fase · **P3** opcional.

## Arquitectura y librería

| P | Mejora | Por qué |
|---|---|---|
| P1 | Separar estado (SQLite) de salidas (ficheros), ADR-005 | SQLite+WAL en SMB/NFS corrompe la caché; hoy `cache.db` vive en la raíz del proyecto |
| P1 | Deduplicación en dos pasos (vista previa → confirmar), ADR-009 | Hoy «Deduplicar» en el escaneo mueve ficheros sin revisión y confunde la página de revisión |
| P1 | Runs persistentes con SSE en lugar de WebSockets ligados a la pestaña | Cerrar el navegador ya no cancela un escaneo de horas; historial y auditoría uniformes |
| P1 | Bloqueo por proyecto en BD | Sustituye el `set` en `app.state` protegido solo por el GIL (ADR-004 de doc_organize, roto con *free-threading*) |
| P1 | Fachada pública + SemVer + `py.typed` + wheel con hash | Permite fijar la librería como util_bbdd y detectar roturas en CI |
| P2 | `ScanOptions` en lugar de 12 parámetros posicionales | Evita errores de orden al llamar |
| P2 | Escaneo incremental por `size+mtime` antes del hash | En red, hashear todo cada vez es lo más caro |
| P2 | Cola GPU separada | Un escaneo con OCR GPU no bloquea los trabajos ligeros |
| P2 | ✅ Web 1.4.0 (doc_organize 1.3.0, G41). Excluir subcarpetas de las carpetas de trabajo al escanear: el usuario marca en el árbol de una carpeta guardada las subcarpetas que no se escanean (borradores, copias, `old/`…); se guardan con la carpeta y la vista previa las muestra como excluidas. **Por proyecto**, no por ubicación (decidido el 2026-11-07): una ubicación la comparten varios proyectos, y como `force` borra lo excluido de la caché y las salidas del proyecto, una exclusión en la ubicación borraría salidas de proyectos que no la pidieron. Además la deciden quienes trabajan en el proyecto, sin ser administradores (anotado el 2026-11-07) | Hoy solo se escanea una carpeta entera; para dejar fuera una subcarpeta hay que moverla o guardar por separado cada hermana. Requiere librería: `DocumentScanner.scan_folders` solo acepta un `exclude_dir` (lo usa `ScanCommand` para la salida del propio proyecto) y `ScanOptions` no tiene exclusiones, así que sería un hueco nuevo (G41, p. ej. `ScanOptions.exclude_paths`). Decidido (2026-11-07): lo ya convertido de una subcarpeta que se excluye después se conserva en un escaneo normal; en un escaneo con `force` cuenta como eliminado (se borran su salida y su entrada de caché), igual que un fichero que ya no está. Las exclusiones se pueden quitar en cualquier momento, también con un escaneo en marcha (el run usa la copia que tomó al encolarse): lo conservado vuelve como «sin cambios» y lo borrado por un `force` se reconvierte. Plan: `.ai/sessions/2026-11-07-exclusiones/PLAN.md` |
| P3 | ✅ Web 1.4.0 (doc_organize 1.3.0, G41). Patrones de ruido por ubicación: el administrador define en una ubicación de origen nombres que ningún proyecto escanea (`~$*`, `Thumbs.db`, `.git/`, `@eaDir`…) (anotado el 2026-11-07) | Complementa la exclusión por proyecto. Corregido el 2026-11-07: si el patrón se añade después de que esos ficheros se convirtieran (p. ej. las miniaturas `.jpg` de `@eaDir`), un `force` posterior los borra en cualquier proyecto de la ubicación; **decidido que se borren**, como con la exclusión por proyecto, y la vista previa del `force` de cada proyecto lo avisa. Reversible igual que la exclusión. También requiere librería (patrones en `ScanOptions`, mismo hueco G41). Plan: `.ai/sessions/2026-11-07-exclusiones/PLAN.md` |
| P3 | Búsqueda de texto completo (FTS5) sobre el Markdown convertido | Valor directo para el usuario; portable a PostgreSQL (`tsvector`) |

## Seguridad

| P | Mejora | Por qué |
|---|---|---|
| P1 | Resolvedor único de rutas con allowlist, enlaces resueltos, autorización antes de existencia | Superficie principal de la app: rutas del servidor |
| P1 | Visor Markdown saneado (DOMPurify) y vistas de documentos con `Content-Type` fijo, `nosniff` y `Content-Disposition` | Documentos convertidos son contenido no confiable (XSS) |
| P1 | Sitio de contexto aislado (ADR-010) | El sitio generado trae JS propio |
| P1 | Credenciales IA cifradas, nunca devueltas; rotación de claves Fernet | Hoy ya cifradas; se añade rotación y redacción en logs |
| P1 | Contenedor no root, solo lectura, sin capacidades, sin Internet para modelos (ADR-011) | Docling descarga modelos al vuelo si no se precargan |
| P2 | Límites de recursos por job (memoria, timeout por documento) | PDFs malformados o enormes pueden agotar el worker |
| P2 | ASVS L2 completo en F10 | Igual que util_bbdd_web |

## Calidad, operación y UX

| P | Mejora | Por qué |
|---|---|---|
| P1 | Contrato OpenAPI → cliente TS generado y comprobado en CI | Evita la deriva de tipos |
| P1 | Estados de carga/vacío/error/sin permiso en cada vista; WCAG 2.2 AA; i18n | Estándar de util_bbdd_web |
| P1 | `/api/health` con worker, ubicaciones y modelos | Diagnóstico inmediato de montajes caídos |
| P2 | Métricas: documentos/minuto, errores de conversión, cola por tipo | Dimensionar OCR/GPU |
| P2 | Backup de `config.db` y de las `cache.db` | La caché evita reconvertir horas de OCR |
| P2 | Importador opcional desde la web antigua (aunque se empiece limpio) | Si más adelante interesa recuperar usuarios/ajustes |
| P2 | ✅ Web 1.4.4. El error «La carpeta se solapa con otra ubicación» dice con qué ubicación choca y cómo: «está dentro de «Salida Calidad-1»» o «contiene a …». Si la que choca es de otro tenant, no da su nombre y solo dice que la carpeta ya está en otro tenant, igual que «Ya hay una ubicación con esa carpeta». Si choca con una ubicación de destino del mismo tenant, sugiere usarla como destino del proyecto con un nombre de carpeta de salidas (anotado el 2026-11-07) | `_validate_container_path` (`domain/locations/service.py`) compara con las ubicaciones de todos los tenants, pero «Ubicaciones» solo lista las del tenant actual. El mensaje no da ninguna pista, y que la carpeta esté vacía no influye. Caso real: registrar `salida_calidad/salida_calidad` como destino, dentro de «Salida Calidad-1» (`/mnt/documentation/salida_calidad`), se rechaza sin explicar por qué |
| P2 | ✅ Web 1.7 (#66). Menú lateral plegable en pantallas estrechas: botón en la cabecera (`aria-expanded`) por debajo de 768 px, y el menú se pliega al navegar | Hasta la 1.6 el menú ocupaba toda la pantalla en móvil y no se podía cerrar |
| P2 | ✅ Web 3.22.1. **Cabecera en pantallas estrechas.** A 390 px de ancho no caben el botón de menú, el título, el selector de tenant y el menú de usuario: el título queda oculto (se recorta hasta desaparecer) y el nombre de usuario y su distintivo de rol salen cortados («Adm», «ADMIN DE I…»). Propuesta: por debajo de `sm`, el título abreviado o solo el icono de la app; el selector de tenant compacto (un botón que abre la lista, o dentro del menú de usuario); y el menú de usuario con solo las iniciales, con el nombre y el rol dentro del desplegable. Toca `app/Layout.tsx`, `app/TenantSwitcher.tsx` y `features/auth/UserMenu.tsx`; revisar también entre `sm` y `md`, con capturas a 390 y 768 px | Visto al revisar el menú plegable (2026-11-17, `.ai/sessions/2026-11-17-menu-icons/PLAN.md`). En móvil no se sabe en qué aplicación se está ni con qué usuario, y el selector de tenant se queda sin sitio |
| P3 | ✅ Web 3.16. Re-escaneos programados | Proyectos con origen vivo. Los avisos al terminar llegaron en la Fase 10 (M2) |
| P2 | Que los avisos conocidos de la imagen bloqueen el CI | Hoy Grype solo informa: falta revisar la primera pasada ([dependencias](DEPENDENCIAS.md)). `npm audit` ya bloquea |
| P3 | Pasar la ficha de seguridad de ASVS 4.0.3 a la 5.0 | La 5.0 reordena y renumera los requisitos: hay que volver a contrastar la ficha entera, no solo cambiar los números ([ASVS_L2.md](../security/ASVS_L2.md)) |
| P3 | Segundo factor (TOTP) y comprobación de contraseñas filtradas | Riesgos aceptados de ASVS L2 en la 1.0 ([ASVS_L2.md](../security/ASVS_L2.md)) |
| P3 | Sugerir el umbral semántico de un proyecto a partir de sus decisiones (`suggest_semantic_threshold`, doc_organize 4.2.0) | El 0,75 no vale igual para todos los modelos de embeddings. Pide embeddings: iría en un worker, enseñando cuántos ejemplos usa y sin aplicarlo solo. Falta comprobar con una referencia real que mejora el 0,75 |
| P3 | Aceptar una propuesta del revisor una sola vez | Dos personas que aceptan a la vez la misma propuesta pueden dejar la decisión repetida en el historial; se aplica igual |
| P3 | Tokens de API personales | Integraciones sin sesión de navegador |
