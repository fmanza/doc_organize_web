import { ActionIcon, Anchor, Button, Group, Indicator, Popover, Stack, Text, Tooltip } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { Icon } from '../../components/Icon';
import { NAV_ICON_SIZE, NotificationsIcon } from '../../components/icons';
import { useMe } from '../auth/useAuth';
import { type NotificationOut, useMarkRead, useNotifications, useUnreadCount } from './useNotifications';

const FINISHED = {
  succeeded: 'notifications.finished.succeeded',
  failed: 'notifications.finished.failed',
  cancelled: 'notifications.finished.cancelled',
} as const;
const SCHEDULED = {
  succeeded: 'notifications.scheduled.succeeded',
  failed: 'notifications.scheduled.failed',
  cancelled: 'notifications.scheduled.cancelled',
} as const;

/** Aviso de la copia de seguridad periódica (3.21.0): llega como una ejecución terminada, pero no hay ninguna. */
const isBackup = (item: NotificationOut) => item.operation === 'backup';

/** Texto de una notificación: solo códigos del servidor, traducidos aquí. */
function useDescribe() {
  const { t } = useTranslation();
  return (item: NotificationOut): string => {
    const operation = t(`runs.operations.${item.operation ?? 'scan'}`, {
      defaultValue: item.operation ?? '',
    });
    if (isBackup(item)) {
      return t('notifications.backupFailed', {
        reason: t(`notifications.backupReasons.${item.error_code ?? 'backup_failed'}`, {
          defaultValue: t('notifications.backupReasons.backup_failed'),
        }),
      });
    }
    if (item.kind === 'schedule_failed') {
      return t('notifications.scheduleFailed', {
        reason: t(`notifications.reasons.${item.error_code ?? 'unknown'}`, {
          defaultValue: t('notifications.reasons.unknown'),
        }),
      });
    }
    const status = item.status === 'succeeded' || item.status === 'cancelled' ? item.status : 'failed';
    return t((item.scheduled ? SCHEDULED : FINISHED)[status], { operation });
  };
}

/**
 * Campana de la cabecera (web 3.16): cuántas notificaciones sin leer hay y las últimas, guardadas en el servidor
 * (se ven aunque la pestaña estuviera cerrada al terminar). El aviso al momento lo sigue dando `RunNotifier`.
 */
export function NotificationsBell() {
  const { t, i18n } = useTranslation();
  const { data: me } = useMe();
  const signedIn = me !== undefined && me !== null;
  const [opened, setOpened] = useState(false);
  const unread = useUnreadCount(signedIn).data?.unread ?? 0;
  const list = useNotifications(signedIn && opened);
  const markRead = useMarkRead();
  const describe = useDescribe();
  const label = unread ? t('notifications.labelUnread', { count: unread }) : t('notifications.label');
  if (!signedIn) {
    return null;
  }
  return (
    <Popover opened={opened} onChange={setOpened} position="bottom-end" width={360} shadow="md" withinPortal>
      <Popover.Target>
        <Tooltip label={label}>
          <Indicator disabled={!unread} label={unread > 99 ? '99+' : unread} size={16} offset={6}>
            <ActionIcon
              variant="subtle"
              color="gray"
              size="lg"
              aria-label={label}
              aria-expanded={opened}
              onClick={() => setOpened((value) => !value)}
            >
              <Icon of={NotificationsIcon} size={NAV_ICON_SIZE} />
            </ActionIcon>
          </Indicator>
        </Tooltip>
      </Popover.Target>
      <Popover.Dropdown>
        <Stack gap="xs" role="region" aria-label={t('notifications.label')}>
          <Group justify="space-between">
            <Text fw={600}>{t('notifications.label')}</Text>
            <Button
              variant="subtle"
              size="compact-sm"
              disabled={!unread || markRead.isPending}
              onClick={() => markRead.mutate('all')}
            >
              {t('notifications.readAll')}
            </Button>
          </Group>
          {list.data?.items.length === 0 && <Text c="dimmed">{t('notifications.empty')}</Text>}
          {list.data?.items.map((item) => {
            const target = isBackup(item)
              ? '/admin/settings'
              : item.run_id
                ? `/runs/${item.run_id}`
                : item.project_id !== null
                  ? `/projects/${item.project_id}`
                  : null;
            const targetLabel = isBackup(item)
              ? 'notifications.openSettings'
              : item.run_id
                ? 'notifications.openRun'
                : 'notifications.openProject';
            const open = () => {
              if (item.read_at === null) {
                markRead.mutate(item.id);
              }
              setOpened(false);
            };
            return (
              <Stack key={item.id} gap={2}>
                <Text size="sm" fw={item.read_at === null ? 600 : 400}>
                  {describe(item)}
                </Text>
                <Group gap="xs">
                  <Text size="xs" c="dimmed">
                    {new Date(item.created_at).toLocaleString(i18n.language)}
                  </Text>
                  {target && (
                    <Anchor component={Link} to={target} size="xs" onClick={open}>
                      {t(targetLabel)}
                    </Anchor>
                  )}
                </Group>
              </Stack>
            );
          })}
        </Stack>
      </Popover.Dropdown>
    </Popover>
  );
}
