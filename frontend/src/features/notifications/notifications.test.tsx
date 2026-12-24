import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { callsTo, session, stubApi, USER } from '../../test/api';
import { PROJECT } from '../../test/fixtures';
import { renderRoute } from '../../test/render';

const RUN_ID = '11111111-1111-4111-8111-111111111111';
const FINISHED = {
  id: 5,
  kind: 'run_finished',
  project_id: 7,
  run_id: RUN_ID,
  operation: 'scan',
  status: 'failed',
  error_code: 'scan_failed',
  scheduled: false,
  created_at: '2026-12-11T03:00:00Z',
  read_at: null,
};
const SCHEDULE_FAILED = {
  ...FINISHED,
  id: 6,
  kind: 'schedule_failed',
  run_id: null,
  status: null,
  error_code: 'project_forbidden',
  scheduled: true,
};

function base(extra: Parameters<typeof stubApi>[0] = {}) {
  return {
    ...session(USER),
    'GET /api/v1/projects/7': { body: PROJECT },
    'GET /api/v1/runs': { body: { items: [], total: 0 } },
    'GET /api/v1/projects/7/members': { body: { items: [] } },
    'GET /api/v1/locations': { body: { items: [], total: 0 } },
    ...extra,
  };
}

describe('Notificaciones (campana de la cabecera)', () => {
  it('muestra las sin leer, las traduce y las marca leídas', async () => {
    const user = userEvent.setup();
    const fetchMock = stubApi(
      base({
        'GET /api/v1/notifications/unread-count': { body: { unread: 2 } },
        'GET /api/v1/notifications': { body: { items: [FINISHED, SCHEDULE_FAILED], total: 2 } },
        'POST /api/v1/notifications/read-all': { status: 204 },
      }),
    );

    renderRoute('/projects/7');
    await user.click(await screen.findByRole('button', { name: 'Notificaciones: 2 sin leer' }));
    const panel = await screen.findByRole('region', { name: 'Notificaciones' });

    expect(within(panel).getByText('Escaneo falló.', { exact: false })).toBeInTheDocument();
    expect(
      within(panel).getByText(
        /No se pudo lanzar el escaneo programado: quien lo programó ya no puede editar/,
      ),
    ).toBeInTheDocument();
    expect(within(panel).getByRole('link', { name: 'Ver la ejecución' })).toHaveAttribute(
      'href',
      `/runs/${RUN_ID}`,
    );
    expect(within(panel).getByRole('link', { name: 'Ver el proyecto' })).toHaveAttribute(
      'href',
      '/projects/7',
    );

    await user.click(within(panel).getByRole('button', { name: 'Marcar todas leídas' }));
    await waitFor(() => expect(callsTo(fetchMock, 'POST', '/api/v1/notifications/read-all')).toHaveLength(1));
  });
});

describe('Aviso de la copia de seguridad periódica (3.21.0)', () => {
  it.each([
    ['backup_no_space', /no hay espacio libre suficiente/],
    ['otro_motivo', /error al copiar/],
  ])('explica el motivo %s y lleva a los ajustes', async (code, reason) => {
    const user = userEvent.setup();
    const failed = {
      ...FINISHED,
      operation: 'backup',
      project_id: null,
      run_id: null,
      error_code: code,
    };
    stubApi(
      base({
        'GET /api/v1/notifications/unread-count': { body: { unread: 1 } },
        'GET /api/v1/notifications': { body: { items: [failed], total: 1 } },
      }),
    );

    renderRoute('/projects/7');
    await user.click(await screen.findByRole('button', { name: 'Notificaciones: 1 sin leer' }));
    const panel = await screen.findByRole('region', { name: 'Notificaciones' });

    expect(within(panel).getByText(/No se hizo la copia de seguridad periódica/)).toHaveTextContent(reason);
    expect(within(panel).getByRole('link', { name: 'Ver los ajustes' })).toHaveAttribute(
      'href',
      '/admin/settings',
    );
  });
});

describe('Escaneo programado del proyecto', () => {
  it('un editor programa un escaneo semanal', async () => {
    const user = userEvent.setup();
    const saved = {
      frequency: 'weekly',
      weekday: 0,
      hour: 2,
      timezone: 'Europe/Madrid',
      enabled: true,
      scan: { folders: [], use_ocr: true },
      owner_id: 2,
      next_run_at: '2026-12-14T01:00:00Z',
      last_fired_at: null,
      last_run_id: null,
      last_status: null,
      last_error_code: null,
    };
    const fetchMock = stubApi(
      base({
        'GET /api/v1/notifications/unread-count': { body: { unread: 0 } },
        'GET /api/v1/projects/7/scan-schedule': { body: null },
        'PUT /api/v1/projects/7/scan-schedule': { body: saved },
      }),
    );

    renderRoute('/projects/7');
    const card = await screen.findByRole('region', { name: 'Escaneo programado' });
    expect(await within(card).findByText('Sin programación.')).toBeInTheDocument();
    await user.click(within(card).getByRole('button', { name: 'Programar' }));
    const box = within(card).getByRole('combobox', { name: /^Frecuencia/ });
    await user.click(box);
    const listbox = await waitFor(() => {
      const element = document.getElementById(box.getAttribute('aria-controls') ?? '');
      expect(element).not.toBeNull();
      return element as HTMLElement;
    });
    await user.click(within(listbox).getByRole('option', { name: 'Semanal', hidden: true }));
    await user.click(within(card).getByRole('button', { name: 'Guardar' }));

    expect(await within(card).findByText(/Cada lunes a las 2:00 \(Europe\/Madrid\)/)).toBeInTheDocument();
    const [request] = callsTo(fetchMock, 'PUT', '/api/v1/projects/7/scan-schedule');
    expect(await request?.json()).toEqual({ frequency: 'weekly', weekday: 0, hour: 2, enabled: true });
  });

  it('un lector ve la programación pero no la cambia', async () => {
    stubApi(
      base({
        'GET /api/v1/projects/7': { body: { ...PROJECT, role: 'viewer' } },
        'GET /api/v1/projects/7/scan-schedule': { body: null },
      }),
    );

    renderRoute('/projects/7');
    const card = await screen.findByRole('region', { name: 'Escaneo programado' });

    expect(await within(card).findByText('Sin programación.')).toBeInTheDocument();
    expect(within(card).queryByRole('button', { name: 'Programar' })).not.toBeInTheDocument();
  });
});
