import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { session, stubApi, USER } from '../test/api';
import { renderRoute } from '../test/render';

// Fichero propio: tiene que empezar en la portada sin que ninguna ruta lazy haya descargado aún `features.json`.
describe('Textos de la cabecera en la portada', () => {
  it('la campana traduce sus avisos aunque la portada no cargue las pantallas', async () => {
    const user = userEvent.setup();
    stubApi({
      ...session(USER),
      'GET /api/v1/runs': { body: { items: [], total: 0 } },
      'GET /api/v1/notifications/unread-count': { body: { unread: 1 } },
      'GET /api/v1/notifications': {
        body: {
          items: [
            {
              id: 1,
              kind: 'run_finished',
              project_id: 7,
              run_id: '11111111-1111-4111-8111-111111111111',
              operation: 'scan',
              status: 'succeeded',
              error_code: null,
              scheduled: false,
              created_at: '2026-12-20T03:00:00Z',
              read_at: null,
            },
          ],
          total: 1,
        },
      },
    });

    renderRoute('/');
    await user.click(await screen.findByRole('button', { name: 'Notificaciones: 1 sin leer' }));
    const panel = await screen.findByRole('region', { name: 'Notificaciones' });

    expect(await within(panel).findByText('Escaneo terminó bien.')).toBeInTheDocument();
    expect(within(panel).getByRole('link', { name: 'Ver la ejecución' })).toBeInTheDocument();
    expect(within(panel).queryByText(/notifications\./)).not.toBeInTheDocument();
  });
});
