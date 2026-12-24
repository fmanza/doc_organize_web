import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { callsTo, session, stubApi, USER } from '../../test/api';
import { PROJECT, runOut } from '../../test/fixtures';
import { renderRoute } from '../../test/render';
import { joinRelative, renderMarkdown, renderViewer } from './renderMarkdown';
import { snippetParts } from './useDocuments';

const PROJECT_ROUTES = { 'GET /api/v1/projects/7': { body: PROJECT } };

/** `fetch` de la API más `/outputs`, que devuelve texto (no JSON) como el visor real. */
function stubWithOutput(routes: Parameters<typeof stubApi>[0], text: string) {
  const base = stubApi(routes);
  const fetchMock = vi.fn(async (request: Request) =>
    new URL(request.url).pathname.endsWith('/outputs')
      ? new Response(text, { headers: { 'Content-Type': 'text/markdown; charset=utf-8' } })
      : base(request),
  );
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('renderMarkdown', () => {
  it('quita todo lo ejecutable y las peticiones a otros sitios', () => {
    const html = renderMarkdown(
      [
        '# Título',
        '<script>alert(1)</script>',
        '<img src="x" onerror="alert(1)">',
        '[malo](javascript:alert(1)) [web](https://example.org) [local](otro.md)',
        '![externa](https://tracker.example.org/p.png) ![dato](data:image/png;base64,AAAA)',
        '![página](img/factura/p1.png)',
        '<iframe src="https://example.org"></iframe><form><input></form><p style="color:red">texto</p>',
      ].join('\n\n'),
      (relative) => `/visor?path=${relative}`,
    );
    const doc = new DOMParser().parseFromString(`<div>${html}</div>`, 'text/html');

    expect(doc.querySelector('script, iframe, form, input, [style], [onerror]')).toBeNull();
    expect(html).not.toContain('javascript:');
    expect(doc.querySelector('a[href="https://example.org"]')?.getAttribute('rel')).toBe(
      'noopener noreferrer',
    );
    expect(doc.querySelectorAll('a[href]')).toHaveLength(1);
    expect(Array.from(doc.querySelectorAll('img')).map((img) => img.getAttribute('src'))).toEqual([
      '/visor?path=x',
      '/visor?path=img/factura/p1.png',
    ]);
    expect(doc.body.textContent).toContain('externa');
  });

  it('no repite ids de título y compara por punto de código', () => {
    const view = renderViewer('# Título\n\n# Título\n\n# Título 2\n\nhola 😀 adiós', () => null, {
      section: 'A › Título 2',
      quote: '😁 adiós',
    });
    const doc = new DOMParser().parseFromString(`<div>${view.html}</div>`, 'text/html');
    const ids = Array.from(doc.querySelectorAll('h1')).map((h) => h.id);
    expect(new Set(ids).size).toBe(3);
    expect(view.target).toBe(ids[2]);
    expect(view.quote).toBe('missing');
  });

  it('resuelve rutas relativas sin salir de Conversión/', () => {
    expect(joinRelative('2024/facturas/enero.md', 'img/enero/p1.png')).toBe('2024/facturas/img/enero/p1.png');
    expect(joinRelative('2024/a.md', './img/../img/a/p.png')).toBe('2024/img/a/p.png');
    expect(joinRelative('2024/a.md', '../../fuera.png')).toBeNull();
  });

  it('separa las coincidencias de la búsqueda sin interpretar HTML', () => {
    expect(snippetParts('…la \u0002luz\u0003 de <b>enero</b>')).toEqual([
      { text: '…la ', match: false },
      { text: 'luz', match: true },
      { text: ' de <b>enero</b>', match: false },
    ]);
  });
});

describe('DocumentsPage', () => {
  it('muestra el total y lanza una exportación como ejecución', async () => {
    const fetchMock = stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/documents': {
        body: {
          items: [
            {
              folder: '2024',
              path: 'factura.pdf',
              status: 'new',
              conversion_status: 'success',
              error_message: null,
              error_retry_count: 0,
              updated_at: '2026-11-01T08:00:00Z',
              output_path: '2024/factura.md',
            },
          ],
          total: 1,
        },
      },
      'POST /api/v1/projects/7/runs': {
        status: 202,
        body: runOut({ operation: 'export_xlsx', params: { operation: 'export_xlsx', kind: 'errors' } }),
      },
      'GET /api/v1/runs/11111111-1111-4111-8111-111111111111': {
        body: runOut({ operation: 'export_xlsx' }),
      },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/documents');

    expect(await screen.findByText('1 documento.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Excel de errores' }));
    await waitFor(() => expect(callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs')).toHaveLength(1));
    const body: unknown = await callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs')[0]?.json();
    expect(body).toEqual({ operation: 'export_xlsx', kind: 'errors' });
  });

  it('lanza el Excel del contexto (2.0)', async () => {
    const fetchMock = stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/documents': { body: { items: [], total: 0 } },
      'POST /api/v1/projects/7/runs': { status: 202, body: runOut({ operation: 'export_xlsx' }) },
      'GET /api/v1/runs/11111111-1111-4111-8111-111111111111': { body: runOut({ operation: 'export_xlsx' }) },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/documents');
    await user.click(await screen.findByRole('button', { name: 'Excel del contexto' }));

    await waitFor(() => expect(callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs')).toHaveLength(1));
    const body: unknown = await callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs')[0]?.json();
    expect(body).toEqual({ operation: 'export_xlsx', kind: 'context_documents' });
  });

  it('filtra por tipo con sus recuentos y ordena por propietario si es owner (web 1.6.0, G43)', async () => {
    const fetchMock = stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/documents': { body: { items: [], total: 0 } },
      'GET /api/v1/projects/7/documents/mime-types': {
        body: {
          items: [
            { mime_type: 'application/pdf', count: 1200 },
            { mime_type: 'text/plain', count: 3 },
          ],
        },
      },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/documents?sort=owner_name&order=desc');
    await waitFor(() =>
      expect(callsTo(fetchMock, 'GET', '/api/v1/projects/7/documents/mime-types')).toHaveLength(1),
    );
    await user.type(screen.getByRole('combobox', { name: 'Tipo de fichero' }), 'pdf');
    // Mantine deja el desplegable fuera del árbol accesible en jsdom: se elige por el texto de la opción.
    await user.click(await screen.findByText('application/pdf (1200)'));

    await waitFor(() => {
      const last = callsTo(fetchMock, 'GET', '/api/v1/projects/7/documents').at(-1);
      const params = new URL(last?.url ?? 'http://x').searchParams;
      expect(params.getAll('mime_type')).toEqual(['application/pdf']);
      // PROJECT es del usuario como owner: puede ordenar por propietario.
      expect(params.get('sort')).toBe('owner_name');
    });
  });

  it('quien no es owner no ordena por propietario (web 1.6.0)', async () => {
    const fetchMock = stubApi({
      ...session(USER),
      'GET /api/v1/projects/7': { body: { ...PROJECT, role: 'viewer' } },
      'GET /api/v1/projects/7/documents': { body: { items: [], total: 0 } },
      'GET /api/v1/projects/7/documents/mime-types': { body: { items: [] } },
    });

    renderRoute('/projects/7/documents?sort=owner_name');

    expect(
      await screen.findByText('Aún no hay documentos: escanea el proyecto para verlos aquí.'),
    ).toBeInTheDocument();
    for (const request of callsTo(fetchMock, 'GET', '/api/v1/projects/7/documents')) {
      expect(new URL(request.url).searchParams.get('sort')).toBeNull();
    }
  });

  it('muestra los metadatos del fichero que haya (web 1.5.0)', async () => {
    const base = {
      folder: '2024',
      status: 'new',
      conversion_status: 'success',
      error_message: null,
      error_retry_count: 0,
      updated_at: '2026-11-01T08:00:00Z',
      output_path: null,
    };
    stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/documents': {
        body: {
          items: [
            {
              ...base,
              path: 'factura.pdf',
              mime_type: 'application/pdf',
              created_at: null,
              file_permissions: 'rw-r--r--',
              owner_name: 'ana',
            },
            {
              ...base,
              path: 'sin_datos.bin',
              mime_type: null,
              created_at: null,
              file_permissions: null,
              owner_name: null,
            },
          ],
          total: 2,
        },
      },
    });

    renderRoute('/projects/7/documents');

    expect(
      await screen.findByText('application/pdf · permisos rw-r--r-- · propietario ana'),
    ).toBeInTheDocument();
    expect(screen.queryByText(/creado/)).not.toBeInTheDocument();
  });

  it('busca por nombre en el servidor', async () => {
    const fetchMock = stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/documents': { body: { items: [], total: 0 } },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/documents');

    expect(await screen.findByText(/Aún no hay documentos/)).toBeInTheDocument();
    await user.type(screen.getByRole('textbox', { name: 'Buscar por nombre o subcarpeta' }), 'enero');
    await waitFor(() =>
      expect(
        callsTo(fetchMock, 'GET', '/api/v1/projects/7/documents').some(
          (request) => new URL(request.url).searchParams.get('search') === 'enero',
        ),
      ).toBe(true),
    );
    expect(await screen.findByText('Ningún documento coincide con la búsqueda.')).toBeInTheDocument();
    await user.click(screen.getByRole('combobox', { name: 'Estado' }));
    await user.click(await screen.findByRole('option', { name: 'Error', hidden: true }));
    await waitFor(() =>
      expect(
        callsTo(fetchMock, 'GET', '/api/v1/projects/7/documents').some(
          (request) => new URL(request.url).searchParams.get('conversion_status') === 'error',
        ),
      ).toBe(true),
    );
  });
});

describe('DocumentViewerPage', () => {
  it('pinta el Markdown saneado con sus imágenes desde el visor', async () => {
    stubWithOutput(
      { ...session(USER), ...PROJECT_ROUTES },
      '# Factura de enero\n\n<script>window.hacked = true</script>\n\n![página](img/factura/p1.png)',
    );

    renderRoute(`/projects/7/documents/view?path=${encodeURIComponent('2024/factura.md')}`);

    expect(await screen.findByRole('heading', { name: 'Factura de enero' })).toBeInTheDocument();
    expect(document.querySelector('script:not([src])')).toBeNull();
    expect(screen.getByRole('img', { name: 'página' })).toHaveAttribute(
      'src',
      `/api/v1/projects/7/outputs/image?md=${encodeURIComponent('2024/factura.md')}&ref=${encodeURIComponent('img/factura/p1.png')}`,
    );
  });

  it('abre la fuente en su sección, resalta la cita y marca las descripciones automáticas', async () => {
    stubWithOutput(
      {
        ...session(USER),
        ...PROJECT_ROUTES,
        'GET /api/v1/projects/7/outputs/annotations': {
          body: { image_descriptions: ['Foto de un contador de luz.'], sections: ['Importes'] },
        },
      },
      '# Factura\n\nTexto inicial.\n\n## Importes\n\nEl **importe** de la LUZ   asciende a 40 €.\n\nFoto de un contador de luz.',
    );
    const scrolled: string[] = [];
    Element.prototype.scrollIntoView = function (this: Element) {
      scrolled.push(this.id);
    };

    renderRoute(
      `/projects/7/documents/view?path=${encodeURIComponent('2024/factura.md')}` +
        `&section=${encodeURIComponent('Factura › Importes')}&quote=${encodeURIComponent('importe de la luz asciende')}`,
    );

    expect(await screen.findByText('La cita de la fuente está resaltada.')).toBeInTheDocument();
    const marks = Array.from(document.querySelectorAll('mark'));
    expect(marks.map((mark) => mark.textContent).join('')).toBe('importe de la LUZ   asciende');
    expect(marks[0]).toHaveAttribute('id', 'dow-quote');
    expect(screen.getByRole('heading', { name: 'Importes' })).toHaveAttribute('id', 'sec-importes');
    await waitFor(() => expect(scrolled).toContain('dow-quote'));
    expect(await screen.findByText(/Descripción automática de imagen/)).toBeInTheDocument();
    expect(document.querySelector('[data-generated="image-description"]')?.textContent).toContain(
      'Foto de un contador de luz.',
    );
  });

  it('dice en el visor qué páginas faltan, sin llamar error a una página sin texto (3.19.0)', async () => {
    stubWithOutput(
      {
        ...session(USER),
        ...PROJECT_ROUTES,
        'GET /api/v1/projects/7/outputs/annotations': {
          body: { image_descriptions: [], sections: [], pages: { total: 9, without_text: 1, unknown: 2 } },
        },
      },
      '# Acta',
    );

    renderRoute(`/projects/7/documents/view?path=${encodeURIComponent('2024/acta.pdf.md')}`);

    expect(await screen.findByRole('alert')).toHaveTextContent('2 páginas de 9 no se llegaron a procesar');
    expect(screen.getByText(/1 página de 9 no tiene texto: puede estar en blanco/)).toBeInTheDocument();
  });

  it('marca lo convertido a medias y lo que ya no está, y filtra lo primero en el servidor (3.19.0)', async () => {
    const row = {
      folder: '2024',
      conversion_status: 'success',
      error_message: null,
      error_retry_count: 0,
      updated_at: '2026-11-01T08:00:00Z',
      output_path: null,
    };
    const fetchMock = stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/documents': {
        body: {
          items: [
            { ...row, path: 'medias.pdf', status: 'new', partial: true },
            { ...row, path: 'borrado.pdf', status: 'deleted', partial: false },
          ],
          total: 2,
        },
      },
      'GET /api/v1/projects/7/documents/mime-types': { body: { items: [] } },
      'GET /api/v1/projects/7/documents/subfolders': { body: { items: [] } },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/documents');

    expect(await screen.findByText('A medias')).toBeInTheDocument();
    expect(screen.getByText('Ya no está en el origen')).toBeInTheDocument();
    await user.click(screen.getByRole('switch', { name: 'Solo convertidos a medias' }));
    // También los recuentos por tipo y subcarpeta (3.23.0): son los de la lista que se ve.
    for (const path of ['documents', 'documents/mime-types', 'documents/subfolders']) {
      await waitFor(() => {
        const calls = callsTo(fetchMock, 'GET', `/api/v1/projects/7/${path}`);
        expect(calls.map((request) => new URL(request.url).searchParams.get('partial'))).toEqual([
          null,
          'true',
        ]);
      });
    }
  });

  it.each([
    ['missing', /Aún no se sabe/],
    ['ready', /cortado\.pdf/],
  ])('lista los documentos con páginas que faltan (índice %s, 3.19.0)', async (status, expected) => {
    const items =
      status === 'ready'
        ? [
            {
              output_path: '2024/cortado.pdf.md',
              title: 'Cortado',
              folder: '2024',
              path: 'cortado.pdf',
              pages_total: 9,
              pages_without_text: 1,
              pages_unknown: 2,
            },
          ]
        : [];
    stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/documents': { body: { items: [], total: 0 } },
      'GET /api/v1/projects/7/documents/incomplete': {
        body: { items, total: items.length, indexed_at: null, index_status: status },
      },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/documents');
    await user.click(await screen.findByRole('button', { name: 'Documentos con páginas que faltan' }));

    expect(await screen.findByText(expected)).toBeInTheDocument();
    if (status === 'ready') {
      expect(
        screen.getByText('2 páginas sin procesar · 1 página sin texto de 9 páginas'),
      ).toBeInTheDocument();
      expect(screen.getByRole('link', { name: '2024/cortado.pdf' })).toHaveAttribute(
        'href',
        '/projects/7/documents/view?path=2024%2Fcortado.pdf.md',
      );
    }
  });

  it('si no encuentra la cita, abre la sección y lo dice', async () => {
    stubWithOutput(
      { ...session(USER), ...PROJECT_ROUTES },
      '# Factura\n\n## Tabla\n\n| a | b |\n|---|---|\n| 1 | 2 |',
    );

    renderRoute(
      `/projects/7/documents/view?path=${encodeURIComponent('2024/factura.md')}` +
        `&section=Tabla&quote=${encodeURIComponent('fila 1, a = 1.')}`,
    );

    expect(await screen.findByText(/se muestra su sección sin resaltar/)).toBeInTheDocument();
    expect(document.querySelector('mark')).toBeNull();
  });
});

describe('ContentSearchPage', () => {
  it('muestra los fragmentos con las coincidencias marcadas', async () => {
    stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/search': {
        body: {
          items: [
            {
              output_path: '2024/factura.md',
              title: 'Factura',
              snippet: 'Importe de la \u0002luz\u0003.',
              truncated: true,
            },
          ],
          total: 1,
          indexed_at: '2026-11-01T08:00:00Z',
          index_status: 'ready',
          truncated_total: 2,
        },
      },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/search');

    await user.type(await screen.findByRole('textbox', { name: 'Buscar' }), 'luz');
    expect(await screen.findByRole('link', { name: 'Factura' })).toHaveAttribute(
      'href',
      `/projects/7/documents/view?path=${encodeURIComponent('2024/factura.md')}`,
    );
    expect(screen.getByText('luz', { selector: 'mark' })).toBeInTheDocument();
    expect(screen.getByText('Buscado solo en su comienzo')).toBeInTheDocument();
    expect(screen.getByText(/2 documentos son tan largos/)).toBeInTheDocument();
    expect(screen.getByText(/Las carpetas excluidas del proyecto no aparecen/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Actualizar la búsqueda' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Limpiar la búsqueda' }));
    expect(screen.getByRole('textbox', { name: 'Buscar' })).toHaveValue('');
  });

  it.each([
    ['missing', null, /aún no está preparada o es de una versión anterior/],
    ['building', '2026-11-01T08:00:00Z', /se está preparando, o su última actualización no terminó/],
  ])('distingue el índice %s de «sin resultados»', async (status, indexedAt, message) => {
    stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/search': {
        body: { items: [], total: 0, indexed_at: indexedAt, index_status: status, truncated_total: 0 },
      },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/search');

    await user.type(await screen.findByRole('textbox', { name: 'Buscar' }), 'luz');
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });
});

describe('Fase 10: documentos por páginas', () => {
  it('pagina en el servidor, recuerda la página en la URL y vuelve a la 1 al buscar', async () => {
    const row = (index: number) => ({
      folder: '2024',
      path: `doc-${index}.pdf`,
      status: 'new',
      conversion_status: 'success',
      error_message: null,
      error_retry_count: 0,
      updated_at: '2026-11-01T08:00:00Z',
      output_path: `2024/doc-${index}.md`,
    });
    const fetchMock = stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/documents': (request) => {
        const offset = Number(new URL(request.url).searchParams.get('offset'));
        return { body: { items: [row(offset)], total: 120 } };
      },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/documents?page=2');

    // 1.2.0: 25 filas por página.
    expect(await screen.findByText('doc-25.pdf')).toBeInTheDocument();
    expect(screen.getByText('26–50 de 120')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Página 3' }));
    expect(await screen.findByText('doc-50.pdf')).toBeInTheDocument();

    await user.type(screen.getByRole('textbox', { name: 'Buscar por nombre o subcarpeta' }), 'x');
    await waitFor(() =>
      expect(
        callsTo(fetchMock, 'GET', '/api/v1/projects/7/documents').some((request) => {
          const params = new URL(request.url).searchParams;
          return params.get('search') === 'x' && params.get('offset') === '0';
        }),
      ).toBe(true),
    );

    // web 1.3.0 (G40): «Ordenar por» manda el orden a la API; el botón cambia el sentido.
    await user.click(screen.getByRole('combobox', { name: 'Ordenar por' }));
    await user.click(await screen.findByRole('option', { name: 'Fallos seguidos', hidden: true }));
    await user.click(screen.getByRole('button', { name: /Orden ascendente/ }));
    await waitFor(() =>
      expect(
        callsTo(fetchMock, 'GET', '/api/v1/projects/7/documents').some((request) => {
          const params = new URL(request.url).searchParams;
          return params.get('sort') === 'error_retry_count' && params.get('order') === 'desc';
        }),
      ).toBe(true),
    );
  });
});

it('una página de la URL que ya no existe deja volver a la primera', async () => {
  stubApi({
    ...session(USER),
    ...PROJECT_ROUTES,
    'GET /api/v1/projects/7/documents': (request) => ({
      body: {
        items:
          new URL(request.url).searchParams.get('offset') === '0'
            ? [
                {
                  folder: '2024',
                  path: 'unico.pdf',
                  status: 'new',
                  conversion_status: 'success',
                  error_message: null,
                  error_retry_count: 0,
                  updated_at: '2026-11-01T08:00:00Z',
                  output_path: '2024/unico.md',
                },
              ]
            : [],
        total: 1,
      },
    }),
  });
  const user = userEvent.setup();

  renderRoute('/projects/7/documents?page=9');

  await user.click(await screen.findByRole('button', { name: 'Página 1' }));
  expect(await screen.findByText('unico.pdf')).toBeInTheDocument();
});

describe('Ordenar por (3.4.0)', () => {
  const row = {
    folder: '2024',
    path: 'unico.pdf',
    status: 'new',
    conversion_status: 'error',
    error_message: null,
    error_retry_count: 2,
    updated_at: '2026-11-01T08:00:00Z',
    output_path: null,
  };

  it('el primer clic en el sentido invierte el orden que ya se ve y la fila resalta el dato ordenado', async () => {
    const fetchMock = stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/documents': { body: { items: [row], total: 1 } },
      'GET /api/v1/projects/7/documents/mime-types': { body: { items: [] } },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/documents');

    expect(await screen.findByText('unico.pdf')).toBeInTheDocument();
    expect(screen.getByText(/2 reintentos/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Orden ascendente/ }));
    await waitFor(() =>
      expect(
        callsTo(fetchMock, 'GET', '/api/v1/projects/7/documents').some((request) => {
          const params = new URL(request.url).searchParams;
          return params.get('sort') === 'path' && params.get('order') === 'desc';
        }),
      ).toBe(true),
    );
  });

  it('sin tipos MIME en el proyecto, ordenar por tipo sale desactivado y no hay fecha de creación', async () => {
    stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/documents': { body: { items: [row], total: 1 } },
      'GET /api/v1/projects/7/documents/mime-types': { body: { items: [] } },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/documents');

    await user.click(await screen.findByRole('combobox', { name: 'Ordenar por' }));
    const option = await screen.findByRole('option', {
      name: /\(sin datos en este proyecto\)/,
      hidden: true,
    });
    expect(option).toHaveAttribute('data-combobox-disabled', 'true');
    expect(screen.queryByRole('option', { name: /creación/i, hidden: true })).not.toBeInTheDocument();
  });
});

describe('Subcarpetas (3.4.0)', () => {
  const row = {
    folder: '2024',
    path: 'enero/factura.pdf',
    status: 'new',
    conversion_status: 'success',
    error_message: null,
    error_retry_count: 0,
    updated_at: '2026-11-01T08:00:00Z',
    output_path: null,
  };

  it('con una sola carpeta de origen no ofrece elegirla y deja entrar en sus subcarpetas', async () => {
    const fetchMock = stubApi({
      ...session(USER),
      ...PROJECT_ROUTES,
      'GET /api/v1/projects/7/documents': { body: { items: [row], total: 1 } },
      'GET /api/v1/projects/7/documents/mime-types': { body: { items: [] } },
      'GET /api/v1/projects/7/documents/subfolders': (request) => ({
        body: {
          items:
            new URL(request.url).searchParams.get('parent') === 'enero'
              ? [{ name: 'actas', path: 'enero/actas', count: 1 }]
              : [{ name: 'enero', path: 'enero', count: 2 }],
        },
      }),
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/documents');

    expect(await screen.findByText('enero/factura.pdf')).toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: 'Carpeta de origen' })).not.toBeInTheDocument();
    // El `Select` de Mantine comparte la etiqueta entre el `input` y su lista: se busca el `input`.
    await waitFor(() =>
      expect(screen.getAllByLabelText('Subcarpeta').some((el) => el.tagName === 'INPUT')).toBe(true),
    );
    const input = screen.getAllByLabelText('Subcarpeta').find((el) => el.tagName === 'INPUT');
    if (!input) throw new Error('sin campo Subcarpeta');
    await user.click(input);
    await user.click(await screen.findByRole('option', { name: 'enero (2 documentos)', hidden: true }));
    await waitFor(() =>
      expect(
        callsTo(fetchMock, 'GET', '/api/v1/projects/7/documents').some(
          (request) => new URL(request.url).searchParams.get('subfolder') === 'enero',
        ),
      ).toBe(true),
    );
    const trail = screen.getByRole('navigation', { name: 'Subcarpeta elegida' });
    expect(within(trail).getByText('enero')).toHaveAttribute('aria-current', 'location');
    await user.click(within(trail).getByRole('button', { name: 'Toda la carpeta' }));
    expect(screen.queryByRole('navigation', { name: 'Subcarpeta elegida' })).not.toBeInTheDocument();
  });
});
