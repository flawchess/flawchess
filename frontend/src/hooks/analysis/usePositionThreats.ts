/**
 * usePositionThreats — the Threat Check grader's threats at the analysis-board position
 * (Phase 273 D-68, SEED-261208-r4k, the admin-only "Threat arrows" setting).
 *
 * Each new position costs the server two engine searches and the material search (up to ~2 s),
 * so a request goes out only once the board has rested on a position for
 * THREAT_ARROWS_SETTLE_MS; holding an arrow key fires none for the positions passed over.
 * A result is only returned for the position on the board: while the board moves on, or the
 * new position's answer is pending, the lists are empty, so no arrow of another position is
 * ever drawn. Answers are kept per position (FEN without the move clocks) for the session.
 *
 * Two lists (D-70): the drill's key (the biggest threat, every accepted arrow) and the smaller
 * threats beside it (a capture that pays, below the material tier), which the board draws
 * thinner.
 */

import { useQuery } from '@tanstack/react-query';
import { threatCheckApi } from '@/api/client';
import { useDebounce } from '@/hooks/useDebounce';

/**
 * How long the board rests on a position before its threats are requested. Short, since the server
 * answer dominates the wait; key auto-repeat (~30 ms) still skips the positions it passes over.
 */
export const THREAT_ARROWS_SETTLE_MS = 150;
/** Cached answers are kept this long after their last use; a position's threats never change. */
const THREAT_ARROWS_GC_MS = 30 * 60 * 1000;
/** FEN fields that decide a threat: placement, side to move, castling, en passant. */
const FEN_POSITION_FIELDS = 4;

export interface PositionThreats {
  /** The drill's key, as UCI moves. */
  threats: readonly string[];
  /** Smaller threats beside the key, as UCI moves. */
  smaller: readonly string[];
}

/**
 * The answers that mean "no arrows for this position", not a bug (Phase 282 D-24): 409 while one
 * of the user's Threat Check questions is on the clock, 422 for a position the grader refuses
 * (game over, no legal null move), 503 without an engine. They draw nothing and stay out of
 * Sentry (`lib/queryClient.ts`); any other failure is still reported.
 */
export const EXPECTED_THREAT_ARROW_STATUSES: readonly number[] = [409, 422, 503];

const NO_THREATS: PositionThreats = { threats: [], smaller: [] };

/** The FEN without the half-move clock and move number, which change nothing about a threat. */
export function threatPositionKey(fen: string): string {
  return fen.split(' ').slice(0, FEN_POSITION_FIELDS).join(' ');
}

export function usePositionThreats(fen: string, enabled: boolean): PositionThreats {
  const settledFen = useDebounce(fen, THREAT_ARROWS_SETTLE_MS);
  const settled = threatPositionKey(settledFen) === threatPositionKey(fen);
  const query = useQuery({
    queryKey: ['position-threats', threatPositionKey(settledFen)],
    queryFn: ({ signal }) => threatCheckApi.getPositionThreats(settledFen, signal),
    enabled: enabled && settled,
    staleTime: Infinity,
    gcTime: THREAT_ARROWS_GC_MS,
    // A failure is an engine outage (503): retrying would double a 2 s search for nothing.
    retry: false,
    // Bug fix (273 close review, D-24): a failed query has no data, so it counts as stale and
    // was asked again on every return to the tab (and on reconnect), each time for the same
    // expected error and another Sentry event.
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    meta: { expectedErrorStatuses: EXPECTED_THREAT_ARROW_STATUSES },
  });
  if (!enabled || !settled || query.data === undefined) return NO_THREATS;
  // The query's own object: stable between renders, so the arrow memos downstream hold.
  return query.data;
}
