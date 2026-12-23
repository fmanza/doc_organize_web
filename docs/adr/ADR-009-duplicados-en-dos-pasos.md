# ADR-009 — Duplicados en dos pasos

- **Estado**: Aceptado (Fase 6, web 0.7.0; qué se conserva según el motivo, web 3.19.0; canónico de doc_organize 4.0.0, web 3.19.1)
- **Fecha**: 2026-11-02; escrito y ampliado el 2026-12-23

## Contexto

La web integrada de doc_organize deduplicaba dentro del escaneo: movía ficheros del origen sin que nadie los revisara.
En una aplicación con varios usuarios y carpetas de red compartidas, un error ahí afecta a quien usa el origen por otros
medios. Además, muchos orígenes son de solo lectura.

## Decisión

1. **Buscar y aplicar son ejecuciones distintas.** `dedup_preview` agrupa y guarda los grupos sin tocar ningún fichero.
   `dedup_apply` solo acepta grupos de una búsqueda vigente, con el documento que se conserva en cada uno.
2. **Aplicar pide una vista previa y el nombre del proyecto** (regla 7), y vuelve a calcular el hash de cada documento
   antes de moverlo: un grupo que cambió se salta.
3. **Tres modos**: `copy` (el origen no cambia), `report_only` (solo el informe) y `move` (saca del origen; solo
   propietarios y con la ubicación `rw`).
4. **Cada fichero movido o copiado queda en la auditoría.**
5. **Lo que se conserva por defecto depende del motivo** (3.19.0) y es el documento canónico de doc_organize (3.19.1):

    | Motivo | Se conserva |
    |---|---|
    | Conflicto de versión | La versión de número más alto; si alguna no lleva número, decide la fecha de modificación |
    | Exacto, nombre parecido, mismo contenido o contenido parecido | El más antiguo |

    Entre copias iguales, el más antiguo suele ser el original. Entre versiones distintas, conservar la más antigua
    descartaría el trabajo posterior. La política la aplica el cliente, no el servidor: `dedup_apply` recibe siempre el
    documento elegido.
6. **Una búsqueda solo se aplica con las reglas con las que se hizo** (3.19.1). Su resultado guarda `dedup_rules`, y
   `dedup_apply` responde `409 dedup_rules_changed` si no son las actuales. Con doc_organize 3.x el canónico de unas
   versiones era la más antigua y se agrupaban entre carpetas: aplicar una búsqueda de entonces con «Recomendado»
   apartaría la versión nueva. Una aplicación ya confirmada y en cola sí se ejecuta: lleva escrito qué se conserva.

## Consecuencias

- **Positivas**: nada se mueve sin revisión; se puede usar con orígenes de solo lectura; cada persona puede cambiar la
  política o elegir a mano en cada grupo.
- **Negativas**: la fecha de modificación puede engañar (una copia restaurada parece nueva), aunque desde la 3.19.1 solo
  decide si alguna versión no lleva número. Los grupos se marcan para
  aplicar según el motivo, y los parecidos nunca vienen marcados.
- **Al cambiar de versión de doc_organize**: si cambia cómo agrupa o qué documento marca, hay que subir `DEDUP_RULES`.

## Alternativas descartadas

- **Deduplicar al escanear**, como la web integrada: mueve sin revisión.
- **Una sola política para todos los motivos** (hasta la 3.18): o descarta la última versión, o descarta el original.
- **Elegir la versión por fecha en el cliente** (3.19.0): conserva `manual_v9` si se tocó después que `manual_v10`.
- **Aplicar solo los exactos de una búsqueda anterior**: una búsqueda dura una hora como mucho, y repetirla es rápido.
