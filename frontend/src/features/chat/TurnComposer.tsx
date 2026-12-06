import {
  Alert,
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
  Textarea,
  TextInput,
} from '@mantine/core';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { type Assistant, usePublishedAssistants } from '../assistants/useAssistants';
import { ROOT_FOLDER } from '../documents/useDocuments';
import { AssistantFields } from './AssistantFields';
import { type VariableValues, variablesBody, variablesComplete } from './assistantValues';
import {
  AI_OPERATIONS,
  type AiOperation,
  type ChatAi,
  type ChatScope,
  type GroupBy,
  type ListFilter,
  QUESTION_MAX,
  type ScopeOptions,
  type SearchMode,
  type SearchOperation,
  type TurnCreate,
} from './useChat';
import { type DocumentChoice, DocumentPicker } from './DocumentPicker';

const GROUP_BYS: GroupBy[] = ['domain', 'material_type', 'folder', 'classification', 'version'];
const SEARCH_MODES: SearchMode[] = ['auto', 'words', 'phrase', 'code'];
const LIST_FILTERS: ListFilter[] = ['all', 'domain', 'material_type', 'unclassified'];

type ComposerMode = 'search' | 'ai';

/** Aviso de destino antes de enviar (§10): qué sale, a qué modelo y si el servicio es local o externo. */
function DestinationNotice({ ai, operation }: { ai: ChatAi; operation: AiOperation }) {
  const { t } = useTranslation();
  const values = {
    count: ai.max_passages,
    model: ai.model ?? '',
    destination:
      ai.destination === 'external' ? t('chat.ai.destination.external') : t('chat.ai.destination.local'),
  };
  return (
    <Alert role="note" color={ai.destination === 'external' ? 'orange' : 'blue'} variant="light">
      <Text size="sm">
        {operation === 'answer'
          ? t('chat.ai.notice.answer', values)
          : operation === 'summarize'
            ? t('chat.ai.notice.summarize', values)
            : t('chat.ai.notice.compare', values)}
      </Text>
      {ai.destination === 'external' && ai.local_only_folders > 0 && (
        <Text size="sm">{t('chat.ai.notice.localOnly', { count: ai.local_only_folders })}</Text>
      )}
      <Text size="xs" c="dimmed">
        {t('chat.ai.stopHint')}
      </Text>
    </Alert>
  );
}

interface TurnComposerProps {
  projectId: number;
  options: ScopeOptions | undefined;
  scope: ChatScope;
  onScopeChange: (scope: ChatScope) => void;
  pending: boolean;
  /** Ya hay una respuesta con IA en curso en la conversación (el servidor rechazaría otra con 409). */
  aiBusy?: boolean;
  onSubmit: (body: Omit<TurnCreate, 'client_turn_id'>) => void;
}

/**
 * Formulario de la consulta (§5, §10): modo «Buscar sin IA» (buscar, contar, listar) o «Responder con IA» (preguntar,
 * resumir un documento, comparar dos versiones), con el ámbito siempre visible. El modo IA aparece deshabilitado, con
 * el motivo, mientras no está disponible, y avisa del destino de los datos antes de enviar.
 */
export function TurnComposer({
  projectId,
  options,
  scope,
  onScopeChange,
  pending,
  aiBusy = false,
  onSubmit,
}: TurnComposerProps) {
  const { t } = useTranslation();
  const ai = options?.ai;
  const [chosenMode, setMode] = useState<ComposerMode>('search');
  const mode: ComposerMode = chosenMode === 'ai' && ai?.available ? 'ai' : 'search';
  const [searchOperation, setSearchOperation] = useState<SearchOperation>('search');
  const [aiOperation, setAiOperation] = useState<AiOperation>('answer');
  const operation = mode === 'ai' ? aiOperation : searchOperation;
  const [text, setText] = useState('');
  const [question, setQuestion] = useState('');
  const [instructions, setInstructions] = useState('');
  const [summaryDoc, setSummaryDoc] = useState<DocumentChoice | null>(null);
  const [versionA, setVersionA] = useState<DocumentChoice | null>(null);
  const [versionB, setVersionB] = useState<DocumentChoice | null>(null);
  const [searchMode, setSearchMode] = useState<SearchMode>('auto');
  const [includeHidden, setIncludeHidden] = useState(false);
  const [groupBy, setGroupBy] = useState<GroupBy>('domain');
  const [listFilter, setListFilter] = useState<ListFilter>('all');
  const [listValue, setListValue] = useState<string | null>(null);
  const [assistantRef, setAssistantRef] = useState<string | null>(null);
  const [variables, setVariables] = useState<VariableValues>({});
  const published = usePublishedAssistants(projectId, true);
  // Solo los del modo elegido: «Buscar sin IA» usa plantillas de búsqueda; «Responder con IA», el resto.
  const usable = (published.data?.items ?? []).filter(
    (item) => item.current_version !== null && (item.spec.operation === 'search') === (mode === 'search'),
  );
  const assistant: Assistant | undefined = usable.find((item) => item.ref === assistantRef);
  const hasTemplate = Boolean(assistant?.spec.template.trim());
  const chooseAssistant = (ref: string | null) => {
    setAssistantRef(ref);
    setVariables({});
    const chosen = usable.find((item) => item.ref === ref);
    if (chosen?.spec.operation === 'search') setSearchOperation('search');
    else if (chosen) setAiOperation(chosen.spec.operation as AiOperation);
  };

  const needsValue = listFilter === 'domain' || listFilter === 'material_type';
  const valueOptions = (listFilter === 'domain' ? options?.domains : options?.material_types) ?? [];
  const sameVersions = versionA !== null && versionA.value === versionB?.value;
  const blockedByActive = mode === 'ai' && aiBusy;
  const assistantReady = assistant !== undefined && variablesComplete(assistant, variables);
  const canSubmit =
    !pending &&
    !blockedByActive &&
    (assistant === undefined || assistantReady) &&
    (assistant === undefined || hasTemplate || operation !== 'answer' || question.trim() !== '') &&
    (assistant !== undefined || operation !== 'search' || text.trim() !== '') &&
    (operation !== 'list' || !needsValue || listValue !== null) &&
    (assistant !== undefined || operation !== 'answer' || question.trim() !== '') &&
    (assistant !== undefined || operation !== 'summarize' || summaryDoc !== null) &&
    (assistant !== undefined ||
      operation !== 'compare' ||
      (versionA !== null && versionB !== null && !sameVersions));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!canSubmit) return;
    const defaults = {
      scope,
      search_mode: searchMode,
      include_hidden: includeHidden,
      group_by: groupBy,
      list_filter: listFilter,
    };
    if (assistant && assistant.current_version !== null) {
      onSubmit({
        ...defaults,
        operation: assistant.spec.operation,
        text: hasTemplate ? null : question.trim() || null,
        assistant: {
          ref: assistant.ref,
          version: assistant.current_version,
          variables: variablesBody(variables),
        },
      });
      return;
    }
    if (operation === 'answer') {
      onSubmit({ ...defaults, operation, text: question.trim() });
    } else if (operation === 'summarize') {
      onSubmit({
        ...defaults,
        operation,
        output: summaryDoc?.value ?? null,
        text: instructions.trim() || null,
      });
    } else if (operation === 'compare') {
      onSubmit({ ...defaults, operation, outputs: [versionA?.value ?? '', versionB?.value ?? ''] });
    } else {
      onSubmit({
        ...defaults,
        operation,
        text: operation === 'search' ? text.trim() : null,
        list_value: needsValue ? listValue : null,
      });
    }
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
          value={mode}
          onChange={(value) => setMode(value as ComposerMode)}
          aria-label={t('chat.composer.kind')}
          data={[
            { value: 'search', label: t('chat.composer.kinds.search') },
            { value: 'ai', label: t('chat.composer.kinds.ai'), disabled: !ai?.available },
          ]}
        />
        {ai && !ai.available && (
          <Text size="sm" c="dimmed">
            {t('chat.ai.unavailable')}{' '}
            {ai.reason === 'not_classified'
              ? t('chat.ai.reason.not_classified')
              : ai.reason === 'external_not_allowed'
                ? t('chat.ai.reason.external_not_allowed')
                : t('chat.ai.reason.not_configured')}
          </Text>
        )}
        {mode === 'search' ? (
          <SegmentedControl
            value={searchOperation}
            onChange={(value) => {
              setSearchOperation(value as SearchOperation);
              setAssistantRef(null);
            }}
            data={(['search', 'count', 'list'] as const).map((op) => ({
              value: op,
              label: t(`chat.operation.${op}`),
            }))}
            aria-label={t('chat.composer.operation')}
          />
        ) : (
          <SegmentedControl
            value={aiOperation}
            onChange={(value) => {
              setAiOperation(value as AiOperation);
              setAssistantRef(null);
            }}
            data={AI_OPERATIONS.map((op) => ({ value: op, label: t(`chat.operation.${op}`) }))}
            aria-label={t('chat.composer.aiOperation')}
          />
        )}
        {usable.length > 0 && (
          <Select
            label={mode === 'search' ? t('chat.assistant.template') : t('chat.assistant.label')}
            placeholder={t('chat.assistant.none')}
            clearable
            searchable
            value={assistant?.ref ?? null}
            onChange={chooseAssistant}
            data={usable.map((item) => ({
              value: item.ref,
              label: t('chat.assistant.option', { name: item.spec.name, version: item.current_version }),
            }))}
          />
        )}
        {assistant && (
          <AssistantFields
            projectId={projectId}
            assistant={assistant}
            domains={(options?.domains ?? []).map((item) => ({ value: item.key, label: item.label }))}
            values={variables}
            onChange={setVariables}
          />
        )}
        {operation === 'answer' && !hasTemplate && (
          <Textarea
            label={t('chat.composer.question')}
            description={t('chat.composer.questionHint', { max: QUESTION_MAX })}
            value={question}
            maxLength={QUESTION_MAX}
            rows={3}
            onChange={(event) => setQuestion(event.currentTarget.value)}
          />
        )}
        {operation === 'summarize' && !assistant && (
          <>
            <DocumentPicker
              projectId={projectId}
              label={t('chat.composer.document')}
              value={summaryDoc}
              onChange={setSummaryDoc}
            />
            <Textarea
              label={t('chat.composer.instructions')}
              value={instructions}
              maxLength={QUESTION_MAX}
              rows={2}
              onChange={(event) => setInstructions(event.currentTarget.value)}
            />
          </>
        )}
        {operation === 'compare' && !assistant && (
          <>
            <Group align="flex-start" wrap="wrap">
              <DocumentPicker
                projectId={projectId}
                label={t('chat.composer.versionA')}
                value={versionA}
                onChange={setVersionA}
              />
              <DocumentPicker
                projectId={projectId}
                label={t('chat.composer.versionB')}
                value={versionB}
                onChange={setVersionB}
              />
            </Group>
            {sameVersions && (
              <Text size="sm" c="red">
                {t('chat.composer.sameDocument')}
              </Text>
            )}
          </>
        )}
        {operation === 'search' && !assistant && (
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
              value={searchMode}
              allowDeselect={false}
              onChange={(value) => setSearchMode((value ?? 'auto') as SearchMode)}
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
        {blockedByActive && (
          <Text size="sm" c="dimmed">
            {t('chat.ai.errors.chat_turn_active')}
          </Text>
        )}
        {mode === 'ai' && ai ? (
          <DestinationNotice ai={ai} operation={aiOperation} />
        ) : (
          <Text size="xs" c="dimmed">
            {t('chat.noAi')}
          </Text>
        )}
        <Group justify="flex-end">
          <Button type="submit" loading={pending} disabled={!canSubmit}>
            {t(`chat.operation.${operation}`)}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
