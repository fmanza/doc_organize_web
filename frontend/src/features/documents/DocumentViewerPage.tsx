import {
  Alert,
  Anchor,
  Center,
  Code,
  Group,
  Loader,
  Stack,
  Tabs,
  Text,
  Title,
  Typography,
} from '@mantine/core';
import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams, useSearchParams } from 'react-router';

import { ApiError } from '../../api/client';
import { BackLink } from '../../components/BackLink';
import { ErrorAlert } from '../../components/ErrorAlert';
import { renderViewer } from './renderMarkdown';
import { outputImageUrl, outputUrl, useOutputAnnotations, useOutputText } from './useDocuments';

function OutputError({ error }: { error: unknown }) {
  const { t } = useTranslation();
  if (error instanceof ApiError && error.problem.status === 404) {
    return <Alert color="gray">{t('documents.viewer.missing')}</Alert>;
  }
  return <ErrorAlert error={error} />;
}

function Loading() {
  const { t } = useTranslation();
  return (
    <Center>
      <Loader aria-label={t('common.loading')} />
    </Center>
  );
}

/**
 * Visor de un documento convertido: su Markdown (saneado, con sus imágenes) y su JSON. Las salidas se piden a la API,
 * que solo sirve ficheros de `Conversión/` del proyecto con tipo fijo.
 *
 * Desde una fuente del chat llega con `section` y `quote`: se desplaza a la sección y resalta la cita; si no la
 * encuentra (p. ej. en tablas), lo dice. Las descripciones automáticas de imágenes del JSON se marcan como tales.
 */
export function DocumentViewerPage() {
  const { t } = useTranslation();
  const projectId = Number(useParams().projectId);
  const [params] = useSearchParams();
  const path = params.get('path') ?? '';
  const section = params.get('section');
  const quote = params.get('quote');
  const hasJson = /\.md$/i.test(path);
  const jsonPath = path.replace(/\.md$/i, '.json');
  const [tab, setTab] = useState<string | null>('markdown');
  const markdown = useOutputText(projectId, path || null);
  const json = useOutputText(projectId, tab === 'json' && hasJson ? jsonPath : null);
  const annotations = useOutputAnnotations(projectId, hasJson ? path : null);
  const pages = annotations.data?.pages;
  const generatedLabel = t('documents.viewer.generatedImage');

  const view = useMemo(
    () =>
      markdown.data === undefined
        ? null
        : renderViewer(markdown.data, (relative) => outputImageUrl(projectId, path, relative), {
            section,
            quote,
            imageDescriptions: annotations.data?.image_descriptions ?? [],
            generatedLabel,
          }),
    [markdown.data, path, projectId, section, quote, annotations.data, generatedLabel],
  );
  const target = view?.target ?? null;
  useEffect(() => {
    // Desplazamiento (no foco): el foco no se mueve solo.
    if (target) document.getElementById(target)?.scrollIntoView?.({ block: 'center' });
  }, [target]);
  const prettyJson = useMemo(() => {
    if (json.data === undefined) return '';
    try {
      return JSON.stringify(JSON.parse(json.data), null, 2);
    } catch {
      return json.data;
    }
  }, [json.data]);

  const back = <BackLink to={`/projects/${projectId}/documents`}>{t('documents.viewer.back')}</BackLink>;
  if (!path) {
    return (
      <Stack>
        {back}
        <Alert color="gray">{t('documents.viewer.missing')}</Alert>
      </Stack>
    );
  }
  return (
    <Stack>
      {back}
      <Group justify="space-between" align="flex-end">
        <Title order={2} style={{ wordBreak: 'break-all' }}>
          {path.split('/').at(-1) ?? path}
        </Title>
        <Group gap="md">
          <Anchor href={outputUrl(projectId, path)} download size="sm">
            {t('documents.viewer.downloadMarkdown')}
          </Anchor>
          {hasJson && (
            <Anchor href={outputUrl(projectId, jsonPath)} download size="sm">
              {t('documents.viewer.downloadJson')}
            </Anchor>
          )}
        </Group>
      </Group>
      {pages && pages.unknown > 0 && (
        <Alert color="yellow">
          {t('documents.viewer.pagesUnknown', { count: pages.unknown, total: pages.total })}
        </Alert>
      )}
      {pages && pages.without_text > 0 && (
        <Text size="sm" c="dimmed">
          {t('documents.viewer.pagesWithoutText', { count: pages.without_text, total: pages.total })}
        </Text>
      )}
      <Tabs value={tab} onChange={setTab}>
        <Tabs.List>
          <Tabs.Tab value="markdown">{t('documents.viewer.markdown')}</Tabs.Tab>
          {hasJson && <Tabs.Tab value="json">{t('documents.viewer.json')}</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="markdown" pt="md">
          {markdown.isPending ? (
            <Loading />
          ) : markdown.isError ? (
            <OutputError error={markdown.error} />
          ) : (
            <Stack gap="sm">
              {view?.quote === 'missing' && (
                <Alert color="yellow">
                  {section ? t('documents.viewer.quoteMissingSection') : t('documents.viewer.quoteMissing')}
                </Alert>
              )}
              {view?.quote === 'found' && (
                <Text size="sm" c="dimmed">
                  {t('documents.viewer.quoteFound')}
                </Text>
              )}
              <Typography>
                {/* HTML ya saneado por DOMPurify en renderViewer */}
                <div
                  style={{ overflowWrap: 'anywhere' }}
                  dangerouslySetInnerHTML={{ __html: view?.html ?? '' }}
                />
              </Typography>
            </Stack>
          )}
        </Tabs.Panel>
        <Tabs.Panel value="json" pt="md">
          {json.isPending ? (
            <Loading />
          ) : json.isError ? (
            <OutputError error={json.error} />
          ) : (
            <Code block style={{ maxHeight: '70vh', overflow: 'auto' }}>
              {prettyJson}
            </Code>
          )}
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
