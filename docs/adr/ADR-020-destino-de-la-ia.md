# ADR-020 — Destino de la IA y consulta con IA en el chat

- **Estado**: Aceptado (web 3.10.0, fase 13 del chat documental)
- **Fecha**: 2026-12-05
- **Enmienda**: [ADR-014](ADR-014-uso-de-servicios-de-ia.md) (uso de servicios de IA)
- **Relacionado**: [ADR-019](ADR-019-chat-documental.md) (chat documental), [ADR-017](ADR-017-exclusion-efectiva.md)
  (exclusión efectiva), ADR-013 (multi-tenant, sin cambios)

## Contexto

El ADR-014 decide la IA como opt-in por ejecución, con presupuesto por ejecución y configuración de instancia. No dice
**a dónde** va el contenido: un modelo servido en la propia red (Ollama, vLLM) y un proveedor externo se tratan igual.

La fase 13 del chat (consulta con IA) envía pasajes de documentos al modelo de la tarea `answer` en cada turno, a
petición de cualquier miembro del proyecto. La especificación del chat (`PROMPT_CHAT_DOCUMENTAL.md` §3.3 y §12) pide:

- que el admin de instancia clasifique cada modelo como local o externo;
- que un proyecto admita o no destinos externos;
- que el propietario pueda reservar carpetas a modelos locales (documentos con licencia o uso restringido);
- que ningún respaldo cambie de modelo ni de destino;
- que, sin decisión de negocio, el modo IA quede deshabilitado con una explicación.

## Decisión

1. **Clasificación por tarea.** Cada tarea de IA tiene un destino: `local`, `external` o sin clasificar. Lo fija el
   admin de instancia en la configuración de IA (`destination_<tarea>`, campo no secreto de la familia `litellm`),
   con la misma auditoría que el resto de `ai_settings`. Como el modelo se elige por tarea, clasificar la tarea
   clasifica su modelo; cambiar el modelo obliga a revisar el destino.
2. **Una tarea sin clasificar no se usa en el chat.** El modo IA queda deshabilitado con el motivo.
3. **Destinos que admite cada proyecto.** `local` siempre que esté configurado y clasificado. `external` solo si un
   admin de instancia activa `ai_external_allowed` en el proyecto (por defecto, desactivado). El propietario no puede
   activarlo: es una decisión sobre salida de datos de la instancia.
4. **Carpetas «sin IA externa».** El propietario del proyecto marca carpetas (`ai_local_only_folders`, mismo validador
   de rutas que las exclusiones del ADR-017). Con un destino externo, sus pasajes no entran en el contexto y la
   respuesta lo avisa; con un destino local, entran.
5. **Sin respaldo entre destinos.** Si el modelo permitido falla o no está disponible, el turno falla con su motivo;
   nunca se prueba otro modelo ni otro destino.
6. **Aviso antes de enviar.** La interfaz dice cuántos pasajes como mucho se envían, a qué modelo y si es local o
   externo. Cada respuesta guarda el modelo pedido, el servido y el destino.
7. **Límites técnicos, no cuotas.** Un turno con IA activo por conversación, turnos simultáneos por usuario,
   pasajes, tokens de contexto, llamadas y tiempo por turno, como ajustes administrables (ADR-012, grupo `chat`). Las
   cuotas por usuario o tenant siguen fuera (ADR-013).
8. **El resto del ADR-014 sigue vigente**: configuración solo del admin, URL validada, secretos según ADR-004, uso en
   `ai_usage`, opt-in explícito (en el chat, el modo «Responder con IA» se elige en cada turno).

## Consecuencias

- Tras actualizar, el modo IA del chat está deshabilitado hasta que el admin configure la tarea `answer` y la
  clasifique. Con un modelo externo, además, hay que activar `ai_external_allowed` en cada proyecto que lo use.
- Un modelo «local» no hace local todo el proceso: el destino se decide por tarea, y otras tareas (clasificación,
  embeddings) conservan su propia clasificación cuando la usen.
- Las carpetas «sin IA externa» reducen el contexto de las respuestas con modelos externos; la respuesta lo dice y no
  puede quedar como completa si faltan.
- La clasificación es una declaración del admin, no una comprobación técnica: la aplicación no puede saber dónde sirve
  el proxy un alias.

## Alternativas descartadas

- **Destino por proyecto o por tenant en `ai_settings`**: contradice el ADR-014 (configuración de instancia) y
  duplicaría claves; el proyecto solo admite o no un destino.
- **Que el propietario active los destinos externos**: el propietario decide sobre sus documentos, pero la salida de
  datos de la instancia es una decisión del admin.
- **Reutilizar la tarea `agent`**: mezcla configuración y presupuesto (G63); doc_organize 2.16.0 trae la tarea
  `answer`.
