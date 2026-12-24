import { DEFAULT_SCOPE, type Turn, type TurnCreate } from './useChat';

/** Asistente con que se hizo el turno, tal como lo guarda el servidor (`request.assistant`). */
interface UsedAssistant {
  ref: string;
  name: string;
  version: number;
  variables?: Record<string, string>;
}

export function usedAssistant(turn: Turn): UsedAssistant | null {
  const value = (turn.request as { assistant?: UsedAssistant | null }).assistant;
  return value && typeof value.ref === 'string' ? value : null;
}

/** Cuerpo de un turno ya guardado a partir de su petición (para reintentar con un `client_turn_id` nuevo). */
export function retryBody(turn: Turn): Omit<TurnCreate, 'client_turn_id'> {
  const request = turn.request as Partial<TurnCreate>;
  const assistant = usedAssistant(turn);
  return {
    ...(assistant
      ? {
          assistant: { ref: assistant.ref, version: assistant.version, variables: assistant.variables ?? {} },
        }
      : {}),
    operation: turn.operation === 'analyze' ? 'answer' : turn.operation,
    scope: request.scope ?? DEFAULT_SCOPE,
    text: request.text || null,
    output: request.output ?? null,
    outputs: request.outputs ?? null,
    search_mode: 'auto',
    include_hidden: false,
    group_by: 'domain',
    list_filter: 'all',
  };
}
