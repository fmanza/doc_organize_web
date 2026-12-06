import {
  Alert,
  Button,
  Checkbox,
  Code,
  Fieldset,
  Group,
  Modal,
  NumberInput,
  SegmentedControl,
  Select,
  Stack,
  TagsInput,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ErrorAlert } from '../../components/ErrorAlert';
import {
  type Assistant,
  type AssistantSpec,
  type AssistantVariable,
  EMPTY_SPEC,
  OPERATIONS,
  placeholders,
  useCreateAssistant,
  usePreview,
  usePublish,
  useSaveDraft,
  VARIABLE_TYPES,
} from './useAssistants';

/**
 * Crear o editar el borrador de un asistente o plantilla. Guardar no cambia lo publicado: publicar crea una versión
 * nueva, inmutable. La vista previa rellena la plantilla del borrador guardado sin llamar a ningún modelo.
 */
export function AssistantEditor({
  projectId,
  assistant,
  onClose,
}: {
  projectId: number;
  /** `null`: uno nuevo. */
  assistant: Assistant | null;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [spec, setSpec] = useState<AssistantSpec>(assistant?.spec ?? EMPTY_SPEC);
  const [scope, setScope] = useState<'personal' | 'project'>('personal');
  const [saved, setSaved] = useState<Assistant | null>(assistant);
  const [values, setValues] = useState<Record<string, string>>({});
  const create = useCreateAssistant(projectId);
  const save = useSaveDraft(projectId);
  const publish = usePublish(projectId);
  const preview = usePreview(projectId);
  const variables = spec.variables ?? [];
  const isTemplate = spec.kind === 'template';
  const usesInstructions = !isTemplate && spec.operation !== 'search';
  const unknown = placeholders(spec.template).filter(
    (name) => !variables.some((v) => v.name === name && ['text', 'enum', 'domain'].includes(v.type)),
  );

  const update = (patch: Partial<AssistantSpec>) => setSpec((current) => ({ ...current, ...patch }));
  const updateVariable = (index: number, patch: Partial<AssistantVariable>) =>
    update({ variables: variables.map((v, i) => (i === index ? { ...v, ...patch } : v)) });
  const body = (): AssistantSpec => ({ ...spec, instructions: usesInstructions ? spec.instructions : '' });

  const store = () => {
    if (saved) {
      save.mutate({ ref: saved.ref, spec: body(), lock: saved.lock_version }, { onSuccess: setSaved });
    } else {
      create.mutate({ spec: body(), scope }, { onSuccess: setSaved });
    }
  };
  const error = create.error ?? save.error ?? publish.error;

  return (
    <Modal
      opened
      onClose={onClose}
      size="xl"
      title={saved ? t('assistants.editor.edit', { name: saved.spec.name }) : t('assistants.editor.new')}
    >
      <Stack>
        <SegmentedControl
          value={spec.kind}
          onChange={(kind) => update({ kind: kind as AssistantSpec['kind'] })}
          aria-label={t('assistants.kind.label')}
          data={[
            { value: 'assistant', label: t('assistants.kind.assistant') },
            { value: 'template', label: t('assistants.kind.template') },
          ]}
        />
        <Text size="xs" c="dimmed">
          {isTemplate ? t('assistants.kind.templateHint') : t('assistants.kind.assistantHint')}
        </Text>
        {!saved && (
          <Select
            label={t('assistants.scope.label')}
            description={t('assistants.scope.hint')}
            value={scope}
            allowDeselect={false}
            onChange={(value) => setScope((value ?? 'personal') as 'personal' | 'project')}
            data={[
              { value: 'personal', label: t('assistants.scope.personal') },
              { value: 'project', label: t('assistants.scope.project') },
            ]}
          />
        )}
        <TextInput
          label={t('assistants.field.name')}
          required
          maxLength={120}
          value={spec.name}
          onChange={(event) => update({ name: event.currentTarget.value })}
        />
        <TextInput
          label={t('assistants.field.description')}
          maxLength={500}
          value={spec.description}
          onChange={(event) => update({ description: event.currentTarget.value })}
        />
        <Select
          label={t('assistants.field.operation')}
          value={spec.operation}
          allowDeselect={false}
          onChange={(value) => update({ operation: (value ?? 'answer') as AssistantSpec['operation'] })}
          data={OPERATIONS.map((op) => ({ value: op, label: t(`chat.operation.${op}`) }))}
        />
        {usesInstructions && (
          <Textarea
            label={t('assistants.field.instructions')}
            description={t('assistants.field.instructionsHint')}
            maxLength={4000}
            rows={3}
            value={spec.instructions}
            onChange={(event) => update({ instructions: event.currentTarget.value })}
          />
        )}
        <Textarea
          label={t('assistants.field.template')}
          description={t('assistants.field.templateHint')}
          maxLength={2000}
          rows={3}
          required={isTemplate}
          value={spec.template}
          onChange={(event) => update({ template: event.currentTarget.value })}
        />
        {unknown.length > 0 && (
          <Text size="sm" c="red">
            {t('assistants.field.unknownVariables', { names: unknown.join(', ') })}
          </Text>
        )}
        <Fieldset legend={t('assistants.variables.title')}>
          <Stack gap="xs">
            {variables.length === 0 && (
              <Text size="sm" c="dimmed">
                {t('assistants.variables.empty')}
              </Text>
            )}
            {variables.map((variable, index) => (
              <Group key={index} align="flex-end" wrap="wrap" gap="xs">
                <TextInput
                  label={t('assistants.variables.name')}
                  value={variable.name}
                  maxLength={32}
                  onChange={(event) => updateVariable(index, { name: event.currentTarget.value })}
                  w={140}
                />
                <TextInput
                  label={t('assistants.variables.label')}
                  value={variable.label}
                  maxLength={80}
                  onChange={(event) => updateVariable(index, { label: event.currentTarget.value })}
                  style={{ flex: 1, minWidth: 160 }}
                />
                <Select
                  label={t('assistants.variables.type')}
                  value={variable.type}
                  allowDeselect={false}
                  onChange={(value) =>
                    updateVariable(index, { type: (value ?? 'text') as AssistantVariable['type'] })
                  }
                  data={VARIABLE_TYPES.map((type) => ({
                    value: type,
                    label: t(`assistants.variables.types.${type}`),
                  }))}
                  w={170}
                />
                {variable.type === 'enum' && (
                  <TagsInput
                    label={t('assistants.variables.options')}
                    value={variable.options ?? []}
                    onChange={(options) => updateVariable(index, { options })}
                    style={{ flex: 1, minWidth: 200 }}
                  />
                )}
                <Checkbox
                  label={t('assistants.variables.required')}
                  checked={variable.required}
                  onChange={(event) => updateVariable(index, { required: event.currentTarget.checked })}
                  mb={8}
                />
                <Button
                  variant="subtle"
                  color="red"
                  size="xs"
                  aria-label={t('assistants.variables.remove', { name: variable.label || variable.name })}
                  onClick={() => update({ variables: variables.filter((_, i) => i !== index) })}
                  mb={4}
                >
                  {t('assistants.variables.removeShort')}
                </Button>
              </Group>
            ))}
            <Group>
              <Button
                variant="light"
                size="xs"
                disabled={variables.length >= 10}
                onClick={() =>
                  update({
                    variables: [
                      ...variables,
                      { name: '', label: '', type: 'text', required: true, max_length: 200, options: [] },
                    ],
                  })
                }
              >
                {t('assistants.variables.add')}
              </Button>
            </Group>
          </Stack>
        </Fieldset>
        <Group grow>
          <Select
            label={t('assistants.field.outputFormat')}
            value={spec.output_format}
            allowDeselect={false}
            onChange={(value) =>
              update({ output_format: (value ?? 'text') as AssistantSpec['output_format'] })
            }
            data={(['text', 'list', 'table'] as const).map((value) => ({
              value,
              label: t(`assistants.outputFormat.${value}`),
            }))}
          />
          <NumberInput
            label={t('assistants.field.maxPassages')}
            description={t('assistants.field.limitHint')}
            min={1}
            max={100}
            value={spec.limits?.max_passages ?? ''}
            onChange={(value) =>
              update({ limits: { ...spec.limits, max_passages: typeof value === 'number' ? value : null } })
            }
          />
        </Group>
        {error != null && <ErrorAlert error={error} />}
        {saved && (
          <Fieldset legend={t('assistants.preview.title')}>
            <Stack gap="xs">
              {variables
                .filter((v) => v.name)
                .map((variable) => (
                  <TextInput
                    key={variable.name}
                    label={variable.label || variable.name}
                    value={values[variable.name] ?? ''}
                    onChange={(event) => {
                      const text = event.currentTarget.value;
                      setValues((current) => ({ ...current, [variable.name]: text }));
                    }}
                  />
                ))}
              <Group>
                <Button
                  variant="light"
                  size="xs"
                  loading={preview.isPending}
                  onClick={() =>
                    preview.mutate({
                      ref: saved.ref,
                      variables: Object.fromEntries(Object.entries(values).filter(([, v]) => v.trim())),
                    })
                  }
                >
                  {t('assistants.preview.run')}
                </Button>
                <Text size="xs" c="dimmed">
                  {t('assistants.preview.hint')}
                </Text>
              </Group>
              {preview.isError && <ErrorAlert error={preview.error} />}
              {preview.data && (
                <Alert variant="light" color="gray" title={t(`chat.operation.${preview.data.operation}`)}>
                  <Stack gap={4}>
                    {preview.data.text && <Code block>{preview.data.text}</Code>}
                    {preview.data.documents.map((doc) => (
                      <Text key={doc} size="sm">
                        {doc}
                      </Text>
                    ))}
                    {preview.data.instructions && <Code block>{preview.data.instructions}</Code>}
                  </Stack>
                </Alert>
              )}
            </Stack>
          </Fieldset>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.close')}
          </Button>
          <Button variant="light" loading={create.isPending || save.isPending} onClick={store}>
            {t('assistants.editor.saveDraft')}
          </Button>
          {saved?.has_draft && (
            <Button
              loading={publish.isPending}
              onClick={() =>
                publish.mutate({ ref: saved.ref, lock: saved.lock_version }, { onSuccess: setSaved })
              }
            >
              {t('assistants.editor.publish')}
            </Button>
          )}
        </Group>
        {saved?.has_draft && (
          <Text size="xs" c="dimmed" ta="right">
            {t('assistants.editor.publishHint')}
          </Text>
        )}
      </Stack>
    </Modal>
  );
}
