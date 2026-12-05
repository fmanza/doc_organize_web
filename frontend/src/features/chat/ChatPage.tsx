import {
  Alert,
  Anchor,
  Badge,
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
import { useState } from 'react';
import { type TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Link, useParams, useSearchParams } from 'react-router';

import { isApiError } from '../../api/client';
import { ErrorAlert } from '../../components/ErrorAlert';
import { formatDateTime } from '../../components/format';
import { useProject } from '../projects/useProjects';
import { ConversationList } from './ConversationList';
import { TurnComposer } from './TurnComposer';
import { TurnResult } from './TurnResult';
import {
  type ChatScope,
  DEFAULT_SCOPE,
  newClientTurnId,
  type Turn,
  TURN_PAGE,
  type TurnCreate,
  useConversation,
  useConversations,
  useCreateTurn,
  useScopeOptions,
  useTurns,
} from './useChat';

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

function TurnHeader({ turn }: { turn: Turn }) {
  const { t } = useTranslation();
  const request = turn.request as Partial<TurnCreate> & { scope?: Partial<ChatScope> };
  const what =
    turn.operation === 'search'
      ? `«${request.text ?? ''}»`
      : turn.operation === 'count'
        ? t(`chat.groupBy.${request.group_by ?? 'domain'}`)
        : [t(`chat.listFilter.${request.list_filter ?? 'all'}`), request.list_value]
            .filter(Boolean)
            .join(': ');
  return (
    <Group justify="space-between" gap="xs" wrap="wrap">
      <Group gap="xs">
        <Badge variant="light">{t(`chat.operation.${turn.operation}`)}</Badge>
        <Text fw={600}>{what}</Text>
      </Group>
      <Text size="xs" c="dimmed">
        {scopeSummary(t, request.scope ?? {})} · {formatDateTime(turn.created_at)}
      </Text>
    </Group>
  );
}

function Conversation({ projectId, conversationId }: { projectId: number; conversationId: number }) {
  const { t } = useTranslation();
  const conversation = useConversation(projectId, conversationId);
  const options = useScopeOptions(projectId);
  const [page, setPage] = useState(1);
  const turns = useTurns(projectId, conversationId, page);
  const create = useCreateTurn(projectId, conversationId);
  // Mientras el usuario no lo cambie, el ámbito es el del último turno: al abrir una conversación la interfaz nunca
  // cambia el ámbito por su cuenta.
  const [chosenScope, setScope] = useState<ChatScope | null>(null);
  const lastScope = turns.data?.items.at(-1)?.request.scope as Partial<ChatScope> | undefined;
  const scope: ChatScope = chosenScope ?? { ...DEFAULT_SCOPE, ...lastScope };
  // Turno enviado sin respuesta: un reintento con el mismo cuerpo reutiliza su id (el servidor no lo repite).
  const [pending, setPending] = useState<{ id: string; body: string } | null>(null);
  const [done, setDone] = useState(false);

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
      : done
        ? t('chat.status.done')
        : '';

  const submit = (body: Omit<TurnCreate, 'client_turn_id'>) => {
    const key = JSON.stringify(body);
    const clientTurnId = pending?.body === key ? pending.id : newClientTurnId();
    setPending({ id: clientTurnId, body: key });
    setDone(false);
    create.mutate(
      { ...body, client_turn_id: clientTurnId },
      {
        onSuccess: () => {
          setPending(null);
          setDone(true);
          setPage(Math.max(1, Math.ceil((total + 1) / TURN_PAGE)));
        },
      },
    );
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
      {pages > 1 && <Pagination size="sm" total={pages} value={page} onChange={setPage} />}
      {turns.data?.items.length === 0 && !create.isPending && <Text c="dimmed">{t('chat.turn.empty')}</Text>}
      {turns.data?.items.map((turn) => (
        <Card
          withBorder
          key={turn.id}
          component="article"
          aria-label={t('chat.turn.label', { seq: turn.seq })}
        >
          <Stack gap="xs">
            {turn.scope_changed && (
              <Badge color="orange" variant="light">
                {t('chat.scope.changed')}
              </Badge>
            )}
            <TurnHeader turn={turn} />
            <TurnResult projectId={projectId} conversationId={conversationId} turn={turn} />
          </Stack>
        </Card>
      ))}
      {create.isPending && (
        <Card withBorder aria-busy="true">
          <Group gap="xs">
            <Loader size="sm" aria-hidden="true" />
            <Text size="sm">{t('chat.status.running')}</Text>
          </Group>
        </Card>
      )}
      {create.isError && <ErrorAlert error={create.error} />}
      <Card withBorder>
        <TurnComposer
          options={options.data}
          scope={scope}
          onScopeChange={setScope}
          pending={create.isPending}
          onSubmit={submit}
        />
      </Card>
      <Text size="xs" c="dimmed">
        {t('chat.noAi')}
      </Text>
    </Stack>
  );
}

/**
 * Chat documental, modo «Buscar sin IA» (fase 12): conversaciones privadas con búsquedas, recuentos y listados sobre
 * el contexto organizado del proyecto. No invoca ningún modelo.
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
      <Title order={2}>{t('chat.title')}</Title>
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
