/**
 * pageMeta.test.ts — the prerendered privacy page gets its own title and description.
 * Runs on the real index.html, the template the build starts from.
 */
import { readFileSync } from 'fs';
import path from 'path';
import { describe, expect, it } from 'vitest';
import { applyPageMeta, HOME_TITLE, PRIVACY_META } from '../pageMeta';

const indexHtml = readFileSync(path.resolve(import.meta.dirname, '../../../index.html'), 'utf8');

describe('HOME_TITLE', () => {
  it('is the title in index.html', () => {
    expect(indexHtml).toContain(`<title>${HOME_TITLE}</title>`);
  });
});

describe('applyPageMeta', () => {
  const html = applyPageMeta(indexHtml, PRIVACY_META);

  it('leaves nothing of the home page in the title, description and social tags', () => {
    expect(html).toContain(`<title>${PRIVACY_META.title}</title>`);
    expect(html).not.toContain(HOME_TITLE);
    expect(html).not.toContain('Find and fix your chess flaws');
    expect(html).not.toContain('humans play FlawChess');
    expect(html).not.toContain('Analyze your chess.com and lichess games');
    expect(html.split(`content="${PRIVACY_META.description}"`)).toHaveLength(4);
    expect(html.match(/<meta name="description"/g)).toHaveLength(1);
    expect(html).toContain(`<meta property="og:url" content="${PRIVACY_META.url}" />`);
  });

  it('escapes values and keeps $ literal', () => {
    const escaped = applyPageMeta(indexHtml, { ...PRIVACY_META, title: 'A & "B" $1' });
    expect(escaped).toContain('<title>A &amp; &quot;B&quot; $1</title>');
  });

  it('ignores a title in the body', () => {
    const withIcon = indexHtml.replace('<div id="root">', '<div id="root"><svg><title>Icon</title></svg>');
    expect(applyPageMeta(withIcon, PRIVACY_META)).toContain('<svg><title>Icon</title></svg>');
  });

  it('throws when a tag is missing', () => {
    expect(() => applyPageMeta(indexHtml.replace('og:url', 'og:link'), PRIVACY_META)).toThrow('og:url');
  });
});
