// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { TrainScoreChip } from '@/components/train/TrainVerdictDetails';
import { MOVE_TIER_POINTS } from '@/lib/trainScore';

function tone(points: number, max?: number): string | null {
  render(<TrainScoreChip points={points} testid="chip" max={max} />);
  const value = screen.getByTestId('chip').getAttribute('data-score-tone');
  cleanup();
  return value;
}

describe('TrainScoreChip', () => {
  afterEach(cleanup);

  it("the move pill's +1 for an inaccuracy is partial (yellow, like the board badge); +2 earned, +0 missed", () => {
    const max = MOVE_TIER_POINTS.good;
    expect(tone(MOVE_TIER_POINTS.inaccuracy, max)).toBe('partial');
    expect(tone(MOVE_TIER_POINTS.good, max)).toBe('earned');
    expect(tone(MOVE_TIER_POINTS.wrong, max)).toBe('missed');
  });

  it('without a max any points are earned (the guess pill, blunder check)', () => {
    expect(tone(1)).toBe('earned');
    expect(tone(0)).toBe('missed');
  });
});
