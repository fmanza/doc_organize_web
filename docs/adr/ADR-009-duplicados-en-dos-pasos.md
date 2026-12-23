# ADR-009 — Duplicados en dos pasos

- **Estado**: Aceptado (Fase 6, web 0.7.0; qué se conserva según el motivo, web 3.19.0)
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
5. **Lo que se conserva por defecto depende del motivo** (3.19.0):

    | Motivo | Se conserva |
    |---|---|
    | Conflicto de versión | El más reciente por fecha de modificación |
    | Exacto, nombre parecido, mismo contenido o contenido parecido | El más antiguo |

    Entre copias iguales, el más antiguo suele ser el original. Entre versiones distintas, conservar la más antigua
    descartaría el trabajo posterior. La política la aplica el cliente, no el servidor: `dedup_apply` recibe siempre el
    documento elegido.

## Consecuencias

- **Positivas**: nada se mueve sin revisión; se puede usar con orígenes de solo lectura; cada persona puede cambiar la
  política o elegir a mano en cada grupo.
- **Negativas**: la fecha de modificación puede engañar (una copia restaurada parece nueva). Los grupos se marcan para
  aplicar según el motivo, y los parecidos nunca vienen marcados.
- **Pendiente**: en doc_organize 3.x el documento canónico de unas versiones es el más antiguo, así que la web no lo usa
  para la política. Cuando una versión posterior dé como canónica la más nueva, se usará ese dato en lugar de la fecha.

## Alternativas descartadas

- **Deduplicar al escanear**, como la web integrada: mueve sin revisión.
- **Una sola política para todos los motivos** (hasta la 3.18): o descarta la última versión, o descarta el original.
