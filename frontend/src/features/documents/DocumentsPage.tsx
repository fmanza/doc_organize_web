import {
  Anchor,
  Badge,
  Box,
  Breadcrumbs,
  Button,
  Center,
  Group,
  Loader,
  MultiSelect,
  Select,
  Stack,
  Switch,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router';

import { BackLink } from '../../components/BackLink';
import { ErrorAlert } from '../../components/ErrorAlert';
import { formatCount, formatDateTime } from '../../components/format';
import { PageControls } from '../../components/Paging';
import { ClearSection, SortSelect } from '../../components/listing';
import { useListState } from '../../components/useListState';
import { canDo, useProject } from '../projects/useProjects';
import { ExportPanel } from './ExportPanel';
import { IncompleteDocuments } from './IncompleteDocuments';
import {
  CONVERSION_STATUSES,
  type ConversionStatus,
  type DocumentOut,
  type DocumentSort,
  ROOT_FOLDER,
  useDocuments,
  useMimeTypes,
  useSubfolders,
} from './useDocuments';

const DOCUMENT_SORT: readonly DocumentSort[] = [
  'path',
  'updated_at',
  'conversion_status',
  'error_retry_count',
  // doc_organize 1.6.0 (G43). Sin «created_at» desde 3.4.0: el worker es Linux y allí no hay fecha de creación
  // (`st_birthtime`); la librería la deja siempre vacía y ordenar por ella no cambiaba nada.
  'mime_type',
];
/** El propietario es un dato personal: solo los owners (y los admins) lo ven y pueden ordenar por él. */
const OWNER_SORT: readonly DocumentSort[] = [...DOCUMENT_SORT, 'owner_name'];

const STATUS_COLOR: Record<string, string> = { success: 'green', error: 'red' };

function folderLabel(folder: string, root: string): string {
  return folder === '' ? root : folder;
}

/**
 * Documentos del proyecto (caché de doc_organize, sustituye al visor de caché de `dashboard.html.j2`): lista paginada
 * en servidor con la página en la URL (100 000 documentos, Fase 10), búsqueda en la ruta, filtros, visor y exportaciones.
 */
export function DocumentsPage() {
  const { t } = useTranslation();
  const projectId = Number(useParams().projectId);
  const project = useProject(projectId);
  const [search, setSearch] = useState('');
  const [debounced] = useDebouncedValue(search.trim(), 300);
  const [folder, setFolder] = useState<string | null>(null);
  const [conversionStatus, setConversionStatus] = useState<ConversionStatus | null>(null);
  const [mimeTypes, setMimeTypes] = useState<string[]>([]);
  // 3.4.0 (doc_organize 2.9.0): subcarpeta real de la carpeta de origen; «» = toda la carpeta.
  const [subfolder, setSubfolder] = useState('');
  const [partialOnly, setPartialOnly] = useState(false);
  const [showIncomplete, setShowIncomplete] = useState(false);
  // web 1.3.0: orden por columna (doc_organize 1.2.0, G40); la búsqueda sigue siendo la del nombre o subcarpeta.
  const sortKeys = project.data && canDo(project.data, 'owner') ? OWNER_SORT : DOCUMENT_SORT;
  const list = useListState(sortKeys);
  const { paging } = list;
  const filters = { search: debounced, folder, conversionStatus, mimeTypes, subfolder, partialOnly };
  const documents = useDocuments(projectId, filters, list.query);
  const types = useMimeTypes(projectId, {
    search: debounced,
    folder,
    conversionStatus,
    subfolder,
    partialOnly,
  });
  // Cada carpeta de origen tiene sus subcarpetas: con varias, se navega después de elegir una.
  const sourceCount = project.data?.source_subpaths.length ?? 0;
  const canBrowse = sourceCount === 1 || folder !== null;
  const children = useSubfolders(projectId, filters, canBrowse);
  const goTo = (path: string) => {
    setSubfolder(path);
    paging.setPage(1, true);
  };

  if (project.isPending) {
    return (
      <Center>
        <Loader aria-label={t('common.loading')} />
      </Center>
    );
  }
  if (project.isError) {
    return <ErrorAlert error={project.error} />;
  }
  const root = t('documents.rootFolder');
  const rows = documents.data?.items ?? [];
  const total = documents.data?.total ?? 0;

  return (
    <Stack>
      <BackLink to={`/projects/${projectId}`}>
        {t('documents.backToProject', { name: project.data.name })}
      </BackLink>
      <Group justify="space-between" align="flex-end">
        <Title order={2}>{t('documents.title')}</Title>
        <Group gap="sm">
          <Button
            variant="default"
            aria-expanded={showIncomplete}
            onClick={() => setShowIncomplete((shown) => !shown)}
          >
            {t(showIncomplete ? 'documents.incomplete.hide' : 'documents.incomplete.show')}
          </Button>
          <Button component={Link} to={`/projects/${projectId}/search`} variant="light">
            {t('documents.searchContent')}
          </Button>
        </Group>
      </Group>
      {showIncomplete && <IncompleteDocuments projectId={projectId} />}
      <ExportPanel projectId={projectId} />
      <Group align="flex-end">
        <TextInput
          label={t('listing.searchLabel')}
          aria-label={t('documents.search')}
          placeholder={t('documents.search')}
          value={search}
          onChange={(event) => {
            // Otro filtro: la página 7 de la búsqueda anterior no tiene sentido en la nueva.
            setSearch(event.currentTarget.value);
            paging.setPage(1, true);
          }}
          maxLength={200}
          rightSectionPointerEvents="auto"
          rightSection={
            <ClearSection
              text={search}
              onClear={() => {
                setSearch('');
                paging.setPage(1, true);
              }}
            />
          }
          style={{ flex: 1, minWidth: 200 }}
        />
        {/* 3.4.0: con una sola carpeta de origen el filtro no servía de nada (solo «Raíz»); las subcarpetas van aparte. */}
        {sourceCount > 1 && (
          <Select
            label={t('documents.folder')}
            placeholder={t('documents.allFolders')}
            clearable
            value={folder}
            onChange={(value) => {
              setFolder(value);
              setSubfolder(''); // las subcarpetas son de esa carpeta de origen
              paging.setPage(1, true);
            }}
            data={project.data.source_subpaths.map((subpath) => ({
              value: subpath === '' ? ROOT_FOLDER : subpath,
              label: folderLabel(subpath, root),
            }))}
          />
        )}
        {canBrowse && (children.data?.length ?? 0) > 0 && (
          <Select
            label={t('documents.subfolder')}
            placeholder={t('documents.chooseSubfolder')}
            searchable
            value={null}
            onChange={(value) => value && goTo(value)}
            data={(children.data ?? []).map((child) => ({
              value: child.path,
              label: t('documents.subfolderOption', {
                name: child.name,
                count: child.count,
                formatted: formatCount(child.count),
              }),
            }))}
            nothingFoundMessage={t('documents.noSubfolders')}
            maw={300}
          />
        )}
        <Select
          label={t('documents.status')}
          placeholder={t('documents.allStatuses')}
          clearable
          value={conversionStatus}
          onChange={(value) => {
            setConversionStatus(value as ConversionStatus | null);
            paging.setPage(1, true);
          }}
          data={CONVERSION_STATUSES.map((status) => ({
            value: status,
            label: t(`documents.conversion.${status}`),
          }))}
        />
        <MultiSelect
          label={t('documents.mimeType')}
          placeholder={mimeTypes.length === 0 ? t('documents.allMimeTypes') : undefined}
          clearable
          searchable
          value={mimeTypes}
          onChange={(value) => {
            setMimeTypes(value);
            paging.setPage(1, true);
          }}
          // Un tipo elegido que ya no aparece con los otros filtros sigue en la lista para poder quitarlo.
          data={[
            ...(types.data ?? []).map((item) => ({
              value: item.mime_type,
              label: t('documents.mimeTypeOption', {
                type: item.mime_type,
                count: item.count,
                formatted: formatCount(item.count),
              }),
            })),
            ...mimeTypes
              .filter((value) => !(types.data ?? []).some((item) => item.mime_type === value))
              .map((value) => ({ value, label: value })),
          ]}
          nothingFoundMessage={t('documents.noMimeTypes')}
          maw={360}
        />
        <Switch
          label={t('documents.partialOnly')}
          checked={partialOnly}
          onChange={(event) => {
            setPartialOnly(event.currentTarget.checked);
            paging.setPage(1, true);
          }}
          mb={8}
        />
        <SortSelect
          state={list}
          label={t('listing.sortLabel')}
          options={sortKeys.map((value) => ({
            value,
            // Sin ningún tipo MIME en el proyecto, ordenar por él no cambia nada (3.4.0): se ve, pero desactivado.
            ...(value === 'mime_type' && types.data && types.data.length === 0
              ? { label: t('documents.sortNoData', { label: t(`documents.sort.${value}`) }), disabled: true }
              : { label: t(`documents.sort.${value}`) }),
          }))}
        />
      </Group>
      {subfolder && (
        <Box component="nav" aria-label={t('documents.subfolderTrail')}>
          <Breadcrumbs>
            <Anchor component="button" type="button" size="sm" onClick={() => goTo('')}>
              {t('documents.wholeFolder')}
            </Anchor>
            {subfolder.split('/').map((part, index, parts) => {
              const path = parts.slice(0, index + 1).join('/');
              return index === parts.length - 1 ? (
                <Text key={path} size="sm" fw={600} aria-current="location">
                  {part}
                </Text>
              ) : (
                <Anchor key={path} component="button" type="button" size="sm" onClick={() => goTo(path)}>
                  {part}
                </Anchor>
              );
            })}
          </Breadcrumbs>
        </Box>
      )}
      {documents.isError ? (
        <ErrorAlert error={documents.error} />
      ) : documents.isPending ? (
        <Center>
          <Loader aria-label={t('common.loading')} />
        </Center>
      ) : total === 0 ? (
        <Text c="dimmed" role="status">
          {debounced || folder || subfolder || conversionStatus || partialOnly || mimeTypes.length > 0
            ? t('documents.noMatches')
            : t('documents.empty')}
        </Text>
      ) : (
        <>
          <Text size="sm" role="status">
            {t('documents.total', { count: total, formatted: formatCount(total) })}
          </Text>
          <DocumentList projectId={projectId} rows={rows} root={root} sort={list.sort} />
          <PageControls state={paging} total={total} label={t('documents.pages')} />
        </>
      )}
    </Stack>
  );
}

/** Una página de documentos (como mucho 100 filas: sin virtualizar). */
function DocumentList({
  projectId,
  rows,
  root,
  sort,
}: {
  projectId: number;
  rows: DocumentOut[];
  root: string;
  sort: DocumentSort | null;
}) {
  const { t } = useTranslation();
  return (
    <Stack
      component="ul"
      gap={0}
      aria-label={t('documents.title')}
      p={0}
      m={0}
      style={{ listStyle: 'none', border: '1px solid var(--mantine-color-default-border)' }}
    >
      {rows.map((row) => (
        <Box
          component="li"
          key={`${row.folder}/${row.path}`}
          px="sm"
          py={6}
          style={{ borderBottom: '1px solid var(--mantine-color-default-border)' }}
        >
          <DocumentRow projectId={projectId} row={row} root={root} sort={sort} />
        </Box>
      ))}
    </Stack>
  );
}

/**
 * Metadatos del fichero (web 1.5.0, doc_organize 1.5.0): tipo, creación, permisos y propietario, solo los que haya. El
 * propietario solo llega a los owners del proyecto; permisos y creación dependen del sistema de ficheros.
 */
function FileMetadata({ row }: { row: DocumentOut }) {
  const { t } = useTranslation();
  const parts = [
    row.mime_type,
    row.created_at && t('documents.metadata.created', { date: formatDateTime(row.created_at) }),
    row.file_permissions && t('documents.metadata.permissions', { value: row.file_permissions }),
    row.owner_name && t('documents.metadata.owner', { value: row.owner_name }),
  ].filter(Boolean);
  if (parts.length === 0) {
    return null;
  }
  return (
    <Text size="xs" c="dimmed" truncate="end">
      {parts.join(' · ')}
    </Text>
  );
}

function DocumentRow({
  projectId,
  row,
  root,
  sort,
}: {
  projectId: number;
  row: DocumentOut;
  root: string;
  sort: DocumentSort | null;
}) {
  const { t } = useTranslation();
  const conversion = row.conversion_status ?? 'pending';
  return (
    <Group justify="space-between" wrap="nowrap" gap="sm" h="100%">
      <Stack gap={2} style={{ minWidth: 0, flex: 1 }}>
        <Text ff="monospace" size="sm" truncate="end" title={row.path}>
          {row.path}
        </Text>
        <Text size="xs" c="dimmed" truncate="end" title={row.error_message ?? undefined}>
          {folderLabel(row.folder, root)} ·{' '}
          {/* 3.4.0: el dato por el que se ordena se resalta, para que se vea el orden. */}
          <Text span inherit fw={sort === 'updated_at' ? 700 : undefined}>
            {formatDateTime(row.updated_at)}
          </Text>
          {(sort === 'error_retry_count' || row.error_retry_count > 0) && (
            <Text span inherit fw={sort === 'error_retry_count' ? 700 : undefined}>
              {' · '}
              {t('documents.retries', { count: row.error_retry_count })}
            </Text>
          )}
          {row.error_message ? ` · ${row.error_message}` : ''}
        </Text>
        <FileMetadata row={row} />
      </Stack>
      <Group gap="xs" wrap="nowrap">
        {row.status === 'deleted' && (
          <Badge color="gray" variant="outline">
            {t('documents.deleted')}
          </Badge>
        )}
        {row.partial && (
          <Badge color="yellow" variant="light" title={t('documents.partialHint')}>
            {t('documents.partial')}
          </Badge>
        )}
        <Badge color={STATUS_COLOR[conversion] ?? 'gray'} variant="light">
          {t(`documents.conversion.${conversion}`, { defaultValue: conversion })}
        </Badge>
        {row.output_path && (
          <Anchor
            component={Link}
            to={`/projects/${projectId}/documents/view?path=${encodeURIComponent(row.output_path)}`}
            size="sm"
            aria-label={t('documents.viewLabel', { path: row.path })}
          >
            {t('documents.view')}
          </Anchor>
        )}
      </Group>
    </Group>
  );
}
