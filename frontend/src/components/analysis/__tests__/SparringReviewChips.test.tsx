// @vitest-environment jsdom
/** The Sparring points on the analysis board (Phase 288, D-71 to D-73): colours, mouse and tap, the strip. */
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ExplainBar } from '@/components/analysis/ExplainBar';
import { SparringTurnChip } from '@/components/analysis/SparringReviewChips';
import { pointsShareColors, trainPointsColors } from '@/components/train/trainPointsColors';
import type { ExplainBarState } from '@/lib/explainBar';
import type { TurnBreakdown } from '@/lib/sparringReview';

afterEach(cleanup);

const TURN: TurnBreakdown = {
  moveText: '10. Nf3',
  parts: [
    { key: 'threat', text: 'Threat missed', points: { scored: 0, possible: 3 } },
    { key: 'guess', text: 'Guessed several', points: { scored: 1, possible: 1 } },
    { key: 'move', text: 'Safe move', points: { scored: 0, possible: 0 } },
  ],
};
const EXPLAIN: ExplainBarState = {
  kind: 'explain',
  ply: 2,
  san: 'Qh5',
  severity: 'blunder',
  tactics: [],
  usable: { missed: true, allowed: true },
  pending: null,
};
const HANDLERS = {
  onOpenLine: vi.fn(),
  onGotIt: vi.fn(),
  stepper: { canBack: false, canForward: false, onBack: vi.fn(), onForward: vi.fn() },
};

describe('pointsShareColors', () => {
  it('goes by the share: gray, yellow, green, also for 1 of 1 and past the puzzles’ 3', () => {
    expect(pointsShareColors({ scored: 0, possible: 4 })).toEqual(trainPointsColors(0));
    expect(pointsShareColors({ scored: 1, possible: 4 })).toEqual(trainPointsColors(2));
    expect(pointsShareColors({ scored: 5, possible: 7 })).toEqual(trainPointsColors(2));
    expect(pointsShareColors({ scored: 1, possible: 1 })).toEqual(trainPointsColors(3));
    expect(pointsShareColors({ scored: 7, possible: 7 })).toEqual(trainPointsColors(3));
  });
});

describe('SparringTurnChip', () => {
  it('reports the click and the mouse, but not a finger, as hovering', () => {
    const onClick = vi.fn();
    const onHover = vi.fn();
    render(
      <SparringTurnChip
        chip={{ ply: 18, points: { scored: 2, possible: 4 }, isSelected: false }}
        onClick={onClick}
        onHover={onHover}
      />,
    );
    const chip = screen.getByRole('button', { name: 'Sparring: 2 of 4 points' });
    expect(chip.textContent).toBe('2/4');
    fireEvent.pointerMove(chip, { pointerType: 'touch' });
    expect(onHover).not.toHaveBeenCalled();
    fireEvent.pointerMove(chip, { pointerType: 'mouse' });
    expect(onHover).toHaveBeenLastCalledWith(18);
    fireEvent.pointerLeave(chip, { pointerType: 'mouse' });
    expect(onHover).toHaveBeenLastCalledWith(null);
    fireEvent.click(chip);
    expect(onClick).toHaveBeenCalledExactlyOnceWith(18);
  });
});

describe('ExplainBar with a Sparring turn', () => {
  it('shows the points of each part, the move next to its own, in the place of the usual strip', () => {
    render(<ExplainBar state={EXPLAIN} {...HANDLERS} sparringTurn={TURN} />);
    expect(screen.getByTestId('sparring-turn-breakdown').textContent).toBe('Threat missed +0Guessed several +110. Nf3Safe move');
    expect(screen.queryByTestId('btn-analysis-explain-best')).toBeNull();
    expect(screen.queryByTestId('analysis-explain-buttons-room')).toBeNull();
  });

  it('shows the points a blunder took back', () => {
    const blunder = { key: 'move', text: 'Blunder', points: { scored: -1, possible: 0 } } as const;
    const turn = { ...TURN, parts: [...TURN.parts.filter(({ key }) => key !== 'move'), blunder] };
    render(<ExplainBar state={EXPLAIN} {...HANDLERS} sparringTurn={turn} />);
    expect(screen.getByTestId('sparring-turn-move').textContent).toBe('Blunder −1');
  });

  it('ends with the bare move when the move was not scored', () => {
    const turn = { ...TURN, parts: TURN.parts.filter(({ key }) => key !== 'move') };
    render(<ExplainBar state={EXPLAIN} {...HANDLERS} sparringTurn={turn} />);
    expect(screen.getByTestId('sparring-turn-breakdown').textContent).toBe('Threat missed +0Guessed several +110. Nf3');
  });

  it('keeps the "Analyzing" badge beside the breakdown, but not in a preview of two lines', () => {
    const badge = <span data-testid="badge">Analyzing</span>;
    const { rerender } = render(
      <ExplainBar state={{ kind: 'hidden' }} {...HANDLERS} sparringTurn={TURN} pendingBadge={badge} />,
    );
    expect(screen.getByTestId('sparring-turn-breakdown').contains(screen.getByTestId('badge'))).toBe(true);
    rerender(
      <ExplainBar state={{ kind: 'hidden' }} {...HANDLERS} sparringTurn={TURN} pendingBadge={badge} isSparringPreview />,
    );
    expect(screen.queryByTestId('badge')).toBeNull();
  });

  it('ends with the action of the turn, which the usual strip does not have', () => {
    const action = <button type="button">Disagree</button>;
    const { rerender } = render(<ExplainBar state={EXPLAIN} {...HANDLERS} sparringTurn={TURN} sparringAction={action} />);
    expect(screen.getByRole('button', { name: 'Disagree' })).toBeTruthy();
    rerender(<ExplainBar state={EXPLAIN} {...HANDLERS} sparringAction={action} />);
    expect(screen.queryByRole('button', { name: 'Disagree' })).toBeNull();
  });

  it('keeps the height of the buttons while a chip is only hovered', () => {
    const { rerender } = render(<ExplainBar state={EXPLAIN} {...HANDLERS} sparringTurn={TURN} isSparringPreview />);
    expect(screen.queryByTestId('analysis-explain-buttons-room')).not.toBeNull();
    rerender(<ExplainBar state={{ kind: 'hidden' }} {...HANDLERS} sparringTurn={TURN} isSparringPreview />);
    expect(screen.queryByTestId('analysis-explain-buttons-room')).toBeNull();
    rerender(<ExplainBar state={EXPLAIN} {...HANDLERS} sparringTurn={null} />);
    expect(screen.queryByTestId('btn-analysis-explain-best')).not.toBeNull();
  });
});
