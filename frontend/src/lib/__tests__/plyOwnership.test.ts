import { describe, expect, it } from 'vitest';
import { isUserPly, moverColorAtPly } from '@/lib/plyOwnership';

describe('isUserPly', () => {
  it('assigns even plies to White and odd plies to Black', () => {
    // White user: only even plies (0, 2, 4…) are the user's moves.
    expect(isUserPly(0, 'white', 0)).toBe(true);
    expect(isUserPly(1, 'white', 0)).toBe(false);
    expect(isUserPly(2, 'white', 0)).toBe(true);
    expect(isUserPly(3, 'white', 0)).toBe(false);
  });

  it('assigns odd plies to a Black user', () => {
    expect(isUserPly(0, 'black', 0)).toBe(false);
    expect(isUserPly(1, 'black', 0)).toBe(true);
    expect(isUserPly(2, 'black', 0)).toBe(false);
    expect(isUserPly(3, 'black', 0)).toBe(true);
  });

  it('returns false for an unknown/invalid user color (ownership undefined without a known color)', () => {
    expect(isUserPly(0, 'free', 0)).toBe(false);
    expect(isUserPly(1, '', 0)).toBe(false);
  });

  it('a game Black started has Black on the even list positions', () => {
    const blackStart = 27; // plies before the first move, from the FEN "... b ... 14"
    expect(isUserPly(0, 'black', blackStart)).toBe(true);
    expect(isUserPly(1, 'black', blackStart)).toBe(false);
    expect(isUserPly(1, 'white', blackStart)).toBe(true);
    expect(moverColorAtPly(0, blackStart)).toBe('black');
    expect(moverColorAtPly(1, blackStart)).toBe('white');
  });
});
