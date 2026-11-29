# PLAN · Web con doc_organize 2.8.0 (`ai_scope="all_axes"`)

Sesión `2026-11-29-doc-organize-2.8.0` · skill `new-feature` (dependencia + funcionalidad) · rama de trabajo
`feat/doc-organize-2.8.0` desde `develop` (`2aa5bd0`). Versión objetivo: **web 3.3.0** (menor: una opción nueva, sin
migración ni endpoints nuevos).

Origen: tras desplegar la 3.2.0, la construcción de CALIDAD_VD con «Todos los documentos» dejó vacío el eje `accion`
(`rules: false`) en 212 documentos (TRACEABILITY de `2026-11-28-doc-organize-2.7.0`). doc_organize 2.8.0
(`v2.8.0`, `d8098d0`) añade `ai_scope="all_axes"`: lo de `"all"` y, en la misma llamada, los ejes que solo etiquetan
y estén vacíos, que solo se rellenan. `"all"` no cambia.

## Inputs

| Input | Valor |
|---|---|
| Objetivo | Subir doc_organize de 2.7.0 a 2.8.0 y ofrecer «Todos los documentos» **con** los ejes de etiqueta vacíos (`"all_axes"`) al construir y en «Comparar cambios»; reconstruir CALIDAD_VD con ella |
| Rutas | Ver «Rutas afectadas» |
| Contrato HTTP | Sin endpoints nuevos. `ContextBuildParams.ai_scope` y `ContextDryRunParams.ai_scope` aceptan `"all_axes"`. 422 con `"all_axes"` sin plantilla ni manifiesto (como `"all"`) |
| Pantallas | Construir (`BuildCard`), Comparar cambios (`CompareCard`), resultado de la ejecución |
| Permisos | Los de hoy (editor u owner); sin cambios |
| doc_organize | `ContextBuilder.build(ai_scope="all_axes")`, `dry_run_classify(ai_scope="all_axes")`, `AiStats.scope="all_axes"` |
| Restricciones | Sin dependencias nuevas salvo la subida (wheel por URL con hash, ADR-006: `4927c963…c092`). Sin migración. Cola `cpu` |

## Lo que trae la librería

- **`ai_scope="all_axes"`** (solo con manifiesto o plantilla): dominio y tipo como `"all"` (la IA sustituye a las
  reglas, `replaced` cuenta) y, en la misma llamada, los ejes que solo etiquetan y estén vacíos (también
  `rules: false`), que solo se rellenan. Las mismas llamadas que `"all"`.
- **Medido en F0** (100 documentos, plantilla con un eje `rules: false`): dominio 0,57 → 0,58 (no pasa la puerta de no
  inferioridad, IC [−0,04, 0,06]), tipo 0,78 → 0,83; **+36 % de tiempo**; 1 respuesta de 100 cortada por el tope de
  tokens (ese documento se queda con las reglas).
- Nada más cambia entre 2.7.0 y 2.8.0 (CHANGELOG de la librería).

## Interfaz: casilla, no opción nueva

**Recomendación**: en Construir, cuando el alcance es «Todos los documentos», una casilla **«También los ejes de
etiqueta vacíos»** (desmarcada por defecto) que manda `"all_axes"`. El selector sigue con tres opciones. Motivos: es
«Todos los documentos» con un añadido, no un cuarto alcance; un cuarto botón en el `SegmentedControl` (ya largo en
móvil) confunde con «También los ejes vacíos» (`missing_axes`). Desmarcada por defecto porque en F0 no pasó la puerta
y cuesta más; su ayuda dice cuándo marcarla (ejes sin reglas, como una acción de migración, que si no quedan vacíos).

En «Comparar cambios», la misma casilla bajo el selector cuando se elige «Todos los documentos».

## Rutas afectadas

### Backend

| Fichero | Cambio |
|---|---|
| `backend/pyproject.toml` (+ `uv.lock`) | doc_organize `2.7.0` → `2.8.0`, wheel con hash `4927c963…c092` (ADR-006) |
| `backend/app/domain/runs/operations.py:254`, `:271`, `:323` | `Literal` con `"all_axes"`; el validador exige plantilla o manifiesto también para él; docstring |
| `backend/app/jobs/operations/context.py:295-299` | `_log_ai`: texto de `"all_axes"` |
| `backend/app/integrations/doc_organize/context.py:144` y cabeceras | docstring de `ai_scope`; «firmas verificadas en v2.8.0» |
| `backend/tests/` | construir con `"all_axes"` (pide el eje `rules: false` y sustituye los organizadores), 422 sin plantilla, prueba en seco con `"all_axes"` |

### Contrato y frontend

| Fichero | Cambio |
|---|---|
| `openapi.json`, `frontend/src/api/schema.d.ts` | regenerados |
| `frontend/src/features/context/BuildCard.tsx` | casilla bajo el alcance «Todos los documentos»; manda `"all_axes"` si está marcada; el aviso de coste usa la estimación de `all_axes` |
| `frontend/src/features/context/useContext.ts` | `allScopeEstimate(context, { tagAxes })`: 20 s por documento con `"all"`, 27 s con `"all_axes"` (+36 % medido) |
| `frontend/src/features/context/CompareCard.tsx` | la misma casilla con «Todos los documentos» |
| `frontend/src/features/runs/RunResult.tsx` (textos) | `runs.result.values.ai.scope.all_axes` |
| `frontend/src/i18n/{es,en}/features.json` | casilla, su ayuda, el aviso del corte por tokens, `scope.all_axes` en el resultado y el log |

### Documentación

`docs/guides/ia.md` (la casilla, cuándo marcarla, lo medido), `CHANGELOG.md` (3.3.0), `.ai/product.md`,
`.ai/sessions/INDEX.md`, TRACEABILITY de la sesión.

## Riesgos

| Riesgo | Mitigación |
|---|---|
| Más tiempo (+36 %) | Estimación propia en el aviso; desmarcada por defecto |
| Respuesta cortada por el tope de tokens: ese documento se queda con las reglas | Ayuda de la casilla; el log ya cuenta los fallos de la IA. Se puede subir `max_tokens` de `classify` por tarea si se repite |
| Un `context.json` con `"all_axes"` solo se lee con 2.8.0 | La web ya lo tendrá; nota de rollback |
| El dominio, sin evidencia de que no empeora (puerta no pasada) | Opt-in y documentado con las cifras |

## AUDIT_PLAN

**Riesgos funcionales**
- `"all_axes"` con `catalog="discover"` o `"domains"`: la librería lanza `ValueError`; el validador lo rechaza antes
  con 422 y la interfaz solo ofrece la casilla con plantilla o manifiesto (igual que `"all"`). Test.
- Una ejecución guardada con `ai_scope="all"` sigue valiendo; la casilla no cambia lo que se guardó.
- Reconstruir CALIDAD_VD con `"all_axes"` vuelve a llamar por todos los documentos: la caché de `"all"` no sirve para
  los que tienen `accion` vacío (todos). ~1 h 45 min con el modelo local.

**Riesgos técnicos**
- LSP: los `Literal` solo se amplían. `results.py` guarda `scope` como `str`: sin cambios.
- Sin métodos nuevos en la capa anticorrupción: `ai_scope` ya pasa tal cual a la librería.

**Riesgos de seguridad**
- Sin endpoints ni permisos nuevos; sale lo mismo que con `"all"` (todo el corpus), ya avisado.
- Wheel por URL con hash: verificar contra las notas de la release v2.8.0 (C2).

**Simplificaciones posibles**
- **Cuarta opción en el selector** en vez de casilla: menos código, peor de leer (ver «Interfaz»). No.
- **Casilla marcada por defecto si la plantilla tiene ejes `rules: false`**: lo que casi siempre se quiere en ese
  caso, pero cambia el coste sin que el usuario lo elija. No; la ayuda lo sugiere.

**Veredicto: GO_CONDICIONAL**

- **C1**: no hay ejecuciones activas antes de reconstruir los contenedores.
- **C2**: el SHA-256 del wheel coincide con las notas de la release v2.8.0.
- **C3**: suites de backend y frontend en verde, OpenAPI y `schema.d.ts` regenerados en el mismo cambio,
  `zensical build --strict` sin avisos.
- **C4**: tras desplegar, reconstruir CALIDAD_VD con «Todos los documentos» + la casilla (perfil apartado como en la
  3.2.0) y comprobar: `accion` relleno en los documentos de la IA, dominio y tipo de la IA (`replaced` > 0), sin
  «No aplicada», y los fallos de la IA (cortes por tokens).
