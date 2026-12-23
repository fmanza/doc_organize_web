import { Anchor, Card, Center, Group, List, Loader, Pagination, Stack, Text, Title } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ErrorAlert } from '../../components/ErrorAlert';
import { formatCount } from '../../components/format';
import { INCOMPLETE_PAGE_SIZE, useIncompleteDocuments } from './useDocuments';

/**
 * Documentos convertidos con páginas sin procesar o sin texto (3.19.0). Sale del índice de búsqueda: si es anterior a la
 * 3.19.0 o no existe, dice que aún no se sabe, no que no falte nada.
 */
export function IncompleteDocuments({ projectId }: { projectId: number }) {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const query = useIncompleteDocuments(projectId, (page - 1) * INCOMPLETE_PAGE_SIZE);
  const data = query.data;
  const pages = Math.ceil((data?.total ?? 0) / INCOMPLETE_PAGE_SIZE);
  return (
    <Card withBorder component="section" aria-label={t('documents.incomplete.title')}>
      <Stack gap="xs">
        <Title order={3} size="h4">
          {t('documents.incomplete.title')}
        </Title>
        <Text size="sm" c="dimmed">
          {t('documents.incomplete.intro')}
        </Text>
        {query.isError ? (
          <ErrorAlert error={query.error} />
        ) : !data ? (
          <Center>
            <Loader aria-label={t('common.loading')} />
          </Center>
        ) : data.index_status !== 'ready' ? (
          <Text size="sm" role="status">
            {t(`documents.incomplete.${data.index_status}`)}{' '}
            <Anchor component={Link} to={`/projects/${projectId}/search`} inherit>
              {t('documents.incomplete.link')}
            </Anchor>
          </Text>
        ) : data.total === 0 ? (
          <Text size="sm" role="status">
            {t('documents.incomplete.empty')}
          </Text>
        ) : (
          <>
            <Text size="sm" role="status">
              {t('documents.total', { count: data.total, formatted: formatCount(data.total) })}
            </Text>
            <List listStyleType="none" spacing={4}>
              {data.items.map((item) => (
                <List.Item key={item.output_path}>
                  <Group gap="xs">
                    <Anchor
                      component={Link}
                      to={`/projects/${projectId}/documents/view?path=${encodeURIComponent(item.output_path)}`}
                      ff="monospace"
                      size="sm"
                      style={{ wordBreak: 'break-all' }}
                    >
                      {[item.folder, item.path ?? item.title].filter(Boolean).join('/')}
                    </Anchor>
                    <Text size="xs" c="dimmed">
                      {[
                        item.pages_unknown > 0 &&
                          t('documents.incomplete.unknown', { count: item.pages_unknown }),
                        item.pages_without_text > 0 &&
                          t('documents.incomplete.withoutText', { count: item.pages_without_text }),
                      ]
                        .filter(Boolean)
                        .join(' · ')}{' '}
                      {item.pages_total !== null && t('documents.incomplete.of', { count: item.pages_total })}
                    </Text>
                  </Group>
                </List.Item>
              ))}
            </List>
            {pages > 1 && (
              <Pagination
                total={pages}
                value={page}
                onChange={setPage}
                size="sm"
                aria-label={t('documents.incomplete.pages')}
                getItemProps={(number) => ({ 'aria-label': t('paging.page', { page: number }) })}
                getControlProps={(control) => ({ 'aria-label': t(`paging.${control}`) })}
              />
            )}
          </>
        )}
      </Stack>
    </Card>
  );
}
