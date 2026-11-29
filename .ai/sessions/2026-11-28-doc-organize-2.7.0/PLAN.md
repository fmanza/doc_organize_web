# PLAN · Web con doc_organize 2.7.0 (`ai_scope="all"`)

Sesión `2026-11-28-doc-organize-2.7.0` · skill `new-feature` (dependencia + funcionalidad) · rama de trabajo
`feat/doc-organize-2.7.0` desde `develop` (`c55861e`). Versión objetivo: **web 3.2.0** (menor: una opción nueva, campos
nuevos con valor por defecto y una migración aditiva).

Origen: [00_REQUEST.md](00_REQUEST.md). Firmas verificadas en doc_organize `v2.7.0` (`817ea9e`).

## Inputs

| Input | Valor |
|---|---|
| Objetivo | Subir doc_organize de 2.5.0 a 2.7.0 y ofrecer «la IA sobre todos los documentos» (`ai_scope="all"`) al construir y en «Comparar cambios», mostrando lo que sustituyó la IA y lo que habían propuesto las reglas por eje |
| Rutas | Ver «Rutas afectadas» |
| Contrato HTTP | Sin endpoints nuevos. `ContextBuildParams.ai_scope` y `ContextDryRunParams.ai_scope` aceptan `"all"`; `AiPhaseResult.replaced`; `ContextDocumentOut.rules_material_type` y `rules_material_type_confidence`. Error 422 con `"all"` sin plantilla ni manifiesto |
| Pantallas | Construir (`BuildCard`), Comparar cambios (`CompareCard`), resultado de la ejecución, detalle del documento, lista de dominios |
| Permisos | Los de hoy: construir y comparar exigen editor u owner del proyecto; sin cambios |
| doc_organize | `ContextBuilder.build(ai_scope="all")`, `dry_run_classify(ai_scope="all")`, `Context.ai_stats.classification.replaced`, `DomainDocument.rules_material_type[_confidence]`, `AxisEvaluation.majority_value/majority_accuracy` |
| Restricciones | Sin dependencias nuevas salvo la subida de doc_organize (wheel con hash, ADR-006). Una migración aditiva (`3002`). Cola `cpu`; sin cambios en ubicaciones |

## Lo que trae la librería y cómo se adopta

### 2.7.0

1. **`ai_scope="all"`** (solo con plantilla o manifiesto; sin ellos, `ValueError` en la librería). La IA clasifica
   dominio y tipo de material de todos los documentos y sustituye lo de las reglas; lo decidido por personas no se
   pregunta; los ejes que solo etiquetan (`rules: false`) **no** se piden (distinto de `missing_axes`).
2. **`AiPhaseStats.replaced`**: ejes en que la IA puso un valor distinto del de las reglas.
3. **`DomainDocument.rules_material_type`** y **`rules_material_type_confidence`**.
4. Con `"all"` la cola de revisión no añade `rules_ai_disagreement` (sería casi todo el corpus).
5. **Puerta de `compare_classifications`**: la web **no** la usa («Comparar cambios» muestra dos `EvaluationReport`), así
   que no hay nada que adoptar ahí. Lo que sí llega es `AxisEvaluation.majority_value` / `majority_accuracy`, que hoy
   pasan sin tipar (`extra="allow"`).

### 2.6.0

6. El dominio `sin-clasificar` nace en `DomainStatus.DRAFT` («borrador»). En `ContextDomains.tsx:112` sale como insignia
   gris «Borrador» (`statuses.borrador` ya existe). Para ese dominio el texto bueno es «Por debajo del umbral» (W1):
   detectarlo con su slug y no con el estado.
7. `review_queue` añade `unclassified` en el eje de subcarpeta cuando el de carpeta tiene valor: revisar que
   `ReviewPage` lo pinte (motivo ya conocido, eje nuevo).
8. `evaluate_classification` da F1 por valor, matriz de confusión y exactitud por tramo de confianza: llegan al JSON del
   informe sin tipar. **Fuera de alcance** mostrarlos (sesión propia si se quiere).

## Rutas afectadas

### Backend

| Fichero | Cambio |
|---|---|
| `backend/pyproject.toml` (+ `uv.lock`) | doc_organize `2.5.0` → `2.7.0` en las tres líneas y la URL del wheel, con hash (ADR-006) |
| `backend/app/domain/runs/operations.py:251` | `ContextBuildParams.ai_scope: Literal["unclassified", "missing_axes", "all"]`; el validador (`:263`) exige plantilla o manifiesto también para `"all"`; docstring |
| `backend/app/domain/runs/operations.py:318` | `ContextDryRunParams.ai_scope` acepta `"all"` (su catálogo ya es siempre plantilla o manifiesto) |
| `backend/app/integrations/doc_organize/ai.py:272` | `classification_stats` añade `replaced` |
| `backend/app/integrations/doc_organize/context.py` | `ContextDoc` (`:207`) y la proyección (`:821`, `:885`) con `rules_material_type[_confidence]`; docstring de `ai_scope` (`:144`) |
| `backend/app/integrations/doc_organize/evaluation.py:260` | el resultado de la prueba en seco añade `replaced` en `ai` |
| `backend/app/jobs/operations/context.py:290` | `_log_ai`: con `"all"`, «IA: N de M documentos enviados (todos); X ejes sustituidos» |
| `backend/app/jobs/operations/context.py:81` | proyección de `rules_material_type` (recortado a 128) |
| `backend/app/db/models.py:694` + migración `3002` (nuevo) | columnas `rules_material_type String(128)` y `rules_material_type_confidence Float`, nulas |
| `backend/app/api/v1/schemas/context.py:317` | `ContextDocumentOut.rules_material_type[_confidence]` |
| `backend/app/domain/runs/results.py:250` y `:341` | `replaced: int \| None` en `AiPhaseResult` y `DryRunAiResult`; `majority_value` / `majority_accuracy` en `AxisEvaluation` |
| `backend/app/integrations/doc_organize/*.py` (cabeceras) | «firmas verificadas en `v2.7.0`» |

### Contrato y frontend

| Fichero | Cambio |
|---|---|
| `openapi.json` exportado y `frontend/src/api/schema.d.ts` | regenerados en el mismo cambio |
| `frontend/src/features/context/BuildCard.tsx:158` | tercera opción `all` («Todos los documentos») solo con plantilla o manifiesto (como `missing_axes`); con ella, aviso de coste (una llamada por documento, tiempo estimado con los documentos del proyecto) y de privacidad (con un modelo externo, todo el corpus sale del equipo) y de tope (`ai_max_documents_per_run`, 500 por defecto: por encima, contexto mixto) |
| `frontend/src/features/context/CompareCard.tsx:70` | opción `all` en el selector; su ayuda |
| Resultado de la ejecución (tarjeta de IA) | «Ejes sustituidos por la IA: N» cuando `replaced` > 0 |
| Detalle del documento | «Propuesta de las reglas» por eje: dominio (ya está) y tipo de material (nuevo) cuando difiere del valor final |
| `CompareCard` (informe) | «Siempre «X»: 0,35» junto a la exactitud de cada eje (`majority_*`), para leer si la candidata supera la línea base |
| `frontend/src/i18n/{es,en}/features.json` | `scopes.all`, `scopeHelp.all` (dice que los ejes que solo etiquetan no se piden y que sustituye lo de las reglas), avisos, `replaced`, propuesta de tipo, mayoría, `statuses.borrador` |

### Documentación

`CHANGELOG.md` (3.2.0), `docs/` (guía de construir: cuándo usar «Todos los documentos» y lo medido en la librería),
`.ai/product.md` (versión de doc_organize), `.ai/sessions/INDEX.md`, `TRACEABILITY.md` de la sesión.

## Modelo de datos

Migración `3002` (aditiva): dos columnas nulas en la proyección de documentos. Un contexto anterior las deja nulas hasta
reconstruir; un `context.json` hecho con `"all"` necesita doc_organize 2.7.0 para leerse (la web ya lo tendrá).
Rollback: `downgrade` borra las dos columnas.

## Riesgos

| Riesgo | Mitigación |
|---|---|
| Coste y tiempo: ~20 s por documento con el modelo local (1 000 documentos ≈ 5,5 h en la cola `cpu`) | No es el valor por defecto; aviso con estimación antes de lanzar; la caché evita repetir al reconstruir sin cambios |
| Privacidad: con un modelo externo sale todo el corpus | Aviso explícito en la opción; `redact_credentials` del proyecto se sigue aplicando |
| Contexto mixto si el tope corta | Aviso cuando los documentos superan el tope; el log de la ejecución dice que paró por presupuesto (`AI_STOPPED["budget"]`, ya existe) |
| La migración choca con otra rama | Ninguna rama abierta; numeración `3002` tras `3001` |
| `sin-clasificar` en borrador cambia una insignia que alguien busca por «confirmado» | Solo cambia el color y el texto; test de `ContextDomains` |
| Regla de alcance de la web distinta de la librería (con `missing_axes` se piden los `rules: false`; con `all`, no) | Ayuda de la opción y test del texto |

## AUDIT_PLAN

**Riesgos funcionales**
- `ai_scope="all"` con `catalog="discover"` o `"domains"`: la librería lanza `ValueError`; la web debe rechazarlo antes
  con 422 (validador) y la interfaz no ofrecer la opción. Test del validador.
- Con `"all"` la cola de revisión pierde `rules_ai_disagreement`: un usuario que revisaba discrepancias ya no las verá.
  Es lo esperado (2.7.0); la ayuda lo dice.
- Prueba en seco con `"all"` sobre una referencia de 150 documentos: ~50 min; el tope `max_documents` (por defecto 50)
  corta antes. Avisar en `CompareCard` de que con `"all"` el tope es el número de documentos enviados.

**Riesgos técnicos**
- La subida salta una versión (2.5.0 → 2.7.0): leer el CHANGELOG de 2.6.0 y 2.7.0 entero; los tests de la capa
  anticorrupción tienen que pasar sin tocarlos salvo lo de arriba.
- `results.py` declara campos «verificados en 2.5.0»: añadir los nuevos sin quitar `extra="allow"`.
- LSP: los `Literal` se amplían (aceptan más), no se estrechan: ninguna ejecución guardada deja de validarse.
- Tamaño de interfaces: ningún método nuevo en la capa anticorrupción.

**Riesgos de seguridad**
- Sin endpoints nuevos ni permisos nuevos. El único riesgo nuevo es de datos (todo el corpus al modelo): aviso, sin
  bloqueo, porque la conexión de IA ya la configura un administrador.
- El wheel nuevo llega por URL con hash (ADR-006): verificar el SHA-256 contra las notas de la release v2.7.0.

**Simplificaciones posibles**
- **Dejar `rules_material_type` fuera** (sin migración): se perdería ver qué proponían las reglas en el tipo cuando la
  IA lo sustituye. Recomendación: **incluirlo**; es lo que permite revisar a mano lo que cambió `"all"` y la migración
  es trivial.
- La mayoría en `CompareCard` es opcional; se incluye porque sin ella una exactitud de 0,55 en tipo parece buena
  cuando es asignar siempre el valor más frecuente.

**Veredicto: GO_CONDICIONAL**

- **C1**: comprobar que no hay ejecuciones activas antes de reconstruir los contenedores.
- **C2**: el SHA-256 del wheel coincide con el de las notas de la release v2.7.0.
- **C3**: la suite del backend y la del frontend en verde (`SHARED_INSTRUCTIONS.md`, «Comandos de desarrollo»), con
  OpenAPI y `schema.d.ts` regenerados en el mismo commit.
- **C4**: tras desplegar, una construcción real con «Todos los documentos» en el proyecto de CALIDAD_VD (que ya tiene
  `.doc_organize/profile.md` con las reglas de desempate medidas en la librería) y comprobar en su ejecución
  `replaced`, la cola y la propuesta de las reglas por eje.
