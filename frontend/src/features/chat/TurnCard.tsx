import { Alert, Badge, Button, Card, Group, Stack, Text } from '@mantine/core';
import { type TFunction } from 'i18next';
import { type ReactNode, useEffect, useId, useRef } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError, type Problem } from '../../api/client';
import { ErrorAlert } from '../../components/ErrorAlert';
import { formatDateTime } from '../../components/format';
import { problemTitle } from '../../components/problem';
import { usedAssistant } from './turnRequest';
import type { ChatScope, Turn, TurnCreate } from './useChat';

/** Resumen del ámbito de un turno para su cabecera («Contexto · vigentes · 2 filtros»). */
function scopeSummary(t: TFunction, scope: Partial<ChatScope>) {
  const filters =
    (scope.folders?.length ?? 0) +
    (scope.domains?.length ?? 0) +
    (scope.material_types?.length ?? 0) +
    (scope.axes?.length ?? 0);
  return [
    scope.corpus === 'all' ? t('chat.scope.all') : t('chat.scope.context'),
    scope.versions === 'all' ? t('chat.scope.historical') : t('chat.scope.current'),
    ...(filters ? [t('chat.scope.filters', { count: filters })] : []),
  ].join(' · ');
}

/** Nombre corto de un documento (la ruta sin carpetas). */
function fileName(path: string | null | undefined): string {
  return (path ?? '').split('/').pop() ?? '';
}

export function TurnHeader({ turn }: { turn: Turn }) {
  const { t } = useTranslation();
  const request = turn.request as Partial<TurnCreate> & { scope?: Partial<ChatScope> };
  const assistant = usedAssistant(turn);
  const what =
    turn.operation === 'search' || turn.operation === 'answer'
      ? `«${request.text ?? ''}»`
      : turn.operation === 'summarize'
        ? fileName(request.output)
        : turn.operation === 'compare'
          ? (request.outputs ?? []).map(fileName).join(' ↔ ')
          : turn.operation === 'count'
            ? t(`chat.groupBy.${request.group_by ?? 'domain'}`)
            : [t(`chat.listFilter.${request.list_filter ?? 'all'}`), request.list_value]
                .filter(Boolean)
                .join(': ');
  return (
    <Group justify="space-between" gap="xs" wrap="wrap">
      <Group gap="xs">
        <Badge variant="light">{t(`chat.operation.${turn.operation}`)}</Badge>
        {assistant && (
          <Badge variant="outline" color="grape">
            {t('chat.assistant.used', { name: assistant.name, version: assistant.version })}
          </Badge>
        )}
        <Text fw={600} style={{ wordBreak: 'break-word' }}>
          {what}
        </Text>
      </Group>
      <Text size="xs" c="dimmed">
        {scopeSummary(t, request.scope ?? {})} · {formatDateTime(turn.created_at)}
      </Text>
    </Group>
  );
}

/** Error al enviar un turno: los del modo IA con su explicación y la acción disponible (§10). */
export function TurnError({
  error,
  operation,
}: {
  error: unknown;
  operation: TurnCreate['operation'] | undefined;
}) {
  const { t } = useTranslation();
  if (error instanceof ApiError) {
    const { code } = error.problem;
    const title = problemTitle(error.problem, t);
    if (code === 'chat_turn_conflict') {
      return (
        <Alert color="yellow" role="alert" title={title}>
          {t('chat.ai.errors.chat_turn_conflict')}
        </Alert>
      );
    }
    if (error.status === 422 && operation === 'compare') {
      return (
        <Alert color="yellow" role="alert" title={title}>
          {t('chat.composer.sameDocument')}
        </Alert>
      );
    }
    if (code === 'chat_ai_disabled') {
      const reason = (error.problem as Problem & { reason?: string }).reason;
      return (
        <Alert color="orange" role="alert" title={title}>
          {reason === 'not_classified'
            ? t('chat.ai.reason.not_classified')
            : reason === 'external_not_allowed'
              ? t('chat.ai.reason.external_not_allowed')
              : reason === 'local_only_folder'
                ? t('chat.ai.reason.local_only_folder')
                : t('chat.ai.reason.not_configured')}
        </Alert>
      );
    }
    if (code === 'chat_turn_active' || code === 'chat_ai_busy' || code === 'chat_document_not_found') {
      return (
        <Alert color="yellow" role="alert" title={title}>
          {code === 'chat_turn_active'
            ? t('chat.ai.errors.chat_turn_active')
            : code === 'chat_ai_busy'
              ? t('chat.ai.errors.chat_ai_busy')
              : t('chat.ai.errors.chat_document_not_found')}
        </Alert>
      );
    }
  }
  return <ErrorAlert error={error} />;
}

/**
 * Tarjeta de un turno (`article`, enfocable por programa). Al terminar un turno con IA el foco no se mueve solo, salvo
 * para no perderlo: si el usuario pidió «Detener», o si el foco estaba dentro y su botón desaparece, pasa a la propia
 * tarjeta (WCAG 2.4.3).
 */
export function TurnCard({
  label,
  active,
  focusWhenDone,
  header,
  collapsed,
  onToggle,
  children,
}: {
  label: string;
  active: boolean;
  focusWhenDone: boolean;
  header: ReactNode;
  collapsed: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const bodyId = useId();
  const ref = useRef<HTMLElement>(null);
  const focusInside = useRef(false);
  const wasActive = useRef(active);
  useEffect(() => {
    const node = ref.current;
    if (wasActive.current && !active && node) {
      const lost = document.activeElement === null || document.activeElement === document.body;
      if (focusWhenDone || (focusInside.current && lost)) {
        node.focus();
      }
    }
    wasActive.current = active;
  }, [active, focusWhenDone]);
  return (
    <Card
      withBorder
      ref={ref}
      component="article"
      tabIndex={-1}
      aria-label={label}
      aria-busy={active || undefined}
      onFocus={() => {
        focusInside.current = true;
      }}
      onBlur={(event) => {
        focusInside.current = ref.current?.contains(event.relatedTarget as Node | null) ?? false;
      }}
    >
      <Stack gap="xs">
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <div style={{ flex: 1, minWidth: 0 }}>{header}</div>
          <Button
            variant="subtle"
            size="compact-xs"
            aria-expanded={!collapsed}
            aria-controls={bodyId}
            onClick={onToggle}
          >
            {collapsed ? t('chat.turn.expand') : t('chat.turn.collapse')}
          </Button>
        </Group>
        <div id={bodyId} hidden={collapsed}>
          {children}
        </div>
      </Stack>
    </Card>
  );
}
