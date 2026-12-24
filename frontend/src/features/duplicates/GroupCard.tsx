import { Badge, Button, Card, Checkbox, Group, Radio, Table, Text, Anchor } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { formatBytes, formatDateTime } from '../../components/format';
import { SortableTh } from '../../components/listing';
import { sortRows, useLocalSort } from '../../components/useListState';
import { CompareModal } from './CompareModal';
import type { DuplicateGroup, DuplicateReason, GroupOverride } from './useDuplicates';

const REASON_COLOR: Record<DuplicateReason, string> = {
  exact_duplicate: 'blue',
  version_conflict: 'grape',
  fuzzy_name_match: 'orange',
  same_content: 'teal',
  semantic_content_match: 'cyan',
};
/** Motivos por contenido (2.2): tienen similitud y se pueden comparar lado a lado. */
const CONTENT_REASONS: ReadonlySet<DuplicateReason> = new Set(['same_content', 'semantic_content_match']);

function percent(value: number): string {
  return `${Math.round(value * 100)} %`;
}

/** Miembros que se ven de un grupo plegado. */
const FOLDED_MEMBERS = 5;

interface GroupCardProps {
  /** Posición del grupo en la búsqueda (para su nombre accesible). */
  number: number;
  manual: boolean;
  projectId: number;
  group: DuplicateGroup;
  choice: { include: boolean; keep: string };
  editable: boolean;
  onChange: (change: GroupOverride) => void;
}

type Member = DuplicateGroup['members'][number];
type MemberSort = 'document' | 'size' | 'modified' | 'hash';

function memberValue(member: Member, key: MemberSort): string | number | null {
  switch (key) {
    case 'document':
      return member.key;
    case 'size':
      return member.size_bytes;
    case 'modified':
      return member.modified_at;
    case 'hash':
      return member.sha256;
  }
}

/** Un grupo con sus documentos lado a lado: cuál se conserva y si el grupo se aplica. */
export function GroupCard({ number, manual, projectId, group, choice, editable, onChange }: GroupCardProps) {
  const { t } = useTranslation();
  const name = `keep-${group.group_id}`;
  const label = { number, name: group.members[0]?.path.split('/').at(-1) ?? '' };
  const [expanded, setExpanded] = useState(false);
  // Orden de los documentos del grupo (web 1.2.0): local, no va a la URL.
  const memberSort = useLocalSort<MemberSort>();
  const members = sortRows(group.members, memberSort, memberValue);
  // Un grupo grande se pliega a los primeros (y al que se conserva, si está más abajo): la página no se alarga.
  const folded = !expanded && members.length > FOLDED_MEMBERS;
  const visible = folded
    ? members.filter((member, index) => index < FOLDED_MEMBERS || member.key === choice.keep)
    : members;
  const hidden = group.members.length - visible.length;
  const [comparing, setComparing] = useState(false);
  const byContent = CONTENT_REASONS.has(group.reason);
  const semanticGroup = group.reason === 'semantic_content_match';
  return (
    <Card
      withBorder
      padding="sm"
      bg={choice.include ? 'var(--mantine-color-body)' : 'var(--mantine-color-default-hover)'}
    >
      <Group justify="space-between" mb="xs">
        <Group gap="xs">
          <Badge color={REASON_COLOR[group.reason]} variant="light">
            {t(`duplicates.reasons.${group.reason}`)}
          </Badge>
          {!choice.include && (
            <Badge color="gray" variant="outline">
              {t('duplicates.excluded')}
            </Badge>
          )}
          {manual && (
            <Badge color="teal" variant="outline">
              {t('duplicates.chosen')}
            </Badge>
          )}
          {semanticGroup && group.similarity != null && (
            <Badge color="cyan" variant="outline" title={t('duplicates.similarity.semanticHint')}>
              {t('duplicates.similarity.semantic', { value: percent(group.similarity) })}
            </Badge>
          )}
          {semanticGroup && group.lexical_similarity != null && (
            <Badge color="gray" variant="outline" title={t('duplicates.similarity.lexicalHint')}>
              {t('duplicates.similarity.lexical', { value: percent(group.lexical_similarity) })}
            </Badge>
          )}
          {group.contained && (
            <Badge color="yellow" variant="outline" title={t('duplicates.similarity.containedHint')}>
              {t('duplicates.similarity.contained')}
            </Badge>
          )}
          {byContent && (
            <Button size="compact-xs" variant="subtle" onClick={() => setComparing(true)}>
              {t('duplicates.compare.open')}
            </Button>
          )}
        </Group>
        <Checkbox
          label={t('duplicates.include')}
          aria-label={t('duplicates.includeGroup', label)}
          checked={choice.include}
          disabled={!editable}
          onChange={(event) => onChange({ include: event.currentTarget.checked })}
        />
      </Group>
      <Radio.Group
        name={name}
        value={choice.keep}
        onChange={(keep) => onChange({ keep })}
        label={t('duplicates.keepGroup', label)}
        size="xs"
      >
        <Table.ScrollContainer minWidth={640}>
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('duplicates.fields.keep')}</Table.Th>
                <SortableTh state={memberSort} sortKey="document">
                  {t('duplicates.fields.document')}
                </SortableTh>
                <SortableTh state={memberSort} sortKey="size">
                  {t('duplicates.fields.size')}
                </SortableTh>
                <SortableTh state={memberSort} sortKey="modified">
                  {t('duplicates.fields.modified')}
                </SortableTh>
                <SortableTh state={memberSort} sortKey="hash">
                  {t('duplicates.fields.hash')}
                </SortableTh>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {visible.map((member) => (
                <Table.Tr key={member.key}>
                  <Table.Td>
                    <Radio
                      value={member.key}
                      disabled={!editable}
                      aria-label={t('duplicates.keepMember', { path: member.key })}
                    />
                  </Table.Td>
                  <Table.Td>
                    <Text ff="monospace" size="sm" style={{ wordBreak: 'break-all' }}>
                      {member.key}
                    </Text>
                    {member.output_path && (
                      <Anchor
                        component={Link}
                        to={`/projects/${projectId}/documents/view?path=${encodeURIComponent(member.output_path)}`}
                        size="xs"
                      >
                        {t('duplicates.view')}
                      </Anchor>
                    )}
                  </Table.Td>
                  <Table.Td>{formatBytes(member.size_bytes)}</Table.Td>
                  <Table.Td>{formatDateTime(member.modified_at)}</Table.Td>
                  <Table.Td>
                    <Text ff="monospace" size="xs" title={member.sha256}>
                      {member.sha256.slice(0, 12)}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Radio.Group>
      {hidden > 0 && (
        <Button variant="subtle" size="xs" mt="xs" onClick={() => setExpanded(true)}>
          {t('duplicates.showAll', { count: hidden })}
        </Button>
      )}
      {comparing && <CompareModal projectId={projectId} group={group} onClose={() => setComparing(false)} />}
    </Card>
  );
}
