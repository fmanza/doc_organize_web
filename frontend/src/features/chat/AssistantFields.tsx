import { Select, Stack, Text, TextInput } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { Assistant, AssistantVariable } from '../assistants/useAssistants';
import type { VariableValues } from './assistantValues';
import { type DocumentChoice, DocumentPicker } from './DocumentPicker';

/**
 * Campos de las variables del asistente elegido: texto (con su máximo), lista de opciones, dominio del contexto o un
 * documento convertido (buscado en el servidor). El servidor vuelve a validar todo al crear el turno.
 */
export function AssistantFields({
  projectId,
  assistant,
  domains,
  values,
  onChange,
}: {
  projectId: number;
  assistant: Assistant;
  domains: { value: string; label: string }[];
  values: VariableValues;
  onChange: (values: VariableValues) => void;
}) {
  const { t } = useTranslation();
  const set = (name: string, value: DocumentChoice | null) => onChange({ ...values, [name]: value });
  const field = (variable: AssistantVariable) => {
    const value = values[variable.name] ?? null;
    const common = { label: variable.label, required: variable.required };
    if (variable.type === 'document' || variable.type === 'version') {
      return (
        <DocumentPicker
          key={variable.name}
          projectId={projectId}
          label={variable.label}
          value={value}
          onChange={(choice) => set(variable.name, choice)}
        />
      );
    }
    if (variable.type === 'enum' || variable.type === 'domain') {
      const data =
        variable.type === 'enum'
          ? (variable.options ?? []).map((option) => ({ value: option, label: option }))
          : domains;
      return (
        <Select
          key={variable.name}
          {...common}
          searchable
          clearable
          data={data}
          value={value?.value ?? null}
          onChange={(selected) =>
            set(variable.name, selected ? (data.find((item) => item.value === selected) ?? null) : null)
          }
        />
      );
    }
    return (
      <TextInput
        key={variable.name}
        {...common}
        maxLength={variable.max_length}
        value={value?.value ?? ''}
        onChange={(event) => {
          const text = event.currentTarget.value;
          set(variable.name, { value: text, label: text });
        }}
      />
    );
  };
  return (
    <Stack gap="xs">
      {assistant.spec.description && (
        <Text size="sm" c="dimmed">
          {assistant.spec.description}
        </Text>
      )}
      {(assistant.spec.variables ?? []).map(field)}
      {assistant.spec.instructions && (
        <Text size="xs" c="dimmed">
          {t('chat.assistant.instructionsNote')}
        </Text>
      )}
    </Stack>
  );
}
