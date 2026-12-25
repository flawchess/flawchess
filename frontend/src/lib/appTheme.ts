/**
 * App theme store: which color theme the app uses, persisted in localStorage.
 *
 * A theme is a set of CSS variables in `index.css`, selected by `data-theme` on <html>.
 * Colors that differ between themes are `var(--…)` references in `lib/theme.ts`, so a switch
 * repaints everything without a React re-render. `class="dark"` always stays on <html>; the light
 * themes (Frozen Lake, Zen Garden, FlawChess Valley) are named in the `dark` variant and the light block of `index.css`.
 *
 * Same shape as `lib/engineSettings.ts`: a flat, non-email-scoped key, so guests keep their
 * choice, and a listener set for `useSyncExternalStore`.
 *
 * Adding a theme: an id here, a `[data-theme='…']` block in `index.css`, a label in
 * `ThemeCard.tsx`, a piece set in `useBoardPieces.tsx`, art from `scripts/gen_<theme>_theme_art.py`.
 * Exile also has its own bot names and portraits, FlawChess Valley a line on where each bot lives
 * (`personas/themedPersona.ts`).
 */

import { useSyncExternalStore } from 'react';

export const THEME_IDS = ['classic', 'chess-clock', 'exile', 'old-library', 'frozen-lake', 'zen-garden', 'flawchess-valley'] as const;
export type ThemeId = (typeof THEME_IDS)[number];

export const DEFAULT_THEME_ID: ThemeId = 'classic';
export const THEME_STORAGE_KEY = 'flawchess_settings_theme';

const listeners = new Set<() => void>();

/** In-session value when the storage write failed (private mode, quota), so the click still works. */
let sessionOverride: ThemeId | undefined;

export function isThemeId(value: string | null): value is ThemeId {
  return THEME_IDS.some((id) => id === value);
}

/** The stored theme; absent or tampered values read as the default. */
function readTheme(): ThemeId {
  if (sessionOverride !== undefined) return sessionOverride;
  try {
    const raw = localStorage.getItem(THEME_STORAGE_KEY);
    return isThemeId(raw) ? raw : DEFAULT_THEME_ID;
  } catch {
    return DEFAULT_THEME_ID;
  }
}

/**
 * Puts the current theme on <html> and matches the browser's toolbar color to its page color.
 * Called in main.tsx before the first render, and on every change.
 */
export function applyTheme(): void {
  const root = document.documentElement;
  root.dataset.theme = readTheme();
  const pageColor = getComputedStyle(root).getPropertyValue('--browser-chrome').trim();
  if (pageColor !== '') {
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', pageColor);
  }
}

/** Persists the theme, applies it and notifies subscribers. */
export function setTheme(id: ThemeId): void {
  try {
    localStorage.setItem(THEME_STORAGE_KEY, id);
    sessionOverride = undefined;
  } catch {
    sessionOverride = id;
  }
  applyThemeAndNotify();
}

let changeCount = 0;

/** Grows with every theme change, a repeated one included: tells a delayed switch it is outdated. */
export function themeChangeCount(): number {
  return changeCount;
}

function applyThemeAndNotify(): void {
  changeCount += 1;
  applyTheme();
  listeners.forEach((listener) => listener());
}

/**
 * Follows a theme switch made in another tab. Without it this tab mixed two themes: readTheme()
 * reads the shared storage, so the next re-render drew the new theme's pieces, arrows and bot
 * names, while `data-theme` and with it every color stayed on the old one.
 */
export function followThemeOfOtherTabs(): void {
  window.addEventListener('storage', (event) => {
    // key is null when the other tab cleared the whole storage.
    if (event.key === THEME_STORAGE_KEY || event.key === null) applyThemeAndNotify();
  });
}

function subscribe(callback: () => void): () => void {
  listeners.add(callback);
  return () => {
    listeners.delete(callback);
  };
}

/** Subscription to the current theme. */
export function useTheme(): ThemeId {
  return useSyncExternalStore(subscribe, readTheme, () => DEFAULT_THEME_ID);
}
