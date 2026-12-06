# REQUEST

## Session metadata
- id: 2026-12-05-chat-fase13
- fecha: 2026-12-05
- rama: feat/chat-fase-13 (desde develop, 1f64380)
- skill: phase
- fase solicitada: Fase 13 del chat documental, consulta con IA (`docs/plan/PROMPT_CHAT_DOCUMENTAL.md` §18)

## Solicitud original saneada

```text
/phase

Fase: 13 (Chat documental: consulta con IA; especificación en docs/plan/PROMPT_CHAT_DOCUMENTAL.md, §18)
Alcance: completa
Mejoras opcionales: no
Restricciones:
- Leer y aplicar docs/plan/PROMPT_CHAT_DOCUMENTAL.md completo (v1.5) como especificación, en especial §3.3, §9, §12,
  §15 y §19. Estado de la fase 12 en docs/adr/ADR-019-chat-documental.md §7.
- doc_organize 2.16.0: usar la tarea `answer`, `doc_organize.ai.grounding` (GroundedAnswer, validate_citations) y
  `LlmClient.model_info` solo a través de backend/app/integrations/doc_organize/ (decisiones de la librería en
  DOC_ORGANIZE_GAPS.md, G63–G65 resueltos; regla de tablas provisional hasta L-25).
- Añadir `answer` a la configuración de IA de la web (TaskKey/TASKS de integrations/doc_organize/ai.py y AiTaskKey
  del contrato).
- Huecos nuevos a continuación de G69. Sin GPU.
- Rama feat/chat-fase-13 desde develop; sesión en .ai/sessions/2026-12-05-chat-fase13/. Commits autorizados en la rama.
- En el PLAN, plantear como decisiones, con el valor conservador del §3.3 mientras no haya respuesta:
  1. política de destino local/externo (enmienda de ADR-014 o ADR-020) y carpetas «sin IA externa»;
  2. presupuestos y límites técnicos por turno y por usuario;
  3. cita literal en el historial (≤ 300 caracteres) o solo referencias;
  4. cómo medir frente a la línea base con build/private/consultas_vd.json y un modelo doc-organize-answer del
     LiteLLM del usuario (sin ajustar a las held_out; solo cifras agregadas).
```

Durante la sesión el usuario añadió:

- **D1–D5**: aprobadas tal como se propusieron.
- **Modelo de medición**: el del LiteLLM del usuario, `doc-organize-agent` (local).
- **doc_organize 3.0.0** (`LlmClient.count_tokens`, G70): sustituye a la estimación por caracteres.
- **Regla de las 2 semanas**: se retira de todo el proyecto (opción «c»).
- **Medición**: se hace desde otro equipo.

## Objetivo operativo de esta sesión
- Modo «Responder con IA» del chat (`answer`, `summarize`, `compare`) en la cola `chat`, con citas literales
  validadas, un reintento como mucho y estado `partial` si alguna afirmación se queda sin cita válida.
- Política de destino local/externo (ADR-020), carpetas «sin IA externa», sin respaldo entre destinos y límites
  técnicos administrables.
- Contrato y frontend: disponibilidad, aviso antes de enviar, progreso por fases, cancelación, fuentes y uso.
- Medición agregada frente a los umbrales del PLAN (D4) con el corpus privado.

## Restricciones explícitas
- No modificar doc_organize. Solo `backend/app/integrations/doc_organize/` la importa.
- Repositorio público: ni secretos, ni la URL del LiteLLM, ni rutas del NAS, ni documentos reales. Lo privado va
  solo a `build/private/`.
- La clave virtual nunca en claro: se pasa por variable de entorno.
- Nunca SQLite en una ubicación de red.
- Sin `git add -A`.

## Resultado esperado
- Código, migración 3004, contrato, frontend, tests y documentación de la fase 13 en la rama.
- ADR-020 y G70 (resuelto con doc_organize 3.0.0).
- Medición agregada y cierre de la versión 3.10.0.
