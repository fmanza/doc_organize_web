import { keepPreviousData, useQuery } from '@tanstack/react-query';

import type { ListParams, SortOf } from '../../api/listing';
import { api, unwrap } from '../../api/client';
import type { components } from '../../api/schema';

export type DocumentOut = components['schemas']['DocumentOut'];
/** Estados de conversión de doc_organize por los que se puede filtrar la lista. */
export const CONVERSION_STATUSES = [
  'success',
  'error',
  'pending',
  'in_progress',
  'ocr_pending',
  'ocr_in_progress',
] as const;
export type ConversionStatus = (typeof CONVERSION_STATUSES)[number];
export type SearchPage = components['schemas']['SearchPage'];
export type SearchHit = components['schemas']['SearchHitOut'];

/** Valor de los selectores de carpeta para la raíz de la ubicación (la API lo normaliza a «»). */
export const ROOT_FOLDER = '.';
export const SEARCH_PAGE_SIZE = 20;
/** Marcas de las coincidencias en los fragmentos de la búsqueda (U+0002 y U+0003). */
export const MARK_START = '\u0002';
export const MARK_END = '\u0003';

export interface DocumentFilters {
  search: string;
  folder: string | null;
  conversionStatus: ConversionStatus | null;
  /** Tipos MIME (alguno de ellos, doc_organize 1.6.0); vacío = todos. */
  mimeTypes: string[];
  /** Subcarpeta de la carpeta de origen, con «/» (3.4.0, doc_organize 2.9.0); «» = toda la carpeta. */
  subfolder: string;
  /** Solo los convertidos a medias (3.19.0, doc_organize 3.6.0). */
  partialOnly: boolean;
}

export type DocumentSort = SortOf<'/api/v1/projects/{project_id}/documents'>;

/** Una página de los documentos de la caché (paginados en servidor: 100 000 documentos por proyecto), con su orden. */
export function useDocuments(projectId: number, filters: DocumentFilters, page: ListParams<DocumentSort>) {
  return useQuery({
    queryKey: ['projects', projectId, 'documents', filters, page],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/documents', {
          params: {
            path: { project_id: projectId },
            query: {
              limit: page.limit,
              offset: page.offset,
              ...(page.sort ? { sort: page.sort, order: page.order } : {}),
              ...(filters.partialOnly ? { partial: true } : {}),
              search: filters.search || null,
              folder: filters.folder,
              conversion_status: filters.conversionStatus,
              ...(filters.mimeTypes.length > 0 ? { mime_type: filters.mimeTypes } : {}),
              ...(filters.subfolder ? { subfolder: filters.subfolder } : {}),
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/**
 * Tipos MIME de los documentos con su recuento, para el filtro por tipo (doc_organize 1.6.0, G43): con los mismos
 * filtros que la lista salvo el propio tipo, así el desplegable dice cuántos quedarían al elegir cada uno.
 */
export function useMimeTypes(projectId: number, filters: Omit<DocumentFilters, 'mimeTypes'>) {
  return useQuery({
    queryKey: ['projects', projectId, 'documents', 'mime-types', filters],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/documents/mime-types', {
          params: {
            path: { project_id: projectId },
            query: {
              search: filters.search || null,
              folder: filters.folder,
              conversion_status: filters.conversionStatus,
              ...(filters.subfolder ? { subfolder: filters.subfolder } : {}),
              ...(filters.partialOnly ? { partial: true } : {}),
            },
          },
        }),
      ).items,
    placeholderData: keepPreviousData,
  });
}

export type Subfolder = components['schemas']['SubfolderOut'];

/**
 * Subcarpetas inmediatas de `filters.subfolder` con cuántos documentos cuelgan de cada una (3.4.0), con los demás
 * filtros de la lista. Solo con una carpeta de origen (`enabled`): cada una tiene sus subcarpetas.
 */
export function useSubfolders(projectId: number, filters: DocumentFilters, enabled: boolean) {
  return useQuery({
    queryKey: ['projects', projectId, 'documents', 'subfolders', filters],
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/documents/subfolders', {
          params: {
            path: { project_id: projectId },
            query: {
              folder: filters.folder,
              parent: filters.subfolder,
              search: filters.search || null,
              conversion_status: filters.conversionStatus,
              ...(filters.mimeTypes.length > 0 ? { mime_type: filters.mimeTypes } : {}),
              ...(filters.partialOnly ? { partial: true } : {}),
            },
          },
        }),
      ).items,
    placeholderData: keepPreviousData,
  });
}

/** Filas por página de la lista de documentos incompletos. */
export const INCOMPLETE_PAGE_SIZE = 10;

/** Documentos a los que les faltan páginas, según el último índice de búsqueda (3.19.0). */
export function useIncompleteDocuments(projectId: number, offset: number) {
  return useQuery({
    queryKey: ['projects', projectId, 'documents', 'incomplete', offset],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/documents/incomplete', {
          params: { path: { project_id: projectId }, query: { limit: INCOMPLETE_PAGE_SIZE, offset } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** URL del visor para un fichero de `Conversión/` (imágenes del Markdown y enlaces de descarga). */
export function outputUrl(projectId: number, path: string): string {
  return `/api/v1/projects/${projectId}/outputs?path=${encodeURIComponent(path)}`;
}

/** Contenido de texto (Markdown o JSON) de una salida convertida. */
export function useOutputText(projectId: number, path: string | null) {
  return useQuery({
    queryKey: ['projects', projectId, 'outputs', path],
    enabled: path !== null,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/outputs', {
          params: { path: { project_id: projectId }, query: { path: path ?? '' } },
          parseAs: 'text',
        }),
      ) as unknown as string,
    retry: false,
  });
}

/** Búsqueda de texto completo en el Markdown convertido (todas las palabras). */
export function useContentSearch(projectId: number, q: string, folder: string | null, page: number) {
  return useQuery({
    queryKey: ['projects', projectId, 'search', q, folder, page],
    enabled: q.trim().length > 0,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/search', {
          params: {
            path: { project_id: projectId },
            query: {
              q,
              folder,
              limit: SEARCH_PAGE_SIZE,
              offset: (page - 1) * SEARCH_PAGE_SIZE,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** Fragmento de la búsqueda en trozos de texto normal y coincidencias (nunca HTML). */
export function snippetParts(snippet: string): { text: string; match: boolean }[] {
  const parts: { text: string; match: boolean }[] = [];
  for (const [index, chunk] of snippet.split(MARK_START).entries()) {
    if (index === 0) {
      if (chunk) parts.push({ text: chunk, match: false });
      continue;
    }
    const [match, rest] = chunk.split(MARK_END, 2) as [string, string | undefined];
    parts.push({ text: match, match: true });
    if (rest) parts.push({ text: rest, match: false });
  }
  return parts;
}

/** URL de una imagen referenciada desde un Markdown de `Conversión/`: la API normaliza la referencia (G59). */
export function outputImageUrl(projectId: number, markdown: string, reference: string): string {
  return `/api/v1/projects/${projectId}/outputs/image?md=${encodeURIComponent(markdown)}&ref=${encodeURIComponent(reference)}`;
}

export type OutputAnnotations = components['schemas']['OutputAnnotations'];

/** Descripciones automáticas de imágenes y secciones del JSON del documento (para marcarlas en el visor). */
export function useOutputAnnotations(projectId: number, path: string | null) {
  return useQuery({
    queryKey: ['projects', projectId, 'outputs', 'annotations', path],
    enabled: path !== null,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/outputs/annotations', {
          params: { path: { project_id: projectId }, query: { path: path ?? '' } },
        }),
      ),
    retry: false,
  });
}
