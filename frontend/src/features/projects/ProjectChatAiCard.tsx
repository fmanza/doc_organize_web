import { Badge, Button, Card, Group, Input, Modal, Stack, Switch, Text, Title } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ErrorAlert } from '../../components/ErrorAlert';
import { FolderBrowser } from '../../components/FolderBrowser';
import { useExclusionSet } from '../../components/useExclusionSet';
import { useMe } from '../auth/useAuth';
import { canDo, type ProjectOut, useSetProjectChatAi } from './useProjects';

/** Carpetas «sin IA externa» como mucho (validador de ADR-017). */
const MAX_LOCAL_ONLY = 50;

function pathLabel(path: string): string {
  return `/${path}`;
}

/** Elegir las carpetas «sin IA externa» con el explorador de la ubicación de origen (solo el propietario). */
function EditLocalOnlyModal({ project, onClose }: { project: ProjectOut; onClose: () => void }) {
  const { t } = useTranslation();
  const save = useSetProjectChatAi(project.id);
  const { excluded, toggle, list } = useExclusionSet(
    (project.ai_local_only_folders ?? []).map((path) => ({ path, exists: null })),
  );
  const tooMany = list.length > MAX_LOCAL_ONLY;
  return (
    <Modal opened onClose={onClose} size="lg" title={t('projects.chatAi.folders')}>
      <Stack>
        <Text size="sm" c="dimmed">
          {t('projects.chatAi.editHint', { max: MAX_LOCAL_ONLY })}
        </Text>
        <Input.Wrapper label={t('projects.exclusions.browse')}>
          <FolderBrowser
            locationId={project.source_location.id}
            rootLabel="/"
            basePath=""
            checkable={{
              checked: excluded,
              onChange: toggle,
              label: (name) => t('projects.chatAi.toggle', { name }),
              checkedTag: t('projects.chatAi.tag'),
            }}
          />
        </Input.Wrapper>
        <Stack gap={4}>
          <Text size="sm" fw={500}>
            {t('projects.chatAi.folders')}
          </Text>
          {list.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('projects.chatAi.none')}
            </Text>
          ) : (
            <Stack gap={4} component="ul" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
              {list.map((path) => (
                <Group key={path} component="li" gap="xs" wrap="nowrap">
                  <Text size="sm" ff="monospace">
                    {pathLabel(path)}
                  </Text>
                  <Button
                    size="compact-xs"
                    variant="subtle"
                    onClick={() => toggle(path, false)}
                    aria-label={t('scan.exclusions.removeLabel', { folder: pathLabel(path) })}
                  >
                    {t('scan.exclusions.remove')}
                  </Button>
                </Group>
              ))}
            </Stack>
          )}
          {tooMany && (
            <Text size="sm" c="red">
              {t('projects.chatAi.tooMany', { max: MAX_LOCAL_ONLY })}
            </Text>
          )}
        </Stack>
        {save.isError && <ErrorAlert error={save.error} />}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button
            loading={save.isPending}
            disabled={tooMany}
            onClick={() => save.mutate({ ai_local_only_folders: list }, { onSuccess: onClose })}
          >
            {t('common.save')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/**
 * Destino de la IA del chat en el proyecto (ADR-020). Lo ve cualquier miembro; «Admite modelos externos» solo lo
 * cambia un administrador de la instancia y las «Carpetas sin IA externa», el propietario.
 */
export function ProjectChatAiCard({ project }: { project: ProjectOut }) {
  const { t } = useTranslation();
  const { data: me } = useMe();
  const isAdmin = me?.is_instance_admin === true;
  const isOwner = canDo(project, 'owner');
  const save = useSetProjectChatAi(project.id);
  const [editing, setEditing] = useState(false);
  const folders = project.ai_local_only_folders ?? [];
  return (
    <Card withBorder component="section" aria-label={t('projects.chatAi.title')} id="chat-ai">
      <Group justify="space-between" mb="xs">
        <Title order={3} size="h4">
          {t('projects.chatAi.title')}
        </Title>
        {isOwner && (
          <Button
            size="xs"
            variant="light"
            onClick={() => {
              save.reset();
              setEditing(true);
            }}
            aria-label={t('projects.chatAi.editLabel')}
          >
            {t('common.edit')}
          </Button>
        )}
      </Group>
      <Text size="sm" c="dimmed" mb="sm">
        {t('projects.chatAi.intro')}
      </Text>
      <Stack gap="sm">
        <Switch
          label={t('projects.chatAi.external')}
          description={isAdmin ? t('projects.chatAi.externalHelp') : t('projects.chatAi.externalAdminOnly')}
          checked={project.ai_external_allowed}
          disabled={!isAdmin || save.isPending}
          onChange={(event) => save.mutate({ ai_external_allowed: event.currentTarget.checked })}
        />
        <Group gap="xs">
          <Text size="sm" fw={500}>
            {t('projects.chatAi.folders')}:
          </Text>
          {folders.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('projects.chatAi.none')}
            </Text>
          ) : (
            folders.map((path) => (
              <Badge key={path} variant="light" color="gray">
                {pathLabel(path)}
              </Badge>
            ))
          )}
        </Group>
        <Text size="xs" c="dimmed">
          {t('projects.chatAi.foldersHelp')}
        </Text>
        {save.isError && !editing && <ErrorAlert error={save.error} />}
      </Stack>
      {editing && <EditLocalOnlyModal project={project} onClose={() => setEditing(false)} />}
    </Card>
  );
}
