import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';

import { api, isApiError, unwrap } from '../../api/client';
import type { components } from '../../api/schema';
import { useEnqueueRun } from '../projects/useProjects';
import { isOperation, useRun } from '../runs/useRuns';
import type { Manifest, ManifestVersionDetail } from './contextModel';

// Manifiesto de taxonomía del proyecto: borrador, lectura, cambios y versiones. Se importa desde `useContext`.

/** Resultado del run `taxonomy_draft` con el borrador (sin él no hay nada que cargar). */
type TaxonomyDraftResult = components['schemas']['TaxonomyDraftResult'] & { manifest_markdown: string };

function isDraftResult(
  value: components['schemas']['TaxonomyDraftResult'] | null,
): value is TaxonomyDraftResult {
  return typeof value?.manifest_markdown === 'string';
}

/**
 * Lanza `taxonomy_draft` y sigue el run (cada 2 s) hasta que termina. Al acabar bien entrega el Markdown a `onDraft`
 * una sola vez; si falla, `failure` lleva el mensaje del run.
 */
export function useTaxonomyDraft(projectId: number, onDraft: (markdown: string) => void) {
  const enqueue = useEnqueueRun(projectId);
  const [runId, setRunId] = useState<string | null>(null);
  const run = useRun(runId, 2_000);
  const delivered = useRef<string | null>(null);
  const status = run.data?.status;
  const result = run.data && isOperation(run.data, 'taxonomy_draft') ? run.data.result : null;
  const loaded = status === 'succeeded' && isDraftResult(result) ? result : null;

  useEffect(() => {
    if (loaded && runId && delivered.current !== runId) {
      delivered.current = runId;
      onDraft(loaded.manifest_markdown);
    }
  }, [loaded, runId, onDraft]);

  return {
    runId,
    running: enqueue.isPending || status === 'queued' || status === 'running',
    error: enqueue.error ?? run.error,
    failure: status === 'failed' || status === 'cancelled' ? (run.data?.error_message ?? status) : null,
    loaded,
    start: (sampleSize: number) =>
      enqueue.mutate(
        { operation: 'taxonomy_draft', sample_size: sampleSize },
        { onSuccess: (created) => setRunId(created.id) },
      ),
  };
}

export const manifestKey = (projectId: number) => ['projects', projectId, 'context', 'manifest'] as const;
const versionsKey = (projectId: number) =>
  ['projects', projectId, 'context', 'manifest', 'versions'] as const;

export function manifestQuery(projectId: number) {
  return {
    queryKey: manifestKey(projectId),
    queryFn: async (): Promise<Manifest> =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/context/taxonomy-manifest', {
          params: { path: { project_id: projectId } },
        }),
      ),
  };
}

export function useManifest(projectId: number) {
  return useQuery(manifestQuery(projectId));
}

/**
 * Tras guardar, borrar o restaurar: el manifiesto nuevo (con su `etag`) y la lista de versiones al día. Ante 409
 * `manifest_changed` (otro usuario lo cambió) se vuelve a leer el manifiesto; el borrador vive en la página y no se
 * pierde.
 */
function useManifestChange<V>(projectId: number, request: (vars: V) => Promise<Manifest>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: request,
    onSuccess: (manifest) => {
      queryClient.setQueryData(manifestKey(projectId), manifest);
      void queryClient.invalidateQueries({ queryKey: versionsKey(projectId) });
    },
    onError: (error) => {
      if (isApiError(error, 409) && error.problem.code === 'manifest_changed') {
        void queryClient.invalidateQueries({ queryKey: manifestKey(projectId), exact: true });
      }
    },
  });
}

export function useSaveManifest(projectId: number) {
  return useManifestChange(projectId, async ({ markdown, etag }: { markdown: string; etag: string }) =>
    unwrap(
      await api.PUT('/api/v1/projects/{project_id}/context/taxonomy-manifest', {
        params: { path: { project_id: projectId }, header: { 'if-match': etag } },
        body: { markdown },
      }),
    ),
  );
}

export function useDeleteManifest(projectId: number) {
  return useManifestChange(projectId, async ({ etag }: { etag: string }) =>
    unwrap(
      await api.DELETE('/api/v1/projects/{project_id}/context/taxonomy-manifest', {
        params: { path: { project_id: projectId }, header: { 'if-match': etag } },
      }),
    ),
  );
}

export function useRestoreManifest(projectId: number) {
  return useManifestChange(projectId, async ({ versionId, etag }: { versionId: number; etag: string }) =>
    unwrap(
      await api.POST(
        '/api/v1/projects/{project_id}/context/taxonomy-manifest/versions/{version_id}/restore',
        {
          params: { path: { project_id: projectId, version_id: versionId }, header: { 'if-match': etag } },
        },
      ),
    ),
  );
}

/** Versiones anteriores del manifiesto (las últimas `limit`), de la más reciente a la más antigua, sin el texto. */
export function useManifestVersions(projectId: number) {
  return useQuery({
    queryKey: versionsKey(projectId),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/context/taxonomy-manifest/versions', {
          params: { path: { project_id: projectId } },
        }),
      ),
  });
}

/** Texto de una versión (se pide al pulsar «Ver» o «Cargar en el editor», no al pintar la lista). */
export function manifestVersionQuery(projectId: number, versionId: number) {
  return {
    queryKey: [...versionsKey(projectId), versionId] as const,
    queryFn: async (): Promise<ManifestVersionDetail> =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/context/taxonomy-manifest/versions/{version_id}', {
          params: { path: { project_id: projectId, version_id: versionId } },
        }),
      ),
  };
}
