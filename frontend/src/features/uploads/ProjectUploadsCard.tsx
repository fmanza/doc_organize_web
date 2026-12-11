import {
  Alert,
  Anchor,
  Badge,
  Button,
  Card,
  Checkbox,
  FileButton,
  Group,
  Select,
  Stack,
  Table,
  Text,
  Title,
} from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { isApiError } from '../../api/client';
import { ErrorAlert } from '../../components/ErrorAlert';
import type { ProjectOut } from '../projects/useProjects';
import { type UploadOut, useCheckUpload, useUploadFile, useUploadOptions, useUploads } from './useUploads';

const STATUS_COLOR: Record<string, string> = {
  quarantined: 'yellow',
  accepted: 'green',
  rejected_type: 'red',
  rejected_virus: 'red',
  expired: 'gray',
  error: 'red',
};

interface Sent {
  name: string;
  ok: boolean;
  reason?: string;
}

function formatMb(bytes: number): string {
  return `${Math.max(bytes / (1024 * 1024), 0).toFixed(bytes < 10 * 1024 * 1024 ? 1 : 0)} MB`;
}

/** Motivo de un rechazo al subir: el código del servidor, traducido. */
function rejection(error: unknown): string {
  if (isApiError(error)) {
    const reason = (error.problem as { reason?: string; code?: string }).reason ?? error.problem.code;
    return reason ?? 'unknown';
  }
  return 'unknown';
}

/**
 * Subir documentos al proyecto (web 3.17). Cada fichero va a una cuarentena; al terminar se revisa (tipo y
 * antivirus) y lo correcto se publica en la carpeta `_subidas` de la carpeta de origen elegida.
 */
export function ProjectUploadsCard({ project }: { project: ProjectOut }) {
  const { t, i18n } = useTranslation();
  const options = useUploadOptions(project.id);
  const list = useUploads(project.id);
  const upload = useUploadFile(project.id);
  const check = useCheckUpload(project.id);
  const [folder, setFolder] = useState<string | null>(null);
  const [scanAfter, setScanAfter] = useState<boolean | null>(null);
  const [sent, setSent] = useState<Sent[]>([]);
  const [busy, setBusy] = useState(false);
  const found = options.data;
  // Desactivadas en la instancia: la tarjeta no aparece (no hay nada que el usuario pueda hacer).
  if (!found || found.reason === 'uploads_disabled') {
    return null;
  }
  const target = folder ?? found.folders[0] ?? '';
  const scan = scanAfter ?? found.scan_after;

  const send = async (files: File[]) => {
    if (files.length === 0) {
      return;
    }
    setBusy(true);
    setSent([]);
    check.reset();
    const batchId = crypto.randomUUID();
    let accepted = 0;
    for (const file of files.slice(0, found.max_files)) {
      if (file.size > found.max_file_bytes) {
        setSent((current) => [...current, { name: file.name, ok: false, reason: 'upload_too_large' }]);
        continue;
      }
      try {
        await upload.mutateAsync({ batchId, file, folder: target, scanAfter: scan });
        accepted += 1;
        setSent((current) => [...current, { name: file.name, ok: true }]);
      } catch (error) {
        setSent((current) => [...current, { name: file.name, ok: false, reason: rejection(error) }]);
      }
    }
    if (accepted > 0) {
      await check.mutateAsync(batchId).catch(() => undefined);
    }
    setBusy(false);
    void options.refetch();
  };

  return (
    <Card withBorder component="section" aria-label={t('uploads.title')} id="uploads">
      <Title order={3} size="h4" mb="xs">
        {t('uploads.title')}
      </Title>
      <Text size="sm" c="dimmed" mb="sm">
        {t('uploads.intro')}
      </Text>
      {!found.enabled ? (
        <Text size="sm">{t(`uploads.unavailable.${found.reason ?? 'unknown'}`, { defaultValue: '' })}</Text>
      ) : (
        <Stack gap="sm">
          <Group align="flex-end">
            {found.folders.length > 1 && (
              <Select
                label={t('uploads.folder')}
                data={found.folders.map((value) => ({ value, label: `/${value}` }))}
                value={target}
                allowDeselect={false}
                onChange={setFolder}
              />
            )}
            <Checkbox
              label={t('uploads.scanAfter')}
              checked={scan}
              onChange={(event) => setScanAfter(event.currentTarget.checked)}
            />
          </Group>
          <Text size="xs" c="dimmed">
            {t('uploads.limits', {
              size: formatMb(found.max_file_bytes),
              files: found.max_files,
              folder: `/${target ? `${target}/` : ''}_subidas`,
            })}
            {found.remaining_bytes !== null &&
              ` ${t('uploads.remaining', { size: formatMb(found.remaining_bytes) })}`}
          </Text>
          <Group>
            <FileButton onChange={(files) => void send(files)} multiple disabled={busy}>
              {(props) => (
                <Button {...props} loading={busy}>
                  {t('uploads.choose')}
                </Button>
              )}
            </FileButton>
          </Group>
          {sent.length > 0 && (
            <Stack gap={2} role="status" aria-live="polite">
              {sent.map((item, index) => (
                <Text key={`${item.name}-${index}`} size="sm" {...(item.ok ? {} : { c: 'red' })}>
                  {item.ok
                    ? t('uploads.sentOk', { name: item.name })
                    : t('uploads.sentFailed', {
                        name: item.name,
                        reason: t(`uploads.reasons.${item.reason ?? 'unknown'}`, {
                          defaultValue: t('uploads.reasons.unknown'),
                        }),
                      })}
                </Text>
              ))}
            </Stack>
          )}
          {check.data && (
            <Alert color="blue">
              {t('uploads.checking')}{' '}
              <Anchor component={Link} to={`/runs/${check.data.id}`}>
                {t('notifications.openRun')}
              </Anchor>
            </Alert>
          )}
          {check.isError && <ErrorAlert error={check.error} />}
        </Stack>
      )}
      {list.data && list.data.items.length > 0 && (
        <Table mt="md" striped aria-label={t('uploads.recent')}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('uploads.columns.name')}</Table.Th>
              <Table.Th>{t('uploads.columns.status')}</Table.Th>
              <Table.Th>{t('uploads.columns.when')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {list.data.items.map((item: UploadOut) => (
              <Table.Tr key={item.id}>
                <Table.Td>
                  <Text size="sm">{item.published_name ?? item.original_name}</Text>
                </Table.Td>
                <Table.Td>
                  <Badge color={STATUS_COLOR[item.status] ?? 'gray'} variant="light">
                    {t(`uploads.status.${item.status}`, { defaultValue: item.status })}
                  </Badge>{' '}
                  {item.reason && item.status !== 'accepted' && (
                    <Text span size="xs" c="dimmed">
                      {item.status === 'rejected_virus'
                        ? item.reason
                        : t(`uploads.reasons.${item.reason}`, { defaultValue: item.reason })}
                    </Text>
                  )}
                </Table.Td>
                <Table.Td>
                  <Text size="xs">{new Date(item.created_at).toLocaleString(i18n.language)}</Text>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
    </Card>
  );
}
