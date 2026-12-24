import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { isApiError } from '../../api/client';
import { useCancelRun, useRunEvents } from '../runs/useRuns';
import { retryBody } from './turnRequest';
import {
  type ChatScope,
  DEFAULT_SCOPE,
  isAiActive,
  isAiOperation,
  newClientTurnId,
  type Turn,
  TURN_PAGE,
  type TurnCreate,
  turnsKey,
  useConversation,
  useCreateAnalysis,
  useCreateTurn,
  useScopeOptions,
  useTurnDraft,
  useTurns,
} from './useChat';

/** Operaciones con IA que dejan borrador mientras se escriben (fase 15, iteraciones 2 y 3). */
const STREAMED_OPERATIONS: ReadonlySet<string> = new Set(['answer', 'summarize', 'compare']);

/** Datos de una conversación abierta: turnos, ámbito, turno con IA en curso y las acciones de enviar, repetir y parar. */
export function useConversationPage(projectId: number, conversationId: number) {
  const conversation = useConversation(projectId, conversationId);
  const options = useScopeOptions(projectId);
  const [page, setPage] = useState(1);
  const turns = useTurns(projectId, conversationId, page);
  const create = useCreateTurn(projectId, conversationId);
  const reanalyze = useCreateAnalysis(projectId, conversationId);
  // Mientras el usuario no lo cambie, el ámbito es el del último turno: al abrir una conversación la interfaz nunca
  // cambia el ámbito por su cuenta.
  const [chosenScope, setScope] = useState<ChatScope | null>(null);
  const lastScope = turns.data?.items.at(-1)?.request.scope as Partial<ChatScope> | undefined;
  const scope: ChatScope = chosenScope ?? { ...DEFAULT_SCOPE, ...lastScope };
  // Turno enviado sin respuesta: un reintento con el mismo cuerpo reutiliza su id (el servidor no lo repite).
  const [pending, setPending] = useState<{ id: string; body: string } | null>(null);
  const [done, setDone] = useState(false);
  const queryClient = useQueryClient();
  // Turno con IA en curso (como mucho uno por conversación): su progreso llega por el SSE de su run.
  const activeAi = turns.data?.items.find(isAiActive);
  const { progress } = useRunEvents(activeAi?.run_id ?? '', Boolean(activeAi?.run_id), true);
  // Con `chat_ai_stream`, lo que lleva escrito una respuesta, un resumen o una comparación en marcha (sin verificar).
  const streaming =
    Boolean(options.data?.ai?.stream) &&
    activeAi !== undefined &&
    STREAMED_OPERATIONS.has(activeAi.operation) &&
    activeAi.state === 'running';
  const draft = useTurnDraft(projectId, conversationId, activeAi?.id ?? null, streaming);
  const cancel = useCancelRun();
  // Turno con IA cuyos cambios de estado se anuncian: el último enviado o el que está en curso al abrir.
  const [watchedId, setWatchedId] = useState<number | null>(null);
  // Turno cuyo «Detener» pidió el usuario (al terminar, el foco pasa a su tarjeta) y turno que se está reintentando.
  const [stoppedId, setStoppedId] = useState<number | null>(null);
  const [retryingId, setRetryingId] = useState<number | null>(null);
  const watched = turns.data?.items.find((item) => item.id === (watchedId ?? activeAi?.id));
  // Tarjetas contraídas (solo en esta vista; un turno en curso no se contrae para no ocultar su progreso).
  const [collapsedIds, setCollapsedIds] = useState<ReadonlySet<number>>(new Set());
  const toggle = (id: number) =>
    setCollapsedIds((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const pageIds = (turns.data?.items ?? []).map((item) => item.id);
  const allCollapsed = pageIds.length > 0 && pageIds.every((id) => collapsedIds.has(id));
  const total = turns.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / TURN_PAGE));
  const send = (body: Omit<TurnCreate, 'client_turn_id'>, clientTurnId: string) => {
    setDone(false);
    create.mutate(
      { ...body, client_turn_id: clientTurnId },
      {
        onError: (error) => {
          // El id ya era de un turno del otro modo: el siguiente envío lleva uno nuevo.
          if (isApiError(error, 409) && error.problem.code === 'chat_turn_conflict') setPending(null);
        },
        onSuccess: (created) => {
          setPending(null);
          if (isAiOperation(created.operation)) {
            setWatchedId(created.id);
          } else {
            setWatchedId(null);
            setDone(true);
          }
          setPage(Math.max(1, Math.ceil((total + 1) / TURN_PAGE)));
        },
      },
    );
  };
  const submit = (body: Omit<TurnCreate, 'client_turn_id'>) => {
    const key = JSON.stringify(body);
    const clientTurnId = pending?.body === key ? pending.id : newClientTurnId();
    setPending({ id: clientTurnId, body: key });
    setRetryingId(null);
    send(body, clientTurnId);
  };
  // Reintentar es otra petición: siempre con un id nuevo.
  const retry = (turn: Turn) => {
    setPending(null);
    setRetryingId(turn.id);
    if (turn.operation === 'analyze') {
      // Un análisis se repite con su petición y su ámbito; el servidor vuelve a comprobar los topes.
      const request = turn.request as { text?: string; scope?: ChatScope; whole_scope?: boolean };
      reanalyze.mutate(
        {
          text: request.text ?? '',
          scope: request.scope ?? DEFAULT_SCOPE,
          whole_scope: Boolean(request.whole_scope),
          client_turn_id: newClientTurnId(),
        },
        { onSuccess: (created) => setWatchedId(created.id) },
      );
      return;
    }
    send(retryBody(turn), newClientTurnId());
  };
  const refreshTurns = () =>
    void queryClient.invalidateQueries({ queryKey: turnsKey(projectId, conversationId) });
  const stop = (turn: Turn) => {
    if (!turn.run_id) return;
    setWatchedId(turn.id);
    setStoppedId(turn.id);
    cancel.mutate(turn.run_id, {
      onSuccess: refreshTurns,
      onError: (error) => {
        refreshTurns();
        // 409: el run ya había terminado; el historial refrescado lo dice, no es un error que mostrar.
        if (isApiError(error, 409)) cancel.reset();
      },
    });
  };

  /** Un análisis recién lanzado: se anuncia su estado y se pasa a la página donde queda. */
  const analysisLaunched = (turn: Turn) => {
    setWatchedId(turn.id);
    setPage(Math.max(1, Math.ceil((total + 1) / TURN_PAGE)));
  };

  return {
    conversation,
    options,
    turns,
    page,
    pages,
    setPage,
    create,
    reanalyze,
    cancel,
    scope,
    setScope,
    done,
    activeAi,
    progress,
    streaming,
    draft,
    watched,
    stoppedId,
    retryingId,
    collapsedIds,
    toggle,
    pageIds,
    allCollapsed,
    toggleAll: () => setCollapsedIds(allCollapsed ? new Set() : new Set(pageIds)),
    submit,
    retry,
    stop,
    analysisLaunched,
  };
}
