/**
 * Last-used section, the landing page of a returning registered account.
 *
 * `/` used to send every registered account with games to the games library.
 * In the 2026-12 landing analysis (Umami, 30 days) that page was a pass-through
 * for about half of them: Train was the first real destination in 43% of those
 * visits, after a median of under 6 seconds on the games list, while a similar
 * share of users never opened Train from there. So `HomePage` lands each account
 * on the section it used last instead of picking one page for everyone.
 *
 * Stored per browser in localStorage as a section key, never as a path, so a
 * stale or tampered value can only resolve to one of the paths below.
 */

export const LAST_SECTION_STORAGE_KEY = 'last_section';

/**
 * The sections that can be a landing page, with the path each one lands on.
 * /analysis is absent on purpose: it is a detail view opened from a game, and
 * landing on it without that game would open an empty board. A visit there
 * keeps the section the user came from.
 */
const SECTION_LANDING_PATHS = {
  library: '/library/games',
  train: '/train',
  bots: '/bots',
  openings: '/openings',
  endgames: '/endgames',
} as const;

type LandingSection = keyof typeof SECTION_LANDING_PATHS;

const DEFAULT_LANDING_PATH: string = SECTION_LANDING_PATHS.library;

function isLandingSection(value: string | null | undefined): value is LandingSection {
  return value != null && Object.hasOwn(SECTION_LANDING_PATHS, value);
}

/** The landing section a pathname belongs to, or null for any other page. */
function sectionForPath(pathname: string): LandingSection | null {
  const firstSegment = pathname.split('/')[1];
  return isLandingSection(firstSegment) ? firstSegment : null;
}

/** Records the section of `pathname`; pages outside the landing sections change nothing. */
export function rememberLastSection(pathname: string): void {
  const section = sectionForPath(pathname);
  if (section === null) return;
  try {
    localStorage.setItem(LAST_SECTION_STORAGE_KEY, section);
  } catch {
    // Storage blocked (private mode, site-data settings): the default landing applies.
  }
}

/** Landing path of the last-used section, or the games library when none is stored. */
export function lastSectionLandingPath(): string {
  try {
    const stored = localStorage.getItem(LAST_SECTION_STORAGE_KEY);
    return isLandingSection(stored) ? SECTION_LANDING_PATHS[stored] : DEFAULT_LANDING_PATH;
  } catch {
    return DEFAULT_LANDING_PATH;
  }
}
