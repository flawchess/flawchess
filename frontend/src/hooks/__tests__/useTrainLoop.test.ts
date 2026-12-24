// @vitest-environment jsdom
/**
 * useTrainLoop: the pure immersive rule (`resolveTrainImmersive`) and the
 * hook-level latch / deferred re-read behaviour. The session and engine hooks
 * are mocked so only useTrainLoop's own logic is under test.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, renderHook, waitFor } from '@testing-library/react';
import type { CachedTrainReveal } from '@/lib/trainRevealCache';
import type { TrainSessionResponse } from '@/types/train';

const mocks = vi.hoisted(() => ({
  loadSession: vi.fn(),
  resetSolve: vi.fn(),
  composeSession: vi.fn<() => Promise<TrainSessionResponse>>(),
  isStarting: false,
  engineEnabled: vi.fn(),
}));

vi.mock('@/hooks/useTrainSession', () => ({
  useTrainSession: () => ({
    session: null,
    currentPuzzle: null,
    isSessionError: false,
    isSessionPending: false,
    lastSolveResponse: null,
    advance: vi.fn(),
    loadSession: mocks.loadSession,
    resetSolve: mocks.resetSolve,
    composeSession: mocks.composeSession,
    isStarting: mocks.isStarting,
  }),
}));

vi.mock('@/hooks/useTrainGradingEngine', () => ({
  useTrainGradingEngine: (opts: { enabled: boolean }) => {
    mocks.engineEnabled(opts.enabled);
    return {};
  },
}));

import { resolveTrainImmersive, useTrainLoop } from '@/hooks/useTrainLoop';

const REVEAL = { sessionId: 7 } as CachedTrainReveal;
const SESSION_7 = { session_id: 7 } as TrainSessionResponse;
const SESSION_8 = { session_id: 8 } as TrainSessionResponse;

type ImmersiveInput = Parameters<typeof resolveTrainImmersive>[0];
const BASE: ImmersiveInput = {
  isToday: true,
  showLoop: false,
  showScoreScreen: false,
  restoredReveal: null,
  session: null,
  isSessionError: false,
};

describe('resolveTrainImmersive', () => {
  it.each<[string, Partial<ImmersiveInput>, boolean]>([
    ['not Today is always false, even mid-loop', { isToday: false, showLoop: true }, false],
    ['not Today is false with a cached reveal and no session', { isToday: false, restoredReveal: REVEAL }, false],
    ['the solve loop is immersive', { showLoop: true }, true],
    ['the score screen is immersive', { showScoreScreen: true }, true],
    ['a cached reveal with no session yet is immersive (first paint)', { restoredReveal: REVEAL }, true],
    ['a cached reveal with a matching session is immersive', { restoredReveal: REVEAL, session: SESSION_7 }, true],
    ['a cached reveal with a mismatching session is not', { restoredReveal: REVEAL, session: SESSION_8 }, false],
    ['a cached reveal with a session error is not', { restoredReveal: REVEAL, isSessionError: true }, false],
    ['no reveal and no loop is not', {}, false],
  ])('%s', (_label, override, expected) => {
    expect(resolveTrainImmersive({ ...BASE, ...override })).toBe(expected);
  });
});

describe('useTrainLoop', () => {
  beforeEach(() => {
    mocks.loadSession.mockClear();
    mocks.resetSolve.mockClear();
    mocks.engineEnabled.mockClear();
    mocks.composeSession.mockReset();
    mocks.isStarting = false;
  });
  afterEach(() => {
    cleanup();
    sessionStorage.clear();
  });

  it('does not read the session or enable the engine until Today is visited', () => {
    const { rerender } = renderHook((props) => useTrainLoop(props), {
      initialProps: { isToday: false, canTrain: true, pausesEngine: false },
    });
    expect(mocks.loadSession).not.toHaveBeenCalled();
    expect(mocks.engineEnabled).toHaveBeenLastCalledWith(false);

    rerender({ isToday: true, canTrain: true, pausesEngine: false });
    expect(mocks.loadSession).toHaveBeenCalledTimes(1);
    expect(mocks.engineEnabled).toHaveBeenLastCalledWith(true);

    // One-way: leaving Today neither re-reads nor disables the engine.
    rerender({ isToday: false, canTrain: true, pausesEngine: false });
    expect(mocks.loadSession).toHaveBeenCalledTimes(1);
    expect(mocks.engineEnabled).toHaveBeenLastCalledWith(true);
  });

  it('stops the engine while a Sparring game is on screen, and starts it again after', () => {
    const { rerender } = renderHook((props) => useTrainLoop(props), {
      initialProps: { isToday: true, canTrain: true, pausesEngine: false },
    });
    rerender({ isToday: false, canTrain: true, pausesEngine: true });
    expect(mocks.engineEnabled).toHaveBeenLastCalledWith(false);
    rerender({ isToday: true, canTrain: true, pausesEngine: false });
    expect(mocks.engineEnabled).toHaveBeenLastCalledWith(true);
  });

  it('keeps one requestSessionReread identity across renders', () => {
    const { result, rerender } = renderHook((props) => useTrainLoop(props), {
      initialProps: { isToday: true, canTrain: true, pausesEngine: false },
    });
    const first = result.current.requestSessionReread;
    rerender({ isToday: true, canTrain: true, pausesEngine: false });
    rerender({ isToday: false, canTrain: true, pausesEngine: false });
    expect(result.current.requestSessionReread).toBe(first);
  });

  it('defers a requested re-read until Today is active again', () => {
    const { result, rerender } = renderHook((props) => useTrainLoop(props), {
      initialProps: { isToday: true, canTrain: true, pausesEngine: false },
    });
    expect(mocks.loadSession).toHaveBeenCalledTimes(1);
    rerender({ isToday: false, canTrain: true, pausesEngine: false });
    mocks.loadSession.mockClear();

    act(() => result.current.requestSessionReread());
    expect(mocks.loadSession).toHaveBeenCalledTimes(0);

    rerender({ isToday: true, canTrain: true, pausesEngine: false });
    expect(mocks.loadSession).toHaveBeenCalledTimes(1);
    expect(mocks.resetSolve).toHaveBeenCalledTimes(1);

    // The flag is consumed: a further render does not re-read.
    rerender({ isToday: true, canTrain: true, pausesEngine: false });
    expect(mocks.loadSession).toHaveBeenCalledTimes(1);
  });

  it('Start composes the session before entering the loop (Phase 269)', async () => {
    mocks.composeSession.mockResolvedValue({ session_id: 9, puzzles: [{}] } as TrainSessionResponse);
    const { result } = renderHook((props) => useTrainLoop(props), {
      initialProps: { isToday: true, canTrain: true, pausesEngine: false },
    });
    // The mount only reads; it never composes.
    expect(mocks.loadSession).toHaveBeenCalledTimes(1);
    expect(mocks.composeSession).not.toHaveBeenCalled();

    act(() => result.current.enterLoop());

    expect(mocks.composeSession).toHaveBeenCalledTimes(1);
    // showLoop also needs a current puzzle, which the mocked session hook never has, so this
    // pins the compose call; the page tests pin the loop itself.
    await waitFor(() => expect(mocks.composeSession).toHaveBeenCalledTimes(1));
  });

  it('a failed Start compose is swallowed (surfaced by isStartError, never unhandled)', async () => {
    mocks.composeSession.mockRejectedValue(new Error('boom'));
    const { result } = renderHook((props) => useTrainLoop(props), {
      initialProps: { isToday: true, canTrain: true, pausesEngine: false },
    });

    act(() => result.current.enterLoop());

    await waitFor(() => expect(mocks.composeSession).toHaveBeenCalledTimes(1));
  });

  it('a settings-save re-read is skipped while Start is composing (Phase 269 review)', () => {
    // Regression: the re-read replaced the session Start had just composed with null.
    const { result, rerender } = renderHook((props) => useTrainLoop(props), {
      initialProps: { isToday: true, canTrain: true, pausesEngine: false },
    });
    mocks.loadSession.mockClear();
    mocks.isStarting = true;
    rerender({ isToday: true, canTrain: true, pausesEngine: false });

    act(() => result.current.requestSessionReread());

    expect(mocks.loadSession).not.toHaveBeenCalled();
  });

  it('onEntered runs only when the compose brings puzzles; shouldEnter can veto', async () => {
    const onEntered = vi.fn();
    const { result } = renderHook((props) => useTrainLoop(props), {
      initialProps: { isToday: true, canTrain: true, pausesEngine: false },
    });

    mocks.composeSession.mockResolvedValueOnce({ session_id: null, puzzles: [] } as unknown as TrainSessionResponse);
    act(() => result.current.enterLoop({ onEntered }));
    await waitFor(() => expect(mocks.composeSession).toHaveBeenCalledTimes(1));
    await act(async () => undefined);
    expect(onEntered).not.toHaveBeenCalled();

    mocks.composeSession.mockResolvedValueOnce({ session_id: 9, puzzles: [{}] } as TrainSessionResponse);
    act(() => result.current.enterLoop({ onEntered, shouldEnter: () => false }));
    await act(async () => undefined);
    expect(onEntered).not.toHaveBeenCalled();

    mocks.composeSession.mockResolvedValueOnce({ session_id: 9, puzzles: [{}] } as TrainSessionResponse);
    act(() => result.current.enterLoop({ onEntered }));
    await waitFor(() => expect(onEntered).toHaveBeenCalledTimes(1));
  });
});
