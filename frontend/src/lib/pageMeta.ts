// Titles and descriptions of the prerendered pages. The home page's live in index.html,
// which is the template of every prerendered page. pageMetaPlugin (vite.config.ts) writes a
// page's own into its built HTML, because vite-prerender-plugin replaces only the title and
// appends every other head tag, so the page would carry two descriptions.
//
// No DOM and no '@/' imports: vite.config.ts pulls this file in.

export interface PageMeta {
  title: string;
  description: string;
  /** Absolute URL, for og:url. */
  url: string;
}

/** The title in index.html. pageMeta.test.ts keeps the two in step. */
export const HOME_TITLE = 'FlawChess — Free Game Analysis & Puzzle Training for chess.com & lichess';

export const PRIVACY_META: PageMeta = {
  title: 'Privacy Policy | FlawChess',
  description:
    'What data FlawChess collects, who it is shared with, and how to have your account and games deleted. No ads, no selling of data, cookie-free analytics.',
  url: 'https://flawchess.com/privacy',
};

function escapeHtml(text: string): string {
  return text
    .replaceAll('&', '&amp;')
    .replaceAll('"', '&quot;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;');
}

/** Replaces the one match. Throws otherwise, so a renamed tag in index.html fails the build. */
function replaceOnce(html: string, pattern: RegExp, value: string): string {
  if ((html.match(new RegExp(pattern, 'g')) ?? []).length !== 1) {
    throw new Error(`pageMeta: expected exactly one match of ${pattern.source}`);
  }
  // A replacer function, so `$` in the value is not read as a group reference.
  return html.replace(pattern, (_match, open: string, close: string) => open + escapeHtml(value) + close);
}

/** Returns the page's HTML with its title, description and social card tags set to `meta`. */
export function applyPageMeta(html: string, meta: PageMeta): string {
  const tags: Array<[attribute: string, value: string]> = [
    ['name="description"', meta.description],
    ['property="og:title"', meta.title],
    ['property="og:description"', meta.description],
    ['property="og:url"', meta.url],
    ['name="twitter:title"', meta.title],
    ['name="twitter:description"', meta.description],
  ];
  // Scoped to <head>: inline SVG icons in the body carry a <title> too.
  const headEnd = html.indexOf('</head>');
  let head = replaceOnce(html.slice(0, headEnd), /(<title>)[^<]*(<\/title>)/, meta.title);
  for (const [attribute, value] of tags) {
    head = replaceOnce(head, new RegExp(`(<meta ${attribute} content=")[^"]*(")`), value);
  }
  return head + html.slice(headEnd);
}
