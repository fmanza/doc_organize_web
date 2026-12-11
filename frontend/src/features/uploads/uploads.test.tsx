import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { callsTo, session, stubApi, USER } from '../../test/api';
import { PROJECT, runOut } from '../../test/fixtures';
import { renderRoute } from '../../test/render';

const OPTIONS = {
  enabled: true,
  reason: null,
  folders: ['2024'],
  max_file_bytes: 100 * 1024 * 1024,
  max_files: 50,
  scan_after: true,
  remaining_bytes: null,
};

function routes(options: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  return {
    ...session(USER),
    'GET /api/v1/projects/7': { body: PROJECT },
    'GET /api/v1/runs': { body: { items: [], total: 0 } },
    'GET /api/v1/projects/7/members': { body: { items: [] } },
    'GET /api/v1/locations': { body: { items: [], total: 0 } },
    'GET /api/v1/projects/7/uploads/options': { body: options },
    'GET /api/v1/projects/7/uploads': { body: { items: [], total: 0 } },
    ...extra,
  };
}

describe('ProjectUploadsCard', () => {
  it('no aparece con las subidas desactivadas', async () => {
    stubApi(routes({ ...OPTIONS, enabled: false, reason: 'uploads_disabled' }));

    renderRoute('/projects/7');

    expect(await screen.findByRole('heading', { name: 'Proyecto A' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Subir documentos' })).not.toBeInTheDocument();
  });

  it('explica por qué no se puede subir', async () => {
    stubApi(routes({ ...OPTIONS, enabled: false, reason: 'location_not_allowed' }));

    renderRoute('/projects/7');

    expect(await screen.findByText(/no admite subidas/)).toBeInTheDocument();
  });

  it('sube a cuarentena, pide la revisión y respeta «escanear después»', async () => {
    const fetchMock = stubApi(
      routes(OPTIONS, {
        'PUT /api/v1/projects/7/uploads/files': { status: 201, body: {} },
        'POST /api/v1/projects/7/uploads/{batch}/check': { status: 202, body: runOut() },
      }),
    );
    const user = userEvent.setup();

    renderRoute('/projects/7');
    await user.click(await screen.findByRole('checkbox', { name: 'Escanear después de publicar' }));
    const input = document.querySelector('#uploads input[type="file"]') as HTMLInputElement;
    await user.upload(input, new File(['%PDF-1.7'], 'informe.pdf', { type: 'application/pdf' }));

    expect(await screen.findByText('«informe.pdf»: en cuarentena.')).toBeInTheDocument();
    const [put] = callsTo(fetchMock, 'PUT', '/api/v1/projects/7/uploads/files');
    const query = new URL(put?.url ?? '').searchParams;
    expect(query.get('name')).toBe('informe.pdf');
    expect(query.get('folder')).toBe('2024');
    expect(query.get('scan_after')).toBe('false');
    expect(put?.headers.get('content-type')).toBe('application/octet-stream');
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.filter(([request]) => (request as Request).url.endsWith('/check')),
      ).toHaveLength(1),
    );
  });
});
