import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { callsTo, session, stubApi, USER } from '../../test/api';
import { PROJECT } from '../../test/fixtures';
import { renderRoute } from '../../test/render';
import { analysisCsv } from './aiExport';
import type { Turn } from './useChat';

const BASE = '/api/v1/projects/7';
const CONVERSATION = {
  id: 3,
  project_id: 7,
  title: 'Requisitos',
  created_at: '2026-12-01T08:00:00Z',
  updated_at: '2026-12-01T09:00:00Z',
};
const AI = {
  available: true,
  reason: null,
  model: 'doc-organize-answer',
  destination: 'external',
  max_passages: 12,
  local_only_folders: 1,
  analysis_enabled: true,
};
const OPTIONS = {
  has_context: true,
  folders: ['2024'],
  domains: [],
  material_types: [],
  axes: [],
  index_status: 'ready',
  indexed_at: '2026-12-01T07:00:00Z',
  updating: false,
  ai: AI,
};
const ESTIMATE = {
  can_run: true,
  documents: 3,
  passages: 40,
  calls: 5,
  prompt_tokens: 21000,
  seconds: 50,
  destination: 'external',
  local_only_excluded: 1,
  truncated: 0,
  unknown_coverage: 0,
  over: [],
  max_documents: 60,
  max_calls: 150,
  items: [],
};

function routes(extra: Parameters<typeof stubApi>[0] = {}) {
  return {
    ...session(USER),
    [`GET ${BASE}`]: { body: PROJECT },
    [`GET ${BASE}/conversations`]: { body: { items: [CONVERSATION], total: 1 } },
    [`GET ${BASE}/conversations/3`]: { body: CONVERSATION },
    [`GET ${BASE}/chat/scope`]: { body: OPTIONS },
    [`GET ${BASE}/conversations/3/turns`]: { body: { items: [], total: 0 } },
    [`GET ${BASE}/documents`]: { body: { items: [], total: 0 } },
    ...extra,
  };
}

describe('ChatPage: análisis exhaustivo (F3)', () => {
  it('no ofrece el análisis si está desactivado', async () => {
    stubApi(
      routes({
        [`GET ${BASE}/chat/scope`]: { body: { ...OPTIONS, ai: { ...AI, analysis_enabled: false } } },
      }),
    );

    renderRoute('/projects/7/chat?c=3');

    expect(await screen.findByRole('radio', { name: 'Responder con IA' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Analizar todo…' })).not.toBeInTheDocument();
  });

  it('estima antes de lanzar y solo lanza lo estimado', async () => {
    const user = userEvent.setup();
    const fetchMock = stubApi(
      routes({
        [`POST ${BASE}/conversations/3/analysis/estimate`]: { body: ESTIMATE },
        [`POST ${BASE}/conversations/3/analysis`]: {
          status: 202,
          body: {
            id: 30,
            seq: 1,
            client_turn_id: 'abcdefgh',
            operation: 'analyze',
            mode: 'ai',
            request: { text: 'requisitos de seguridad' },
            result: {},
            state: 'queued',
            run_id: '22222222-2222-4222-8222-222222222222',
            ai: null,
            generation: null,
            created_at: '2026-12-01T09:00:00Z',
            sources: [],
          },
        },
      }),
    );

    renderRoute('/projects/7/chat?c=3');
    await user.click(await screen.findByRole('button', { name: 'Analizar todo…' }));
    const dialog = await screen.findByRole('dialog', { name: 'Análisis exhaustivo' });
    const launch = within(dialog).getByRole('button', { name: 'Lanzar el análisis' });
    expect(launch).toBeDisabled();

    await user.type(within(dialog).getByLabelText('Qué elementos extraer'), 'requisitos de seguridad');
    await user.click(within(dialog).getByRole('button', { name: 'Estimar' }));

    expect(await within(dialog).findByText('Llamadas al modelo (aprox.)')).toBeInTheDocument();
    expect(
      within(dialog).getByText(/1 documento de carpetas «sin IA externa» queda fuera/),
    ).toBeInTheDocument();
    expect(launch).toBeEnabled();

    // Cambiar la petición obliga a estimar de nuevo.
    await user.type(within(dialog).getByLabelText('Qué elementos extraer'), ' críticos');
    expect(launch).toBeDisabled();
    await user.click(within(dialog).getByRole('button', { name: 'Estimar' }));
    await waitFor(() => expect(launch).toBeEnabled());
    await user.click(launch);

    await waitFor(() =>
      expect(callsTo(fetchMock, 'POST', `${BASE}/conversations/3/analysis`)).toHaveLength(1),
    );
    const sent = (await callsTo(fetchMock, 'POST', `${BASE}/conversations/3/analysis`)[0].json()) as {
      text: string;
      whole_scope: boolean;
    };
    expect(sent.text).toBe('requisitos de seguridad críticos');
    expect(sent.whole_scope).toBe(false);
  });

  it('no deja lanzar un análisis por encima de los topes', async () => {
    const user = userEvent.setup();
    stubApi(
      routes({
        [`POST ${BASE}/conversations/3/analysis/estimate`]: {
          body: { ...ESTIMATE, can_run: false, documents: 80, over: ['documents'] },
        },
      }),
    );

    renderRoute('/projects/7/chat?c=3');
    await user.click(await screen.findByRole('button', { name: 'Analizar todo…' }));
    const dialog = await screen.findByRole('dialog', { name: 'Análisis exhaustivo' });
    await user.type(within(dialog).getByLabelText('Qué elementos extraer'), 'fechas');
    await user.click(within(dialog).getByRole('button', { name: 'Estimar' }));

    expect(await within(dialog).findByText(/Son 80 documentos y el máximo es 60/)).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Lanzar el análisis' })).toBeDisabled();
  });
});

describe('analysisCsv', () => {
  it('una fila por cita, con el documento y sin fórmulas activas', () => {
    const turn = {
      sources: [{ source_id: 'S1', ordinal: 1, title: 'Plan', section: 'Uno', page_numbers: [2, 3] }],
      ai: {
        claims: [
          {
            text: '=SUMA(1)',
            kind: 'documented',
            generated: false,
            version: null,
            citations: [{ source_id: 'S1', quote: 'dice "esto"' }],
          },
        ],
      },
    } as unknown as Turn;

    const csv = analysisCsv(turn);

    expect(csv.startsWith('﻿"documento";"elemento"')).toBe(true);
    expect(csv).toContain(`"Plan";"'=SUMA(1)";"documented";"S1";"Uno";"2,3";"dice ""esto"""`);
  });
});
