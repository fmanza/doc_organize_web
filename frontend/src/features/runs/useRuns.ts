import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';

import type { ListParams, SortOf } from '../../api/listing';
import { api, unwrap } from '../../api/client';
import type { components, operations } from '../../api/schema';

export type RunOut = components['schemas']['RunOut'];
export type RunStatus = RunOut['status'];
export type Operation = RunOut['operation'];
/** El run de una operación, con sus `params` y su `result` tipados (3.0). */
export type RunOf<Op extends Operation> = Extract<RunOut, { operation: Op }>;
export type RunProgress = components['schemas']['RunProgress'];
export type RunFilters = NonNullable<operations['list_runs_api_v1_runs_get']['parameters']['query']>;

export const ACTIVE_STATUSES: readonly RunStatus[] = ['queued', 'running'];

export function isActive(run: Pick<RunOut, 'status'>): boolean {
  return ACTIVE_STATUSES.includes(run.status);
}

/** Si `run` es de la operación `operation` (estrecha la unión `RunOut`). */
export function isOperation<Op extends Operation>(run: RunOut, operation: Op): run is RunOf<Op> {
  return run.operation === operation;
}

/** Si el run es una vista previa (`dry_run`), en las operaciones que la tienen. */
export function isPreview(run: RunOut): boolean {
  return 'dry_run' in run.params && run.params.dry_run === true;
}

/** Historial paginado; se refresca cada 5 s mientras alguna ejecución de la página siga activa. */
export type RunSort = SortOf<'/api/v1/runs'>;

export function useRuns(
  filters: Omit<RunFilters, 'limit' | 'offset' | 'q' | 'sort' | 'order'>,
  list: ListParams<RunSort>,
) {
  return useQuery({
    queryKey: ['runs', 'list', filters, list],
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/runs', { params: { query: { ...filters, ...list } } })),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.items.some(isActive) ? 5_000 : false),
  });
}

/** Un run; mientras está activo se vuelve a pedir (respaldo del SSE, que actualiza la caché al instante). */
export function useRun(runId: string | null, pollMs = 5_000) {
  return useQuery({
    queryKey: ['runs', runId],
    enabled: runId !== null,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/runs/{run_id}', { params: { path: { run_id: runId ?? '' } } })),
    refetchInterval: (query) => (query.state.data && isActive(query.state.data) ? pollMs : false),
  });
}

export function useCancelRun() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (runId: string) =>
      unwrap(await api.POST('/api/v1/runs/{run_id}/cancel', { params: { path: { run_id: runId } } })),
    onSuccess: (run) => {
      queryClient.setQueryData(['runs', run.id], run);
      return queryClient.invalidateQueries({ queryKey: ['runs', 'list'] });
    },
  });
}

export interface RunLogEntry {
  /** Número del evento en el SSE: solo crece dentro de cada run. */
  id: number;
  level: string;
  message: string;
  ts: string;
}

/** Avisos en vivo que se guardan en memoria: un run largo deja decenas de miles. */
export const LOG_KEPT = 1000;

export interface LiveRun {
  runId: string;
  progress: RunProgress | null;
  /** Los últimos `LOG_KEPT` avisos, del más antiguo al más reciente. */
  log: RunLogEntry[];
  /** Si ya se han descartado avisos antiguos. */
  logTrimmed: boolean;
}

function emptyLive(runId: string): LiveRun {
  return { runId, progress: null, log: [], logTrimmed: false };
}

/** Cada cuánto se pintan los avisos recibidos: al abrir un run largo llegan miles seguidos. */
export const LOG_FLUSH_MS = 100;

/**
 * Añade avisos. Al reconectar, el servidor puede reenviar líneas ya vistas: como su número solo crece, basta con
 * descartar lo que no sea mayor que el último, sin recorrer las anteriores.
 */
export function appendLog(live: LiveRun, entries: readonly RunLogEntry[]): LiveRun {
  let last = live.log.at(-1)?.id ?? 0;
  const fresh = entries.filter(({ id }) => {
    const isNew = id > last;
    if (isNew) {
      last = id;
    }
    return isNew;
  });
  if (fresh.length === 0) {
    return live;
  }
  const log = [...live.log, ...fresh];
  return { ...live, log: log.slice(-LOG_KEPT), logTrimmed: live.logTrimmed || log.length > LOG_KEPT };
}

/**
 * Progreso en vivo por SSE (ADR-008). `EventSource` envía la cookie de sesión (mismo origen) y, si la conexión se
 * corta, reconecta solo con `Last-Event-ID`. Cada `status`/`artifact` refresca el run; `end` cierra la conexión.
 *
 * También se abre para runs terminados: el servidor reenvía los avisos (`log`) y `end`, y se cierra. Con `active`
 * falso, un error de conexión cierra en lugar de reintentar.
 */
export function useRunEvents(runId: string, enabled: boolean, active: boolean) {
  const queryClient = useQueryClient();
  const [state, setState] = useState(() => emptyLive(runId));
  const activeRef = useRef(active);
  useEffect(() => {
    activeRef.current = active;
  }, [active]);
  // Al pasar a otro run (misma página, otra ruta) se descarta lo recibido del anterior.
  const current = state.runId === runId ? state : emptyLive(runId);

  useEffect(() => {
    if (!enabled || typeof EventSource === 'undefined') {
      return undefined;
    }
    const source = new EventSource(`/api/v1/runs/${encodeURIComponent(runId)}/events`);
    // La numeración empieza de nuevo en cada run: lo recibido del anterior no se puede mezclar.
    const update = (change: (live: LiveRun) => LiveRun) =>
      setState((previous) => change(previous.runId === runId ? previous : emptyLive(runId)));
    let pending: RunLogEntry[] = [];
    let flushTimer: ReturnType<typeof setTimeout> | undefined;
    const flushLog = () => {
      const received = pending;
      pending = [];
      flushTimer = undefined;
      update((live) => appendLog(live, received));
    };
    const refresh = () => {
      void queryClient.invalidateQueries({ queryKey: ['runs', runId] });
    };
    source.addEventListener('progress', (event) => {
      const progress = JSON.parse((event as MessageEvent<string>).data) as RunProgress;
      update((live) => ({ ...live, progress }));
    });
    source.addEventListener('log', (event) => {
      const message = event as MessageEvent<string>;
      const data = JSON.parse(message.data) as { level: string; message: string; ts: string };
      pending.push({ ...data, id: Number(message.lastEventId) });
      flushTimer ??= setTimeout(flushLog, LOG_FLUSH_MS);
    });
    source.addEventListener('error', () => {
      if (!activeRef.current) {
        source.close();
      }
    });
    source.addEventListener('status', refresh);
    source.addEventListener('artifact', refresh);
    source.addEventListener('end', () => {
      refresh();
      // Al terminar cambian el proyecto (`active_run`), sus carpetas escaneadas y los errores de escaneo.
      void queryClient.invalidateQueries({ queryKey: ['runs', 'list'] });
      void queryClient.invalidateQueries({ queryKey: ['projects'] });
      void queryClient.invalidateQueries({ queryKey: ['scan-errors'] });
      source.close();
    });
    return () => {
      clearTimeout(flushTimer);
      source.close();
    };
  }, [runId, enabled, queryClient]);

  return { progress: current.progress, log: current.log, logTrimmed: current.logTrimmed };
}

export function artifactUrl(runId: string, artifactId: number): string {
  return `/api/v1/runs/${encodeURIComponent(runId)}/artifacts/${artifactId}`;
}
