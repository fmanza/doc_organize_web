import { Alert, Button, Checkbox, Group, List, Modal, Stack, Table, Text, Textarea } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ErrorAlert } from '../../components/ErrorAlert';
import { formatCount } from '../../components/format';
import {
  type AnalysisEstimate,
  type ChatScope,
  QUESTION_MAX,
  type Turn,
  useCreateAnalysis,
  useEstimateAnalysis,
} from './useChat';

interface AnalysisDialogProps {
  projectId: number;
  conversationId: number;
  scope: ChatScope;
  opened: boolean;
  onClose: () => void;
  onLaunched: (turn: Turn) => void;
  newClientTurnId: () => string;
}

/** Minutos legibles a partir de segundos (como mucho una cifra decimal por debajo de 10). */
function minutes(seconds: number): string {
  const value = seconds / 60;
  return value < 10 ? value.toFixed(1) : String(Math.round(value));
}

function EstimateView({ estimate }: { estimate: AnalysisEstimate }) {
  const { t } = useTranslation();
  const rows: [string, string][] = [
    [t('chat.analysis.documents'), formatCount(estimate.documents)],
    [t('chat.analysis.passages'), formatCount(estimate.passages)],
    [t('chat.analysis.calls'), formatCount(estimate.calls)],
    [t('chat.analysis.tokens'), formatCount(estimate.prompt_tokens)],
    [t('chat.analysis.time'), t('chat.analysis.minutes', { value: minutes(estimate.seconds) })],
    [
      t('chat.analysis.destination'),
      estimate.destination ? t(`chat.ai.destination.${estimate.destination}`) : t('chat.analysis.unknown'),
    ],
  ];
  const notes = [
    estimate.local_only_excluded > 0 && t('chat.analysis.localOnly', { count: estimate.local_only_excluded }),
    estimate.truncated > 0 && t('chat.analysis.truncated', { count: estimate.truncated }),
    estimate.unknown_coverage > 0 && t('chat.analysis.unknownCoverage', { count: estimate.unknown_coverage }),
  ].filter((note): note is string => Boolean(note));
  return (
    <Stack gap="xs">
      <Table withRowBorders={false} verticalSpacing={2}>
        <Table.Tbody>
          {rows.map(([label, value]) => (
            <Table.Tr key={label}>
              <Table.Th scope="row" fw={500}>
                {label}
              </Table.Th>
              <Table.Td>{value}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      {notes.length > 0 && (
        <List size="sm">
          {notes.map((note) => (
            <List.Item key={note}>{note}</List.Item>
          ))}
        </List>
      )}
      {estimate.documents === 0 && <Alert color="yellow">{t('chat.analysis.noDocuments')}</Alert>}
      {estimate.over.includes('documents') && (
        <Alert color="yellow">
          {t('chat.analysis.overDocuments', {
            documents: formatCount(estimate.documents),
            max: formatCount(estimate.max_documents),
          })}
        </Alert>
      )}
      {estimate.over.includes('calls') && (
        <Alert color="yellow">
          {t('chat.analysis.overCalls', {
            calls: formatCount(estimate.calls),
            max: formatCount(estimate.max_calls),
          })}
        </Alert>
      )}
    </Stack>
  );
}

/**
 * Análisis exhaustivo (F3): la petición, «todo el ámbito» y la estimación sin IA (documentos, llamadas, tokens, tiempo
 * y destino). Solo se puede lanzar lo estimado y dentro de los topes; cambiar la petición o el ámbito pide estimar
 * otra vez.
 */
export function AnalysisDialog({
  projectId,
  conversationId,
  scope,
  opened,
  onClose,
  onLaunched,
  newClientTurnId,
}: AnalysisDialogProps) {
  const { t } = useTranslation();
  const [text, setText] = useState('');
  const [wholeScope, setWholeScope] = useState(false);
  const [estimatedFor, setEstimatedFor] = useState<string | null>(null);
  const estimate = useEstimateAnalysis(projectId, conversationId);
  const create = useCreateAnalysis(projectId, conversationId);
  const body = { text: text.trim(), scope, whole_scope: wholeScope };
  const key = JSON.stringify(body);
  const current = estimatedFor === key ? estimate.data : undefined;

  const close = () => {
    estimate.reset();
    create.reset();
    setEstimatedFor(null);
    onClose();
  };

  return (
    <Modal opened={opened} onClose={close} title={t('chat.analysis.title')} size="lg">
      <Stack>
        <Text size="sm" c="dimmed">
          {t('chat.analysis.intro')}
        </Text>
        <Textarea
          label={t('chat.analysis.request')}
          description={t('chat.analysis.requestHint')}
          value={text}
          onChange={(event) => setText(event.currentTarget.value)}
          maxLength={QUESTION_MAX}
          rows={3}
          data-autofocus
        />
        <Checkbox
          label={t('chat.analysis.wholeScope')}
          description={t('chat.analysis.wholeScopeHint')}
          checked={wholeScope}
          onChange={(event) => setWholeScope(event.currentTarget.checked)}
        />
        {estimate.isError && <ErrorAlert error={estimate.error} />}
        {current && <EstimateView estimate={current} />}
        {create.isError && <ErrorAlert error={create.error} />}
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            {t('chat.analysis.cancel')}
          </Button>
          <Button
            variant={current ? 'default' : 'filled'}
            disabled={body.text === ''}
            loading={estimate.isPending}
            onClick={() => estimate.mutate(body, { onSuccess: () => setEstimatedFor(key) })}
          >
            {t('chat.analysis.estimate')}
          </Button>
          <Button
            disabled={!current?.can_run}
            loading={create.isPending}
            onClick={() =>
              create.mutate(
                { ...body, client_turn_id: newClientTurnId() },
                {
                  onSuccess: (turn) => {
                    onLaunched(turn);
                    close();
                    setText('');
                  },
                },
              )
            }
          >
            {t('chat.analysis.launch')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
