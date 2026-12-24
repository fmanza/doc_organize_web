import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router';

import { useListState } from '../../components/useListState';
import { useAiStatus } from '../admin/useAi';
import { useEnqueueRun, useProject } from '../projects/useProjects';
import { useRun } from '../runs/useRuns';
import {
  type DuplicateReason,
  type GroupOverride,
  type GroupSort,
  GROUPS_PAGE_SIZE,
  type KeepPolicy,
  storedReview,
  storeReview,
  useDuplicateGroups,
  useLastDuplicates,
} from './useDuplicates';

export const DEFAULT_FUZZY = 85;
/** Umbral por defecto de «contenido parecido» (el de doc_organize 2.2). */
export const DEFAULT_SEMANTIC = 0.9;
export const GROUP_SORT: readonly GroupSort[] = ['position', 'reason', 'member_count'];

/** Opciones de una búsqueda nueva y su lanzamiento; al encolarla se abre su ejecución. */
function useDuplicateSearch(projectId: number) {
  const navigate = useNavigate();
  const enqueue = useEnqueueRun(projectId);
  const [fuzzy, setFuzzy] = useState(false);
  const [threshold, setThreshold] = useState<number>(DEFAULT_FUZZY);
  const [content, setContent] = useState(false);
  const [semantic, setSemantic] = useState(false);
  const [semanticThreshold, setSemanticThreshold] = useState<number>(DEFAULT_SEMANTIC);
  const [extraExcluded, setExtraExcluded] = useState<string[]>([]);
  const aiTasks = useAiStatus();
  const dedupReady = aiTasks.data?.dedup === true;
  const submit = () =>
    enqueue.mutate(
      {
        operation: 'dedup_preview',
        fuzzy_threshold: fuzzy ? threshold : null,
        content: content || semantic,
        semantic_threshold: semantic && dedupReady ? semanticThreshold : null,
        ...(extraExcluded.length > 0
          ? { extra_excluded_paths: extraExcluded.map((path) => path.replace(/^\/+|\/+$/g, '')) }
          : {}),
      },
      { onSuccess: (run) => void navigate(`/runs/${run.id}`) },
    );
  return {
    enqueue,
    fuzzy,
    setFuzzy,
    threshold,
    setThreshold,
    content,
    setContent,
    semantic,
    setSemantic,
    semanticThreshold,
    setSemanticThreshold,
    extraExcluded,
    setExtraExcluded,
    dedupReady,
    submit,
  };
}

export type DuplicateSearch = ReturnType<typeof useDuplicateSearch>;

/** Datos de la página de duplicados: proyecto, última búsqueda, grupos que se revisan y decisiones tomadas. */
export function useDuplicatesPage(projectId: number) {
  const [params] = useSearchParams();
  const project = useProject(projectId);
  const last = useLastDuplicates(projectId);
  const search = useDuplicateSearch(projectId);
  const [reason, setReason] = useState<DuplicateReason | null>(null);
  const list = useListState(GROUP_SORT, '', GROUPS_PAGE_SIZE);

  const runId = params.get('run') ?? last.data?.preview?.id ?? null;
  // Decisiones de la búsqueda que se revisa: guardadas en la pestaña y nuevas al cambiar de búsqueda.
  const [review, setReview] = useState(() => ({ runId, ...storedReview(runId) }));
  if (review.runId !== runId) {
    setReview({ runId, ...storedReview(runId) });
  }
  const { policy, overrides } = review;
  const updateReview = (change: Partial<{ policy: KeepPolicy; overrides: Record<string, GroupOverride> }>) =>
    setReview((current) => {
      const next = { ...current, ...change };
      if (next.runId) storeReview(next.runId, { policy: next.policy, overrides: next.overrides });
      return next;
    });
  const override = (groupId: string, change: GroupOverride) =>
    updateReview({ overrides: { ...overrides, [groupId]: { ...overrides[groupId], ...change } } });
  const preview = useRun(runId);
  const groups = useDuplicateGroups(runId, reason, list.query);

  return {
    project,
    last,
    search,
    reason,
    filterReason: (value: DuplicateReason | null) => {
      setReason(value);
      list.paging.setPage(1, true);
    },
    list,
    runId,
    policy,
    overrides,
    updateReview,
    override,
    preview,
    groups,
  };
}
