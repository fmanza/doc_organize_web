import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { callsTo, session, stubApi, USER } from '../../test/api';
import { PROJECT } from '../../test/fixtures';
import { renderRoute } from '../../test/render';

const BASE = '/api/v1/projects/7';
const SCOPE = {
  corpus: 'context',
  versions: 'current',
  folders: [],
  domains: [],
  material_types: [],
  axes: [],
};
const OPTIONS = {
  has_context: true,
  folders: ['2024'],
  domains: [{ key: 'finanzas', label: 'Finanzas', documents: 2 }],
  material_types: [],
  axes: [],
  index_status: 'ready',
  indexed_at: '2026-12-01T07:00:00Z',
  updating: false,
};
const CONVERSATION = {
  id: 3,
  project_id: 7,
  title: 'Facturas',
  created_at: '2026-12-01T08:00:00Z',
  updated_at: '2026-12-01T09:00:00Z',
};

function assistant(overrides: Record<string, unknown> = {}, spec: Record<string, unknown> = {}) {
  return {
    ref: '5',
    kind: 'template',
    scope: 'project',
    status: 'published',
    version: 1,
    current_version: 1,
    has_draft: false,
    can_manage: true,
    is_owner: true,
    lock_version: 2,
    updated_at: '2026-12-01T09:00:00Z',
    spec: {
      kind: 'template',
      name: 'Buscar en facturas',
      description: 'Facturas por tema',
      instructions: '',
      template: '{{tema}} factura',
      variables: [
        { name: 'tema', label: 'Tema', type: 'text', required: true, max_length: 200, options: [] },
      ],
      operation: 'search',
      default_scope: { corpus: 'context', versions: 'current' },
      output_format: 'text',
      limits: {},
      examples: [],
      ...spec,
    },
    ...overrides,
  };
}

function turn(id: number, seq: number, extra: Record<string, unknown> = {}) {
  return {
    id,
    seq,
    client_turn_id: `turno-${id}-abcdef`,
    operation: 'search',
    request: { operation: 'search', scope: SCOPE, text: 'luz factura', search_mode: 'auto' },
    result: {
      documents: 0,
      passages: 0,
      shown: 0,
      excluded: 0,
      superseded_hidden: 0,
      coverage: 'complete',
      reasons: [],
      suggestions: [],
      built_at: null,
      summary: null,
    },
    state: 'completed',
    generation: 'g1',
    created_at: '2026-12-01T09:00:00Z',
    sources: [],
    scope_changed: false,
    ...extra,
  };
}

function chatRoutes(extra: Parameters<typeof stubApi>[0] = {}) {
  return {
    ...session(USER),
    [`GET ${BASE}`]: { body: PROJECT },
    [`GET ${BASE}/conversations`]: { body: { items: [CONVERSATION], total: 1 } },
    [`GET ${BASE}/conversations/3`]: { body: CONVERSATION },
    [`GET ${BASE}/chat/scope`]: { body: OPTIONS },
    [`GET ${BASE}/assistants`]: { body: { items: [assistant()], total: 1 } },
    ...extra,
  };
}

describe('Asistentes en el chat', () => {
  it('usa una plantilla con sus variables y el turno muestra el asistente y su versión', async () => {
    let turns: unknown[] = [];
    const used = { ref: '5', name: 'Buscar en facturas', version: 1, variables: { tema: 'luz' } };
    const fetchMock = stubApi(
      chatRoutes({
        [`GET ${BASE}/conversations/3/turns`]: () => ({ body: { items: turns, total: turns.length } }),
        [`POST ${BASE}/conversations/3/turns`]: () => {
          turns = [turn(10, 1, { request: { ...turn(10, 1).request, assistant: used } })];
          return { status: 201, body: turns[0] };
        },
      }),
    );
    const user = userEvent.setup();
    renderRoute('/projects/7/chat?c=3');

    await user.click(await screen.findByRole('combobox', { name: 'Plantilla de búsqueda' }));
    await user.click(await screen.findByRole('option', { name: 'Buscar en facturas (v1)', hidden: true }));
    expect(screen.queryByRole('textbox', { name: /Qué buscar/ })).not.toBeInTheDocument();
    const submit = screen.getByRole('button', { name: 'Buscar' });
    expect(submit).toBeDisabled();
    await user.type(screen.getByRole('textbox', { name: /Tema/ }), 'luz');
    await user.click(submit);

    const article = await screen.findByRole('article', { name: 'Consulta 1' });
    const [post] = callsTo(fetchMock, 'POST', `${BASE}/conversations/3/turns`);
    expect(await post?.json()).toMatchObject({
      operation: 'search',
      text: null,
      assistant: { ref: '5', version: 1, variables: { tema: 'luz' } },
    });
    expect(within(article).getByText('Asistente Buscar en facturas (v1)')).toBeInTheDocument();
  });

  it('contrae y expande las tarjetas una a una y todas a la vez', async () => {
    stubApi(
      chatRoutes({
        [`GET ${BASE}/conversations/3/turns`]: { body: { items: [turn(10, 1), turn(11, 2)], total: 2 } },
      }),
    );
    const user = userEvent.setup();
    renderRoute('/projects/7/chat?c=3');

    const first = await screen.findByRole('article', { name: 'Consulta 1' });
    const toggle = within(first).getByRole('button', { name: 'Contraer' });
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    await user.click(toggle);
    expect(within(first).getByRole('button', { name: 'Expandir' })).toHaveAttribute('aria-expanded', 'false');

    await user.click(screen.getByRole('button', { name: 'Contraer todo' }));
    const second = screen.getByRole('article', { name: 'Consulta 2' });
    expect(within(second).getByRole('button', { name: 'Expandir' })).toHaveAttribute(
      'aria-expanded',
      'false',
    );
    await user.click(screen.getByRole('button', { name: 'Expandir todo' }));
    expect(within(first).getByRole('button', { name: 'Contraer' })).toHaveAttribute('aria-expanded', 'true');
  });
});

describe('AssistantsPage', () => {
  const builtin = assistant(
    {
      ref: 'builtin.summarize_document',
      kind: 'assistant',
      scope: 'builtin',
      can_manage: false,
      is_owner: false,
    },
    { kind: 'assistant', name: 'Resumir documento', operation: 'summarize', template: '', variables: [] },
  );

  it('crea un borrador y lo publica', async () => {
    const draft = assistant({
      ref: '9',
      status: 'draft',
      version: null,
      current_version: null,
      has_draft: true,
    });
    const fetchMock = stubApi({
      ...session(USER),
      [`GET ${BASE}`]: { body: PROJECT },
      [`GET ${BASE}/assistants`]: { body: { items: [builtin], total: 1 } },
      [`POST ${BASE}/assistants`]: { status: 201, body: draft },
      [`POST ${BASE}/assistants/9/publish`]: { body: { ...draft, status: 'published', has_draft: false } },
    });
    const user = userEvent.setup();
    renderRoute('/projects/7/assistants');

    expect(await screen.findByText('Resumir documento')).toBeInTheDocument();
    expect(screen.getByText('Inicial')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Nuevo asistente' }));
    const dialog = await screen.findByRole('dialog');
    await user.type(within(dialog).getByRole('textbox', { name: /Nombre/ }), 'Mi asistente');
    await user.type(
      within(dialog).getByRole('textbox', { name: /Indicaciones/ }),
      'Responde en tres frases.',
    );
    await user.click(within(dialog).getByRole('button', { name: 'Guardar borrador' }));
    const [created] = callsTo(fetchMock, 'POST', `${BASE}/assistants`);
    expect(await created?.json()).toMatchObject({
      scope: 'personal',
      spec: { name: 'Mi asistente', instructions: 'Responde en tres frases.', operation: 'answer' },
    });
    await user.click(await within(dialog).findByRole('button', { name: 'Publicar versión' }));
    const [published] = callsTo(fetchMock, 'POST', `${BASE}/assistants/9/publish`);
    expect(await published?.json()).toEqual({ lock_version: 2 });
  });

  it('borrar uno ya usado lo archiva y lo dice; un fichero que no es JSON no se manda', async () => {
    const fetchMock = stubApi({
      ...session(USER),
      [`GET ${BASE}`]: { body: PROJECT },
      [`GET ${BASE}/assistants`]: { body: { items: [assistant()], total: 1 } },
      [`DELETE ${BASE}/assistants/5`]: {
        body: { deleted: false, assistant: assistant({ status: 'archived' }) },
      },
    });
    const user = userEvent.setup();
    renderRoute('/projects/7/assistants');

    await user.click(await screen.findByRole('button', { name: 'Acciones de Buscar en facturas' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Borrar' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Borrar' }));
    expect(await screen.findByText(/se ha archivado en lugar de borrarse/)).toBeInTheDocument();

    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, new File(['no es json'], 'x.json', { type: 'application/json' }));
    expect(await screen.findByText('El fichero no es un asistente exportado en JSON.')).toBeInTheDocument();
    await waitFor(() => expect(callsTo(fetchMock, 'POST', `${BASE}/assistants/import`)).toHaveLength(0));
  });
});
