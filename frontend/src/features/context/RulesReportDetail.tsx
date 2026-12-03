import { Accordion, Badge, Group, Stack, Table, Text } from '@mantine/core';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import type { components } from '../../api/schema';

/** Informe de la comprobación por reglas (`TaxonomyRulesReport` de doc_organize). */
export type RulesReport = components['schemas']['TaxonomyRulesReport'];
type AxisReport = components['schemas']['AxisRulesReport'];

/** Porcentaje entero de `part` sobre `total` («—» sin total). */
const share = (part: number, total: number) => (total > 0 ? `${Math.round((part / total) * 100)} %` : '—');

/**
 * Lo que hay detrás de los totales de «Comprobar» (`AxisRulesReport`): por eje, documentos por valor, documentos en
 * conflicto con los términos que encajan en cada valor empatado, casi aciertos, palabras clave sin uso y términos
 * compartidos. Los ejemplos son los que guarda doc_organize (como mucho 10 por clase).
 */
export function RulesReportDetail({ report }: { report: RulesReport }) {
  const { t } = useTranslation();
  if (report.axes.length === 0) {
    return null;
  }
  return (
    <Stack gap={4}>
      <Text size="sm" fw={500}>
        {t('context.rulesDetail.title')}
      </Text>
      <Text size="xs" c="dimmed">
        {t('context.rulesDetail.help')}
      </Text>
      <Accordion variant="contained" multiple order={4}>
        {report.axes.map((axis) => (
          <Accordion.Item key={axis.axis} value={axis.axis}>
            <Accordion.Control>
              {t('context.rulesDetail.axis', {
                axis: axis.axis,
                covered: axis.covered,
                documents: axis.documents,
                conflicts: axis.conflicts,
              })}
            </Accordion.Control>
            <Accordion.Panel>
              <AxisDetail axis={axis} />
            </Accordion.Panel>
          </Accordion.Item>
        ))}
      </Accordion>
    </Stack>
  );
}

function Section({ title, help, children }: { title: string; help?: string; children: ReactNode }) {
  return (
    <Stack gap={4}>
      <Text size="sm" fw={500}>
        {title}
      </Text>
      {help && (
        <Text size="xs" c="dimmed">
          {help}
        </Text>
      )}
      {children}
    </Stack>
  );
}

/** Términos como etiquetas de código (o «—» si no hay). */
function Terms({ terms }: { terms: readonly string[] }) {
  if (terms.length === 0) {
    return <>—</>;
  }
  return (
    <Group gap={4}>
      {terms.map((term) => (
        <Badge key={term} variant="light" color="gray" size="sm" tt="none" fw={400}>
          {term}
        </Badge>
      ))}
    </Group>
  );
}

function AxisDetail({ axis }: { axis: AxisReport }) {
  const { t } = useTranslation();
  const conflicts = Object.entries(axis.conflict_examples);
  const nearMisses = Object.entries(axis.near_misses);
  const unused = Object.entries(axis.unused_keywords);
  const shared = Object.entries(axis.shared_terms);
  const uncovered = axis.uncovered_examples.filter((key) => !(key in axis.near_misses));
  const values = Object.entries(axis.entry_counts);
  return (
    <Stack gap="md">
      <Text size="sm">
        {axis.organizes === null
          ? t('context.rulesDetail.tagAxis')
          : t('context.rulesDetail.conflictShare', {
              conflicts: axis.conflicts,
              covered: axis.covered,
              share: share(axis.conflicts, axis.covered),
            })}
      </Text>

      <Section title={t('context.rulesDetail.values')}>
        <Table.ScrollContainer minWidth={320}>
          <Table aria-label={t('context.rulesDetail.valuesOf', { axis: axis.axis })} withRowBorders={false}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('context.rulesDetail.value')}</Table.Th>
                <Table.Th>{t('context.rulesDetail.documents')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {values.map(([slug, count]) => (
                <Table.Tr key={slug}>
                  <Table.Td>{slug}</Table.Td>
                  <Table.Td>
                    {count > 0 ? (
                      count
                    ) : (
                      <Badge color="orange" variant="light" size="sm">
                        {t('context.rulesDetail.noDocuments')}
                      </Badge>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Section>

      {conflicts.length > 0 && (
        <Section title={t('context.rulesDetail.conflicts')} help={t('context.rulesDetail.conflictsHelp')}>
          <Table.ScrollContainer minWidth={480}>
            <Table aria-label={t('context.rulesDetail.conflictsOf', { axis: axis.axis })}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('context.rulesDetail.document')}</Table.Th>
                  <Table.Th>{t('context.rulesDetail.tied')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {conflicts.map(([key, slugs]) => (
                  <Table.Tr key={key}>
                    <Table.Td style={{ wordBreak: 'break-all' }}>{key}</Table.Td>
                    <Table.Td>
                      <Stack gap={4}>
                        {slugs.map((slug) => (
                          <Group key={slug} gap="xs" wrap="nowrap" align="flex-start">
                            <Text size="sm" fw={500}>
                              {slug}
                            </Text>
                            <Terms terms={axis.conflict_terms[key]?.[slug] ?? []} />
                          </Group>
                        ))}
                      </Stack>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Section>
      )}

      {nearMisses.length > 0 && (
        <Section title={t('context.rulesDetail.nearMisses')} help={t('context.rulesDetail.nearMissesHelp')}>
          <Table.ScrollContainer minWidth={560}>
            <Table aria-label={t('context.rulesDetail.nearMissesOf', { axis: axis.axis })}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('context.rulesDetail.document')}</Table.Th>
                  <Table.Th>{t('context.rulesDetail.value')}</Table.Th>
                  <Table.Th>{t('context.rulesDetail.score')}</Table.Th>
                  <Table.Th>{t('context.rulesDetail.matched')}</Table.Th>
                  <Table.Th>{t('context.rulesDetail.missing')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {nearMisses.map(([key, miss]) => (
                  <Table.Tr key={key}>
                    <Table.Td style={{ wordBreak: 'break-all' }}>{key}</Table.Td>
                    <Table.Td>{miss.slug}</Table.Td>
                    <Table.Td>{miss.score.toFixed(2)}</Table.Td>
                    <Table.Td>
                      <Terms terms={miss.matched} />
                    </Table.Td>
                    <Table.Td>
                      <Terms terms={miss.missing} />
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Section>
      )}

      {uncovered.length > 0 && (
        <Section title={t('context.rulesDetail.uncovered')}>
          <Stack gap={2}>
            {uncovered.map((key) => (
              <Text key={key} size="sm" style={{ wordBreak: 'break-all' }}>
                {key}
              </Text>
            ))}
          </Stack>
        </Section>
      )}

      {unused.length > 0 && (
        <Section title={t('context.rulesDetail.unused')} help={t('context.rulesDetail.unusedHelp')}>
          <Stack gap={4}>
            {unused.map(([slug, keywords]) => (
              <Group key={slug} gap="xs" wrap="nowrap" align="flex-start">
                <Text size="sm" fw={500}>
                  {slug}
                </Text>
                <Terms terms={keywords} />
              </Group>
            ))}
          </Stack>
        </Section>
      )}

      {shared.length > 0 && (
        <Section title={t('context.rulesDetail.shared')} help={t('context.rulesDetail.sharedHelp')}>
          <Stack gap={4}>
            {shared.map(([term, slugs]) => (
              <Text key={term} size="sm">
                {t('context.rulesDetail.sharedBy', { term, values: slugs.join(', ') })}
              </Text>
            ))}
          </Stack>
        </Section>
      )}

      {conflicts.length === 0 && unused.length === 0 && shared.length === 0 && (
        <Text size="sm" c="dimmed">
          {t('context.rulesDetail.clean')}
        </Text>
      )}
    </Stack>
  );
}
