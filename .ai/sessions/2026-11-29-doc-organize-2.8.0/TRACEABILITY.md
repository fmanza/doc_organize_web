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
| Release 3.3.0 | rama `release/3.3.0` | PR a `develop` |
| AUDIT_CODE | [AUDIT_CODE.md](AUDIT_CODE.md) | sin bloqueantes |

## Directrices para Futuras IAs
- **[contexto IA]**: `all_axes` no es un cuarto alcance en la interfaz: es «Todos los documentos» + la casilla
  (`sentScope` en `BuildCard.tsx`, lo mismo en `CompareCard.tsx`). Un alcance nuevo de la librería que sea variante de
  otro, mejor como opción del existente.
- **[frontend tests]**: el `Select` de Mantine comparte la etiqueta entre el `input` y su `listbox`; para abrirlo,
  filtra `getAllByLabelText(...)` por `tagName === 'INPUT'` y elige la opción dentro de su `aria-controls`.

## Veredicto final
Veredicto: pendiente de VERSION (web 3.3.0) y despliegue
Pendientes:
- **C1** y **C4** al desplegar (C4: reconstruir CALIDAD_VD con la casilla, perfil apartado; comprobar `accion`,
  `replaced`, «No aplicada» y los fallos de la IA).
- **Rollback a la 3.2**: los contextos construidos con `all_axes` necesitan doc_organize 2.8.0; reconstruirlos.
