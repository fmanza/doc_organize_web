import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, unwrap } from '../../api/client';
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
export type ListFilter = TurnCreate['list_filter'];

export const CONVERSATION_PAGE = 20;
export const TURN_PAGE = 50;
export const LIST_PAGE = 50;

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
const turnsKey = (projectId: number, conversationId: number) =>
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
  });
}

/** Ejecuta un turno sin IA (buscar, contar o listar). Repetir el mismo `client_turn_id` no repite el turno. */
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
    queryKey: ['projects', projectId, 'chat', 'scope'],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/chat/scope', {
          params: { path: { project_id: projectId } },
        }),
      ),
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
