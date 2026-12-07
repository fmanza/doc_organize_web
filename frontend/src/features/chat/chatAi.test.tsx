import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { callsTo, session, stubApi, USER } from '../../test/api';
import { PROJECT, runOut } from '../../test/fixtures';
import { renderRoute } from '../../test/render';

type Listener = (event: MessageEvent<string>) => void;

/** `EventSource` simulado: los tests emiten los eventos del SSE del run a mano. */
class FakeEventSource {
  static instances: FakeEventSource[] = [];
  readonly url: string;
  closed = false;
  private readonly listeners = new Map<string, Listener[]>();

  constructor(url: string) {
    this.url = url;
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: Listener) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  emit(type: string, data: unknown, id: string) {
    for (const listener of this.listeners.get(type) ?? []) {
      listener(new MessageEvent(type, { data: JSON.stringify(data), lastEventId: id }));
    }
  }

  close() {
    this.closed = true;
  }
}

const BASE = '/api/v1/projects/7';
const RUN_ID = '22222222-2222-4222-8222-222222222222';
const CONVERSATION = {
  id: 3,
  project_id: 7,
  title: 'Contratos',
  created_at: '2026-12-01T08:00:00Z',
  updated_at: '2026-12-01T09:00:00Z',
};
const SCOPE = {
  corpus: 'context',
  versions: 'current',
  folders: [],
  domains: [],
  material_types: [],
  axes: [],
};
const AI_LOCAL = {
  available: true,
  reason: null,
  model: 'doc-organize-answer',
  destination: 'local',
  max_passages: 12,
  local_only_folders: 0,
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
  ai: AI_LOCAL,
};

function aiTurn(overrides: Record<string, unknown> = {}) {
  return {
    id: 20,
    seq: 1,
    client_turn_id: 'abcdefgh',
    operation: 'answer',
    mode: 'ai',
    request: { operation: 'answer', scope: SCOPE, text: '¿Cuál es el plazo de preaviso?' },
    result: {},
    ai: null,
    run_id: RUN_ID,
    state: 'queued',
    generation: null,
    created_at: '2026-12-01T09:00:00Z',
    sources: [],
    scope_changed: false,
    ...overrides,
  };
}

const ANSWER = {
  status: 'partial',
  text: 'El preaviso es de 30 días [S1].',
  claims: [
    {
      text: 'El preaviso es de 30 días; ver https://contratos.example.internal/plazos',
      kind: 'documented',
      generated: false,
      version: null,
      citations: [{ source_id: 'S1', quote: 'preaviso de treinta días' }],
    },
    {
      text: 'La renovación parece automática.',
      kind: 'inference',
      generated: true,
      version: null,
      citations: [{ source_id: 'S2', quote: null }],
    },
  ],
  gaps: ['No consta quién firma la renovación.'],
  clarification: null,
  warnings: ['coverage:truncated', 'claims_removed'],
  coverage: 'partial',
  reasons: ['truncated'],
  model: 'doc-organize-answer',
  served_model: 'ollama/modelo-local',
  destination: 'local',
  prompt_version: 'answer_v1',
  usage: { calls: 2, prompt_tokens: 1800, completion_tokens: 240, measured: true },
  validation: { removed: 1, downgraded: 0, retried: true },
  sources_supplied: 6,
  local_only_removed: 0,
  budget_dropped: 0,
  other_version_removed: 0,
  phases_ms: { retrieve: 40, generate: 900 },
  ai_generated: true,
};

const SOURCES = [
  {
    ordinal: 1,
    source_id: 'S1',
    output: '2024/contrato.md',
    title: 'Contrato de servicio',
    section: 'Contrato › Duración',
    page_numbers: [3],
    passage_id: 'p1',
    context_key: '2024/contrato.pdf',
    kind: 'text',
    quote: 'preaviso de treinta días',
    snippet: 'preaviso de treinta días',
    state: 'ok',
  },
  {
    ordinal: 2,
    source_id: 'S2',
    output: '2024/anexo.md',
    title: 'Anexo',
    section: 'Inicio del documento',
    page_numbers: [],
    passage_id: 'p7',
    context_key: null,
    kind: 'generated',
    quote: 'Sello de renovación',
    snippet: 'Sello de renovación',
    state: 'ok',
  },
];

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

function readBlob(blob: Blob): Promise<string> {
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.readAsText(blob);
  });
}

describe('ChatPage: responder con IA (fase 13)', () => {
  it('el modo IA aparece deshabilitado con el motivo mientras no está disponible', async () => {
    stubApi(
      routes({
        [`GET ${BASE}/chat/scope`]: {
          body: { ...OPTIONS, ai: { ...AI_LOCAL, available: false, reason: 'external_not_allowed' } },
        },
      }),
    );

    renderRoute('/projects/7/chat?c=3');

    expect(await screen.findByRole('radio', { name: 'Responder con IA' })).toBeDisabled();
    expect(screen.getByText(/este proyecto no admite modelos externos/)).toBeInTheDocument();
    expect(screen.getByText(/ninguna consulta invoca un modelo/)).toBeInTheDocument();
  });

  it('avisa del destino, encola la pregunta (202), sigue los estados del run y muestra la respuesta citada', async () => {
    vi.stubGlobal('EventSource', FakeEventSource);
    FakeEventSource.instances = [];
    let turns: unknown[] = [];
    const fetchMock = stubApi(
      routes({
        [`GET ${BASE}/conversations/3/turns`]: () => ({ body: { items: turns, total: turns.length } }),
        [`POST ${BASE}/conversations/3/turns`]: () => {
          turns = [aiTurn()];
          return { status: 202, body: aiTurn() };
        },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    await user.click(await screen.findByRole('radio', { name: 'Responder con IA' }));
    expect(
      screen.getByText(
        'Se envían hasta 12 pasajes del ámbito a doc-organize-answer, servicio local (en la propia red).',
      ),
    ).toBeInTheDocument();
    await user.type(screen.getByRole('textbox', { name: /Pregunta/ }), '¿Cuál es el plazo de preaviso?');
    await user.click(screen.getByRole('button', { name: 'Preguntar' }));

    const article = await screen.findByRole('article', { name: 'Consulta 1' });
    const [post] = callsTo(fetchMock, 'POST', `${BASE}/conversations/3/turns`);
    expect(await post?.json()).toMatchObject({
      operation: 'answer',
      text: '¿Cuál es el plazo de preaviso?',
      scope: { corpus: 'context', versions: 'current' },
    });
    expect(article).toHaveAttribute('aria-busy', 'true');
    expect(within(article).getByText('En cola')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Respuesta con IA: En cola.');

    await waitFor(() => expect(FakeEventSource.instances).toHaveLength(1));
    const source = FakeEventSource.instances[0] as FakeEventSource;
    expect(source.url).toBe(`/api/v1/runs/${RUN_ID}/events`);
    act(() => source.emit('progress', { phase: 'retrieve', processed: 0, total: null }, '1'));
    expect(await within(article).findByText('Buscando')).toBeInTheDocument();
    act(() => source.emit('progress', { phase: 'generate', processed: 0, total: null }, '2'));
    expect(await within(article).findByText('Generando')).toBeInTheDocument();
    act(() => source.emit('progress', { phase: 'validate', processed: 0, total: null }, '3'));
    expect(await within(article).findByText('Validando')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Respuesta con IA: Validando.');
    // El foco no se mueve solo a la respuesta.
    expect(article.contains(document.activeElement)).toBe(false);

    turns = [aiTurn({ state: 'partial', ai: ANSWER, result: ANSWER, sources: SOURCES })];
    act(() => source.emit('end', { status: 'succeeded' }, '4'));

    expect(await within(article).findByText('Respuesta parcial')).toBeInTheDocument();
    expect(article).not.toHaveAttribute('aria-busy');
    expect(screen.getByRole('status')).toHaveTextContent('Respuesta con IA: Parcial.');
    expect(within(article).getByText('Generado con IA')).toBeInTheDocument();
    expect(within(article).getByText('Inferencia')).toBeInTheDocument();
    expect(within(article).getByText('según una descripción automática')).toBeInTheDocument();
    expect(within(article).getByText('No consta quién firma la renovación.')).toBeInTheDocument();
    expect(within(article).getByText(/Cobertura parcial: hay documentos tan largos/)).toBeInTheDocument();
    expect(within(article).getByText('Se retiró 1 afirmación sin cita válida.')).toBeInTheDocument();
    expect(
      within(article).getByText(/Modelo: doc-organize-answer → ollama\/modelo-local/),
    ).toBeInTheDocument();
    expect(within(article).getByText(/Consumo medido: 1800 tokens enviados/)).toBeInTheDocument();

    // La cita abre el visor en la cita literal; la URL del modelo es texto, nunca un enlace.
    const citation = within(article).getByRole('link', {
      name: 'S1: abrir «Contrato de servicio» en la cita',
    });
    const url = new URL(citation.getAttribute('href') ?? '', 'http://x');
    expect(url.pathname).toBe('/projects/7/documents/view');
    expect(url.searchParams.get('path')).toBe('2024/contrato.md');
    expect(url.searchParams.get('section')).toBe('Contrato › Duración');
    expect(url.searchParams.get('quote')).toBe('preaviso de treinta días');
    expect(within(article).getByText(/https:\/\/contratos\.example\.internal\/plazos/)).toBeInTheDocument();
    expect(
      within(article)
        .getAllByRole('link')
        .some((link) => link.getAttribute('href')?.includes('contratos.example.internal')),
    ).toBe(false);
    expect(document.body.textContent).not.toMatch(/verificad/i);

    // Copiar lleva la marca «Generado con IA» (etiqueta y metadato) y las referencias.
    await user.click(within(article).getByRole('button', { name: 'Copiar' }));
    expect(await within(article).findByRole('button', { name: 'Copiado' })).toBeInTheDocument();
    const copied = await navigator.clipboard.readText();
    expect(copied).toContain('ai_generated: true');
    expect(copied).toContain('**Generado con IA**');
    expect(copied).toContain('[S1]');
    expect(copied).toContain('`https://contratos.example.internal/plazos`');
    expect(copied).not.toMatch(/verificad/i);

    // Exportar JSON: fichero con la marca y las fuentes citadas.
    const blobs: Blob[] = [];
    URL.createObjectURL = (blob: Blob) => {
      blobs.push(blob);
      return 'blob:x';
    };
    URL.revokeObjectURL = () => undefined;
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    await user.click(within(article).getByRole('button', { name: 'Exportar JSON' }));
    expect(click).toHaveBeenCalled();
    const exported = JSON.parse(await readBlob(blobs[0] as Blob)) as Record<string, unknown>;
    expect(exported).toMatchObject({
      ai_generated: true,
      label: 'Generado con IA',
      model: 'doc-organize-answer',
      destination: 'local',
      status: 'partial',
    });
    expect(exported.sources).toHaveLength(2);
    expect(JSON.stringify(exported)).not.toMatch(/verificad/i);
    click.mockRestore();
  });

  it('«Detener» cancela el run del turno en curso y, al terminar, el foco pasa a la tarjeta del turno', async () => {
    vi.stubGlobal('EventSource', FakeEventSource);
    FakeEventSource.instances = [];
    let state = 'running';
    const fetchMock = stubApi(
      routes({
        [`GET ${BASE}/conversations/3/turns`]: () => ({ body: { items: [aiTurn({ state })], total: 1 } }),
        [`POST /api/v1/runs/${RUN_ID}/cancel`]: () => {
          state = 'cancelled';
          return {
            body: runOut({ id: RUN_ID, operation: 'chat_answer', status: 'running', cancel_requested: true }),
          };
        },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    const article = await screen.findByRole('article', { name: 'Consulta 1' });
    expect(within(article).getByText('Buscando')).toBeInTheDocument();
    const stop = within(article).getByRole('button', { name: 'Detener' });
    stop.focus();
    await user.keyboard('{Enter}');

    await waitFor(() => expect(callsTo(fetchMock, 'POST', `/api/v1/runs/${RUN_ID}/cancel`)).toHaveLength(1));
    expect(await within(article).findByText(/Respuesta cancelada/)).toBeInTheDocument();
    await waitFor(() => expect(article).toHaveFocus());
  });

  it('si el turno termina solo, el foco no salta; si estaba en «Detener», queda en la tarjeta', async () => {
    vi.stubGlobal('EventSource', FakeEventSource);
    FakeEventSource.instances = [];
    let state = 'running';
    stubApi(
      routes({
        [`GET ${BASE}/conversations/3/turns`]: () => ({
          body: { items: [aiTurn({ state, ...(state === 'cancelled' ? { run_id: null } : {}) })], total: 1 },
        }),
      }),
    );

    renderRoute('/projects/7/chat?c=3');

    const article = await screen.findByRole('article', { name: 'Consulta 1' });
    within(article).getByRole('button', { name: 'Detener' }).focus();
    await waitFor(() => expect(FakeEventSource.instances).toHaveLength(1));
    state = 'cancelled';
    act(() => (FakeEventSource.instances[0] as FakeEventSource).emit('end', { status: 'cancelled' }, '9'));

    expect(await within(article).findByText(/Respuesta cancelada/)).toBeInTheDocument();
    await waitFor(() => expect(article).toHaveFocus());
  });

  it('un 409 al detener un run que ya terminó no se muestra como error', async () => {
    const fetchMock = stubApi(
      routes({
        [`GET ${BASE}/conversations/3/turns`]: { body: { items: [aiTurn({ state: 'running' })], total: 1 } },
        [`POST /api/v1/runs/${RUN_ID}/cancel`]: {
          status: 409,
          body: { title: 'La ejecución ya terminó', status: 409, code: 'run_not_active' },
        },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    const article = await screen.findByRole('article', { name: 'Consulta 1' });
    const before = callsTo(fetchMock, 'GET', `${BASE}/conversations/3/turns`).length;
    await user.click(within(article).getByRole('button', { name: 'Detener' }));

    await waitFor(() =>
      expect(callsTo(fetchMock, 'GET', `${BASE}/conversations/3/turns`).length).toBeGreaterThan(before),
    );
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('con chat_ai_stream muestra lo que lleva escrito la respuesta, marcado sin verificar', async () => {
    const fetchMock = stubApi(
      routes({
        [`GET ${BASE}/chat/scope`]: { body: { ...OPTIONS, ai: { ...AI_LOCAL, stream: true } } },
        [`GET ${BASE}/conversations/3/turns`]: { body: { items: [aiTurn({ state: 'running' })], total: 1 } },
        [`GET ${BASE}/conversations/3/turns/20/draft`]: {
          body: { state: 'running', claims: ['El corte duró dos horas', 'Lo reparó Eléctrica'] },
        },
      }),
    );

    renderRoute('/projects/7/chat?c=3');

    const article = await screen.findByRole('article', { name: 'Consulta 1' });
    const draft = await within(article).findByRole('group', { name: 'Borrador de la respuesta' });
    expect(within(draft).getByText('Sin verificar')).toBeInTheDocument();
    expect(within(draft).getByText('El corte duró dos horas')).toBeInTheDocument();
    expect(within(draft).getByText('Lo reparó Eléctrica')).toBeInTheDocument();
    expect(within(draft).queryByRole('link')).not.toBeInTheDocument();
    expect(callsTo(fetchMock, 'GET', `${BASE}/conversations/3/turns/20/draft`).length).toBeGreaterThan(0);
  });

  it('con chat_ai_stream muestra también el borrador de un resumen en marcha', async () => {
    stubApi(
      routes({
        [`GET ${BASE}/chat/scope`]: { body: { ...OPTIONS, ai: { ...AI_LOCAL, stream: true } } },
        [`GET ${BASE}/conversations/3/turns`]: {
          body: {
            items: [
              aiTurn({
                state: 'running',
                operation: 'summarize',
                request: { operation: 'summarize', scope: SCOPE, text: 'Resume', output: '2025/informe.md' },
              }),
            ],
            total: 1,
          },
        },
        [`GET ${BASE}/conversations/3/turns/20/draft`]: {
          body: { state: 'running', claims: ['El informe trata del plazo'] },
        },
      }),
    );

    renderRoute('/projects/7/chat?c=3');

    const article = await screen.findByRole('article', { name: 'Consulta 1' });
    const draft = await within(article).findByRole('group', { name: 'Borrador de la respuesta' });
    expect(within(draft).getByText('El informe trata del plazo')).toBeInTheDocument();
  });

  it('sin chat_ai_stream no pide el borrador', async () => {
    const fetchMock = stubApi(
      routes({
        [`GET ${BASE}/conversations/3/turns`]: { body: { items: [aiTurn({ state: 'running' })], total: 1 } },
      }),
    );

    renderRoute('/projects/7/chat?c=3');

    const article = await screen.findByRole('article', { name: 'Consulta 1' });
    expect(within(article).getByRole('button', { name: 'Detener' })).toBeInTheDocument();
    expect(
      within(article).queryByRole('group', { name: 'Borrador de la respuesta' }),
    ).not.toBeInTheDocument();
    expect(callsTo(fetchMock, 'GET', `${BASE}/conversations/3/turns/20/draft`)).toHaveLength(0);
  });

  it('con una respuesta en curso, el modo IA no deja enviar otra y dice por qué', async () => {
    stubApi(
      routes({
        [`GET ${BASE}/conversations/3/turns`]: { body: { items: [aiTurn({ state: 'running' })], total: 1 } },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    await screen.findByRole('article', { name: 'Consulta 1' });
    await user.click(screen.getByRole('radio', { name: 'Responder con IA' }));
    await user.type(screen.getByRole('textbox', { name: /Pregunta/ }), 'otra pregunta');
    expect(screen.getByRole('button', { name: 'Preguntar' })).toBeDisabled();
    expect(screen.getByText(/Ya hay una respuesta en curso en esta conversación/)).toBeInTheDocument();
  });

  it('tras un fallo de red reintenta con el mismo id si la pregunta no cambió', async () => {
    let fail = true;
    const fetchMock = stubApi(
      routes({
        [`POST ${BASE}/conversations/3/turns`]: () => {
          if (fail) throw new TypeError('Failed to fetch');
          return { status: 202, body: aiTurn() };
        },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    await user.click(await screen.findByRole('radio', { name: 'Responder con IA' }));
    await user.type(screen.getByRole('textbox', { name: /Pregunta/ }), 'plazo');
    await user.click(screen.getByRole('button', { name: 'Preguntar' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole('button', { name: 'Preguntar' }));

    await waitFor(() => expect(callsTo(fetchMock, 'POST', `${BASE}/conversations/3/turns`)).toHaveLength(2));
    const ids = await Promise.all(
      callsTo(fetchMock, 'POST', `${BASE}/conversations/3/turns`).map(
        async (request) => ((await request.json()) as { client_turn_id: string }).client_turn_id,
      ),
    );
    expect(ids[1]).toBe(ids[0]);
  });

  it('si la API dice que el modo IA ya no está disponible, vuelve a pedir el ámbito', async () => {
    const fetchMock = stubApi(
      routes({
        [`POST ${BASE}/conversations/3/turns`]: {
          status: 403,
          body: { title: 'No disponible', status: 403, code: 'chat_ai_disabled', reason: 'not_classified' },
        },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    await user.click(await screen.findByRole('radio', { name: 'Responder con IA' }));
    const before = callsTo(fetchMock, 'GET', `${BASE}/chat/scope`).length;
    await user.type(screen.getByRole('textbox', { name: /Pregunta/ }), 'plazo');
    await user.click(screen.getByRole('button', { name: 'Preguntar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/clasificar el destino/);
    await waitFor(() =>
      expect(callsTo(fetchMock, 'GET', `${BASE}/chat/scope`).length).toBeGreaterThan(before),
    );
  });

  it('muestra los estados finales y reintenta con un id nuevo', async () => {
    let finish: () => void = () => undefined;
    const release = new Promise<void>((resolve) => {
      finish = resolve;
    });
    const fetchMock = stubApi(
      routes({
        [`GET ${BASE}/conversations/3/turns`]: {
          body: {
            items: [
              aiTurn({ id: 21, seq: 1, state: 'cancelled', run_id: null }),
              aiTurn({ id: 22, seq: 2, state: 'interrupted', run_id: null }),
              aiTurn({
                id: 23,
                seq: 3,
                state: 'error',
                run_id: null,
                ai: { ...ANSWER, claims: [], status: null, error_code: 'chat_model_incompatible' },
              }),
            ],
            total: 3,
          },
        },
        [`POST ${BASE}/conversations/3/turns`]: async () => {
          await release;
          return { status: 202, body: aiTurn({ id: 24, seq: 4 }) };
        },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    const cancelled = await screen.findByRole('article', { name: 'Consulta 1' });
    expect(within(cancelled).getByText(/Respuesta cancelada/)).toBeInTheDocument();
    expect(
      within(screen.getByRole('article', { name: 'Consulta 2' })).getByText(/no es una respuesta final/),
    ).toBeInTheDocument();
    const failed = screen.getByRole('article', { name: 'Consulta 3' });
    expect(within(failed).getByText(/no admite un contexto tan grande/)).toBeInTheDocument();

    await user.click(within(failed).getByRole('button', { name: 'Reintentar' }));
    await waitFor(() => expect(callsTo(fetchMock, 'POST', `${BASE}/conversations/3/turns`)).toHaveLength(1));
    // Solo el turno que se reintenta muestra que está trabajando.
    expect(within(failed).getByRole('button', { name: 'Reintentar' })).toHaveAttribute('data-loading');
    expect(within(cancelled).getByRole('button', { name: 'Reintentar' })).not.toHaveAttribute('data-loading');
    finish();
    const [post] = callsTo(fetchMock, 'POST', `${BASE}/conversations/3/turns`);
    const body = (await post?.json()) as Record<string, unknown>;
    expect(body).toMatchObject({ operation: 'answer', text: '¿Cuál es el plazo de preaviso?' });
    expect(body.client_turn_id).not.toBe('abcdefgh');
  });

  it.each([
    [409, 'chat_turn_active', undefined, /Ya hay una respuesta en curso en esta conversación/],
    [429, 'chat_ai_busy', undefined, /Tienes demasiadas respuestas con IA en curso/],
    [403, 'chat_ai_disabled', 'local_only_folder', /carpeta «sin IA externa»/],
    [409, 'chat_turn_conflict', undefined, /coincide con otra ya enviada en el otro modo/],
  ])('explica el error %i %s al enviar', async (status, code, reason, message) => {
    stubApi(
      routes({
        [`POST ${BASE}/conversations/3/turns`]: {
          status,
          body: { title: 'No se puede', status, code, ...(reason ? { reason } : {}) },
        },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    await user.click(await screen.findByRole('radio', { name: 'Responder con IA' }));
    await user.type(screen.getByRole('textbox', { name: /Pregunta/ }), 'plazo');
    await user.click(screen.getByRole('button', { name: 'Preguntar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(message);
  });

  it('resume un documento elegido por búsqueda y compara dos versiones con atribución A/B', async () => {
    const fetchMock = stubApi(
      routes({
        [`GET ${BASE}/documents`]: {
          body: {
            items: [
              { folder: '2024', path: 'contrato.pdf', output_path: '2024/contrato.md' },
              { folder: '2024', path: 'contrato_v2.pdf', output_path: '2024/contrato_v2.md' },
            ],
            total: 2,
          },
        },
        [`GET ${BASE}/conversations/3/turns`]: {
          body: {
            items: [
              aiTurn({
                operation: 'compare',
                request: {
                  operation: 'compare',
                  scope: SCOPE,
                  text: '',
                  outputs: ['2024/a.md', '2024/b.md'],
                },
                state: 'completed',
                ai: {
                  ...ANSWER,
                  status: 'complete',
                  warnings: ['coverage:passages_not_sent', 'summary_budget', 'context_budget'],
                  budget_dropped: 2,
                  passages: { sent: 3, total: 5 },
                  validation: { removed: 1, downgraded: 0, retried: false },
                  other_version_removed: 1,
                  claims: [
                    {
                      text: 'El plazo pasa de 30 a 60 días.',
                      kind: 'documented',
                      generated: false,
                      version: 'AB',
                      citations: [
                        { source_id: 'A1', quote: 'treinta días' },
                        { source_id: 'B1', quote: 'sesenta días' },
                      ],
                    },
                  ],
                  diff: { added: ['Anexo II'], removed: [], changed: ['Duración'], unchanged: 4 },
                },
                sources: [
                  { ...SOURCES[0], source_id: 'A1', output: '2024/a.md' },
                  { ...SOURCES[0], ordinal: 2, source_id: 'B1', output: '2024/b.md', quote: 'sesenta días' },
                ],
              }),
            ],
            total: 1,
          },
        },
        [`POST ${BASE}/conversations/3/turns`]: { status: 202, body: aiTurn({ id: 30, seq: 2 }) },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    const compare = await screen.findByRole('article', { name: 'Consulta 1' });
    expect(within(compare).getByText('a.md ↔ b.md')).toBeInTheDocument();
    expect(within(compare).getByText('Ambas versiones')).toBeInTheDocument();
    expect(
      within(compare).getByText(/1 secciones añadidas, 0 eliminadas, 1 cambiadas y 4 sin cambios/),
    ).toBeInTheDocument();
    expect(
      within(compare).getByText(/1 afirmación se retiró por apoyarse solo en la otra versión/),
    ).toBeInTheDocument();
    expect(within(compare).getByText('Pasajes enviados: 3 de 5.')).toBeInTheDocument();
    expect(
      within(compare).getByText('Cobertura parcial: no se enviaron todos los pasajes del documento.'),
    ).toBeInTheDocument();
    expect(
      within(compare).getByText('El presupuesto de llamadas no alcanzó para todo el documento.'),
    ).toBeInTheDocument();
    expect(
      within(compare).getByText('2 pasajes relevantes no cupieron en el contexto del modelo.'),
    ).toBeInTheDocument();
    const b1 = within(compare).getByRole('link', { name: 'B1: abrir «Contrato de servicio» en la cita' });
    expect(new URL(b1.getAttribute('href') ?? '', 'http://x').searchParams.get('path')).toBe('2024/b.md');

    await user.click(screen.getByRole('radio', { name: 'Responder con IA' }));
    await user.click(screen.getByRole('radio', { name: 'Resumir un documento' }));
    expect(
      screen.getByText(/Se envían las secciones del documento a doc-organize-answer/),
    ).toBeInTheDocument();
    const submit = screen.getByRole('button', { name: 'Resumir un documento' });
    expect(submit).toBeDisabled();
    await user.click(screen.getByRole('combobox', { name: /^Documento/ }));
    await user.click(await screen.findByRole('option', { name: '2024/contrato.pdf', hidden: true }));
    await user.click(submit);

    await waitFor(() => expect(callsTo(fetchMock, 'POST', `${BASE}/conversations/3/turns`)).toHaveLength(1));
    const [post] = callsTo(fetchMock, 'POST', `${BASE}/conversations/3/turns`);
    expect(await post?.json()).toMatchObject({
      operation: 'summarize',
      output: '2024/contrato.md',
      text: null,
    });
  });

  it('un 422 al comparar dice que hacen falta dos documentos distintos', async () => {
    stubApi(
      routes({
        [`GET ${BASE}/documents`]: {
          body: {
            items: [
              { folder: '2024', path: 'contrato.pdf', output_path: '2024/contrato.md' },
              { folder: '2024', path: 'contrato_v2.pdf', output_path: '2024/contrato_v2.md' },
            ],
            total: 2,
          },
        },
        [`POST ${BASE}/conversations/3/turns`]: {
          status: 422,
          body: { title: 'Datos de entrada no válidos', status: 422 },
        },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7/chat?c=3');

    await user.click(await screen.findByRole('radio', { name: 'Responder con IA' }));
    await user.click(screen.getByRole('radio', { name: 'Comparar dos versiones' }));
    for (const [name, option] of [
      [/^Versión A/, '2024/contrato.pdf'],
      [/^Versión B/, '2024/contrato_v2.pdf'],
    ] as const) {
      const box = screen.getByRole('combobox', { name });
      await user.click(box);
      const listbox = await waitFor(() => {
        const element = document.getElementById(box.getAttribute('aria-controls') ?? '');
        expect(element).not.toBeNull();
        return element as HTMLElement;
      });
      await user.click(await within(listbox).findByRole('option', { name: option, hidden: true }));
    }
    await user.click(screen.getByRole('button', { name: 'Comparar dos versiones' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Elige dos documentos distintos.');
  });
});
