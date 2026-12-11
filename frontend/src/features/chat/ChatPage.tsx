import {
  Alert,
  Anchor,
  Badge,
  Button,
  Card,
  Center,
  Grid,
  Group,
  Loader,
  Pagination,
  Stack,
  Text,
  Title,
  VisuallyHidden,
} from '@mantine/core';
import { useQueryClient } from '@tanstack/react-query';
import { type ReactNode, useEffect, useId, useRef, useState } from 'react';
import { type TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Link, useParams, useSearchParams } from 'react-router';

import { ApiError, isApiError, type Problem } from '../../api/client';
import { ErrorAlert } from '../../components/ErrorAlert';
import { formatDateTime } from '../../components/format';
import { problemTitle } from '../../components/problem';
import { useProject } from '../projects/useProjects';
import { useCancelRun, useRunEvents } from '../runs/useRuns';
import { aiState, aiStateLabel } from './aiExport';
import { AiTurnResult } from './AiTurnResult';
import { AnalysisDialog } from './AnalysisDialog';
import { ConversationList } from './ConversationList';
import { TurnComposer } from './TurnComposer';
import { TurnResult } from './TurnResult';
import {
  type ChatScope,
  DEFAULT_SCOPE,
  isAiActive,
  isAiOperation,
  newClientTurnId,
  useCreateAnalysis,
  type Turn,
  TURN_PAGE,
  type TurnCreate,
  turnsKey,
  useConversation,
  useConversations,
  useCreateTurn,
  useScopeOptions,
  useTurnDraft,
  useTurns,
} from './useChat';

/** Operaciones con IA que dejan borrador mientras se escriben (fase 15, iteraciones 2 y 3). */
const STREAMED_OPERATIONS: ReadonlySet<string> = new Set(['answer', 'summarize', 'compare']);

/** Resumen del ámbito de un turno para su cabecera («Contexto · vigentes · 2 filtros»). */
function scopeSummary(t: TFunction, scope: Partial<ChatScope>) {
  const filters =
    (scope.folders?.length ?? 0) +
    (scope.domains?.length ?? 0) +
    (scope.material_types?.length ?? 0) +
    (scope.axes?.length ?? 0);
  return [
    scope.corpus === 'all' ? t('chat.scope.all') : t('chat.scope.context'),
    scope.versions === 'all' ? t('chat.scope.historical') : t('chat.scope.current'),
    ...(filters ? [t('chat.scope.filters', { count: filters })] : []),
  ].join(' · ');
}

/** Nombre corto de un documento (la ruta sin carpetas). */
function fileName(path: string | null | undefined): string {
  return (path ?? '').split('/').pop() ?? '';
}

/** Asistente con que se hizo el turno, tal como lo guarda el servidor (`request.assistant`). */
interface UsedAssistant {
  ref: string;
  name: string;
  version: number;
  variables?: Record<string, string>;
}

function usedAssistant(turn: Turn): UsedAssistant | null {
  const value = (turn.request as { assistant?: UsedAssistant | null }).assistant;
  return value && typeof value.ref === 'string' ? value : null;
}

function TurnHeader({ turn }: { turn: Turn }) {
  const { t } = useTranslation();
  const request = turn.request as Partial<TurnCreate> & { scope?: Partial<ChatScope> };
  const assistant = usedAssistant(turn);
  const what =
    turn.operation === 'search' || turn.operation === 'answer'
      ? `«${request.text ?? ''}»`
      : turn.operation === 'summarize'
        ? fileName(request.output)
        : turn.operation === 'compare'
          ? (request.outputs ?? []).map(fileName).join(' ↔ ')
          : turn.operation === 'count'
            ? t(`chat.groupBy.${request.group_by ?? 'domain'}`)
            : [t(`chat.listFilter.${request.list_filter ?? 'all'}`), request.list_value]
                .filter(Boolean)
                .join(': ');
  return (
    <Group justify="space-between" gap="xs" wrap="wrap">
      <Group gap="xs">
        <Badge variant="light">{t(`chat.operation.${turn.operation}`)}</Badge>
        {assistant && (
          <Badge variant="outline" color="grape">
            {t('chat.assistant.used', { name: assistant.name, version: assistant.version })}
          </Badge>
        )}
        <Text fw={600} style={{ wordBreak: 'break-word' }}>
          {what}
        </Text>
      </Group>
      <Text size="xs" c="dimmed">
        {scopeSummary(t, request.scope ?? {})} · {formatDateTime(turn.created_at)}
      </Text>
    </Group>
  );
}

/** Error al enviar un turno: los del modo IA con su explicación y la acción disponible (§10). */
function TurnError({ error, operation }: { error: unknown; operation: TurnCreate['operation'] | undefined }) {
  const { t } = useTranslation();
  if (error instanceof ApiError) {
    const { code } = error.problem;
    const title = problemTitle(error.problem, t);
    if (code === 'chat_turn_conflict') {
      return (
        <Alert color="yellow" role="alert" title={title}>
          {t('chat.ai.errors.chat_turn_conflict')}
        </Alert>
      );
    }
    if (error.status === 422 && operation === 'compare') {
      return (
        <Alert color="yellow" role="alert" title={title}>
          {t('chat.composer.sameDocument')}
        </Alert>
      );
    }
    if (code === 'chat_ai_disabled') {
      const reason = (error.problem as Problem & { reason?: string }).reason;
      return (
        <Alert color="orange" role="alert" title={title}>
          {reason === 'not_classified'
            ? t('chat.ai.reason.not_classified')
            : reason === 'external_not_allowed'
              ? t('chat.ai.reason.external_not_allowed')
              : reason === 'local_only_folder'
                ? t('chat.ai.reason.local_only_folder')
                : t('chat.ai.reason.not_configured')}
        </Alert>
      );
    }
    if (code === 'chat_turn_active' || code === 'chat_ai_busy' || code === 'chat_document_not_found') {
      return (
        <Alert color="yellow" role="alert" title={title}>
          {code === 'chat_turn_active'
            ? t('chat.ai.errors.chat_turn_active')
            : code === 'chat_ai_busy'
              ? t('chat.ai.errors.chat_ai_busy')
              : t('chat.ai.errors.chat_document_not_found')}
        </Alert>
      );
    }
  }
  return <ErrorAlert error={error} />;
}

/** Cuerpo de un turno ya guardado a partir de su petición (para reintentar con un `client_turn_id` nuevo). */
function retryBody(turn: Turn): Omit<TurnCreate, 'client_turn_id'> {
  const request = turn.request as Partial<TurnCreate>;
  const assistant = usedAssistant(turn);
  return {
    ...(assistant
      ? {
          assistant: { ref: assistant.ref, version: assistant.version, variables: assistant.variables ?? {} },
        }
      : {}),
    operation: turn.operation === 'analyze' ? 'answer' : turn.operation,
    scope: request.scope ?? DEFAULT_SCOPE,
    text: request.text || null,
    output: request.output ?? null,
    outputs: request.outputs ?? null,
    search_mode: 'auto',
    include_hidden: false,
    group_by: 'domain',
    list_filter: 'all',
  };
}

/**
 * Tarjeta de un turno (`article`, enfocable por programa). Al terminar un turno con IA el foco no se mueve solo, salvo
 * para no perderlo: si el usuario pidió «Detener», o si el foco estaba dentro y su botón desaparece, pasa a la propia
 * tarjeta (WCAG 2.4.3).
 */
function TurnCard({
  label,
  active,
  focusWhenDone,
  header,
  collapsed,
  onToggle,
  children,
}: {
  label: string;
  active: boolean;
  focusWhenDone: boolean;
  header: ReactNode;
  collapsed: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const bodyId = useId();
  const ref = useRef<HTMLElement>(null);
  const focusInside = useRef(false);
  const wasActive = useRef(active);
  useEffect(() => {
    const node = ref.current;
    if (wasActive.current && !active && node) {
      const lost = document.activeElement === null || document.activeElement === document.body;
      if (focusWhenDone || (focusInside.current && lost)) {
        node.focus();
      }
    }
    wasActive.current = active;
  }, [active, focusWhenDone]);
  return (
    <Card
      withBorder
      ref={ref}
      component="article"
      tabIndex={-1}
      aria-label={label}
      aria-busy={active || undefined}
      onFocus={() => {
        focusInside.current = true;
      }}
      onBlur={(event) => {
        focusInside.current = ref.current?.contains(event.relatedTarget as Node | null) ?? false;
      }}
    >
      <Stack gap="xs">
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <div style={{ flex: 1, minWidth: 0 }}>{header}</div>
          <Button
            variant="subtle"
            size="compact-xs"
            aria-expanded={!collapsed}
            aria-controls={bodyId}
            onClick={onToggle}
          >
            {collapsed ? t('chat.turn.expand') : t('chat.turn.collapse')}
          </Button>
        </Group>
        <div id={bodyId} hidden={collapsed}>
          {children}
        </div>
      </Stack>
    </Card>
  );
}

function Conversation({ projectId, conversationId }: { projectId: number; conversationId: number }) {
  const { t } = useTranslation();
  const conversation = useConversation(projectId, conversationId);
  const options = useScopeOptions(projectId);
  const [page, setPage] = useState(1);
  const turns = useTurns(projectId, conversationId, page);
  const create = useCreateTurn(projectId, conversationId);
  const reanalyze = useCreateAnalysis(projectId, conversationId);
  const [analysisOpen, setAnalysisOpen] = useState(false);
  // Mientras el usuario no lo cambie, el ámbito es el del último turno: al abrir una conversación la interfaz nunca
  // cambia el ámbito por su cuenta.
  const [chosenScope, setScope] = useState<ChatScope | null>(null);
  const lastScope = turns.data?.items.at(-1)?.request.scope as Partial<ChatScope> | undefined;
  const scope: ChatScope = chosenScope ?? { ...DEFAULT_SCOPE, ...lastScope };
  // Turno enviado sin respuesta: un reintento con el mismo cuerpo reutiliza su id (el servidor no lo repite).
  const [pending, setPending] = useState<{ id: string; body: string } | null>(null);
  const [done, setDone] = useState(false);
  const queryClient = useQueryClient();
  // Turno con IA en curso (como mucho uno por conversación): su progreso llega por el SSE de su run.
  const activeAi = turns.data?.items.find(isAiActive);
  const { progress } = useRunEvents(activeAi?.run_id ?? '', Boolean(activeAi?.run_id), true);
  // Con `chat_ai_stream`, lo que lleva escrito una respuesta, un resumen o una comparación en marcha (sin verificar).
  const streaming =
    Boolean(options.data?.ai?.stream) &&
    activeAi !== undefined &&
    STREAMED_OPERATIONS.has(activeAi.operation) &&
    activeAi.state === 'running';
  const draft = useTurnDraft(projectId, conversationId, activeAi?.id ?? null, streaming);
  const cancel = useCancelRun();
  // Turno con IA cuyos cambios de estado se anuncian: el último enviado o el que está en curso al abrir.
  const [watchedId, setWatchedId] = useState<number | null>(null);
  // Turno cuyo «Detener» pidió el usuario (al terminar, el foco pasa a su tarjeta) y turno que se está reintentando.
  const [stoppedId, setStoppedId] = useState<number | null>(null);
  const [retryingId, setRetryingId] = useState<number | null>(null);
  const watched = turns.data?.items.find((item) => item.id === (watchedId ?? activeAi?.id));
  // Tarjetas contraídas (solo en esta vista; un turno en curso no se contrae para no ocultar su progreso).
  const [collapsedIds, setCollapsedIds] = useState<ReadonlySet<number>>(new Set());
  const toggle = (id: number) =>
    setCollapsedIds((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const pageIds = (turns.data?.items ?? []).map((item) => item.id);
  const allCollapsed = pageIds.length > 0 && pageIds.every((id) => collapsedIds.has(id));

  if (conversation.isError) {
    return isApiError(conversation.error, 404) ? (
      <Alert color="gray">{t('chat.conversations.missing')}</Alert>
    ) : (
      <ErrorAlert error={conversation.error} />
    );
  }
  const total = turns.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / TURN_PAGE));
  const status = create.isPending
    ? t('chat.status.running')
    : create.isError
      ? t('chat.status.error')
      : watched
        ? t('chat.ai.announce', {
            state: aiStateLabel(
              t,
              aiState(watched, watched.id === activeAi?.id ? (progress?.phase ?? null) : null),
            ),
          })
        : done
          ? t('chat.status.done')
          : '';

  const send = (body: Omit<TurnCreate, 'client_turn_id'>, clientTurnId: string) => {
    setDone(false);
    create.mutate(
      { ...body, client_turn_id: clientTurnId },
      {
        onError: (error) => {
          // El id ya era de un turno del otro modo: el siguiente envío lleva uno nuevo.
          if (isApiError(error, 409) && error.problem.code === 'chat_turn_conflict') setPending(null);
        },
        onSuccess: (created) => {
          setPending(null);
          if (isAiOperation(created.operation)) {
            setWatchedId(created.id);
          } else {
            setWatchedId(null);
            setDone(true);
          }
          setPage(Math.max(1, Math.ceil((total + 1) / TURN_PAGE)));
        },
      },
    );
  };
  const submit = (body: Omit<TurnCreate, 'client_turn_id'>) => {
    const key = JSON.stringify(body);
    const clientTurnId = pending?.body === key ? pending.id : newClientTurnId();
    setPending({ id: clientTurnId, body: key });
    setRetryingId(null);
    send(body, clientTurnId);
  };
  // Reintentar es otra petición: siempre con un id nuevo.
  const retry = (turn: Turn) => {
    setPending(null);
    setRetryingId(turn.id);
    if (turn.operation === 'analyze') {
      // Un análisis se repite con su petición y su ámbito; el servidor vuelve a comprobar los topes.
      const request = turn.request as { text?: string; scope?: ChatScope; whole_scope?: boolean };
      reanalyze.mutate(
        {
          text: request.text ?? '',
          scope: request.scope ?? DEFAULT_SCOPE,
          whole_scope: Boolean(request.whole_scope),
          client_turn_id: newClientTurnId(),
        },
        { onSuccess: (created) => setWatchedId(created.id) },
      );
      return;
    }
    send(retryBody(turn), newClientTurnId());
  };
  const refreshTurns = () =>
    void queryClient.invalidateQueries({ queryKey: turnsKey(projectId, conversationId) });
  const stop = (turn: Turn) => {
    if (!turn.run_id) return;
    setWatchedId(turn.id);
    setStoppedId(turn.id);
    cancel.mutate(turn.run_id, {
      onSuccess: refreshTurns,
      onError: (error) => {
        refreshTurns();
        // 409: el run ya había terminado; el historial refrescado lo dice, no es un error que mostrar.
        if (isApiError(error, 409)) cancel.reset();
      },
    });
  };

  return (
    <Stack>
      <Title order={3}>{conversation.data?.title ?? ''}</Title>
      {/* Anuncia las transiciones de estado; el cuerpo de los resultados no es una región viva. */}
      <VisuallyHidden role="status">{status}</VisuallyHidden>
      {options.data?.index_status === 'missing' && (
        <Alert color="gray">
          {t('chat.index.missing')}{' '}
          <Anchor component={Link} to={`/projects/${projectId}/search`}>
            {t('chat.index.update')}
          </Anchor>
        </Alert>
      )}
      {options.data?.updating && <Alert color="blue">{t('chat.index.updating')}</Alert>}
      {options.data && !options.data.has_context && <Alert color="gray">{t('chat.scope.noContext')}</Alert>}
      {turns.isError && <ErrorAlert error={turns.error} />}
      <Group justify="space-between" wrap="wrap">
        {pages > 1 ? <Pagination size="sm" total={pages} value={page} onChange={setPage} /> : <span />}
        {pageIds.length > 1 && (
          <Button
            variant="default"
            size="xs"
            onClick={() => setCollapsedIds(allCollapsed ? new Set() : new Set(pageIds))}
          >
            {allCollapsed ? t('chat.turn.expandAll') : t('chat.turn.collapseAll')}
          </Button>
        )}
      </Group>
      {turns.data?.items.length === 0 && !create.isPending && <Text c="dimmed">{t('chat.turn.empty')}</Text>}
      {turns.data?.items.map((turn) => (
        <TurnCard
          key={turn.id}
          label={t('chat.turn.label', { seq: turn.seq })}
          active={isAiActive(turn)}
          focusWhenDone={turn.id === stoppedId}
          collapsed={collapsedIds.has(turn.id) && !isAiActive(turn)}
          onToggle={() => toggle(turn.id)}
          header={
            <Stack gap={4}>
              {turn.scope_changed && (
                <Badge color="orange" variant="light">
                  {t('chat.scope.changed')}
                </Badge>
              )}
              <TurnHeader turn={turn} />
            </Stack>
          }
        >
          <Stack gap="xs">
            {turn.mode === 'ai' ? (
              <AiTurnResult
                projectId={projectId}
                turn={turn}
                progress={turn.id === activeAi?.id ? progress : null}
                draft={streaming && turn.id === activeAi?.id ? (draft.data?.claims ?? []) : []}
                stopping={cancel.isPending && cancel.variables === turn.run_id}
                onStop={stop}
                onRetry={retry}
                retrying={create.isPending && retryingId === turn.id}
              />
            ) : (
              <TurnResult projectId={projectId} conversationId={conversationId} turn={turn} />
            )}
          </Stack>
        </TurnCard>
      ))}
      {create.isPending && (
        <Card withBorder aria-busy="true">
          <Group gap="xs">
            <Loader size="sm" aria-hidden="true" />
            <Text size="sm">{t('chat.status.running')}</Text>
          </Group>
        </Card>
      )}
      {create.isError && <TurnError error={create.error} operation={create.variables?.operation} />}
      {cancel.isError && <ErrorAlert error={cancel.error} />}
      {reanalyze.isError && <ErrorAlert error={reanalyze.error} />}
      {options.data?.ai?.available && options.data.ai.analysis_enabled && (
        <Group justify="flex-end">
          <Button variant="default" onClick={() => setAnalysisOpen(true)} disabled={activeAi !== undefined}>
            {t('chat.analysis.open')}
          </Button>
        </Group>
      )}
      <AnalysisDialog
        projectId={projectId}
        conversationId={conversationId}
        scope={scope}
        opened={analysisOpen}
        onClose={() => setAnalysisOpen(false)}
        onLaunched={(turn) => {
          setWatchedId(turn.id);
          setPage(Math.max(1, Math.ceil(((turns.data?.total ?? 0) + 1) / TURN_PAGE)));
        }}
        newClientTurnId={newClientTurnId}
      />
      <Card withBorder>
        <TurnComposer
          projectId={projectId}
          options={options.data}
          scope={scope}
          onScopeChange={setScope}
          pending={create.isPending}
          aiBusy={activeAi !== undefined}
          onSubmit={submit}
        />
      </Card>
    </Stack>
  );
}

/**
 * Chat documental: conversaciones privadas con búsquedas, recuentos y listados sobre el contexto organizado del
 * proyecto (modo «Buscar sin IA», fase 12) y respuestas con IA citadas (fase 13), que se encolan como runs.
 */
export function ChatPage() {
  const { t } = useTranslation();
  const projectId = Number(useParams().projectId);
  const project = useProject(projectId);
  const [params, setParams] = useSearchParams();
  const raw = Number(params.get('c'));
  const selected = Number.isInteger(raw) && raw > 0 ? raw : null;
  const conversations = useConversations(projectId, '', 1);
  const select = (id: number | null) => setParams(id === null ? {} : { c: String(id) });

  if (project.isPending) {
    return (
      <Center>
        <Loader aria-label={t('common.loading')} />
      </Center>
    );
  }
  if (project.isError) {
    return <ErrorAlert error={project.error} />;
  }
  if (isApiError(conversations.error, 403) && conversations.error.problem.code === 'chat_disabled') {
    return (
      <Stack>
        <Title order={2}>{t('chat.title')}</Title>
        <Alert color="gray">{t('chat.disabled')}</Alert>
      </Stack>
    );
  }
  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>{t('chat.title')}</Title>
        <Anchor component={Link} to={`/projects/${projectId}/assistants`}>
          {t('chat.assistant.manage')}
        </Anchor>
      </Group>
      <Grid>
        <Grid.Col span={{ base: 12, md: 3 }}>
          <ConversationList projectId={projectId} selected={selected} onSelect={select} />
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 9 }}>
          {selected === null ? (
            <Text c="dimmed">{t('chat.conversations.choose')}</Text>
          ) : (
            <Conversation key={selected} projectId={projectId} conversationId={selected} />
          )}
        </Grid.Col>
      </Grid>
    </Stack>
  );
}
