import { createTcSelectionStore, pickMostPopulatedTc } from '@/hooks/tcSelectionStore';
import type { RankedTcStats, TimeControlBucket } from '@/types/endgames';

/**
 * Shared time-control selection for the Endgame Stats tab.
 *
 * The store mechanics (module-level choice, localStorage persistence, validated
 * read, pinned default) live in createTcSelectionStore, shared with the Library
 * Stats tab; this module supplies the Endgame key and the default pick.
 */

export const ENDGAME_STATS_TC_STORAGE_KEY = 'endgame_stats_tc';

/**
 * Default TC: the TC with the most games shown (ranked, plus bot games when
 * included) among TCs at or above the anchor floor (any TC when none is). Ties go
 * to the faster TC. Null when there is no game.
 */
export function pickDefaultTc(tcs: readonly RankedTcStats[]): TimeControlBucket | null {
  return pickMostPopulatedTc(
    tcs,
    (t) => t.anchor_games >= t.anchor_min_games,
    (t) => t.ranked_games + t.bot_games,
  );
}

/**
 * The selected TC plus its setter. `tcs` is the payload's TC list: a
 * stored choice that is not in it is ignored in favour of the default.
 */
export const useEndgameStatsTc = createTcSelectionStore<RankedTcStats>({
  storageKey: ENDGAME_STATS_TC_STORAGE_KEY,
  pickDefault: pickDefaultTc,
});
