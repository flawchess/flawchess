/**
 * Main-thread time slicing for the live FlawChess Engine search on /analysis.
 *
 * `mctsSearch` runs its tree bookkeeping (selection, chess.js move generation,
 * backup) on the main thread, between awaits on its providers. When the pool's
 * grade cache and the Maia policy cache already hold a position, those awaits
 * resolve as microtasks, so the search chains expansion after expansion without
 * ever returning to the event loop. Measured on the analysis board: single
 * tasks of 300-400 ms shortly after a navigation, exactly while the piece
 * slides. A stepped-to position hits those caches a lot, because the previous
 * ply's search already explored its subtree.
 *
 * `withMainThreadSlicing` wraps a provider call so that, once the current task
 * has run longer than `MAIN_THREAD_SLICE_MS`, the result is handed back in a new
 * task instead. The search itself is untouched (same calls, same results, same
 * order of its own decisions); only the moment a settled result is delivered
 * moves. Applied at the hook's call site, so bot play and the calibration
 * harness keep their timing.
 */

/** How long the search may hold the main thread before it yields (about half a 60 Hz frame). */
export const MAIN_THREAD_SLICE_MS = 8;

interface SchedulerWithYield {
  yield?: () => Promise<void>;
}

/** Resolves in a new task. `scheduler.yield()` where the browser has it, else a zero timeout. */
function yieldToEventLoop(): Promise<void> {
  const scheduler = (globalThis as { scheduler?: SchedulerWithYield }).scheduler;
  if (typeof scheduler?.yield === 'function') return scheduler.yield();
  return new Promise((resolve) => setTimeout(resolve, 0));
}

/**
 * Wraps an async provider call with the slicing described in the module header.
 * One wrapper instance tracks one "current task": the first call to settle in a
 * task stamps its start, and a zero timeout (which can only fire once that task
 * and its microtasks are done) clears the stamp again.
 */
export function withMainThreadSlicing<Args extends unknown[], Result>(
  call: (...args: Args) => Promise<Result>,
): (...args: Args) => Promise<Result> {
  let taskStartedAt: number | null = null;
  return async (...args: Args): Promise<Result> => {
    const result = await call(...args);
    if (taskStartedAt === null) {
      taskStartedAt = performance.now();
      setTimeout(() => {
        taskStartedAt = null;
      }, 0);
    } else if (performance.now() - taskStartedAt > MAIN_THREAD_SLICE_MS) {
      await yieldToEventLoop();
    }
    return result;
  };
}
