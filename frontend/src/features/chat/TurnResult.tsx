import {
  Alert,
  Anchor,
  Badge,
  Card,
  Center,
  Group,
  List,
  Loader,
  Mark,
  Pagination,
  Stack,
  Table,
  Text,
} from '@mantine/core';
import { useState } from 'react';
import { type TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ErrorAlert } from '../../components/ErrorAlert';
import { formatCount, formatDateTime } from '../../components/format';
import { snippetParts } from '../documents/useDocuments';
import { sourceLabel } from './aiExport';
import {
  type CountResult,
  LIST_PAGE,
  type ListItem,
  type ListResult,
  type SearchResult,
  type Source,
  type Turn,
  useListItems,
  viewerUrl,
} from './useChat';

/** Motivos por los que la cobertura es parcial, con su número cuando se sabe (§5: qué queda fuera y por qué). */
function Coverage({
  reasons,
  notIndexed,
  excluded,
  supersededHidden,
  truncated,
}: {
  reasons: string[];
  notIndexed?: Record<string, number> | undefined;
  excluded: number;
  supersededHidden: number;
  truncated?: number | undefined;
}) {
  const { t } = useTranslation();
  if (reasons.length === 0) return null;
  const counts: Record<string, number | undefined> = {
    excluded,
    superseded_hidden: supersededHidden,
    truncated,
  };
  return (
    <Alert color="yellow" title={t('chat.coverage.partial')}>
      <List size="sm">
        {reasons.map((reason) => {
          const [kind, detail] = reason.split(':', 2) as [string, string | undefined];
          const count = detail ? notIndexed?.[detail] : counts[kind];
          return (
            <List.Item key={reason}>
              {t(detail ? `chat.coverage.notIndexed.${detail}` : `chat.coverage.${kind}`, {
                count: count ?? 0,
                formatted: formatCount(count ?? 0),
                defaultValue: reason,
              })}
            </List.Item>
          );
        })}
      </List>
    </Alert>
  );
}

/** Fuente con su localizador y el enlace al visor en la cita (búsquedas y respuestas con IA: `S3`, `A1`…). */
export function SourceCard({ projectId, source }: { projectId: number; source: Source }) {
  const { t } = useTranslation();
  const label = sourceLabel(source);
  return (
    <Card withBorder padding="sm" component="li" style={{ listStyle: 'none' }}>
      <Group gap="xs" wrap="nowrap" align="baseline">
        <Badge variant="outline" aria-label={t('chat.sources.label', { label })}>
          {label}
        </Badge>
        {source.state === 'unavailable' ? (
          <Text fw={600}>{source.title}</Text>
        ) : (
          <Anchor component={Link} to={viewerUrl(projectId, source)} fw={600}>
            {source.title}
          </Anchor>
        )}
      </Group>
      <Text size="xs" c="dimmed">
        {source.section}
        {source.page_numbers.length > 0 &&
          ` · ${t('chat.sources.pages', { count: source.page_numbers.length, pages: source.page_numbers.join(', ') })}`}
      </Text>
      <Group gap={4} mt={4}>
        {source.kind === 'table' && <Badge variant="light">{t('chat.sources.kind.table')}</Badge>}
        {source.kind === 'generated' && (
          <Badge variant="light" color="violet">
            {t('chat.sources.kind.generated')}
          </Badge>
        )}
        {source.kind === 'aggregate' && (
          <Badge variant="light" color="gray">
            {t('chat.sources.kind.aggregate')}
          </Badge>
        )}
        {(source.kind === 'index' || source.kind === 'repeated') && (
          <Badge variant="light" color="gray">
            {t(`chat.sources.kind.${source.kind}`)}
          </Badge>
        )}
        {source.state === 'changed' && (
          <Badge variant="light" color="yellow">
            {t('chat.sources.changed')}
          </Badge>
        )}
        {source.state === 'unavailable' && (
          <Badge variant="light" color="red">
            {t('chat.sources.unavailable')}
          </Badge>
        )}
      </Group>
      <Text size="sm" mt={4}>
        {snippetParts(source.snippet).map((part, index) =>
          part.match ? <Mark key={index}>{part.text}</Mark> : <span key={index}>{part.text}</span>,
        )}
      </Text>
    </Card>
  );
}

function SearchView({ projectId, turn }: { projectId: number; turn: Turn }) {
  const { t } = useTranslation();
  const result = turn.result as unknown as SearchResult;
  return (
    <Stack gap="xs">
      {result.documents === 0 ? (
        <>
          <Text fw={600}>{t('chat.search.none')}</Text>
          <Text size="sm">{t('chat.search.noneMeaning')}</Text>
          {result.suggestions.length > 0 && (
            <>
              <Text size="sm">{t('chat.search.suggestions')}</Text>
              <List size="sm">
                {result.suggestions.map((suggestion) => (
                  <List.Item key={suggestion}>{t(`chat.suggestions.${suggestion}`)}</List.Item>
                ))}
              </List>
            </>
          )}
        </>
      ) : (
        <Text size="sm">
          {t('chat.search.total', {
            count: result.documents,
            documents: formatCount(result.documents),
            passages: formatCount(result.passages),
          })}{' '}
          {result.shown < result.passages && t('chat.search.shown', { shown: formatCount(result.shown) })}
        </Text>
      )}
      {result.built_at && (
        <Text size="xs" c="dimmed">
          {t('chat.search.indexedAt', { date: formatDateTime(result.built_at) })}
        </Text>
      )}
      <Coverage
        reasons={result.reasons}
        notIndexed={result.summary?.not_indexed}
        excluded={result.excluded}
        supersededHidden={result.superseded_hidden}
        truncated={result.summary?.truncated}
      />
      {turn.sources.length > 0 && (
        <Stack gap="xs" component="ol" aria-label={t('chat.sources.title')} p={0} m={0}>
          {turn.sources.map((source) => (
            <SourceCard key={source.ordinal} projectId={projectId} source={source} />
          ))}
        </Stack>
      )}
    </Stack>
  );
}

/** Nombre visible de un grupo: estados traducidos y «sin valor» para la clave vacía. */
function groupLabel(t: TFunction, groupBy: string, key: string, label: string): string {
  if (groupBy === 'classification' || groupBy === 'version') return t(`chat.count.state.${key}`);
  return key === '' ? t('chat.count.noValue') : label;
}

function CountView({ turn }: { turn: Turn }) {
  const { t } = useTranslation();
  const result = turn.result as unknown as CountResult;
  const groupBy = String(turn.request.group_by ?? 'domain');
  return (
    <Stack gap="xs">
      <Text size="sm" fw={600}>
        {t('chat.count.total', { count: result.total, formatted: formatCount(result.total) })}
      </Text>
      <Table striped withTableBorder>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{t(`chat.groupBy.${groupBy}`)}</Table.Th>
            <Table.Th style={{ textAlign: 'right' }}>{t('chat.count.documents')}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {result.groups.map((group) => (
            <Table.Tr key={group.key}>
              <Table.Td>{groupLabel(t, groupBy, group.key, group.label)}</Table.Td>
              <Table.Td style={{ textAlign: 'right' }}>{formatCount(group.count)}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      {result.groups_total > result.groups.length && (
        <Text size="xs" c="dimmed">
          {t('chat.count.moreGroups', { shown: result.groups.length, total: result.groups_total })}
        </Text>
      )}
      <Coverage
        reasons={result.reasons}
        excluded={result.excluded}
        supersededHidden={result.superseded_hidden}
      />
    </Stack>
  );
}

function ListView({
  projectId,
  conversationId,
  turn,
}: {
  projectId: number;
  conversationId: number;
  turn: Turn;
}) {
  const { t } = useTranslation();
  const result = turn.result as unknown as ListResult;
  const [page, setPage] = useState(1);
  const more = useListItems(projectId, conversationId, turn.id, page);
  const items: ListItem[] = page === 1 ? result.items : (more.data?.items ?? []);
  const total = page === 1 ? result.total : (more.data?.total ?? result.total);
  const pages = Math.max(1, Math.ceil(total / LIST_PAGE));
  return (
    <Stack gap="xs">
      <Text size="sm" fw={600}>
        {t('chat.list.total', { count: total, formatted: formatCount(total) })}
        {pages > 1 && ` ${t('chat.list.page', { page, pages })}`}
      </Text>
      {more.isError && <ErrorAlert error={more.error} />}
      {page > 1 && more.isPending && (
        <Center aria-busy="true">
          <Loader size="sm" aria-label={t('common.loading')} />
        </Center>
      )}
      {items.length > 0 && (
        <Table striped withTableBorder aria-busy={more.isFetching}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('chat.list.title')}</Table.Th>
              <Table.Th>{t('chat.list.path')}</Table.Th>
              <Table.Th>{t('chat.list.material')}</Table.Th>
              <Table.Th>{t('chat.list.version')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {items.map((item) => (
              <Table.Tr key={item.key}>
                <Table.Td>{item.title}</Table.Td>
                <Table.Td style={{ wordBreak: 'break-all' }}>
                  <Text size="xs" ff="monospace">
                    {item.folder ? `${item.folder}/${item.path}` : item.path}
                  </Text>
                </Table.Td>
                <Table.Td>{item.material_type_name ?? item.material_type ?? '—'}</Table.Td>
                <Table.Td>
                  {t(
                    `chat.count.state.${item.is_current === null ? 'no_group' : item.is_current ? 'current' : 'superseded'}`,
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {pages > 1 && <Pagination size="sm" total={pages} value={page} onChange={setPage} />}
      <Coverage
        reasons={result.reasons}
        excluded={result.excluded}
        supersededHidden={result.superseded_hidden}
      />
    </Stack>
  );
}

/** Resultado de un turno sin IA: resultados (lista, tabla, recuentos), nunca prosa redactada (§6). */
export function TurnResult({
  projectId,
  conversationId,
  turn,
}: {
  projectId: number;
  conversationId: number;
  turn: Turn;
}) {
  const { t } = useTranslation();
  if (turn.state === 'restricted' || turn.result === null) {
    return <Alert color="gray">{t('chat.turn.restricted')}</Alert>;
  }
  if (turn.state === 'error') {
    return <Alert color="red">{t('chat.turn.error')}</Alert>;
  }
  if (turn.operation === 'count') return <CountView turn={turn} />;
  if (turn.operation === 'list')
    return <ListView projectId={projectId} conversationId={conversationId} turn={turn} />;
  return <SearchView projectId={projectId} turn={turn} />;
}
