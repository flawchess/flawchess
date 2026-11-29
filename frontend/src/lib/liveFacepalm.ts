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

/**
 * Plies of the best line the server's material walk reads (odd depths 1, 3, 5, 7, 9, backend
 * line_material). A partial line shorter than this is not kept as a best line.
 */
const BEST_LINE_PLIES_READ = 9;

/**
 * Search depth from which a still-running search's rank-1 line may serve as the best line of a
 * move played from that position. Reached well inside the 1.5 s search, so a blunder played
 * before the parent's search finishes still gets a score. Below it the line can be one move
 * long, which leaves the score unscored or reads a missed win as zero (266 D-12).
 */
const MIN_PARTIAL_BEST_LINE_DEPTH = 12;

/** A position's rank-1 engine line as kept for the moves played from it. */
export interface BestLineCandidate {
  moves: readonly string[];
  depth: number;
  /** True once the search has finished: such a line always wins over a partial one. */
  finished: boolean;
}

/**
 * The shown position's rank-1 line as a future best line, or undefined when it is not usable yet.
 * A finished search's line is always usable; a running search's only from
 * MIN_PARTIAL_BEST_LINE_DEPTH and with the plies the material walk reads (a mate line may be
 * shorter, since the game ends inside it).
 */
export function bestLineCandidate(
  line: { moves: readonly string[]; depth: number; evalMate: number | null } | undefined,
  finished: boolean,
): BestLineCandidate | undefined {
  if (line === undefined || line.moves.length === 0) return undefined;
  if (finished) return { moves: line.moves, depth: line.depth, finished: true };
  if (line.depth < MIN_PARTIAL_BEST_LINE_DEPTH) return undefined;
  if (line.moves.length < BEST_LINE_PLIES_READ && line.evalMate === null) return undefined;
  return { moves: line.moves, depth: line.depth, finished: false };
}

/** True when `next` should replace the kept line `kept` (finished first, then the deeper one). */
export function isBetterBestLine(next: BestLineCandidate, kept: BestLineCandidate | undefined): boolean {
  if (kept === undefined || next.finished) return true;
  return !kept.finished && next.depth >= kept.depth;
}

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
  /** Maia curves of the two positions; a partial ladder works once it has a rung near the rating. */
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

/**
 * Farthest a Maia rung may sit from the mover's rating to be read for the score: half the coarse
 * pass's 200-Elo stride (useMaiaEngine), so a partial ladder qualifies once its coarse pass has
 * landed, and a complete one (100-Elo steps) always does.
 */
const MAX_RUNG_DISTANCE_ELO = 100;

/**
 * The rung nearest `elo` when it lies within MAX_RUNG_DISTANCE_ELO, else undefined. The curve may
 * be a partial ladder (a position left before Maia finished it), so the nearest rung can be far.
 */
function rungNear(curve: MoveCurvePoint[], elo: number): MoveCurvePoint | undefined {
  const rung = nearestByElo(curve, elo);
  return rung !== undefined && Math.abs(rung.elo - elo) <= MAX_RUNG_DISTANCE_ELO ? rung : undefined;
}

/** Maia's probability of the UCI move `uci` in `fen` at the rung near `elo`, or null. */
function maiaProbOfUci(
  curve: MoveCurvePoint[] | undefined,
  elo: number,
  fen: string,
  uci: string | undefined,
): number | null {
  if (curve === undefined || uci === undefined) return null;
  const san = sanOfUci(fen, uci);
  if (san === null) return null;
  return rungNear(curve, elo)?.moveProbabilities[san] ?? null;
}

/**
 * The request for one sideline blunder, or null while an input is still missing (a line the
 * engine has not reached, a Maia curve without a rung near the rating yet, Maia switched off).
 */
export function buildLiveFacepalmRequest(inputs: LiveFacepalmInputs): FacepalmScoreRequest | null {
  const { parentFen, childFen, played, parentPv, childPv, parentCurve, childCurve, pinnedElo } = inputs;
  if (parentPv === undefined || parentPv.length === 0) return null;
  if (childPv === undefined || childPv.length === 0) return null;
  if (parentCurve === undefined) return null;
  const playedProb = rungNear(parentCurve, pinnedElo)?.moveProbabilities[played.san] ?? null;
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
