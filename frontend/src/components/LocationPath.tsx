import { ActionIcon, Anchor, CopyButton, Group, Stack, Text, Tooltip } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { Icon } from './Icon';
import { CopiedIcon, CopyIcon } from './icons';
import { fullPath } from './fullPath';

/** Lo que hace falta de una ubicación para mostrarla (``LocationRef`` de la API). */
export interface LocationLike {
  id: number;
  name: string;
  display_path?: string | null;
}

/**
 * Ubicación de un proyecto (3.4.0): su nombre enlaza a la ficha de la ubicación y debajo va la ruta completa de cada
 * carpeta, con un botón para copiarla. La ficha la ve cualquier usuario (sin la ruta del contenedor).
 */
export function LocationPath({ location, subpaths }: { location: LocationLike; subpaths: string[] }) {
  const { t } = useTranslation();
  return (
    <Stack gap={2}>
      <Anchor
        component={Link}
        to={`/locations/${location.id}`}
        title={t('locationPath.title', { name: location.name })}
      >
        {location.name}
      </Anchor>
      {subpaths.map((subpath) => {
        const path = fullPath(location.display_path, subpath);
        return (
          <Group key={subpath} gap={4} wrap="nowrap">
            <Text size="sm" ff="monospace" truncate="end" title={path} style={{ minWidth: 0 }}>
              {path}
            </Text>
            <CopyButton value={path}>
              {({ copied, copy }) => (
                <Tooltip label={copied ? t('locationPath.copied') : t('locationPath.copy')} withArrow>
                  <ActionIcon
                    variant="subtle"
                    color={copied ? 'teal' : 'gray'}
                    size="sm"
                    onClick={copy}
                    aria-label={t('locationPath.copyLabel', { path })}
                  >
                    <Icon of={copied ? CopiedIcon : CopyIcon} />
                  </ActionIcon>
                </Tooltip>
              )}
            </CopyButton>
          </Group>
        );
      })}
    </Stack>
  );
}
