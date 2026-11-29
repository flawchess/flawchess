import { describe, expect, it } from 'vitest';
import { Chess } from 'chess.js';

import type { MoveCurvePoint } from '@/hooks/useMaiaEngine';
import {
  bestLineCandidate,
  buildLiveFacepalmRequest,
  isBetterBestLine,
  type LiveFacepalmInputs,
} from '@/lib/liveFacepalm';

// 1. e4 e5 2. Qh5 Nc6 3. Bc4, Black to move: 3... Nf6 allows Qxf7#.
const game = new Chess();
for (const san of ['e4', 'e5', 'Qh5', 'Nc6', 'Bc4']) game.move(san);
const PARENT_FEN = game.fen();
const played = game.move('Nf6');
const CHILD_FEN = game.fen();

const PARENT_CURVE: MoveCurvePoint[] = [
  { elo: 1200, moveProbabilities: { Nf6: 0.5, g6: 0.2 } },
  { elo: 1800, moveProbabilities: { Nf6: 0.1, g6: 0.7 } },
];
const CHILD_CURVE: MoveCurvePoint[] = [
  { elo: 1200, moveProbabilities: { 'Qxf7#': 0.6 } },
  { elo: 1800, moveProbabilities: { 'Qxf7#': 0.95 } },
];

function inputs(overrides: Partial<LiveFacepalmInputs> = {}): LiveFacepalmInputs {
  return {
    parentFen: PARENT_FEN,
    childFen: CHILD_FEN,
    played: { san: played.san, from: played.from, to: played.to },
    parentPv: ['g7g6', 'h5f3', 'g8f6'],
    childPv: ['h5f7'],
    parentCurve: PARENT_CURVE,
    childCurve: CHILD_CURVE,
    pinnedElo: 1250,
    ...overrides,
  };
}

describe('buildLiveFacepalmRequest', () => {
  it('takes the best line from the parent and the refutation line from the shown position', () => {
    expect(buildLiveFacepalmRequest(inputs())).toEqual({
      fen: PARENT_FEN,
      played_uci: 'g8f6',
      best_pv: 'g7g6 h5f3 g8f6',
      refutation_pv: 'h5f7',
      played_prob: 0.5,
      best_prob: 0.2,
      reply_prob: 0.6,
    });
  });

  it('reads all three probabilities at the rung nearest the pinned rating', () => {
    const request = buildLiveFacepalmRequest(inputs({ pinnedElo: 1900 }));
    expect(request).toMatchObject({ played_prob: 0.1, best_prob: 0.7, reply_prob: 0.95 });
  });

  it('is null while any input is missing', () => {
    const missing: Partial<LiveFacepalmInputs>[] = [
      { parentPv: undefined },
      { parentPv: [] },
      { childPv: undefined },
      { parentCurve: undefined },
      { childCurve: undefined },
      // The engine's best move is not in the Maia policy map.
      { parentPv: ['a7a6'] },
      // A line that does not belong to the position.
      { childPv: ['e2e4'] },
    ];
    for (const overrides of missing) {
      expect(buildLiveFacepalmRequest(inputs(overrides))).toBeNull();
    }
  });

  it('appends the promotion piece to the played move', () => {
    const fen = '8/P6k/8/8/8/8/7K/8 w - - 0 1';
    const curve: MoveCurvePoint[] = [{ elo: 1500, moveProbabilities: { 'a8=N': 0.1, 'a8=Q': 0.9 } }];
    const child = new Chess(fen);
    child.move('a8=N');
    const request = buildLiveFacepalmRequest({
      parentFen: fen,
      childFen: child.fen(),
      played: { san: 'a8=N', from: 'a7', to: 'a8' },
      parentPv: ['a7a8q'],
      childPv: ['h7g7'],
      parentCurve: curve,
      childCurve: [{ elo: 1500, moveProbabilities: { Kg7: 0.3 } }],
      pinnedElo: 1500,
    });
    expect(request).toMatchObject({ played_uci: 'a7a8n', best_prob: 0.9, reply_prob: 0.3 });
  });
});

// A best line of `plies` moves (the moves themselves do not matter to the gate).
function line(plies: number, depth: number, evalMate: number | null = null) {
  return { moves: Array.from({ length: plies }, () => 'e2e4'), depth, evalMate };
}

describe('buildLiveFacepalmRequest with a partial Maia ladder', () => {
  it('reads a rung within 100 Elo of the rating and waits when the nearest is farther', () => {
    // A position left before Maia finished its ladder keeps only the rungs it had.
    expect(buildLiveFacepalmRequest(inputs({ pinnedElo: 1300 }))).not.toBeNull();
    expect(buildLiveFacepalmRequest(inputs({ pinnedElo: 1500 }))).toBeNull();
  });
});

describe('bestLineCandidate', () => {
  it('keeps a finished line whatever its depth or length', () => {
    expect(bestLineCandidate(line(1, 3), true)).toMatchObject({ depth: 3, finished: true });
  });

  it('keeps a running search line once it is deep and long enough', () => {
    // Regression: only finished lines were kept, so a blunder played before the parent's 1.5 s
    // search ended was never scored and stayed a plain "??".
    expect(bestLineCandidate(line(9, 12), false)).toMatchObject({ depth: 12, finished: false });
  });

  it('drops a shallow or short running line, but not a short mate line', () => {
    expect(bestLineCandidate(line(12, 11), false)).toBeUndefined();
    expect(bestLineCandidate(line(8, 16), false)).toBeUndefined();
    expect(bestLineCandidate(line(3, 16, 2), false)).toMatchObject({ finished: false });
  });

  it('has nothing without a line', () => {
    expect(bestLineCandidate(undefined, true)).toBeUndefined();
    expect(bestLineCandidate(line(0, 20), true)).toBeUndefined();
  });
});

describe('isBetterBestLine', () => {
  const partial = (depth: number) => ({ moves: ['e2e4'], depth, finished: false });
  const finished = (depth: number) => ({ moves: ['e2e4'], depth, finished: true });

  it('prefers finished lines, then deeper ones', () => {
    expect(isBetterBestLine(partial(12), undefined)).toBe(true);
    expect(isBetterBestLine(partial(14), partial(12))).toBe(true);
    expect(isBetterBestLine(finished(10), partial(14))).toBe(true);
    expect(isBetterBestLine(finished(18), finished(20))).toBe(true);
  });

  it('never lets a restarted search replace a finished line or a deeper partial one', () => {
    expect(isBetterBestLine(partial(16), finished(14))).toBe(false);
    expect(isBetterBestLine(partial(12), partial(14))).toBe(false);
  });
});
