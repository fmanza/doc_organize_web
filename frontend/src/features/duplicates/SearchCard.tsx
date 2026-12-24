import { Alert, Button, Card, Group, NumberInput, Switch, TagsInput, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { ErrorAlert } from '../../components/ErrorAlert';
import { DEFAULT_FUZZY, DEFAULT_SEMANTIC, type DuplicateSearch } from './useDuplicatesPage';

/** Opciones de la búsqueda de duplicados y el botón que la lanza (vista previa, sin tocar ficheros). */
export function SearchCard({ search }: { search: DuplicateSearch }) {
  const { t } = useTranslation();
  return (
    <Card withBorder>
      <Title order={3} size="h4" mb="xs">
        {t('duplicates.search.title')}
      </Title>
      <Group align="flex-end">
        <Switch
          label={t('duplicates.search.fuzzy')}
          description={t('duplicates.search.fuzzyHelp')}
          checked={search.fuzzy}
          onChange={(event) => search.setFuzzy(event.currentTarget.checked)}
        />
        {search.fuzzy && (
          <NumberInput
            label={t('duplicates.search.threshold')}
            min={50}
            max={100}
            clampBehavior="strict"
            value={search.threshold}
            onChange={(value) => search.setThreshold(typeof value === 'number' ? value : DEFAULT_FUZZY)}
            w={140}
          />
        )}
        <Button loading={search.enqueue.isPending} onClick={search.submit}>
          {t('duplicates.search.run')}
        </Button>
      </Group>
      <TagsInput
        mt="sm"
        label={t('duplicates.search.extraExcluded')}
        description={t('duplicates.search.extraExcludedHelp')}
        value={search.extraExcluded}
        onChange={search.setExtraExcluded}
        maxTags={50}
        clearable
      />
      <Title order={4} size="h5" mt="md" mb={4}>
        {t('duplicates.search.contentTitle')}
      </Title>
      <Text size="sm" c="dimmed" mb="xs">
        {t('duplicates.search.contentIntro')}
      </Text>
      <Group align="flex-end">
        <Switch
          label={t('duplicates.search.content')}
          description={t('duplicates.search.contentHelp')}
          checked={search.content || search.semantic}
          disabled={search.semantic}
          onChange={(event) => search.setContent(event.currentTarget.checked)}
        />
        <Switch
          label={t('duplicates.search.semantic')}
          description={
            search.dedupReady
              ? t('duplicates.search.semanticHelp')
              : t('duplicates.search.semanticUnavailable')
          }
          checked={search.semantic && search.dedupReady}
          disabled={!search.dedupReady}
          onChange={(event) => search.setSemantic(event.currentTarget.checked)}
        />
        {search.semantic && search.dedupReady && (
          <NumberInput
            label={t('duplicates.search.semanticThreshold')}
            min={0.5}
            max={1}
            step={0.01}
            decimalScale={2}
            clampBehavior="strict"
            value={search.semanticThreshold}
            onChange={(value) =>
              search.setSemanticThreshold(typeof value === 'number' ? value : DEFAULT_SEMANTIC)
            }
            w={160}
          />
        )}
      </Group>
      {search.semantic && search.dedupReady && (
        <Alert color="blue" mt="sm">
          {t('duplicates.search.semanticPrivacy')}
        </Alert>
      )}
      {search.enqueue.isError && <ErrorAlert error={search.enqueue.error} mt="sm" />}
    </Card>
  );
}
