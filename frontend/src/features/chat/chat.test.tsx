import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { callsTo, session, stubApi, USER } from '../../test/api';
import { PROJECT } from '../../test/fixtures';
import { renderRoute } from '../../test/render';

const BASE = '/api/v1/projects/7';
const CONVERSATION = {
  id: 3,
  project_id: 7,
  title: 'Facturas',
  created_at: '2026-12-01T08:00:00Z',
  updated_at: '2026-12-01T09:00:00Z',
};
const OPTIONS = {
  has_context: true,
  folders: ['2024', '2025'],
  domains: [{ key: 'finanzas', label: 'Finanzas', documents: 2 }],
  material_types: [{ key: 'factura', label: 'Factura', documents: 2 }],
  axes: [],
  index_status: 'ready',
  indexed_at: '2026-12-01T07:00:00Z',
  updating: false,
};
const SCOPE = {
  corpus: 'context',
  versions: 'current',
  folders: [],
  domains: [],
  material_types: [],
  axes: [],
};

function turn(overrides: Record<string, unknown>) {
  return {
    id: 10,
    seq: 1,
    client_turn_id: 'abcdefgh',
    operation: 'search',
    request: { operation: 'search', scope: SCOPE, text: 'luz', search_mode: 'auto' },
    result: null,
    state: 'completed',
    generation: 'g1',
    created_at: '2026-12-01T09:00:00Z',
    sources: [],
    scope_changed: false,
    ...overrides,
  };
}

const SEARCH_TURN = turn({
  result: {
    documents: 1,
    passages: 3,
    shown: 1,
    excluded: 2,
    superseded_hidden: 1,
    coverage: 'partial',
    reasons: ['not_indexed:no_json', 'excluded', 'superseded_hidden'],
    suggestions: [],
    built_at: '2026-12-01T07:00:00Z',
    summary: { documents: 4, not_indexed: { no_json: 1 }, truncated: 0, unknown_coverage: 0, degraded: 0 },
  },
  sources: [
    {
      ordinal: 1,
      output: '2024/factura.md',
      title: 'Factura de enero',
      section: 'Factura › Importes',
      page_numbers: [2],
      passage_id: 'p1',
      context_key: '2024/factura.pdf',
      kind: 'text',
      quote: 'Importe de la luz',
      snippet: 'Importe de la \u0002luz\u0003.',
      state: 'ok',
    },
    {
      ordinal: 2,
      output: '2024/acta.md',
      title: 'Acta',
      section: 'Inicio del documento',
      page_numbers: [],
      passage_id: 'p9',
      context_key: null,
      kind: 'generated',
      quote: 'Foto de un contador de luz',
      snippet: 'Foto de un contador de \u0002luz\u0003',
      state: 'changed',
    },
  ],
});

function routes(extra: Parameters<typeof stubApi>[0] = {}) {
  return {
    ...session(USER),
    [`GET ${BASE}`]: { body: PROJECT },
    [`GET ${BASE}/conversations`]: { body: { items: [CONVERSATION], total: 1 } },
    [`GET ${BASE}/conversations/3`]: { body: CONVERSATION },
    [`GET ${BASE}/chat/scope`]: { body: OPTIONS },
    [`GET ${BASE}/conversations/3/turns`]: { body: { items: [], total: 0 } },
    ...extra,
  };
}

describe('ChatPage', () => {
  it('busca sin IA con el ámbito por defecto y muestra fuentes, cobertura y enlaces al visor', async () => {
    let turns: unknown[] = [];
    const fetchMock = stubApi(
      routes({
        [`GET ${BASE}/conversations/3/turns`]: () => ({ body: { items: turns, total: turns.length } }),
        [`POST ${BASE}/conversations/3/turns`]: () => {
          turns = [SEARCH_TURN];
          return { status: 201, body: SEARCH_TURN };
        },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    await user.type(await screen.findByRole('textbox', { name: /Qué buscar/ }), 'luz');
    await user.click(screen.getByRole('button', { name: 'Buscar' }));

    const article = await screen.findByRole('article', { name: 'Consulta 1' });
    const [post] = callsTo(fetchMock, 'POST', `${BASE}/conversations/3/turns`);
    const body = (await post?.json()) as Record<string, unknown>;
    expect(body).toMatchObject({
      operation: 'search',
      text: 'luz',
      scope: { corpus: 'context', versions: 'current' },
    });
    expect(String(body.client_turn_id)).toMatch(/^[A-Za-z0-9_-]{8,64}$/);

    expect(within(article).getByText(/1 documento con coincidencias \(3 pasajes\)/)).toBeInTheDocument();
    const link = within(article).getByRole('link', { name: 'Factura de enero' });
    const url = new URL(link.getAttribute('href') ?? '', 'http://x');
    expect(url.pathname).toBe('/projects/7/documents/view');
    expect(url.searchParams.get('path')).toBe('2024/factura.md');
    expect(url.searchParams.get('section')).toBe('Factura › Importes');
    expect(url.searchParams.get('quote')).toBe('Importe de la luz');
    expect(within(article).getAllByText('luz', { selector: 'mark' })).toHaveLength(2);
    expect(within(article).getByText('Descripción automática de imagen')).toBeInTheDocument();
    expect(within(article).getByText('El documento cambió desde esta consulta')).toBeInTheDocument();
    expect(within(article).getByText('Cobertura parcial')).toBeInTheDocument();
    expect(within(article).getByText(/1 documento sin el JSON de la conversión/)).toBeInTheDocument();
    expect(within(article).getByText(/2 documentos excluidos del proyecto/)).toBeInTheDocument();
    expect(within(article).getByText(/1 versión sustituida queda fuera/)).toBeInTheDocument();
    expect(screen.getByText(/ninguna consulta invoca un modelo/)).toBeInTheDocument();
  });

  it('«Sin coincidencias» no es «no existe» y propone reformulaciones', async () => {
    stubApi(
      routes({
        [`GET ${BASE}/conversations/3/turns`]: {
          body: {
            items: [
              turn({
                result: {
                  documents: 0,
                  passages: 0,
                  shown: 0,
                  excluded: 0,
                  superseded_hidden: 0,
                  coverage: 'complete',
                  reasons: [],
                  suggestions: ['use_words', 'all_converted'],
                  built_at: null,
                  summary: null,
                },
              }),
            ],
            total: 1,
          },
        },
      }),
    );

    renderRoute('/projects/7/chat?c=3');

    expect(await screen.findByText('Sin coincidencias en este ámbito.')).toBeInTheDocument();
    expect(screen.getByText(/no significa que no exista en la organización/)).toBeInTheDocument();
    expect(screen.getByText('Buscar por palabras en lugar de la frase exacta')).toBeInTheDocument();
    expect(screen.getByText('Buscar en «Todos los convertidos»')).toBeInTheDocument();
  });

  it('distingue el recuento exacto, el listado paginado, el turno restringido y el cambio de ámbito', async () => {
    stubApi(
      routes({
        [`GET ${BASE}/conversations/3/turns`]: {
          body: {
            items: [
              turn({
                id: 11,
                seq: 1,
                operation: 'count',
                request: { operation: 'count', scope: SCOPE, group_by: 'classification' },
                result: {
                  total: 5,
                  groups: [
                    { key: 'classified', label: 'classified', count: 3 },
                    { key: 'below_threshold', label: 'below_threshold', count: 2 },
                  ],
                  groups_total: 2,
                  excluded: 0,
                  superseded_hidden: 0,
                  coverage: 'complete',
                  reasons: [],
                },
              }),
              turn({
                id: 12,
                seq: 2,
                operation: 'list',
                scope_changed: true,
                request: {
                  operation: 'list',
                  scope: { ...SCOPE, versions: 'all' },
                  list_filter: 'unclassified',
                },
                result: {
                  total: 120,
                  items: [
                    {
                      key: '2024/acta.pdf',
                      title: 'Acta de marzo',
                      folder: '2024',
                      path: 'acta.pdf',
                      domain: null,
                      material_type: null,
                      material_type_name: null,
                      is_current: false,
                    },
                  ],
                  limit: 50,
                  offset: 0,
                  excluded: 0,
                  superseded_hidden: 0,
                  coverage: 'complete',
                  reasons: [],
                },
              }),
              turn({ id: 13, seq: 3, state: 'restricted', result: null }),
            ],
            total: 3,
          },
        },
      }),
    );

    renderRoute('/projects/7/chat?c=3');

    const count = await screen.findByRole('article', { name: 'Consulta 1' });
    expect(within(count).getByText('Total exacto: 5 documentos.')).toBeInTheDocument();
    expect(within(count).getByRole('cell', { name: 'Bajo el umbral' })).toBeInTheDocument();
    const list = screen.getByRole('article', { name: 'Consulta 2' });
    expect(within(list).getByText(/120 documentos en total\. Página 1 de 3\./)).toBeInTheDocument();
    expect(within(list).getByRole('cell', { name: 'Acta de marzo' })).toBeInTheDocument();
    expect(within(list).getByRole('cell', { name: 'Sustituida' })).toBeInTheDocument();
    expect(within(list).getByText('El ámbito cambió respecto a la consulta anterior')).toBeInTheDocument();
    expect(
      within(screen.getByRole('article', { name: 'Consulta 3' })).getByText(/ya no puedes ver/),
    ).toBeInTheDocument();
  });

  it('crea, renombra y borra conversaciones (con confirmación)', async () => {
    const fetchMock = stubApi(
      routes({
        [`POST ${BASE}/conversations`]: {
          status: 201,
          body: { ...CONVERSATION, id: 4, title: 'Conversación' },
        },
        [`GET ${BASE}/conversations/4`]: { body: { ...CONVERSATION, id: 4, title: 'Conversación' } },
        [`GET ${BASE}/conversations/4/turns`]: { body: { items: [], total: 0 } },
        [`PATCH ${BASE}/conversations/3`]: { body: { ...CONVERSATION, title: 'Luz' } },
        [`DELETE ${BASE}/conversations/3`]: { status: 204 },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat');

    expect(await screen.findByText(/Tus conversaciones son privadas/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Nueva conversación' }));
    expect(
      await screen.findByText('Haz la primera consulta con el formulario de abajo.'),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Acciones de «Facturas»' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Renombrar' }));
    const name = await screen.findByRole('textbox', { name: 'Nombre' });
    await user.clear(name);
    await user.type(name, 'Luz');
    await user.click(screen.getByRole('button', { name: 'Guardar' }));
    await waitFor(() => expect(callsTo(fetchMock, 'PATCH', `${BASE}/conversations/3`)).toHaveLength(1));

    await user.click(screen.getByRole('button', { name: 'Acciones de «Facturas»' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Eliminar conversación' }));
    expect(await screen.findByText(/No se puede deshacer/)).toBeInTheDocument();
    expect(callsTo(fetchMock, 'DELETE', `${BASE}/conversations/3`)).toHaveLength(0);
    await user.click(screen.getByRole('button', { name: 'Eliminar conversación' }));
    await waitFor(() => expect(callsTo(fetchMock, 'DELETE', `${BASE}/conversations/3`)).toHaveLength(1));
  });

  it('avisa si la búsqueda no está preparada y del error del chat desactivado', async () => {
    stubApi(
      routes({
        [`GET ${BASE}/chat/scope`]: { body: { ...OPTIONS, index_status: 'missing', indexed_at: null } },
      }),
    );

    renderRoute('/projects/7/chat?c=3');

    expect(
      await screen.findByText('La búsqueda de este proyecto aún no está preparada.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Prepararla en «Buscar en el contenido»' })).toHaveAttribute(
      'href',
      '/projects/7/search',
    );
  });

  it('muestra el problema si el administrador desactivó el chat', async () => {
    stubApi(
      routes({
        [`GET ${BASE}/conversations`]: {
          status: 403,
          body: {
            title: 'Chat desactivado',
            status: 403,
            code: 'chat_disabled',
            detail: 'Lo desactivó un admin.',
          },
        },
      }),
    );

    renderRoute('/projects/7/chat');

    expect(await screen.findByText(/El chat está desactivado en esta instalación/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Nueva conversación' })).not.toBeInTheDocument();
  });

  it('reintenta con el mismo id solo si la consulta no cambió, y anuncia que terminó', async () => {
    let fail = true;
    const fetchMock = stubApi(
      routes({
        [`POST ${BASE}/conversations/3/turns`]: () =>
          fail
            ? { status: 503, body: { title: 'No disponible', status: 503 } }
            : { status: 201, body: SEARCH_TURN },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    const text = await screen.findByRole('textbox', { name: /Qué buscar/ });
    await user.type(text, 'luz');
    await user.click(screen.getByRole('button', { name: 'Buscar' }));
    expect(await screen.findByText('La consulta no se ha podido completar.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Buscar' }));
    await waitFor(() => expect(callsTo(fetchMock, 'POST', `${BASE}/conversations/3/turns`)).toHaveLength(2));
    await user.type(text, ' cara');
    fail = false;
    await user.click(screen.getByRole('button', { name: 'Buscar' }));
    expect(await screen.findByText('Consulta completada.')).toBeInTheDocument();

    const ids = await Promise.all(
      callsTo(fetchMock, 'POST', `${BASE}/conversations/3/turns`).map(
        async (request) => ((await request.json()) as { client_turn_id: string }).client_turn_id,
      ),
    );
    expect(ids[1]).toBe(ids[0]);
    expect(ids[2]).not.toBe(ids[0]);
  });

  it('abre la conversación con el ámbito de su último turno', async () => {
    stubApi(
      routes({
        [`GET ${BASE}/conversations/3/turns`]: {
          body: {
            items: [turn({ request: { ...SEARCH_TURN.request, scope: { ...SCOPE, corpus: 'all' } } })],
            total: 1,
          },
        },
      }),
    );

    renderRoute('/projects/7/chat?c=3');

    expect(await screen.findByText(/Incluye los documentos convertidos que no están/)).toBeInTheDocument();
  });
});
