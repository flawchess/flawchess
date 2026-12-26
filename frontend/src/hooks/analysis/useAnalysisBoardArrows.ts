/**
 * useAnalysisBoardArrows — the board-overlay derivation cluster of `Analysis()`.
 *
 * Owns every `BoardArrow[]`/`SquareMarker[]` value the `<ChessBoard>` render
 * consumes: the PV-sideline tactic overlay, the move-quality hover preview,
 * the translucent next-move arrow, the green should-have-played arrow on a flawed
 * main-line move, the two live-engine arrow layers (each drawing
 * its own settings-driven count of arrows), and the
 * square-marker/last-move-tint derivation (severity > gem/great > best/good >
 * book precedence, plus the end-of-game badges on the kings). WHY a separate hook: this is a pure transform of
 * already-computed board/engine/gem state (no state/effects of its own beyond
 * `useMemo`), the same shape as `useLiveMoveFlaw.ts`.
 *
 * Ownership boundary: this hook calls no engine hook of its own — the
 * FlawChess ranked lines and the reconciled Stockfish ranking
 * (`stockfishArrowLines`, the same list that feeds the Stockfish card) are
 * already-resolved results threaded in as options, exactly like
 * `useAnalysisEngineLines.ts`'s `engine`/`flawChessEngine`/`grading` fields.
 * `resolveMarkerFor` (from `useAnalysisGemMarkers`) and `storedBestGoodByPly`
 * (held in `Analysis.tsx`) arrive as options too.
 *
 * `forkPlyForOrientation` is imported from `lib/analysisTactics.ts` (a lib
 * module, not a page module, so "hooks must not depend on page-level modules"
 * does not apply) rather than copied here, so the fork-ply rule cannot drift.
 *
 * The Stockfish arrows (never the FlawChess ones)
 * are graded by `lib/engineArrowGrades` in ONE pass (`stockfishGrades`) once the
 * lines are deep enough: ranks 1+ take a proportional alpha, and a drawn arrow whose
 * move is an inaccuracy or worse gets that severity badge on its target square (best and
 * good moves get none: they are the expected case for an engine line).
 * The badges merge UNDER the existing square markers (they never displace one)
 * and follow the arrows actually drawn: none while the move-quality hover or the
 * PV-sideline overlay replaces the engine arrows.
 *
 * The PV-sideline overlay always draws its arrow in the line's orientation color (green
 * Best, blue Punish). The numbered countdown and the move-list tint only appear for lines
 * with a visible tactic motif, either side's (`focusedLineHasMotif`).
 */

import { useMemo } from 'react';
import { Chess } from 'chess.js';
import type { BoardArrow, SquareMarker } from '@/components/board/ChessBoard';
import type { NodeId, MoveNode } from '@/hooks/useAnalysisBoard';
import type { RankedLine } from '@/lib/engine/types';
import type { PvLine } from '@/hooks/uciParser';
import type { HoveredQualityMove } from '@/components/analysis/MaiaMoveQualityBar';
import type { EvalPoint, FlawMarker, TacticLinesResponse } from '@/types/library';
import { toDisplayDepth } from '@/lib/tacticDepth';
import {
  buildFlawPlyFacts,
  buildPvArrow,
  buildTacticResolvedMarker,
  withAllowedReplyLabel,
} from '@/lib/tacticArrows';
import { positionGameEnd, storedGameEnd, withGameEndMarkers, type StoredGameResult } from '@/lib/gameEnd';
import { uciToSquares } from '@/lib/sanToSquares';
import { SMALLER_THREAT_ARROW_WIDTH } from '@/lib/trainArrows';
import {
  buildRankedEngineBadges,
  gradeEngineLines,
  mergeEngineBadges,
  stockfishSecondaryArrowColor,
  flawChessSecondaryAlphas,
  flawChessSecondaryArrowColor,
  type EngineLineGrade,
} from '@/lib/engineArrowGrades';
import { forkPlyForOrientation, type TacticRef } from '@/lib/analysisTactics';
import {
  TAC_MISSED,
  TAC_ALLOWED,
  TAC_MISSED_LABEL,
  TAC_MISSED_ARROW,
  FLAWCHESS_ENGINE_ARROW,
  BEST_MOVE_ARROW,
  NEXT_MOVE_ARROW,
  ANALYSIS_THREAT_ARROW,
  THREAT_CHECK_ARROW_DRAWN_WRONG,
  MOVE_HIGHLIGHT_GEM,
  MOVE_HIGHLIGHT_GREAT,
} from '@/lib/theme';

// Arrow-width tuning constants (0-1 normalized, 0 = thinnest, 1 = thickest).
// This hook is their sole reader after this extraction, so they move with the
// cluster rather than staying behind as an orphaned import.
const QUALITY_HOVER_ARROW_WIDTH = 0.6;
// Shared by the white next-move arrow and the green should-have-played arrow: both are thin
// annotations of the game beside the wider engine arrows (owner, 2026-12-06).
const GAME_MOVE_ARROW_WIDTH = 0.18;
/** layerKey of the should-have-played arrow, so it never collapses into another arrow in the board's dedupe. */
export const SHOULD_HAVE_PLAYED_LAYER_KEY = 'should-have-played';
// Each live-engine overlay keeps its engine's width for EVERY rank: rank 2..N
// differ from rank 1 only by the engine's translucent color. How many arrows an
// engine draws is the settings-driven `fcArrowCount` / `sfArrowCount` option.
const FLAWCHESS_ENGINE_ARROW_WIDTH = 1.0;
const STOCKFISH_ENGINE_ARROW_WIDTH = 0.5;
// The threat arrows (D-68) are as wide as the Stockfish ones: a debugging view that must read at once.
const THREAT_ARROW_WIDTH = 0.5;
// layerKeys of the threat arrows: the drill's key and the smaller threats beside it (D-70).
const THREAT_LAYER_KEY = 'threat';
const SMALLER_THREAT_LAYER_KEY = 'threat-smaller';
const WRONG_THREAT_LAYER_KEY = 'threat-wrong';

interface EngineArrowStyle {
  /** Solid color of the rank-1 (primary) arrow. */
  primaryColor: string;
  width: number;
  /** layerKey prefix: `${prefix}-${rank index}`. */
  prefix: 'fc' | 'sf';
}

const FLAWCHESS_ARROW_STYLE: EngineArrowStyle = {
  primaryColor: FLAWCHESS_ENGINE_ARROW,
  width: FLAWCHESS_ENGINE_ARROW_WIDTH,
  prefix: 'fc',
};

const STOCKFISH_ARROW_STYLE: EngineArrowStyle = {
  primaryColor: BEST_MOVE_ARROW,
  width: STOCKFISH_ENGINE_ARROW_WIDTH,
  prefix: 'sf',
};

/**
 * Pushes up to `count` arrows for one engine into `out`, rank k reading
 * `rootMoves[k]` (each rank names its own move, so ranks 2..N are distinct
 * and match the card order). Iterates from the lowest rank down to 0 so the
 * primary is pushed LAST and paints on top within its width tier
 * (ChessBoard's width sort keeps input order for equal keys).
 * A count of 0 draws nothing for the engine (its card is unaffected).
 * `secondaryColors` (aligned with `rootMoves`) colors ranks 1+: each engine's graded
 * translucent color.
 */
function pushEngineArrows(
  out: BoardArrow[],
  rootMoves: ReadonlyArray<string | null>,
  count: number,
  style: EngineArrowStyle,
  secondaryColors: ReadonlyArray<string>,
): void {
  for (let i = Math.min(count, rootMoves.length) - 1; i >= 0; i--) {
    const squares = uciToSquares(rootMoves[i] ?? null);
    if (!squares) continue;
    out.push({
      startSquare: squares.from,
      endSquare: squares.to,
      color: i === 0 ? style.primaryColor : (secondaryColors[i] ?? style.primaryColor),
      width: style.width,
      layerKey: `${style.prefix}-${i}`,
    });
  }
}

/**
 * Named seam (CLAUDE.md: extract one named predicate/helper, not five
 * one-line helpers) that keeps `boardSquareMarkers` under the enforced
 * complexity-15 limit. Sticky gem/great marker append — see that memo's own
 * comment for the precedence rule this implements:
 * yields to any existing severity marker already on the square.
 */
function appendGemGreatMarker(
  base: SquareMarker[],
  markerHere: { tier: 'gem' | 'great' } | null,
  lastMove: { from: string; to: string } | null,
): SquareMarker[] {
  if (markerHere === null || lastMove == null) return base; // non-null resolution = confirmed gem/great
  if (base.some((m) => m.square === lastMove.to && m.severity != null)) return base;
  return [
    ...base,
    markerHere.tier === 'great' ? { square: lastMove.to, great: true } : { square: lastMove.to, gem: true },
  ];
}

/**
 * Best/good marker append — the same defensive precedence
 * `appendGemGreatMarker` uses (yields to any existing severity/gem/great
 * marker on the square), appended only for the current MAINLINE ply.
 */
function appendBestGoodMarker(
  withMarker: SquareMarker[],
  bestGoodTier: 'best' | 'good' | undefined,
  lastMove: { from: string; to: string } | null,
): SquareMarker[] {
  if (bestGoodTier == null || lastMove == null) return withMarker;
  if (
    withMarker.some(
      (m) => m.square === lastMove.to && (m.severity != null || m.gem === true || m.great === true),
    )
  ) {
    return withMarker;
  }
  return [
    ...withMarker,
    bestGoodTier === 'best' ? { square: lastMove.to, best: true } : { square: lastMove.to, good: true },
  ];
}

/**
 * Book marker append — LOWEST precedence in
 * severity > gem/great > best/good > book. Appended only when the current
 * node is a MAINLINE ply inside the book AND the square carries none of
 * severity/gem/great/best/good.
 */
function appendBookMarker(
  withBestGood: SquareMarker[],
  isBookPly: boolean,
  lastMove: { from: string; to: string } | null,
): SquareMarker[] {
  if (!isBookPly || lastMove == null) return withBestGood;
  if (
    withBestGood.some(
      (m) =>
        m.square === lastMove.to &&
        (m.severity != null ||
          m.gem === true ||
          m.great === true ||
          m.best === true ||
          m.good === true),
    )
  ) {
    return withBestGood;
  }
  return [...withBestGood, { square: lastMove.to, book: true }];
}

/** The focused line's countdown start: its tactic's display depth (the same scale for both orientations). */
function focusedRootDisplayDepth(
  data: TacticLinesResponse,
  orientation: TacticRef['orientation'],
): number {
  const depthRaw = orientation === 'missed' ? (data.missed_depth ?? 0) : (data.allowed_depth ?? 0);
  return toDisplayDepth(depthRaw);
}

/** Generic mate plus every named mate ('back-rank-mate', 'smothered-mate', ...). */
function isMateMotif(motif: string | null): boolean {
  return motif === 'mate' || (motif?.endsWith('-mate') ?? false);
}

/**
 * Whether the focused tactic line really lands on its resolving position, so the board and
 * the move list may mark it with a check.
 *
 * Bug fix: a forced mate whose stored PV is capped before the mating move is still tagged
 * "mate", with its depth set to the last stored ply (the detector's truncated-mate fallback,
 * app/services/tactic_detector.py). The check then sat on a move that is not mate yet
 * (e.g. a mate in 12 marked done after 12 plies). A mate tactic lands only on checkmate.
 */
function tacticLineLands(
  data: TacticLinesResponse,
  orientation: TacticRef['orientation'],
  resolvedFen: string,
): boolean {
  const motif = orientation === 'missed' ? data.missed_motif : data.allowed_motif;
  if (!isMateMotif(motif)) return true;
  try {
    return new Chess(resolvedFen).isCheckmate();
  } catch {
    return false;
  }
}

/**
 * Engine badges for the arrows actually drawn: only while the Stockfish
 * arrows are the visible overlay (not replaced by the move-quality hover or the
 * PV-sideline overlay) and the engine card is on. Existing markers win.
 *
 * Only inaccuracy-or-worse badges are kept (owner, 2026-12-06): the top arrow is always
 * best and further lines are usually good, so a star or check on them says nothing. A
 * severity badge does: this engine line already loses something.
 */
function engineBadgeSquareMarkers(
  base: SquareMarker[],
  engineArrowsVisible: boolean,
  lines: readonly PvLine[],
  count: number,
  grades: ReadonlyArray<EngineLineGrade | null>,
): SquareMarker[] {
  if (!engineArrowsVisible) return base;
  // Merge the full ranked list first, then drop the best/good badges it kept. Filtering
  // before the merge let a lower-ranked flawed line that ends on the top arrow's square
  // claim it, so the best arrow's head showed '?!' (review, Phase 276).
  const rankedBadges = buildRankedEngineBadges(lines, count, grades);
  const quietBadges = new Set(rankedBadges.filter((badge) => badge.severity === undefined));
  const merged = mergeEngineBadges(base, rankedBadges);
  return quietBadges.size === 0 ? merged : merged.filter((marker) => !quietBadges.has(marker));
}

export interface UseAnalysisBoardArrowsOptions {
  // ── Board state (useAnalysisBoard) ────────────────────────────────────
  position: string;
  currentNodeId: NodeId | null;
  nodes: Map<NodeId, MoveNode>;
  mainLine: NodeId[];
  isOnMainLine: (nodeId: NodeId) => boolean;
  lastMove: { from: string; to: string } | null;

  // ── Game mode ──────────────────────────────────────────────────────────
  isGameMode: boolean;
  gameOpeningPlyCount: number | null | undefined;
  currentMainlinePly: number;
  /** The loaded game's result and SAN main line: the end-of-game badges on its final position. */
  finishedGame: (StoredGameResult & { moves: string[] | null }) | null | undefined;

  // ── Focused in-tree tactic sideline (the open/pending PV chip) ────────
  focusedFlaw: TacticRef | null;
  contextualTacticData: TacticLinesResponse | null | undefined;
  contextualOnStoredLine: boolean;
  contextualCurrentPly: number;
  focusedPvLine: readonly NodeId[];
  /**
   * Whether the focused line has a visible tactic motif, either side's (lineHasVisibleMotif).
   * When false (Best/Punish on a non-motif flaw) the PV overlay is a plain unlabelled
   * next-move arrow in the line's color, with no numbered countdown and no move-list tint.
   */
  focusedLineHasMotif: boolean;

  // ── Stored game data for the should-have-played arrow ─────────────────
  /** The game's eval series: `best_move` at ply k is the engine's best move from the position BEFORE move k. */
  evalSeries: EvalPoint[] | null | undefined;
  /** The game's flaw markers (both players, inaccuracies included): the plies that get the arrow. */
  flawMarkers: FlawMarker[] | null | undefined;

  // ── The two game-move arrows are user settings (Settings > Board) ─────
  /** The white arrow for the move played next in the game. Off by default. */
  nextMoveArrowEnabled: boolean;
  /** The green should-have-played arrow on a flawed move. On by default. */
  bestMoveArrowEnabled: boolean;
  /**
   * The Threat Check grader's threats at this position (Phase 273 D-68, the admin-only "Threat arrows"
   * setting; stored ones on the moves of a Sparring game, Phase 288 D9): UCI moves of the side that
   * just moved, unranked. Empty when there is no such source, the result is pending, or there is
   * no threat.
   */
  threatUcis: readonly string[];
  /**
   * Smaller threats beside the key (D-70): captures that pay, below the material tier. Drawn in
   * the same red, thinner (D-29). Empty whenever `threatUcis` is.
   */
  smallerThreatUcis: readonly string[];
  /** The player's arrow at this position of a Sparring game when it was no threat (Phase 288
   * D-74), as UCI: drawn in the drill's neutral colour beside the threats. */
  wrongThreatUci: string | null;

  // ── Move-quality bar hover preview ────────────────────────────────────
  hoveredQualityMoves: HoveredQualityMove[] | null;

  // ── Live engine overlays — already-resolved results, no engine hook of
  // its own (see file header). ──────────────────────────────────────────
  flawChessEnabled: boolean;
  flawChessRankedLines: RankedLine[];
  engineEnabled: boolean;
  /**
   * The reconciled Stockfish ranking that feeds the Stockfish card:
   * arrow k reads line k's first move, so arrows and card rows always
   * name the same moves. Before grading lands it is the free run's own lines
   * (the fallback inside the ranking, not a separate source here).
   */
  stockfishArrowLines: PvLine[];
  /** FlawChess arrows to draw, 0-3 (settings). 0 hides the arrows, not the card. */
  fcArrowCount: number;
  /** Stockfish arrows to draw, 0-3 (settings). 0 hides the arrows, not the card. */
  sfArrowCount: number;

  // ── Precomputed/live overlay markers (useGameOverlay / useLiveMoveFlaw
  // results, unrelated hooks that stay in Analysis.tsx) ──────────────────
  gameOverlaySquareMarkers: SquareMarker[];
  liveFlawSquareMarkers: SquareMarker[];

  // ── Stored gem/great/best/good data (resolveMarkerFor comes from
  // useAnalysisGemMarkers; storedBestGoodByPly from Analysis.tsx) ───────
  resolveMarkerFor: (
    nodeId: NodeId,
    mainlinePly: number,
  ) => { tier: 'gem' | 'great' } | null;
  storedBestGoodByPly: Map<number, 'best' | 'good'>;
}

/** The move a tactic line ends on, and the orientation color of that line. */
export interface TacticEndMark {
  nodeId: NodeId;
  color: string;
}

export interface UseAnalysisBoardArrowsResult {
  /** Move-list/sideline text coloring inside a focused PV. */
  sidelineNodeColors: Map<NodeId, string>;
  /**
   * The move that ends the focused tactic line (the last tinted sideline move), with the
   * line's orientation color: the move list draws a check right of it, the move-list twin
   * of the board's tactic-resolved check. Null when no tactic line is focused.
   */
  sidelineTacticEnd: TacticEndMark | null;
  /** The board's full arrow overlay, precedence-resolved (hover > PV sideline > engines, +next-move). */
  boardArrows: BoardArrow[] | undefined;
  /** The board's square-marker overlay (severity > gem/great > best/good > book). */
  boardSquareMarkers: SquareMarker[];
  /** Last-move square tint for a gem/great tier marker, or undefined to fall through. */
  lastMoveTierColor: string | undefined;
}

/**
 * Derives the board's arrow and square-marker overlays. See the file header
 * for scope and ownership notes.
 */
export function useAnalysisBoardArrows(
  options: UseAnalysisBoardArrowsOptions,
): UseAnalysisBoardArrowsResult {
  const {
    position,
    currentNodeId,
    nodes,
    mainLine,
    isOnMainLine,
    lastMove,
    isGameMode,
    gameOpeningPlyCount,
    currentMainlinePly,
    finishedGame,
    focusedFlaw,
    contextualTacticData,
    contextualOnStoredLine,
    contextualCurrentPly,
    focusedPvLine,
    focusedLineHasMotif,
    evalSeries,
    flawMarkers,
    nextMoveArrowEnabled,
    bestMoveArrowEnabled,
    threatUcis,
    smallerThreatUcis,
    wrongThreatUci,
    hoveredQualityMoves,
    flawChessEnabled,
    flawChessRankedLines,
    engineEnabled,
    stockfishArrowLines,
    fcArrowCount,
    sfArrowCount,
    gameOverlaySquareMarkers,
    liveFlawSquareMarkers,
    resolveMarkerFor,
    storedBestGoodByPly,
  } = options;

  // Move-list coloring inside the PV sideline:
  // green (TAC_MISSED) for a missed tactic, blue (TAC_ALLOWED) for an allowed one. Every
  // sideline move from the fork up to and including the depth-0 resolving move is colored,
  // so the whole tactic line reads in its orientation color (not just the punchline move).
  // The *_tactic_ply_index indexes the PV moves, which line up 1:1 with focusedPvLine.
  const sidelineNodeColors = useMemo(() => {
    const colors = new Map<NodeId, string>();
    // Bug fix (Phase 245): Explain is the first path that opens lines without a visible
    // motif; the `?? 0` defaults below used to tint the first move as a fake one-move tactic.
    if (!isGameMode || focusedFlaw == null || contextualTacticData == null) return colors;
    if (!focusedLineHasMotif) return colors;
    const isMissed = focusedFlaw.orientation === 'missed';
    // allowed_tactic_ply_index indexes the API allowed_moves (flaw move at index 0); the
    // grafted focusedPvLine drops that lead-in, so shift -1 to align.
    const resolveIdx = isMissed
      ? (contextualTacticData.missed_tactic_ply_index ?? 0)
      : (contextualTacticData.allowed_tactic_ply_index ?? 1) - 1;
    const color = isMissed ? TAC_MISSED : TAC_ALLOWED;
    for (let i = 0; i <= resolveIdx; i++) {
      const node = focusedPvLine[i];
      if (node !== undefined) colors.set(node, color);
    }
    return colors;
  }, [isGameMode, focusedFlaw, contextualTacticData, focusedPvLine, focusedLineHasMotif]);

  // The tinted run ends on the resolving move: that is where the move list puts its check.
  // Derived from the tint map (Map keeps insertion order) so the two can never disagree.
  // A truncated mate line keeps its tint but gets no check (see tacticLineLands).
  const sidelineTacticEnd = useMemo<TacticEndMark | null>(() => {
    const last = [...sidelineNodeColors].at(-1);
    if (!last || focusedFlaw == null || contextualTacticData == null) return null;
    const endNode = nodes.get(last[0]);
    if (!endNode || !tacticLineLands(contextualTacticData, focusedFlaw.orientation, endNode.fen)) return null;
    return { nodeId: last[0], color: last[1] };
  }, [sidelineNodeColors, focusedFlaw, contextualTacticData, nodes]);

  // Board "tactic overlay" while navigating a PV sideline: the depth-countdown
  // arrow on the next stored PV move. Anchored to
  // the FOCUSED line's depth/orientation (the line the board is currently in).
  const pvSidelineArrows = useMemo<BoardArrow[] | null>(() => {
    if (!isGameMode || focusedFlaw == null || contextualTacticData == null) return null;
    const orientation = focusedFlaw.orientation;
    const forkNodeId = mainLine[forkPlyForOrientation(focusedFlaw.ply, orientation)];
    const onPvPath = contextualOnStoredLine || (forkNodeId !== undefined && currentNodeId === forkNodeId);
    if (!onPvPath) return null;

    const rootDisplayDepth = focusedRootDisplayDepth(contextualTacticData, orientation);

    // Steps into the focused PV from the current node (0 at the fork position).
    const stepIntoPv = contextualCurrentPly;
    const nextPvNodeId = focusedPvLine[stepIntoPv];
    const nextPvNode = nextPvNodeId !== undefined ? nodes.get(nextPvNodeId) : undefined;
    const nextMove = nextPvNode ? { from: nextPvNode.from, to: nextPvNode.to } : null;
    if (!nextMove) return null;

    // Bug fix (Phase 245): Explain is the first path that opens lines without a visible
    // motif. The `?? 0` depth defaults above would draw a numbered "1" countdown arrow, i.e.
    // a fake one-move tactic; draw a plain unlabelled next-move arrow instead. It keeps the
    // line's orientation color (green Best / blue Punish), so the line matches its button
    // with or without a motif (Phase 276 D-12).
    if (!focusedLineHasMotif) return buildPvArrow(nextMove, null, false, orientation);

    const displayDepth = Math.max(0, rootDisplayDepth - stepIntoPv);
    // Depth 0 is the move after the tactic resolves: treat it as payoff so it shows no
    // number and recedes to the lighter variant of the line's color: the tactic is over by then.
    // The countdown therefore runs ...2, 1 (punchline), then payoff.
    const isPayoff = stepIntoPv >= rootDisplayDepth;
    // Only the single PV-continuation arrow here — no engine rank
    // arrows join the tactic overlay (the per-engine count settings
    // apply to the free-analysis engine layer below).
    const arrows = buildPvArrow(nextMove, displayDepth, isPayoff, orientation);
    return arrows.length > 0 ? arrows : null;
  }, [
    isGameMode,
    focusedFlaw,
    contextualTacticData,
    contextualOnStoredLine,
    contextualCurrentPly,
    currentNodeId,
    mainLine,
    focusedPvLine,
    focusedLineHasMotif,
    nodes,
  ]);

  // The countdown's end: on the position right after the punchline (step == root depth)
  // the punchline's target square gets a check mark in the counter slot. Without it the
  // last numbered arrow ("1") vanishes and nothing marks where the tactic lands. Only the
  // resolved position itself, not the payoff moves after it; motif-less lines have no
  // countdown to end.
  const tacticResolvedMarker = useMemo<SquareMarker | null>(() => {
    if (!isGameMode || focusedFlaw == null || contextualTacticData == null) return null;
    if (!focusedLineHasMotif || !contextualOnStoredLine || lastMove == null) return null;
    const rootDisplayDepth = focusedRootDisplayDepth(contextualTacticData, focusedFlaw.orientation);
    if (rootDisplayDepth <= 0 || contextualCurrentPly !== rootDisplayDepth) return null;
    if (!tacticLineLands(contextualTacticData, focusedFlaw.orientation, position)) return null;
    return buildTacticResolvedMarker(lastMove.to, focusedFlaw.orientation);
  }, [
    isGameMode,
    focusedFlaw,
    contextualTacticData,
    focusedLineHasMotif,
    contextualOnStoredLine,
    contextualCurrentPly,
    lastMove,
    position,
  ]);

  // Arrows for the move-quality bar's hovered segment — one per
  // move, tinted its severity color. Each SAN is replayed at the CURRENT position
  // to resolve from/to squares (skipped if illegal/malformed; never throws). Works
  // in both game mode and free play, so it's derived independently of isGameMode.
  const qualityHoverArrows = useMemo<BoardArrow[] | null>(() => {
    if (hoveredQualityMoves === null || hoveredQualityMoves.length === 0) return null;
    const arrows: BoardArrow[] = [];
    for (const { san, color } of hoveredQualityMoves) {
      try {
        const chess = new Chess(position);
        const move = chess.move(san);
        arrows.push({
          startSquare: move.from,
          endSquare: move.to,
          color,
          width: QUALITY_HOVER_ARROW_WIDTH,
        });
      } catch {
        // Illegal SAN for this position (stale hover across a board move) — skip it.
      }
    }
    return arrows.length > 0 ? arrows : null;
  }, [hoveredQualityMoves, position]);

  // Translucent white "next move played" arrow, shown (when the user has switched it on
  // in Settings > Board) whenever the board sits on the main line (root or a main-line node). It points to the move that follows
  // in the game's main line — mainLine[0] at the root, else the node after the
  // current one. Rendered on top of the engine overlay (onTop) and a bit thinner.
  const nextMoveArrow = useMemo<BoardArrow | null>(() => {
    const onMain = currentNodeId === null || isOnMainLine(currentNodeId);
    if (!onMain) return null;
    const idx = currentNodeId === null ? -1 : mainLine.indexOf(currentNodeId);
    const nextNodeId = mainLine[idx + 1];
    if (nextNodeId === undefined) return null; // at the end of the main line
    const nextNode = nodes.get(nextNodeId);
    if (!nextNode) return null;
    return {
      startSquare: nextNode.from,
      endSquare: nextNode.to,
      color: NEXT_MOVE_ARROW,
      width: GAME_MOVE_ARROW_WIDTH,
      onTop: true,
    };
  }, [currentNodeId, isOnMainLine, mainLine, nodes]);

  // Red threat arrows (Phase 273 D-68): what the side that just moved threatens if the side to
  // move passes, by the Threat Check grader. The key is solid: every key move is an equally
  // correct answer in the drill, and an order between equal wins was only Stockfish's MultiPV
  // order (owner UAT: Nxd4 drawn heavier than exd4, both winning the same pawn). A smaller threat
  // (D-70: the drill asks for the biggest one) is the same red, thin, beneath the key's arrows
  // (Phase 282 D-29: it was translucent; width now carries the size, as on the Threat Check
  // solution). They join every layer but the hover preview, like the next-move arrow.
  const threatArrows = useMemo<BoardArrow[]>(() => {
    const arrowsOf = (
      ucis: readonly string[],
      layerKey: string,
      width: number,
      color: string = ANALYSIS_THREAT_ARROW,
    ): BoardArrow[] =>
      ucis.flatMap((uci) => {
        const squares = uciToSquares(uci);
        if (squares === null) return [];
        return [{ startSquare: squares.from, endSquare: squares.to, color, width, layerKey }];
      });
    return [
      ...arrowsOf(
        wrongThreatUci === null ? [] : [wrongThreatUci],
        WRONG_THREAT_LAYER_KEY,
        THREAT_ARROW_WIDTH,
        THREAT_CHECK_ARROW_DRAWN_WRONG,
      ),
      ...arrowsOf(smallerThreatUcis, SMALLER_THREAT_LAYER_KEY, SMALLER_THREAT_ARROW_WIDTH),
      ...arrowsOf(threatUcis, THREAT_LAYER_KEY, THREAT_ARROW_WIDTH),
    ];
  }, [threatUcis, smallerThreatUcis, wrongThreatUci]);

  // Green "should have been played" arrow (Phase 276 D-01): on a main-line move the game
  // stored as an inaccuracy, a mistake or a blunder, the engine's best move from the
  // position BEFORE that move. `best_move` at ply k is exactly that (the eval-series row
  // of move k carries the best move from the position move k was played in), so no ply
  // shift here; the recurring off-by-one is on the FOLLOWING-best side (k + 1).
  // Both players' moves (D-09): the board is a study surface, like the stored badges.
  // The same memo carries the two tactic depth numbers of each flawed move, so the board
  // shows them before a Best / Punish line is opened (owner, 2026-12-06): the missed
  // counter on the green arrow, the allowed counter on the opponent's reply (below).
  const flawPlyFacts = useMemo(() => buildFlawPlyFacts(evalSeries, flawMarkers), [evalSeries, flawMarkers]);
  // Gated on the render's own mainLine, not isOnMainLine(): that reads useAnalysisBoard's
  // stateRef, synced only in a post-render effect, so on the commit where a deep link loads
  // the game it still held the empty tree and the green arrow and depth counters stayed
  // missing until an unrelated re-render (review, Phase 276).
  const currentFlawFacts =
    isGameMode && currentNodeId !== null && mainLine[currentMainlinePly] === currentNodeId
      ? flawPlyFacts.get(currentMainlinePly)
      : undefined;
  const shouldHavePlayedArrow = useMemo<BoardArrow | null>(() => {
    const squares = uciToSquares(currentFlawFacts?.shouldHavePlayed ?? null);
    if (!squares || currentNodeId === null) return null;
    // Same squares as the played move (a flaw whose stored best move is the move itself,
    // or an under-promotion on the best move's squares): nothing to point at.
    const played = nodes.get(currentNodeId);
    if (played && played.from === squares.from && played.to === squares.to) return null;
    const depthLabel = currentFlawFacts?.missedDepthLabel ?? null;
    return {
      startSquare: squares.from,
      endSquare: squares.to,
      color: TAC_MISSED_ARROW,
      width: GAME_MOVE_ARROW_WIDTH,
      layerKey: SHOULD_HAVE_PLAYED_LAYER_KEY,
      ...(depthLabel !== null ? { label: depthLabel, labelColor: TAC_MISSED_LABEL } : {}),
    };
  }, [currentFlawFacts, currentNodeId, nodes]);

  // The board's live engine
  // arrows — amber FlawChess Engine (practical moves) and blue Stockfish
  // (objective moves), each drawing its own settings-driven count (0-3).
  // Independently toggled via the engine card switches; each simply
  // doesn't render until its engine's first snapshot yields a root move (no
  // placeholder arrow, mirrors the card skeleton timing). This layer is
  // the default board overlay in BOTH game mode and free analysis — the engine
  // arrows must be identical regardless of whether a game is loaded.
  //
  // Stockfish rank k reads `stockfishArrowLines[k]`: the reconciled ranking that
  // feeds the Stockfish card. sf-0 is still the
  // reconciled argmax because that ranking's head IS the argmax; the free run's
  // own lines only appear as the pre-grading fallback inside that ranking. Ranks
  // 2..N are distinct moves in card order.
  // This is the ONLY grade pass; arrow colors and badges both read it.
  const stockfishGrades = useMemo(
    () => gradeEngineLines(stockfishArrowLines, position),
    [stockfishArrowLines, position],
  );
  const engineArrows = useMemo<BoardArrow[]>(() => {
    const arrows: BoardArrow[] = [];
    if (flawChessEnabled) {
      pushEngineArrows(
        arrows,
        flawChessRankedLines.map((line) => line.rootMove),
        fcArrowCount,
        FLAWCHESS_ARROW_STYLE,
        flawChessSecondaryAlphas(flawChessRankedLines).map(flawChessSecondaryArrowColor),
      );
    }
    if (engineEnabled) {
      pushEngineArrows(
        arrows,
        stockfishArrowLines.map((line) => line.moves[0] ?? null),
        sfArrowCount,
        STOCKFISH_ARROW_STYLE,
        stockfishGrades.map((grade) => stockfishSecondaryArrowColor(grade)),
      );
    }
    return arrows;
  }, [
    flawChessEnabled,
    flawChessRankedLines,
    fcArrowCount,
    engineEnabled,
    stockfishArrowLines,
    sfArrowCount,
    stockfishGrades,
  ]);

  // Board arrows (game/free parity): the FC + SF engine-arrow layer is
  // the default overlay in BOTH modes, so the board looks identical whether or not
  // a game is loaded. The move-quality hover overlay still wins (both modes) so
  // hovering the bar previews its moves; the game-only flaw-line drill-down overlay
  // (pvSidelineArrows, self-gated to null outside game mode) still takes precedence
  // when you navigate into a specific flaw's PV. The per-engine count settings
  // decide how many arrows each engine draws. Draw order is ChessBoard's width
  // sort with input order as the tie-break (primary pushed last); the white
  // next-move arrow layers on top (onTop).
  // On a flawed move that allowed a tactic, the engine layer also carries that tactic's
  // depth number on the opponent's stored reply (see withAllowedReplyLabel). Part of the
  // flaw overlay, like the green arrow: not shown under the hover preview or an opened line.
  const engineLayerArrows = useMemo(
    () => withAllowedReplyLabel(engineArrows, currentFlawFacts, `${STOCKFISH_ARROW_STYLE.prefix}-`),
    [engineArrows, currentFlawFacts],
  );
  const baseArrows: BoardArrow[] | undefined =
    qualityHoverArrows ??
    pvSidelineArrows ??
    (engineLayerArrows.length > 0 ? engineLayerArrows : undefined);
  // Arrow isolation: while a move is being previewed via hover (or
  // first-tap on mobile), show ONLY that move's arrow(s). The translucent white
  // next-move arrow would otherwise survive the preview and clutter the board,
  // so it is suppressed too whenever a hover is active.
  const isHoverIsolated = qualityHoverArrows !== null;
  // The green should-have-played arrow joins the live engine layer only: an opened
  // Best / Punish line (pvSidelineArrows, which also covers the line's fork position)
  // and the hover preview each replace it (D-10).
  const showShouldHavePlayed =
    bestMoveArrowEnabled &&
    shouldHavePlayedArrow !== null &&
    !isHoverIsolated &&
    pvSidelineArrows === null;
  const showNextMove = nextMoveArrowEnabled && nextMoveArrow !== null && !isHoverIsolated;
  const extraArrows: BoardArrow[] = [
    ...(showShouldHavePlayed ? [shouldHavePlayedArrow] : []),
    ...(isHoverIsolated ? [] : threatArrows),
    ...(showNextMove ? [nextMoveArrow] : []),
  ];
  const boardArrows: BoardArrow[] | undefined =
    extraArrows.length > 0 ? [...(baseArrows ?? []), ...extraArrows] : baseArrows;

  // Precomputed game overlay (main line) wins; else the live free-move classification
  // (item 4), which also covers free-play mode. Then the sticky gem/great resolution,
  // then stored best/good, then book — one named helper per precedence tier (CLAUDE.md
  // seam: named helper for the marker-color decision, not five one-line helpers) keeps
  // this memo under the enforced complexity limit.
  const baseSquareMarkers = useMemo(() => {
    const base =
      gameOverlaySquareMarkers.length > 0 ? gameOverlaySquareMarkers : liveFlawSquareMarkers;
    // The STORED backend tier wins whenever this mainline ply of
    // an analyzed game has one — present or authoritatively null.
    // Only then does live resolution apply: gemByNode wins whenever it has
    // graded this node — INCLUDING an explicit `null` rejection, in which
    // case sweep.gemByPly is NOT consulted. `resolveMarkerFor` centralizes
    // ALL of this precedence (a `??` collapse silently fell through a live
    // `null` to the sweep's shallower grade). `null` here = absent or
    // graded-and-rejected.
    const markerHere =
      currentNodeId !== null ? resolveMarkerFor(currentNodeId, currentMainlinePly) : null;
    const withMarker = appendGemGreatMarker(base, markerHere, lastMove);

    // Best/good — the same defensive precedence the gem/
    // great block above uses (yields to any existing severity/gem/great
    // marker on the square), appended only for the current MAINLINE ply.
    const bestGoodTier =
      currentMainlinePly >= 0 ? storedBestGoodByPly.get(currentMainlinePly) : undefined;
    const withBestGood = appendBestGoodMarker(withMarker, bestGoodTier, lastMove);

    // Book marker — LOWEST precedence in
    // severity > gem/great > best/good > book. Appended only when the current
    // node is a MAINLINE ply inside the book AND the square carries none of
    // severity/gem/great/best/good.
    const isBookPly =
      currentMainlinePly >= 0 &&
      gameOpeningPlyCount != null &&
      currentMainlinePly < gameOpeningPlyCount;
    return appendBookMarker(withBestGood, isBookPly, lastMove);
  }, [
    gameOverlaySquareMarkers,
    liveFlawSquareMarkers,
    resolveMarkerFor,
    currentNodeId,
    currentMainlinePly,
    lastMove,
    gameOpeningPlyCount,
    storedBestGoodByPly,
  ]);

  // How the game ended, on the kings. Checkmate and stalemate show on any line (a sideline can end
  // in mate too), the other endings only on the stored game's own last move. That one is counted
  // on the game's moves, not on the tree: moves the user adds after it extend the main line.
  const gameEnd = useMemo(() => {
    const isFinalPly =
      currentMainlinePly >= 0 && finishedGame?.moves != null && currentMainlinePly === finishedGame.moves.length - 1;
    return positionGameEnd(position) ?? (isFinalPly ? storedGameEnd(finishedGame) : null);
  }, [position, currentMainlinePly, finishedGame]);

  // Engine badges merged under the base markers.
  const engineArrowsVisible =
    engineEnabled && qualityHoverArrows === null && pvSidelineArrows === null;
  // The tactic-resolved check is appended AFTER the engine-badge merge: it is label-only
  // (top-left), so it must not make mergeEngineBadges drop a badge on the same square.
  const boardSquareMarkers = useMemo(() => {
    const merged = engineBadgeSquareMarkers(
      baseSquareMarkers,
      engineArrowsVisible,
      stockfishArrowLines,
      sfArrowCount,
      stockfishGrades,
    );
    const withTacticEnd = tacticResolvedMarker ? [...merged, tacticResolvedMarker] : merged;
    return withGameEndMarkers(withTacticEnd, position, gameEnd);
  }, [
    baseSquareMarkers,
    engineArrowsVisible,
    stockfishArrowLines,
    sfArrowCount,
    stockfishGrades,
    tacticResolvedMarker,
    position,
    gameEnd,
  ]);

  // Gem/great last-move square highlight: color the scrubbed move's from/to squares in
  // the tier's badge hue (violet gem / blue great "best move") instead of the generic
  // green. Derived from the already-resolved baseSquareMarkers, so it inherits their
  // severity > gem/great precedence — a tier marker sits on the square only when no
  // severity marker does, so this can never override a flaw's red/orange/yellow tint.
  const lastMoveTierColor = useMemo(() => {
    if (lastMove == null) return undefined;
    const marker = baseSquareMarkers.find((m) => m.square === lastMove.to && (m.gem || m.great));
    if (marker?.gem) return MOVE_HIGHLIGHT_GEM;
    if (marker?.great) return MOVE_HIGHLIGHT_GREAT;
    return undefined;
  }, [baseSquareMarkers, lastMove]);

  return { sidelineNodeColors, sidelineTacticEnd, boardArrows, boardSquareMarkers, lastMoveTierColor };
}
