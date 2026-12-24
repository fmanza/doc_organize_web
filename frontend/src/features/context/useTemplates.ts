import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, ensureOk, unwrap } from '../../api/client';
import type { TaxonomyTemplateDetail } from './contextModel';

// Plantillas de taxonomía. Se importan desde `useContext`.

export function useTemplates() {
  return useQuery({
    queryKey: ['taxonomy-templates'],
    queryFn: async () => unwrap(await api.GET('/api/v1/taxonomy-templates')).items,
  });
}

export function templateQuery(name: string) {
  return {
    queryKey: ['taxonomy-templates', name] as const,
    queryFn: async (): Promise<TaxonomyTemplateDetail> =>
      unwrap(await api.GET('/api/v1/taxonomy-templates/{name}', { params: { path: { name } } })),
  };
}

export function useTemplate(name: string | null) {
  return useQuery({ ...templateQuery(name ?? ''), enabled: name !== null });
}

export function useSaveTemplate() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ name, markdown }: { name: string; markdown: string }) =>
      unwrap(
        await api.PUT('/api/v1/taxonomy-templates/{name}', {
          params: { path: { name } },
          body: { markdown },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['taxonomy-templates'] }),
  });
}

export function useDeleteTemplate() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (name: string) =>
      ensureOk(await api.DELETE('/api/v1/taxonomy-templates/{name}', { params: { path: { name } } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['taxonomy-templates'] }),
  });
}
