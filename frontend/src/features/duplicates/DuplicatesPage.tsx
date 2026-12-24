import {
  Alert,
  Anchor,
  Button,
  Card,
  Center,
  Group,
  Loader,
  SegmentedControl,
  Select,
  Stack,
  Text,
  Title,
} from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router';

import { BackLink } from '../../components/BackLink';
import { ErrorAlert } from '../../components/ErrorAlert';
import { PageControls } from '../../components/Paging';
import { SearchBox, SortSelect } from '../../components/listing';
import { formatCount, formatDateTime } from '../../components/format';
import { canDo } from '../projects/useProjects';
import { RunResult } from '../runs/RunResult';
import { ApplyModal } from './ApplyModal';
import { GroupCard } from './GroupCard';
import { SearchCard } from './SearchCard';
import { decision, DEFAULT_POLICY, type DuplicateReason, type KeepPolicy } from './useDuplicates';
import { GROUP_SORT, useDuplicatesPage } from './useDuplicatesPage';

const REASONS: readonly DuplicateReason[] = [
  'exact_duplicate',
  'version_conflict',
  'fuzzy_name_match',
  'same_content',
  'semantic_content_match',
];

/**
 * Resolutor de duplicados en dos pasos (sustituye a `duplicates_resolver.html.j2`): buscar (vista previa, sin tocar
 * ficheros), revisar grupo a grupo qué se conserva y aplicar solo lo confirmado.
 */
export function DuplicatesPage() {
  const { t } = useTranslation();
  const projectId = Number(useParams().projectId);
  const {
    project,
    last,
    search,
    reason,
    filterReason,
    list,
    runId,
    policy,
    overrides,
    updateReview,
    override,
    preview,
    groups,
  } = useDuplicatesPage(projectId);
  const { paging } = list;
  const [applying, setApplying] = useState(false);

  if (project.isPending || last.isPending) {
    return (
      <Center>
        <Loader aria-label={t('common.loading')} />
      </Center>
    );
  }
  if (project.isError) {
    return <ErrorAlert error={project.error} />;
  }
  if (last.isError) {
    return <ErrorAlert error={last.error} />;
  }
  const canEdit = canDo(project.data, 'editor');
  const lastApply = last.data.apply;
  const reviewed = preview.data;
  const appliedAfter =
    lastApply && reviewed && new Date(lastApply.created_at) > new Date(reviewed.created_at);

  return (
    <Stack>
      <BackLink to={`/projects/${projectId}`}>{t('duplicates.back', { name: project.data.name })}</BackLink>
      <Title order={2}>{t('duplicates.title')}</Title>
      <Text c="dimmed">{t('duplicates.intro')}</Text>
      {last.data.exclusions_changed && (
        <Alert color="yellow" title={t('duplicates.exclusionsChanged.title')}>
          {t('duplicates.exclusionsChanged.body')}
        </Alert>
      )}

      {last.data.rules_changed && (
        <Alert color="yellow" title={t('duplicates.rulesChanged.title')}>
          {t('duplicates.rulesChanged.body')}
        </Alert>
      )}

      {canEdit && <SearchCard search={search} />}

      {lastApply && (
        <Alert color={appliedAfter ? 'orange' : 'gray'}>
          {t(appliedAfter ? 'duplicates.appliedAfter' : 'duplicates.lastApply', {
            date: formatDateTime(lastApply.finished_at ?? lastApply.created_at),
          })}{' '}
          <Anchor component={Link} to={`/runs/${lastApply.id}`}>
            {t('duplicates.openRun')}
          </Anchor>
        </Alert>
      )}

      {runId === null ? (
        <Text c="dimmed">{t('duplicates.noPreview')}</Text>
      ) : preview.isError ? (
        <ErrorAlert error={preview.error} />
      ) : !reviewed ? (
        <Center>
          <Loader aria-label={t('common.loading')} />
        </Center>
      ) : reviewed.status !== 'succeeded' ? (
        <Alert color="gray">
          {t('duplicates.previewNotReady')}{' '}
          <Anchor component={Link} to={`/runs/${reviewed.id}`}>
            {t('duplicates.openRun')}
          </Anchor>
        </Alert>
      ) : (
        <>
          <Card withBorder>
            <Group justify="space-between" mb="xs">
              <Title order={3} size="h4">
                {t('duplicates.preview', { date: formatDateTime(reviewed.finished_at) })}
              </Title>
              <Anchor component={Link} to={`/runs/${reviewed.id}`} size="sm">
                {t('duplicates.openRun')}
              </Anchor>
            </Group>
            {reviewed.result && <RunResult result={reviewed.result} />}
          </Card>

          <Group align="flex-end" justify="space-between">
            <SegmentedControl
              value={reason ?? 'all'}
              onChange={(value) => filterReason(value === 'all' ? null : (value as DuplicateReason))}
              data={[
                { value: 'all', label: t('duplicates.reasons.all') },
                ...REASONS.map((value) => ({ value, label: t(`duplicates.reasons.${value}`) })),
              ]}
            />
            <Group align="flex-end">
              <Select
                label={t('duplicates.policy.label')}
                value={policy}
                onChange={(value) => updateReview({ policy: (value as KeepPolicy | null) ?? DEFAULT_POLICY })}
                allowDeselect={false}
                w={320}
                data={(['recommended', 'oldest', 'newest', 'shortest'] as const).map((value) => ({
                  value,
                  label: t(`duplicates.policy.${value}`),
                }))}
              />
              {Object.keys(overrides).length > 0 && (
                <Button variant="subtle" onClick={() => updateReview({ overrides: {} })}>
                  {t('duplicates.resetChoices')}
                </Button>
              )}
              {canEdit && (
                <Button
                  color="orange"
                  onClick={() => setApplying(true)}
                  disabled={
                    !reviewed.result || reviewed.result.groups === 0 || last.data.rules_changed === true
                  }
                >
                  {t('duplicates.applyButton')}
                </Button>
              )}
            </Group>
          </Group>

          <Group align="flex-end">
            <SearchBox value={list.q} onChange={list.setQ} label={t('duplicates.groupSearch')} />
            <SortSelect
              state={list}
              label={t('listing.sortLabel')}
              options={GROUP_SORT.map((value) => ({ value, label: t(`duplicates.sort.${value}`) }))}
            />
          </Group>
          {groups.isError ? (
            <ErrorAlert error={groups.error} />
          ) : !groups.data ? (
            <Center>
              <Loader aria-label={t('common.loading')} />
            </Center>
          ) : groups.data.total === 0 ? (
            <Text c="dimmed" role="status">
              {t(list.q ? 'listing.empty' : 'duplicates.empty')}
            </Text>
          ) : (
            <>
              <Text size="sm" role="status">
                {t('duplicates.total', {
                  count: groups.data.total,
                  formatted: formatCount(groups.data.total),
                })}
              </Text>
              {groups.data.items.map((group, index) => (
                <GroupCard
                  key={group.group_id}
                  number={paging.offset + index + 1}
                  manual={overrides[group.group_id]?.keep !== undefined}
                  projectId={projectId}
                  group={group}
                  choice={decision(group, policy, overrides)}
                  editable={canEdit}
                  onChange={(change) => override(group.group_id, change)}
                />
              ))}
              <PageControls state={paging} total={groups.data.total} label={t('duplicates.pages')} />
            </>
          )}
          {applying && (
            <ApplyModal
              projectId={projectId}
              projectName={project.data.name}
              groupsRunId={reviewed.id}
              policy={policy}
              overrides={overrides}
              canMove={canDo(project.data, 'owner') && project.data.source_location.access === 'rw'}
              onClose={() => setApplying(false)}
            />
          )}
        </>
      )}
    </Stack>
  );
}
