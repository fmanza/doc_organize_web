import DOMPurify from 'dompurify';
import { marked } from 'marked';

/**
 * Markdown convertido → HTML seguro para el visor. El Markdown viene de documentos de terceros: puede llevar HTML,
 * scripts o enlaces a cualquier sitio, así que:
 *
 * - `marked` lo convierte y DOMPurify quita todo lo ejecutable (scripts, eventos `on*`, `javascript:`), además de
 *   estilos, formularios, marcos, SVG y MathML;
 * - las imágenes relativas (`img/<stem>/p1.png`, como las escribe doc_organize) se piden al visor de la API; las
 *   externas o `data:` se quitan (no se hacen peticiones a otros sitios al abrir un documento);
 * - los enlaces externos abren en otra pestaña sin `opener`; los demás dejan de ser enlaces.
 */
export function renderMarkdown(markdown: string, imageUrl: (relative: string) => string | null): string {
  return serialize(sanitized(markdown, imageUrl));
}

/** Lo que el visor marca además del Markdown (chat, fase 12). */
export interface ViewerMarks {
  /** Sección del pasaje («A › B»): se desplaza al último título que coincida. */
  section?: string | null;
  /** Cita literal del pasaje: se resalta con la misma normalización que la búsqueda (NFC, sin tildes ni mayúsculas). */
  quote?: string | null;
  /** Descripciones automáticas de imágenes del JSON: los párrafos que coinciden se marcan como tales. */
  imageDescriptions?: readonly string[];
  /** Texto de la etiqueta de esos párrafos («Descripción automática de imagen»). */
  generatedLabel?: string;
}

export interface ViewerRender {
  html: string;
  /** Id del elemento al que desplazarse (la cita o la sección); `null` si no hay ninguno. */
  target: string | null;
  /** `found`/`missing` si se pidió una cita; `null` si no. */
  quote: 'found' | 'missing' | null;
}

/** Id del resaltado de la cita en el visor. */
export const QUOTE_ID = 'dow-quote';

/** Markdown saneado con ids en los títulos, la cita resaltada y las descripciones generadas marcadas. */
export function renderViewer(
  markdown: string,
  imageUrl: (relative: string) => string | null,
  marks: ViewerMarks,
): ViewerRender {
  const fragment = sanitized(markdown, imageUrl);
  const sectionId = addHeadingIds(fragment, marks.section ?? null);
  markGenerated(fragment, marks.imageDescriptions ?? [], marks.generatedLabel ?? '');
  let quote: ViewerRender['quote'] = null;
  if (marks.quote) {
    quote = highlight(fragment, marks.quote) ? 'found' : 'missing';
  }
  return { html: serialize(fragment), target: quote === 'found' ? QUOTE_ID : sectionId, quote };
}

function sanitized(markdown: string, imageUrl: (relative: string) => string | null): DocumentFragment {
  const html = marked.parse(markdown, { async: false, gfm: true });
  // Desde dompurify 3.4 el fragmento se tipa como posiblemente null: sin fragmento, nada que mostrar.
  const purified: DocumentFragment | null = DOMPurify.sanitize(html, {
    RETURN_DOM_FRAGMENT: true,
    FORBID_TAGS: [
      'style',
      'form',
      'input',
      'button',
      'iframe',
      'object',
      'embed',
      'svg',
      'math',
      'video',
      'audio',
    ],
    FORBID_ATTR: ['style', 'srcset', 'id', 'name'],
  });
  const fragment = purified ?? document.createDocumentFragment();
  for (const img of Array.from(fragment.querySelectorAll('img'))) {
    const src = img.getAttribute('src') ?? '';
    const url = isRelative(src) ? imageUrl(decodeSafe(src)) : null;
    if (url) {
      img.setAttribute('src', url);
      img.setAttribute('loading', 'lazy');
    } else {
      img.replaceWith(document.createTextNode(img.getAttribute('alt') ?? ''));
    }
  }
  for (const link of Array.from(fragment.querySelectorAll('a'))) {
    const href = link.getAttribute('href') ?? '';
    if (/^https?:\/\//i.test(href)) {
      link.setAttribute('target', '_blank');
      link.setAttribute('rel', 'noopener noreferrer');
    } else if (!href.startsWith('#')) {
      link.removeAttribute('href');
    }
  }
  return fragment;
}

function serialize(fragment: DocumentFragment): string {
  // Documento inerte: los <img> no empiezan a cargarse hasta que React inserta el HTML.
  const container = document.implementation.createHTMLDocument('').createElement('div');
  container.append(container.ownerDocument.importNode(fragment, true));
  return container.innerHTML;
}

function isRelative(src: string): boolean {
  return src !== '' && !src.startsWith('/') && !/^[a-z][a-z0-9+.-]*:/i.test(src);
}

function decodeSafe(src: string): string {
  try {
    return decodeURI(src);
  } catch {
    return src;
  }
}

/** `relative` (con `..` o `.`) junto al fichero `base`; `null` si se sale de la raíz. */
export function joinRelative(base: string, relative: string): string | null {
  const parts = base.split('/').slice(0, -1);
  for (const part of relative.split('/')) {
    if (part === '' || part === '.') continue;
    if (part === '..') {
      if (parts.length === 0) return null;
      parts.pop();
    } else {
      parts.push(part);
    }
  }
  return parts.join('/');
}

// --- normalización (la misma que el índice de pasajes: NFC, minúsculas, sin tildes, espacios colapsados) ---------

function foldChar(char: string): string {
  // Por punto de código, como el índice en Python: fuera del BMP un carácter son dos unidades UTF-16.
  const base = Array.from(char.normalize('NFD'))[0] ?? char;
  const lower = base.toLowerCase();
  return lower.length === 1 ? lower : char;
}

/** Texto normalizado para comparar títulos, párrafos y citas. */
export function normalizeText(text: string): string {
  return Array.from(text.normalize('NFC'), foldChar).join('').replace(/\s+/g, ' ').trim();
}

/** Slug estable de un título (NFC, sin tildes) para su id en el visor. */
export function headingSlug(text: string): string {
  const slug = normalizeText(text)
    .replace(/[^\p{L}\p{N}]+/gu, '-')
    .replace(/^-+|-+$/g, '');
  return `sec-${slug || 'x'}`;
}

/** Pone ids únicos a los títulos y devuelve el del último título de `section`, si está. */
function addHeadingIds(fragment: DocumentFragment, section: string | null): string | null {
  const wanted = section ? normalizeText(section.split('›').at(-1) ?? '') : '';
  const used = new Set<string>();
  let target: string | null = null;
  for (const heading of Array.from(fragment.querySelectorAll('h1, h2, h3, h4, h5, h6'))) {
    const text = heading.textContent ?? '';
    const base = headingSlug(text);
    // «Título», «Título» y «Título 2» → sec-titulo, sec-titulo-2 y sec-titulo-2-2 (nunca un id repetido).
    let id = base;
    for (let n = 2; used.has(id); n += 1) id = `${base}-${n}`;
    used.add(id);
    heading.setAttribute('id', id);
    if (wanted && target === null && normalizeText(text) === wanted) target = id;
  }
  return target;
}

/** Párrafos que son descripciones automáticas de imágenes (no son contenido del documento). */
function markGenerated(fragment: DocumentFragment, descriptions: readonly string[], label: string): void {
  if (descriptions.length === 0) return;
  const known = new Set(descriptions.map(normalizeText).filter((d) => d !== ''));
  for (const paragraph of Array.from(fragment.querySelectorAll('p'))) {
    if (!known.has(normalizeText(paragraph.textContent ?? ''))) continue;
    paragraph.setAttribute('data-generated', 'image-description');
    // Estilo añadido por la app tras sanear (el del documento se quita); la CSP admite estilos en línea.
    paragraph.setAttribute(
      'style',
      'border-left: 3px solid var(--mantine-color-violet-filled); padding-left: 0.5rem; font-style: italic',
    );
    const tag = document.createElement('strong');
    tag.setAttribute('data-generated-label', '');
    tag.textContent = `${label}: `;
    paragraph.prepend(tag);
  }
}

/**
 * Resalta la primera aparición de `quote` en el texto del fragmento (puede cruzar elementos: un `<mark>` por cada
 * trozo de nodo de texto; el primero lleva `QUOTE_ID`). `false` si no está.
 */
function highlight(fragment: DocumentFragment, quote: string): boolean {
  const needle = normalizeText(quote);
  if (!needle) return false;
  const walker = document.createTreeWalker(fragment, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  for (let node = walker.nextNode(); node; node = walker.nextNode()) nodes.push(node as Text);
  // Texto normalizado del fragmento y, por cada carácter, el nodo y el desplazamiento de origen.
  let haystack = '';
  const origin: [number, number][] = [];
  let lastSpace = true;
  nodes.forEach((node, index) => {
    const chars = Array.from((node.data ?? '').normalize('NFC'));
    // Desplazamientos en unidades UTF-16 del texto NFC; el nodo se normaliza antes de partirlo.
    node.data = chars.join('');
    let offset = 0;
    for (const char of chars) {
      if (/\s/.test(char)) {
        if (!lastSpace) {
          haystack += ' ';
          origin.push([index, offset]);
        }
        lastSpace = true;
      } else {
        const folded = foldChar(char);
        haystack += folded;
        for (let i = 0; i < folded.length; i += 1) origin.push([index, offset]);
        lastSpace = false;
      }
      offset += char.length;
    }
  });
  const start = haystack.indexOf(needle);
  if (start < 0) return false;
  const end = start + needle.length - 1;
  const [firstNode, firstOffset] = origin[start] ?? [0, 0];
  const [lastNode, lastOffset] = origin[end] ?? [0, 0];
  const lastChar = Array.from(nodes[lastNode]?.data.slice(lastOffset) ?? '')[0] ?? '';
  let firstMark: HTMLElement | null = null;
  for (let index = lastNode; index >= firstNode; index -= 1) {
    const node = nodes[index];
    if (!node) continue;
    const from = index === firstNode ? firstOffset : 0;
    const to = index === lastNode ? lastOffset + lastChar.length : node.data.length;
    if (to <= from || node.data.slice(from, to).trim() === '') continue;
    const middle = node.splitText(from);
    middle.splitText(to - from);
    const mark = document.createElement('mark');
    middle.replaceWith(mark);
    mark.append(middle);
    firstMark = mark; // se recorre hacia atrás: el último creado es el primero del documento
  }
  firstMark?.setAttribute('id', QUOTE_ID);
  return true;
}
