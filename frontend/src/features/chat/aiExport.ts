import type { TFunction } from 'i18next';

import type { AiClaim, AiTurn, Source, Turn } from './useChat';

/** Identificador del formato exportado (JSON), para quien lo procese después. */
export const EXPORT_FORMAT = 'doc_organize_web.chat_ai_answer';
const EXPORT_VERSION = 1;
/**
 * Lo que un visor de Markdown podría convertir en enlace: URL con esquema, `www.…`, correos y cualquier nombre de
 * dominio (con su ruta). Un solo grupo de captura: `split` deja lo encontrado en las posiciones impares.
 */
const LINKISH_RE =
  /((?:https?:\/\/|www\.)[^\s<>`]+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\b[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b(?:\/[^\s<>`]*)?)/g;
const MARKDOWN_SPECIAL = /([\\`*_[\]<>#|!~])/g;

/** Estado visible de un turno con IA (§10): el del servidor y, mientras está en curso, la fase del run. */
export type AiState =
  | 'queued'
  | 'searching'
  | 'generating'
  | 'validating'
  | 'completed'
  | 'partial'
  | 'cancelled'
  | 'interrupted'
  | 'error'
  | 'restricted';

export function aiState(turn: Pick<Turn, 'state'>, phase: string | null): AiState {
  if (turn.state === 'queued' || turn.state === 'running') {
    if (phase === 'generate') return 'generating';
    if (phase === 'validate') return 'validating';
    if (phase === 'scope' || phase === 'retrieve' || turn.state === 'running') return 'searching';
    return 'queued';
  }
  return turn.state;
}

/** Nombre del estado para la tarjeta y el anuncio (`restricted` no se anuncia: el turno se muestra restringido). */
export function aiStateLabel(t: TFunction, state: AiState): string {
  return state === 'restricted' ? t('chat.turn.restricted') : t(`chat.ai.state.${state}`);
}

/** Id visible de una fuente: `S3`, o `A1`/`B2` al comparar. */
export function sourceLabel(source: Pick<Source, 'source_id' | 'ordinal'>): string {
  return source.source_id ?? `S${source.ordinal}`;
}

/**
 * Texto como Markdown inerte: sin formato, enlaces ni HTML. URL, `www.…`, correos y dominios quedan como código (texto
 * con el dominio visible, nunca un enlace) y el resto de caracteres especiales se escapa.
 */
export function inertMarkdown(text: string): string {
  return text
    .split(LINKISH_RE)
    .map((part, index) =>
      index % 2 === 1 ? `\`${part.replaceAll('`', '')}\`` : part.replace(MARKDOWN_SPECIAL, '\\$1'),
    )
    .join('')
    .replace(/\r?\n/g, ' ');
}

/** Valor YAML seguro (cadena JSON entre comillas, que YAML acepta). */
function yaml(value: unknown): string {
  return value === null || value === undefined ? 'null' : JSON.stringify(value);
}

function request(turn: Turn) {
  const raw = turn.request as { text?: unknown; output?: unknown; outputs?: unknown };
  return {
    text: typeof raw.text === 'string' ? raw.text : '',
    output: typeof raw.output === 'string' ? raw.output : null,
    outputs: Array.isArray(raw.outputs) ? raw.outputs.map(String) : null,
  };
}

function claimMarks(claim: AiClaim, t: TFunction): string[] {
  return [
    ...(claim.kind === 'inference' ? [t('chat.ai.inference')] : []),
    ...(claim.generated ? [t('chat.ai.fromDescription')] : []),
    ...(claim.version ? [t(`chat.ai.version.${claim.version}`)] : []),
  ];
}

/** Avisos de la respuesta en lenguaje cotidiano (los mismos que muestra la tarjeta). */
export function warningTexts(ai: AiTurn, t: TFunction): string[] {
  const counts: Record<string, number> = {
    local_only_removed: ai.local_only_removed,
    context_budget: ai.budget_dropped,
    claims_removed: ai.validation?.removed ?? 0,
  };
  const texts = (ai.warnings ?? []).map((warning) => {
    if (warning.startsWith('coverage:')) {
      const reason = warning.slice('coverage:'.length);
      const kind = reason.split(':', 1)[0] ?? reason;
      return t('chat.ai.warnings.coverage', {
        reason: t(`chat.ai.coverage.${kind}`, { defaultValue: reason }),
      });
    }
    return t(`chat.ai.warnings.${warning}`, { count: counts[warning] ?? 0, defaultValue: warning });
  });
  if (ai.validation && ai.validation.downgraded > 0) {
    texts.push(t('chat.ai.warnings.downgraded', { count: ai.validation.downgraded }));
  }
  if (ai.other_version_removed > 0) {
    texts.push(t('chat.ai.warnings.other_version_removed', { count: ai.other_version_removed }));
  }
  return texts;
}

/** Línea de modelo, destino y consumo (medido o estimado). */
export function metaTexts(ai: AiTurn, t: TFunction): string[] {
  const lines: string[] = [];
  if (ai.model) {
    lines.push(
      ai.served_model && ai.served_model !== ai.model
        ? t('chat.ai.meta.modelServed', { model: ai.model, served: ai.served_model })
        : t('chat.ai.meta.model', { model: ai.model }),
    );
  }
  if (ai.destination) {
    lines.push(t('chat.ai.meta.destination', { destination: t(`chat.ai.destination.${ai.destination}`) }));
  }
  if (ai.rerank === 'embeddings') lines.push(t('chat.ai.meta.reranked'));
  if (ai.usage && ai.usage.calls > 0) {
    const values = {
      count: ai.usage.calls,
      prompt: ai.usage.prompt_tokens,
      completion: ai.usage.completion_tokens,
    };
    lines.push(
      ai.usage.measured ? t('chat.ai.meta.usageMeasured', values) : t('chat.ai.meta.usageEstimated', values),
    );
  }
  return lines;
}

/** Markdown exportable (y lo que se copia): metadatos con la marca de IA, la petición, las afirmaciones con sus
 * referencias, huecos, fuentes y avisos. */
export function aiTurnMarkdown(turn: Turn, t: TFunction): string {
  const ai = turn.ai ?? ({} as AiTurn);
  const req = request(turn);
  const lines: string[] = [
    '---',
    'ai_generated: true',
    `label: ${yaml(t('chat.ai.generated'))}`,
    `format: ${yaml(EXPORT_FORMAT)}`,
    `operation: ${yaml(turn.operation)}`,
    `status: ${yaml(ai.status)}`,
    `model: ${yaml(ai.model)}`,
    `served_model: ${yaml(ai.served_model)}`,
    `destination: ${yaml(ai.destination)}`,
    `prompt_version: ${yaml(ai.prompt_version)}`,
    `created_at: ${yaml(turn.created_at)}`,
    '---',
    '',
    `> **${t('chat.ai.generated')}** · ${metaTexts(ai, t).map(inertMarkdown).join(' · ')}`,
    `> ${t('chat.ai.checkHint')}`,
    '',
    `## ${t(`chat.operation.${turn.operation}`)}`,
    '',
  ];
  if (req.text) lines.push(inertMarkdown(req.text), '');
  if (req.output) lines.push(`${t('chat.composer.document')}: ${inertMarkdown(req.output)}`, '');
  if (req.outputs) {
    req.outputs.forEach((output, index) =>
      lines.push(
        `${t(index === 0 ? 'chat.composer.versionA' : 'chat.composer.versionB')}: ${inertMarkdown(output)}`,
      ),
    );
    lines.push('');
  }
  lines.push(`## ${t('chat.ai.export.answer')}`, '');
  if (ai.status) lines.push(`${t(`chat.ai.status.${ai.status}`)}.`, '');
  if (ai.passages) {
    lines.push(t('chat.ai.passages', { sent: ai.passages.sent, total: ai.passages.total }), '');
  }
  for (const claim of ai.claims ?? []) {
    const refs = claim.citations.map((citation) => `[${citation.source_id}]`).join(' ');
    const marks = claimMarks(claim, t).map((mark) => ` _(${mark})_`);
    lines.push(`- ${inertMarkdown(claim.text)}${refs ? ` ${refs}` : ''}${marks.join('')}`);
  }
  if ((ai.claims ?? []).length === 0 && ai.text) lines.push(inertMarkdown(ai.text));
  lines.push('');
  if (ai.clarification) {
    lines.push(`**${t('chat.ai.clarification')}:** ${inertMarkdown(ai.clarification)}`, '');
  }
  if ((ai.gaps ?? []).length > 0) {
    lines.push(`## ${t('chat.ai.gaps')}`, '', ...(ai.gaps ?? []).map((gap) => `- ${inertMarkdown(gap)}`), '');
  }
  if (turn.sources.length > 0) {
    lines.push(`## ${t('chat.sources.title')}`, '');
    for (const source of turn.sources) {
      const where = [source.output, source.section].filter(Boolean).map(inertMarkdown).join(' · ');
      lines.push(
        `- **${sourceLabel(source)}** ${inertMarkdown(source.title)} (${where}): «${inertMarkdown(source.quote)}»`,
      );
    }
    lines.push('');
  }
  const warnings = warningTexts(ai, t);
  if (warnings.length > 0) {
    lines.push(
      `## ${t('chat.ai.warningsTitle')}`,
      '',
      ...warnings.map((warning) => `- ${inertMarkdown(warning)}`),
      '',
    );
  }
  return `${lines.join('\n').trimEnd()}\n`;
}

/** JSON exportable: el resultado tipado del turno, sus fuentes citadas y la marca de contenido generado con IA. */
export function aiTurnJson(turn: Turn, t: TFunction): string {
  const ai = turn.ai ?? ({} as AiTurn);
  return `${JSON.stringify(
    {
      format: EXPORT_FORMAT,
      version: EXPORT_VERSION,
      ai_generated: true,
      label: t('chat.ai.generated'),
      notice: t('chat.ai.checkHint'),
      turn: {
        id: turn.id,
        seq: turn.seq,
        operation: turn.operation,
        state: turn.state,
        created_at: turn.created_at,
      },
      request: request(turn),
      status: ai.status ?? null,
      text: ai.text ?? null,
      claims: ai.claims ?? [],
      gaps: ai.gaps ?? [],
      clarification: ai.clarification ?? null,
      coverage: ai.coverage ?? null,
      warnings: ai.warnings ?? [],
      warning_texts: warningTexts(ai, t),
      model: ai.model ?? null,
      served_model: ai.served_model ?? null,
      destination: ai.destination ?? null,
      prompt_version: ai.prompt_version ?? null,
      usage: ai.usage ?? null,
      validation: ai.validation ?? null,
      sections: ai.sections ?? null,
      passages: ai.passages ?? null,
      diff: ai.diff ?? null,
      sources: turn.sources.map((source) => ({
        source_id: sourceLabel(source),
        title: source.title,
        output: source.output,
        section: source.section,
        page_numbers: source.page_numbers,
        kind: source.kind,
        quote: source.quote,
        state: source.state,
      })),
    },
    null,
    2,
  )}\n`;
}

/** Descarga un texto como fichero (sin pasar por el servidor). */
/** Un campo CSV entre comillas (con las comillas dobladas), sin que una fórmula se active al abrirlo en una hoja. */
function csvField(value: string): string {
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return `"${safe.replaceAll('"', '""')}"`;
}

/**
 * Elementos de un análisis exhaustivo (F3) como CSV: una fila por elemento y cita, con el documento, la sección, las
 * páginas y la cita literal. Separador `;` y BOM para que una hoja de cálculo en español lo abra bien.
 */
export function analysisCsv(turn: Turn): string {
  const sources = new Map((turn.sources ?? []).map((source) => [sourceLabel(source), source]));
  const header = ['documento', 'elemento', 'tipo', 'fuente', 'seccion', 'paginas', 'cita'];
  const rows: string[][] = [];
  for (const claim of turn.ai?.claims ?? []) {
    const citations = claim.citations.length > 0 ? claim.citations : [{ source_id: '', quote: null }];
    for (const citation of citations) {
      const source = sources.get(citation.source_id);
      rows.push([
        source?.title ?? '',
        claim.text,
        claim.kind,
        citation.source_id,
        source?.section ?? '',
        (source?.page_numbers ?? []).join(','),
        citation.quote ?? '',
      ]);
    }
  }
  return '\uFEFF' + [header, ...rows].map((row) => row.map(csvField).join(';')).join('\r\n') + '\r\n';
}

export function downloadText(name: string, type: string, content: string): void {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = name;
  anchor.rel = 'noopener';
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
