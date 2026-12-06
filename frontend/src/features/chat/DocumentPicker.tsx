import { Select } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { useDocumentChoices } from './useChat';

export interface DocumentChoice {
  value: string;
  label: string;
}

/** Documento convertido elegido con búsqueda por ruta en el servidor (nunca la lista entera). */
export function DocumentPicker({
  projectId,
  label,
  value,
  onChange,
}: {
  projectId: number;
  label: string;
  value: DocumentChoice | null;
  onChange: (value: DocumentChoice | null) => void;
}) {
  const { t } = useTranslation();
  const [search, setSearch] = useState('');
  const [debounced] = useDebouncedValue(search, 300);
  // Al elegir, Mantine pone la etiqueta en el buscador: esa búsqueda no se manda.
  const query = value && search === value.label ? '' : debounced;
  const choices = useDocumentChoices(projectId, query, true);
  const found = (choices.data?.items ?? []).flatMap((item) =>
    item.output_path
      ? [{ value: item.output_path, label: item.folder ? `${item.folder}/${item.path}` : item.path }]
      : [],
  );
  const data = value ? [value, ...found.filter((item) => item.value !== value.value)] : found;
  return (
    <Select
      label={label}
      placeholder={t('chat.composer.documentSearch')}
      searchable
      clearable
      searchValue={search}
      onSearchChange={setSearch}
      filter={({ options }) => options}
      nothingFoundMessage={choices.isFetching ? t('common.loading') : t('chat.composer.noDocuments')}
      data={data}
      value={value?.value ?? null}
      onChange={(selected) => onChange(data.find((item) => item.value === selected) ?? null)}
      style={{ flex: 1, minWidth: 220 }}
    />
  );
}
