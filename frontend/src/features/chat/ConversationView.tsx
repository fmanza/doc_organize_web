import {
  Alert,
  Anchor,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Pagination,
  Stack,
  Text,
  Title,
  VisuallyHidden,
} from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { isApiError } from '../../api/client';
import { ErrorAlert } from '../../components/ErrorAlert';
import { aiState, aiStateLabel } from './aiExport';
import { AiTurnResult } from './AiTurnResult';
import { AnalysisDialog } from './AnalysisDialog';
import { TurnCard, TurnError, TurnHeader } from './TurnCard';
import { TurnComposer } from './TurnComposer';
import { TurnResult } from './TurnResult';
import { isAiActive, newClientTurnId } from './useChat';
import { useConversationPage } from './useConversationPage';

/** Una conversación abierta: sus turnos y el formulario para enviar otro. */
export function ConversationView({
  projectId,
  conversationId,
}: {
  projectId: number;
  conversationId: number;
}) {
  const { t } = useTranslation();
  const [analysisOpen, setAnalysisOpen] = useState(false);
  const {
    conversation,
    options,
    turns,
    page,
    pages,
    setPage,
    create,
    reanalyze,
    cancel,
    scope,
    setScope,
    done,
    activeAi,
    progress,
    streaming,
    draft,
    watched,
    stoppedId,
    retryingId,
    collapsedIds,
    toggle,
    pageIds,
    allCollapsed,
    toggleAll,
    submit,
    retry,
    stop,
    analysisLaunched,
  } = useConversationPage(projectId, conversationId);

  if (conversation.isError) {
    return isApiError(conversation.error, 404) ? (
      <Alert color="gray">{t('chat.conversations.missing')}</Alert>
    ) : (
      <ErrorAlert error={conversation.error} />
    );
  }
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
          <Button variant="default" size="xs" onClick={toggleAll}>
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
        onLaunched={analysisLaunched}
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
