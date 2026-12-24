import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query';

import type { ListParams } from '../../api/listing';
import { api, isApiError, unwrap } from '../../api/client';
import {
  ALL_DOMAINS,
  type ContextDocumentFilters,
  type ContextDocumentSort,
  type ContextOut,
  type DomainSelection,
} from './contextModel';

export * from './contextModel';
export * from './useManifest';
export * from './useTemplates';

/** Contexto del proyecto, o `null` si todavía no se ha construido (404 `context_not_found`). */
export function useProjectContext(projectId: number) {
  return useQuery({
    queryKey: ['projects', projectId, 'context'],
    queryFn: async (): Promise<ContextOut | null> => {
      try {
        return unwrap(
          await api.GET('/api/v1/projects/{project_id}/context', {
            params: { path: { project_id: projectId } },
          }),
        );
      } catch (error) {
        if (isApiError(error, 404) && error.problem.code === 'context_not_found') {
          return null;
        }
        throw error;
      }
    },
  });
}

/**
 * Carpeta de un contexto que quedó en disco sin guardarse (construcción interrumpida, 2.1), o `null`. Solo se pregunta
 * sin contexto guardado. La clave cuelga de `['projects', id]`: al terminar cualquier run del proyecto se vuelve a leer.
 */
export function useContextLeftover(projectId: number, enabled: boolean) {
  return useQuery({
    queryKey: ['projects', projectId, 'context', 'leftover'],
    enabled,
    staleTime: 0,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/context/leftover', {
          params: { path: { project_id: projectId } },
        }),
      ).output_folder_name ?? null,
  });
}

/** Parámetros de filtro comunes a la lista y a los recuentos por eje. */
function filterQuery(domain: DomainSelection, filters: ContextDocumentFilters) {
  return {
    ...(domain === ALL_DOMAINS ? { all_domains: true } : { domain }),
    only: filters.only,
    language: filters.language,
    keyword: filters.keyword.trim() || null,
    axis: filters.axis?.length ? filters.axis : null,
    current: filters.current ?? false,
  };
}

/**
 * Documentos de un dominio (`domain`), sin clasificar (`null`) o de todos (`ALL_DOMAINS`, 3.4.0), paginados en el
 * servidor.
 */
export function useContextDocuments(
  projectId: number,
  domain: DomainSelection,
  filters: ContextDocumentFilters,
  list: ListParams<ContextDocumentSort>,
  enabled = true,
) {
  const query = { ...filterQuery(domain, filters), ...list };
  return useQuery({
    queryKey: ['projects', projectId, 'context', 'documents', query],
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/context/documents', {
          params: { path: { project_id: projectId }, query },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/**
 * Ejes con cuántos documentos **de los filtrados** tiene cada valor (3.4.0). El recuento de un eje no aplica el filtro
 * de ese eje: dice cuántos saldrían al añadir otro valor.
 */
export function useContextAxisCounts(
  projectId: number,
  domain: DomainSelection,
  filters: ContextDocumentFilters,
  q: string,
) {
  const query = { ...filterQuery(domain, filters), ...(q.trim() ? { q: q.trim() } : {}) };
  return useQuery({
    queryKey: ['projects', projectId, 'context', 'documents', 'axes', query],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/context/documents/axes', {
          params: { path: { project_id: projectId }, query },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** Abre una sesión del sitio aislado: URL con su token (caduca en una hora). */
export function useOpenSite(projectId: number) {
  return useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/context/site-session', {
          params: { path: { project_id: projectId } },
        }),
      ),
  });
}

/** Construcciones más recientes del contexto con sus cambios (1.5.0). Se conserva al borrar el contexto. */
export function useContextHistory(projectId: number, limit = 10) {
  return useQuery({
    queryKey: ['projects', projectId, 'context', 'history', limit],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/context/history', {
          params: { path: { project_id: projectId }, query: { limit } },
        }),
      ),
  });
}
