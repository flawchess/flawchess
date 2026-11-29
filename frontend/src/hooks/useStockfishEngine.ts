/**
 * useStockfishEngine — React hook wrapping Stockfish 18 lite-single WASM
 * in a Web Worker, exposing a UCI state machine as plain data.
 *
 * This hook is data-only; rendering lives in its consumers. It exposes:
 * - evalCp / evalMate
 * - pvLines (MultiPV = the caller's `multiPv` option)
 * - pvLines[0].moves[0] (best move UCI string)
 * - isReady / isAnalyzing + enabled control input
 *
 * Search control: adaptive debounce + go movetime 1500 nodes 2000000 + stopPendingRef.
 */

import { startTransition, useRef, useState, useCallback, useEffect } from 'react';
import * as Sentry from '@sentry/react';
import { workerErrorContext } from '@/lib/engine/workerErrorContext';
import { dedupePvLinesByFirstMove, parseInfoLine } from './uciParser';
import type { ParsedInfoLine, PvLine } from './uciParser';
import {
  markEngineAssetFailed,
  markEngineAssetPending,
  markEngineAssetReady,
  reportEngineAssetProgress,
} from '@/lib/engine/engineAssetProgress';
import {
  createStockfishWorker,
  ensureStockfishWorkerUrl,
} from '@/lib/engine/stockfishWorkerSource';

// ─── Constants ───────────────────────────────────────────────────────────────

/** Primary wall-clock search cap (milliseconds). Locked by ROADMAP SC#2. */
const MOVETIME_MS = 1500;

/** Secondary node-count valve — hardware-independent safety bound. */
const MAX_NODES = 2000000;

/** Rapid-step debounce window (ms): coalesces held arrow-key auto-repeat to one search. */
const RAPID_STEP_DEBOUNCE_MS = 150;

/**
 * Trailing-throttle window for
 * `pvLines`/`evalCp` commits during a search. Numerically equal to
 * `RAPID_STEP_DEBOUNCE_MS` but a DISTINCT mechanism — that debounces INPUT
 * (FEN navigation), this throttles OUTPUT (pvLines commits, ~20-40 info
 * lines per search each re-rendering the whole Analysis page). Do not
 * conflate the two — same warning `useFlawChessEngine.ts` carries for its
 * own onSnapshot throttle.
 */
const PV_COMMIT_THROTTLE_MS = 150;

// ─── Bound-line helpers ──────────────────────────────────────────────────────

/**
 * Decide what a parsed info line writes into the display map for its rank.
 *
 * - Exact line, or a bound line on a rank with no exact line yet: the line
 *   itself (a fresh PvLine), so first paint is never delayed.
 * - Bound line whose first move equals the rank's last exact line's first
 *   move: a copy of the exact line carrying only the bound line's live score
 *   and depth (the exact moves are kept).
 * - Bound line for a different move (a new move failing high): null, meaning
 *   "ignore", so a shown line's moves[0] and its score always belong to the
 *   same move.
 */
function pvEntryForInfo(parsed: ParsedInfoLine, lastExact: PvLine | undefined): PvLine | null {
  if (parsed.bound === 'exact' || lastExact === undefined) {
    return {
      multipv: parsed.multipv,
      depth: parsed.depth,
      moves: parsed.pv,
      evalCp: parsed.scoreCp,
      evalMate: parsed.scoreMate,
    };
  }
  if (parsed.pv[0] !== lastExact.moves[0]) return null;
  return { ...lastExact, depth: parsed.depth, evalCp: parsed.scoreCp, evalMate: parsed.scoreMate };
}

/**
 * Collapse a rank map by first move and renumber the survivors 1..k.
 * `dedupePvLinesByFirstMove` keeps the deeper duplicate at the earlier
 * position but with its own `multipv`, while `commitPvSnapshotNow` reads the
 * flat evalCp/evalMate/depth from rank 1. Renumbering keeps those flat fields
 * equal to `pvLines[0]`; no consumer reads `PvLine.multipv` except to sort.
 */
function dedupeRankMap(pvMap: ReadonlyMap<number, PvLine>): Map<number, PvLine> {
  const sorted = [...pvMap.values()].sort((a, b) => a.multipv - b.multipv);
  const deduped = new Map<number, PvLine>();
  dedupePvLinesByFirstMove(sorted).forEach((line, index) => {
    const rank = index + 1;
    deduped.set(rank, { ...line, multipv: rank });
  });
  return deduped;
}

// ─── Types ───────────────────────────────────────────────────────────────────

/** Internal UCI state machine states. */
type EngineState = 'idle' | 'thinking' | 'stopping';

export interface UseStockfishEngineOptions {
  /** Current board position. null keeps the engine idle (no go sent). */
  fen: string | null;
  /** When false the Worker is not created and analysis does not run. */
  enabled: boolean;
  /**
   * Number of candidate lines per search (UCI MultiPV). The caller owns the
   * policy: Analysis and Train free play derive it from the line/arrow
   * settings, the Train eval bar pins it to 1. A change re-searches the
   * current position at the new width WITHOUT restarting the worker.
   */
  multiPv: number;
}

export interface StockfishEngineState {
  /** Centipawns from white's POV; null while loading or if score is mate. */
  evalCp: number | null;
  /** Mate in N; positive=winning, negative=losing; null if centipawn score. */
  evalMate: number | null;
  /** Up to `multiPv` candidate lines sorted by multipv index. */
  pvLines: PvLine[];
  /** Search depth of the last completed (non-discarded) analysis. */
  depth: number;
  /** True while the engine is searching the current position. */
  isAnalyzing: boolean;
  /** True once the UCI init sequence completes (uciok + readyok). */
  isReady: boolean;
  /**
   * The FEN `pvLines` was most recently
   * reset/committed for. Set in the SAME effect (and same `fen`-change
   * render) that clears `pvLines` to `[]`, so it lags `fen` by exactly the
   * same one render `pvLines` does — letting a consumer distinguish "pvLines
   * genuinely belongs to the current position" from "pvLines is a stale
   * closure value from the previous position, captured in the same passive-
   * effect flush as this hook's own FEN-reset effect." Consumers must NOT
   * trust `pvLines` for a given FEN unless `currentFen === thatFen`.
   */
  currentFen: string | null;
}

// ─── Hook ────────────────────────────────────────────────────────────────────

export function useStockfishEngine({
  fen,
  enabled,
  multiPv,
}: UseStockfishEngineOptions): StockfishEngineState {
  // ─── Refs ──────────────────────────────────────────────────────────────────

  const workerRef = useRef<Worker | null>(null);

  /** Internal UCI state machine — mutated from the onmessage handler (no re-render). */
  const stateRef = useRef<EngineState>('idle');

  /**
   * Layer B stale-eval guard.
   * Set to true when stop is sent; cleared when the resulting bestmove arrives
   * and is discarded without committing to pvLines.
   */
  const stopPendingRef = useRef(false);

  /**
   * Ref-for-latest-value: keeps the most recent FEN visible inside event
   * callbacks without closing over stale state.
   */
  const currentFenRef = useRef<string | null>(null);

  /** Ref-for-latest-value: isReady visible inside event callbacks. */
  const isReadyRef = useRef(false);

  /** Ref-for-latest-value: the MultiPV the caller currently wants (synced each render). */
  const multiPvRef = useRef(multiPv);

  /**
   * The MultiPV last sent to THIS worker (null until uciok, reset on teardown).
   * Compared against `multiPvRef` so setoption is only ever (re)sent when the
   * value actually changed, and only while the engine is idle (analyze()).
   */
  const appliedMultiPvRef = useRef<number | null>(null);

  /**
   * In-flight MultiPV display map, keyed by multipv index. An exact info line
   * replaces its rank. A bound (lowerbound/upperbound) line is stored as-is on
   * a rank with no exact line yet, overlays only score and depth on a rank
   * whose exact line starts with the same move, and is ignored otherwise
   * (see `pvEntryForInfo`).
   */
  const pvMapRef = useRef<Map<number, PvLine>>(new Map());

  /**
   * Last EXACT info line per MultiPV rank for the in-flight search (mover POV,
   * like `pvMapRef`). The final bestmove commit restores these over the
   * display map.
   */
  const exactPvMapRef = useRef<Map<number, PvLine>>(new Map());

  /**
   * True once a bound line arrived for a rank that already held an exact line
   * (overlaid or ignored) during the in-flight search. Gates the first-move
   * dedupe at the final commit, so exact-only searches are never deduped.
   */
  const boundOnExactRankRef = useRef(false);

  /**
   * Side to move of the FEN currently being analyzed. UCI scores are reported
   * from the mover's POV, but evalCp/evalMate (and PvLine) are contractually
   * white-POV. We negate the committed score when black is to move so the sign
   * is correct on every ply. Bug fix: without this the eval was flipped on
   * alternating plies (black-to-move positions showed black's POV).
   */
  const analyzedSideToMoveRef = useRef<'w' | 'b'>('w');

  /**
   * Timestamp (ms) of the last FEN change, used by the adaptive debounce to
   * distinguish settled moves (no recent prior change → fire immediately) from
   * rapid-succession steps (held arrow key → coalesce via debounce window).
   * Initialized to 0; in real time Date.now() >> 0 so the first mount always
   * fires immediately.
   */
  const lastFenChangeAtRef = useRef(0);

  /**
   * Handle for the pending trailing pvLines commit
   * scheduled by `commitPvSnapshotThrottled`, or null when none is scheduled.
   */
  const pvCommitTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  /** Timestamp (ms) of the last committed pvLines snapshot — drives the trailing throttle. */
  const lastPvCommitAtRef = useRef(0);

  // ─── State ─────────────────────────────────────────────────────────────────

  const [isReady, setIsReady] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [evalCp, setEvalCp] = useState<number | null>(null);
  const [evalMate, setEvalMate] = useState<number | null>(null);
  const [pvLines, setPvLines] = useState<PvLine[]>([]);
  const [depth, setDepth] = useState(0);
  /** The FEN `pvLines` currently belongs to. */
  const [currentFen, setCurrentFen] = useState<string | null>(null);

  // ─── Ref sync (ref-for-latest-value) ───────────────────────────────────────

  // Sync refs to latest prop/state values each render so callbacks always see
  // the current values without closing over stale state.
  useEffect(() => {
    currentFenRef.current = fen;
    isReadyRef.current = isReady;
    multiPvRef.current = multiPv;
  });

  /**
   * Cancels a scheduled trailing pvLines commit, if
   * any. Declared ABOVE the FEN-change effect (and every other caller) so
   * every path that supersedes or ends the current search can reach it: the
   * FEN-change effect below, `analyze()`'s `'thinking'` stop branch, the
   * `bestmove` `stopPending` discard branch, the final `bestmove` (an
   * unconditional flush, not just a clear), and the worker-lifecycle
   * cleanup. Without clearing it on every one of those paths, a trailing
   * timer can fire between a stop and the next `analyze()`'s
   * `pvMapRef.current.clear()` and commit the previous position's lines —
   * the same defect the FEN-change stop below fixes, arriving by a different route. Stable
   * (empty deps) — only touches a ref.
   */
  const clearPendingPvCommit = useCallback(() => {
    if (pvCommitTimerRef.current !== null) {
      clearTimeout(pvCommitTimerRef.current);
      pvCommitTimerRef.current = null;
    }
  }, []);

  // ─── Debounce (Layer A stale-eval guard) ───────────────────────────────────

  /**
   * Adaptive debounce: fire immediately on a settled move (no recent prior
   * FEN change); only debounce when positions change in rapid succession
   * (held arrow-key auto-repeat). This lets the first engine line paint in
   * well under 100ms, while still coalescing rapid steps to a single search.
   *
   * Firing before engine init is safe: analyze() early-returns on
   * !isReadyRef.current and the debouncedFen+isReady effect re-fires once
   * isReady flips true.
   *
   * Bug fix: `debouncedFen` is wrapped in a `{ fen, nonce }`
   * object (a fresh literal every commit) rather than the bare fen string.
   * A caller whose `fen` prop OSCILLATES back to a value already held in
   * `debouncedFen` — e.g. the Train eval bar's FEN briefly revisiting the
   * puzzle's post-move position when a reveal-line step happens to replay the
   * exact move that was just played — used to hit React's `Object.is`
   * same-value bailout on `setDebouncedFen(fen)`: the RESET branch below
   * (`setEvalCp(null)` etc.) still ran (unconditional), but the debounced
   * commit that would have re-populated it never re-fired, since the
   * `[debouncedFen, isReady, analyze]` effect's dependency never actually
   * changed value. The result was a PERMANENTLY stuck neutral eval for that
   * FEN. The nonce guarantees a new object reference on every fen-effect run,
   * so the downstream analyze effect always re-fires when intended,
   * regardless of value coincidence.
   */
  const debounceNonceRef = useRef(0);
  const [debouncedTarget, setDebouncedTarget] = useState<{ fen: string | null; nonce: number } | null>(
    null,
  );
  const debouncedFen = debouncedTarget?.fen ?? null;
  const setDebouncedFen = useCallback((nextFen: string | null) => {
    debounceNonceRef.current += 1;
    setDebouncedTarget({ fen: nextFen, nonce: debounceNonceRef.current });
  }, []);
  useEffect(() => {
    // Bug fix: stop a still-thinking search for the
    // PREVIOUS position BEFORE this effect's own state clears below. Without
    // this, nothing stopped the superseded search on the RAPID (debounced)
    // path — for up to RAPID_STEP_DEBOUNCE_MS its info lines (and possibly
    // its bestmove) could commit into state while `currentFen` already
    // pointed at the new position, violating the documented `currentFen`
    // contract above. Reuses the exact same Layer B discard machinery
    // analyze()'s busy branch below already uses: the bestmove+stopPending
    // handler re-analyzes currentFenRef.current once the stale bestmove
    // lands, and analyze()'s 'stopping' early-return (FLAWCHESS-7V) absorbs
    // the debounced call that arrives in the meantime. Guarded on 'thinking'
    // only (never 'stopping') — sending a second stop while one is already
    // in flight is the exact FLAWCHESS-7V hazard shape.
    const worker = workerRef.current;
    if (worker && isReadyRef.current && stateRef.current === 'thinking') {
      worker.postMessage('stop');
      stopPendingRef.current = true;
      stateRef.current = 'stopping';
    }
    // Cancel any pending trailing pv commit — it belongs to the
    // position we are about to leave (same invariant every other
    // search-superseding/ending path below honors).
    clearPendingPvCommit();

    // The analyzed position changed: immediately drop the
    // previous position's PV lines + eval so the board never shows orphaned arrows from
    // the prior ply. Consumers fall back to precomputed data (game main line) until the
    // live engine reports for the new position.
    setPvLines([]);
    setEvalCp(null);
    setEvalMate(null);
    setDepth(0);
    // Committed in the SAME effect run as the
    // `pvLines` reset above, so `currentFen` lags `fen` by exactly the same
    // one render that `pvLines` does — a consumer reading both in the same
    // render either sees them both-stale-together (safe: currentFen !==
    // position, so the consumer knows not to trust pvLines) or both-fresh-
    // together, never a mismatched pairing.
    setCurrentFen(fen);
    if (fen === null) {
      setDebouncedFen(null);
      return;
    }
    const now = Date.now();
    const sinceLast = now - lastFenChangeAtRef.current;
    lastFenChangeAtRef.current = now;
    if (sinceLast > RAPID_STEP_DEBOUNCE_MS) {
      // Settled move (or first mount in real time where lastFenChangeAtRef is 0
      // and Date.now() >> 0): fire immediately so the first line paints near-instantly.
      setDebouncedFen(fen);
      return;
    }
    // Rapid succession: coalesce via debounce so a storm of FEN changes
    // produces only one search.
    const timer = setTimeout(() => setDebouncedFen(fen), RAPID_STEP_DEBOUNCE_MS);
    return () => clearTimeout(timer);
    // setDebouncedFen is a stable useCallback([]) — listed for exhaustive-deps
    // without churn.
  }, [fen, clearPendingPvCommit, setDebouncedFen]);

  // ─── Analyze ───────────────────────────────────────────────────────────────

  /**
   * Send position + go for the given FEN.
   *
   * If the engine is already thinking, sends stop and marks stopPendingRef so
   * the subsequent bestmove (termination response) is discarded. The go for
   * the new FEN is deferred until that stale bestmove arrives (handleLine).
   *
   * Wrapped in useCallback (no deps — reads from stable refs only) so it can
   * be stored in analyzeRef and called from the onmessage handler without
   * causing stale closure issues.
   */
  const analyze = useCallback((fenToAnalyze: string) => {
    const worker = workerRef.current;
    if (!worker || !isReadyRef.current) return;

    if (stateRef.current === 'thinking') {
      // Engine is mid-search: stop it; the go will be re-sent once the stale
      // bestmove arrives and stopPendingRef is cleared.
      worker.postMessage('stop');
      stopPendingRef.current = true;
      stateRef.current = 'stopping';
      // This search is being superseded — cancel
      // any pending trailing pv commit so it cannot land after the next
      // analyze() clears pvMapRef.
      clearPendingPvCommit();
      return;
    }

    if (stateRef.current === 'stopping') {
      // Bug fix (FLAWCHESS-7V): a stop is already in flight and we're awaiting its
      // terminating bestmove. Sending position+go now would race that in-flight stop
      // and trap the Stockfish WASM engine with "RuntimeError: unreachable". Do
      // nothing: the bestmove+stopPendingRef handler re-analyzes currentFenRef.current
      // (always the latest FEN) once the stale bestmove arrives. This path became
      // reachable when the adaptive debounce started firing settled moves immediately
      // instead of serializing every change behind a 150ms timer.
      return;
    }

    // Idle-only UCI option change (same rule as useStockfishGradingEngine): a
    // MultiPV change reaches the worker here, never from the 'thinking' or
    // 'stopping' branches above (FLAWCHESS-7V: UCI traffic racing an in-flight
    // stop traps the WASM engine). A change while thinking stops first; the
    // stale-bestmove handler then re-enters analyze() in the idle state.
    if (appliedMultiPvRef.current !== multiPvRef.current) {
      worker.postMessage(`setoption name MultiPV value ${multiPvRef.current}`);
      appliedMultiPvRef.current = multiPvRef.current;
    }

    // Clear pvMap so stale lines from the previous position do not bleed into
    // the snapshot that will be committed on the next bestmove. The last-exact
    // map and its bound flag are per-search state and reset with it.
    pvMapRef.current.clear();
    exactPvMapRef.current.clear();
    boundOnExactRankRef.current = false;
    // Record the side to move so the committed score can be normalized to
    // white-POV (UCI reports it from the mover's POV).
    analyzedSideToMoveRef.current = fenToAnalyze.split(' ')[1] === 'b' ? 'b' : 'w';
    worker.postMessage(`position fen ${fenToAnalyze}`);
    worker.postMessage(`go movetime ${MOVETIME_MS} nodes ${MAX_NODES}`);
    stateRef.current = 'thinking';
    setIsAnalyzing(true);
  }, [clearPendingPvCommit]); // stable — clearPendingPvCommit is itself a stable ([]) callback

  /**
   * Ref holding the analyze function, used inside Worker lifetime and
   * visibility effects to avoid adding analyze to their deps arrays
   * (which would re-run the worker effect on every render).
   *
   * analyze is a stable useCallback([]) — no render-phase update is needed;
   * the ref holds the same reference for the component's lifetime.
   */
  const analyzeRef = useRef(analyze);

  // ─── Worker lifecycle ──────────────────────────────────────────────────────

  useEffect(() => {
    if (!enabled) return;

    // An unmount that beats the shared fetch must
    // not construct (and immediately leak) a worker nobody will ever clean
    // up — this effect's own cleanup runs once, synchronously, on unmount;
    // `cancelled` lets the deferred `setupWorker` continuation below notice
    // that has already happened.
    let cancelled = false;

    // Register 'stockfish-wasm' as in-flight the
    // moment this effect starts spawning, BEFORE any of its async
    // progress/ready messages can arrive — closes the same race
    // `workerPool.ts::ensureSpawned()` closes for its own slots (see
    // `markEngineAssetPending`'s doc comment). Idempotent, so calling it here
    // in addition to `ensureStockfishWorkerUrl()`'s own (also synchronous)
    // registration is harmless — the second call is a no-op.
    markEngineAssetPending('stockfish-wasm');

    function setupWorker(sharedUrl: string | null): void {
      if (cancelled) return;

      // Construct through the shared source module
      // rather than a bare `new Worker(path)` — a non-null `sharedUrl`
      // routes this worker to the already-fetched-once `.wasm` via the
      // glue's own location-hash override; a null `sharedUrl` (shared fetch
      // never started or failed) still passes the versioned wasm path
      // through that same override rather than
      // falling back to an unversioned URL.
      const worker = createStockfishWorker(sharedUrl, 'single');
      workerRef.current = worker;

      // Bug fix: an async script-load failure (404, CSP
      // block, syntax error) never throws a catchable JS exception on the main
      // thread — it only surfaces here (mirrors workerPool.ts's createSlot()
      // onerror). Without this handler such a failure was completely
      // invisible: no Sentry event, `isReady` never became `true`, and the
      // shared 'stockfish-wasm' asset store never learned about it either.
      worker.onerror = (event: ErrorEvent) => {
        Sentry.captureException(new Error('Stockfish engine worker: worker load failure'), {
          tags: { source: 'stockfish-engine' },
          contexts: { worker_error: workerErrorContext(event) },
        });
        markEngineAssetFailed('stockfish-wasm');
      };

      // Wire the vendored glue's own,
      // already-shipped `progressPort` protocol — same shape as
      // `workerPool.ts::createSlot()`'s wiring, copied verbatim rather than
      // reinvented, so the standalone Stockfish worker used by the analysis
      // board reports download bytes under the same 'stockfish-wasm' asset id.
      // The glue already streams the `.wasm` internally; this is wiring, not a
      // second fetch. Feature-detect
      // `MessageChannel` and skip the wiring when absent — a missing progress
      // bar must never break engine spawn. Kept UNCONDITIONALLY
      // even on the non-null shared-URL path: it is the ONLY progress source
      // on the degraded null-URL path, and a worker built from the shared URL
      // simply reports a redundant, harmless "already done" stream.
      if (typeof MessageChannel !== 'undefined') {
        const { port1, port2 } = new MessageChannel();
        port1.onmessage = (e: MessageEvent<{ loaded: number; total: number }>) => {
          const { loaded, total } = e.data;
          reportEngineAssetProgress('stockfish-wasm', loaded, total);
        };
        worker.postMessage({ progressPort: port2 }, [port2]);
      }

      runWorkerHandshake(worker);
    }

    /**
     * Wires the UCI line handler and kicks off the handshake for `worker`.
     * Split out of `setupWorker` purely to keep that function
     * under the CLAUDE.md nesting/LOC limits.
     */
    function runWorkerHandshake(worker: Worker): void {
      /**
       * Commit the current pvMapRef snapshot to state (white-POV normalized),
       * immediately, bypassing the throttle below. Called by
       * `commitPvSnapshotThrottled`'s immediate branch and trailing timer, and
       * unconditionally on the final (non-stale) `bestmove` (that flush must
       * never be delayed or dropped). The info-line stale guard (stateRef !==
       * 'thinking' || stopPendingRef) ensures the THROTTLED entry point is
       * never called for a superseded search; this function itself does no
       * staleness check of its own.
       *
       * Note on bound (lowerbound/upperbound) lines: one paints as-is only on a
       * rank without an exact line yet (first paint is not delayed), moves just
       * the live score and depth when it is for the same move as the rank's
       * exact line, and is ignored for a different move. The final bestmove
       * flush restores each rank's last exact line.
       */
      function commitPvSnapshotNow(): void {
        // Normalize UCI's side-to-move score to white-POV (negate for black to
        // move) so evalCp/evalMate and every PvLine honor the white-POV contract.
        const whitePovSign = analyzedSideToMoveRef.current === 'b' ? -1 : 1;
        const toWhitePov = (v: number | null): number | null =>
          v === null ? null : v * whitePovSign;

        // Sort by multipv index so pvLines[0] is always the top line.
        const snapshot = [...pvMapRef.current.values()]
          .sort((a, b) => a.multipv - b.multipv)
          .map((l) => ({ ...l, evalCp: toWhitePov(l.evalCp), evalMate: toWhitePov(l.evalMate) }));
        setPvLines(snapshot);

        // Commit the top line's eval to the flat state fields.
        const topLine = pvMapRef.current.get(1);
        if (topLine !== undefined) {
          setEvalCp(toWhitePov(topLine.evalCp));
          setEvalMate(toWhitePov(topLine.evalMate));
          setDepth(topLine.depth);
        }
        lastPvCommitAtRef.current = Date.now();
      }

      /**
       * Trailing-throttled entry point the info-line
       * branch calls instead of committing on every line (~20-40 per search,
       * each one re-rendering the whole Analysis page). Immediate commit when
       * the last commit is older than PV_COMMIT_THROTTLE_MS (mirrors
       * useFlawChessEngine's onSnapshot throttle) — this is what keeps the
       * FIRST info line of a search painting immediately (lastPvCommitAtRef
       * starts at 0). Otherwise schedules exactly one trailing commit that
       * calls commitPvSnapshotNow at FIRE time (re-reading pvMapRef fresh, not
       * a captured snapshot), so it always reflects whatever accumulated while
       * it waited.
       */
      function commitPvSnapshotThrottled(): void {
        const now = Date.now();
        const sinceLast = now - lastPvCommitAtRef.current;
        if (sinceLast > PV_COMMIT_THROTTLE_MS) {
          commitPvSnapshotNow();
          return;
        }
        if (pvCommitTimerRef.current !== null) return; // trailing commit already scheduled
        pvCommitTimerRef.current = setTimeout(() => {
          pvCommitTimerRef.current = null;
          // Same low priority as the message handler below (see the note there).
          startTransition(commitPvSnapshotNow);
        }, PV_COMMIT_THROTTLE_MS);
      }

      /** Handle a single UCI line emitted by the engine Worker. */
      function handleLine(line: string): void {
        if (line === 'uciok') {
          worker.postMessage(`setoption name MultiPV value ${multiPvRef.current}`);
          appliedMultiPvRef.current = multiPvRef.current;
          worker.postMessage('isready');
          return;
        }

        if (line === 'readyok') {
          setIsReady(true);
          isReadyRef.current = true;
          // The real readiness signal for the shared asset
          // store — this standalone worker's UCI handshake completing means
          // the .wasm is loaded and the engine is usable.
          markEngineAssetReady('stockfish-wasm');
          // Analysis is triggered by the debouncedFen + isReady effect below.
          // We do NOT call analyze directly here to preserve the debounce invariant.
          return;
        }

        if (line.startsWith('info ')) {
          // Stale-eval guard: ignore info lines from a superseded search.
          // stopPendingRef means a stop was sent; the engine is winding down and
          // its lines belong to the old position.
          if (stateRef.current !== 'thinking' || stopPendingRef.current) return;
          const parsed = parseInfoLine(line);
          if (parsed === null) return;
          // Bug fix (SEED-261112-s4v): a stop that lands during an aspiration
          // re-search leaves a final lowerbound (1 move) or upperbound (2 moves)
          // line with a bound score. Writing it straight into the map used to
          // replace the rank's full exact line, so the analysis board and the
          // puzzle and blunder-check solution screens showed 1-2 move lines.
          // A bound line for the SAME move therefore only moves the live score
          // and depth; one for a DIFFERENT move is ignored, because its score
          // belongs to another move and keeping moves[0] and the score from one
          // move keeps buildEvalLookup and the reveal tree's live eval
          // consistent. Accepted: the shown best move can lag Stockfish's
          // bestmove by one unfinished iteration (same choice as backend fix
          // 261112-j47).
          const lastExact = exactPvMapRef.current.get(parsed.multipv);
          if (parsed.bound !== 'exact' && lastExact !== undefined) {
            boundOnExactRankRef.current = true;
          }
          const entry = pvEntryForInfo(parsed, lastExact);
          if (entry === null) return;
          pvMapRef.current.set(parsed.multipv, entry);
          if (parsed.bound === 'exact') exactPvMapRef.current.set(parsed.multipv, entry);
          // Throttled, not committed on every line.
          commitPvSnapshotThrottled();
          return;
        }

        if (line.startsWith('bestmove')) {
          if (stopPendingRef.current) {
            // Layer B discard: this bestmove is the termination
            // response to our stop — it reflects the previous position, not the
            // current one. Discard and re-analyze the current FEN (unless hidden).
            // Also cancel any pending trailing pv commit — it belongs
            // to the position being discarded here.
            clearPendingPvCommit();
            stopPendingRef.current = false;
            stateRef.current = 'idle';
            const current = currentFenRef.current;
            if (current && document.visibilityState !== 'hidden') {
              analyzeRef.current(current);
            }
            return;
          }

          // Non-stale bestmove: cancel any pending trailing commit and flush
          // the final pvMap snapshot immediately and unconditionally (the
          // final snapshot must never be delayed or dropped), then mark idle.
          clearPendingPvCommit();
          // Bug fix (SEED-261112-s4v): the search is over, so every rank
          // settles on its last exact line (moves, score, depth); only a rank
          // that never got an exact line keeps its bound line. Restoring after
          // a new move failed high can show the old best move twice (the same
          // final print puts it on another rank as an exact line), so dedupe by
          // first move in exactly that case. Never for an exact-only search,
          // which keeps its pre-existing behavior.
          exactPvMapRef.current.forEach((exactLine, rank) => {
            pvMapRef.current.set(rank, exactLine);
          });
          if (boundOnExactRankRef.current) {
            pvMapRef.current = dedupeRankMap(pvMapRef.current);
          }
          commitPvSnapshotNow();
          stateRef.current = 'idle';
          setIsAnalyzing(false);
        }
      }

      // Performance fix: engine output is committed as a React TRANSITION. Each
      // commit re-renders the whole consuming page (Analysis: ~15 per navigated
      // ply across its engines), and at default priority those renders ran as
      // blocking tasks that queued up ahead of the board's own update, so the
      // piece slide started late and stuttered while a search was running.
      // As transitions they are interruptible, batch with each other, and yield
      // to a navigation. Final state is unchanged: React applies queued updates
      // in the order they were dispatched, whatever their priority.
      worker.onmessage = (e: MessageEvent<string>) => {
        startTransition(() => handleLine(e.data));
      };

      // Kick off UCI initialisation — the engine will respond with 'uciok'.
      worker.postMessage('uci');
    }

    ensureStockfishWorkerUrl().then(setupWorker);

    return () => {
      cancelled = true;
      // The shared-URL promise may not have resolved yet — if
      // `setupWorker` never ran, there is no worker to stop/terminate, and
      // `cancelled` above stops the deferred continuation from constructing
      // one after this cleanup has already run.
      const worker = workerRef.current;
      if (worker) {
        // Always stop + terminate on unmount to prevent CPU/battery drain.
        worker.postMessage('stop');
        worker.terminate();
        workerRef.current = null;
      }
      // Reset readiness + state machine so a re-enable waits for the NEW worker's
      // readyok (which follows the `setoption MultiPV` sent on uciok). Bug:
      // isReady survived the toggle, so on re-enable analyze() fired a `go` on the
      // fresh worker BEFORE it had received `setoption MultiPV` — the re-search
      // ran at MultiPV=1, painting only the best-move arrow (no 2nd-best) until
      // the next position change re-triggered a search post-init. The applied
      // MultiPV is reset with it: the next worker has had no setoption yet.
      setIsReady(false);
      isReadyRef.current = false;
      appliedMultiPvRef.current = null;
      stateRef.current = 'idle';
      stopPendingRef.current = false;
      // Cancel any pending trailing pv commit — a
      // worker teardown (unmount/disable) must not leave a stale timer that
      // fires after this worker (and its pvMapRef data) are gone.
      clearPendingPvCommit();
    };
  }, [enabled, clearPendingPvCommit]); // re-run only if enabled toggles

  // ─── Debounced FEN → analyze ───────────────────────────────────────────────

  // Trigger analysis when both (a) debouncedFen is set AND (b) engine is ready.
  // Using isReady as a dep ensures the effect re-fires when the engine finishes
  // its init sequence (even if debouncedFen was already set before init completed).
  //
  // Bug fix: depends on `debouncedTarget` (the nonce-tagged
  // object, a fresh reference every commit) rather than the derived
  // `debouncedFen` string — depending on the bare string would reintroduce the
  // exact same-value bailout `setDebouncedFen` was just fixed to avoid.
  useEffect(() => {
    if (!debouncedFen || !isReady) return;
    analyze(debouncedFen);
  }, [debouncedTarget, debouncedFen, isReady, analyze]);

  // ─── MultiPV change → live re-search ────────────────────────────────

  // A line/arrow setting changed under a running engine: re-search the current
  // position at the new width without restarting the worker (multiPv is NOT in
  // the worker-lifecycle deps — that would re-instantiate the WASM and flash
  // the asset gate). From idle, analyze() resends setoption and searches at
  // once; from thinking it stops, and the stale-bestmove handler re-analyzes
  // (resending setoption from the idle branch). Before the
  // first uciok `appliedMultiPvRef` is null, so the init handshake owns the
  // first setoption and nothing is sent early.
  useEffect(() => {
    if (appliedMultiPvRef.current === null || appliedMultiPvRef.current === multiPv) return;
    const current = currentFenRef.current;
    if (current === null || !isReadyRef.current) return;
    analyze(current);
  }, [multiPv, analyze]);

  // ─── Tab-hide pause ─────────────────────────────────────────────────

  useEffect(() => {
    function handleVisibility(): void {
      const worker = workerRef.current;
      if (!worker || !isReadyRef.current) return;

      if (document.visibilityState === 'hidden') {
        if (stateRef.current === 'thinking') {
          worker.postMessage('stop');
          stopPendingRef.current = true;
          stateRef.current = 'stopping';
        }
      } else {
        // Visible again — re-analyze the current position (auto re-go).
        const current = currentFenRef.current;
        if (current) {
          analyzeRef.current(current);
        }
      }
    }

    document.addEventListener('visibilitychange', handleVisibility);
    return () =>
      document.removeEventListener('visibilitychange', handleVisibility);
  }, []); // stable refs — no deps required

  // ─── Return ────────────────────────────────────────────────────────────────

  return { evalCp, evalMate, pvLines, depth, isAnalyzing, isReady, currentFen };
}
