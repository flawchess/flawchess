import { describe, expect, it } from 'vitest';
import { cardBelt, celebrationAimCopy, currentBelt, nextAim, rowAimCopy, rowRating, setupBeltCopy } from '@/lib/sparringBelts';
import { RUNGS } from '@/lib/personas/personaRegistry';

describe('sparringBelts', () => {
  // The seed's table; a new calibration of the bots may move the numbers.
  it('puts the average label of a row on its belt', () => {
    expect(RUNGS.map(rowRating)).toEqual(['800', '1000', '1200', '1400', '1600', '1800', '2000', '2200', '2400+']);
  });

  it('knows the highest belt of a row in any order', () => {
    const entry = { rung: 600, score: 60, celebrated: true } as const;
    const belts = [{ ...entry, belt: 'orange' }, { ...entry, belt: 'green' }, { ...entry, belt: 'yellow' }] as const;
    expect([currentBelt(belts, 600), currentBelt(belts, 800)]).toEqual(['green', 'white']);
  });

  it('ties the best colour around the card, the stronger row if two have it, any row without a rating', () => {
    const green = [600, 1400, 800].map((rung) => ({ rung, belt: 'green' }) as const);
    expect(cardBelt([...green, { rung: 1800, belt: 'yellow' }], null)).toEqual({ belt: 'green', rung: 1400 });
    expect(cardBelt([], null)).toEqual({ belt: 'white', rung: null });
  });

  it('leaves out the rows where every bot is too weak for the leaderboards', () => {
    const black = { rung: 600, belt: 'black' } as const;
    const yellow = { rung: 1400, belt: 'yellow' } as const;
    const top = { rung: 1800, belt: 'yellow' } as const;
    expect(cardBelt([black, yellow], { value: 1778, source: 'imported_games' })).toEqual(yellow);
    expect(cardBelt([black], { value: 1778, source: 'imported_games' })).toEqual({ belt: 'white', rung: null });
    expect(cardBelt([black, yellow], { value: 900, source: 'imported_games' })).toEqual(black);
    // The strongest bots count at any rating.
    expect(cardBelt([black, yellow, top], { value: 3000, source: 'imported_games' })).toEqual(top);
  });

  it('names the next colour and its score, and stops at black', () => {
    expect(nextAim('white')).toEqual({ belt: 'yellow', score: 60 });
    expect(nextAim('brown')).toEqual({ belt: 'black', score: 95 });
    expect([nextAim('black'), rowAimCopy('black')]).toEqual([null, null]);
    expect(setupBeltCopy('black')).toBe('Black belt, the top of this row');
  });

  it('points from black to the next row, and from the last row nowhere', () => {
    expect(celebrationAimCopy('black', 600)).toBe('The top belt of this row. Next row: 1000.');
    expect(celebrationAimCopy('black', 1800)).toBe('The top belt of the strongest bots.');
  });
});
