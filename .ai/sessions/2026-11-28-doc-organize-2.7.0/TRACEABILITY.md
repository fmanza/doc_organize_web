# TRACEABILITY

## Session metadata
- id: 2026-11-28-doc-organize-2.7.0
- fecha: 2026-11-28 / 2026-11-29
- rama: `feat/doc-organize-2.7.0` (desde `develop`, `c55861e`) y, después, `release/3.2.0`
- skill: new_feature (dependencia) + version_closure
- fase: PLAN + AUDIT_PLAN (`GO_CONDICIONAL`, C1-C4) → IMPLEMENT → AUDIT_CODE (B1 corregido) → VERSION

## Prompt issued
Tras publicar doc_organize 2.7.0 (`ai_scope="all"`) y el `compare` del benchmark: «Opción 2 primero y luego opción 1»
(adoptar la 2.7.0 en la web, PLAN primero) → «Si» (IMPLEMENT con migración) → «Si» (AUDIT_CODE) → «Si» (VERSION y PR).

## Context supplied
- [00_REQUEST.md](00_REQUEST.md), CHANGELOG de doc_organize 2.6.0 y 2.7.0, firmas en `v2.7.0` (`817ea9e`).
- `.github/SHARED_INSTRUCTIONS.md`, skill `new-feature`, código real de la capa anticorrupción, `operations.py`,
  `results.py`, `jobs/operations/context.py`, `BuildCard.tsx`, `CompareCard.tsx`, `ContextDomains.tsx`.

## AI output summary
- [PLAN.md](PLAN.md): adopción por versión de la librería; simplificación descartada (dejar fuera `rules_material_type`).
- IMPLEMENT (`be2ce07`): `ai_scope="all"` en construir y prueba en seco con validador (422 sin plantilla ni
  manifiesto); `replaced`; `rules_material_type[_confidence]` con migración `3002`; `majority_*`; `_log_ai`; avisos de
  coste, privacidad y tope en Construir; columna de mayoría en Comparar; `sin-clasificar` «Por debajo del umbral»;
  OpenAPI y `schema.d.ts` regenerados; guía `docs/guides/ia.md`.
- [AUDIT_CODE.md](AUDIT_CODE.md): B1 (la estimación no contaba los sin clasificar), corregido en `6014051`.
- VERSION: CHANGELOG `[Unreleased]`, `.ai/product.md` (estaba en 2.7.0; ahora 3.2.0), esta traza; la release 3.2.0
  sincroniza versiones en su propio PR.

## Artefactos generados
| Artefacto | Ruta | Estado |
|---|---|---|
| PLAN + AUDIT_PLAN | [PLAN.md](PLAN.md) · `644c5b0` | hecho |
| Implementación | `be2ce07`, `6014051` | en #153 |
| AUDIT_CODE | [AUDIT_CODE.md](AUDIT_CODE.md) | sin bloqueantes |
| Funcionalidad | #153 · `56d2abc` | fusionado |
| Release 3.2.0 | #154 · tag `v3.2.0` | publicada y desplegada |

## Directrices para Futuras IAs
- **[contexto IA]**: `ai_scope` es un `Literal` que solo se amplía; al añadir un valor, el validador de
  `ContextBuildParams` decide si exige plantilla o manifiesto (la librería lanza `ValueError` si no).
- **[contexto IA]**: con `"all"` los ejes que solo etiquetan (`rules: false`) no se piden y la cola no añade
  `rules_ai_disagreement`; con `missing_axes`, sí se piden. La ayuda de la opción lo dice: mantenla al día.
- **[frontend estimación]**: `documents_count` del contexto solo cuenta documentos con dominio; para todo el corpus
  suma `unclassified_count` (`allScopeEstimate` en `useContext.ts`).
- **[resultados]**: un campo nuevo de un informe de doc_organize se declara en `results.py` con valor por defecto `None`
  y se añade a `EVALUATION_SERVED` en `tests/api/test_run_results_history.py`.

## Despliegue (2026-11-29)

- **C1**: 0 ejecuciones activas antes de reconstruir (comprobado dos veces); copia previa con `app.cli backup`.
- Imágenes 3.2.0 (`web`, `worker`, `worker-gpu`); `/api/health` 200 con doc_organize 2.7.0; Alembic en `3002` y las dos
  columnas nuevas creadas.
- **C4**: construcción real con «Todos los documentos» en CALIDAD_VD (manifiesto SGI de 3 niveles, 213 documentos,
  modelo local), 1 h 17 min, sin fallos:
  - IA: 212 de 213 enviados (el otro, decidido por personas), 212 clasificados; `replaced` 281, con su línea en el log.
  - Propuesta de las reglas para el tipo en 195 documentos; la IA cambió el tipo en 168.
  - «No aplicada»: ningún documento (en los 209 con `ai_domain`, coincide con el dominio final). Los que tienen el
    dominio decidido por una persona no lo preguntan a la IA (`ai_domain` nulo), como se espera.
  - Cola: 37 entradas (35 `unverified_evidence`, 1 `unclassified`, 1 `unconfirmed_version`), sin
    `rules_ai_disagreement`.
  - `proceso` y `normas` siguen por reglas; `accion` (`rules: false`) queda vacío salvo la decisión humana: la
    construcción anterior con `missing_axes` lo tenía en todos.
- El perfil `.doc_organize/profile.md` del proyecto (reglas medidas en la librería con la Taxonomía Multi-Dimensional)
  usa slugs que el manifiesto SGI no tiene: se apartó como `profile.md.f0` antes de C4.

## Veredicto final
Veredicto: CLOSED (release v3.2.0 publicada y desplegada; C1-C4 cumplidas)
Pendientes:
- `replaced` (281) frente a 283 ejes que la proyección muestra cambiados con las reglas por encima del umbral: sin
  explicar; probablemente un matiz del recuento de la librería.
- Recuperar `accion` en CALIDAD_VD reconstruyendo con «Solo ejes que faltan» (comprobar que respeta lo que puso la IA).
- Perfil del proyecto: reescribir las reglas con los slugs del manifiesto SGI o dejarlo apartado.
- **Rollback a la 3.1**: `alembic downgrade` a `3001`; los contextos construidos con `"all"` necesitan doc_organize
  2.7.0 y hay que reconstruirlos.
