// @vitest-environment jsdom
/**
 * The two pauses of the bot game clock (Phase 288 D2, AC-8): a hidden tab and a hold. The tab
 * pause on its own is covered through `useBotGame.test.ts`.
 */
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useBotGameClock } from '@/hooks/useBotGameClock';
import type { UseBotGameClockOptions } from '@/hooks/useBotGameClock';

const BASE_SECONDS = 600;
const START = new Date('2026-12-24T10:00:00Z').getTime();

function setHidden(hidden: boolean): void {
  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    get: () => (hidden ? 'hidden' : 'visible'),
  });
  document.dispatchEvent(new Event('visibilitychange'));
}

function mountClock() {
  const options: UseBotGameClockOptions = {
    baseSeconds: BASE_SECONDS,
    userColor: 'white',
    live: true,
    activeColor: 'white',
    outcome: null,
    hasFiredLowTimeRef: { current: false },
    finalizeGame: vi.fn(),
  };
  return renderHook(() => useBotGameClock(options)).result;
}

describe('useBotGameClock hold', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(START);
  });
  afterEach(() => {
    setHidden(false);
    vi.useRealTimers();
  });

  const wait = (ms: number): void => {
    act(() => {
      vi.advanceTimersByTime(ms);
    });
  };

  it('stands still while held and runs on afterwards', () => {
    const clock = mountClock();
    wait(2_000);
    act(() => clock.current.holdClock());
    wait(3_000);
    expect(clock.current.chargeableElapsedMs()).toBe(2_000);
    expect(clock.current.whiteClockMs).toBe(BASE_SECONDS * 1000 - 2_000);
    act(() => clock.current.releaseClock());
    wait(1_000);
    expect(clock.current.chargeableElapsedMs()).toBe(3_000);
    expect(clock.current.whiteClockMs).toBe(BASE_SECONDS * 1000 - 3_000);
  });

  it('gives overlapping pauses back once, whichever ends last', () => {
    const clock = mountClock();
    wait(1_000);
    act(() => clock.current.holdClock());
    wait(1_000);
    act(() => setHidden(true));
    wait(1_000);
    act(() => clock.current.releaseClock());
    wait(5_000);
    expect(clock.current.chargeableElapsedMs()).toBe(1_000);
    act(() => setHidden(false));
    wait(1_000);
    expect(clock.current.chargeableElapsedMs()).toBe(2_000);
  });

  it('ignores a repeated hold and a release without one', () => {
    const clock = mountClock();
    wait(1_000);
    act(() => clock.current.releaseClock());
    act(() => clock.current.holdClock());
    wait(1_000);
    act(() => clock.current.holdClock());
    wait(1_000);
    act(() => clock.current.releaseClock());
    act(() => clock.current.releaseClock());
    expect(clock.current.chargeableElapsedMs()).toBe(1_000);
  });
});
