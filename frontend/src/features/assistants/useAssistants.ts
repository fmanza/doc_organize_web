import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, unwrap } from '../../api/client';
import type { components } from '../../api/schema';

export type Assistant = components['schemas']['AssistantOut'];
export type AssistantSpec = components['schemas']['AssistantSpec'];
export type AssistantVariable = components['schemas']['AssistantVariable'];
export type AssistantUse = components['schemas']['AssistantUse'];
export type AssistantPreview = components['schemas']['AssistantPreviewOut'];
export type AssistantKind = AssistantSpec['kind'];
export type AssistantOperation = AssistantSpec['operation'];
export type VariableType = AssistantVariable['type'];

export const ASSISTANT_PAGE = 25;
/** Asistentes que se ofrecen en el compositor del chat (los publicados visibles; el servidor no da más de 200). */
export const PICKER_LIMIT = 200;
export const OPERATIONS: readonly AssistantOperation[] = ['search', 'answer', 'summarize', 'compare'];
export const VARIABLE_TYPES: readonly VariableType[] = ['text', 'enum', 'domain', 'document', 'version'];
/** Tamaño máximo del JSON que se importa (el servidor lo vuelve a comprobar). */
export const IMPORT_MAX_BYTES = 64 * 1024;

/** Contenido de un asistente nuevo. */
export const EMPTY_SPEC: AssistantSpec = {
  kind: 'assistant',
  name: '',
  description: '',
  instructions: '',
  template: '',
  variables: [],
  operation: 'answer',
  default_scope: { corpus: 'context', versions: 'current' },
  output_format: 'text',
  limits: {},
  examples: [],
};

const assistantsKey = (projectId: number) => ['projects', projectId, 'assistants'] as const;

export interface AssistantFilters {
  kind: AssistantKind | null;
  status: Assistant['status'] | null;
  q: string;
}

export function useAssistants(projectId: number, filters: AssistantFilters, page: number) {
  return useQuery({
    queryKey: [...assistantsKey(projectId), 'list', filters, page],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/assistants', {
          params: {
            path: { project_id: projectId },
            query: {
              kind: filters.kind,
              status: filters.status,
              q: filters.q || null,
              limit: ASSISTANT_PAGE,
              offset: (page - 1) * ASSISTANT_PAGE,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** Los que se pueden usar en un turno: publicados (los iniciales lo están siempre). */
export function usePublishedAssistants(projectId: number, enabled: boolean) {
  return useQuery({
    queryKey: [...assistantsKey(projectId), 'published'],
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/assistants', {
          params: { path: { project_id: projectId }, query: { status: 'published', limit: PICKER_LIMIT } },
        }),
      ),
  });
}

/** Versión publicada más reciente (la que se usa en un turno). */
export function useAssistantVersions(projectId: number, ref: string | null) {
  return useQuery({
    queryKey: [...assistantsKey(projectId), ref, 'versions'],
    enabled: ref !== null,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/assistants/{ref}/versions', {
          params: { path: { project_id: projectId, ref: ref ?? '' } },
        }),
      ),
  });
}

function useInvalidate(projectId: number) {
  const queryClient = useQueryClient();
  return () => void queryClient.invalidateQueries({ queryKey: assistantsKey(projectId) });
}

export function useCreateAssistant(projectId: number) {
  const invalidate = useInvalidate(projectId);
  return useMutation({
    mutationFn: async ({ spec, scope }: { spec: AssistantSpec; scope: 'personal' | 'project' }) =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/assistants', {
          params: { path: { project_id: projectId } },
          body: { spec, scope },
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useSaveDraft(projectId: number) {
  const invalidate = useInvalidate(projectId);
  return useMutation({
    mutationFn: async ({ ref, spec, lock }: { ref: string; spec: AssistantSpec; lock: number }) =>
      unwrap(
        await api.PUT('/api/v1/projects/{project_id}/assistants/{ref}/draft', {
          params: { path: { project_id: projectId, ref } },
          body: { spec, lock_version: lock },
        }),
      ),
    onSuccess: invalidate,
  });
}

export function usePublish(projectId: number) {
  const invalidate = useInvalidate(projectId);
  return useMutation({
    mutationFn: async ({ ref, lock }: { ref: string; lock: number }) =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/assistants/{ref}/publish', {
          params: { path: { project_id: projectId, ref } },
          body: { lock_version: lock },
        }),
      ),
    onSuccess: invalidate,
  });
}

export type AssistantAction = 'archive' | 'unarchive' | 'duplicate' | 'delete';

/** Archivar, desarchivar, duplicar (como borrador personal) y borrar (si se usó, se archiva). */
export function useAssistantAction(projectId: number) {
  const invalidate = useInvalidate(projectId);
  return useMutation({
    mutationFn: async ({ ref, action }: { ref: string; action: AssistantAction }) => {
      const path = { path: { project_id: projectId, ref } };
      if (action === 'delete') {
        return unwrap(await api.DELETE('/api/v1/projects/{project_id}/assistants/{ref}', { params: path }));
      }
      if (action === 'duplicate') {
        return unwrap(
          await api.POST('/api/v1/projects/{project_id}/assistants/{ref}/duplicate', {
            params: path,
            body: {},
          }),
        );
      }
      return unwrap(
        await (action === 'archive'
          ? api.POST('/api/v1/projects/{project_id}/assistants/{ref}/archive', { params: path })
          : api.POST('/api/v1/projects/{project_id}/assistants/{ref}/unarchive', { params: path })),
      );
    },
    onSuccess: invalidate,
  });
}

export function useImportAssistant(projectId: number) {
  const invalidate = useInvalidate(projectId);
  return useMutation({
    mutationFn: async (content: Record<string, unknown>) =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/assistants/import', {
          params: { path: { project_id: projectId } },
          body: content,
        }),
      ),
    onSuccess: invalidate,
  });
}

export async function exportAssistant(projectId: number, ref: string) {
  return unwrap(
    await api.GET('/api/v1/projects/{project_id}/assistants/{ref}/export', {
      params: { path: { project_id: projectId, ref } },
    }),
  );
}

export function usePreview(projectId: number) {
  return useMutation({
    mutationFn: async ({ ref, variables }: { ref: string; variables: Record<string, string> }) =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/assistants/{ref}/preview', {
          params: { path: { project_id: projectId, ref } },
          body: { variables },
        }),
      ),
  });
}

/** Variables de la plantilla (`{{nombre}}`), como las reconoce el servidor. */
export function placeholders(template: string): string[] {
  return [...template.matchAll(/\{\{\s*([a-z_]{1,32})\s*\}\}/g)].map((match) => match[1] ?? '');
}
