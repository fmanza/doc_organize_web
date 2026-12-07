import {
  Alert,
  Badge,
  Button,
  Center,
  FileButton,
  Group,
  Loader,
  Menu,
  Pagination,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router';

import { isApiError } from '../../api/client';
import { BackLink } from '../../components/BackLink';
import { ConfirmModal } from '../../components/ConfirmModal';
import { ErrorAlert } from '../../components/ErrorAlert';
import { downloadText } from '../chat/aiExport';
import { useProject } from '../projects/useProjects';
import { AssistantEditor } from './AssistantEditor';
import {
  ASSISTANT_PAGE,
  type Assistant,
  type AssistantAction,
  type AssistantFilters,
  exportAssistant,
  IMPORT_MAX_BYTES,
  useAssistantAction,
  useAssistants,
  useImportAssistant,
} from './useAssistants';

const STATUS_COLOR: Record<Assistant['status'], string> = {
  draft: 'yellow',
  published: 'green',
  archived: 'gray',
};

/**
 * Asistentes y plantillas de pregunta del proyecto (fase 14): los iniciales (de solo lectura, se duplican), los
 * personales de cada uno y los del proyecto, que gestionan editor y owner. Importar y exportar usan el JSON propio.
 */
export function AssistantsPage() {
  const { t } = useTranslation();
  const projectId = Number(useParams().projectId);
  const project = useProject(projectId);
  const [q, setQ] = useState('');
  const [debounced] = useDebouncedValue(q, 300);
  const [kind, setKind] = useState<AssistantFilters['kind']>(null);
  const [status, setStatus] = useState<AssistantFilters['status']>(null);
  const [page, setPage] = useState(1);
  const list = useAssistants(projectId, { kind, status, q: debounced }, page);
  const action = useAssistantAction(projectId);
  const importer = useImportAssistant(projectId);
  const [editing, setEditing] = useState<Assistant | 'new' | null>(null);
  const [deleting, setDeleting] = useState<Assistant | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [importError, setImportError] = useState<string | null>(null);

  const run = (item: Assistant, kindOfAction: AssistantAction) => {
    setNotice(null);
    action.mutate(
      { ref: item.ref, action: kindOfAction },
      {
        onSuccess: (result) => {
          if (kindOfAction === 'duplicate') setNotice(t('assistants.notice.duplicated'));
          if (kindOfAction === 'delete') {
            setDeleting(null);
            const deleted = (result as { deleted?: boolean }).deleted;
            setNotice(deleted ? t('assistants.notice.deleted') : t('assistants.notice.archivedInUse'));
          }
        },
      },
    );
  };
  const download = async (item: Assistant) => {
    const exported = await exportAssistant(projectId, item.ref);
    const name = `${item.spec.name.replace(/[^\p{L}\p{N}_-]+/gu, '_').slice(0, 60) || 'asistente'}.json`;
    downloadText(name, 'application/json', `${JSON.stringify(exported, null, 2)}\n`);
  };
  const importFile = async (file: File | null) => {
    setImportError(null);
    setNotice(null);
    if (!file) return;
    if (file.size > IMPORT_MAX_BYTES) {
      setImportError(t('assistants.import.tooBig', { kib: IMPORT_MAX_BYTES / 1024 }));
      return;
    }
    let content: unknown;
    try {
      content = JSON.parse(await file.text());
    } catch {
      setImportError(t('assistants.import.notJson'));
      return;
    }
    if (typeof content !== 'object' || content === null || Array.isArray(content)) {
      setImportError(t('assistants.import.notJson'));
      return;
    }
    importer.mutate(content as Record<string, unknown>, {
      onSuccess: () => setNotice(t('assistants.notice.imported')),
    });
  };

  if (project.isPending) {
    return (
      <Center>
        <Loader aria-label={t('common.loading')} />
      </Center>
    );
  }
  if (project.isError) return <ErrorAlert error={project.error} />;
  if (isApiError(list.error, 403) && list.error.problem.code === 'chat_disabled') {
    return (
      <Stack>
        <Title order={2}>{t('assistants.title')}</Title>
        <Alert color="gray">{t('chat.disabled')}</Alert>
      </Stack>
    );
  }
  const total = list.data?.total ?? 0;
  return (
    <Stack>
      <BackLink to={`/projects/${projectId}/chat`}>{t('assistants.back')}</BackLink>
      <Group justify="space-between">
        <Title order={2}>{t('assistants.title')}</Title>
        <Group>
          <FileButton onChange={(file) => void importFile(file)} accept=".json,application/json">
            {(props) => (
              <Button variant="light" loading={importer.isPending} {...props}>
                {t('assistants.import.button')}
              </Button>
            )}
          </FileButton>
          <Button onClick={() => setEditing('new')}>{t('assistants.new')}</Button>
        </Group>
      </Group>
      <Text c="dimmed" size="sm">
        {t('assistants.intro')}
      </Text>
      {notice && (
        <Alert color="green" role="status" withCloseButton onClose={() => setNotice(null)}>
          {notice}
        </Alert>
      )}
      {importError && (
        <Alert color="red" role="alert">
          {importError}
        </Alert>
      )}
      {importer.isError && <ErrorAlert error={importer.error} />}
      {action.isError && !deleting && <ErrorAlert error={action.error} />}
      <Group align="flex-end" wrap="wrap">
        <TextInput
          label={t('assistants.filter.search')}
          value={q}
          maxLength={200}
          onChange={(event) => {
            setQ(event.currentTarget.value);
            setPage(1);
          }}
        />
        <Select
          label={t('assistants.kind.label')}
          clearable
          placeholder={t('assistants.filter.any')}
          value={kind}
          onChange={(value) => {
            setKind(value as AssistantFilters['kind']);
            setPage(1);
          }}
          data={[
            { value: 'assistant', label: t('assistants.kind.assistant') },
            { value: 'template', label: t('assistants.kind.template') },
          ]}
        />
        <Select
          label={t('assistants.filter.status')}
          clearable
          placeholder={t('assistants.filter.any')}
          value={status}
          onChange={(value) => {
            setStatus(value as AssistantFilters['status']);
            setPage(1);
          }}
          data={(['draft', 'published', 'archived'] as const).map((value) => ({
            value,
            label: t(`assistants.status.${value}`),
          }))}
        />
      </Group>
      {list.isError && <ErrorAlert error={list.error} />}
      {list.data && list.data.items.length === 0 && <Text c="dimmed">{t('assistants.empty')}</Text>}
      {list.data && list.data.items.length > 0 && (
        <Table.ScrollContainer minWidth={720}>
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('assistants.field.name')}</Table.Th>
                <Table.Th>{t('assistants.kind.label')}</Table.Th>
                <Table.Th>{t('assistants.field.operation')}</Table.Th>
                <Table.Th>{t('assistants.scope.label')}</Table.Th>
                <Table.Th>{t('assistants.filter.status')}</Table.Th>
                <Table.Th>{t('common.actions')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {list.data.items.map((item) => (
                <Table.Tr key={item.ref}>
                  <Table.Td>
                    <Text fw={600}>{item.spec.name}</Text>
                    {item.spec.description && (
                      <Text size="xs" c="dimmed">
                        {item.spec.description}
                      </Text>
                    )}
                  </Table.Td>
                  <Table.Td>{t(`assistants.kind.${item.kind}`)}</Table.Td>
                  <Table.Td>{t(`chat.operation.${item.spec.operation}`)}</Table.Td>
                  <Table.Td>{t(`assistants.scope.${item.scope}`)}</Table.Td>
                  <Table.Td>
                    <Group gap={4}>
                      <Badge color={STATUS_COLOR[item.status]} variant="light">
                        {t(`assistants.status.${item.status}`)}
                      </Badge>
                      {item.current_version !== null && (
                        <Text size="xs">
                          {t('assistants.versionShort', { version: item.current_version })}
                        </Text>
                      )}
                      {item.has_draft && item.current_version !== null && (
                        <Badge color="yellow" variant="dot">
                          {t('assistants.status.draft')}
                        </Badge>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td>
                    <Menu position="bottom-end">
                      <Menu.Target>
                        <Button
                          variant="subtle"
                          size="xs"
                          aria-label={t('assistants.actionsFor', { name: item.spec.name })}
                        >
                          {t('common.actions')}
                        </Button>
                      </Menu.Target>
                      <Menu.Dropdown>
                        {item.can_manage && (
                          <Menu.Item onClick={() => setEditing(item)}>{t('common.edit')}</Menu.Item>
                        )}
                        <Menu.Item onClick={() => run(item, 'duplicate')}>
                          {t('assistants.action.duplicate')}
                        </Menu.Item>
                        <Menu.Item onClick={() => void download(item)}>
                          {t('assistants.action.export')}
                        </Menu.Item>
                        {item.can_manage && item.status !== 'archived' && (
                          <Menu.Item onClick={() => run(item, 'archive')}>
                            {t('assistants.action.archive')}
                          </Menu.Item>
                        )}
                        {item.can_manage && item.status === 'archived' && (
                          <Menu.Item onClick={() => run(item, 'unarchive')}>
                            {t('assistants.action.unarchive')}
                          </Menu.Item>
                        )}
                        {item.can_manage && (
                          <Menu.Item
                            color="red"
                            onClick={() => {
                              action.reset();
                              setDeleting(item);
                            }}
                          >
                            {t('common.delete')}
                          </Menu.Item>
                        )}
                      </Menu.Dropdown>
                    </Menu>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {total > ASSISTANT_PAGE && (
        <Pagination total={Math.ceil(total / ASSISTANT_PAGE)} value={page} onChange={setPage} />
      )}
      {editing !== null && (
        <AssistantEditor
          projectId={projectId}
          assistant={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
      <ConfirmModal
        opened={deleting !== null}
        onClose={() => {
          setDeleting(null);
          action.reset();
        }}
        title={t('assistants.delete.title', { name: deleting?.spec.name ?? '' })}
        message={t('assistants.delete.message')}
        error={action.error}
        confirmLabel={t('common.delete')}
        loading={action.isPending}
        onConfirm={() => deleting && run(deleting, 'delete')}
      />
    </Stack>
  );
}
