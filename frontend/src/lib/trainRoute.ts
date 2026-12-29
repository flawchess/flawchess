/**
 * Route parsing for the /train layout.
 *
 * `/train/*` is a single route in App.tsx, so `pages/Train.tsx` is the layout
 * and decides what to render from the pathname. Extracted to a pure module so
 * the path table is unit-testable without rendering the page (mirroring the
 * analysisUrl.ts extraction precedent).
 *
 * Paths are matched EXACTLY after stripping trailing slashes. `/train/foo` and
 * `/train/leaderboardx` are unknown and parse to `null`, which the layout
 * turns into a redirect to Today; the pathname is never rendered or sent to
 * the API.
 */

import type { RulesMode } from '@/lib/trainRules';
import type { ArchiveList } from '@/types/train';

/** The tabs of the Train subnav. */
export type TrainTab = 'today' | 'leaderboard' | 'archive';

export type TrainRoute =
  | { tab: 'today' }
  | { tab: 'leaderboard' }
  | { tab: 'archive'; list: ArchiveList }
  | { tab: 'threat-check' }
  | { tab: 'sparring' }
  | { tab: 'rules'; mode: RulesMode };

/** Canonical path of each tab. Bookmarks, reminders and Umami pageview history
 * all key on these, so they are settled and must not change. */
export const TRAIN_TAB_PATHS: Record<TrainTab, string> = {
  today: '/train',
  leaderboard: '/train/leaderboard',
  archive: '/train/archive',
};

/**
 * The Threat Check drill's route (Phase 282 D-27). It is no tab: the Today card's Start opens
 * it, and its exit returns to Today. Kept as its own path so a reload stays in the drill.
 */
export const THREAT_CHECK_DRILL_PATH = '/train/threat-check';

/** Sparring's setup and game (Phase 288): no tab either, and a reload offers the game again. */
export const SPARRING_PATH = '/train/sparring';

/**
 * A mode's rules, opened from its card (Phase 282 D-35). No tab either: a full page like the
 * drill, so the browser's Back closes it.
 */
export const TRAIN_RULES_PATHS: Record<RulesMode, string> = {
  blunder_check: '/train/rules/blunder-check',
  threat_check: '/train/rules/threat-check',
  sparring: '/train/rules/sparring',
};

/** Path of the Parked list; Mastered is the Archive tab's own path. */
const ARCHIVE_PARKED_PATH = `${TRAIN_TAB_PATHS.archive}/parked`;

/** Returns the route for a pathname, or null for an unknown /train/* path. The retired
 * /train/blunder-check path (Phase 251 D-11) is unknown too, so an old link lands on Today. */
export function parseTrainRoute(pathname: string): TrainRoute | null {
  const path = pathname.replace(/\/+$/, '');
  if (path === TRAIN_TAB_PATHS.today) return { tab: 'today' };
  if (path === TRAIN_TAB_PATHS.leaderboard) return { tab: 'leaderboard' };
  if (path === TRAIN_TAB_PATHS.archive) return { tab: 'archive', list: 'mastered' };
  if (path === ARCHIVE_PARKED_PATH) return { tab: 'archive', list: 'parked' };
  if (path === THREAT_CHECK_DRILL_PATH) return { tab: 'threat-check' };
  if (path === SPARRING_PATH) return { tab: 'sparring' };
  if (path === TRAIN_RULES_PATHS.blunder_check) return { tab: 'rules', mode: 'blunder_check' };
  if (path === TRAIN_RULES_PATHS.threat_check) return { tab: 'rules', mode: 'threat_check' };
  if (path === TRAIN_RULES_PATHS.sparring) return { tab: 'rules', mode: 'sparring' };
  return null;
}

/** Path of one Archive list. Mastered is the canonical `/train/archive`. */
export function buildArchivePath(list: ArchiveList): string {
  return list === 'parked' ? ARCHIVE_PARKED_PATH : TRAIN_TAB_PATHS.archive;
}

/**
 * Highest page a `?page=` value may name. The cap keeps `(page - 1) * 20`
 * inside the backend's offset bound (2^31 - 1), so a hand-typed huge number
 * lands on the over-range path (replace to the last page) instead of a 422.
 */
export const ARCHIVE_PAGE_MAX = 1_000_000;

/** The 1-based page from `?page=`: 1 for null, a non-integer or anything below 1. */
export function parseArchivePage(raw: string | null): number {
  if (raw === null || !/^\d+$/.test(raw)) return 1;
  const page = Number(raw);
  if (page < 1) return 1;
  return Math.min(page, ARCHIVE_PAGE_MAX);
}
