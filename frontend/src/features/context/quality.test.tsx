import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { callsTo, session, stubApi, USER } from '../../test/api';
import { PROJECT, runOut } from '../../test/fixtures';
import { renderRoute } from '../../test/render';

// W5 (G3): calidad de la clasificación. Referencia y métricas sintéticas.
const RUN_ID = '66666666-6666-4666-8666-666666666666';
const REPORT = {
  axes: {
    domains: {
      axis: 'domains',
      multiple: false,
      labelled: 3,
      accuracy: 0.6667,
      coverage: 1,
      precision: 0.6667,
      recall: 0.6667,
      accuracy_by_classified_by: { rules: 1, ai: 0 },
      labelled_by_classified_by: { rules: 2, ai: 1 },
      confusions: [{ label: 'informes', assigned: 'facturas', count: 1 }],
    },
  },
  documents: 4,
  matched: 3,
  missing_documents: [],
  missing_total: 0,
};
const QUALITY = {
  gold: {
    filename: 'referencia.xlsx',
    sheet: 'Referencia',
    document_column: 'documento',
    columns: { domains: 'dominio_ok' },
    labels: 3,
    axes: ['domains'],
    uploaded_at: '2026-11-20T08:00:00+00:00',
    uploaded_by: 'ana',
  },
  decisions_available: false,
  evaluation: {
    run_id: RUN_ID,
    finished_at: '2026-11-20T09:00:00Z',
    result: { gold: 'xlsx', report: REPORT },
  },
  dry_run: {
    run_id: RUN_ID,
    finished_at: '2026-11-20T10:00:00Z',
    result: {
      baseline: REPORT,
      // doc_organize 2.7.0: la línea base de mayoría del eje y los ejes que sustituyó la IA.
      candidate: {
        ...REPORT,
        axes: {
          domains: {
            ...REPORT.axes.domains,
            accuracy: 1,
            majority_value: 'facturas',
            majority_accuracy: 0.3333,
          },
        },
      },
      documents: 3,
      ai: { calls: 1, replaced: 2, prompt_tokens: 100, completion_tokens: 20, model: 'modelo-prueba' },
      changes_total: 1,
      changes: [{ document_key: '2025/receta.txt', axis: 'domains', before: [], after: ['informes'] }],
    },
  },
};

describe('Calidad', () => {
  it('muestra la evaluación y la comparación, y lanza una evaluación', async () => {
    const fetchMock = stubApi({
      ...session(USER),
      'GET /api/v1/projects/7': { body: PROJECT },
      'GET /api/v1/projects/7/context/quality': { body: QUALITY },
      'GET /api/v1/taxonomy-templates': { body: { items: [] } },
      'POST /api/v1/projects/7/runs': {
        status: 202,
        body: runOut({ id: RUN_ID, operation: 'context_evaluate' }),
      },
      [`GET /api/v1/runs/${RUN_ID}`]: { body: runOut({ id: RUN_ID, operation: 'context_evaluate' }) },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/context/quality');

    expect(await screen.findByText(/referencia.xlsx: 3 documentos etiquetados/)).toBeInTheDocument();
    const evaluation = screen.getByRole('region', { name: 'Evaluación del contexto' });
    expect(within(evaluation).getAllByText('67 %').length).toBeGreaterThan(0);
    expect(within(evaluation).getByText('«informes» clasificado como «facturas»: 1')).toBeInTheDocument();
    const compare = screen.getByRole('region', { name: 'Comparar cambios' });
    expect(within(compare).getByText('100 %')).toBeInTheDocument();
    expect(within(compare).getByText('+33')).toBeInTheDocument();
    expect(within(compare).getByText('«facturas» 33 %')).toBeInTheDocument();
    expect(within(compare).getByText(/2 ejes sustituidos/)).toBeInTheDocument();
    expect(within(compare).getByText('1 cambio de valor frente al contexto actual')).toBeInTheDocument();
    expect(within(compare).getByText('2025/receta.txt')).toBeInTheDocument();

    await user.click(within(evaluation).getByRole('button', { name: 'Evaluar' }));
    await waitFor(() => expect(callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs')).toHaveLength(1));
    const [request] = callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs');
    expect(await request?.clone().json()).toEqual({ operation: 'context_evaluate', gold: 'xlsx' });
  });

  it('con «Todos los documentos» ofrece los ejes de etiqueta vacíos y pide all_axes (doc_organize 2.8.0)', async () => {
    const fetchMock = stubApi({
      ...session(USER),
      'GET /api/v1/projects/7': { body: PROJECT },
      'GET /api/v1/projects/7/context/quality': { body: QUALITY },
      'GET /api/v1/taxonomy-templates': { body: { items: [] } },
      'POST /api/v1/projects/7/runs': {
        status: 202,
        body: runOut({ id: RUN_ID, operation: 'context_dry_run' }),
      },
      [`GET /api/v1/runs/${RUN_ID}`]: { body: runOut({ id: RUN_ID, operation: 'context_dry_run' }) },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/context/quality');

    const compare = await screen.findByRole('region', { name: 'Comparar cambios' });
    expect(within(compare).queryByRole('checkbox', { name: /ejes de etiqueta/ })).not.toBeInTheDocument();
    const [scope] = within(compare)
      .getAllByLabelText('Clasificar con IA')
      .filter((element) => element.tagName === 'INPUT');
    if (!scope) throw new Error('sin selector de alcance');
    await user.click(scope);
    const listbox = document.getElementById(scope.getAttribute('aria-controls') ?? '');
    await user.click(within(listbox as HTMLElement).getByRole('option', { name: 'Todos los documentos' }));
    await user.click(within(compare).getByRole('checkbox', { name: /También los ejes de etiqueta vacíos/ }));
    expect(within(compare).getByText(/1 de cada 100 se cortó/)).toBeInTheDocument();
    await user.click(within(compare).getByRole('button', { name: 'Comparar' }));

    await waitFor(() => expect(callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs')).toHaveLength(1));
    const [request] = callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs');
    expect(await request?.clone().json()).toMatchObject({
      operation: 'context_dry_run',
      ai_scope: 'all_axes',
    });
  });
});

describe('Informe del auditor', () => {
  it('muestra las estadísticas por eje y lo que revisar, y lanza otro sin IA', async () => {
    const fetchMock = stubApi({
      ...session(USER),
      'GET /api/v1/projects/7': { body: PROJECT },
      'GET /api/v1/projects/7/context/quality': {
        body: {
          ...QUALITY,
          audit: {
            run_id: RUN_ID,
            finished_at: '2026-11-20T11:00:00Z',
            result: {
              audit: {
                documents: 4,
                unclassified: 1,
                axes: [
                  {
                    axis: 'domains',
                    documents: 4,
                    with_value: 3,
                    value_counts: { facturas: 3 },
                    classified_by: {},
                    low_confidence: 0,
                    unverified_evidence: 0,
                  },
                ],
                findings: [
                  {
                    kind: 'empty_entry',
                    axis: 'domains',
                    values: ['informes'],
                    count: 0,
                    message: 'Sin documentos: informes',
                  },
                ],
                markdown: '| Eje |',
              },
            },
          },
        },
      },
      'GET /api/v1/taxonomy-templates': { body: { items: [] } },
      'POST /api/v1/projects/7/runs': {
        status: 202,
        body: runOut({ id: RUN_ID, operation: 'context_audit' }),
      },
      [`GET /api/v1/runs/${RUN_ID}`]: { body: runOut({ id: RUN_ID, operation: 'context_audit' }) },
    });
    const user = userEvent.setup();

    renderRoute('/projects/7/context/quality');
    const card = await screen.findByRole('region', { name: 'Informe del auditor' });
    expect(within(card).getByText('facturas (3)')).toBeInTheDocument();
    expect(within(card).getByText('Sin documentos: informes')).toBeInTheDocument();
    expect(within(card).getByText(/4 documentos · 1 sin clasificar/)).toBeInTheDocument();

    await user.click(within(card).getByRole('button', { name: 'Auditar' }));
    await waitFor(() => expect(callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs')).toHaveLength(1));
    const [request] = callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs');
    expect(await request?.clone().json()).toEqual({ operation: 'context_audit' });
  });
});

describe('Palabras clave (3.20.0)', () => {
  const routes = (quality: Record<string, unknown>, project = PROJECT) => ({
    ...session(USER),
    'GET /api/v1/projects/7': { body: project },
    'GET /api/v1/projects/7/context/quality': { body: { ...QUALITY, ...quality } },
    'GET /api/v1/taxonomy-templates': { body: { items: [] } },
    'POST /api/v1/projects/7/runs': {
      status: 202,
      body: runOut({ id: RUN_ID, operation: 'context_keyword_compare' }),
    },
    [`GET /api/v1/runs/${RUN_ID}`]: { body: runOut({ id: RUN_ID, operation: 'context_keyword_compare' }) },
  });
  const COMPARED = {
    run_id: RUN_ID,
    finished_at: '2026-11-20T12:00:00Z',
    result: {
      current: 'substring',
      documents: 40,
      axes: [{ axis: 'domains', name: 'Dominios', substring: 30, word: 21, lost: 11, gained: 2, changed: 3 }],
      changed_documents: 16,
      changes_total: 60,
      changes: [{ document_key: '2025/acta.txt', axis: 'domains', before: ['actas'], after: [] }],
      substring_report: null,
      word_report: null,
    },
  };

  it('compara las dos formas a petición y enseña qué documentos cambian', async () => {
    const fetchMock = stubApi(routes({ keyword_compare: COMPARED }));
    const user = userEvent.setup();

    renderRoute('/projects/7/context/quality');
    const card = await screen.findByRole('region', { name: 'Palabras clave: dentro de otras o completas' });
    expect(within(card).getByText('El proyecto usa: También dentro de otras palabras.')).toBeInTheDocument();
    expect(within(card).getByText('16 documentos de 40 cambian')).toBeInTheDocument();
    expect(within(card).getByRole('row', { name: 'Dominios 30 21 11 2 3' })).toBeInTheDocument();
    expect(within(card).getByRole('row', { name: '2025/acta.txt Dominios actas —' })).toBeInTheDocument();
    expect(within(card).getByText('Se muestran 1 de 60 cambios.')).toBeInTheDocument();
    expect(within(card).getByText(/Con una referencia en Excel/)).toBeInTheDocument();

    await user.click(within(card).getByRole('button', { name: 'Comparar las dos formas' }));
    await waitFor(() => expect(callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs')).toHaveLength(1));
    const [request] = callsTo(fetchMock, 'POST', '/api/v1/projects/7/runs');
    expect(await request?.clone().json()).toMatchObject({ operation: 'context_keyword_compare' });
  });

  it('con referencia en Excel, dice cuánto acierta cada forma', async () => {
    const report = (accuracy: number) => ({
      ...REPORT,
      axes: { domains: { ...REPORT.axes.domains, accuracy } },
    });
    stubApi(
      routes({
        keyword_compare: {
          ...COMPARED,
          result: { ...COMPARED.result, substring_report: report(0.6), word_report: report(0.8) },
        },
      }),
    );

    renderRoute('/projects/7/context/quality');
    const card = await screen.findByRole('region', { name: 'Palabras clave: dentro de otras o completas' });
    expect(within(card).getByRole('row', { name: /^Dominios 30 21 11 2 3 60.% 80.%$/ })).toBeInTheDocument();
    expect(within(card).queryByText(/Con una referencia en Excel/)).not.toBeInTheDocument();
  });

  it('un lector ve el resultado, pero no puede lanzarla', async () => {
    stubApi(routes({}, { ...PROJECT, role: 'viewer' }));

    renderRoute('/projects/7/context/quality');
    const card = await screen.findByRole('region', { name: 'Palabras clave: dentro de otras o completas' });
    expect(within(card).getByText('Todavía no hay ninguna comparación.')).toBeInTheDocument();
    expect(within(card).queryByRole('button')).not.toBeInTheDocument();
  });
});
