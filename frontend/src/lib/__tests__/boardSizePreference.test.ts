// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  boardSizeBucket,
  readBoardSizePreference,
  resolveBoardPx,
  writeBoardSizePreference,
} from '@/lib/boardSizePreference';

afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
});

describe('board size storage (Phase 268 D-02, D-03)', () => {
  it('round-trips a size per page', () => {
    writeBoardSizePreference('bots', 512.4);
    writeBoardSizePreference('train', 700);
    expect(readBoardSizePreference('bots')).toBe(512);
    expect(readBoardSizePreference('train')).toBe(700);
    expect(readBoardSizePreference('analysis')).toBeNull();
  });

  it('null removes the stored size', () => {
    writeBoardSizePreference('openings', 600);
    writeBoardSizePreference('openings', null);
    expect(readBoardSizePreference('openings')).toBeNull();
  });

  it.each(['abc', '', '12', '99999', 'NaN', 'Infinity'])('treats the garbage value %j as no size', (raw) => {
    window.localStorage.setItem('flawchess.boardSize.bots', raw);
    expect(readBoardSizePreference('bots')).toBeNull();
  });

  it('falls back to the default when storage throws (AC-11)', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError');
    });
    expect(() => writeBoardSizePreference('bots', 600)).not.toThrow();
    expect(readBoardSizePreference('bots')).toBeNull();
  });
});

describe('resolveBoardPx (AC-5)', () => {
  const base = { fitPx: 700, defaultMaxPx: 880, minPx: 240 };

  it('defaults to the screen fit, up to the page ceiling', () => {
    expect(resolveBoardPx({ ...base, preferredPx: null })).toBe(700);
    expect(resolveBoardPx({ ...base, fitPx: 1100, preferredPx: null })).toBe(880);
  });

  it('applies a stored size inside the grip range', () => {
    expect(resolveBoardPx({ ...base, preferredPx: 500 })).toBe(500);
  });

  it('clamps a stored size to the screen fit, so it comes back on a larger screen', () => {
    expect(resolveBoardPx({ ...base, preferredPx: 1000 })).toBe(700);
    expect(resolveBoardPx({ ...base, fitPx: 1100, preferredPx: 1000 })).toBe(1000);
  });

  it('never drops the board under the floor', () => {
    expect(resolveBoardPx({ ...base, preferredPx: 100 })).toBe(240);
  });

  it('never exceeds the fit, even when the fit sits under the floor', () => {
    expect(resolveBoardPx({ ...base, fitPx: 200, preferredPx: 600 })).toBe(200);
  });
});

describe('boardSizeBucket (AC-10)', () => {
  it('rounds to 100px', () => {
    expect(boardSizeBucket(640)).toBe('600');
    expect(boardSizeBucket(651)).toBe('700');
    expect(boardSizeBucket(280)).toBe('300');
  });
});
