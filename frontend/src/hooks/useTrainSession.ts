/**
 * useTrainSession — the orchestrating hook for the Train session/solve loop
 * (mirrors useBotGame.ts's "one hook owns the loop" shape).
 *
 * Composes three TanStack Query mutations (`getCurrentSession`,
 * `composeOrResumeSession`, `solvePuzzle`) with the derived puzzle-queue state: the frozen `puzzles`
 * array from the session response, and `currentIndex` seeded to 0 — NEVER
 * `solved_count` (see below).
 *
 * Bug fix: `currentIndex` must not seed from
 * `TrainSessionResponse.solved_count`, which would assume `puzzles` is always
 * the FULL session array and solved_count the number to skip over. That
 * is wrong for a resumed session: the backend's resume path
 * (`load_session_puzzles`, `app/repositories/train_repository.py`) returns
 * ONLY the not-yet-attempted puzzles (`drill_solves.solved_at IS NULL`),
 * ordered by position — never the already-solved ones. So `puzzles.length`
 * on resume is `puzzle_count - solved_count`, and indexing at `solved_count`
 * overshoots the array, leaving `currentPuzzle` permanently null — the
 * "Resume session — N of M done" button renders correctly (it reads
 * `solved_count`/`puzzle_count` directly) but clicking it does nothing,
 * because `useTrainLoop`'s `showLoop` gate never turns true.
 * `puzzles[0]` IS the correct resume point in BOTH the fresh case (the full
 * array, so index 0 is the first puzzle) and the resume case (already only
 * the remaining puzzles, so index 0 is the next unsolved one) — the array's
 * own ordering already encodes "what to solve next," `solved_count` must
 * never be used as an array index. It IS still needed as the baseline for
 * the progress indicator's "i of N" display (see `TrainSolveScreen.tsx`),
 * since `currentIndex` alone only counts progress WITHIN this frontend
 * session, not the puzzles already solved before it loaded.
 *
 * Two calls, split in Phase 269 so a visit never composes a session:
 *
 * - `loadSession()` reads `GET /train/sessions/current`. `useTrainLoop` fires it
 *   automatically on the first Today visit as a STATUS read. It returns today's
 *   open or completed-in-window session, or null when there is none yet, plus the
 *   user's local `today`. It never composes, expires or discards anything.
 * - `composeSession()` is the Start/Resume press: `POST /train/sessions` resumes
 *   the open session or composes a new one, stamps it entered server-side, and
 *   resolves with the session the loop then plays.
 *
 * `loadSession()` is re-fired after a schedule-settings save (`TrainScheduleSettings`'s
 * `onSaved`, threaded through `TrainStartScreen`'s `onSettingsSaved` prop to
 * `useTrainLoop`'s `requestSessionReread`): an untouched open session whose size no
 * longer matches the setting reads as null (the server predicts the discard the next
 * Start performs), so the landing shows the new size instead of the stale one.
 *
 * `sessionScore`: seeded from the session response's `solved_results` — the server-returned
 * per-puzzle outcomes — via the same `scorePuzzle` + `aggregateSessionScore`
 * pair from `@/lib/trainScore` that grades a live solve, then accumulated in
 * memory as the loop progresses. Don't persist the score per device: it must
 * come from the server's `solved_results` so the recap is correct on every
 * device.
 *
 * Block-and-retry solve persistence: a
 * failed solve POST must never silently cost the user's spaced-repetition
 * progress. `advance()` is a no-op until the CURRENT puzzle's solve mutation
 * has actually succeeded (tracked via `solvedPositions`, keyed by
 * `TrainPuzzle.position`); `retrySolve()` re-submits the EXACT payload from
 * the last `solvePuzzle` call — never re-derived/re-graded, so a retry
 * cannot change the answer. `lastSolveResponse` mirrors the solve mutation's
 * own TanStack `data` (not a separate copy) so a retry's eventual success
 * surfaces through the same rendering path as a first-try success, with no
 * extra wiring; `resetSolve` clears it per-puzzle so a stale verdict/error
 * never bleeds into the next puzzle's initial render. Both mutations also repeat
 * themselves up to twice on a dropped connection (`retryOnNetworkError`), so a
 * single network blip never reaches the user or Sentry.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { trainApi } from '@/api/client';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';
import { retryOnNetworkError } from '@/lib/networkRetry';
import { aggregateSessionScore, scorePuzzle } from '@/lib/trainScore';
import type {
  SolveRequest,
  SolveResponse,
  SolvedResult,
  TrainPuzzle,
  TrainSessionResponse,
} from '@/types/train';

export interface UseTrainSessionResult {
  session: TrainSessionResponse | null;
  puzzles: TrainPuzzle[];
  /** Index into `puzzles`. Null before any session has been composed or when
   * `puzzles` is empty. Always seeded to 0 on load — `puzzles` is already
   * ordered to start at "the next thing to solve" in both the fresh and the
   * resume case (see module docstring). NOT the same
   * thing as how many puzzles the user has solved overall — see
   * `session.solved_count` for that. */
  currentIndex: number | null;
  currentPuzzle: TrainPuzzle | null;
  /** Read today's session (never composes). Called once automatically by `useTrainLoop`
   * on the first Today visit (a status read, not a loop-entry action — see module docstring). */
  loadSession: () => void;
  /** The Start/Resume press: resume or compose today's session and stamp it entered.
   * Resolves with the session; rejects on failure (surfaced as `isStartError`). */
  composeSession: () => Promise<TrainSessionResponse>;
  /** The user's local day from the last read, null until the first read lands. Non-null
   * with `session === null` means the read found no session yet. */
  today: string | null;
  /** The read is in flight. */
  isSessionPending: boolean;
  /** The read failed. */
  isSessionError: boolean;
  /** The Start/Resume compose is in flight. */
  isStarting: boolean;
  /** The last Start/Resume compose failed. */
  isStartError: boolean;
  /** Session score, seeded from the response's `solved_results` (server data,
   * not device-local) and accumulated in memory during the loop — see module
   * docstring. 0 before any puzzle has been solved. */
  sessionScore: number;
  /**
   * The number of puzzles actually scored so far in the session — the
   * session score's denominator. Computed as the session
   * response's `solved_results.length` (puzzles solved before this frontend
   * session loaded, per the server's own record) plus `solvedPositions.size`
   * (puzzles solved so far within it), updating on exactly the same tick as
   * `sessionScore` (both in the solve mutation's success path) — unlike
   * `currentIndex`, which only moves when Next is pressed and would read
   * stale on the very screen the score is shown. Both the numerator and this
   * denominator's base come from the same server-side `solved_results` list,
   * so they cannot disagree across devices.
   */
  sessionSolvedCount: number;
  /**
   * Every item solved this session — the score screen's sole source for "what returns and when". Seeded
   * from `data.solved_results` in the session mutation's `onSuccess` and
   * appended in the solve mutation's `onSuccess` from the live
   * `SolveResponse`, which already carries `source`/`item_status`/
   * `due_date`. The server's `solved_results` is EMPTY for a session
   * composed and completed in one sitting (the exact first-time-user
   * population), so the live append is what makes the
   * score screen truthful there; the seed is what makes it survive a
   * reload or a phone handoff. Reseeded (never accumulated) on every fresh
   * `loadSession()` or `composeSession()` call, exactly like `solvedPositions` above.
   */
  solvedOutcomes: SolvedResult[];
  solvePuzzle: (body: SolveRequest) => Promise<SolveResponse>;
  isSolvePending: boolean;
  isSolveError: boolean;
  /** The most recent successful solve mutation result (TanStack `data`) —
   * null before the first success, and while a subsequent puzzle's attempt is
   * pending/erroring, so a stale prior-puzzle verdict never leaks into the
   * current puzzle's render (cleared per-puzzle by `resetSolve`). */
  lastSolveResponse: SolveResponse | null;
  /** The `TrainPuzzle.position` that `lastSolveResponse` belongs to (the
   * mutation's own `variables`, so the two can never drift), or null when
   * there is no landed verdict.
   *
   * Bug fix (FLAWCHESS-64): `resetSolve()` runs in a puzzle-keyed EFFECT, so
   * on the Next transition there is one commit where the render already has
   * the next puzzle but the mutation still holds the previous puzzle's data.
   * Consumers must pair the verdict with this position rather than treating
   * a non-null `lastSolveResponse` as "the current puzzle is solved" — the
   * reveal GET fired in that window 409s ("Puzzle not yet attempted"). */
  lastSolvedPosition: number | null;
  /** Re-submits the exact same payload as the last `solvePuzzle` call
   * — a no-op until a solve attempt has been made. */
  retrySolve: () => void;
  /** Clears the solve mutation's data/error state — called on every puzzle
   * transition so a previous puzzle's verdict/error never bleeds into the
   * next one's initial render. */
  resetSolve: () => void;
  /** Advance to the next puzzle in the frozen queue. A no-op while the
   * current puzzle's solve mutation has not succeeded (block-and-
   * retry) — a lost solve must never silently let the user move on. */
  advance: () => void;
}

export function useTrainSession(): UseTrainSessionResult {
  const queryClient = useQueryClient();
  const [session, setSession] = useState<TrainSessionResponse | null>(null);
  const [currentIndex, setCurrentIndex] = useState<number | null>(null);
  const [sessionScore, setSessionScore] = useState(0);
  // Positions whose solve mutation has succeeded — advance() gates
  // on membership rather than trusting isSolveError's absence alone (defense
  // in depth: a stale/never-attempted state must also block).
  const [solvedPositions, setSolvedPositions] = useState<ReadonlySet<number>>(new Set());
  // The exact payload to re-submit on retry — never re-derived.
  const [lastSolvePayload, setLastSolvePayload] = useState<SolveRequest | null>(null);
  // The live per-solve outcome
  // accumulator — see the `UseTrainSessionResult.solvedOutcomes` doc comment.
  const [solvedOutcomes, setSolvedOutcomes] = useState<SolvedResult[]>([]);
  const [today, setToday] = useState<string | null>(null);

  // Seeds every piece of loop state from a session the server returned (or clears it for
  // none). Shared by the landing read and the Start/Resume compose.
  function applySession(data: TrainSessionResponse | null): void {
    setSession(data);
    // ALWAYS seed at 0, never at solved_count — see
    // module docstring. `puzzles` already starts at the resume point in
    // both the fresh (full array) and resume (remaining-only array) cases.
    setCurrentIndex(data !== null && data.puzzles.length > 0 ? 0 : null);
    // Seed the score from the server's own solved_results via the shared
    // scorePuzzle/aggregateSessionScore pair, not a device-local tally, so it
    // is correct across devices.
    const solvedResults = data?.solved_results ?? [];
    setSessionScore(
      aggregateSessionScore(solvedResults.map((r) => scorePuzzle(r.correct_guess, r.move_quality)))
        .total,
    );
    // solved_results is now the authoritative record of what the server
    // has recorded, so a solvedPositions set left over from an earlier
    // loop on this same mount would double-count against the score just
    // seeded above. Safe to clear unconditionally: both calls only fire
    // from the landing screen (mount, the settings-saved re-read, and the
    // Start/Resume press) — never mid-puzzle — so this can never strand
    // advance()'s block-and-retry gate, since the puzzle in front of the
    // user was never in solvedPositions to begin with.
    setSolvedPositions(new Set());
    // Reseed, never accumulate — same
    // discipline as `setSolvedPositions` above, for the same reason.
    // This covers the resume/reload/phone-handoff path; a session played
    // straight through in one sitting starts here at `[]` and is filled
    // live below.
    setSolvedOutcomes(solvedResults);
  }

  // Bug fix (Phase 269 review): a landing read and the Start compose both seed the session, with
  // no ordering between them. A read that was in flight when Start composed (or a settings-save
  // re-read predicting the discard of the session just started) resolved with null afterwards
  // and threw the player out of the loop. Every compose bumps this epoch; a read result whose
  // epoch is stale is dropped.
  const composeEpoch = useRef(0);

  const readMutation = useMutation({
    mutationFn: async () => {
      const epoch = composeEpoch.current;
      const current = await trainApi.getCurrentSession();
      return { epoch, current };
    },
    // FLAWCHESS-24: repeat on a dropped connection (a read, so always safe). Default
    // networkMode and retryDelay (1 s, then 2 s) on purpose: offline, the retry pauses and the
    // landing loads by itself on reconnect, with no button needed.
    retry: retryOnNetworkError,
    onSuccess: ({ epoch, current }) => {
      setToday(current.today);
      if (epoch !== composeEpoch.current) return;
      applySession(current.session);
    },
  });

  const composeMutation = useMutation({
    mutationFn: () => {
      composeEpoch.current += 1;
      return trainApi.composeOrResumeSession();
    },
    // FLAWCHESS-24: repeat on a dropped connection. Safe because the compose is resume-safe: a
    // repeat finds the open session (and an overlapping first request is held off by the
    // uq_drill_sessions_user_open index, whose IntegrityError resumes the winner's session).
    retry: retryOnNetworkError,
    onSuccess: (data) => {
      applySession(data);
      // The nav badge counted the full session size before Start (no session yet, Phase 269
      // D-03); now that one exists it counts the composed session's own remainder.
      void queryClient.invalidateQueries({ queryKey: TRAIN_PROGRESS_QUERY_KEY });
    },
  });

  const solveMutation = useMutation({
    mutationFn: ({ sessionId, body }: { sessionId: number; body: SolveRequest }) =>
      trainApi.solvePuzzle(sessionId, body),
    // FLAWCHESS-24: repeat on a dropped connection. Safe because the server claims the row with
    // an UPDATE guarded on solved_at IS NULL, so a repeat of the identical payload returns the
    // stored outcome instead of scoring twice. Default retryDelay (1 s, then 2 s).
    retry: retryOnNetworkError,
    // 'always': a retry that finds the device offline must fail, not pause. A paused solve
    // would leave "Checking your move…" up indefinitely (TrainSolveScreen forbids that) and
    // could land after the user left the loop and re-read the session, counting the puzzle
    // twice on screen. Offline it settles to the "Couldn't save your result." row with Retry.
    networkMode: 'always',
    onSuccess: (data, variables) => {
      // The single scorePuzzle formula, never re-derived here.
      const points = scorePuzzle(data.correct_guess, data.move_quality);
      // In-memory accumulation only, so the in-loop counter ticks live on
      // every solve with no localStorage persistence. A reload refetches truth
      // (solved_results) instead of replaying a device-local cache.
      setSessionScore((prev) => prev + points);
      setSolvedPositions((prev) => {
        const next = new Set(prev);
        next.add(variables.body.position);
        return next;
      });
      // Appended straight from the
      // live SolveResponse — never re-derived, mirrors the "never re-derived
      // here" discipline `sessionScore` already follows above.
      setSolvedOutcomes((prev) => [
        ...prev,
        {
          correct_guess: data.correct_guess,
          move_quality: data.move_quality,
          source: data.source,
          item_status: data.item_status,
          due_date: data.due_date,
        },
      ]);
      // Invalidate on EVERY solve, not just the last one. The nav
      // badge's waiting_count is `puzzle_count - solved_count` server-side
      // (get_waiting_puzzle_count branch 1), so it drops by one on each
      // solve — gating this on session_complete left the counter frozen at
      // its start-of-session value until the final puzzle, then jumping
      // straight to 0. The last solve is still the important one (it flips
      // the row to 'completed', drops waiting_count to 0 so the dot
      // disappears, and settles the streak/shield the progress row shows) —
      // it is now just the last of N rather than a special case. The nav
      // badge and the progress row both read this SAME cached key, which
      // nothing else on this page invalidates.
      void queryClient.invalidateQueries({ queryKey: TRAIN_PROGRESS_QUERY_KEY });
    },
  });

  // Every callback below depends on the mutation's own `.mutate`/
  // `.mutateAsync`/`.reset` rather than on the whole `readMutation` / `composeMutation` /
  // `solveMutation` RESULT object, which is a NEW object on every render.
  // Those three are bound once in MutationObserver's constructor
  // (query-core mutationObserver.js `bindMethods`) and the observer is
  // created once per component (react-query useMutation's `useState`), so
  // they are stable for the component's lifetime — which makes each callback
  // below stable too.
  //
  // This is not a micro-optimization. An unstable callback makes any CALLER
  // effect that depends on it re-run every render, and the workaround for
  // that (a "fire only once" ref latch in useTrainLoop's mount effect) hung the
  // page under StrictMode — see that effect's comment for the full story.
  const { mutate: mutateRead } = readMutation;
  const { mutateAsync: mutateComposeAsync, reset: resetCompose } = composeMutation;
  // Read through a ref so `loadSession` keeps a stable identity (see above).
  const composeFailedRef = useRef(false);
  const composeFailed = composeMutation.isError;
  useEffect(() => {
    composeFailedRef.current = composeFailed;
  }, [composeFailed]);
  // Set in the press itself. Bug fix (Phase 288 review): a Start that waited for a settings save
  // composes in the same commit in which that save asks for a re-read. `isStarting` was still
  // false there, and the read took the epoch of the compose, so its answer was not dropped.
  const isComposingRef = useRef(false);
  // The re-read is caught up when that compose fails and the landing stays.
  const hasSkippedReadRef = useRef(false);
  const loadSession = useCallback(() => {
    if (isComposingRef.current) {
      hasSkippedReadRef.current = true;
      return;
    }
    // A failed Start's error line clears once the landing is read again. Only a failed compose
    // is reset: resetting a pending one would hide its spinner before it lands.
    if (composeFailedRef.current) resetCompose();
    mutateRead();
  }, [mutateRead, resetCompose]);

  const composeSession = useCallback(async (): Promise<TrainSessionResponse> => {
    isComposingRef.current = true;
    hasSkippedReadRef.current = false;
    try {
      return await mutateComposeAsync();
    } catch (error) {
      // Not `loadSession`, which would clear the error line.
      if (hasSkippedReadRef.current) mutateRead();
      throw error;
    } finally {
      isComposingRef.current = false;
    }
  }, [mutateComposeAsync, mutateRead]);

  const advance = useCallback(() => {
    // Block-and-retry: never advance past a puzzle whose solve has
    // not succeeded — a pending/errored mutation, or one that has not even
    // been attempted for the CURRENT puzzle yet, blocks the index bump.
    setCurrentIndex((idx) => {
      if (idx === null) return null;
      const currentPosition = session?.puzzles[idx]?.position;
      if (currentPosition === undefined) return idx;
      if (!solvedPositions.has(currentPosition)) return idx;
      return idx + 1;
    });
  }, [session, solvedPositions]);

  const puzzles = session?.puzzles ?? [];
  const currentPuzzle =
    currentIndex !== null && currentIndex >= 0 && currentIndex < puzzles.length
      ? (puzzles[currentIndex] ?? null)
      : null;

  const { mutateAsync: mutateSolveAsync, reset: resetSolveMutation } = solveMutation;

  const solvePuzzle = useCallback(
    (body: SolveRequest): Promise<SolveResponse> => {
      const sessionId = session?.session_id;
      if (sessionId == null) {
        return Promise.reject(new Error('No active Train session'));
      }
      setLastSolvePayload(body);
      return mutateSolveAsync({ sessionId, body });
    },
    [session?.session_id, mutateSolveAsync],
  );

  const retrySolve = useCallback(() => {
    // Re-submit the IDENTICAL payload — never re-derive/re-grade a
    // new verdict on retry, so a retry cannot change the answer.
    if (lastSolvePayload === null) return;
    void solvePuzzle(lastSolvePayload);
  }, [lastSolvePayload, solvePuzzle]);

  const resetSolve = useCallback(() => {
    resetSolveMutation();
  }, [resetSolveMutation]);

  return {
    session,
    puzzles,
    currentIndex,
    currentPuzzle,
    loadSession,
    composeSession,
    today,
    isSessionPending: readMutation.isPending,
    isSessionError: readMutation.isError,
    isStarting: composeMutation.isPending,
    isStartError: composeMutation.isError,
    sessionScore,
    // Base comes from solved_results.length (server-side, same source the
    // score numerator seeds from), not the separate solved_count field —
    // solved_count stays on the response for its other consumer
    // (TrainStartScreen's landing-state resolution).
    sessionSolvedCount: (session?.solved_results.length ?? 0) + solvedPositions.size,
    solvedOutcomes,
    solvePuzzle,
    isSolvePending: solveMutation.isPending,
    isSolveError: solveMutation.isError,
    lastSolveResponse: solveMutation.data ?? null,
    // `variables` is the payload of the SAME call `data` came from (a new
    // mutate() clears data back to undefined), so this pair is always
    // self-consistent — see the interface docstring (FLAWCHESS-64).
    lastSolvedPosition:
      solveMutation.data !== undefined ? (solveMutation.variables?.body.position ?? null) : null,
    retrySolve,
    resetSolve,
    advance,
  };
}
