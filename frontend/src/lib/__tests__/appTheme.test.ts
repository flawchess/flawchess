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
  // A variable missing from a block silently falls back to another theme's color, or to nothing.
  it('defines every theme.ts variable in every theme', () => {
    const used = new Set([...themeSource.matchAll(/'var\((--[\w-]+)\)'/g)].map((m) => m[1] ?? ''));
    expect(used.size).toBeGreaterThan(0);
    for (const id of THEME_IDS) {
      const selector = id === 'classic' ? ":root, [data-theme='classic'] {" : `[data-theme='${id}'] {`;
      const declared = declaredIn(selector);
      expect([...used].filter((name) => !declared.has(name)), id).toEqual([]);
    }
  });
});

describe('themed shadows', () => {
  // Unlayered rules beat Tailwind's utilities: without its ring variables a themed box-shadow
  // removed the keyboard focus ring and the active-filter ring.
  it.each(["[data-slot='button'][data-variant='default']", '.loot-label', '.charcoal-texture', '.item-plate'])(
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
