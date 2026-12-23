import { describe, expect, it } from 'vitest';

import {
  botGameEnd,
  positionGameEnd,
  storedGameEnd,
  withGameEndMarkers,
  type StoredGameResult,
} from '@/lib/gameEnd';

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const FOOLS_MATE = 'rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3';
const STALEMATE = '7k/5Q2/6K1/8/8/8/8/8 b - - 0 1';

function game(overrides: Partial<StoredGameResult>): StoredGameResult {
  return { termination: 'resignation', user_result: 'win', user_color: 'white', ply_count: 40, ...overrides };
}

describe('storedGameEnd', () => {
  it.each([
    ['win', 'white', 'black'],
    ['loss', 'white', 'white'],
    ['win', 'black', 'white'],
    ['loss', 'black', 'black'],
  ] as const)('user %s as %s: the loser is %s', (user_result, user_color, loser) => {
    expect(storedGameEnd(game({ user_result, user_color }))).toEqual({ reason: 'resignation', loser });
  });

  it.each(['checkmate', 'timeout', 'abandoned'])('carries the reason %s', (termination) => {
    expect(storedGameEnd(game({ termination }))?.reason).toBe(termination);
  });

  it('a drawn result is a draw whatever the stored reason says', () => {
    expect(storedGameEnd(game({ user_result: 'draw', termination: 'draw' }))).toEqual({ reason: 'draw' });
    expect(storedGameEnd(game({ user_result: 'draw', termination: 'unknown' }))).toEqual({ reason: 'draw' });
  });

  it('shows nothing for an unknown reason or a game that never started', () => {
    expect(storedGameEnd(game({ termination: 'unknown' }))).toBeNull();
    expect(storedGameEnd(game({ termination: null }))).toBeNull();
    expect(storedGameEnd(game({ termination: 'abandoned', ply_count: null }))).toBeNull();
    expect(storedGameEnd(game({ termination: 'abandoned', ply_count: 1 }))).toBeNull();
    expect(storedGameEnd(game({ termination: 'abandoned', ply_count: 2 }))).not.toBeNull();
  });
});

describe('positionGameEnd', () => {
  it('reads checkmate and stalemate off the position', () => {
    expect(positionGameEnd(FOOLS_MATE)).toEqual({ reason: 'checkmate', loser: 'white' });
    expect(positionGameEnd(STALEMATE)).toEqual({ reason: 'draw' });
  });

  it('is null for a running position and for a FEN chess.js rejects', () => {
    expect(positionGameEnd(START)).toBeNull();
    expect(positionGameEnd('not a fen')).toBeNull();
  });
});

describe('botGameEnd', () => {
  it('names the loser, and nothing while the game runs', () => {
    expect(botGameEnd({ reason: 'timeout', winner: 'white' })).toEqual({ reason: 'timeout', loser: 'black' });
    expect(botGameEnd({ reason: 'draw', drawReason: 'threefold' })).toEqual({ reason: 'draw' });
    expect(botGameEnd(null)).toBeNull();
  });
});

describe('withGameEndMarkers', () => {
  it("puts the reason on the loser's king, also on a placement-only FEN", () => {
    const placement = '6k1/8/8/8/8/8/5PPP/6K1';
    expect(withGameEndMarkers([], placement, { reason: 'timeout', loser: 'black' })).toEqual([
      { square: 'g8', gameEnd: 'timeout' },
    ]);
    expect(withGameEndMarkers([], placement, { reason: 'timeout', loser: 'white' })).toEqual([
      { square: 'g1', gameEnd: 'timeout' },
    ]);
  });

  it('marks both kings on a draw and merges into the badge of a king that just moved', () => {
    const markers = withGameEndMarkers([{ square: 'g6', best: true }], STALEMATE, { reason: 'draw' });
    expect(markers).toEqual([
      { square: 'g6', best: true, gameEnd: 'draw' },
      { square: 'h8', gameEnd: 'draw' },
    ]);
  });

  it('returns the same markers when there is no end', () => {
    const markers = [{ square: 'e4', good: true }];
    expect(withGameEndMarkers(markers, START, null)).toBe(markers);
  });
});
