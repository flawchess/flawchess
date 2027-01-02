/**
 * Stored plies and list positions of a game's moves.
 *
 * The API numbers the first move 0 when White makes it and 1 when Black does, so an even
 * stored ply is always White's (Phase 293, D-18). Everything on a page addresses moves by
 * their place in `moves` / the board's main line instead. The two are the same for every game
 * from the standard start and differ by one when Black moved first.
 *
 * Game data is converted once, where it arrives (`toListPlies` in the API client). Stored
 * plies only come back into play at the edges: `?ply=` links and the tactic-lines endpoint
 * (`storedPly` / `listPly`). Colors and move numbers come from `startPly`, which follows the
 * start position and so can't be read off a list position alone.
 */

import type { GameFlawCard } from '@/types/library';

const FEN_SIDE_FIELD = 1;
const FEN_FULLMOVE_FIELD = 5;

/**
 * Plies played before a position, from the FEN's side to move and move number. Even means
 * White is to move. 0 without a (full) FEN, which is the standard start.
 */
export function plyFromFen(fen: string | null | undefined): number {
  if (!fen) return 0;
  const parts = fen.split(' ');
  const side = parts[FEN_SIDE_FIELD];
  const fullmove = parts[FEN_FULLMOVE_FIELD];
  if (side === undefined || fullmove === undefined) return 0;
  const ply = (Number(fullmove) - 1) * 2 + (side === 'b' ? 1 : 0);
  return Number.isNaN(ply) ? 0 : ply;
}

type PlyFields = Pick<
  GameFlawCard,
  'first_ply' | 'eval_series' | 'flaw_markers' | 'phase_transitions'
>;

/**
 * The card with its plies turned into list positions. `first_ply` stays the stored ply of the
 * first move. It comes from the server and not from the start position, because a Black-to-move
 * game imported before Phase 293 is numbered from 0 until it is repaired, and not from the eval
 * series, which a game that is not analysed yet does not have.
 */
export function toListPlies<T extends PlyFields>(card: T): T & { first_ply: number } {
  const firstPly = card.first_ply ?? 0;
  if (firstPly === 0) return { ...card, first_ply: 0 };
  const shift = (ply: number | null): number | null => (ply === null ? null : ply - firstPly);
  return {
    ...card,
    first_ply: firstPly,
    eval_series: card.eval_series?.map((p) => ({ ...p, ply: p.ply - firstPly })) ?? null,
    flaw_markers: card.flaw_markers?.map((m) => ({ ...m, ply: m.ply - firstPly })) ?? null,
    phase_transitions: card.phase_transitions
      ? {
          middlegame_ply: shift(card.phase_transitions.middlegame_ply),
          endgame_ply: shift(card.phase_transitions.endgame_ply),
        }
      : null,
  };
}

type FirstPly = Pick<GameFlawCard, 'first_ply'> | null | undefined;

/** The stored ply of the move at `index`, for links and endpoints that take one. */
export function storedPly(game: FirstPly, index: number): number {
  return index + (game?.first_ply ?? 0);
}

/** The list position of a stored ply, e.g. from `?ply=`. Never below the first move. */
export function listPly(game: FirstPly, ply: number): number {
  return Math.max(0, ply - (game?.first_ply ?? 0));
}
