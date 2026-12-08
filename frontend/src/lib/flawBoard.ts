import type { SquareMarker } from '@/components/board/boardMarkers';
import { uciToSquares } from '@/lib/sanToSquares';
import { tacticDepthBadge } from '@/lib/tacticComparisonMeta';
import {
  MOVE_HIGHLIGHT_SEVERITY,
  TAC_ALLOWED_ARROW,
  TAC_ALLOWED_LABEL,
  TAC_MISSED_ARROW,
  TAC_MISSED_LABEL,
} from '@/lib/theme';
import type { FlawSeverity } from '@/types/library';

export interface FlawBoardArrow {
  from: string;
  to: string;
  color: string;
  label?: string;
  labelColor?: string;
}

/** What a flaw card's miniboard draws. */
export interface FlawBoard {
  fen: string;
  arrows: FlawBoardArrow[] | undefined;
  lastMove?: { from: string; to: string };
  lastMoveColor?: string;
  squareMarkers?: SquareMarker[];
}

/** The fields a flaw card draws its board from, whatever API row it reads them off. */
export interface FlawBoardInput {
  /** The board before the move: the fallback when the move could not be replayed. */
  fenBefore: string | null;
  /** The board after the move; null when it could not be replayed. */
  fenAfter: string | null;
  /** The played move (UCI). */
  moveUci: string | null;
  /** The engine's best move from the board before the move (UCI). */
  bestMove: string | null;
  /** The opponent's best reply to the played move (UCI). */
  replyMove: string | null;
  /** Null when the move is no longer classified as a flaw (an evicted Train puzzle). */
  severity: FlawSeverity | null;
  /** A facepalm blunder reads "???" instead of "??". */
  facepalm: boolean;
  missedTacticMotif: string | null;
  missedTacticDepth: number | null;
  allowedTacticMotif: string | null;
  allowedTacticDepth: number | null;
}

/**
 * A flaw card's board: the position AFTER the flawed move, as the Games card and the analysis
 * board show a flaw (Phase 277 D-01, D-02), so the card is a thumbnail of what Analyze opens.
 * The Flaw card (Flaws tab) and the Train Archive card (Phase 279) both draw it.
 *
 * - The played move is a from/to tint in its severity color, with the severity badge on the
 *   target square ("???" on a facepalm blunder). No arrow for it.
 * - Green arrow: the move that should have been played, with the missed tactic's depth. It
 *   is drawn on the squares of the position before the move, so it can start on the square
 *   the played piece just left.
 * - Blue arrow: the opponent's best reply, with the allowed tactic's depth.
 *
 * Arrow colors follow the arrow's role, never tactic presence; the depth number alone marks a
 * tactic (Phase 276 D-03). Both depths are on the one display scale (stored depth + 1).
 *
 * Fallbacks:
 * - No severity (an evicted Train puzzle, Phase 279 D-07): the board after the move with the
 *   move in the plain last-move tint, no badge and no arrows, since it is no flaw any more.
 * - No board after the move (Phase 277 D-07): the board before it with the green arrow only,
 *   which is legal there; no tint, no badge, no reply. Null without that board either.
 */
export function buildFlawBoard(input: FlawBoardInput): FlawBoard | null {
  const played = input.fenAfter != null ? uciToSquares(input.moveUci) : null;
  if (input.severity === null) {
    if (input.fenAfter == null) return null;
    return { fen: input.fenAfter, arrows: undefined, lastMove: played ?? undefined };
  }
  const best = uciToSquares(input.bestMove);
  // Shared resolver: the family guard makes sure a family-less motif (self-interference,
  // clearance), whose chip renders nothing, never paints a bare depth number either.
  const missedDepth = tacticDepthBadge(input.missedTacticMotif, input.missedTacticDepth);
  const allowedDepth = tacticDepthBadge(input.allowedTacticMotif, input.allowedTacticDepth);
  // Nothing to point at when the stored best move is the played move itself. Compared as
  // whole UCI strings: with the squares alone an underpromotion (e7e8n) counted as the
  // best move (e7e8q), and its green arrow and missed depth number were dropped.
  const bestIsPlayed = played != null && input.bestMove != null && input.bestMove === input.moveUci;
  const bestArrow: FlawBoardArrow[] =
    best != null && !bestIsPlayed
      ? [{ ...best, color: TAC_MISSED_ARROW, label: missedDepth ?? undefined, labelColor: TAC_MISSED_LABEL }]
      : [];
  if (input.fenAfter == null || played == null) {
    if (input.fenBefore == null) return null;
    return { fen: input.fenBefore, arrows: bestArrow.length > 0 ? bestArrow : undefined };
  }
  const reply = uciToSquares(input.replyMove);
  const replyArrow: FlawBoardArrow[] =
    reply != null
      ? [{ ...reply, color: TAC_ALLOWED_ARROW, label: allowedDepth ?? undefined, labelColor: TAC_ALLOWED_LABEL }]
      : [];
  const arrows = [...replyArrow, ...bestArrow];
  return {
    fen: input.fenAfter,
    arrows: arrows.length > 0 ? arrows : undefined,
    lastMove: played,
    lastMoveColor: MOVE_HIGHLIGHT_SEVERITY[input.severity],
    squareMarkers: [
      {
        square: played.to,
        severity: input.severity,
        ...(input.facepalm ? { facepalm: true } : {}),
      },
    ],
  };
}
