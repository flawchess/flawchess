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
  useAnalysisBoardArrows,
  type UseAnalysisBoardArrowsOptions,
} from '@/hooks/analysis/useAnalysisBoardArrows';
import type { BoardArrow } from '@/components/board/ChessBoard';
import type { PvLine } from '@/hooks/uciParser';
import type { RankedLine } from '@/lib/engine/types';
import type { MoveNode, NodeId } from '@/hooks/useAnalysisBoard';
import type { TacticLinesResponse } from '@/types/library';
import { toDisplayDepthForOrientation } from '@/lib/tacticDepth';
import {
  TAC_MISSED,
  TAC_MISSED_LABEL,
  TAC_ALLOWED_LABEL,
  PAYOFF_MOVE_ARROW,
  BEST_MOVE_ARROW,
  FLAWCHESS_ENGINE_ARROW,
  ARROW_OPACITY,
  STOCKFISH_PRIMARY_ALPHA,
  FLAWCHESS_PRIMARY_ALPHA,
  STOCKFISH_SECONDARY_LINE,
} from '@/lib/theme';
import {
  ENGINE_ARROW_GRADE_MIN_DEPTH,
  gradeEngineLines,
  stockfishSecondaryArrowColor,
  flawChessSecondaryArrowColor,
  secondaryArrowAlpha,
} from '@/lib/engineArrowGrades';
import { DEFAULT_FC_ARROWS, DEFAULT_SF_ARROWS } from '@/lib/engineSettings';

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
    focusedFlaw: null,
    contextualTacticData: null,
    contextualOnStoredLine: false,
    contextualCurrentPly: 0,
    focusedPvLine: [],
    focusedLineHasMotif: true,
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

  it('post-gate: sf-0 stays solid with a primary-alpha best badge, secondaries take the graded color and same-alpha badge', () => {
    const { boardArrows, boardSquareMarkers } = markersFor({ sfArrowCount: 3 });
    const sf = (boardArrows ?? []).filter((a) => a.layerKey?.startsWith('sf-'));
    expect(byKey(sf, 'sf-0')?.color).toBe(BEST_MOVE_ARROW);
    const g1 = grades[1];
    const g2 = grades[2];
    expect(g1).not.toBeNull();
    expect(g2).not.toBeNull();
    expect(byKey(sf, 'sf-1')?.color).toBe(stockfishSecondaryArrowColor(g1 ?? null));
    expect(byKey(sf, 'sf-2')?.color).toBe(stockfishSecondaryArrowColor(g2 ?? null));
    const e4 = boardSquareMarkers.find((m) => m.square === 'e4');
    const d4 = boardSquareMarkers.find((m) => m.square === 'd4');
    const f3 = boardSquareMarkers.find((m) => m.square === 'f3');
    expect(e4).toEqual({ square: 'e4', best: true, opacity: STOCKFISH_PRIMARY_ALPHA * ARROW_OPACITY });
    expect(d4?.opacity).toBe((g1?.alpha ?? 0) * ARROW_OPACITY);
    expect(f3?.opacity).toBe((g2?.alpha ?? 0) * ARROW_OPACITY);
    expect(f3?.severity).toBe('blunder');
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

  it('gate true: numbered TAC_MISSED countdown arrow and a tinted sideline', () => {
    const options = overlayOptions({ focusedLineHasMotif: true });
    const arrow = pvArrow(options);
    expect(arrow?.color).toBe(TAC_MISSED);
    expect(arrow?.label).toBe(String(toDisplayDepthForOrientation(MISSED_DEPTH, 'missed', false)));

    const { result } = renderHook(() => useAnalysisBoardArrows(options));
    expect(result.current.sidelineNodeColors.size).toBe(2);
    expect([...result.current.sidelineNodeColors.values()]).toEqual([TAC_MISSED, TAC_MISSED]);
    // The move list's check sits on the last tinted move, in the same color.
    expect(result.current.sidelineTacticEnd).toEqual({ nodeId: 4, color: TAC_MISSED });
  });

  it('gate false: plain unlabelled payoff arrow and no sideline tint', () => {
    const options = overlayOptions({ focusedLineHasMotif: false });
    const arrow = pvArrow(options);
    expect(arrow?.color).toBe(PAYOFF_MOVE_ARROW);
    expect(arrow?.label).toBeUndefined();

    const { result } = renderHook(() => useAnalysisBoardArrows(options));
    expect(result.current.sidelineNodeColors.size).toBe(0);
    expect(result.current.sidelineTacticEnd).toBeNull();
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
  const ROOT_DISPLAY_DEPTH = toDisplayDepthForOrientation(MISSED_DEPTH, 'missed', false);

  it('resolved position: check mark on the punchline square in the missed label color', () => {
    const markers = resolvedMarkers({ contextualCurrentPly: ROOT_DISPLAY_DEPTH });
    expect(markers).toEqual([
      { square: 'c6', labelIcon: 'check', labelColor: TAC_MISSED_LABEL },
    ]);
  });

  it('resolved position of an allowed tactic: allowed label color', () => {
    const allowedDepth = toDisplayDepthForOrientation(MISSED_DEPTH, 'allowed', false);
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
      contextualCurrentPly: toDisplayDepthForOrientation(0, 'missed', false),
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
    expect(arrow?.color).toBe(PAYOFF_MOVE_ARROW);
    expect(arrow?.label).toBeUndefined();
  });
});
