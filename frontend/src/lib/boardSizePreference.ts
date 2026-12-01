/**
 * The user's preferred board size per page (Phase 268, SEED-261201-r7k).
 *
 * The desktop boards fit the screen by default; the corner resize grip lets a mouse user pick
 * a smaller (or, up to the screen fit, larger) board. The choice is stored per page, in px of
 * board width, in localStorage (D-02, D-03): per device, guests included, no backend. It is
 * clamped to the current screen fit every time it is applied, so a size set on a large monitor
 * shrinks on a laptop and comes back on the monitor.
 *
 * Pure module (no React), every storage access guarded: a private window, blocked site data or
 * a garbage value falls back to the page default.
 */

/** The pages whose main board has a resize grip (D-01). */
export const BOARD_SIZE_PAGES = ['analysis', 'openings', 'bots', 'train', 'blunder-check'] as const;
export type BoardSizePage = (typeof BOARD_SIZE_PAGES)[number];

const STORAGE_KEY_PREFIX = 'flawchess.boardSize.';

/** Stored values outside this range are treated as garbage (no screen has such a board). */
const STORED_MIN_PX = 100;
const STORED_MAX_PX = 4000;

/** Default board ceiling on desktop for Openings, Bots, Train and Blunder check (D-10): the
 *  board fits the screen height up to this width unless the user drags it larger. */
export const DESKTOP_BOARD_DEFAULT_MAX_PX = 880;

/** The screen-fit hooks are given this ceiling on desktop, so the fit they return is the screen
 *  fit itself; the page default ceiling is applied on top (resolveBoardPx). */
export const DESKTOP_BOARD_FIT_MAX_PX = 2400;

function storageKey(page: BoardSizePage): string {
  return `${STORAGE_KEY_PREFIX}${page}`;
}

/** The stored board width for a page, or null (nothing stored, storage blocked, garbage). */
export function readBoardSizePreference(page: BoardSizePage): number | null {
  try {
    const raw = window.localStorage.getItem(storageKey(page));
    if (raw === null) return null;
    const px = Number(raw);
    if (!Number.isFinite(px) || px < STORED_MIN_PX || px > STORED_MAX_PX) return null;
    return Math.round(px);
  } catch {
    return null;
  }
}

/** Stores a page's board width; null removes it (back to the default). Failures are ignored:
 *  the size then lasts for the page visit only. */
export function writeBoardSizePreference(page: BoardSizePage, px: number | null): void {
  try {
    if (px === null) {
      window.localStorage.removeItem(storageKey(page));
    } else {
      window.localStorage.setItem(storageKey(page), String(Math.round(px)));
    }
  } catch {
    // Storage blocked or full: keep the in-memory size only.
  }
}

export interface ResolveBoardPxInput {
  /** The user's stored size, or null for the page default. */
  preferredPx: number | null;
  /** The largest board the screen fits without page scroll. */
  fitPx: number;
  /** The page's default ceiling (the board fits the screen up to this). */
  defaultMaxPx: number;
  /** The page's floor; a stored size never drops the board under it. */
  minPx: number;
}

/**
 * The board width to render: the default is the screen fit up to the page ceiling; a stored
 * size is clamped between the floor and the screen fit (the grip range). Never above the fit,
 * since the board must not grow into page scroll or past the width it has (the fit already
 * holds the page's own floor where the page keeps one under height pressure).
 */
export function resolveBoardPx({ preferredPx, fitPx, defaultMaxPx, minPx }: ResolveBoardPxInput): number {
  if (preferredPx === null) return Math.min(fitPx, defaultMaxPx);
  return Math.min(fitPx, Math.max(minPx, preferredPx));
}

/** Granularity of the size reported to Umami: bounded, coarse values, never the raw px. */
const TRACKED_SIZE_STEP_PX = 100;

/** The board width rounded to the analytics bucket (e.g. 640 -> "600"). */
export function boardSizeBucket(px: number): `${number}` {
  return `${Math.round(px / TRACKED_SIZE_STEP_PX) * TRACKED_SIZE_STEP_PX}`;
}
