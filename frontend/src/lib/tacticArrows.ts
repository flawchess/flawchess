/**
 * tacticArrows — shared board-arrow builders for the /analysis page.
 *
 * `buildPvArrow` drives the depth-countdown overlay arrow shown while navigating a
 * tactic PV sideline in game mode; `buildTacticResolvedMarker` closes that countdown
 * with a check mark on the position the tactic resolves in.
 *
 * `buildFlawPlyFacts` and `withAllowedReplyLabel` put the same depth numbers on the board
 * BEFORE a line is opened, on the flawed move itself.
 */

import type { BoardArrow, SquareMarker } from '@/components/board/ChessBoard';
import { uciToSquares } from '@/lib/sanToSquares';
import { tacticDepthBadge } from '@/lib/tacticComparisonMeta';
import type { TacticDepthOrientation } from '@/lib/tacticDepth';
import type { EvalPoint, FlawMarker } from '@/types/library';
import {
  PAYOFF_MOVE_ARROW,
  TAC_MISSED_ARROW,
  TAC_MISSED_PAYOFF_ARROW,
  TAC_ALLOWED_ARROW,
  TAC_MISSED_LABEL,
  TAC_ALLOWED_LABEL,
} from '@/lib/theme';

/** Arrow stroke width — matches the analysis-board overlay arrows. */
const ARROW_WIDTH = 0.5;

/** Line arrow per orientation: the countdown / plain color and the receding payoff color. */
const LINE_ARROW: Record<TacticDepthOrientation, { line: string; payoff: string; label: string }> = {
  missed: { line: TAC_MISSED_ARROW, payoff: TAC_MISSED_PAYOFF_ARROW, label: TAC_MISSED_LABEL },
  allowed: { line: TAC_ALLOWED_ARROW, payoff: PAYOFF_MOVE_ARROW, label: TAC_ALLOWED_LABEL },
};

/**
 * Build the single engine-PV arrow for a move of an opened Best / Punish line.
 *
 * The arrow always takes the line's orientation color, green for a Best (missed) line and
 * the Stockfish blue for a Punish (allowed) line, so it matches the line's button and the
 * orientation-colored sideline move list (Phase 276 D-03, D-12). The depth number alone
 * marks a tactic:
 * - `displayDepth` set: a countdown arrow up to and including the punchline (depth 1),
 *   labelled with the depth.
 * - `displayDepth` null: a line without a visible motif, the same arrow with no label.
 * - `isPayoff`: the move after the tactic resolves, no label and the lighter payoff
 *   variant of the same color.
 */
export function buildPvArrow(
  lastMove: { from: string; to: string } | null,
  displayDepth: number | null,
  isPayoff: boolean,
  orientation: TacticDepthOrientation,
): BoardArrow[] {
  if (!lastMove) return [];
  const colors = LINE_ARROW[orientation];
  const labelled = !isPayoff && displayDepth != null;
  return [
    {
      startSquare: lastMove.from,
      endSquare: lastMove.to,
      color: isPayoff ? colors.payoff : colors.line,
      width: ARROW_WIDTH,
      label: labelled ? String(displayDepth) : undefined,
      labelColor: labelled ? colors.label : undefined,
    },
  ];
}

/**
 * The end of the depth countdown: once the punchline has been played, its target square
 * carries a check icon in the countdown's top-left label slot and orientation label color,
 * so the sequence reads ..., 2, 1, ✓. Label-only (no corner badge), so it sits beside any
 * severity or move-quality badge on the same square.
 */
export function buildTacticResolvedMarker(
  square: string,
  orientation: TacticDepthOrientation,
): SquareMarker {
  return {
    square,
    labelIcon: 'check',
    labelColor: orientation === 'missed' ? TAC_MISSED_LABEL : TAC_ALLOWED_LABEL,
  };
}

/** What the stored game knows about one flawed move, for the arrows drawn on it. */
export interface FlawPlyFacts {
  /** Engine best move (UCI) from the position BEFORE the flawed move: `best_move[ply]`. */
  shouldHavePlayed: string | null;
  /** Engine best move (UCI) from the position AFTER it, the opponent's reply: `best_move[ply + 1]`. */
  reply: string | null;
  /** Depth number of the missed tactic as the strip prints it ("in 2"); null without a visible one. */
  missedDepthLabel: string | null;
  /** Depth number of the allowed tactic; null without a visible one. */
  allowedDepthLabel: string | null;
}

/**
 * Per flawed ply (both players, inaccuracies included): the two stored engine moves and
 * the two tactic depth numbers. The depth labels go through `tacticDepthBadge`, the same
 * guard as the strip's "missed fork in 2" text and the miniboards, so a number never
 * shows without its tactic being named; `anchored = false` as everywhere on the
 * navigable analysis board.
 *
 * The recurring off-by-one: `best_move[k]` is the best move from the position move k was
 * played in (should-have-played, no shift); the reply to move k is `best_move[k + 1]`.
 */
export function buildFlawPlyFacts(
  evalSeries: readonly EvalPoint[] | null | undefined,
  flawMarkers: readonly FlawMarker[] | null | undefined,
): Map<number, FlawPlyFacts> {
  const bestMoveByPly = new Map<number, string>();
  for (const point of evalSeries ?? []) {
    if (point.best_move) bestMoveByPly.set(point.ply, point.best_move);
  }
  const byPly = new Map<number, FlawPlyFacts>();
  for (const marker of flawMarkers ?? []) {
    byPly.set(marker.ply, {
      shouldHavePlayed: bestMoveByPly.get(marker.ply) ?? null,
      reply: bestMoveByPly.get(marker.ply + 1) ?? null,
      missedDepthLabel: tacticDepthBadge(marker.missed_tactic_motif, marker.missed_tactic_depth, 'missed', false),
      allowedDepthLabel: tacticDepthBadge(marker.allowed_tactic_motif, marker.allowed_tactic_depth, 'allowed', false),
    });
  }
  return byPly;
}

/** layerKey of the stand-alone reply arrow, drawn only when no Stockfish arrow shows the reply. */
export const ALLOWED_REPLY_LAYER_KEY = 'allowed-reply';

/**
 * Put an allowed tactic's depth number on the opponent's stored reply, before the Punish
 * line is opened. When a drawn Stockfish arrow (`sf-*`) already points at the reply, it
 * takes the label; otherwise (Stockfish off, zero arrows, no line yet, or a live top move
 * that differs from the stored one) the reply gets its own blue arrow, so the counter
 * never depends on what the live search happens to show. Returns `arrows` itself when
 * there is nothing to label.
 */
export function withAllowedReplyLabel(
  arrows: BoardArrow[],
  facts: FlawPlyFacts | undefined,
  stockfishLayerPrefix: string,
): BoardArrow[] {
  const label = facts?.allowedDepthLabel ?? null;
  const reply = uciToSquares(facts?.reply ?? null);
  if (label === null || reply === null) return arrows;
  const labelled = { label, labelColor: TAC_ALLOWED_LABEL };
  const onReply = (arrow: BoardArrow): boolean =>
    arrow.layerKey?.startsWith(stockfishLayerPrefix) === true &&
    arrow.startSquare === reply.from &&
    arrow.endSquare === reply.to;
  if (arrows.some(onReply)) {
    return arrows.map((arrow) => (onReply(arrow) ? { ...arrow, ...labelled } : arrow));
  }
  return [
    ...arrows,
    {
      startSquare: reply.from,
      endSquare: reply.to,
      color: TAC_ALLOWED_ARROW,
      width: ARROW_WIDTH,
      layerKey: ALLOWED_REPLY_LAYER_KEY,
      ...labelled,
    },
  ];
}
