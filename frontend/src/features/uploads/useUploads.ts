import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, octetStreamBody, unwrap } from '../../api/client';
import type { components } from '../../api/schema';

export type UploadOut = components['schemas']['UploadOut'];
export type UploadOptions = components['schemas']['UploadOptionsOut'];

const key = (projectId: number) => ['projects', projectId, 'uploads'] as const;

export function useUploadOptions(projectId: number) {
  return useQuery({
    queryKey: [...key(projectId), 'options'],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/uploads/options', {
          params: { path: { project_id: projectId } },
        }),
      ),
  });
}

/** Últimas subidas; se refresca mientras alguna siga en cuarentena (revisión en marcha). */
export function useUploads(projectId: number) {
  return useQuery({
    queryKey: [...key(projectId), 'list'],
    refetchInterval: (query) =>
      query.state.data?.items.some((item) => item.status === 'quarantined' && item.run_id) ? 3_000 : false,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/uploads', {
          params: { path: { project_id: projectId }, query: { limit: 20 } },
        }),
      ),
  });
}

export interface UploadRequest {
  batchId: string;
  file: File;
  folder: string;
  /** Subcarpeta dentro de `_subidas` (3.18). */
  subpath: string;
  scanAfter: boolean;
}

/** Sube un fichero a la cuarentena (un fichero por petición, con el cuerpo en bruto). */
export function useUploadFile(projectId: number) {
  return useMutation({
    mutationFn: async ({ batchId, file, folder, subpath, scanAfter }: UploadRequest) =>
      unwrap(
        await api.PUT('/api/v1/projects/{project_id}/uploads/files', {
          params: {
            path: { project_id: projectId },
            query: { batch_id: batchId, name: file.name, folder, subpath, scan_after: scanAfter },
          },
          ...octetStreamBody(await file.arrayBuffer()),
        }),
      ),
  });
}

/** Lanza la revisión (tipo, antivirus y publicación) de una subida. */
export function useCheckUpload(projectId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (batchId: string) =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/uploads/{batch_id}/check', {
          params: { path: { project_id: projectId, batch_id: batchId } },
        }),
      ),
    onSettled: () => client.invalidateQueries({ queryKey: key(projectId) }),
  });
}
