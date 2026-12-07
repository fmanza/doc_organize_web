import type { TFunction } from 'i18next';
import { describe, expect, it } from 'vitest';

import { aiTurnMarkdown, inertMarkdown, metaTexts, warningTexts } from './aiExport';
import type { Turn } from './useChat';

describe('inertMarkdown', () => {
  it('deja como código las URL, www., correos y dominios, y escapa el formato', () => {
    const out = inertMarkdown(
      'Ver https://a.example.internal/x, www.b.example.internal, c@d.example.internal y e.example.internal/p **ya**',
    );
    expect(out).toContain('`https://a.example.internal/x,`');
    expect(out).toContain('`www.b.example.internal,`');
    expect(out).toContain('`c@d.example.internal`');
    expect(out).toContain('`e.example.internal/p`');
    expect(out).toContain('\\*\\*ya\\*\\*');
    expect(out).not.toMatch(/\[[^\]]*\]\(/);
  });

  it('elimina las comillas invertidas de dentro y no deja saltos de línea', () => {
    expect(inertMarkdown('x `www.a.example.internal` y\nz')).toBe('x \\``www.a.example.internal`\\` y z');
  });
});

describe('aiTurnMarkdown', () => {
  it('los avisos también salen inertes', () => {
    const t = ((key: string, options?: { defaultValue?: string; reason?: string }) =>
      key === 'chat.ai.warnings.coverage'
        ? `Cobertura: ${options?.reason ?? ''}`
        : (options?.defaultValue ?? key)) as unknown as TFunction;
    const turn = {
      id: 1,
      seq: 1,
      operation: 'answer',
      state: 'partial',
      created_at: '2026-12-01T09:00:00Z',
      request: { text: 'pregunta' },
      sources: [],
      ai: {
        status: 'partial',
        claims: [],
        warnings: ['coverage:www.raro.example.internal'],
        ai_generated: true,
        budget_dropped: 0,
        local_only_removed: 0,
        other_version_removed: 0,
        sources_supplied: 0,
      },
    } as unknown as Turn;

    const markdown = aiTurnMarkdown(turn, t);

    expect(markdown).toContain('- Cobertura: `www.raro.example.internal`');
    expect(markdown).toContain('ai_generated: true');
  });
});

describe('reordenación con embeddings (fase 15)', () => {
  const t = ((key: string) => key) as unknown as TFunction;
  const ai = {
    warnings: ['rerank_failed'],
    rerank: 'embeddings',
    local_only_removed: 0,
    budget_dropped: 0,
    other_version_removed: 0,
  } as unknown as Parameters<typeof metaTexts>[0];

  it('dice si las fuentes se reordenaron y traduce los avisos', () => {
    expect(metaTexts(ai, t)).toContain('chat.ai.meta.reranked');
    expect(warningTexts(ai, t)).toEqual(['chat.ai.warnings.rerank_failed']);
    expect(metaTexts({ ...ai, rerank: 'bm25' }, t)).not.toContain('chat.ai.meta.reranked');
  });
});
