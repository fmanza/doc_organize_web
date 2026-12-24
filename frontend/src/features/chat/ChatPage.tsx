import { Alert, Anchor, Center, Grid, Group, Loader, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { Link, useParams, useSearchParams } from 'react-router';

import { isApiError } from '../../api/client';
import { ErrorAlert } from '../../components/ErrorAlert';
import { useProject } from '../projects/useProjects';
import { ConversationList } from './ConversationList';
import { ConversationView } from './ConversationView';
import { useConversations } from './useChat';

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
            <ConversationView key={selected} projectId={projectId} conversationId={selected} />
          )}
        </Grid.Col>
      </Grid>
    </Stack>
  );
}
