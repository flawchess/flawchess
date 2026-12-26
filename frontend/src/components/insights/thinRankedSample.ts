import type { RankedTcStats, TimeControlBucket } from '@/types/endgames';

/**
 * Ranked games a user needs in at least one time control before the insights say anything
 * useful. The same floor as the rating anchor (backend MEDIAN_ANCHOR_MIN_GAMES): below it no
 * metric has a percentile, and the reports were filler ("+0% across 3 games").
 */
export const MIN_RANKED_GAMES_FOR_INSIGHTS = 30;

/** The user's largest ranked sample, too small for a report. `tc` is null without any game. */
export interface ThinRankedSample {
  rankedGames: number;
  tc: TimeControlBucket | null;
}

/**
 * Null when some time control has enough ranked games. Bot games never count: the report
 * compares with peers, and a bot is as strong as the user picked it.
 */
export function findThinRankedSample(tcs: readonly RankedTcStats[]): ThinRankedSample | null {
  let best: ThinRankedSample = { rankedGames: 0, tc: null };
  for (const { tc, ranked_games: rankedGames } of tcs) {
    if (rankedGames > best.rankedGames) best = { rankedGames, tc };
  }
  return best.rankedGames >= MIN_RANKED_GAMES_FOR_INSIGHTS ? null : best;
}
