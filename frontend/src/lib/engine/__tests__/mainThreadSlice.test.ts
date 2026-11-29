/**
 * withMainThreadSlicing: a provider call that settles from a cache (a microtask)
 * must not let the search chain expansions in one task past the slice budget.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MAIN_THREAD_SLICE_MS, withMainThreadSlicing } from '../mainThreadSlice';

describe('withMainThreadSlicing', () => {
  let now = 0;

  beforeEach(() => {
    vi.useFakeTimers();
    now = 0;
    vi.spyOn(performance, 'now').mockImplementation(() => now);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  /** Runs `count` cached calls back to back, each costing `costMs` of main-thread work. */
  async function chainCalls(sliced: (n: number) => Promise<number>, count: number, costMs: number): Promise<number[]> {
    const results: number[] = [];
    for (let i = 0; i < count; i += 1) {
      results.push(await sliced(i));
      now += costMs;
    }
    return results;
  }

  it('passes arguments and results through unchanged', async () => {
    const sliced = withMainThreadSlicing(async (a: number, b: string) => `${a}${b}`);
    await expect(sliced(1, 'x')).resolves.toBe('1x');
  });

  it('propagates a rejection', async () => {
    const sliced = withMainThreadSlicing(async (): Promise<number> => {
      throw new Error('boom');
    });
    await expect(sliced()).rejects.toThrow('boom');
  });

  it('does not yield while the task stays within the budget', async () => {
    const sliced = withMainThreadSlicing(async (n: number) => n);
    // No timer is advanced: a yield would park the chain on its zero timeout.
    const results = await chainCalls(sliced, 5, MAIN_THREAD_SLICE_MS / 10);
    expect(results).toEqual([0, 1, 2, 3, 4]);
  });

  it('parks the chain on a timer when the budget is exceeded (no timers run, no progress)', async () => {
    const sliced = withMainThreadSlicing(async (n: number) => n);
    let settled = 0;
    void chainCalls(
      async (n) => {
        const value = await sliced(n);
        settled += 1;
        return value;
      },
      6,
      MAIN_THREAD_SLICE_MS * 2,
    );
    // Drain microtasks without running any timer.
    for (let i = 0; i < 50; i += 1) await Promise.resolve();
    // Call 0 stamps the task, call 1 is already past the budget and must wait for a new task.
    expect(settled).toBe(1);
    await vi.runAllTimersAsync();
    expect(settled).toBe(6);
  });
});
