import { Anchor, Stack, Text, TextInput } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { ConfirmModal } from '../../components/ConfirmModal';

/**
 * Excluir un documento del contexto: dice hasta dónde llega (3.20.0). El chat y la búsqueda sobre «Todos los
 * convertidos» no miran estas decisiones; para dejarlo fuera de todo están las exclusiones del proyecto (ADR-017).
 */
export function ExcludeModal({
  documentKey,
  projectId,
  onClose,
  onConfirm,
  loading,
  error,
}: {
  documentKey: string;
  projectId: number;
  onClose: () => void;
  onConfirm: (reason: string | null) => void;
  loading: boolean;
  error: unknown;
}) {
  const { t } = useTranslation();
  const [reason, setReason] = useState('');
  return (
    <ConfirmModal
      opened
      onClose={onClose}
      title={t('review.exclude.title')}
      message={t('review.exclude.message', { key: documentKey })}
      error={error}
      confirmLabel={t('review.actions.exclude')}
      onConfirm={() => onConfirm(reason.trim() || null)}
      loading={loading}
    >
      <Stack gap="xs">
        <Text size="sm">
          {t('review.exclude.scope')}{' '}
          <Anchor component={Link} to={`/projects/${projectId}`} inherit>
            {t('review.exclude.projectLink')}
          </Anchor>
        </Text>
        <TextInput
          label={t('review.exclude.reason')}
          maxLength={500}
          value={reason}
          onChange={(event) => setReason(event.currentTarget.value)}
        />
      </Stack>
    </ConfirmModal>
  );
}
