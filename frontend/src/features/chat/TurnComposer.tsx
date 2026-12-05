import {
  Button,
  Checkbox,
  Fieldset,
  Group,
  MultiSelect,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ROOT_FOLDER } from '../documents/useDocuments';
import type {
  ChatScope,
  GroupBy,
  ListFilter,
  Operation,
  ScopeOptions,
  SearchMode,
  TurnCreate,
} from './useChat';

const GROUP_BYS: GroupBy[] = ['domain', 'material_type', 'folder', 'classification', 'version'];
const SEARCH_MODES: SearchMode[] = ['auto', 'words', 'phrase', 'code'];
const LIST_FILTERS: ListFilter[] = ['all', 'domain', 'material_type', 'unclassified'];

interface TurnComposerProps {
  options: ScopeOptions | undefined;
  scope: ChatScope;
  onScopeChange: (scope: ChatScope) => void;
  pending: boolean;
  onSubmit: (body: Omit<TurnCreate, 'client_turn_id'>) => void;
}

/** Formulario del modo «Buscar sin IA»: operación, texto o agrupación, y el ámbito siempre visible (§5, §10). */
export function TurnComposer({ options, scope, onScopeChange, pending, onSubmit }: TurnComposerProps) {
  const { t } = useTranslation();
  const [operation, setOperation] = useState<Operation>('search');
  const [text, setText] = useState('');
  const [mode, setMode] = useState<SearchMode>('auto');
  const [includeHidden, setIncludeHidden] = useState(false);
  const [groupBy, setGroupBy] = useState<GroupBy>('domain');
  const [listFilter, setListFilter] = useState<ListFilter>('all');
  const [listValue, setListValue] = useState<string | null>(null);

  const needsValue = listFilter === 'domain' || listFilter === 'material_type';
  const valueOptions = (listFilter === 'domain' ? options?.domains : options?.material_types) ?? [];
  const canSubmit =
    !pending &&
    (operation !== 'search' || text.trim() !== '') &&
    (operation !== 'list' || !needsValue || listValue !== null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!canSubmit) return;
    onSubmit({
      operation,
      scope,
      text: operation === 'search' ? text.trim() : null,
      search_mode: mode,
      include_hidden: includeHidden,
      group_by: groupBy,
      list_filter: listFilter,
      list_value: needsValue ? listValue : null,
    });
  };

  const folderOptions = (options?.folders ?? []).map((folder) => ({
    value: folder === '' ? ROOT_FOLDER : folder,
    label: folder === '' ? t('documents.rootFolder') : folder,
  }));
  const optionData = (items: { key: string; label: string; documents: number }[]) =>
    items.map((item) => ({
      value: item.key,
      label: `${item.key === '' ? t('chat.count.noValue') : item.label} (${item.documents})`,
    }));

  return (
    <form onSubmit={submit} aria-label={t('chat.composer.title')}>
      <Stack gap="sm">
        <SegmentedControl
          value={operation}
          onChange={(value) => setOperation(value as Operation)}
          data={(['search', 'count', 'list'] as const).map((op) => ({
            value: op,
            label: t(`chat.operation.${op}`),
          }))}
          aria-label={t('chat.composer.operation')}
        />
        {operation === 'search' && (
          <Group align="flex-end" wrap="wrap">
            <TextInput
              label={t('chat.composer.text')}
              description={t('chat.composer.textHint')}
              value={text}
              maxLength={200}
              onChange={(event) => setText(event.currentTarget.value)}
              style={{ flex: 1, minWidth: 220 }}
            />
            <Select
              label={t('chat.composer.mode')}
              value={mode}
              allowDeselect={false}
              onChange={(value) => setMode((value ?? 'auto') as SearchMode)}
              data={SEARCH_MODES.map((value) => ({ value, label: t(`chat.mode.${value}`) }))}
            />
          </Group>
        )}
        {operation === 'search' && (
          <Checkbox
            label={t('chat.composer.includeHidden')}
            checked={includeHidden}
            onChange={(event) => setIncludeHidden(event.currentTarget.checked)}
          />
        )}
        {operation === 'count' && (
          <Select
            label={t('chat.composer.groupBy')}
            value={groupBy}
            allowDeselect={false}
            onChange={(value) => setGroupBy((value ?? 'domain') as GroupBy)}
            data={GROUP_BYS.map((value) => ({ value, label: t(`chat.groupBy.${value}`) }))}
          />
        )}
        {operation === 'list' && (
          <Group align="flex-end" wrap="wrap">
            <Select
              label={t('chat.composer.listFilter')}
              value={listFilter}
              allowDeselect={false}
              onChange={(value) => {
                setListFilter((value ?? 'all') as ListFilter);
                setListValue(null);
              }}
              data={LIST_FILTERS.map((value) => ({ value, label: t(`chat.listFilter.${value}`) }))}
            />
            {needsValue && (
              <Select
                label={t(`chat.listFilter.${listFilter}`)}
                value={listValue}
                searchable
                onChange={setListValue}
                data={optionData(valueOptions)}
              />
            )}
          </Group>
        )}
        <Fieldset legend={t('chat.scope.title')} variant="filled">
          <Stack gap="xs">
            <Group wrap="wrap">
              <SegmentedControl
                size="xs"
                value={scope.corpus}
                onChange={(value) => onScopeChange({ ...scope, corpus: value as ChatScope['corpus'] })}
                aria-label={t('chat.scope.corpus')}
                data={[
                  { value: 'context', label: t('chat.scope.context') },
                  { value: 'all', label: t('chat.scope.all') },
                ]}
              />
              <SegmentedControl
                size="xs"
                value={scope.versions}
                onChange={(value) => onScopeChange({ ...scope, versions: value as ChatScope['versions'] })}
                aria-label={t('chat.scope.versions')}
                data={[
                  { value: 'current', label: t('chat.scope.current') },
                  { value: 'all', label: t('chat.scope.historical') },
                ]}
              />
            </Group>
            {scope.corpus === 'all' && (
              <Text size="xs" c="dimmed">
                {t('chat.scope.allHint')}
              </Text>
            )}
            <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="xs">
              <MultiSelect
                size="xs"
                label={t('chat.scope.folders')}
                placeholder={scope.folders?.length ? undefined : t('chat.scope.any')}
                data={folderOptions}
                value={scope.folders ?? []}
                onChange={(folders) => onScopeChange({ ...scope, folders })}
                clearable
              />
              {options?.has_context && (
                <>
                  <MultiSelect
                    size="xs"
                    label={t('chat.scope.domains')}
                    placeholder={scope.domains?.length ? undefined : t('chat.scope.any')}
                    data={optionData(options.domains)}
                    value={scope.domains ?? []}
                    onChange={(domains) => onScopeChange({ ...scope, domains })}
                    searchable
                    clearable
                  />
                  <MultiSelect
                    size="xs"
                    label={t('chat.scope.materialTypes')}
                    placeholder={scope.material_types?.length ? undefined : t('chat.scope.any')}
                    data={optionData(options.material_types)}
                    value={scope.material_types ?? []}
                    onChange={(material_types) => onScopeChange({ ...scope, material_types })}
                    searchable
                    clearable
                  />
                  {options.axes.length > 0 && (
                    <MultiSelect
                      size="xs"
                      label={t('chat.scope.axes')}
                      placeholder={scope.axes?.length ? undefined : t('chat.scope.any')}
                      data={options.axes.map((axis) => ({
                        group: axis.name,
                        items: axis.values.map((value) => ({
                          value: `${axis.key}:${value.key}`,
                          label: `${value.label} (${value.documents})`,
                        })),
                      }))}
                      value={scope.axes ?? []}
                      onChange={(axes) => onScopeChange({ ...scope, axes })}
                      searchable
                      clearable
                    />
                  )}
                </>
              )}
            </SimpleGrid>
          </Stack>
        </Fieldset>
        <Group justify="flex-end">
          <Button type="submit" loading={pending} disabled={!canSubmit}>
            {t(`chat.operation.${operation}`)}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
