# Cómo ejecutar el plan del chat documental (dos personas)

Estas instrucciones explican cómo llevar a cabo entre dos personas el
[prompt del chat documental](PROMPT_CHAT_DOCUMENTAL.md), con ayuda de un asistente de código (Claude Code o Copilot).

| Documento | Para qué |
|---|---|
| [PROMPT_CHAT_DOCUMENTAL.md](PROMPT_CHAT_DOCUMENTAL.md) | **Qué** se construye: requisitos, fases 11–15 (§18) y pruebas (§19). Es la instrucción que recibe el asistente |
| [AUDITORIA_CHAT_DOCUMENTAL.md](AUDITORIA_CHAT_DOCUMENTAL.md) | **Por qué**: hallazgos, fuentes y justificación de cada requisito |
| Este documento | **Cómo y quién**: reparto, flujo por fase, ramas, revisiones y cierre |

Si este documento y el prompt discrepan, manda el prompt. Si el prompt y las reglas del repositorio
(`.github/SHARED_INSTRUCTIONS.md`) discrepan, mandan las reglas del repositorio.

---

## 1. Antes de empezar (una vez, las dos personas)

1. **Leer** el §1 a §4 y el §18 del prompt, y el §1 de la auditoría (unos 30 minutos).
2. **Preparar el entorno** con la guía [desarrollo](../guides/desarrollo.md): `uv sync --frozen` en `backend/`,
   `npm ci` en `frontend/`, la aplicación con `docker compose up -d --build`, y un clon de doc_organize en
   `../doc_organize` para verificar firmas en modo solo lectura.
3. **Corpus de prueba.** Cada persona usa uno propio, fuera del repositorio. Al repositorio solo llegan documentos
   sintéticos generados por las pruebas y cifras agregadas (§2.5 del prompt).
4. **Modelos de IA** (desde la fase 13):
   - un modelo local o un modelo externo autorizado, dado de alta como administrador;
   - con Ollama, `num_ctx` de al menos 32 768, porque si no Ollama trunca el contexto sin avisar (§15 del prompt).
5. **Decisiones de negocio.** Nombrad a una persona **responsable de negocio** para las preguntas del §3.3 del prompt.
   Mientras no haya respuesta, el asistente aplica el valor conservador que indica esa tabla.
6. **Documentos con licencia o PDF antiguos.** Si el corpus de alguno tiene PDF mixtos convertidos con doc_organize
   anterior a 2.15.1, los reconvierte («Forzar reconversión» en [Escaneo](../guides/escaneo.md)) o los deja como caso
   de prueba de «cobertura desconocida» (§8.4.1 del prompt).

---

## 2. Reparto de papeles

En cada fase hay dos papeles, que se **alternan** de una fase a la siguiente:

| Papel | Hace |
|---|---|
| **Conductor** | Lanza `/phase`, dirige al asistente, revisa su trabajo, hace los commits en la rama de la fase, abre el PR y redacta el informe |
| **Revisor** | Aprueba o devuelve el PLAN tras AUDIT_PLAN, revisa el PR, prueba la fase de extremo a extremo en su entorno y con su corpus, y fusiona |

Reparto inicial propuesto (cambiadlo si conviene):

| Fase | Conductor | Revisor | Mientras tanto, la persona revisora puede… |
|---|---|---|---|
| 11 · Inspección y línea base | Persona A | Persona B | Preparar consultas etiquetadas para la línea base (§17) |
| 12 · Consulta sin IA | Persona B | Persona A | Llevar los huecos de la librería (§3 de este documento) |
| 13 · Consulta con IA | Persona A | Persona B | Preparar el conjunto de evaluación de la fase 13 y probar modelos |
| 14 · Reutilización y entrega | Persona B | Persona A | Redactar las guías de usuario y de administración |
| 15 · Ampliaciones justificadas | Se decide caso a caso | — | — |

**Una sola fase a la vez** en doc_organize_web. Lo que hay en paralelo es el segundo carril (§3) o la preparación de la
fase siguiente sin código. No se adelanta trabajo de fases posteriores (§1 del prompt).

---

## 3. Dos carriles: web y librería

El chat necesita cambios en doc_organize (§2.4 del prompt: formato de conversión versionado, fragmentos con identidad
y tipo, tablas legibles…). **Nunca se modifica doc_organize desde la web**: cada hueco se resuelve en su propio
repositorio.

| Carril | Repositorio | Flujo | Quién |
|---|---|---|---|
| Web | doc_organize_web | `/phase` por fase (§4) | El conductor de la fase |
| Librería | doc_organize | `/new-feature` o `/hotfix` por hueco, con su release; luego un PR en la web que sube la versión fijada en `backend/pyproject.toml` | La persona revisora de la fase en curso |

Reglas del carril de librería:

- El hueco se registra antes en `docs/plan/DOC_ORGANIZE_GAPS.md` de la web, con el **siguiente número libre**
  (hoy `G53`). Para no repetir números, el registro va en su propio PR pequeño y se fusiona antes de empezar.
- Mientras la versión no esté publicada, la web usa el rodeo que indica el §2.4, con su número de hueco.
- Prioridad para la fase 12: formato de conversión versionado e inventario de páginas, fragmentos con identidad y
  tipo, y tablas legibles.

---

## 4. Flujo de una fase

### 4.1 Arranque (conductor)

```bash
git switch develop && git pull
git switch -c feat/chat-fase-<N>
```

Crea `.ai/sessions/<AAAA-MM-DD>-chat-fase<N>/` copiando `.ai/sessions/TEMPLATE/`.

Lanza el asistente con este mensaje, adaptando lo que va entre `< >`:

```text
/phase

Fase: <N> (Chat documental; especificación en docs/plan/PROMPT_CHAT_DOCUMENTAL.md, §18)
Alcance: completa
Mejoras opcionales: no
Restricciones: lee y aplica docs/plan/PROMPT_CHAT_DOCUMENTAL.md completo (v1.5) como especificación de la fase;
justificación en docs/plan/AUDITORIA_CHAT_DOCUMENTAL.md. doc_organize <versión de backend/pyproject.toml>; huecos
nuevos con el siguiente número libre de DOC_ORGANIZE_GAPS.md. Sin GPU <o con GPU>. Autorizo commits en la rama
feat/chat-fase-<N>; push, PR, releases y despliegues los hago yo.
```

En la **fase 11**, el asistente da de alta las fases 11–15 en `docs/plan/ROADMAP.md` (sección «Chat documental»). A
partir de la fase 12, `/phase` ya las encuentra allí.

### 4.2 PLAN y AUDIT_PLAN (conductor y revisor)

El asistente se detiene tras AUDIT_PLAN con un veredicto `GO`, `GO_CONDICIONAL` o `NO_GO`.

1. El conductor comprueba que el PLAN cubre la fila de la fase en el §18 y las filas del §19 que le tocan.
2. El conductor envía al revisor el PLAN y el veredicto (el bloque de salida del asistente, o el `00_REQUEST.md` y el
   PLAN de la carpeta de sesión).
3. El revisor responde **aprobado**, **aprobado con cambios** (y cuáles) o **rechazado**. Sin esa respuesta no se pasa a
   IMPLEMENT.
4. Si hay preguntas de negocio (§3.3), el conductor las pasa a la persona responsable y el asistente sigue con el
   trabajo independiente.

### 4.3 IMPLEMENT y AUDIT_CODE (conductor)

- El asistente implementa, ejecuta las pruebas y audita su código. El conductor revisa los diffs a medida que llegan.
- Antes de dar la fase por implementada, el conductor ejecuta en su máquina los «Comandos de desarrollo» de
  `.github/SHARED_INSTRUCTIONS.md`: backend, frontend y `zensical build --strict`.
- Las pruebas que necesitan Docling, modelos de OCR o modelos de IA reales llevan `@pytest.mark.integration` y quedan
  fuera del CI. El conductor las ejecuta en local y anota el resultado en el `TRACEABILITY.md` de la sesión.
- Ficheros que no deben tocar las dos personas a la vez (por ejemplo, en un PR del carril de librería abierto en
  paralelo):
  - `openapi/openapi.json` y `frontend/src/api/schema.d.ts`, que se regeneran (`scripts/export_openapi.py` y
    `npm run gen:api`);
  - `backend/alembic/versions/`: una sola cabeza de migraciones, así que solo el PR de la fase añade migraciones;
  - `docs/plan/DOC_ORGANIZE_GAPS.md`, `docs/plan/ROADMAP.md` y `CHANGELOG.md`.

### 4.4 PR y revisión (conductor y revisor)

```bash
git push -u origin feat/chat-fase-<N>
gh pr create --base develop --title "feat(chat): fase <N> - <resumen>"
```

La base es siempre `develop`, nunca `main`. El revisor:

1. lee el diff y el informe de la fase (§20 del prompt: qué cambió, dónde, cómo se verificó y qué no se pudo comprobar);
2. prueba la fase de extremo a extremo en su entorno y con su corpus;
3. comprueba en el `TRACEABILITY.md` la matriz `requisito → implementación → prueba → resultado → limitación`;
4. fusiona con **squash** cuando el CI está en verde.

Cualquier fuga en las pruebas de autorización **bloquea** la fusión (§19 del prompt).

### 4.5 Release y cierre (conductor)

- Cada fase cerrada es una release MINOR, siguiendo [Publicar una versión](../guides/publicar_version.md). La hace
  solo el conductor de la fase, para no cruzar tags. Cada paso (fusión, tag, push del tag, notas con SHA-256) va en su
  propio comando.
- VERSION: el asistente puebla «Directrices para Futuras IAs» del `TRACEABILITY.md` de la sesión.
- La fase **no está cerrada** si quedan requisitos obligatorios sin implementar o fallos conocidos que impiden la
  aceptación. Lo pendiente se registra, no se da por hecho.

---

## 5. Puntos de control por fase

| Fase | Requisito para empezar | Se cierra cuando (resumen del §18) |
|---|---|---|
| 11 | Esta guía leída; responsable de negocio nombrado | ADR-019, fases en el ROADMAP, huecos registrados, línea base medida y §2.6 reproducido con el wheel de `uv.lock` |
| 12 | Fase 11 fusionada; huecos de formato publicados o con rodeo | Uso de extremo a extremo con la IA desconectada; puertas 1, 2 y 4; casos de artefactos del §19 |
| 13 | Fase 12 fusionada; un modelo clasificado; respuestas de negocio del §3.3 o sus valores conservadores | Las cuatro puertas; métricas frente a la línea base; pruebas de seguridad del §19 |
| 14 | Fase 13 fusionada | Primera versión obligatoria completa y verificable; guías publicadas |
| 15 | Medición que justifique cada ampliación | Mejora demostrada sin degradar permisos, privacidad ni presupuesto |

---

## 6. Comunicación entre las dos personas

- **Estado**: el PR de la fase en curso (borrador mientras se implementa) y la carpeta de sesión en `.ai/sessions/`.
- **Bloqueos**: el conductor los anota en el PR con el bloqueo exacto, qué está hecho y qué falta por validar.
- **Cambios al prompt**: si una fase muestra que un requisito es erróneo o imposible, se corrige el prompt en un PR
  propio, con una versión nueva (1.6…) y la nota «Cambios respecto a…». La justificación va en la auditoría. Nunca se
  cambia el prompt dentro del PR de una fase.
- **Privacidad**: ni en PR, ni en issues, ni en capturas aparecen documentos reales, rutas internas o nombres de
  servidores (repositorio público).
