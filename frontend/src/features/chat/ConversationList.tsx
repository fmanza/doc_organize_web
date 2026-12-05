import {
  ActionIcon,
  Button,
  Center,
  Group,
  Loader,
  Menu,
  NavLink,
  Pagination,
  Stack,
  Text,
  TextInput,
} from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ConfirmModal } from '../../components/ConfirmModal';
import { ErrorAlert } from '../../components/ErrorAlert';
import { formatDateTime } from '../../components/format';
import { Icon } from '../../components/Icon';
import { MoreActionsIcon } from '../../components/icons';
import { ClearSection } from '../../components/listing';
import {
  CONVERSATION_PAGE,
  type Conversation,
  useConversations,
  useCreateConversation,
  useDeleteConversation,
  useRenameConversation,
} from './useChat';

interface ConversationListProps {
  projectId: number;
  selected: number | null;
  onSelect: (id: number | null) => void;
}

/** Conversaciones propias: crear, buscar, renombrar y borrar (con confirmación). Paginadas en servidor. */
export function ConversationList({ projectId, selected, onSelect }: ConversationListProps) {
  const { t } = useTranslation();
  const [text, setText] = useState('');
  const [q] = useDebouncedValue(text.trim(), 300);
  const [page, setPage] = useState(1);
  const conversations = useConversations(projectId, q, page);
  const create = useCreateConversation(projectId);
  const rename = useRenameConversation(projectId);
  const remove = useDeleteConversation(projectId);
  const [renaming, setRenaming] = useState<Conversation | null>(null);
  const [title, setTitle] = useState('');
  const [deleting, setDeleting] = useState<Conversation | null>(null);
  const pages = conversations.data ? Math.max(1, Math.ceil(conversations.data.total / CONVERSATION_PAGE)) : 1;

  return (
    <Stack gap="xs">
      <Button
        loading={create.isPending}
        onClick={() => create.mutate(undefined, { onSuccess: (conversation) => onSelect(conversation.id) })}
      >
        {t('chat.conversations.new')}
      </Button>
      {create.isError && <ErrorAlert error={create.error} />}
      <TextInput
        aria-label={t('chat.conversations.search')}
        placeholder={t('chat.conversations.search')}
        value={text}
        maxLength={200}
        onChange={(event) => {
          setText(event.currentTarget.value);
          setPage(1);
        }}
        rightSectionPointerEvents="auto"
        rightSection={<ClearSection text={text} onClear={() => setText('')} />}
      />
      {conversations.isPending ? (
        <Center>
          <Loader size="sm" aria-label={t('common.loading')} />
        </Center>
      ) : conversations.isError ? (
        <ErrorAlert error={conversations.error} />
      ) : conversations.data?.items.length === 0 ? (
        <Text size="sm" c="dimmed">
          {q ? t('chat.conversations.noMatches') : t('chat.conversations.empty')}
        </Text>
      ) : (
        <nav aria-label={t('chat.conversations.title')}>
          {conversations.data?.items.map((conversation) => (
            <Group key={conversation.id} gap={4} wrap="nowrap" align="center">
              <NavLink
                component="button"
                active={conversation.id === selected}
                aria-current={conversation.id === selected ? 'page' : undefined}
                label={conversation.title}
                description={formatDateTime(conversation.updated_at)}
                onClick={() => onSelect(conversation.id)}
                style={{ flex: 1 }}
              />
              <Menu position="bottom-end" withinPortal>
                <Menu.Target>
                  <ActionIcon
                    variant="subtle"
                    color="gray"
                    aria-label={t('chat.conversations.actions', { title: conversation.title })}
                  >
                    <Icon of={MoreActionsIcon} />
                  </ActionIcon>
                </Menu.Target>
                <Menu.Dropdown>
                  <Menu.Item
                    onClick={() => {
                      rename.reset();
                      setTitle(conversation.title);
                      setRenaming(conversation);
                    }}
                  >
                    {t('chat.conversations.rename')}
                  </Menu.Item>
                  <Menu.Item
                    color="red"
                    onClick={() => {
                      remove.reset();
                      setDeleting(conversation);
                    }}
                  >
                    {t('chat.conversations.delete')}
                  </Menu.Item>
                </Menu.Dropdown>
              </Menu>
            </Group>
          ))}
        </nav>
      )}
      {pages > 1 && <Pagination size="sm" total={pages} value={page} onChange={setPage} />}
      <ConfirmModal
        opened={renaming !== null}
        onClose={() => setRenaming(null)}
        title={t('chat.conversations.rename')}
        danger={false}
        confirmLabel={t('common.save')}
        loading={rename.isPending}
        disabled={title.trim() === ''}
        error={rename.error}
        onConfirm={() =>
          renaming &&
          rename.mutate({ id: renaming.id, title: title.trim() }, { onSuccess: () => setRenaming(null) })
        }
      >
        <TextInput
          label={t('chat.conversations.name')}
          value={title}
          maxLength={200}
          onChange={(event) => setTitle(event.currentTarget.value)}
          data-autofocus
        />
      </ConfirmModal>
      <ConfirmModal
        opened={deleting !== null}
        onClose={() => setDeleting(null)}
        title={t('chat.conversations.delete')}
        message={t('chat.conversations.deleteConfirm', { title: deleting?.title ?? '' })}
        confirmLabel={t('chat.conversations.delete')}
        loading={remove.isPending}
        error={remove.error}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              if (deleting.id === selected) onSelect(null);
              setDeleting(null);
            },
          })
        }
      />
    </Stack>
  );
}
