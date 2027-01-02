import { describe, expect, it } from 'vitest';
import { listPly, plyFromFen, storedPly, toListPlies } from '../gamePlies';
import { STARTING_FEN } from '../../hooks/useAnalysisBoard';
import type { EvalPoint, FlawMarker, GameFlawCard } from '@/types/library';

type Card = Pick<GameFlawCard, 'first_ply' | 'eval_series' | 'flaw_markers' | 'phase_transitions'>;

function card(plies: number[]): Card {
  return {
    first_ply: plies[0],
    eval_series: plies.map((ply) => ({ ply }) as EvalPoint),
    flaw_markers: [{ ply: 3 } as FlawMarker],
    phase_transitions: { middlegame_ply: null, endgame_ply: 2 },
  };
}

describe('toListPlies', () => {
  it('moves a Black-to-move game to list positions and remembers the first ply', () => {
    const result = toListPlies(card([1, 2, 3, 4]));
    expect(result.first_ply).toBe(1);
    expect(result.eval_series?.map((p) => p.ply)).toEqual([0, 1, 2, 3]);
    expect(result.flaw_markers?.map((m) => m.ply)).toEqual([2]);
    expect(result.phase_transitions).toEqual({ middlegame_ply: null, endgame_ply: 1 });
  });

  it('leaves a game from ply 0 as it is', () => {
    const original = card([0, 1, 2, 3]);
    expect(toListPlies(original)).toEqual({ ...original, first_ply: 0 });
  });

  it('knows the first ply of a game that is not analysed yet, so its links are right', () => {
    const phase_transitions = { middlegame_ply: 9, endgame_ply: null };
    const result = toListPlies({ first_ply: 1, eval_series: null, flaw_markers: null, phase_transitions });
    expect(result.phase_transitions).toEqual({ middlegame_ply: 8, endgame_ply: null });
    expect([storedPly(result, 2), listPly(result, 3)]).toEqual([3, 2]);
  });
});

describe('storedPly and listPly', () => {
  it('are each other\'s inverse', () => {
    expect(storedPly({ first_ply: 1 }, 4)).toBe(5);
    expect(listPly({ first_ply: 1 }, 5)).toBe(4);
    expect(storedPly(undefined, 4)).toBe(4);
    expect(listPly(undefined, 4)).toBe(4);
  });

  it('never point before the first move', () => {
    expect(listPly({ first_ply: 1 }, 0)).toBe(0);
  });
});

describe('plyFromFen', () => {
  it('counts the plies before the position', () => {
    expect(plyFromFen(STARTING_FEN)).toBe(0);
    expect(plyFromFen('8/8/4k3/8/4P3/4K3/8/8 w - - 0 40')).toBe(78);
    expect(plyFromFen('8/8/4k3/8/4P3/4K3/8/8 b - - 0 40')).toBe(79);
  });

  it('is 0 without a full FEN', () => {
    expect(plyFromFen(null)).toBe(0);
    expect(plyFromFen('8/8/4k3/8/4P3/4K3/8/8')).toBe(0);
  });
});
