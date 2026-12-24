import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import type { ListParams, SortOf } from '../../api/listing';
import { api, ensureOk, unwrap } from '../../api/client';
import type { components } from '../../api/schema';

export type ProjectOut = components['schemas']['ProjectOut'];
export type ProjectCreate = components['schemas']['ProjectCreate'];
export type ProjectUpdate = components['schemas']['ProjectUpdate'];
export type MemberOut = components['schemas']['MemberOut'];
export type MemberRole = MemberOut['role'];
export type UserBrief = components['schemas']['UserBrief'];
export type RunRequest =
  | components['schemas']['NoopParams']
  | components['schemas']['HistoryClearParams']
  | components['schemas']['ProjectMoveParams']
  | components['schemas']['ProjectDeleteParams']
  | components['schemas']['ScanParams']
  | components['schemas']['ExportZipParams']
  | components['schemas']['ExportXlsxParams']
  | components['schemas']['ExportSiteParams']
  | components['schemas']['ExportAiBundleParams']
  | components['schemas']['SearchIndexParams']
  | components['schemas']['DedupPreviewParams']
  | components['schemas']['DedupApplyParams']
  | components['schemas']['ContextBuildParams']
  | components['schemas']['ContextDeleteParams']
  | components['schemas']['TaxonomyDraftParams']
  | components['schemas']['ContextEvaluateParams']
  | components['schemas']['ContextDryRunParams']
  | components['schemas']['TaxonomyAgentParams']
  | components['schemas']['TaxonomyCheckParams']
  | components['schemas']['ContextReviewAgentParams']
  | components['schemas']['ContextAuditParams']
  | components['schemas']['ContextKeywordCompareParams'];

/** Lanzar la prueba del motor con sus valores por defecto (el cliente generado exige todos los campos). */
export const NOOP_RUN: RunRequest = { operation: 'noop', steps: 5, step_seconds: 1, fail_at_step: null };

export const ROLE_RANK: Record<MemberRole, number> = { viewer: 1, editor: 2, owner: 3 };

export function canDo(project: Pick<ProjectOut, 'role'>, minRole: MemberRole): boolean {
  return ROLE_RANK[project.role] >= ROLE_RANK[minRole];
}

export type ProjectSort = SortOf<'/api/v1/projects'>;

export function useProjects(query: ListParams<ProjectSort>) {
  return useQuery({
    queryKey: ['projects', 'list', query],
    queryFn: async () => unwrap(await api.GET('/api/v1/projects', { params: { query } })),
    placeholderData: keepPreviousData,
  });
}

export function useProject(id: number) {
  return useQuery({
    queryKey: ['projects', id],
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/projects/{project_id}', { params: { path: { project_id: id } } })),
    refetchInterval: (query) => (query.state.data?.active_run ? 5_000 : false),
  });
}

function useInvalidateProjects() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ['projects'] }),
      queryClient.invalidateQueries({ queryKey: ['runs', 'list'] }),
    ]);
}

export function useCreateProject() {
  const invalidate = useInvalidateProjects();
  return useMutation({
    mutationFn: async (body: ProjectCreate) => unwrap(await api.POST('/api/v1/projects', { body })),
    onSuccess: invalidate,
  });
}

export function useUpdateProject(id: number) {
  const invalidate = useInvalidateProjects();
  return useMutation({
    mutationFn: async (body: ProjectUpdate) =>
      unwrap(
        await api.PATCH('/api/v1/projects/{project_id}', { params: { path: { project_id: id } }, body }),
      ),
    onSuccess: invalidate,
  });
}

/** Ajustes de IA del proyecto (W4): redacción de credenciales; propietario o editor con destino `rw`. */
export function useUpdateProjectAi(id: number) {
  const invalidate = useInvalidateProjects();
  return useMutation({
    mutationFn: async (body: components['schemas']['ProjectAiSettingsIn']) =>
      unwrap(
        await api.PUT('/api/v1/projects/{project_id}/ai-settings', {
          params: { path: { project_id: id } },
          body,
        }),
      ),
    onSuccess: invalidate,
  });
}

/**
 * Destino de la IA del chat (ADR-020): «Admite modelos externos» (solo un admin de instancia) y «Carpetas sin IA
 * externa» (solo el propietario). Ausente = no se toca.
 */
export function useSetProjectChatAi(id: number) {
  const invalidate = useInvalidateProjects();
  return useMutation({
    mutationFn: async (body: components['schemas']['ProjectChatAiIn']) =>
      unwrap(
        await api.PUT('/api/v1/projects/{project_id}/chat-ai', {
          params: { path: { project_id: id } },
          body,
        }),
      ),
    onSuccess: invalidate,
  });
}

export type ProjectExclusions = components['schemas']['ProjectExclusionsOut'];
export type ProjectExclusionsUpdate = components['schemas']['ProjectExclusionsUpdate'];

/** Exclusiones del proyecto (2.7, ADR-017): las ve cualquier miembro. */
export function useProjectExclusions(projectId: number) {
  return useQuery({
    queryKey: ['project-exclusions', projectId],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/exclusions', {
          params: { path: { project_id: projectId } },
        }),
      ),
  });
}

/** Cambia las exclusiones del proyecto (solo el propietario). */
export function useSetProjectExclusions(projectId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: ProjectExclusionsUpdate) =>
      unwrap(
        await api.PUT('/api/v1/projects/{project_id}/exclusions', {
          params: { path: { project_id: projectId } },
          body,
        }),
      ),
    onSuccess: (data) => {
      queryClient.setQueryData(['project-exclusions', projectId], data);
      void queryClient.invalidateQueries({ queryKey: ['projects', projectId, 'duplicates', 'last'] });
    },
  });
}

export function useEnqueueRun(projectId: number) {
  const invalidate = useInvalidateProjects();
  return useMutation({
    mutationFn: async (body: RunRequest) =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/runs', {
          params: { path: { project_id: projectId } },
          body,
        }),
      ),
    onSuccess: invalidate,
  });
}

// --- miembros ------------------------------------------------------------------------------------------------------

export function useMembers(projectId: number) {
  return useQuery({
    queryKey: ['projects', projectId, 'members'],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/members', {
          params: { path: { project_id: projectId } },
        }),
      ),
  });
}

function useInvalidateMembers(projectId: number) {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: ['projects', projectId, 'members'] });
}

export function useAddMember(projectId: number) {
  const invalidate = useInvalidateMembers(projectId);
  return useMutation({
    mutationFn: async (body: { user_id: number; role: MemberRole }) =>
      unwrap(
        await api.POST('/api/v1/projects/{project_id}/members', {
          params: { path: { project_id: projectId } },
          body,
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useUpdateMember(projectId: number) {
  const invalidate = useInvalidateMembers(projectId);
  return useMutation({
    mutationFn: async ({ userId, role }: { userId: number; role: MemberRole }) =>
      unwrap(
        await api.PATCH('/api/v1/projects/{project_id}/members/{user_id}', {
          params: { path: { project_id: projectId, user_id: userId } },
          body: { role },
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useRemoveMember(projectId: number) {
  const invalidate = useInvalidateMembers(projectId);
  return useMutation({
    mutationFn: async (userId: number) =>
      ensureOk(
        await api.DELETE('/api/v1/projects/{project_id}/members/{user_id}', {
          params: { path: { project_id: projectId, user_id: userId } },
        }),
      ),
    onSuccess: invalidate,
  });
}

/** Usuarios activos que empiezan por `q` (al menos 2 caracteres), para invitar. */
export function useUserLookup(q: string) {
  const term = q.trim();
  return useQuery({
    queryKey: ['users', 'lookup', term],
    enabled: term.length >= 2,
    queryFn: async () => unwrap(await api.GET('/api/v1/users/lookup', { params: { query: { q: term } } })),
    placeholderData: keepPreviousData,
  });
}
