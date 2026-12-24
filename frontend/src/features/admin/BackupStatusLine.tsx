import { Badge, Group, Loader, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { ErrorAlert } from '../../components/ErrorAlert';
import { formatBytes, formatDateTime } from '../../components/format';
import { type BackupStatus, useBackupStatus } from './useSettings';

const COLOR: Record<BackupStatus['state'], string> = {
  never: 'gray',
  running: 'blue',
  ok: 'green',
  failed: 'red',
};

/** Cómo acabó la última copia de seguridad periódica y cuál es la más reciente que se conserva. */
export function BackupStatusLine() {
  const { t } = useTranslation();
  const backup = useBackupStatus();

  if (backup.isPending) {
    return <Loader size="sm" aria-label={t('common.loading')} />;
  }
  if (backup.isError) {
    return <ErrorAlert error={backup.error} />;
  }
  const { enabled, state, last_attempt_at, last_copy_at, last_copy_bytes, copies } = backup.data;
  return (
    <Group gap="xs" role="group" aria-label={t('settings.backup.title')}>
      <Text size="sm" fw={500}>
        {t('settings.backup.title')}
      </Text>
      <Badge color={COLOR[state]} variant="light">
        {t(`settings.backup.state.${state}`)}
      </Badge>
      {!enabled && (
        <Badge color="gray" variant="outline">
          {t('settings.backup.off')}
        </Badge>
      )}
      {last_attempt_at && (
        <Text size="sm" c="dimmed">
          {t('settings.backup.attempt', { date: formatDateTime(last_attempt_at) })}
        </Text>
      )}
      <Text size="sm" c="dimmed">
        {last_copy_at
          ? t('settings.backup.copy', {
              count: copies,
              date: formatDateTime(last_copy_at),
              size: formatBytes(last_copy_bytes),
            })
          : t('settings.backup.none')}
      </Text>
    </Group>
  );
}
