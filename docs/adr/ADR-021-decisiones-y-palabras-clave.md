# ADR-021 — Exclusiones firmes y comparación de palabras clave

- **Estado**: Aceptado (web 3.20.0, doc_organize 4.1.0)
- **Fecha**: 2026-12-24
- **Relacionado**: [ADR-017](ADR-017-exclusion-efectiva.md) (exclusión del proyecto),
  [ADR-019](ADR-019-chat-documental.md) (ámbitos del chat)

## Contexto

1. Una decisión de «Revisar clasificación» guarda la huella del original. Al cambiar el original dejaba de aplicarse,
   también la de excluir: el documento volvía al contexto sin que nadie lo pidiera.
2. Las reglas buscan las palabras clave del dominio y del tipo de material como texto, así que «acta» aparece en
   «contacta». doc_organize 4.1.0 permite buscar solo palabras completas (`keyword_match`).
3. Un `decisions.json` dañado daba un error interno sin decir qué hacer.

## Decisión

1. **Una exclusión se mantiene hasta que una persona la revoca.** La web sigue enviando la huella, así que la cola
   avisa cuando cambió el original. Las demás decisiones siguen desfasándose. Antes de reconstruir se dice cuántos
   documentos volverán a quedar fuera.
2. **Una exclusión de documento solo afecta al contexto.** El ámbito «Todos los convertidos» no la mira; la exclusión
   del proyecto (ADR-017) sí se aplica en todas partes. La interfaz lo dice al excluir.
3. **La forma de buscar palabras clave es un ajuste del proyecto y ningún proyecto cambia solo.** `substring` es el valor
   por defecto, también en los proyectos nuevos; `word` lo activa el propietario. Se avisa del efecto y «Calidad» compara
   las dos formas sin IA y sin guardar el contexto.
4. **Con las decisiones ilegibles no se construye el contexto** (`decisions_unreadable`). Construir sin ellas
   recuperaría documentos excluidos.

## Alternativas descartadas

- **Palabra completa por defecto**: en la medición publicada por doc_organize (99 documentos, un solo corpus) la
  exactitud del tipo de material pasa de 0,202 a 0,152, y la del dominio apenas cambia (0,202 y 0,212).
- **Dejar de enviar la huella** para que la exclusión no caduque: se perdería el aviso de que el original cambió.
- **Aplicar las decisiones al ámbito «Todos los convertidos»**: ese ámbito existe para consultar lo que el contexto no
  tiene.

## Consecuencias

- Al actualizar, los documentos excluidos que habían vuelto quedan fuera en la siguiente construcción.
- Cambiar la forma de buscar no marca el contexto como desactualizado: se aplica al reconstruir.
- Volver a la 3.19.1 quita la columna `projects.keyword_match` (migración `3012`) y todos los proyectos vuelven a
  `substring`.
