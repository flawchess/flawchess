// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { applyTheme, followThemeOfOtherTabs, setTheme, THEME_IDS, THEME_STORAGE_KEY, useTheme } from '@/lib/appTheme';

const css = readFileSync(resolve(process.cwd(), 'src/index.css'), 'utf8');
const themeSource = readFileSync(resolve(process.cwd(), 'src/lib/theme.ts'), 'utf8');

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
  setTheme('classic');
});

describe('appTheme store', () => {
  it('applies the stored theme, and the default for an absent or unknown value', () => {
    localStorage.setItem(THEME_STORAGE_KEY, 'chess-clock');
    applyTheme();
    expect(document.documentElement.dataset.theme).toBe('chess-clock');

    localStorage.setItem(THEME_STORAGE_KEY, 'no-such-theme');
    applyTheme();
    expect(document.documentElement.dataset.theme).toBe('classic');
  });

  it('still switches for the session when storage refuses the write', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('quota');
    });
    setTheme('chess-clock');
    expect(document.documentElement.dataset.theme).toBe('chess-clock');
  });

  // Two open tabs: this one drew the new theme's pieces over the old theme's colors.
  it('follows a switch made in another tab, in the colors and in React', () => {
    followThemeOfOtherTabs();
    const { result } = renderHook(() => useTheme());
    expect(result.current).toBe('classic');

    localStorage.setItem(THEME_STORAGE_KEY, 'exile');
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: THEME_STORAGE_KEY }));
    });
    expect(document.documentElement.dataset.theme).toBe('exile');
    expect(result.current).toBe('exile');
  });
});

describe('theme-boot.js (sets the theme before the first paint)', () => {
  const boot = readFileSync(resolve(process.cwd(), 'public/theme-boot.js'), 'utf8');

  it('reads the key the store writes, and leaves <html> alone without one', () => {
    setTheme('chess-clock');
    delete document.documentElement.dataset.theme;
    new Function(boot)();
    expect(document.documentElement.dataset.theme).toBe('chess-clock');

    localStorage.clear();
    delete document.documentElement.dataset.theme;
    new Function(boot)();
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });
});

/** Declared custom properties of the first rule whose selector line contains `selector`. */
function declaredIn(selector: string): Set<string> {
  const start = css.indexOf(selector);
  expect(start).toBeGreaterThan(-1);
  const body = css.slice(css.indexOf('{', start), css.indexOf('\n}', start));
  return new Set([...body.matchAll(/^\s*(--[\w-]+):/gm)].map((m) => m[1] ?? ''));
}

describe('theme variables', () => {
  const DARK_MODE = ':root, [data-theme] {';
  const LIGHT_MODE = "[data-theme='frozen-lake'], [data-theme='zen-garden'], [data-theme='flawchess-valley'] {";

  // The two mode blocks hold what only depends on dark or light, once instead of per theme.
  it('answers every dark-mode color for the light themes', () => {
    const light = declaredIn(LIGHT_MODE);
    expect(css.indexOf(LIGHT_MODE)).toBeGreaterThan(css.indexOf(DARK_MODE));
    expect([...declaredIn(DARK_MODE)].filter((name) => !light.has(name))).toEqual([]);
  });

  // `.dark` stays on <html>: what a light theme does not set itself is a dark theme's color.
  it.each(['frozen-lake', 'zen-garden', 'flawchess-valley'])('leaves none of the .dark values in place in %s', (id) => {
    const answered = new Set([...declaredIn(`\n[data-theme='${id}'] {`), ...declaredIn(LIGHT_MODE)]);
    expect([...declaredIn(".dark, [data-theme='classic'] {")].filter((name) => !answered.has(name))).toEqual([]);
  });

  // A variable missing from a block silently falls back to another theme's color, or to nothing.
  it('defines every theme.ts variable in every theme', () => {
    const byMode = declaredIn(DARK_MODE);
    const used = new Set(
      [...themeSource.matchAll(/var\((--[\w-]+)\)/g)].map((m) => m[1] ?? '').filter((name) => !byMode.has(name)),
    );
    expect(used.size).toBeGreaterThan(0);
    for (const id of THEME_IDS) {
      const selector = id === 'classic' ? ":root, [data-theme='classic'] {" : `[data-theme='${id}'] {`;
      const declared = declaredIn(selector);
      expect([...used].filter((name) => !declared.has(name)), id).toEqual([]);
    }
  });
});

describe('text on the light themes', () => {
  const channel = (hex: string, at: number): number => {
    const value = parseInt(hex.slice(at, at + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  };
  const luminance = (hex: string): number => 0.2126 * channel(hex, 1) + 0.7152 * channel(hex, 3) + 0.0722 * channel(hex, 5);
  const contrast = (a: string, b: string): number => {
    const [dark, light] = [luminance(a), luminance(b)].sort((x, y) => x - y) as [number, number];
    return (light + 0.05) / (dark + 0.05);
  };
  const valueIn = (selector: string, name: string): string => {
    const body = css.slice(css.indexOf(selector));
    return new RegExp(`${name}: (#[0-9a-f]{6});`).exec(body.slice(0, body.indexOf('\n}')))?.[1] ?? '';
  };

  // The colors come from dark themes, where orange, yellow and light green are the readable ones.
  it.each(['frozen-lake', 'zen-garden', 'flawchess-valley'])('reads at 4.5:1 or better on the panels and header bands of %s', (id) => {
    const theme = `\n[data-theme='${id}'] {`;
    const mode = "[data-theme='frozen-lake'], [data-theme='zen-garden'], [data-theme='flawchess-valley'] {";
    const inks: [string, string][] = [
      ...['--foreground', '--primary', '--muted-foreground', '--brand-brown-light', '--stockfish-accent', '--maia-accent', '--sev-blunder'].map((n): [string, string] => [n, valueIn(theme, n)]),
      ...['--win-ink', '--draw-ink', '--loss-ink', '--warning-ink', '--train-yellow-ink', '--quality-good-ink', '--sev-mistake-ink', '--sev-inaccuracy-ink', '--flawchess-accent', '--below-ink', '--above-ink', '--destructive'].map((n): [string, string] => [n, valueIn(mode, n)]),
    ];
    const surfaces = [valueIn(theme, '--popover'), valueIn(theme, '--card-band')];
    const tooFaint = inks.filter(([, ink]) => surfaces.some((surface) => !(contrast(ink, surface) >= 4.5)));
    expect(tooFaint).toEqual([]);
  });
});

describe('ornaments of the light themes', () => {
  const layers = (from: string, to: string): string => css.slice(css.indexOf(from), css.indexOf(to));
  const zen = layers("The Zen Garden theme's layers", "The FlawChess Valley theme's layers");
  const valley = layers("The FlawChess Valley theme's layers", "The Chess Clock theme's layers");
  const lake = layers("The Frozen Lake theme's layers", "The Zen Garden theme's layers");

  // The unlayered panel rule gave every bot the same border and removed the glow.
  it('leave the frame of a bot card to its style', () => {
    for (const layer of [zen, lake, valley]) {
      const panels = [...layer.matchAll(/^ {2}(\.charcoal-texture[^\n{]*)\{([^{}]*)\}/gm)].filter(([, , body = '']) => /box-shadow:/.test(body));
      expect(panels.length).toBeGreaterThan(0);
      for (const [, selector = ''] of panels) expect(selector).toMatch(/:not\(\.persona-accent-frame\)|\.rounded-md/);
    }
  });

  // An !important utility fills the tab, and the button's label is pale: the stroke needs the fill
  // gone, and the label needs ink behind it when the picture is missing.
  it('put plain ink behind the label of a brush stroke, and no other fill', () => {
    const rule = (selector: string): string => zen.slice(zen.indexOf(selector)).split('}')[0] ?? '';
    const tab = rule("[data-slot='tabs-trigger'][data-state='active'] {");
    expect(tab).toContain('--brand-brown-active: transparent;');
    for (const body of [tab, rule("[data-slot='button'][data-variant='default'] {")]) {
      expect(body).toMatch(/background: linear-gradient\(#211e1b, #211e1b\)/);
    }
  });
});

describe('Classic', () => {
  const start = css.indexOf("The Classic theme's layers");
  const classic = css.slice(start, css.indexOf("The Steampunk Library theme's layers"));

  // The landing page is prerendered and a first visit has no data-theme until the bundle runs.
  it('looks the same before data-theme is set', () => {
    const roots = [...classic.matchAll(/^ *(\S[^\n{]*\[data-theme='classic'\][^\n{]*)\{/gm)].map((m) => m[1] ?? '');
    expect(roots.length).toBeGreaterThan(0);
    for (const root of roots) expect(root).toMatch(/^html:is\(\[data-theme='classic'\], :not\(\[data-theme\]\)\)/);
  });

  // It is the default theme: the login, and the app on phones, must not download a picture.
  it('loads the page picture in the app and on the homepage, on wide screens only', () => {
    expect(classic.match(/url\([^)]*menders\.webp/g)).toHaveLength(1);
    const wide = classic.slice(classic.indexOf('@media (min-width: 1024px) {')).split('\n  }\n')[0] ?? '';
    expect(wide).toMatch(/body:has\(\.app-page, \.home-page\)::before \{[^}]*menders\.webp/);
  });

  // The same small picture around the hero's logo and behind the see-through sections: one download.
  it('has a picture of its own for the homepage on phones and tablets', () => {
    const rules = [...classic.matchAll(/([^{}]*)\{[^{}]*url\([^)]*menders-hero\.webp/g)].map((m) => m[1] ?? '');
    expect(rules).toHaveLength(2);
    for (const rule of rules) expect(rule).toMatch(/\.home-(page|hero)\)?::before $/);
    const small = classic.slice(classic.indexOf('@media (max-width: 1239.98px) {')).split('\n  }\n')[0] ?? '';
    expect(small.match(/menders-hero\.webp/g)).toHaveLength(2);
    expect(classic.match(/url\(/g)).toHaveLength(3);
  });

  // The toolbar color exists three times: before the bundle runs, in the theme, and in the manifest.
  it('has one browser toolbar color', () => {
    const color = /--browser-chrome: (#[0-9a-f]{6});/.exec(css)?.[1] ?? 'none';
    const read = (file: string): string => readFileSync(resolve(process.cwd(), file), 'utf8');
    expect(read('index.html')).toContain(`<meta name="theme-color" content="${color}" />`);
    expect(read('vite.config.ts')).toContain(`theme_color: '${color}'`);
  });
});

describe('instruments', () => {
  const layer = css.slice(css.indexOf('/* ---- Instruments'), css.indexOf("The Frozen Lake theme's layers"));

  // White and Black are what the bar is about: a theme's material must not swap or drop one.
  it.each(['exile', 'old-library', 'frozen-lake', 'zen-garden', 'flawchess-valley'])('gives both sides of the evaluation bar a material in %s', (id) => {
    const block = layer.slice(layer.indexOf(`\n[data-theme='${id}'] {`)).split('\n}\n')[0] ?? '';
    for (const part of ['.eval-bar-white::before', '.eval-bar-black::before', '.eval-bar-black::after', '.eval-bar::after']) expect(block).toContain(part);
  });
});

describe('board frames', () => {
  // ChessBoard reserves --board-rim around the squares. A frame drawn wider than that covers the
  // buttons and eval bars beside the board.
  it('reach exactly as far as the room kept for them, in every theme', () => {
    const frames = [...css.matchAll(/^ {2}\.board-frame \{([^}]*)\}/gm)].map(([, body = '']) => body);
    expect(frames).toHaveLength(THEME_IDS.length);
    for (const body of frames) {
      const rings = [...body.matchAll(/0 0 0 (var\(--board-rim\)|calc\([^;]*?px\)|\d+px) (?:#|var\(--ink\))/g)].map((m) => m[1]);
      expect(rings.at(-1), body).toBe('var(--board-rim)');
    }
    for (const id of THEME_IDS) {
      const selector = id === 'classic' ? ":root, [data-theme='classic'] {" : `[data-theme='${id}'] {`;
      expect(declaredIn(selector).has('--board-rim'), id).toBe(true);
    }
  });
});

describe('themed shadows', () => {
  // Unlayered rules beat Tailwind's utilities: without its ring variables a themed box-shadow
  // removed the keyboard focus ring and the active-filter ring.
  it.each(["[data-slot='button'][data-variant='default']", "[data-slot='slider-thumb']", "[data-slot='switch']", '.loot-label', '.charcoal-texture', '.item-plate'])(
    'keep the focus and filter ring on %s',
    (selector) => {
      const unlayered = css
        .slice(css.indexOf('/* ---- Board backdrop'))
        .replace(/@layer components \{[\s\S]*?\n\}/g, '');
      const rules = [...unlayered.matchAll(/^ {2}([^\s@/][^{}]*)\{([^{}]*)\}/gm)].filter(
        ([, selectors = '', body = '']) => selectors.trim().startsWith(selector) && /box-shadow:/.test(body),
      );
      expect(rules.length).toBeGreaterThan(0);
      for (const [rule] of rules) expect(rule).toMatch(/box-shadow:\s*var\(--tw-ring-offset-shadow\), var\(--tw-ring-shadow\)/);
    },
  );
});
