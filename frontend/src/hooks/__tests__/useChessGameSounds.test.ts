// @vitest-environment jsdom
/**
 * useChessGame move-sound tests (Openings explorer board).
 *
 * Mirrors the analysis board: a forward step plays move/capture/check by the
 * landing SAN, a backward step or reset plays the plain move sound, mount and
 * loadMoves (bookmark / deep-link loads) stay silent, and the first gesture
 * unlocks audio. The Sound switch in Settings is honoured inside playSound
 * itself (covered in lib/__tests__/sounds.test.ts).
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useChessGame } from '../useChessGame';
import { playSound, unlockAudio } from '@/lib/sounds';

vi.mock('@/lib/openings', () => ({
  preloadOpenings: vi.fn(),
  findOpening: vi.fn(() => Promise.resolve(null)),
}));

vi.mock('@/lib/sounds', () => ({
  playSound: vi.fn(),
  unlockAudio: vi.fn(),
}));

const mockPlaySound = vi.mocked(playSound);
const mockUnlockAudio = vi.mocked(unlockAudio);

/** 1.e4 d5 2.exd5 Qxd5 3.Nc3 Qe5+ — a plain move, a capture and a check. */
const LINE = ['e4', 'd5', 'exd5', 'Qxd5', 'Nc3', 'Qe5+'];

describe('useChessGame — move sounds', () => {
  // No `globals: true`, so testing-library's auto-cleanup never registers.
  const cleanupFns: Array<() => void> = [];

  function renderBoard() {
    const rendered = renderHook(() => useChessGame());
    cleanupFns.push(rendered.unmount);
    return rendered;
  }

  beforeEach(() => {
    window.sessionStorage.clear();
    mockPlaySound.mockClear();
    mockUnlockAudio.mockClear();
  });

  afterEach(() => {
    while (cleanupFns.length > 0) cleanupFns.pop()!();
    window.sessionStorage.clear();
  });

  it('is silent on mount, including a rehydrated position', () => {
    window.sessionStorage.setItem(
      'flawchess:openings-board-state',
      JSON.stringify({ moveHistory: LINE, currentPly: 3 }),
    );
    const { result } = renderBoard();
    expect(result.current.currentPly).toBe(3);
    expect(mockPlaySound).not.toHaveBeenCalled();
  });

  it('a board drop plays the move sound and unlocks audio', () => {
    const { result } = renderBoard();
    act(() => { result.current.makeMove('e2', 'e4'); });
    expect(mockPlaySound).toHaveBeenCalledTimes(1);
    expect(mockPlaySound).toHaveBeenLastCalledWith('move');
    expect(mockUnlockAudio).toHaveBeenCalledTimes(1);
  });

  it('an illegal drop plays nothing', () => {
    const { result } = renderBoard();
    act(() => { result.current.makeMove('e2', 'e5'); });
    expect(mockPlaySound).not.toHaveBeenCalled();
  });

  it('loadMoves is silent; stepping forward classifies capture and check', () => {
    const { result } = renderBoard();
    act(() => { result.current.loadMoves(LINE); });
    expect(mockPlaySound).not.toHaveBeenCalled();
    expect(mockUnlockAudio).not.toHaveBeenCalled();

    act(() => { result.current.goToMove(2); });
    expect(mockPlaySound).toHaveBeenLastCalledWith('move'); // backward jump

    act(() => { result.current.goForward(); }); // exd5
    expect(mockPlaySound).toHaveBeenLastCalledWith('capture');

    act(() => { result.current.goToMove(LINE.length); }); // lands on Qe5+
    expect(mockPlaySound).toHaveBeenLastCalledWith('check');
    expect(mockPlaySound).toHaveBeenCalledTimes(3);
  });

  it('goBack and reset play the plain move sound', () => {
    const { result } = renderBoard();
    act(() => { result.current.loadMoves(LINE); });

    act(() => { result.current.goBack(); });
    expect(mockPlaySound).toHaveBeenLastCalledWith('move');

    act(() => { result.current.reset(); });
    expect(mockPlaySound).toHaveBeenLastCalledWith('move');
    expect(mockPlaySound).toHaveBeenCalledTimes(2);
  });

  it('no-op navigation plays nothing', () => {
    const { result } = renderBoard();
    act(() => { result.current.goBack(); }); // already at the start
    act(() => { result.current.reset(); }); // already reset
    act(() => { result.current.loadMoves(LINE); });
    act(() => { result.current.goForward(); }); // already at the end
    expect(mockPlaySound).not.toHaveBeenCalled();
  });

  it('a loadMoves claim does not swallow the next real move', () => {
    const { result } = renderBoard();
    // An empty load leaves the board where it was; the silent claim must end
    // with that commit rather than linger into the drop below.
    act(() => { result.current.loadMoves([]); });
    act(() => { result.current.makeMove('e2', 'e4'); });
    expect(mockPlaySound).toHaveBeenCalledTimes(1);
    expect(mockPlaySound).toHaveBeenLastCalledWith('move');
  });

  it('unlocks audio only once across gestures', () => {
    const { result } = renderBoard();
    act(() => { result.current.makeMove('e2', 'e4'); });
    act(() => { result.current.goBack(); });
    act(() => { result.current.goForward(); });
    expect(mockUnlockAudio).toHaveBeenCalledTimes(1);
  });
});
