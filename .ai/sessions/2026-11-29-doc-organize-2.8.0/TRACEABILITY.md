# TRACEABILITY

## Session metadata
- id: 2026-11-29-doc-organize-2.8.0
- fecha: 2026-11-29
- rama: `feat/doc-organize-2.8.0` (desde `develop`, `2aa5bd0`)
- skill: new_feature (dependencia) + version_closure
- fase: PLAN + AUDIT_PLAN (`GO_CONDICIONAL`, C1-C4) → IMPLEMENT → AUDIT_CODE → VERSION

## Prompt issued
Tras C4 de la 3.2.0 (`accion` vacío en CALIDAD_VD): «Si, empieza por recuperar accion» → cambio en la librería
(doc_organize 2.8.0, `ai_scope="all_axes"`) → «Si» (PLAN de la web) → «Si» (casilla e IMPLEMENT).

## Context supplied
- [PLAN.md](PLAN.md); CHANGELOG de doc_organize 2.8.0 y su sesión `2026-11-29-ia-todo-con-etiquetas` (medición C1).
- Código real de `operations.py`, `jobs/operations/context.py`, `BuildCard.tsx`, `CompareCard.tsx`, `useContext.ts`.

## AI output summary
- Dependencia 2.7.0 → 2.8.0 con hash verificado; `all_axes` en los `Literal` y el validador; texto del log.
- Casilla «También los ejes de etiqueta vacíos» con «Todos los documentos» en Construir y Comparar cambios (desmarcada);
  estimación de 27 s por documento; aviso del corte por tokens.
- Guía `docs/guides/ia.md`, CHANGELOG `[Unreleased]`, [AUDIT_CODE.md](AUDIT_CODE.md).

## Artefactos generados
| Artefacto | Ruta | Estado |
|---|---|---|
| PLAN + AUDIT_PLAN | [PLAN.md](PLAN.md) | hecho |
| Implementación | #157 · `c090a61` | fusionado |
| Release 3.3.0 | #158 · `ed4e9e8` · tag `v3.3.0` | publicada y desplegada |
| Estimación de `all_axes` (40 s por documento) | rama `fix/estimacion-all-axes` | PR a `develop` |
| AUDIT_CODE | [AUDIT_CODE.md](AUDIT_CODE.md) | sin bloqueantes |

## Directrices para Futuras IAs
- **[contexto IA]**: `all_axes` no es un cuarto alcance en la interfaz: es «Todos los documentos» + la casilla
  (`sentScope` en `BuildCard.tsx`, lo mismo en `CompareCard.tsx`). Un alcance nuevo de la librería que sea variante de
  otro, mejor como opción del existente.
- **[frontend tests]**: el `Select` de Mantine comparte la etiqueta entre el `input` y su `listbox`; para abrirlo,
  filtra `getAllByLabelText(...)` por `tagName === 'INPUT'` y elige la opción dentro de su `aria-controls`.

## Despliegue y C4 (2026-11-29)

- **C1**: 0 ejecuciones activas antes de reconstruir; copia de seguridad previa; `DOW_TAG=3.3.0`. `web`, `worker` y
  `worker-gpu` en 3.3.0; `/api/health` con doc_organize 2.8.0; Alembic en `3002`.
- **C2**: SHA-256 del wheel igual que en las notas de `v2.8.0`. **C3**: CI en verde en #157 y #158.
- **C4**: CALIDAD_VD reconstruido con «Todos los documentos» + la casilla (los parámetros de la construcción de la 3.2.0
  con `ai_scope="all_axes"`; perfil apartado), cola `cpu`, 1 h 31 min (3.2.0 con `all`: 1 h 17 min).

| | 3.2.0 (`all`) | 3.3.0 (`all_axes`) |
|---|---|---|
| Llamadas al modelo | 212 | 135 (+77 de la caché de IA) |
| Clasificados por la IA | 212 | 211 |
| Fallos de la IA | 0 | 1 (se queda con las reglas) |
| `replaced` | 281 | 271 |
| Tokens de entrada / salida | 685 k / 37 k | 477 k / 35 k |

- `accion` relleno en 212 de 213 documentos (211 por la IA, 1 decisión humana); en la 3.2.0, vacío salvo la decisión
  humana. Reparto: `migrar` 181, `archivar` 16, `actualizar` 9, `fusionar` 5.
- Dominio: 206 IA, 4 reglas, 3 humanos. Tipo: 211 IA, 1 reglas, 1 humano. `proceso` y `normas` conservan lo de las
  reglas (186 y 169); la IA solo rellenó los vacíos (23 y 41).
- «No aplicada»: 0 (ningún `ai_domain` distinto del dominio aplicado). Sin clasificar: 0.
- **Tiempo por llamada**: unos 40 s frente a unos 22 s con `all` (respuestas un 49 % más largas por llamada). La
  estimación de 27 s (36 % de F0) se quedaba corta: pasa a 40 s en `fix/estimacion-all-axes`. La caché de la IA (77
  documentos) compensó el total; no se ha comprobado de dónde salen esos aciertos (probablemente documentos con el
  mismo contenido).

## Veredicto final
Veredicto: CERRADA (web 3.3.0 publicada y desplegada; C1-C4 cumplidas)
Pendientes:
- **Rollback a la 3.2**: los contextos construidos con `all_axes` necesitan doc_organize 2.8.0; reconstruirlos.
- Sin explicar: `replaced` 281 frente a los 283 cambios de la proyección en el C4 de la 3.2.0.
- Perfil del proyecto de CALIDAD_VD: sigue apartado (`profile.md.f0`, slugs de la plantilla F0, no del manifiesto SGI).
