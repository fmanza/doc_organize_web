import { Button, Card, Group, Select, Stack, Switch, Text, Title } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { api, ensureOk, unwrap } from '../../api/client';
import type { components } from '../../api/schema';
import { ErrorAlert } from '../../components/ErrorAlert';
import { canDo, type ProjectOut } from './useProjects';

type ScheduleIn = components['schemas']['ScheduleIn'];
type ScheduleOut = components['schemas']['ScanScheduleOut'];

const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6] as const;
const HOURS = Array.from({ length: 24 }, (_, hour) => hour);

function useSchedule(projectId: number) {
  const client = useQueryClient();
  const key = ['projects', projectId, 'scan-schedule'];
  const query = useQuery({
    queryKey: key,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/projects/{project_id}/scan-schedule', {
          params: { path: { project_id: projectId } },
        }),
      ),
  });
  const save = useMutation({
    mutationFn: async (body: ScheduleIn) =>
      unwrap(
        await api.PUT('/api/v1/projects/{project_id}/scan-schedule', {
          params: { path: { project_id: projectId } },
          body,
        }),
      ),
    onSuccess: (saved) => client.setQueryData(key, saved),
  });
  const remove = useMutation({
    mutationFn: async () =>
      ensureOk(
        await api.DELETE('/api/v1/projects/{project_id}/scan-schedule', {
          params: { path: { project_id: projectId } },
        }),
      ),
    onSuccess: () => client.setQueryData(key, null),
  });
  return { query, save, remove };
}

function draftFrom(schedule: ScheduleOut | null | undefined): ScheduleIn {
  return schedule
    ? {
        frequency: schedule.frequency,
        weekday: schedule.weekday,
        hour: schedule.hour,
        enabled: schedule.enabled,
        scan: schedule.scan,
      }
    : { frequency: 'daily', weekday: null, hour: 2, enabled: true };
}

/**
 * Re-escaneo programado del proyecto (web 3.16): diario o semanal a una hora, de todas las carpetas, sin «forzar
 * reconversión». Lo ve cualquier miembro y lo cambia un editor; se lanza en nombre de quien lo guarda.
 */
export function ProjectScheduleCard({ project }: { project: ProjectOut }) {
  const { t, i18n } = useTranslation();
  const editable = canDo(project, 'editor');
  const { query, save, remove } = useSchedule(project.id);
  const schedule = query.data;
  const [draft, setDraft] = useState<ScheduleIn | null>(null);
  const editing = draft !== null;
  const weekdayName = (day: number) =>
    // 2024-01-01 fue lunes: el día 0 de la API.
    new Date(Date.UTC(2024, 0, 1 + day)).toLocaleDateString(i18n.language, {
      weekday: 'long',
      timeZone: 'UTC',
    });
  const when = (value: string | null) => (value ? new Date(value).toLocaleString(i18n.language) : '—');

  return (
    <Card withBorder component="section" aria-label={t('projects.schedule.title')} id="scan-schedule">
      <Group justify="space-between" mb="xs">
        <Title order={3} size="h4">
          {t('projects.schedule.title')}
        </Title>
        {editable && !editing && (
          <Button size="xs" variant="light" onClick={() => setDraft(draftFrom(schedule))}>
            {schedule ? t('common.edit') : t('projects.schedule.create')}
          </Button>
        )}
      </Group>
      <Text size="sm" c="dimmed" mb="sm">
        {t('projects.schedule.intro')}
      </Text>
      {query.isError && <ErrorAlert error={query.error} />}
      {!editing && schedule === null && <Text size="sm">{t('projects.schedule.none')}</Text>}
      {!editing && schedule && (
        <Stack gap={4}>
          <Text size="sm">
            {schedule.frequency === 'weekly' && schedule.weekday !== null
              ? t('projects.schedule.summaryWeekly', {
                  day: weekdayName(schedule.weekday),
                  hour: schedule.hour,
                  zone: schedule.timezone,
                })
              : t('projects.schedule.summaryDaily', { hour: schedule.hour, zone: schedule.timezone })}
            {!schedule.enabled && ` (${t('projects.schedule.paused')})`}
          </Text>
          {schedule.enabled && (
            <Text size="sm" c="dimmed">
              {t('projects.schedule.next', { when: when(schedule.next_run_at) })}
            </Text>
          )}
          {schedule.last_status && (
            <Text size="sm" c={schedule.last_status === 'failed' ? 'red' : 'dimmed'}>
              {t(`projects.schedule.last.${schedule.last_status}`, { when: when(schedule.last_fired_at) })}
              {schedule.last_status === 'failed' &&
                ` ${t(`notifications.reasons.${schedule.last_error_code ?? 'unknown'}`, {
                  defaultValue: t('notifications.reasons.unknown'),
                })}`}{' '}
              {schedule.last_run_id && (
                <Link to={`/runs/${schedule.last_run_id}`}>{t('notifications.openRun')}</Link>
              )}
            </Text>
          )}
        </Stack>
      )}
      {editing && (
        <Stack gap="sm">
          <Group grow align="flex-start">
            <Select
              label={t('projects.schedule.frequency')}
              data={[
                { value: 'daily', label: t('projects.schedule.daily') },
                { value: 'weekly', label: t('projects.schedule.weekly') },
              ]}
              value={draft.frequency}
              allowDeselect={false}
              onChange={(value) =>
                setDraft({
                  ...draft,
                  frequency: value === 'weekly' ? 'weekly' : 'daily',
                  weekday: value === 'weekly' ? (draft.weekday ?? 0) : null,
                })
              }
            />
            {draft.frequency === 'weekly' && (
              <Select
                label={t('projects.schedule.weekday')}
                data={WEEKDAYS.map((day) => ({ value: String(day), label: weekdayName(day) }))}
                value={String(draft.weekday ?? 0)}
                allowDeselect={false}
                onChange={(value) => setDraft({ ...draft, weekday: Number(value ?? 0) })}
              />
            )}
            <Select
              label={t('projects.schedule.hour', { zone: schedule?.timezone ?? 'UTC' })}
              data={HOURS.map((hour) => ({
                value: String(hour),
                label: `${String(hour).padStart(2, '0')}:00`,
              }))}
              value={String(draft.hour)}
              allowDeselect={false}
              onChange={(value) => setDraft({ ...draft, hour: Number(value ?? 0) })}
            />
          </Group>
          <Switch
            label={t('projects.schedule.enabled')}
            checked={draft.enabled ?? true}
            onChange={(event) => setDraft({ ...draft, enabled: event.currentTarget.checked })}
          />
          <Text size="xs" c="dimmed">
            {t('projects.schedule.onBehalf')}
          </Text>
          {(save.isError || remove.isError) && <ErrorAlert error={save.error ?? remove.error} />}
          <Group justify="space-between">
            {schedule ? (
              <Button
                variant="subtle"
                color="red"
                loading={remove.isPending}
                onClick={() => remove.mutate(undefined, { onSuccess: () => setDraft(null) })}
              >
                {t('projects.schedule.remove')}
              </Button>
            ) : (
              <span />
            )}
            <Group>
              <Button variant="default" onClick={() => setDraft(null)}>
                {t('common.cancel')}
              </Button>
              <Button
                loading={save.isPending}
                onClick={() => save.mutate(draft, { onSuccess: () => setDraft(null) })}
              >
                {t('common.save')}
              </Button>
            </Group>
          </Group>
        </Stack>
      )}
    </Card>
  );
}
