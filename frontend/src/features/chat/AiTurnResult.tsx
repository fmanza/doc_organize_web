import { Alert, Anchor, Badge, Button, Group, List, Loader, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { formatCount } from '../../components/format';
import type { RunProgress } from '../runs/useRuns';
import {
  aiState,
  aiStateLabel,
  aiTurnJson,
  aiTurnMarkdown,
  analysisCsv,
  downloadText,
  metaTexts,
  sourceLabel,
  warningTexts,
} from './aiExport';
import { SourceCard } from './TurnResult';
import { type AiClaim, type AiTurn, type Source, type Turn, viewerUrl } from './useChat';

/** Tonos con contraste suficiente (WCAG 1.4.3): oscuros con texto blanco o claros con texto negro (`autoContrast`). */
const STATUS_COLOR: Record<NonNullable<AiTurn['status']>, string> = {
  complete: 'teal.8',
  partial: 'yellow.4',
  no_evidence: 'gray.3',
  needs_clarification: 'blue.8',
};

function CitationChip({
  projectId,
  label,
  quote,
  source,
}: {
  projectId: number;
  label: string;
  quote: string | null;
  source: Source | undefined;
}) {
  const { t } = useTranslation();
  if (!source || source.state === 'unavailable') {
    return (
      <Badge
        variant="filled"
        autoContrast
        color="gray.3"
        aria-label={t('chat.ai.citationMissing', { label })}
      >
        {label}
      </Badge>
    );
  }
  return (
    <Anchor
      component={Link}
      to={viewerUrl(projectId, { ...source, quote: quote ?? source.quote })}
      aria-label={t('chat.ai.citation', { label, title: source.title })}
      underline="never"
    >
      <Badge variant="filled" autoContrast color="blue.8" component="span" style={{ cursor: 'pointer' }}>
        {label}
      </Badge>
    </Anchor>
  );
}

function ClaimItem({
  projectId,
  claim,
  sources,
}: {
  projectId: number;
  claim: AiClaim;
  sources: Map<string, Source>;
}) {
  const { t } = useTranslation();
  return (
    <List.Item>
      {/* Texto plano: lo que el modelo escriba (URL incluidas) nunca se convierte en enlace ni en HTML. */}
      <Text span size="sm">
        {claim.text}
      </Text>{' '}
      <Group gap={4} component="span" display="inline-flex" wrap="wrap">
        {claim.kind === 'inference' && (
          <Badge color="grape.8" variant="filled" autoContrast>
            {t('chat.ai.inference')}
          </Badge>
        )}
        {claim.generated && (
          <Badge color="violet.8" variant="filled" autoContrast>
            {t('chat.ai.fromDescription')}
          </Badge>
        )}
        {claim.version && (
          <Badge variant="filled" autoContrast color="gray.7">
            {t(`chat.ai.version.${claim.version}`)}
          </Badge>
        )}
        {claim.citations.map((citation, index) => (
          <CitationChip
            key={`${citation.source_id}-${index}`}
            projectId={projectId}
            label={citation.source_id}
            quote={citation.quote}
            source={sources.get(citation.source_id)}
          />
        ))}
      </Group>
    </List.Item>
  );
}

function Actions({ turn }: { turn: Turn }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState<'ok' | 'failed' | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(aiTurnMarkdown(turn, t));
      setCopied('ok');
    } catch {
      setCopied('failed');
    }
  };
  return (
    <Group gap="xs">
      <Button size="compact-sm" variant="default" onClick={() => void copy()}>
        {copied === 'ok' ? t('chat.ai.copied') : t('chat.ai.copy')}
      </Button>
      <Button
        size="compact-sm"
        variant="default"
        onClick={() =>
          downloadText(
            `${t('chat.ai.fileName', { id: turn.id })}.md`,
            'text/markdown',
            aiTurnMarkdown(turn, t),
          )
        }
      >
        {t('chat.ai.exportMarkdown')}
      </Button>
      <Button
        size="compact-sm"
        variant="default"
        onClick={() =>
          downloadText(
            `${t('chat.ai.fileName', { id: turn.id })}.json`,
            'application/json',
            aiTurnJson(turn, t),
          )
        }
      >
        {t('chat.ai.exportJson')}
      </Button>
      {turn.operation === 'analyze' && (
        <Button
          size="compact-sm"
          variant="default"
          onClick={() =>
            downloadText(`${t('chat.ai.fileName', { id: turn.id })}.csv`, 'text/csv', analysisCsv(turn))
          }
        >
          {t('chat.analysis.exportCsv')}
        </Button>
      )}
      {copied === 'failed' && (
        <Text size="xs" c="red">
          {t('chat.ai.copyFailed')}
        </Text>
      )}
    </Group>
  );
}

function DiffView({ ai }: { ai: AiTurn }) {
  const { t } = useTranslation();
  if (!ai.diff) return null;
  const lists = [
    ['added', ai.diff.added],
    ['removed', ai.diff.removed],
    ['changed', ai.diff.changed],
  ] as const;
  return (
    <Stack gap={4}>
      <Text size="sm" fw={600}>
        {t('chat.ai.diff.title')}
      </Text>
      <Text size="sm">
        {t('chat.ai.diff.summary', {
          added: formatCount(ai.diff.added.length),
          removed: formatCount(ai.diff.removed.length),
          changed: formatCount(ai.diff.changed.length),
          unchanged: formatCount(ai.diff.unchanged),
        })}
      </Text>
      {lists
        .filter(([, items]) => items.length > 0)
        .map(([kind, items]) => (
          <Text size="xs" c="dimmed" key={kind}>
            {t(`chat.ai.diff.${kind}`)}: {items.join(' · ')}
          </Text>
        ))}
    </Stack>
  );
}

function AnswerBody({ projectId, turn, ai }: { projectId: number; turn: Turn; ai: AiTurn }) {
  const { t } = useTranslation();
  const sources = new Map(turn.sources.map((source) => [sourceLabel(source), source]));
  const claims = ai.claims ?? [];
  const gaps = ai.gaps ?? [];
  const warnings = warningTexts(ai, t);
  return (
    <Stack gap="xs">
      <Group gap="xs">
        <Badge color="grape.8" variant="filled" autoContrast>
          {t('chat.ai.generated')}
        </Badge>
        {ai.status && (
          <Badge color={STATUS_COLOR[ai.status]} variant="filled" autoContrast>
            {t(`chat.ai.status.${ai.status}`)}
          </Badge>
        )}
      </Group>
      {ai.status === 'no_evidence' && <Text size="sm">{t('chat.search.noneMeaning')}</Text>}
      {ai.clarification && (
        <Alert role="note" color="blue" title={t('chat.ai.clarification')}>
          {ai.clarification}
        </Alert>
      )}
      {claims.length > 0 && (
        <List spacing={6} aria-label={t('chat.ai.claims')}>
          {claims.map((claim, index) => (
            <ClaimItem key={index} projectId={projectId} claim={claim} sources={sources} />
          ))}
        </List>
      )}
      {claims.length === 0 && gaps.length === 0 && !ai.clarification && ai.text && (
        <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
          {ai.text}
        </Text>
      )}
      {gaps.length > 0 && (
        <Stack gap={4}>
          <Text size="sm" fw={600}>
            {t('chat.ai.gaps')}
          </Text>
          <List size="sm">
            {gaps.map((gap, index) => (
              <List.Item key={index}>{gap}</List.Item>
            ))}
          </List>
        </Stack>
      )}
      {ai.sections && (
        <Text size="sm">
          {t('chat.ai.sections', {
            summarized: formatCount(ai.sections.summarized),
            total: formatCount(ai.sections.total),
          })}
          {ai.groups ? ` ${t('chat.ai.groups', { count: ai.groups })}` : ''}
        </Text>
      )}
      {ai.passages && (
        <Text size="sm">
          {t('chat.ai.passages', {
            sent: formatCount(ai.passages.sent),
            total: formatCount(ai.passages.total),
          })}
        </Text>
      )}
      {ai.analysis && (
        <Text size="sm">
          {t('chat.analysis.coverage', {
            done: formatCount(ai.analysis.documents.done),
            total: formatCount(ai.analysis.documents.total),
            sent: formatCount(ai.analysis.passages.sent),
            passages: formatCount(ai.analysis.passages.total),
            elements: formatCount(ai.analysis.elements),
          })}
        </Text>
      )}
      <DiffView ai={ai} />
      {warnings.length > 0 && (
        <Alert role="note" color="yellow" title={t('chat.ai.warningsTitle')}>
          <List size="sm">
            {warnings.map((warning) => (
              <List.Item key={warning}>{warning}</List.Item>
            ))}
          </List>
        </Alert>
      )}
      <Text size="xs" c="dimmed">
        {t('chat.ai.checkHint')}
      </Text>
      {turn.sources.length > 0 && (
        <Stack gap="xs" component="ol" aria-label={t('chat.sources.title')} p={0} m={0}>
          {turn.sources.map((source) => (
            <SourceCard key={source.ordinal} projectId={projectId} source={source} />
          ))}
        </Stack>
      )}
      <Text size="xs" c="dimmed">
        {metaTexts(ai, t).join(' · ')}
      </Text>
      <Actions turn={turn} />
    </Stack>
  );
}

/**
 * Lo que lleva escrito una respuesta en marcha, **sin verificar** (fase 15, iteración 2): texto plano, sin citas ni
 * enlaces, con la marca bien visible. No es una región viva (cambia cada segundo); la respuesta final la sustituye.
 */
function DraftAnswer({ claims }: { claims: string[] }) {
  const { t } = useTranslation();
  return (
    <Stack gap={4} data-testid="ai-draft" aria-label={t('chat.ai.draft.label')} role="group">
      <Group gap="xs">
        <Badge color="yellow" variant="light">
          {t('chat.ai.draft.unverified')}
        </Badge>
        <Text size="xs" c="dimmed">
          {t('chat.ai.draft.hint')}
        </Text>
      </Group>
      <List size="sm" spacing={2}>
        {claims.map((claim, index) => (
          <List.Item key={index}>{claim}</List.Item>
        ))}
      </List>
    </Stack>
  );
}

interface AiTurnResultProps {
  projectId: number;
  turn: Turn;
  /** Último progreso del run (solo del turno en curso). */
  progress: RunProgress | null;
  /** Afirmaciones sin verificar de la respuesta que se está escribiendo (`chat_ai_stream`; vacía si no hay). */
  draft?: string[];
  stopping: boolean;
  onStop: (turn: Turn) => void;
  onRetry: (turn: Turn) => void;
  retrying: boolean;
}

/**
 * Turno con IA (fase 13, §10): estado en curso con «Detener», o la respuesta con sus afirmaciones y referencias,
 * avisos, modelo, destino y consumo. El cuerpo no es una región viva; los cambios de estado los anuncia el `status`
 * oculto de la conversación.
 */
export function AiTurnResult({
  projectId,
  turn,
  progress,
  draft = [],
  stopping,
  onStop,
  onRetry,
  retrying,
}: AiTurnResultProps) {
  const { t } = useTranslation();
  const state = aiState(turn, progress?.phase ?? null);
  const ai = turn.ai;
  const retry = (
    <Group>
      <Button size="compact-sm" variant="light" onClick={() => onRetry(turn)} loading={retrying}>
        {t('chat.ai.retry')}
      </Button>
    </Group>
  );

  if (state === 'queued' || state === 'searching' || state === 'generating' || state === 'validating') {
    return (
      <Stack gap="xs">
        <Group justify="space-between" wrap="wrap">
          <Group gap="xs">
            <Loader size="sm" aria-hidden="true" />
            <Text size="sm">{aiStateLabel(t, state)}</Text>
          </Group>
          <Button
            size="compact-sm"
            variant="default"
            color="red"
            onClick={() => onStop(turn)}
            loading={stopping}
            disabled={!turn.run_id}
          >
            {t('chat.ai.stop')}
          </Button>
        </Group>
        <Text size="xs" c="dimmed">
          {t('chat.ai.stopHint')}
        </Text>
        {draft.length > 0 && <DraftAnswer claims={draft} />}
      </Stack>
    );
  }
  if (state === 'restricted') {
    return (
      <Alert role="note" color="gray">
        {t('chat.turn.restricted')}
      </Alert>
    );
  }
  if (state === 'cancelled' || state === 'interrupted') {
    return (
      <Stack gap="xs">
        <Alert role="note" color={state === 'cancelled' ? 'gray' : 'yellow'} title={aiStateLabel(t, state)}>
          {state === 'cancelled' ? t('chat.ai.cancelled') : t('chat.ai.interrupted')}
        </Alert>
        {retry}
      </Stack>
    );
  }
  if (state === 'error' || !ai) {
    const code = ai?.error_code ?? 'ai_error';
    return (
      <Stack gap="xs">
        <Alert role="note" color="red" title={aiStateLabel(t, 'error')}>
          {t(`chat.ai.errorCode.${code}`, { defaultValue: t('chat.ai.errorCode.ai_error') })}
        </Alert>
        {ai && metaTexts(ai, t).length > 0 && (
          <Text size="xs" c="dimmed">
            {metaTexts(ai, t).join(' · ')}
          </Text>
        )}
        {retry}
      </Stack>
    );
  }
  return <AnswerBody projectId={projectId} turn={turn} ai={ai} />;
}
