// @vitest-environment jsdom
//
// Blue best-move arrow source contract:
//   - The blue arrow is the engine's best move FROM the displayed position. The
//     board at mainLine[k] is the position after move k, so its best move is the
//     NEXT eval-series row, best_move[k+1] (not best_move[k], which is the move that
//     led INTO the shown position). It renders IMMEDIATELY from the precomputed
//     value — no wait for the live engine.
//   - When best_move is null (non-flaw lichess-eval-only plies), the blue falls
//     back to the live engine's top line (pvLines[0]).
import { renderHook } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { useGameOverlay } from '@/hooks/useGameOverlay';
import {
  BEST_MOVE_ARROW,
  TAC_ALLOWED_ARROW,
  TAC_ALLOWED_LABEL,
  TAC_MISSED_ARROW,
  TAC_MISSED_LABEL,
} from '@/lib/theme';
import type { EvalPoint, FlawMarker } from '@/types/library';
import type { PvLine } from '@/hooks/uciParser';

const pt = (ply: number, best_move: string | null): EvalPoint => ({
  ply,
  es: 0.5,
  eval_cp: 20,
  eval_mate: null,
  clock_seconds: null,
  move_seconds: null,
  best_move,
});

const mainLine = [10, 11, 12];
const isOnMainLine = (id: number) => mainLine.includes(id);

const base = {
  enabled: true,
  engineEnabled: true,
  flawMarkers: [],
  mainLine,
  isOnMainLine,
  lastMove: { from: 'e2', to: 'e4' },
  engineEvalCp: null,
  engineEvalMate: null,
  engineDepth: 0,
};

describe('useGameOverlay blue-arrow source', () => {
  it('uses the precomputed best_move immediately (engine empty)', () => {
    const { result } = renderHook(() =>
      useGameOverlay({
        ...base,
        evalSeries: [pt(0, 'e2e4'), pt(1, 'e7e5'), pt(2, 'g1f3')],
        currentNodeId: 11, // mainLine[1] (k=1) → best from here = eval_series[2].best_move = g1f3
        enginePvLines: [], // engine has NOT reported
      }),
    );
    const blue = result.current.boardArrows?.find((a) => a.color === BEST_MOVE_ARROW);
    expect(blue).toMatchObject({ startSquare: 'g1', endSquare: 'f3' });
    expect(result.current.usingPrecomputed).toBe(true);
  });

  it('falls back to the live engine best move when best_move is null', () => {
    const enginePvLines: PvLine[] = [
      { moves: ['c2c4'], multipv: 1, depth: 12, evalCp: 20, evalMate: null },
      { moves: ['d2d4'], multipv: 2, depth: 12, evalCp: 10, evalMate: null },
    ];
    const { result } = renderHook(() =>
      useGameOverlay({
        ...base,
        evalSeries: [pt(0, null), pt(1, null), pt(2, null)], // eval present, best_move null
        currentNodeId: 11,
        enginePvLines,
      }),
    );
    const blue = result.current.boardArrows?.find((a) => a.color === BEST_MOVE_ARROW);
    expect(blue).toMatchObject({ startSquare: 'c2', endSquare: 'c4' });
  });

  it('suppresses the blue best-move arrow when Stockfish is toggled off', () => {
    const { result } = renderHook(() =>
      useGameOverlay({
        ...base,
        engineEnabled: false,
        evalSeries: [pt(0, 'e2e4'), pt(1, 'e7e5'), pt(2, 'g1f3')], // precomputed best present
        currentNodeId: 11,
        enginePvLines: [
          { moves: ['c2c4'], multipv: 1, depth: 12, evalCp: 20, evalMate: null },
          { moves: ['d2d4'], multipv: 2, depth: 12, evalCp: 10, evalMate: null },
        ],
      }),
    );
    const arrows = result.current.boardArrows ?? [];
    // Neither the precomputed blue best nor an arrow for the live second line show while off.
    expect(arrows.find((a) => a.color === BEST_MOVE_ARROW)).toBeUndefined();
    expect(arrows.find((a) => a.startSquare === 'd2' && a.endSquare === 'd4')).toBeUndefined();
  });

  it('never draws a second-best arrow for enginePvLines[1], engine on (that arrow was retired)', () => {
    const { result } = renderHook(() =>
      useGameOverlay({
        ...base,
        engineEnabled: true,
        evalSeries: [pt(0, 'e2e4'), pt(1, 'e7e5'), pt(2, 'g1f3')],
        currentNodeId: 11,
        enginePvLines: [
          { moves: ['c2c4'], multipv: 1, depth: 12, evalCp: 20, evalMate: null },
          { moves: ['d2d4'], multipv: 2, depth: 12, evalCp: 10, evalMate: null },
        ],
      }),
    );
    const arrows = result.current.boardArrows ?? [];
    // The precomputed blue best (g1f3) still draws; the live second line (d2d4) does not.
    expect(arrows.find((a) => a.color === BEST_MOVE_ARROW)).toMatchObject({
      startSquare: 'g1',
      endSquare: 'f3',
    });
    expect(arrows.find((a) => a.startSquare === 'd2' && a.endSquare === 'd4')).toBeUndefined();
  });

  it('keeps the allowed-tactic reply arrow even when Stockfish is toggled off', () => {
    const allowedFork: FlawMarker = {
      ply: 1,
      severity: 'blunder',
      tags: [],
      is_user: true,
      move_san: 'Nf3',
      allowed_tactic_motif: 'fork',
      allowed_tactic_confidence: 1,
      allowed_tactic_depth: 2,
      missed_tactic_motif: null,
      missed_tactic_confidence: null,
      missed_tactic_depth: null,
    };
    const { result } = renderHook(() =>
      useGameOverlay({
        ...base,
        engineEnabled: false,
        flawMarkers: [allowedFork],
        evalSeries: [pt(0, 'a2a3'), pt(1, 'd2d4'), pt(2, 'g1f3')],
        currentNodeId: 11,
        enginePvLines: [],
      }),
    );
    const arrows = result.current.boardArrows ?? [];
    // The labelled opponent-response arrow is part of the flaw overlay, not a live
    // engine suggestion, so it survives the Stockfish toggle. It is the Stockfish blue
    // (Phase 276 D-03): the depth number alone marks the tactic.
    expect(arrows.find((a) => a.startSquare === 'g1' && a.endSquare === 'f3')).toMatchObject({
      color: TAC_ALLOWED_ARROW,
      label: '3',
      labelColor: TAC_ALLOWED_LABEL,
    });
  });

  it('suppresses the plain reply arrow of a flaw without an allowed tactic when Stockfish is off', () => {
    const plainFlaw: FlawMarker = {
      ply: 1,
      severity: 'mistake',
      tags: [],
      is_user: true,
      move_san: 'Nf3',
      allowed_tactic_motif: null,
      allowed_tactic_confidence: null,
      allowed_tactic_depth: null,
      missed_tactic_motif: null,
      missed_tactic_confidence: null,
      missed_tactic_depth: null,
    };
    const { result } = renderHook(() =>
      useGameOverlay({
        ...base,
        engineEnabled: false,
        flawMarkers: [plainFlaw],
        evalSeries: [pt(0, 'a2a3'), pt(1, 'd2d4'), pt(2, 'g1f3')],
        currentNodeId: 11,
        enginePvLines: [],
      }),
    );
    const arrows = result.current.boardArrows ?? [];
    expect(arrows.find((a) => a.startSquare === 'g1' && a.endSquare === 'f3')).toBeUndefined();
  });
});

// ── Should-have-played arrow: colour rule and ply parity (Phase 276 AC-4) ────────
//
// One colour rule: the should-have-played arrow is GREEN and the opponent's best reply is
// the Stockfish BLUE, with or without a tactic; the depth label alone marks a tactic.
//
// The recurring off-by-one guard. At a flaw ply k the green arrow must be the engine best
// move FROM the pre-flaw DECISION position mainLine[k-1], i.e. eval_series[k].best_move
// (bestMoveByPly.get(k)), which is the SAME move FlawCard's best-move arrow shows. It must
// be DISTINCT from the blue following-best, which is the best move from the displayed
// post-flaw position mainLine[k] = eval_series[k+1] (bestMoveByPly.get(k+1)). The fixture
// gives every ply a different best_move so an off-by-one (using get(k+1) or get(k-1) for
// the green) is caught.
describe('useGameOverlay should-have-played arrow', () => {
  const missedFork = (ply: number): FlawMarker => ({
    ply,
    severity: 'blunder',
    tags: [],
    is_user: true,
    move_san: 'Nf3',
    allowed_tactic_motif: null,
    allowed_tactic_confidence: null,
    allowed_tactic_depth: null,
    missed_tactic_motif: 'fork',
    missed_tactic_confidence: 90,
    missed_tactic_depth: 2,
  });
  const noTactic = (ply: number): FlawMarker => ({
    ...missedFork(ply),
    missed_tactic_motif: null,
    missed_tactic_confidence: null,
    missed_tactic_depth: null,
  });

  // Per-ply distinct best moves: get(1)=d2d4 (best from decision mainLine[0]) is the
  // should-have-played move; get(2)=g1f3 (best from displayed mainLine[1]) is the blue
  // following-best. a2a3 at ply 0 only exists to keep every row distinct.
  const evalSeries = [pt(0, 'a2a3'), pt(1, 'd2d4'), pt(2, 'g1f3')];

  const arrowsAt = (flawMarkers: FlawMarker[], lastMove = base.lastMove) =>
    renderHook(() =>
      useGameOverlay({
        ...base,
        lastMove,
        flawMarkers, // a flaw at ply 1 = displayed node mainLine[1]
        evalSeries,
        currentNodeId: 11, // mainLine[1], k=1
        enginePvLines: [],
      }),
    ).result.current;
  const green = (arrows: { color: string }[]) => arrows.filter((a) => a.color === TAC_MISSED_ARROW);

  it('with a missed tactic: green at the decision-position best move, with the depth label', () => {
    const arrows = arrowsAt([missedFork(1)]).boardArrows ?? [];
    const shouldHave = arrows.find((a) => a.startSquare === 'd2' && a.endSquare === 'd4');
    const reply = arrows.find((a) => a.startSquare === 'g1' && a.endSquare === 'f3');
    // Green = best from the DECISION position mainLine[0] = eval_series[1].best_move.
    expect(shouldHave).toMatchObject({ color: TAC_MISSED_ARROW, label: '3', labelColor: TAC_MISSED_LABEL });
    // Blue following-best = best from the displayed mainLine[1] = eval_series[2].best_move.
    expect(reply).toMatchObject({ color: TAC_ALLOWED_ARROW });
    expect(reply?.label).toBeUndefined(); // the missed depth rides the green arrow, not blue
    expect(green(arrows)).toHaveLength(1);
  });

  it('without a missed tactic: the same green arrow, no depth label', () => {
    const arrows = arrowsAt([noTactic(1)]).boardArrows ?? [];
    const shouldHave = arrows.find((a) => a.startSquare === 'd2' && a.endSquare === 'd4');
    expect(shouldHave).toMatchObject({ color: TAC_MISSED_ARROW });
    expect(shouldHave?.label).toBeUndefined();
    expect(shouldHave?.labelColor).toBeUndefined();
  });

  it('the reply arrow is the same blue with and without an allowed tactic; only the label differs', () => {
    const allowedFork: FlawMarker = { ...noTactic(1), allowed_tactic_motif: 'fork', allowed_tactic_depth: 2 };
    const withTactic = arrowsAt([allowedFork]);
    const without = arrowsAt([noTactic(1)]);
    const reply = (overlay: typeof withTactic) =>
      (overlay.boardArrows ?? []).find((a) => a.startSquare === 'g1' && a.endSquare === 'f3');
    expect(reply(withTactic)?.color).toBe(TAC_ALLOWED_ARROW);
    expect(reply(without)?.color).toBe(TAC_ALLOWED_ARROW);
    expect(TAC_ALLOWED_ARROW).toBe(BEST_MOVE_ARROW);
    // allowed_depth 2 -> label '3', on the response's target square.
    expect(reply(withTactic)).toMatchObject({ label: '3', labelColor: TAC_ALLOWED_LABEL });
    expect(reply(without)?.label).toBeUndefined();
    // An allowed-only flaw still gets the (unlabelled) green should-have-played arrow.
    expect(green(withTactic.boardArrows ?? [])).toHaveLength(1);
    expect(green(withTactic.boardArrows ?? [])[0]?.label).toBeUndefined();
    // The played-flaw square marker keeps the severity glyph but no depth label (the label
    // used to sit on this wrong square and doubled when the line opened).
    expect(withTactic.squareMarkers.every((m) => m.label === undefined)).toBe(true);
  });

  it('an opponent flaw (is_user=false) gets both arrows but no depth labels', () => {
    // Opponent tactics live in the eval-chart tooltip only: their depth numbers never
    // paint on the board. The arrows themselves do not depend on tactics any more.
    const oppFlaw: FlawMarker = {
      ...missedFork(1),
      is_user: false,
      allowed_tactic_motif: 'fork',
      allowed_tactic_depth: 2,
    };
    const overlay = arrowsAt([oppFlaw]);
    const arrows = overlay.boardArrows ?? [];
    expect(arrows.every((a) => a.label === undefined)).toBe(true);
    expect(green(arrows)).toHaveLength(1);
    expect(arrows.find((a) => a.color === TAC_ALLOWED_ARROW)).toMatchObject({
      startSquare: 'g1',
      endSquare: 'f3',
    });
    // Severity glyph stays both-color (pre-existing behavior).
    expect(overlay.squareMarkers.length).toBeGreaterThan(0);
  });

  it('draws NO green arrow on a clean (non-flaw) ply', () => {
    expect(green(arrowsAt([]).boardArrows ?? [])).toHaveLength(0);
  });

  it('draws NO green arrow when the stored best move is the played move itself', () => {
    const arrows = arrowsAt([noTactic(1)], { from: 'd2', to: 'd4' }).boardArrows ?? [];
    expect(green(arrows)).toHaveLength(0);
  });
});

// ── Off-main-line eval-bar passthrough ──────────────
//
// Off the main line (a sideline / fork with no precomputed data), the hook's
// enginePassthrough branch surfaces the caller's engineEvalCp/Mate/Depth params
// UNCHANGED — useGameOverlay's own internals are not touched; only
// Analysis.tsx's caller-side values change (raw engine.evalCp/Mate/depth ->
// reconciledBestEval's fields). This proves the passthrough itself is faithful,
// so wiring a reconciled value through it (rather than the raw free-run eval)
// is a pure caller-side change with no hook-internal risk.
describe('useGameOverlay eval-bar passthrough (off main line)', () => {
  it('surfaces the caller-supplied engineEvalCp/Mate/Depth unchanged off the main line', () => {
    const { result } = renderHook(() =>
      useGameOverlay({
        ...base,
        evalSeries: [pt(0, 'e2e4'), pt(1, 'e7e5'), pt(2, 'g1f3')],
        currentNodeId: 999, // not in mainLine — a sideline/fork, off the main line
        enginePvLines: [],
        engineEvalCp: 80,
        engineEvalMate: null,
        engineDepth: 14,
      }),
    );
    // No precomputed eval exists off the main line — the hook must surface
    // exactly what the caller passed (Analysis.tsx's reconciledBestEval), not
    // a value it re-derives internally.
    expect(result.current.evalCp).toBe(80);
    expect(result.current.evalMate).toBeNull();
    expect(result.current.evalDepth).toBe(14);
    expect(result.current.usingPrecomputed).toBe(false);
  });

  it('surfaces a mate passthrough value too, off the main line', () => {
    const { result } = renderHook(() =>
      useGameOverlay({
        ...base,
        evalSeries: [],
        currentNodeId: 999,
        enginePvLines: [],
        engineEvalCp: null,
        engineEvalMate: -4,
        engineDepth: 20,
      }),
    );
    expect(result.current.evalCp).toBeNull();
    expect(result.current.evalMate).toBe(-4);
    expect(result.current.evalDepth).toBe(20);
    expect(result.current.usingPrecomputed).toBe(false);
  });

  it('still prefers the precomputed eval ON the main line, ignoring the passthrough params', () => {
    const { result } = renderHook(() =>
      useGameOverlay({
        ...base,
        evalSeries: [pt(0, 'e2e4'), pt(1, 'e7e5'), pt(2, 'g1f3')],
        currentNodeId: 11, // mainLine[1] — ON the main line
        enginePvLines: [],
        engineEvalCp: 80, // the reconciled passthrough value — must be ignored here
        engineEvalMate: null,
        engineDepth: 14,
      }),
    );
    expect(result.current.usingPrecomputed).toBe(true);
    expect(result.current.evalCp).toBe(20); // pt()'s fixed eval_cp, not the passthrough 80
    expect(result.current.evalDepth).not.toBe(14);
  });
});
