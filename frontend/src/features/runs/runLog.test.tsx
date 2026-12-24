import { act, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { session, stubApi, USER } from '../../test/api';
import { runOut } from '../../test/fixtures';
import { renderRoute, renderWithProviders } from '../../test/render';
import { appendLog, type LiveRun, LOG_KEPT, useRunEvents } from './useRuns';

const RUN_ID = '11111111-1111-4111-8111-111111111111';
const TS = '2026-11-05T08:00:00Z';

/** `EventSource` simulado: los tests emiten los avisos del SSE a mano. */
class FakeEventSource {
  static instances: FakeEventSource[] = [];
  private readonly listeners = new Map<string, (event: MessageEvent<string>) => void>();

  constructor(readonly url: string) {
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: (event: MessageEvent<string>) => void) {
    this.listeners.set(type, listener);
  }

  log(id: number, message = `aviso ${id}`) {
    const data = JSON.stringify({ ts: TS, level: 'info', message });
    this.listeners.get('log')?.(new MessageEvent('log', { data, lastEventId: String(id) }));
  }

  close() {}
}

async function source(index = 0): Promise<FakeEventSource> {
  await waitFor(() => expect(FakeEventSource.instances.length).toBeGreaterThan(index));
  return FakeEventSource.instances[index] as FakeEventSource;
}

beforeEach(() => {
  FakeEventSource.instances = [];
  vi.stubGlobal('EventSource', FakeEventSource);
});

const EMPTY: LiveRun = { runId: RUN_ID, progress: null, log: [], logTrimmed: false };
const entry = (id: number) => ({ id, ts: TS, level: 'info', message: `aviso ${id}` });

describe('appendLog', () => {
  it('de 20 000 avisos guarda los últimos 1000, y una reconexión que los reenvía no cambia nada', () => {
    let live = EMPTY;
    for (let id = 1; id <= 20_000; id += 1) {
      live = appendLog(live, [entry(id)]);
    }
    expect(live.log).toHaveLength(LOG_KEPT);
    expect(live.log[0]?.id).toBe(19_001);
    expect(live.log.at(-1)?.id).toBe(20_000);
    expect(live.logTrimmed).toBe(true);

    const before = live;
    for (let id = 1; id <= 20_000; id += 1) {
      live = appendLog(live, [entry(id)]);
    }
    expect(live).toBe(before);
  });

  it('de un lote que mezcla avisos vistos y nuevos solo añade los nuevos', () => {
    const live = appendLog(EMPTY, [entry(1), entry(2)]);
    expect(appendLog(live, [entry(1), entry(2), entry(3)]).log.map(({ id }) => id)).toEqual([1, 2, 3]);
  });

  it('compara los identificadores como números', () => {
    const live = appendLog(EMPTY, [entry(9), entry(10)]);
    expect(live.log.map(({ id }) => id)).toEqual([9, 10]);
  });

  it('con 1000 justos no se ha descartado nada', () => {
    let live = EMPTY;
    for (let id = 1; id <= LOG_KEPT; id += 1) {
      live = appendLog(live, [entry(id)]);
    }
    expect(live.logTrimmed).toBe(false);
    expect(live.log).toHaveLength(LOG_KEPT);
  });
});

function Live({ runId }: { runId: string }) {
  const { log } = useRunEvents(runId, true, true);
  return <output>{log.map(({ message }) => message).join(',')}</output>;
}

describe('useRunEvents', () => {
  it('al pasar a otro run no arrastra sus avisos ni descarta los nuevos por tener un número menor', async () => {
    function Switcher() {
      const [runId, setRunId] = useState('a');
      return (
        <>
          <button onClick={() => setRunId('b')}>otro</button>
          <Live runId={runId} />
        </>
      );
    }
    renderWithProviders(<Switcher />);
    const first = await source();
    act(() => first.log(50, 'del primero'));
    expect(await screen.findByText('del primero')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'otro' }));
    const second = await source(1);
    act(() => second.log(3, 'del segundo'));
    expect(await screen.findByText('del segundo')).toBeInTheDocument();
  });
});

describe('RunDetailPage: avisos recortados', () => {
  function stubRun(overrides: Record<string, unknown>) {
    stubApi({ ...session(USER), [`GET /api/v1/runs/${RUN_ID}`]: { body: runOut(overrides) } });
  }

  it('dice que solo se guardan los últimos y enlaza el registro cuando existe', async () => {
    stubRun({
      status: 'succeeded',
      artifacts: [
        {
          id: 4,
          name: 'run.log',
          kind: 'log',
          content_type: 'text/plain',
          size_bytes: 10,
          created_at: TS,
        },
      ],
    });
    renderRoute(`/runs/${RUN_ID}`);
    const events = await source();
    act(() => {
      for (let id = 1; id <= LOG_KEPT; id += 1) {
        events.log(id);
      }
    });
    expect(await screen.findByText(/aviso 1000$/)).toBeInTheDocument();
    expect(screen.queryByText(/Se guardan solo/)).not.toBeInTheDocument();

    act(() => events.log(LOG_KEPT + 1));
    expect(await screen.findByText(/Se guardan solo los últimos 1000 avisos/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Descargar el registro (run.log)' })).toHaveAttribute(
      'href',
      `/api/v1/runs/${RUN_ID}/artifacts/4`,
    );
    expect(screen.getByRole('button', { name: 'Ver los 800 avisos anteriores' })).toBeInTheDocument();
  });

  it('en marcha todavía no hay registro que enlazar', async () => {
    stubRun({ status: 'running' });
    renderRoute(`/runs/${RUN_ID}`);
    const events = await source();
    act(() => {
      for (let id = 1; id <= LOG_KEPT + 1; id += 1) {
        events.log(id);
      }
    });
    expect(await screen.findByText(/Se guardan solo/)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Descargar el registro/ })).not.toBeInTheDocument();
  });
});
