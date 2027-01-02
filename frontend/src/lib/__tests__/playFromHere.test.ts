import { describe, expect, it } from 'vitest';
import { DEFAULT_POSITION } from 'chess.js';

import { parseStartPosition, playableStartFen, playFromHereUrl, sideToMoveLabel } from '@/lib/playFromHere';

const BLACK_TO_MOVE = 'r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3';

function roundTrip(fen: string, color: 'white' | 'black') {
  const url = playFromHereUrl(fen, color);
  if (url === null) return null;
  const parsed = new URL(url, 'https://flawchess.com');
  return { path: parsed.pathname, position: parseStartPosition(parsed.searchParams) };
}

describe('playableStartFen', () => {
  it('keeps a playable position as it is, counters included', () => {
    expect(playableStartFen(BLACK_TO_MOVE)).toBe(BLACK_TO_MOVE);
  });

  it.each([
    ['checkmate', 'rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3'],
    ['stalemate', '7k/5Q2/6K1/8/8/8/8/8 b - - 0 1'],
    ['bare kings', '4k3/8/8/8/8/8/8/4K3 w - - 0 1'],
    ['the 50-move rule', '4k3/8/8/8/8/8/8/R3K3 w - - 100 80'],
    ['the side that just moved is in check', '4k3/8/8/8/8/8/8/4RK2 w - - 0 1'],
    ['too many pieces', 'qqqqkqqq/qqqqqqqq/q7/8/8/8/8/4K3 w - - 0 1'],
    ['too many pawns', '4k3/8/8/8/8/PP6/PPPPPPPP/4K3 w - - 0 1'],
    ['three checks at once', '4k3/8/3N1N2/8/8/8/4Q3/4K3 b - - 0 1'],
    ['two checks along one line', '4r1k1/8/8/8/4K3/8/8/4r3 w - - 0 1'],
    ['a check that the last pawn move cannot have given', '8/8/8/5K2/3Pp3/2R2k2/8/8 b - d3 0 5'],
    ['no king', '8/8/8/8/8/8/8/4K3 w - - 0 1'],
    ['no position at all', 'nonsense'],
    ['an empty text', ''],
  ])('refuses %s', (_name, fen) => {
    expect(playableStartFen(fen)).toBeNull();
  });

  it('keeps a double check that a discovery gives', () => {
    const fen = '4k3/8/3N4/8/8/8/8/4R1K1 b - - 0 1';
    expect(playableStartFen(fen)).toBe(fen);
  });

  it('drops an en passant square that no pawn has passed, and keeps a real one', () => {
    expect(playableStartFen('4k3/8/8/8/1p6/8/8/4K3 b - a3 0 5')).toBe('4k3/8/8/8/1p6/8/8/4K3 b - - 0 5');
    const real = '4k3/8/8/8/Pp6/8/8/4K3 b - a3 0 5';
    expect(playableStartFen(real)).toBe(real);
  });

  it('drops castling rights whose rook or king is not at home', () => {
    expect(playableStartFen('4k3/8/8/8/8/8/4P3/4K2R w KQkq - 0 1')).toBe('4k3/8/8/8/8/8/4P3/4K2R w K - 0 1');
  });
});

describe('the bots page URL', () => {
  it.each(['white', 'black'] as const)('carries the position and the color %s', (color) => {
    expect(roundTrip(BLACK_TO_MOVE, color)).toEqual({
      path: '/bots',
      position: { fen: BLACK_TO_MOVE, userColor: color },
    });
  });

  it('opens the plain roster from the standard start, whatever its counters', () => {
    expect(playFromHereUrl(DEFAULT_POSITION, 'black')).toBe('/bots');
    expect(playFromHereUrl(DEFAULT_POSITION.replace('0 1', '4 3'), 'white')).toBe('/bots');
  });

  it('is null for a finished position', () => {
    expect(playFromHereUrl('7k/5Q2/6K1/8/8/8/8/8 b - - 0 1', 'white')).toBeNull();
  });

  it('reads a hand-typed URL as no position', () => {
    expect(parseStartPosition(new URLSearchParams())).toBeNull();
    expect(parseStartPosition(new URLSearchParams({ fen: 'nonsense', color: 'white' }))).toBeNull();
  });
});

it('names the side to move', () => {
  expect(sideToMoveLabel(DEFAULT_POSITION)).toBe('White to move');
  expect(sideToMoveLabel(BLACK_TO_MOVE)).toBe('Black to move');
});
