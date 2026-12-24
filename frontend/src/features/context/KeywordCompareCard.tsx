import { Alert, Button, Card, Group, Stack, Table, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { ErrorAlert } from '../../components/ErrorAlert';
import { formatCount, formatDateTime } from '../../components/format';
import { type ProjectOut } from '../projects/useProjects';
import { pct } from './qualityReport';
import { type Quality, useQualityRun } from './useQuality';

/** El catálogo y el umbral los pone la API (los de la última construcción): estos valores se descartan. */
const REQUEST = { operation: 'context_keyword_compare', catalog: 'manifest', threshold: 0.5 } as const;
/** Documentos que cambian que se enseñan (el total va en el texto). */
const SHOWN = 50;

/**
 * Las dos formas de buscar las palabras clave (3.20.0, `keyword_match`): qué documentos cambiarían de sitio, sin IA y
 * sin guardar el contexto. La forma se elige en «Editar» del proyecto (propietario).
 */
export function KeywordCompareCard({
  project,
  quality,
  editable,
}: {
  project: ProjectOut;
  quality: Quality;
  editable: boolean;
}) {
  const { t } = useTranslation();
  const run = useQualityRun(project.id);
  const last = quality.keyword_compare;
  const result = last?.result;
  const measured = Boolean(result?.substring_report && result.word_report);
  const changes = result?.changes ?? [];
  const names = new Map((result?.axes ?? []).map((axis) => [axis.axis, axis.name]));
  return (
    <Card withBorder component="section" aria-label={t('quality.keywords.title')}>
      <Group justify="space-between" mb="xs">
        <Title order={3} size="h4">
          {t('quality.keywords.title')}
        </Title>
        {editable && (
          <Button variant="default" loading={run.running} onClick={() => run.start(REQUEST)}>
            {t('quality.keywords.start')}
          </Button>
        )}
      </Group>
      <Text size="sm" c="dimmed" mb="xs">
        {t('quality.keywords.intro')}
      </Text>
      <Text size="sm" mb="xs">
        {t('quality.keywords.current', { mode: t(`projects.keywordMatch.${project.keyword_match}`) })}
      </Text>
      {run.error && <ErrorAlert error={run.error} />}
      {run.failure && (
        <Alert color="red" role="alert">
          {run.failure}
        </Alert>
      )}
      {!result ? (
        <Text size="sm" c="dimmed">
          {t('quality.keywords.none')}
        </Text>
      ) : (
        <Stack gap="xs">
          <Text size="xs" c="dimmed">
            {t('quality.lastRun', { date: last?.finished_at ? formatDateTime(last.finished_at) : '—' })}
          </Text>
          <Text size="sm" fw={500}>
            {t('quality.keywords.changed', {
              count: result.changed_documents ?? 0,
              formatted: formatCount(result.changed_documents ?? 0),
              total: formatCount(result.documents ?? 0),
            })}
          </Text>
          <Table.ScrollContainer minWidth={640}>
            <Table aria-label={t('quality.keywords.title')}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('quality.axis')}</Table.Th>
                  <Table.Th>{t('quality.keywords.withSubstring')}</Table.Th>
                  <Table.Th>{t('quality.keywords.withWord')}</Table.Th>
                  <Table.Th>{t('quality.keywords.lost')}</Table.Th>
                  <Table.Th>{t('quality.keywords.gained')}</Table.Th>
                  <Table.Th>{t('quality.keywords.moved')}</Table.Th>
                  {measured && (
                    <>
                      <Table.Th>{t('quality.keywords.accuracySubstring')}</Table.Th>
                      <Table.Th>{t('quality.keywords.accuracyWord')}</Table.Th>
                    </>
                  )}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {(result.axes ?? []).map((axis) => (
                  <Table.Tr key={axis.axis}>
                    <Table.Td>{axis.name}</Table.Td>
                    <Table.Td>{formatCount(axis.substring)}</Table.Td>
                    <Table.Td>{formatCount(axis.word)}</Table.Td>
                    <Table.Td>{formatCount(axis.lost)}</Table.Td>
                    <Table.Td>{formatCount(axis.gained)}</Table.Td>
                    <Table.Td>{formatCount(axis.changed)}</Table.Td>
                    {measured && (
                      <>
                        <Table.Td>{pct(result.substring_report?.axes[axis.axis]?.accuracy)}</Table.Td>
                        <Table.Td>{pct(result.word_report?.axes[axis.axis]?.accuracy)}</Table.Td>
                      </>
                    )}
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
          {!measured && (
            <Text size="xs" c="dimmed">
              {t('quality.keywords.noGold')}
            </Text>
          )}
          {changes.length > 0 && (
            <>
              <Table.ScrollContainer minWidth={520}>
                <Table aria-label={t('quality.keywords.changesTitle')}>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>{t('review.document')}</Table.Th>
                      <Table.Th>{t('quality.axis')}</Table.Th>
                      <Table.Th>{t('quality.keywords.withSubstring')}</Table.Th>
                      <Table.Th>{t('quality.keywords.withWord')}</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {changes.slice(0, SHOWN).map((change) => (
                      <Table.Tr key={`${change.document_key}:${change.axis}`}>
                        <Table.Td>
                          <Text size="xs" ff="monospace" style={{ wordBreak: 'break-all' }}>
                            {change.document_key}
                          </Text>
                        </Table.Td>
                        <Table.Td>{names.get(change.axis) ?? change.axis}</Table.Td>
                        <Table.Td>{change.before.join(', ') || '—'}</Table.Td>
                        <Table.Td>{change.after.join(', ') || '—'}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
              {(result.changes_total ?? 0) > SHOWN && (
                <Text size="xs" c="dimmed">
                  {t('quality.keywords.shown', {
                    shown: Math.min(SHOWN, changes.length),
                    total: formatCount(result.changes_total ?? 0),
                  })}
                </Text>
              )}
            </>
          )}
        </Stack>
      )}
    </Card>
  );
}
