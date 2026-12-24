// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { setTheme, THEME_IDS } from '@/lib/appTheme';
import { openThemePortal } from '@/lib/themePortal';

let artLoaded: () => void = () => undefined;

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: false }));
  vi.stubGlobal(
    'Image',
    class {
      src = '';
      decode = (): Promise<void> => new Promise((done) => { artLoaded = done; });
    },
  );
  document.startViewTransition = vi.fn((apply: () => void) => {
    apply();
    return { finished: Promise.resolve() };
  }) as unknown as typeof document.startViewTransition;
});

afterEach(() => {
  Reflect.deleteProperty(document, 'startViewTransition');
  vi.unstubAllGlobals();
  setTheme('classic');
});

const theme = (): string | undefined => document.documentElement.dataset.theme;

describe('openThemePortal', () => {
  it('switches once the art is loaded', async () => {
    const portal = openThemePortal('exile', undefined, () => setTheme('exile'));
    expect(theme()).not.toBe('exile');
    artLoaded();
    await portal;
    expect(theme()).toBe('exile');
  });

  // Each theme has its own entrance in index.css, found by this attribute.
  it.each(THEME_IDS)('lets %s come in with its own entrance', async (id) => {
    let shown: string | undefined;
    const portal = openThemePortal(id, undefined, () => { shown = document.documentElement.dataset.portal; });
    artLoaded();
    await portal;
    expect(shown).toBe(id);
    expect(document.documentElement.dataset.portal).toBeUndefined();
  });

  it('switches at once under reduced motion', () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true }));
    void openThemePortal('zen-garden', undefined, () => setTheme('zen-garden'));
    expect(theme()).toBe('zen-garden');
    expect(document.startViewTransition).not.toHaveBeenCalled();
  });

  // The late portal used to put Exile over the theme picked in the meantime.
  it.each(['old-library', 'classic'] as const)('gives way to %s chosen while the art loads', async (later) => {
    const portal = openThemePortal('exile', undefined, () => setTheme('exile'));
    setTheme(later);
    artLoaded();
    await portal;
    expect(theme()).toBe(later);
    expect(document.startViewTransition).not.toHaveBeenCalled();
  });

  it('opens once for a double tap', async () => {
    const apply = vi.fn(() => setTheme('exile'));
    const first = openThemePortal('exile', undefined, apply);
    const firstLoaded = artLoaded;
    const second = openThemePortal('exile', undefined, apply);
    firstLoaded();
    await first;
    artLoaded();
    await second;
    expect(apply).toHaveBeenCalledTimes(1);
  });
});
