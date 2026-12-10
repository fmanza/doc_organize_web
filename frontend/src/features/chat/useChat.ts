import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, isApiError, unwrap } from '../../api/client';
import type { components } from '../../api/schema';

export type Conversation = components['schemas']['ConversationOut'];
export type Turn = components['schemas']['TurnOut'];
export type TurnCreate = components['schemas']['TurnCreate'];
export type ChatScope = components['schemas']['ChatScopeIn'];
export type ScopeOptions = components['schemas']['ChatScopeOptions'];
export type Source = components['schemas']['SourceOut'];
export type ListItem = components['schemas']['ListItemOut'];
export type Operation = TurnCreate['operation'];
export type SearchMode = TurnCreate['search_mode'];
export type GroupBy = TurnCreate['group_by'];
export type AiTurn = components['schemas']['AiTurnOut'];
export type AiClaim = components['schemas']['AiClaimOut'];
export type ChatAi = components['schemas']['ChatAiOut'];
export type AiOperation = Extract<Operation, 'answer' | 'summarize' | 'compare'>;
export type SearchOperation = Exclude<Operation, AiOperation>;
export type ListFilter = TurnCreate['list_filter'];
export type TurnDraft = components['schemas']['TurnDraftOut'];
export type AnalysisIn = components['schemas']['AnalysisIn'];
export type AnalysisEstimate = components['schemas']['AnalysisEstimateOut'];
export type AiAnalysis = components['schemas']['AiAnalysisOut'];

export const CONVERSATION_PAGE = 20;
export const TURN_PAGE = 50;
export const LIST_PAGE = 50;
/** Respaldo del SSE: cada cuánto se vuelve a pedir el historial mientras una respuesta con IA está en curso. */
export const AI_POLL_MS = 5_000;
/** Cada cuánto se pide el borrador sin verificar de una respuesta que se está escribiendo (`chat_ai_stream`). */
export const DRAFT_POLL_MS = 1_000;
/** Longitud máxima de una pregunta con IA (`TurnCreate.text`). */
export const QUESTION_MAX = 2000;
export const AI_OPERATIONS: readonly AiOperation[] = ['answer', 'summarize', 'compare'];

/** Operaciones de un turno con IA: las del formulario y el análisis exhaustivo (F3), que se lanza aparte. */
export const AI_TURN_OPERATIONS: readonly Turn['operation'][] = [...AI_OPERATIONS, 'analyze'];

export function isAiOperation(operation: Turn['operation']): boolean {
  return AI_TURN_OPERATIONS.includes(operation);
}

/** Turno con IA aún sin respuesta final (sigue a su run). */
export function isAiActive(turn: Pick<Turn, 'mode' | 'state'>): boolean {
  return turn.mode === 'ai' && (turn.state === 'queued' || turn.state === 'running');
}

/** Ámbito inicial (§5): el contexto organizado y las versiones vigentes; «todos los convertidos» es explícito. */
export const DEFAULT_SCOPE: ChatScope = {
  corpus: 'context',
  versions: 'current',
  folders: [],
  domains: [],
  material_types: [],
  axes: [],
};

/** Resultado de una búsqueda tal como lo guarda el servidor (`TurnOut.result`). */
export interface SearchResult {
  documents: number;
  passages: number;
  shown: number;
  excluded: number;
  superseded_hidden: number;
  coverage: 'complete' | 'partial';
  reasons: string[];
  suggestions: string[];
  built_at: string | null;
  summary: {
    documents: number;
    not_indexed: Record<string, number>;
    truncated: number;
    unknown_coverage: number;
    degraded: number;
  } | null;
}

export interface CountResult {
  total: number;
  groups: { key: string; label: string; count: number }[];
  groups_total: number;
  excluded: number;
  superseded_hidden: number;
  coverage: 'complete' | 'partial';
  reasons: string[];
}

export interface ListResult {
  total: number;
  items: ListItem[];
  limit: number;
  offset: number;
  excluded: number;
  superseded_hidden: number;
  coverage: 'complete' | 'partial';
  reasons: string[];
}

const conversationsKey = (projectId: number) => ['projects', projectId, 'conversations'] as const;
export const chatScopeKey = (projectId: number) => ['projects', projectId, 'chat', 'scope'] as const;
export const turnsKey = (projectId: number, conversationId: number) =>
  [...conversationsKey(projectId), conversationId, 'turns'] as const;

/** Conversaciones propias del usuario en el proyecto (privadas: ni el propietario del proyecto ve las de otros). */
export function useConversations(projectId: number, q: string, page: number) {
  return useQuery({
    queryKey: [...conversationsKey(projectId), 'list', q, page],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/conversations', {
          params: {
            path: { project_id: projectId },
            query: { q: q || null, limit: CONVERSATION_PAGE, offset: (page - 1) * CONVERSATION_PAGE },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

export function useConversation(projectId: number, conversationId: number | null) {
  return useQuery({
    queryKey: [...conversationsKey(projectId), conversationId],
    enabled: conversationId !== null,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/conversations/{conversation_id}', {
          params: { path: { project_id: projectId, conversation_id: conversationId ?? 0 } },
        }),
      ),
    retry: false,
  });
}

export function useCreateConversation(projectId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/conversations', {
          params: { path: { project_id: projectId } },
          body: {},
        }),
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: conversationsKey(projectId) }),
  });
}

export function useRenameConversation(projectId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, title }: { id: number; title: string }) =>
      unwrap(
        await api.PATCH('/api/v1/projects/{project_id}/conversations/{conversation_id}', {
          params: { path: { project_id: projectId, conversation_id: id } },
          body: { title },
        }),
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: conversationsKey(projectId) }),
  });
}

export function useDeleteConversation(projectId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) =>
      unwrap(
        await api.DELETE('/api/v1/projects/{project_id}/conversations/{conversation_id}', {
          params: { path: { project_id: projectId, conversation_id: id } },
        }),
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: conversationsKey(projectId) }),
  });
}

/** Historial de la conversación (el más antiguo primero), revalidado por el servidor con los permisos de ahora. */
export function useTurns(projectId: number, conversationId: number | null, page: number) {
  return useQuery({
    queryKey: [...turnsKey(projectId, conversationId ?? 0), page],
    enabled: conversationId !== null,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/conversations/{conversation_id}/turns', {
          params: {
            path: { project_id: projectId, conversation_id: conversationId ?? 0 },
            query: { limit: TURN_PAGE, offset: (page - 1) * TURN_PAGE },
          },
        }),
      ),
    placeholderData: keepPreviousData,
    // El SSE del run refresca el historial al terminar; esto es el respaldo si la conexión no llega.
    refetchInterval: (query) => (query.state.data?.items.some(isAiActive) ? AI_POLL_MS : false),
  });
}

/**
 * Borrador **sin verificar** de una respuesta con IA en curso (fase 15, iteración 2): las afirmaciones tal como llegan
 * del modelo, antes de comprobar sus citas. Se pide cada `DRAFT_POLL_MS` solo mientras `enabled` (turno `answer` en
 * marcha con `chat_ai_stream`); es privado como la conversación, por eso no va por el SSE del run.
 */
export function useTurnDraft(
  projectId: number,
  conversationId: number,
  turnId: number | null,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ['chat', 'draft', projectId, conversationId, turnId],
    enabled: enabled && turnId !== null,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/conversations/{conversation_id}/turns/{turn_id}/draft', {
          params: { path: { project_id: projectId, conversation_id: conversationId, turn_id: turnId ?? 0 } },
        }),
      ),
    refetchInterval: enabled ? DRAFT_POLL_MS : false,
    retry: false,
  });
}

/**
 * Ejecuta un turno. Sin IA (buscar, contar o listar) responde con el resultado; con IA (responder, resumir o comparar)
 * responde 202 con el turno en cola y su `run_id`. Repetir el mismo `client_turn_id` no repite el turno.
 */
export function useCreateTurn(projectId: number, conversationId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: TurnCreate) =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/conversations/{conversation_id}/turns', {
          params: { path: { project_id: projectId, conversation_id: conversationId } },
          body,
        }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: turnsKey(projectId, conversationId) });
      // El título de la conversación sale de la primera búsqueda.
      void queryClient.invalidateQueries({ queryKey: conversationsKey(projectId) });
    },
    onError: (error) => {
      // El modo IA dejó de estar disponible (configuración o destino cambiados): el ámbito lo dice de nuevo.
      if (isApiError(error, 403) && error.problem.code === 'chat_ai_disabled') {
        void queryClient.invalidateQueries({ queryKey: chatScopeKey(projectId) });
      }
    },
  });
}

/** Otra página de un listado, recalculada con el ámbito y la exclusión actuales. */
export function useListItems(projectId: number, conversationId: number, turnId: number, page: number) {
  return useQuery({
    queryKey: [...turnsKey(projectId, conversationId), turnId, 'items', page],
    enabled: page > 1,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/conversations/{conversation_id}/turns/{turn_id}/items', {
          params: {
            path: { project_id: projectId, conversation_id: conversationId, turn_id: turnId },
            query: { limit: LIST_PAGE, offset: (page - 1) * LIST_PAGE },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** Carpetas, dominios, tipos de material y ejes del contexto, y estado del índice de pasajes. */
export function useScopeOptions(projectId: number) {
  return useQuery({
    queryKey: chatScopeKey(projectId),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/chat/scope', {
          params: { path: { project_id: projectId } },
        }),
      ),
  });
}

/**
 * Documentos convertidos del proyecto para elegir qué resumir o comparar (búsqueda por ruta en el servidor, una página
 * corta: nunca la colección entera).
 */
export function useDocumentChoices(projectId: number, search: string, enabled: boolean) {
  return useQuery({
    queryKey: ['projects', projectId, 'documents', 'chat-choices', search],
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/documents', {
          params: {
            path: { project_id: projectId },
            query: { search: search || null, conversion_status: 'success', limit: 20, offset: 0 },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** Identificador del turno generado en el cliente (idempotencia ante reintentos y dobles clics). */
export function newClientTurnId(): string {
  return crypto.randomUUID();
}

/** URL del visor en el pasaje de una fuente: sección y cita para resaltarla. */
export function viewerUrl(projectId: number, source: Pick<Source, 'output' | 'section' | 'quote'>): string {
  const params = new URLSearchParams({ path: source.output });
  if (source.section) params.set('section', source.section);
  if (source.quote) params.set('quote', source.quote);
  return `/projects/${projectId}/documents/view?${params.toString()}`;
}

/** Coste de un análisis exhaustivo (F3), sin IA: no guarda nada. */
export function useEstimateAnalysis(projectId: number, conversationId: number) {
  return useMutation({
    mutationFn: async (body: AnalysisIn) =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/conversations/{conversation_id}/analysis/estimate', {
          params: { path: { project_id: projectId, conversation_id: conversationId } },
          body,
        }),
      ),
  });
}

/** Lanza un análisis exhaustivo: se guarda como un turno con IA (`analyze`) que sigue a su run. */
export function useCreateAnalysis(projectId: number, conversationId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: AnalysisIn & { client_turn_id: string }) =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/conversations/{conversation_id}/analysis', {
          params: { path: { project_id: projectId, conversation_id: conversationId } },
          body,
        }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: turnsKey(projectId, conversationId) });
    },
  });
}
