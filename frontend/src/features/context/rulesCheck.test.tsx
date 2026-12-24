import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { callsTo, session, stubApi, USER } from '../../test/api';
import { PROJECT, runOut } from '../../test/fixtures';
import { renderRoute } from '../../test/render';

// «Comprobar manifiesto» con el detalle por eje y «Comprobar plantilla» sin copiarla. Datos sintéticos.
const RUN_ID = '88888888-8888-4888-8888-888888888888';
const SAVED = '---\nschema: 2\naxes: []\n---\n';
const TEMPLATE_MD = '---\nschema: 2\ntitle: Calidad sintética\naxes: []\n---\n';
const AXIS = {
  axis: 'material_types',
  organizes: 'subfolder',
  documents: 10,
  covered: 4,
  coverage: 0.4,
  conflicts: 2,
  entry_counts: { procedimiento: 3, registro: 1, evidencia: 0 },
  empty_entries: ['evidencia'],
  shared_terms: { norma: ['procedimiento', 'registro'] },
  unused_keywords: { evidencia: ['se certifica'] },
  uncovered_examples: ['b/sin-tipo.pdf', 'c/casi.pdf'],
  conflict_examples: { 'a/empate.pdf': ['procedimiento', 'registro'] },
  conflict_terms: { 'a/empate.pdf': { procedimiento: ['norma'], registro: ['acta de reunion'] } },
  near_misses: {
    'c/casi.pdf': { slug: 'evidencia', score: 0.33, matched: ['evidencia'], missing: ['este certificado'] },
  },
};
const TAG_AXIS = {
  ...AXIS,
  axis: 'marcos',
  organizes: null,
  conflicts: 0,
  entry_counts: { ens: 2 },
  empty_entries: [],
  shared_terms: {},
  unused_keywords: {},
  uncovered_examples: [],
  conflict_examples: {},
  conflict_terms: {},
  near_misses: {},
};
const RESULT = { report: { axes: [AXIS, TAG_AXIS], documents: 10, unreadable: 0, markdown: '| Eje |' } };
const TEMPLATES = {
  items: [{ name: 'calidad', title: 'Calidad', description: null, builtin: true, updated_at: null }],
};

function routes(project: object = PROJECT) {
  return {
    ...session(USER),
    'GET /api/v1/projects/7': { body: project },
    'GET /api/v1/projects/7/context': {
      status: 404,
      body: { title: 'Contexto no encontrado', status: 404, code: 'context_not_found' },
    },
    'GET /api/v1/projects/7/context/taxonomy-manifest': {
      body: {
        markdown: SAVED,
        error: null,
        domains: [],
        material_types: [],
        etag: 'e1',
        last_changed_at: null,
        front_matter: {
          axes: [
            { key: 'domains', name: 'Dominios', organizes: 'folder', multiple: false, values: 4 },
            { key: 'marcos', name: 'Marcos', organizes: null, multiple: true, values: 6 },
          ],
          implicit_axes: [],
          ignored_keys: [],
        },
      },
    },
    'GET /api/v1/projects/7/context/taxonomy-manifest/versions': { body: { items: [], limit: 5 } },
    'GET /api/v1/projects/7/context/profile': { body: { markdown: null, sections: null, etag: 'none' } },
    'GET /api/v1/taxonomy-templates': { body: TEMPLATES },
    'GET /api/v1/taxonomy-templates/calidad': {
      body: { ...TEMPLATES.items[0], markdown: TEMPLATE_MD, domains: [], material_types: [] },
    },
    'POST /api/v1/projects/7/runs': {
      status: 202,
      body: runOut({ id: RUN_ID, operation: 'taxonomy_check' }),
    },
    [`GET /api/v1/runs/${RUN_ID}`]: {
      body: runOut({ id: RUN_ID, operation: 'taxonomy_check', status: 'succeeded', result: RESULT }),
    },
  } as Parameters<typeof stubApi>[0];
}

describe('Comprobar una taxonomía por reglas', () => {
  it('«Comprobar manifiesto» enseña por eje los empates con sus términos, los casi aciertos y lo que sobra', async () => {
    const fetchMock = stubApi(routes());
    const user = userEvent.setup();

    renderRoute('/projects/7/context');
    await user.click(await screen.findByRole('radio', { name: 'Manifiesto del proyecto' }));
    expect(await screen.findByText('Ejes: Dominios (4) · Marcos (6).')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Comprobar manifiesto' }));

    await waitFor(() => expect(callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs')).toHaveLength(1));
    const [request] = callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs');
    expect(await request?.clone().json()).toEqual({ operation: 'taxonomy_check', markdown: SAVED });

    // Tabla: conflictos en proporción a los documentos con valor (2 de 4); en un eje de etiqueta, «—».
    const table = await screen.findByRole('table', { name: 'Informe por reglas' });
    const [, typesRow, tagRow] = within(table).getAllByRole('row');
    expect(within(typesRow as HTMLElement).getByText('50 %')).toBeInTheDocument();
    expect(within(tagRow as HTMLElement).getAllByText('—').length).toBeGreaterThan(0);

    await user.click(
      screen.getByRole('button', { name: 'material_types: 4 de 10 con valor · 2 en conflicto' }),
    );
    expect(
      screen.getByText(/2 de los 4 documentos con valor están en conflicto \(50 %\)/),
    ).toBeInTheDocument();
    const values = await screen.findByRole('table', { name: 'Documentos por valor de material_types' });
    expect(within(values).getByText('ninguno')).toBeInTheDocument();

    const conflicts = screen.getByRole('table', { name: 'Documentos en conflicto de material_types' });
    expect(within(conflicts).getByText('a/empate.pdf')).toBeInTheDocument();
    expect(within(conflicts).getByText('acta de reunion')).toBeInTheDocument();

    const near = screen.getByRole('table', { name: 'Documentos sin valor por poco de material_types' });
    expect(within(near).getByText('0.33')).toBeInTheDocument();
    expect(within(near).getByText('este certificado')).toBeInTheDocument();
    // El documento sin valor que ya sale como casi acierto no se repite en «sin valor».
    expect(screen.getByText('b/sin-tipo.pdf')).toBeInTheDocument();
    expect(screen.getAllByText('c/casi.pdf')).toHaveLength(1);

    expect(screen.getByText('se certifica')).toBeInTheDocument();
    expect(screen.getByText('«norma»: procedimiento, registro')).toBeInTheDocument();
  });

  it('«Comprobar plantilla» comprueba la plantilla elegida sin copiarla al manifiesto', async () => {
    const fetchMock = stubApi(routes());
    const user = userEvent.setup();

    renderRoute('/projects/7/context');
    await user.click(await screen.findByRole('radio', { name: 'Plantilla' }));
    expect(screen.queryByRole('button', { name: 'Comprobar plantilla' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('combobox', { name: 'Plantilla' }));
    await user.click(await screen.findByRole('option', { name: 'Calidad (calidad)', hidden: true }));
    const check = await screen.findByRole('button', { name: 'Comprobar plantilla' });
    await waitFor(() => expect(check).toBeEnabled());
    await user.click(check);

    await waitFor(() => expect(callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs')).toHaveLength(1));
    const [request] = callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs');
    expect(await request?.clone().json()).toEqual({ operation: 'taxonomy_check', markdown: TEMPLATE_MD });
    expect(await screen.findByText('10 documentos comprobados.')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Plantilla' })).toBeChecked();
    expect(callsTo(fetchMock, 'PUT', '/api/v1/projects/7/context/taxonomy-manifest')).toHaveLength(0);
  });

  it('sin permiso para construir no se puede comprobar una plantilla', async () => {
    stubApi(routes({ ...PROJECT, role: 'viewer' }));

    renderRoute('/projects/7/context');

    expect(await screen.findByRole('radio', { name: 'Plantilla' })).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Comprobar plantilla' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Comprobar manifiesto' })).not.toBeInTheDocument();
  });
});
