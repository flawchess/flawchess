// @vitest-environment jsdom
/**
 * useAnalysisBoardArrows — each engine draws its chosen
 * number of arrows, read rank-by-rank from the SAME ranking that feeds its
 * card; rank 1 is the solid primary, ranks 2..N share one translucent per-engine
 * color, widths stay per engine, and the primary is pushed last so it paints on
 * top within its width tier.
 */
import { describe, it, expect } from 'vitest';
import { renderHook } from '@testing-library/react';
import { Chess } from 'chess.js';

import {
  SHOULD_HAVE_PLAYED_LAYER_KEY,
  useAnalysisBoardArrows,
  type UseAnalysisBoardArrowsOptions,
} from '@/hooks/analysis/useAnalysisBoardArrows';
import type { BoardArrow } from '@/components/board/ChessBoard';
import type { PvLine } from '@/hooks/uciParser';
import type { RankedLine } from '@/lib/engine/types';
import type { MoveNode, NodeId } from '@/hooks/useAnalysisBoard';
import type { EvalPoint, FlawMarker, FlawSeverity, TacticLinesResponse } from '@/types/library';
import { toDisplayDepth } from '@/lib/tacticDepth';
import { ALLOWED_REPLY_LAYER_KEY } from '@/lib/tacticArrows';
import {
  TAC_MISSED,
  NEXT_MOVE_ARROW,
  TAC_MISSED_ARROW,
  TAC_MISSED_PAYOFF_ARROW,
  TAC_MISSED_LABEL,
  TAC_ALLOWED,
  TAC_ALLOWED_ARROW,
  TAC_ALLOWED_LABEL,
  PAYOFF_MOVE_ARROW,
  BEST_MOVE_ARROW,
  FLAWCHESS_ENGINE_ARROW,
  ARROW_OPACITY,
  FLAWCHESS_PRIMARY_ALPHA,
  STOCKFISH_SECONDARY_LINE,
  ANALYSIS_THREAT_ARROW,
  THREAT_CHECK_ARROW_DRAWN_WRONG,
} from '@/lib/theme';
import {
  ENGINE_ARROW_GRADE_MIN_DEPTH,
  gradeEngineLines,
  stockfishSecondaryArrowColor,
  flawChessSecondaryArrowColor,
  secondaryArrowAlpha,
} from '@/lib/engineArrowGrades';
import { DEFAULT_FC_ARROWS, DEFAULT_SF_ARROWS } from '@/lib/engineSettings';
import { SMALLER_THREAT_ARROW_WIDTH } from '@/lib/trainArrows';

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

const DEEP = ENGINE_ARROW_GRADE_MIN_DEPTH + 2;
const SHALLOW = ENGINE_ARROW_GRADE_MIN_DEPTH - 1;

function pvLine(multipv: number, firstMove: string, depth = DEEP, evalCp = 20): PvLine {
  return { multipv, depth, moves: [firstMove, 'e7e5'], evalCp, evalMate: null };
}

/** Same lines as SF_LINES but with a distinct eval per rank so alphas differ. */
const GRADED_SF_LINES: PvLine[] = [
  pvLine(1, 'e2e4', DEEP, 30),
  pvLine(2, 'd2d4', DEEP, -30),
  pvLine(3, 'g1f3', DEEP, -250),
];
const SHALLOW_SF_LINES: PvLine[] = [
  pvLine(1, 'e2e4', SHALLOW),
  pvLine(2, 'd2d4', SHALLOW),
  pvLine(3, 'g1f3', SHALLOW),
];

/** Plain-data RankedLine (no lazy accessors needed for arrow derivation). */
function rankedLine(rootMove: string, practicalScore: number): RankedLine {
  return {
    rootMove,
    practicalScore,
    objectiveEvalCp: 0,
    objectiveEvalMate: null,
    modalPath: [rootMove],
    modalStats: [],
    visits: 10,
    childScoreSpread: null,
  };
}

const SF_LINES: PvLine[] = [
  pvLine(1, 'e2e4'),
  pvLine(2, 'd2d4'),
  pvLine(3, 'g1f3'),
  pvLine(4, 'c2c4'),
];
const FC_LINES: RankedLine[] = [
  rankedLine('b1c3', 0.6),
  rankedLine('g2g3', 0.55),
  rankedLine('b2b3', 0.5),
];

function baseOptions(
  overrides: Partial<UseAnalysisBoardArrowsOptions> = {},
): UseAnalysisBoardArrowsOptions {
  return {
    position: START_FEN,
    currentNodeId: null,
    nodes: new Map<NodeId, MoveNode>(),
    mainLine: [],
    isOnMainLine: () => true,
    lastMove: null,
    isGameMode: false,
    gameOpeningPlyCount: null,
    currentMainlinePly: -1,
    finishedGame: null,
    focusedFlaw: null,
    contextualTacticData: null,
    contextualOnStoredLine: false,
    contextualCurrentPly: 0,
    focusedPvLine: [],
    focusedLineHasMotif: true,
    evalSeries: null,
    flawMarkers: null,
    nextMoveArrowEnabled: true,
    bestMoveArrowEnabled: true,
    threatUcis: [],
    wrongThreatUci: null,
    smallerThreatUcis: [],
    hoveredQualityMoves: null,
    flawChessEnabled: true,
    flawChessRankedLines: FC_LINES,
    engineEnabled: true,
    stockfishArrowLines: SF_LINES,
    fcArrowCount: DEFAULT_FC_ARROWS,
    sfArrowCount: DEFAULT_SF_ARROWS,
    gameOverlaySquareMarkers: [],
    liveFlawSquareMarkers: [],
    resolveMarkerFor: () => null,
    storedBestGoodByPly: new Map<number, 'best' | 'good'>(),
    ...overrides,
  };
}

function arrowsFor(prefix: 'fc' | 'sf', overrides: Partial<UseAnalysisBoardArrowsOptions>): BoardArrow[] {
  const { result } = renderHook(() => useAnalysisBoardArrows(baseOptions(overrides)));
  return (result.current.boardArrows ?? []).filter((a) => a.layerKey?.startsWith(`${prefix}-`));
}

function byKey(arrows: BoardArrow[], key: string): BoardArrow | undefined {
  return arrows.find((a) => a.layerKey === key);
}

describe('useAnalysisBoardArrows — Stockfish arrows 1..N from the reconciled ranking', () => {
  it('sfArrowCount 3 draws three DISTINCT moves, rank k reading line k', () => {
    const sf = arrowsFor('sf', { sfArrowCount: 3 });
    expect(sf).toHaveLength(3);
    const sf0 = byKey(sf, 'sf-0');
    const sf1 = byKey(sf, 'sf-1');
    const sf2 = byKey(sf, 'sf-2');
    expect([sf0?.startSquare, sf0?.endSquare]).toEqual(['e2', 'e4']);
    expect([sf1?.startSquare, sf1?.endSquare]).toEqual(['d2', 'd4']);
    expect([sf2?.startSquare, sf2?.endSquare]).toEqual(['g1', 'f3']);
    const moves = new Set(sf.map((a) => `${a.startSquare}${a.endSquare}`));
    expect(moves.size).toBe(3);
  });

  it('pre-gate (depth 9): rank 1 is the solid BEST_MOVE_ARROW, ranks 2..N the fixed secondary, one shared width, no badges', () => {
    const opts = { sfArrowCount: 3, stockfishArrowLines: SHALLOW_SF_LINES };
    const sf = arrowsFor('sf', opts);
    expect(byKey(sf, 'sf-0')?.color).toBe(BEST_MOVE_ARROW);
    expect(byKey(sf, 'sf-1')?.color).toBe(STOCKFISH_SECONDARY_LINE);
    expect(byKey(sf, 'sf-2')?.color).toBe(STOCKFISH_SECONDARY_LINE);
    const widths = new Set(sf.map((a) => a.width));
    expect(widths.size).toBe(1);
    const { result } = renderHook(() => useAnalysisBoardArrows(baseOptions(opts)));
    expect(result.current.boardSquareMarkers).toEqual([]);
  });

  it('the primary is pushed LAST so it paints on top within its width tier', () => {
    const { result } = renderHook(() =>
      useAnalysisBoardArrows(baseOptions({ sfArrowCount: 3, fcArrowCount: 2 })),
    );
    const keys = (result.current.boardArrows ?? []).map((a) => a.layerKey);
    expect(keys.indexOf('sf-0')).toBeGreaterThan(keys.indexOf('sf-1'));
    expect(keys.indexOf('sf-0')).toBeGreaterThan(keys.indexOf('sf-2'));
    expect(keys.indexOf('fc-0')).toBeGreaterThan(keys.indexOf('fc-1'));
  });

  it('a count above the available lines yields only the available arrows', () => {
    const sf = arrowsFor('sf', { sfArrowCount: 3, stockfishArrowLines: [pvLine(1, 'e2e4')] });
    expect(sf.map((a) => a.layerKey)).toEqual(['sf-0']);
  });

  it('sfArrowCount 0 yields no sf arrows while the fc arrows remain', () => {
    const { result } = renderHook(() => useAnalysisBoardArrows(baseOptions({ sfArrowCount: 0 })));
    const keys = (result.current.boardArrows ?? []).map((a) => a.layerKey);
    expect(keys.some((k) => k?.startsWith('sf-'))).toBe(false);
    expect(keys).toContain('fc-0');
  });

  it('engineEnabled false yields no sf arrows', () => {
    expect(arrowsFor('sf', { engineEnabled: false, sfArrowCount: 3 })).toHaveLength(0);
  });
});

describe('useAnalysisBoardArrows — FlawChess arrows', () => {
  it('fcArrowCount 2 draws solid gold then translucent gold, equal width, wider than Stockfish', () => {
    const { result } = renderHook(() =>
      useAnalysisBoardArrows(baseOptions({ fcArrowCount: 2, sfArrowCount: 1 })),
    );
    const all = result.current.boardArrows ?? [];
    const fc0 = byKey(all, 'fc-0');
    const fc1 = byKey(all, 'fc-1');
    const sf0 = byKey(all, 'sf-0');
    expect(fc0?.color).toBe(FLAWCHESS_ENGINE_ARROW);
    expect(fc1?.color).toBe(flawChessSecondaryArrowColor(secondaryArrowAlpha(0.6 - 0.55, FLAWCHESS_PRIMARY_ALPHA)));
    expect(fc0?.width).toBe(fc1?.width);
    expect(fc0?.width).toBeGreaterThan(sf0?.width ?? Infinity);
    expect([fc1?.startSquare, fc1?.endSquare]).toEqual(['g2', 'g3']);
  });

  it('fcArrowCount 0 yields no fc arrows while the sf arrows remain', () => {
    const { result } = renderHook(() => useAnalysisBoardArrows(baseOptions({ fcArrowCount: 0 })));
    const keys = (result.current.boardArrows ?? []).map((a) => a.layerKey);
    expect(keys.some((k) => k?.startsWith('fc-'))).toBe(false);
    expect(keys).toContain('sf-0');
  });

  it('flawChessEnabled false yields no fc arrows', () => {
    expect(arrowsFor('fc', { flawChessEnabled: false, fcArrowCount: 3 })).toHaveLength(0);
  });
});

describe('useAnalysisBoardArrows — Stockfish arrow grades and badges', () => {
  const grades = gradeEngineLines(GRADED_SF_LINES, START_FEN);

  function markersFor(overrides: Partial<UseAnalysisBoardArrowsOptions>) {
    const { result } = renderHook(() =>
      useAnalysisBoardArrows(baseOptions({ stockfishArrowLines: GRADED_SF_LINES, ...overrides })),
    );
    return result.current;
  }

  // Owner, 2026-12-06: a best star or good check on an engine arrow says nothing (the top
  // line is always best, the others are usually good), so only inaccuracy-or-worse badges show.
  it('post-gate: sf-0 stays solid, secondaries take the graded color, and only inaccuracy-or-worse lines get a badge', () => {
    const { boardArrows, boardSquareMarkers } = markersFor({ sfArrowCount: 3 });
    const sf = (boardArrows ?? []).filter((a) => a.layerKey?.startsWith('sf-'));
    expect(byKey(sf, 'sf-0')?.color).toBe(BEST_MOVE_ARROW);
    const g1 = grades[1];
    const g2 = grades[2];
    expect(g1).not.toBeNull();
    expect(g2).not.toBeNull();
    expect(byKey(sf, 'sf-1')?.color).toBe(stockfishSecondaryArrowColor(g1 ?? null));
    expect(byKey(sf, 'sf-2')?.color).toBe(stockfishSecondaryArrowColor(g2 ?? null));
    // The fixture: best (e4), inaccuracy (d4), blunder (f3).
    expect(grades[0]?.quality).toBe('best');
    expect(g1?.quality).toBe('inaccuracy');
    expect(g2?.quality).toBe('blunder');
    expect(boardSquareMarkers).toEqual([
      { square: 'd4', severity: 'inaccuracy', opacity: (g1?.alpha ?? 0) * ARROW_OPACITY },
      { square: 'f3', severity: 'blunder', opacity: (g2?.alpha ?? 0) * ARROW_OPACITY },
    ]);
  });

  it('a flawed line ending on the best arrow\'s square does not badge the best arrow', () => {
    // Nf3 (best) and f3 (blunder) both land on f3: the best arrow keeps the square, so the
    // blunder badge is dropped instead of sitting on the head of the best arrow.
    const lines = [pvLine(1, 'g1f3', DEEP, 30), pvLine(2, 'e2e4', DEEP, 25), pvLine(3, 'f2f3', DEEP, -250)];
    const lineGrades = gradeEngineLines(lines, START_FEN);
    expect(lineGrades[0]?.quality).toBe('best');
    expect(lineGrades[2]?.quality).toBe('blunder');
    const { boardSquareMarkers } = markersFor({ stockfishArrowLines: lines, sfArrowCount: 3 });
    expect(boardSquareMarkers.filter((m) => m.square === 'f3')).toEqual([]);
  });

  it('a good second line gets no badge either', () => {
    // 30 cp vs 10 cp: the second line is graded good.
    const lines = [pvLine(1, 'e2e4', DEEP, 30), pvLine(2, 'd2d4', DEEP, 10)];
    expect(gradeEngineLines(lines, START_FEN)[1]?.quality).toBe('good');
    const { boardArrows, boardSquareMarkers } = markersFor({ stockfishArrowLines: lines, sfArrowCount: 2 });
    expect((boardArrows ?? []).filter((a) => a.layerKey?.startsWith('sf-'))).toHaveLength(2);
    expect(boardSquareMarkers).toEqual([]);
  });

  it('an existing marker on the target square wins', () => {
    const { boardSquareMarkers } = markersFor({
      sfArrowCount: 1,
      liveFlawSquareMarkers: [{ square: 'e4', severity: 'mistake' }],
    });
    const onE4 = boardSquareMarkers.filter((m) => m.square === 'e4');
    expect(onE4).toEqual([{ square: 'e4', severity: 'mistake' }]);
  });

  it('the move-quality hover replaces the arrows and the engine badges', () => {
    const { boardSquareMarkers } = markersFor({
      sfArrowCount: 3,
      hoveredQualityMoves: [{ san: 'e4', color: '#ff0000' }],
    });
    expect(boardSquareMarkers).toEqual([]);
  });

  it('sfArrowCount 0 or the engine off gives no engine badges', () => {
    expect(markersFor({ sfArrowCount: 0 }).boardSquareMarkers).toEqual([]);
    expect(markersFor({ engineEnabled: false, sfArrowCount: 3 }).boardSquareMarkers).toEqual([]);
  });

  it('FlawChess arrows get no badge; secondaries fade with their practical-score drop', () => {
    const { boardArrows, boardSquareMarkers } = markersFor({ sfArrowCount: 0, fcArrowCount: 3 });
    expect(boardSquareMarkers).toEqual([]);
    const fc = (boardArrows ?? []).filter((a) => a.layerKey?.startsWith('fc-'));
    // FC_LINES practical scores 0.6 / 0.55 / 0.5: the bigger drop is the fainter arrow.
    expect(byKey(fc, 'fc-1')?.color).toBe(flawChessSecondaryArrowColor(secondaryArrowAlpha(0.6 - 0.55, FLAWCHESS_PRIMARY_ALPHA)));
    expect(byKey(fc, 'fc-2')?.color).toBe(flawChessSecondaryArrowColor(secondaryArrowAlpha(0.6 - 0.5, FLAWCHESS_PRIMARY_ALPHA)));
    expect(secondaryArrowAlpha(0.6 - 0.5, FLAWCHESS_PRIMARY_ALPHA)).toBeLessThan(secondaryArrowAlpha(0.6 - 0.55, FLAWCHESS_PRIMARY_ALPHA));
  });
});

describe('useAnalysisBoardArrows — PV sideline overlay motif gate', () => {
  // Main line 1.e4 e5 2.Qh5 (nodes 0-2); missed PV forks at node 1: 2.Nf3 Nc6 (nodes 3-4).
  const MISSED_DEPTH = 2;
  const MISSED_PLY_INDEX = 1;

  function buildNodes(): Map<NodeId, MoveNode> {
    const chess = new Chess();
    const nodes = new Map<NodeId, MoveNode>();
    const play = (id: NodeId, san: string, parentId: NodeId | null): void => {
      const move = chess.move(san);
      nodes.set(id, { id, san, fen: chess.fen(), from: move.from, to: move.to, parentId });
    };
    play(0, 'e4', null);
    play(1, 'e5', 0);
    const afterE5 = new Chess(chess.fen());
    play(2, 'Qh5', 1);
    // PV branch from the fork position (after 1...e5).
    chess.load(afterE5.fen());
    play(3, 'Nf3', 1);
    play(4, 'Nc6', 3);
    return nodes;
  }

  function tacticLines(overrides: Partial<TacticLinesResponse> = {}): TacticLinesResponse {
    return {
      missed_moves: ['Nf3', 'Nc6'],
      missed_depth: MISSED_DEPTH,
      missed_tactic_ply_index: MISSED_PLY_INDEX,
      missed_motif: 'fork',
      missed_eval_cp: null,
      missed_eval_mate: null,
      allowed_moves: null,
      allowed_depth: null,
      allowed_tactic_ply_index: null,
      allowed_motif: null,
      allowed_eval_cp: null,
      allowed_eval_mate: null,
      position_fen: START_FEN,
      flaw_move_san: 'Qh5',
      best_move_uci: null,
      flaw_ply: 2,
      flaw_severity: 'blunder',
      ...overrides,
    };
  }

  function overlayOptions(
    overrides: Partial<UseAnalysisBoardArrowsOptions> = {},
  ): UseAnalysisBoardArrowsOptions {
    const nodes = buildNodes();
    return baseOptions({
      isGameMode: true,
      nodes,
      mainLine: [0, 1, 2],
      currentNodeId: 1,
      position: nodes.get(1)?.fen ?? START_FEN,
      currentMainlinePly: 1,
      focusedFlaw: { ply: 2, orientation: 'missed' },
      focusedPvLine: [3, 4],
      contextualTacticData: tacticLines(),
      contextualCurrentPly: 0,
      contextualOnStoredLine: false,
      ...overrides,
    });
  }

  function pvArrow(options: UseAnalysisBoardArrowsOptions): BoardArrow | undefined {
    const { result } = renderHook(() => useAnalysisBoardArrows(options));
    return (result.current.boardArrows ?? []).find(
      (a) => a.startSquare === 'g1' && a.endSquare === 'f3',
    );
  }

  it('Best line with a motif: numbered green countdown arrow and a tinted sideline', () => {
    const options = overlayOptions({ focusedLineHasMotif: true });
    const arrow = pvArrow(options);
    expect(arrow?.color).toBe(TAC_MISSED_ARROW);
    expect(arrow?.label).toBe(String(toDisplayDepth(MISSED_DEPTH)));
    expect(arrow?.labelColor).toBe(TAC_MISSED_LABEL);

    const { result } = renderHook(() => useAnalysisBoardArrows(options));
    expect(result.current.sidelineNodeColors.size).toBe(2);
    expect([...result.current.sidelineNodeColors.values()]).toEqual([TAC_MISSED, TAC_MISSED]);
    // The move list's check sits on the last tinted move, in the same color.
    expect(result.current.sidelineTacticEnd).toEqual({ nodeId: 4, color: TAC_MISSED });
  });

  // Phase 276 D-12 / AC-6: the line matches its button with or without a motif.
  it('Best line without a motif: the same green arrow, unlabelled, and no sideline tint', () => {
    const options = overlayOptions({ focusedLineHasMotif: false });
    const arrow = pvArrow(options);
    expect(arrow?.color).toBe(TAC_MISSED_ARROW);
    expect(arrow?.label).toBeUndefined();

    const { result } = renderHook(() => useAnalysisBoardArrows(options));
    expect(result.current.sidelineNodeColors.size).toBe(0);
    expect(result.current.sidelineTacticEnd).toBeNull();
  });

  it('Best line after its tactic has resolved: the lighter green payoff arrow, unlabelled', () => {
    // Step 2 into the PV is past the root display depth of a depth-0 tactic.
    const options = overlayOptions({
      focusedLineHasMotif: true,
      contextualTacticData: tacticLines({ missed_depth: 0, missed_tactic_ply_index: 0 }),
      contextualOnStoredLine: true,
      currentNodeId: 3,
      contextualCurrentPly: 1,
    });
    const { result } = renderHook(() => useAnalysisBoardArrows(options));
    const arrow = (result.current.boardArrows ?? []).find((a) => a.startSquare === 'b8' && a.endSquare === 'c6');
    expect(arrow?.color).toBe(TAC_MISSED_PAYOFF_ARROW);
    expect(arrow?.label).toBeUndefined();
  });

  // Punish line: the flaw 2.Qh5 (node 2) is answered by 2...Nc6 3.Bc4 (nodes 5-6). The
  // allowed PV forks at the flaw node itself; allowed_moves carries the flaw move first.
  function punishOptions(overrides: Partial<UseAnalysisBoardArrowsOptions> = {}): UseAnalysisBoardArrowsOptions {
    const nodes = buildNodes();
    const chess = new Chess(nodes.get(2)?.fen ?? START_FEN);
    (['Nc6', 'Bc4'] as const).forEach((san, i) => {
      const move = chess.move(san);
      nodes.set(5 + i, { id: 5 + i, san, fen: chess.fen(), from: move.from, to: move.to, parentId: i === 0 ? 2 : 5 });
    });
    return overlayOptions({
      nodes,
      currentNodeId: 2,
      position: nodes.get(2)?.fen ?? START_FEN,
      currentMainlinePly: 2,
      focusedFlaw: { ply: 2, orientation: 'allowed' },
      focusedPvLine: [5, 6],
      contextualTacticData: tacticLines({
        allowed_moves: ['Qh5', 'Nc6', 'Bc4'],
        allowed_depth: 0,
        allowed_tactic_ply_index: 1,
        allowed_motif: 'fork',
      }),
      ...overrides,
    });
  }
  function punishArrow(options: UseAnalysisBoardArrowsOptions): BoardArrow | undefined {
    const { result } = renderHook(() => useAnalysisBoardArrows(options));
    return (result.current.boardArrows ?? []).find((a) => a.startSquare === 'b8' && a.endSquare === 'c6');
  }

  it('Punish line with a motif: numbered Stockfish-blue arrow and a blue sideline tint', () => {
    const options = punishOptions({ focusedLineHasMotif: true });
    const arrow = punishArrow(options);
    expect(arrow?.color).toBe(TAC_ALLOWED_ARROW);
    expect(TAC_ALLOWED_ARROW).toBe(BEST_MOVE_ARROW);
    expect(arrow?.label).toBe(String(toDisplayDepth(0)));
    expect(arrow?.labelColor).toBe(TAC_ALLOWED_LABEL);

    const { result } = renderHook(() => useAnalysisBoardArrows(options));
    expect([...result.current.sidelineNodeColors.values()]).toEqual([TAC_ALLOWED]);
  });

  it('Punish line without a motif: the same blue arrow, unlabelled', () => {
    const arrow = punishArrow(punishOptions({ focusedLineHasMotif: false }));
    expect(arrow?.color).toBe(TAC_ALLOWED_ARROW);
    expect(arrow?.label).toBeUndefined();
  });

  it('Punish line after its tactic has resolved: the lighter blue payoff arrow', () => {
    const options = punishOptions({
      focusedLineHasMotif: true,
      contextualOnStoredLine: true,
      currentNodeId: 5,
      contextualCurrentPly: 1,
    });
    const { result } = renderHook(() => useAnalysisBoardArrows(options));
    const arrow = (result.current.boardArrows ?? []).find((a) => a.startSquare === 'f1' && a.endSquare === 'c4');
    expect(arrow?.color).toBe(PAYOFF_MOVE_ARROW);
    expect(arrow?.label).toBeUndefined();
  });

  // The countdown ends with a check mark on the punchline's target square, on the
  // position right after the punchline (step into the PV == root display depth).
  function resolvedMarkers(overrides: Partial<UseAnalysisBoardArrowsOptions>) {
    const options = overlayOptions({
      focusedLineHasMotif: true,
      contextualOnStoredLine: true,
      currentNodeId: 4,
      lastMove: { from: 'b8', to: 'c6' },
      ...overrides,
    });
    const { result } = renderHook(() => useAnalysisBoardArrows(options));
    return result.current.boardSquareMarkers.filter((m) => m.labelIcon === 'check');
  }
  const ROOT_DISPLAY_DEPTH = toDisplayDepth(MISSED_DEPTH);

  it('resolved position: check mark on the punchline square in the missed label color', () => {
    const markers = resolvedMarkers({ contextualCurrentPly: ROOT_DISPLAY_DEPTH });
    expect(markers).toEqual([
      { square: 'c6', labelIcon: 'check', labelColor: TAC_MISSED_LABEL },
    ]);
  });

  it('resolved position of an allowed tactic: allowed label color', () => {
    const allowedDepth = toDisplayDepth(MISSED_DEPTH);
    const markers = resolvedMarkers({
      focusedFlaw: { ply: 2, orientation: 'allowed' },
      contextualTacticData: tacticLines({ allowed_depth: MISSED_DEPTH, allowed_motif: 'fork' }),
      contextualCurrentPly: allowedDepth,
    });
    expect(markers.map((m) => m.labelColor)).toEqual([TAC_ALLOWED_LABEL]);
  });

  it('no check mark before the punchline or on the payoff moves after it', () => {
    expect(resolvedMarkers({ contextualCurrentPly: ROOT_DISPLAY_DEPTH - 1 })).toEqual([]);
    expect(resolvedMarkers({ contextualCurrentPly: ROOT_DISPLAY_DEPTH + 1 })).toEqual([]);
  });

  it('no check mark on a motif-less line (it has no countdown) or off the PV', () => {
    expect(
      resolvedMarkers({ contextualCurrentPly: ROOT_DISPLAY_DEPTH, focusedLineHasMotif: false }),
    ).toEqual([]);
    expect(
      resolvedMarkers({ contextualCurrentPly: ROOT_DISPLAY_DEPTH, contextualOnStoredLine: false }),
    ).toEqual([]);
  });

  // Truncated mates: the detector tags a forced mate whose stored PV is capped before the
  // mating move as "mate", with its depth on the last stored ply. That ply is not mate, so
  // neither the board nor the move list may mark the line as landed.
  it('a mate line that stops before the mate gets no check, on the board or in the move list', () => {
    const mateLine = tacticLines({ missed_motif: 'mate' });
    const endFen = buildNodes().get(4)?.fen ?? START_FEN;
    expect(
      resolvedMarkers({
        contextualTacticData: mateLine,
        contextualCurrentPly: ROOT_DISPLAY_DEPTH,
        position: endFen,
      }),
    ).toEqual([]);

    const { result } = renderHook(() =>
      useAnalysisBoardArrows(overlayOptions({ focusedLineHasMotif: true, contextualTacticData: mateLine })),
    );
    // The line keeps its tint: only the claim that it lands is dropped.
    expect(result.current.sidelineNodeColors.size).toBe(2);
    expect(result.current.sidelineTacticEnd).toBeNull();
  });

  it('a mate line that ends on checkmate gets its check on the board and in the move list', () => {
    // Fool's mate: 1.f3 e5 2.g4 (nodes 0-2); the missed PV is 2...Qh4# (node 3).
    const chess = new Chess();
    const nodes = new Map<NodeId, MoveNode>();
    (['f3', 'e5', 'g4', 'Qh4#'] as const).forEach((san, id) => {
      const move = chess.move(san);
      nodes.set(id, { id, san, fen: chess.fen(), from: move.from, to: move.to, parentId: id === 0 ? null : id - 1 });
    });
    const mateFen = nodes.get(3)?.fen ?? START_FEN;
    const options = baseOptions({
      isGameMode: true,
      nodes,
      mainLine: [0, 1, 2],
      currentNodeId: 3,
      position: mateFen,
      lastMove: { from: 'd8', to: 'h4' },
      currentMainlinePly: 2,
      focusedFlaw: { ply: 3, orientation: 'missed' },
      focusedPvLine: [3],
      contextualTacticData: tacticLines({
        missed_moves: ['Qh4#'],
        missed_depth: 0,
        missed_tactic_ply_index: 0,
        missed_motif: 'mate',
      }),
      contextualOnStoredLine: true,
      contextualCurrentPly: toDisplayDepth(0),
    });
    const { result } = renderHook(() => useAnalysisBoardArrows(options));
    expect(result.current.sidelineTacticEnd).toEqual({ nodeId: 3, color: TAC_MISSED });
    expect(result.current.boardSquareMarkers.filter((m) => m.labelIcon === 'check')).toEqual([
      { square: 'h4', labelIcon: 'check', labelColor: TAC_MISSED_LABEL },
    ]);
  });

  it('gate false with null depth and ply index: still no fake "1" label', () => {
    const options = overlayOptions({
      focusedLineHasMotif: false,
      contextualTacticData: tacticLines({ missed_depth: null, missed_tactic_ply_index: null }),
    });
    const arrow = pvArrow(options);
    expect(arrow?.color).toBe(TAC_MISSED_ARROW);
    expect(arrow?.label).toBeUndefined();
  });
});

// Phase 276 D-01 / D-09 / D-10 (AC-1, AC-2): on a main-line move the game stored as an
// inaccuracy, a mistake or a blunder, a green arrow shows the engine's best move from the
// position BEFORE that move, i.e. eval_series[ply].best_move with no ply shift.
describe('useAnalysisBoardArrows — green should-have-played arrow', () => {
  // Main line 1.e4 e5 2.Qh5 Nc6 (nodes 0-3); sideline 2.Nf3 (node 4) off node 1.
  function buildNodes(): Map<NodeId, MoveNode> {
    const chess = new Chess();
    const nodes = new Map<NodeId, MoveNode>();
    const play = (id: NodeId, san: string, parentId: NodeId | null): void => {
      const move = chess.move(san);
      nodes.set(id, { id, san, fen: chess.fen(), from: move.from, to: move.to, parentId });
    };
    play(0, 'e4', null);
    play(1, 'e5', 0);
    const afterE5 = chess.fen();
    play(2, 'Qh5', 1);
    play(3, 'Nc6', 2);
    chess.load(afterE5);
    play(4, 'Nf3', 1);
    return nodes;
  }
  const MAIN_LINE: NodeId[] = [0, 1, 2, 3];

  const point = (ply: number, best_move: string | null): EvalPoint => ({
    ply,
    es: 0.5,
    eval_cp: 20,
    eval_mate: null,
    clock_seconds: null,
    move_seconds: null,
    best_move,
    best_move_tier: null,
    maia_prob: null,
  });
  // A distinct best move per ply, so reading the wrong row (ply +- 1) cannot pass.
  const EVAL_SERIES: EvalPoint[] = [point(0, 'd2d4'), point(1, 'c7c5'), point(2, 'g1f3'), point(3, 'g7g6')];

  const flaw = (ply: number, severity: FlawSeverity): FlawMarker => ({
    ply,
    severity,
    tags: [],
    is_user: ply % 2 === 0,
    move_san: null,
    allowed_tactic_motif: null,
    allowed_tactic_confidence: null,
    allowed_tactic_depth: null,
    missed_tactic_motif: null,
    missed_tactic_confidence: null,
    missed_tactic_depth: null,
  });

  function options(
    nodeId: NodeId | null,
    overrides: Partial<UseAnalysisBoardArrowsOptions> = {},
  ): UseAnalysisBoardArrowsOptions {
    const nodes = buildNodes();
    return baseOptions({
      isGameMode: true,
      nodes,
      mainLine: MAIN_LINE,
      isOnMainLine: (id) => MAIN_LINE.includes(id),
      currentNodeId: nodeId,
      position: nodeId === null ? START_FEN : (nodes.get(nodeId)?.fen ?? START_FEN),
      currentMainlinePly: nodeId === null ? -1 : MAIN_LINE.indexOf(nodeId),
      lastMove: null,
      evalSeries: EVAL_SERIES,
      flawMarkers: [flaw(2, 'blunder')],
      ...overrides,
    });
  }
  function greenArrows(opts: UseAnalysisBoardArrowsOptions): BoardArrow[] {
    const { result } = renderHook(() => useAnalysisBoardArrows(opts));
    return (result.current.boardArrows ?? []).filter((a) => a.layerKey === SHOULD_HAVE_PLAYED_LAYER_KEY);
  }

  it.each<FlawSeverity>(['inaccuracy', 'mistake', 'blunder'])(
    'a white %s gets one green arrow on eval_series[ply].best_move',
    (severity) => {
      const arrows = greenArrows(options(2, { flawMarkers: [flaw(2, severity)] }));
      expect(arrows).toHaveLength(1);
      expect(arrows[0]).toMatchObject({
        startSquare: 'g1',
        endSquare: 'f3',
        color: TAC_MISSED_ARROW,
        layerKey: SHOULD_HAVE_PLAYED_LAYER_KEY,
      });
      expect(arrows[0]?.label).toBeUndefined();
    },
  );

  it.each<FlawSeverity>(['inaccuracy', 'mistake', 'blunder'])(
    'a black %s gets the arrow too (both players, D-09)',
    (severity) => {
      const arrows = greenArrows(options(3, { flawMarkers: [flaw(3, severity)] }));
      expect(arrows).toHaveLength(1);
      expect(arrows[0]).toMatchObject({ startSquare: 'g7', endSquare: 'g6' });
    },
  );

  it('joins the engine and next-move arrows instead of replacing them', () => {
    const { result } = renderHook(() => useAnalysisBoardArrows(options(2)));
    const arrows = result.current.boardArrows ?? [];
    expect(arrows.some((a) => a.layerKey === 'sf-0')).toBe(true);
    expect(arrows.some((a) => a.layerKey === 'fc-0')).toBe(true);
    expect(arrows.some((a) => a.onTop)).toBe(true);
    expect(arrows.filter((a) => a.layerKey === SHOULD_HAVE_PLAYED_LAYER_KEY)).toHaveLength(1);
  });

  // Owner, 2026-12-06: a tactic's depth number shows on the flawed move before its line is
  // opened. Missed on the green arrow, allowed on the opponent's stored reply.
  describe('tactic depth counters before a line is opened', () => {
    const tacticFlaw = (overrides: Partial<FlawMarker>): FlawMarker => ({ ...flaw(2, 'blunder'), ...overrides });
    const MISSED = { missed_tactic_motif: 'fork', missed_tactic_confidence: 90, missed_tactic_depth: 1 };
    const ALLOWED = { allowed_tactic_motif: 'fork', allowed_tactic_confidence: 90, allowed_tactic_depth: 2 };
    const arrowsOf = (opts: UseAnalysisBoardArrowsOptions): BoardArrow[] => {
      const { result } = renderHook(() => useAnalysisBoardArrows(opts));
      return result.current.boardArrows ?? [];
    };
    const labelled = (arrows: BoardArrow[]): BoardArrow[] => arrows.filter((a) => a.label !== undefined);

    it('a missed tactic puts its depth on the green arrow, in the missed label color', () => {
      const arrows = arrowsOf(options(2, { flawMarkers: [tacticFlaw(MISSED)] }));
      const green = arrows.find((a) => a.layerKey === SHOULD_HAVE_PLAYED_LAYER_KEY);
      expect(green).toMatchObject({ startSquare: 'g1', endSquare: 'f3', label: '2', labelColor: TAC_MISSED_LABEL });
      expect(labelled(arrows)).toHaveLength(1);
    });

    it('a flaw without a tactic gets no number', () => {
      expect(labelled(arrowsOf(options(2)))).toHaveLength(0);
    });

    it('an allowed tactic labels the Stockfish arrow that already shows the reply (best_move[ply + 1])', () => {
      const arrows = arrowsOf(
        options(2, { flawMarkers: [tacticFlaw(ALLOWED)], stockfishArrowLines: [pvLine(1, 'g7g6'), pvLine(2, 'd7d5')] }),
      );
      expect(labelled(arrows)).toEqual([
        expect.objectContaining({ layerKey: 'sf-0', startSquare: 'g7', endSquare: 'g6', label: '3', labelColor: TAC_ALLOWED_LABEL }),
      ]);
      // No second arrow on the reply's squares.
      expect(arrows.filter((a) => a.startSquare === 'g7' && a.endSquare === 'g6')).toHaveLength(1);
    });

    it.each([
      ['the live top move differs', { stockfishArrowLines: [pvLine(1, 'd7d5')] }],
      ['Stockfish is off', { engineEnabled: false }],
      ['Stockfish draws no arrows', { sfArrowCount: 0 }],
    ] as const)('when %s the reply gets its own labelled blue arrow', (_case, overrides) => {
      const arrows = arrowsOf(options(2, { flawMarkers: [tacticFlaw(ALLOWED)], ...overrides }));
      expect(labelled(arrows)).toEqual([
        expect.objectContaining({
          layerKey: ALLOWED_REPLY_LAYER_KEY,
          startSquare: 'g7',
          endSquare: 'g6',
          color: TAC_ALLOWED_ARROW,
          label: '3',
          labelColor: TAC_ALLOWED_LABEL,
        }),
      ]);
    });

    it('both tactics on one flaw: two numbers, one per arrow', () => {
      const arrows = arrowsOf(options(2, { flawMarkers: [tacticFlaw({ ...MISSED, ...ALLOWED })] }));
      expect(labelled(arrows).map((a) => [a.endSquare, a.label]).sort()).toEqual([['f3', '2'], ['g6', '3']]);
    });

    it('no numbers on a clean move, off the main line, or under the move-quality hover', () => {
      const flawMarkers = [tacticFlaw({ ...MISSED, ...ALLOWED })];
      expect(labelled(arrowsOf(options(1, { flawMarkers })))).toHaveLength(0);
      expect(labelled(arrowsOf(options(4, { flawMarkers })))).toHaveLength(0);
      expect(
        labelled(arrowsOf(options(2, { flawMarkers, hoveredQualityMoves: [{ san: 'Nc6', color: '#ff0000' }] }))),
      ).toHaveLength(0);
    });
  });

  // Owner, 2026-12-06: both game-move arrows are settings (Settings > Board).
  it('each of the two game-move arrows follows its own setting', () => {
    const arrowsWith = (overrides: Partial<UseAnalysisBoardArrowsOptions>): BoardArrow[] => {
      const { result } = renderHook(() => useAnalysisBoardArrows(options(2, overrides)));
      return result.current.boardArrows ?? [];
    };
    const isGreen = (a: BoardArrow): boolean => a.layerKey === SHOULD_HAVE_PLAYED_LAYER_KEY;
    const isWhite = (a: BoardArrow): boolean => a.color === NEXT_MOVE_ARROW;

    const greenOff = arrowsWith({ bestMoveArrowEnabled: false });
    expect(greenOff.some(isGreen)).toBe(false);
    expect(greenOff.some(isWhite)).toBe(true);

    const whiteOff = arrowsWith({ nextMoveArrowEnabled: false });
    expect(whiteOff.some(isGreen)).toBe(true);
    expect(whiteOff.some(isWhite)).toBe(false);

    // Both off: the engine arrows are untouched.
    const bothOff = arrowsWith({ nextMoveArrowEnabled: false, bestMoveArrowEnabled: false });
    expect(bothOff.some(isGreen) || bothOff.some(isWhite)).toBe(false);
    expect(bothOff.some((a) => a.layerKey === 'sf-0')).toBe(true);
  });

  // Owner, 2026-12-06: the arrow recedes beside the engine arrows. Its own, more
  // transparent token (not the Best line's), and the white next-move arrow's width.
  it('is as thin as the white next-move arrow, in the Best-line green and alpha', () => {
    const { result } = renderHook(() => useAnalysisBoardArrows(options(2)));
    const arrows = result.current.boardArrows ?? [];
    const green = arrows.find((a) => a.layerKey === SHOULD_HAVE_PLAYED_LAYER_KEY);
    const white = arrows.find((a) => a.color === NEXT_MOVE_ARROW);
    const stockfish = arrows.find((a) => a.layerKey === 'sf-0');
    expect(white).toBeDefined();
    expect(green?.width).toBe(white?.width);
    expect(green?.width).toBeLessThan(stockfish?.width ?? 0);
    expect(green?.color).toBe(TAC_MISSED_ARROW);
  });

  it('not on a best, good or book move (no flaw marker on the ply)', () => {
    expect(greenArrows(options(2, { flawMarkers: [] }))).toHaveLength(0);
    expect(greenArrows(options(2, { flawMarkers: null }))).toHaveLength(0);
    // The flaw sits on another ply.
    expect(greenArrows(options(1))).toHaveLength(0);
  });

  it('not at the root', () => {
    expect(greenArrows(options(null, { flawMarkers: [flaw(0, 'blunder')] }))).toHaveLength(0);
  });

  it('drawn on the load commit, while isOnMainLine still reads the previous (empty) tree', () => {
    // useAnalysisBoard syncs the ref behind isOnMainLine in a post-render effect, so on the
    // commit a deep link loads the game it answers false for every node.
    expect(greenArrows(options(2, { isOnMainLine: () => false }))).toHaveLength(1);
  });

  it('not on a sideline node', () => {
    // Node 4 (2.Nf3) forks off ply 1; a stale mainline ply must not leak an arrow either.
    expect(greenArrows(options(4))).toHaveLength(0);
    expect(greenArrows(options(4, { currentMainlinePly: 2 }))).toHaveLength(0);
  });

  it('not with a null best_move', () => {
    const series = EVAL_SERIES.map((p) => (p.ply === 2 ? { ...p, best_move: null } : p));
    expect(greenArrows(options(2, { evalSeries: series }))).toHaveLength(0);
    expect(greenArrows(options(2, { evalSeries: null }))).toHaveLength(0);
  });

  it('not when best_move is the played move', () => {
    // 2.Qh5 itself: d1h5.
    const series = EVAL_SERIES.map((p) => (p.ply === 2 ? { ...p, best_move: 'd1h5' } : p));
    expect(greenArrows(options(2, { evalSeries: series }))).toHaveLength(0);
  });

  it('not while a Best / Punish line overlay is active', () => {
    // Punish line focused at the flaw node itself (its fork position).
    const nodes = buildNodes();
    const chess = new Chess(nodes.get(2)?.fen ?? START_FEN);
    const reply = chess.move('Nf6');
    nodes.set(5, { id: 5, san: 'Nf6', fen: chess.fen(), from: reply.from, to: reply.to, parentId: 2 });
    const opts = options(2, {
      nodes,
      focusedFlaw: { ply: 2, orientation: 'allowed' },
      focusedPvLine: [5],
      focusedLineHasMotif: false,
      contextualTacticData: {
        missed_moves: null,
        missed_depth: null,
        missed_tactic_ply_index: null,
        missed_motif: null,
        missed_eval_cp: null,
        missed_eval_mate: null,
        allowed_moves: ['Qh5', 'Nf6'],
        allowed_depth: null,
        allowed_tactic_ply_index: null,
        allowed_motif: null,
        allowed_eval_cp: null,
        allowed_eval_mate: null,
        position_fen: START_FEN,
        flaw_move_san: 'Qh5',
        best_move_uci: null,
        flaw_ply: 2,
        flaw_severity: 'blunder',
      },
    });
    const { result } = renderHook(() => useAnalysisBoardArrows(opts));
    const arrows = result.current.boardArrows ?? [];
    // The line's own (blue) arrow is there, the green one is not.
    expect(arrows.some((a) => a.startSquare === 'g8' && a.endSquare === 'f6')).toBe(true);
    expect(arrows.filter((a) => a.layerKey === SHOULD_HAVE_PLAYED_LAYER_KEY)).toHaveLength(0);
  });

  it('not while the move-quality hover preview is active', () => {
    const opts = options(2, { hoveredQualityMoves: [{ san: 'Nc6', color: '#ffffff' }] });
    const { result } = renderHook(() => useAnalysisBoardArrows(opts));
    const arrows = result.current.boardArrows ?? [];
    expect(arrows).toHaveLength(1); // the hovered move only
    expect(arrows.filter((a) => a.layerKey === SHOULD_HAVE_PLAYED_LAYER_KEY)).toHaveLength(0);
  });

  it('not in free analysis (no game loaded)', () => {
    expect(greenArrows(options(2, { isGameMode: false }))).toHaveLength(0);
  });
});

// Phase 273 D-68: the Threat Check grader's threats, behind the beta Settings > Board switch.
describe('useAnalysisBoardArrows — threat arrows', () => {
  const threatArrows = (overrides: Partial<UseAnalysisBoardArrowsOptions>): BoardArrow[] => {
    const { result } = renderHook(() => useAnalysisBoardArrows(baseOptions(overrides)));
    return (result.current.boardArrows ?? []).filter((a) => a.layerKey === 'threat');
  };

  it('draws none without threats', () => {
    expect(threatArrows({})).toHaveLength(0);
  });

  it('draws every threat alike: red and solid, none dimmed (the key is not ranked)', () => {
    const arrows = threatArrows({ threatUcis: ['c6d4', 'e5d4'] });
    expect(arrows.map((a) => `${a.startSquare}${a.endSquare}`)).toEqual(['c6d4', 'e5d4']);
    expect(arrows.every((a) => a.color === ANALYSIS_THREAT_ARROW)).toBe(true);
    expect(arrows.every((a) => a.opacity === undefined)).toBe(true);
  });

  it('draws a smaller threat thin and as opaque as the key, beneath it (D-70, 282 D-29)', () => {
    const { result } = renderHook(() =>
      useAnalysisBoardArrows(baseOptions({ threatUcis: ['e5f4'], smallerThreatUcis: ['e5d4', 'd8d4'] })),
    );
    const arrows = (result.current.boardArrows ?? []).filter((a) => a.layerKey?.startsWith('threat'));
    // The smaller ones first, so the key paints over them.
    expect(arrows.map((a) => `${a.startSquare}${a.endSquare}:${a.layerKey}`)).toEqual([
      'e5d4:threat-smaller',
      'd8d4:threat-smaller',
      'e5f4:threat',
    ]);
    expect(arrows.every((a) => a.color === ANALYSIS_THREAT_ARROW)).toBe(true);
    expect(arrows.every((a) => a.opacity === undefined)).toBe(true);
    expect(arrows.map((a) => a.width)).toEqual([SMALLER_THREAT_ARROW_WIDTH, SMALLER_THREAT_ARROW_WIDTH, 0.5]);
  });

  it('draws the wrong arrow of a Sparring turn in the neutral colour, beside the threat (Phase 288 D-74)', () => {
    const { result } = renderHook(() =>
      useAnalysisBoardArrows(baseOptions({ threatUcis: ['e5d4'], wrongThreatUci: 'c8b7' })),
    );
    const wrong = result.current.boardArrows.filter((arrow) => arrow.layerKey === 'threat-wrong');
    expect(wrong).toMatchObject([{ startSquare: 'c8', endSquare: 'b7', color: THREAT_CHECK_ARROW_DRAWN_WRONG }]);
    expect(result.current.boardArrows.filter((arrow) => arrow.color === ANALYSIS_THREAT_ARROW)).toHaveLength(1);
  });

  it('keeps the engine arrows beside them and yields to the hover preview', () => {
    const { result } = renderHook(() => useAnalysisBoardArrows(baseOptions({ threatUcis: ['d8d4'] })));
    expect((result.current.boardArrows ?? []).some((a) => a.layerKey === 'sf-0')).toBe(true);
    expect(threatArrows({ threatUcis: ['d8d4'], hoveredQualityMoves: [{ san: 'e4', color: '#ff0000' }] })).toHaveLength(0);
  });
});

describe('useAnalysisBoardArrows — end-of-game badges', () => {
  const RESIGNED = {
    termination: 'resignation',
    user_result: 'win' as const,
    user_color: 'white',
    ply_count: 2,
    moves: ['e4', 'e5'],
  };
  const endMarkers = (overrides: Partial<UseAnalysisBoardArrowsOptions>) => {
    const { result } = renderHook(() => useAnalysisBoardArrows(baseOptions(overrides)));
    return result.current.boardSquareMarkers.filter((m) => m.gameEnd !== undefined);
  };

  it("marks the loser's king on the game's last move only", () => {
    expect(endMarkers({ finishedGame: RESIGNED, currentMainlinePly: 1 })).toEqual([
      { square: 'e8', gameEnd: 'resignation' },
    ]);
    // An earlier move, a sideline (-1), and a move the user added after the game's end.
    for (const currentMainlinePly of [0, -1, 2]) {
      expect(endMarkers({ finishedGame: RESIGNED, currentMainlinePly })).toEqual([]);
    }
  });

  it('marks checkmate on any line, also without a game', () => {
    const position = 'rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3';
    expect(endMarkers({ position })).toEqual([{ square: 'e1', gameEnd: 'checkmate' }]);
  });
});
