// @vitest-environment jsdom
/** useSparringReview (Phase 288 D9, D-70 to D-75; AC-16, AC-24, AC-25, AC-28): the stored turns on the
 * game's own moves, nowhere else. */
import type { ReactElement, ReactNode } from 'react';
import { act, renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { sparringApi } from '@/api/client';
import type { MoveNode, NodeId } from '@/hooks/useAnalysisBoard';
import { useSparringReview } from '@/hooks/analysis/useSparringReview';
import type { UseSparringReviewOptions } from '@/hooks/analysis/useSparringReview';
import type { SparringScoreSheet, SparringTurnReview } from '@/types/sparring';

vi.mock('@/api/client', () => ({ sparringApi: { getReview: vi.fn() } }));

/** 21 moves were played; node ids are not the plies. */
const MAIN_LINE: NodeId[] = Array.from({ length: 21 }, (_, ply) => ply + 100);
const NODES = new Map(MAIN_LINE.map((id, ply) => [id, { id, san: `m${ply}` } as unknown as MoveNode]));
const node = (ply: number): NodeId => MAIN_LINE[ply]!;

function turn(patch: Partial<SparringTurnReview>): SparringTurnReview {
  return {
    ply: 18,
    threats: [],
    smaller: [],
    wrong_arrow: null,
    points: { scored: 0, possible: 0 },
    threat: null,
    critical: null,
    move: null,
    ...patch,
  };
}
const LOST = turn({
  ply: 18,
  threats: ['e5d4'],
  smaller: ['b8a6'],
  wrong_arrow: 'c8b7',
  points: { scored: 1, possible: 4 },
  threat: { result: 'wrong_arrow', correct: false, points: { scored: 0, possible: 3 } },
  move: { is_blunder: false, tier: null, points: { scored: 1, possible: 1 } },
});
const FULL = turn({
  ply: 16,
  points: { scored: 1, possible: 1 },
  threat: { result: 'correct_none', correct: true, points: { scored: 1, possible: 1 } },
});
const UNSCORED = turn({ ply: 14, threats: ['f6e4'] });

const SCORE: SparringScoreSheet = {
  points: { scored: 2, possible: 5 },
  threat: { count: 2, right: 1, points: { scored: 1, possible: 4 } },
  critical_guess: null,
  critical_move: null,
  safe_move: { count: 1, right: 1, points: { scored: 1, possible: 1 } },
};

const goToNode = vi.fn();

function wrap(): (props: { children: ReactNode }) => ReactElement {
  const client = new QueryClient();
  return function Wrapper({ children }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  };
}

async function mount(patch: Partial<UseSparringReviewOptions> = {}, turns = [UNSCORED, FULL, LOST]) {
  vi.mocked(sparringApi.getReview).mockResolvedValue({ pending: 0, turns, score: SCORE });
  const options: UseSparringReviewOptions = {
    gameId: 5,
    isBotGame: true,
    nodes: NODES,
    mainLine: MAIN_LINE,
    mainlinePly: 0,
    goToNode,
    isStripTaken: false,
    initialTurnPly: null,
    ...patch,
  };
  const view = renderHook((props: UseSparringReviewOptions) => useSparringReview(props), {
    initialProps: options,
    wrapper: wrap(),
  });
  if (turns.length > 0 && options.isBotGame) {
    await waitFor(() => expect(view.result.current.chips.size).toBeGreaterThan(0));
  }
  return {
    result: view.result,
    /** The board moves to the position after the move with this index. */
    goTo: (mainlinePly: number) => view.rerender({ ...options, mainlinePly }),
  };
}

afterEach(() => vi.clearAllMocks());

describe('useSparringReview', () => {
  it('shows a turn’s arrows on the position it was asked in, and nothing off the main line', async () => {
    const { result, goTo } = await mount();
    // 18 moves were played: the board shows the position after the move with index 17.
    goTo(17);
    expect(result.current.threats).toMatchObject({ threats: ['e5d4'], smaller: ['b8a6'] });
    expect(result.current.wrongArrow).toBe('c8b7');
    for (const ply of [16, 18, -1]) {
      goTo(ply);
      expect(result.current.threats).toBeNull();
      expect(result.current.wrongArrow).toBeNull();
    }
    // "No threat" is an answer key too: no other source may draw one there.
    goTo(15);
    expect(result.current.threats).toMatchObject({ threats: [], smaller: [] });
    expect(sparringApi.getReview).toHaveBeenCalledTimes(1);
  });

  it('passes the score of the game on, and none for another game', async () => {
    const { result } = await mount();
    expect(result.current.score).toEqual(SCORE);
    expect((await mount({ isBotGame: false })).result.current.score).toBeNull();
  });

  it('asks only for bot games', async () => {
    await mount({ isBotGame: false });
    await mount({ gameId: null }, []);
    expect(sparringApi.getReview).not.toHaveBeenCalled();
  });

  it('has a chip on the player’s move of every scored turn', async () => {
    const { result } = await mount();
    expect([...result.current.chips]).toEqual([
      [node(16), { ply: 16, points: { scored: 1, possible: 1 }, isSelected: false }],
      [node(18), { ply: 18, points: { scored: 1, possible: 4 }, isSelected: false }],
    ]);
  });

  it('puts the chip of a turn that ended the game on the last move', async () => {
    const { result, goTo } = await mount({}, [{ ...LOST, ply: 21 }]);
    expect(result.current.chips.get(node(20))?.ply).toBe(21);
    act(() => result.current.onChipClick(21));
    goTo(20);
    expect(result.current.breakdown?.moveText).toBeNull();
  });

  it('shows the breakdown while the turn’s position is on the board, without a click', async () => {
    const { result, goTo } = await mount();
    expect(result.current.breakdown).toBeNull();
    goTo(17);
    expect(result.current.breakdown).toEqual({
      moveText: '10. m18',
      parts: [
        { key: 'threat', text: 'Wrong threat', points: { scored: 0, possible: 3 } },
        { key: 'move', text: 'Safe move', points: { scored: 1, possible: 1 } },
      ],
    });
    expect(result.current.isPreview).toBe(false);
    expect(result.current.chips.get(node(18))?.isSelected).toBe(true);
    // The player's own move, an unscored turn and a variation keep the usual strip.
    for (const ply of [18, 13, -1]) {
      goTo(ply);
      expect(result.current.breakdown).toBeNull();
      expect([...result.current.chips.values()].some((chip) => chip.isSelected)).toBe(false);
    }
  });

  it('a taken strip shows the breakdown only after a click, until the board moves on', async () => {
    const { result, goTo } = await mount({ isStripTaken: true });
    goTo(17);
    expect(result.current.breakdown).toBeNull();
    expect(result.current.chips.get(node(18))?.isSelected).toBe(false);
    // Already on the position: the click still changes the strip.
    act(() => result.current.onChipClick(18));
    expect(goToNode).toHaveBeenCalledExactlyOnceWith(node(17));
    expect(result.current.breakdown?.moveText).toBe('10. m18');
    expect(result.current.isPreview).toBe(false);
    expect(result.current.chips.get(node(18))?.isSelected).toBe(true);

    goTo(18);
    expect(result.current.breakdown).toBeNull();
    goTo(17);
    expect(result.current.breakdown).toBeNull();
  });

  it('hovering shows the breakdown and leaves the board alone', async () => {
    const { result } = await mount();
    act(() => result.current.onChipHover(16));
    expect(result.current.breakdown?.moveText).toBe('9. m16');
    expect(result.current.isPreview).toBe(true);
    act(() => result.current.onChipHover(null));
    expect(result.current.breakdown).toBeNull();
    expect(goToNode).not.toHaveBeenCalled();
  });

  it('a click with the mouse resting on the chip: the next step brings the usual strip back', async () => {
    const { result, goTo } = await mount();
    act(() => result.current.onChipHover(18));
    act(() => result.current.onChipClick(18));
    goTo(17);
    expect(result.current.breakdown?.moveText).toBe('10. m18');
    expect(result.current.isPreview).toBe(false);
    goTo(18);
    expect(result.current.breakdown).toBeNull();
  });

  it('reads the turns again while the last answers are being graded', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.mocked(sparringApi.getReview)
        .mockResolvedValueOnce({ pending: 1, turns: [FULL], score: SCORE })
        .mockResolvedValue({ pending: 0, turns: [FULL, LOST], score: SCORE });
      const { result } = renderHook(
        () =>
          useSparringReview({
            gameId: 5,
            isBotGame: true,
            nodes: NODES,
            mainLine: MAIN_LINE,
            mainlinePly: 0,
            goToNode,
            isStripTaken: false,
            initialTurnPly: null,
          }),
        { wrapper: wrap() },
      );
      await waitFor(() => expect(result.current.chips.size).toBe(1));
      expect(result.current.isPending).toBe(true);
      await act(() => vi.advanceTimersByTimeAsync(2_500));
      expect(result.current.chips.size).toBe(2);
      expect(result.current.isPending).toBe(false);
      await act(() => vi.advanceTimersByTimeAsync(10_000));
      expect(sparringApi.getReview).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it('opens on the turn of the link, once the board has arrived there', async () => {
    // The board first stands at the end of the game.
    const { result, goTo } = await mount({ initialTurnPly: 18, mainlinePly: 20, isStripTaken: true });
    expect(result.current.breakdown).toBeNull();
    goTo(17);
    expect(result.current.breakdown?.moveText).toBe('10. m18');
    goTo(18);
    goTo(17);
    expect(result.current.breakdown).toBeNull();
  });
});
