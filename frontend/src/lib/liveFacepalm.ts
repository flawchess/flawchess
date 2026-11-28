/**
 * liveFacepalm: the request for the facepalm score of a blunder tried out in an Analysis
 * sideline (Phase 266). Pure, no engine and no network.
 *
 * A stored blunder's score is computed on the server from stored lines and Maia values. A
 * sideline blunder has neither, but the board already holds the same raw inputs: the parent
 * position's best line and Maia curve (seen while the board sat there) and the shown position's
 * line and curve. This module assembles them; the model itself stays on the server
 * (POST /library/facepalm-score), so it has one home.
 */

import { Chess } from 'chess.js';

import type { MoveCurvePoint } from '@/hooks/useMaiaEngine';
import { nearestByElo } from '@/lib/moveQuality';
import type { BlunderTypeLine } from '@/types/blunderCheck';
import type { FacepalmType } from '@/types/library';

/** Body of POST /library/facepalm-score (mirrors backend FacepalmScoreRequest). */
export interface FacepalmScoreRequest {
  /** Full FEN before the move. */
  fen: string;
  played_uci: string;
  /** Engine line of the position before the move, best move first (space-joined UCI). */
  best_pv: string;
  /** Engine line of the position after the move, the opponent's reply first. */
  refutation_pv: string;
  played_prob: number;
  best_prob: number;
  reply_prob: number;
}

/** Response of POST /library/facepalm-score; both null when the blunder is not scorable. */
export interface FacepalmScoreResponse {
  facepalm_score: number | null;
  facepalm_type: FacepalmType | null;
  /** The avatar's four-way wording; null when the swing is too small to name. */
  type_line: BlunderTypeLine | null;
}

/** A sideline blunder's score and type, as the move list, the board and the strip read it. */
export interface LiveFacepalm {
  /** Raw 0..1 score. */
  score: number;
  type: FacepalmType;
  /** What it loses or misses, in the avatar's words ("loses material"); null: not named. */
  typeLine: BlunderTypeLine | null;
}

/** The server caps each line (backend _MAX_PV_LENGTH); the score reads 9 plies, so 24 is ample. */
const MAX_PV_MOVES = 24;

/** UCI promotion letters by the piece letter a SAN promotion names ("e8=Q"). */
const SAN_PROMOTION = /=([QRBN])/;

export interface LiveFacepalmInputs {
  /** FEN before the move. */
  parentFen: string;
  /** FEN after the move (the shown position). */
  childFen: string;
  /** The played move as the tree stores it. */
  played: { san: string; from: string; to: string };
  /** Rank-1 engine line of the parent position (UCI), cached while the board sat there. */
  parentPv: readonly string[] | undefined;
  /** Rank-1 engine line of the shown position (UCI), once its search is complete. */
  childPv: readonly string[] | undefined;
  /** Complete Maia curves of the two positions. */
  parentCurve: MoveCurvePoint[] | undefined;
  childCurve: MoveCurvePoint[] | undefined;
  /** The mover's pinned rating: all three probabilities are read at its nearest rung. */
  pinnedElo: number;
}

/** SAN of a UCI move in `fen`, or null when it is not legal there. */
function sanOfUci(fen: string, uci: string): string | null {
  try {
    const move = new Chess(fen).move({
      from: uci.slice(0, 2),
      to: uci.slice(2, 4),
      ...(uci.length > 4 ? { promotion: uci.slice(4, 5) } : {}),
    });
    return move.san;
  } catch {
    return null;
  }
}

/** Maia's probability of the UCI move `uci` in `fen` at the rung nearest `elo`, or null. */
function maiaProbOfUci(
  curve: MoveCurvePoint[] | undefined,
  elo: number,
  fen: string,
  uci: string | undefined,
): number | null {
  if (curve === undefined || uci === undefined) return null;
  const san = sanOfUci(fen, uci);
  if (san === null) return null;
  return nearestByElo(curve, elo)?.moveProbabilities[san] ?? null;
}

/**
 * The request for one sideline blunder, or null while an input is still missing (a line the
 * engine has not finished, a Maia curve that is not complete, Maia switched off).
 */
export function buildLiveFacepalmRequest(inputs: LiveFacepalmInputs): FacepalmScoreRequest | null {
  const { parentFen, childFen, played, parentPv, childPv, parentCurve, childCurve, pinnedElo } = inputs;
  if (parentPv === undefined || parentPv.length === 0) return null;
  if (childPv === undefined || childPv.length === 0) return null;
  if (parentCurve === undefined) return null;
  const playedProb = nearestByElo(parentCurve, pinnedElo)?.moveProbabilities[played.san] ?? null;
  const bestProb = maiaProbOfUci(parentCurve, pinnedElo, parentFen, parentPv[0]);
  // The reply is read at the BLUNDERER's rating, as on the server (the opponent is assumed to
  // play at the same level).
  const replyProb = maiaProbOfUci(childCurve, pinnedElo, childFen, childPv[0]);
  if (playedProb === null || bestProb === null || replyProb === null) return null;
  const promotion = SAN_PROMOTION.exec(played.san)?.[1]?.toLowerCase() ?? '';
  return {
    fen: parentFen,
    played_uci: `${played.from}${played.to}${promotion}`,
    best_pv: parentPv.slice(0, MAX_PV_MOVES).join(' '),
    refutation_pv: childPv.slice(0, MAX_PV_MOVES).join(' '),
    played_prob: playedProb,
    best_prob: bestProb,
    reply_prob: replyProb,
  };
}
