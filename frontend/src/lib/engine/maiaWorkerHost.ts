/**
 * maiaWorkerHost — a single, refcounted Maia Web Worker shared by every
 * `/analysis` consumer.
 *
 * Without a shared host, `/analysis` would run up to THREE independent Maia
 * workers simultaneously: `useMaiaEngine` (live chart), `useGemSweep`
 * (background sweep, via its own `useMaiaEngine` call), and `maiaQueue`
 * (FlawChess Engine's policy provider) — each holding its own ~226 MB ONNX
 * Runtime WASM heap. Desktop: up to 3 workers (~678 MB). Mobile/low-power
 * (where the gem sweep is gated off by `isLowPowerDevice()`): 2 workers
 * (~452 MB — the configuration that actually OOM'd mobile Safari on
 * FLAWCHESS-92).
 *
 * This host keeps that to ONE Worker + ONE ONNX session, refcounted by
 * lease. The enabling simplification: the host serialises to exactly ONE
 * inference in flight on the wire at any time, so the worker's `result`
 * message is unambiguous without any request-id — ORT can't run two
 * inferences concurrently on one session anyway, so separate "parallel"
 * workers would only buy parallelism by paying 3x the heap.
 *
 * The two existing consumer disciplines are NOT merged into this host — they
 * stay ABOVE it, driving it as plain leases:
 *  - `useMaiaEngine` keeps its `pendingFenRef` single-in-flight "drop and
 *    reissue" discipline (only the latest position matters for a live chart).
 *  - `maiaQueue` keeps its no-drop FIFO with per-request promises (every
 *    `policy()` call issued by `mctsSearch.ts` needs an answer — dropping one
 *    would leave an expansion's promise hanging forever) and its own
 *    same-FEN batching (deduped distinct ELOs, never the full ladder) BEFORE
 *    calling this host's `analyze()` once per batch.
 * Their caches, however, ARE shared: the UCI-keyed
 * `fen|elo` policy cache lives in `maiaPolicyCache.ts`, write-through
 * populated by `useMaiaEngine`'s chart on every ladder rung and read by
 * `maiaQueue`'s `policy()` on a hit — so a position the chart already
 * inferred serves the engine's own root policy call without a second Maia
 * forward pass. This host still owns transport only (worker spawn/respawn/
 * death, one in-flight request, priority ordering) and guarantees every
 * `analyze()` promise settles; it holds no cache of its own.
 *
 * The respawn and Sentry-capture logic lives here: `useMaiaEngine.ts` and
 * `maiaQueue.ts` never construct a Worker or handle
 * `webgpu-unavailable`/`onerror` themselves.
 */

import * as Sentry from '@sentry/react';
import { workerErrorContext } from '@/lib/engine/workerErrorContext';
import {
  captureMaiaWorkerError,
  classifyMaiaWorkerError,
  MaiaWorkerError,
  type MaiaErrorSource,
  type MaiaSpawnPath,
} from '@/lib/maiaWorkerErrors';
import { supportsWasmSimd } from './wasmSimd';
import { isIosWebKit } from './iosWebKit';
import {
  armMaiaPageKillSentinel,
  disarmMaiaPageKillSentinel,
  noteMaiaDispatch,
  noteMaiaResult,
} from './maiaPageKillSentinel';
import {
  getEngineAssetsSnapshot,
  markEngineAssetFailed,
  markEngineAssetPending,
  markEngineAssetReady,
  markEngineAssetsUnsupported,
  reportEngineAssetProgress,
  resetEngineAssetForRefetch,
} from './engineAssetProgress';
import { ensureOrtRuntime, fetchWasmOnlyOrtRuntime, type OrtBackend } from './ortRuntimeSource';
import { ENGINE_ASSET_CACHE_NAME, ENGINE_ASSET_VERSION_QUERY, versionedEngineAssetUrl } from './engineAssetCache';

// ─── Constants ───────────────────────────────────────────────────────────────

/**
 * Versioned URL (path plus the shared `?v=<n>` query) to the vendored Maia
 * Worker served from public/maia/. `maiaQueue.ts` leases this host rather
 * than constructing a separate Worker of its own.
 */
export const MAIA_WORKER_PATH = versionedEngineAssetUrl('/maia/maia-worker.js');

/**
 * Matches onnxruntime-web's own rejection message
 * ("WebAssembly backend initializing failed due to timeout.") once
 * `ort.env.wasm.initTimeout` (maia-worker.js's `MAIA_WASM_INIT_TIMEOUT_MS`)
 * bounds a blocked-pthread-worker hang instead of letting `create()` hang
 * forever. Distinguishes this ONE recoverable pre-ready failure mode from
 * every other pre-ready init error (OOM, a genuine model-load failure, an
 * unrelated ONNX error) — those still fail the worker outright via
 * `failAllLeasesAndDropWorker`.
 */
const THREADED_INIT_TIMEOUT_PATTERN = /initializ(?:ing|ation).*timeout/i;

// ─── Types ──────────────────────────────────────────────────────────────────

export interface MaiaAnalyzeResult {
  fen: string;
  rawPolicyByElo: { elo: number; policy: Float32Array }[];
  wdlByElo: { elo: number; wdl: Float32Array }[];
  backend: 'webgpu' | 'wasm';
}

export interface MaiaWorkerLease {
  /** Enqueues one `analyze` request; resolves/rejects once this specific request settles. */
  analyze(fen: string, eloInputs: readonly number[]): Promise<MaiaAnalyzeResult>;
  /** Resolves with the active backend once the shared worker reports `ready` (lazily spawns if needed). */
  whenReady(): Promise<'webgpu' | 'wasm'>;
  /** Synchronous read of the current backend — null until `ready`. */
  getBackend(): 'webgpu' | 'wasm' | null;
  /** Drops this lease. At zero remaining leases, terminates the worker and frees the heap. */
  release(): void;
}

export interface AcquireMaiaWorkerOptions {
  /** Distinguishes this lease's Sentry captures — `maia-worker` (chart/gem-sweep) vs `maia-queue-worker` (FlawChess Engine). */
  source: MaiaErrorSource;
  /** `true` = jump queued background requests (but never preempt the in-flight one) — the live chart. `false` = background (gem sweep, engine search). */
  priority: boolean;
  /** Fired once, when the shared worker dies unexpectedly (onerror, or a pre-ready error) — NOT fired for a webgpu-unavailable respawn, which is transparent to leases. */
  onFatal?: () => void;
}

/** Raw worker payload shape for a completed `analyze` (see maia-worker.js header). */
interface WorkerResultMessage {
  type: 'result';
  fen: string;
  rawPolicyByElo: { elo: number; policy: Float32Array }[];
  wdlByElo: { elo: number; wdl: Float32Array }[];
  backend: 'webgpu' | 'wasm';
}

type WorkerMessage =
  // `numThreads` is the wasm thread count
  // `chooseWasmThreadCount()` chose on the worker side — see maia-worker.js.
  | { type: 'ready'; backend: 'webgpu' | 'wasm'; numThreads: number; ortVersion?: string | null }
  | { type: 'progress'; loaded: number; total: number }
  | WorkerResultMessage
  | { type: 'error'; message: string }
  // No model bytes ride along: every spawn reads the model from CacheStorage.
  | { type: 'webgpu-unavailable'; message: string };

/**
 * Outgoing init message shape. `backend` is REQUIRED and always exactly
 * `'webgpu' | 'wasm'` — the main thread (this host, via
 * `ortRuntimeSource.ts`'s adapter probe) makes the backend decision BEFORE
 * the Worker is constructed, so the worker never probes the adapter itself.
 * `runtimeBuffer` is the onnxruntime-web runtime `.wasm` bytes for
 * `ort.env.wasm.wasmBinary` — absent when the shared runtime fetch degraded to
 * `null`, in which case the worker leaves `wasmBinary` unset and
 * onnxruntime-web resolves the binary from `wasmPaths`.
 *
 * `assetCacheName` is set from
 * `ENGINE_ASSET_CACHE_NAME` (imported, never duplicated as a literal — the
 * worker cannot `import` this TS module) on EVERY spawn in `constructWorker`,
 * covering both the `'auto'` and the `'wasm'` respawn branch with the one
 * assignment. It is the SAME versioned CacheStorage name `engineAssetCache.ts`
 * opens on the main thread, so `maia-worker.js`'s own small mirror of that
 * cache logic reaches the identical cache by name rather than a duplicated
 * literal — the mechanism that makes a second Maia worker spawn (the
 * per-game respawn `BotsGame`'s `key={boot.nonce}` remount guarantees) cost
 * zero network after the first complete download.
 *
 * No model bytes travel in this message: every replacement worker reads the
 * model from the SAME versioned cache via `assetCacheName`, which costs zero
 * network whenever the model was already downloaded. Don't add a second
 * transferable next to `runtimeBuffer`: buffer ownership across a transfer is
 * hard to reason about (see the buffer-safety note on `constructWorker`).
 *
 * `assetVersionQuery` is the shared `?v=<n>` suffix
 * (`ENGINE_ASSET_VERSION_QUERY`, derived from `ENGINE_ASSET_CACHE_VERSION`)
 * — set on EVERY spawn in `constructWorker`, the same object literal that
 * already sets `assetCacheName`, covering both the normal spawn and the
 * wasm-pinned respawn with one assignment. The worker cannot `import` this
 * TS module, so the suffix arrives on the message instead of being
 * duplicated there as a literal. Absent means unversioned URLs inside the
 * worker (a degrade, never a crash).
 */
interface InitMessage {
  type: 'init';
  backend: OrtBackend;
  runtimeBuffer?: ArrayBuffer;
  assetCacheName?: string;
  assetVersionQuery?: string;
  /** Pins the worker's `ort.env.wasm.numThreads` to
   *  1 — sent on the ONE retry `handleMessage` issues after a threaded wasm
   *  init timeout (`THREADED_INIT_TIMEOUT_PATTERN`), never on a normal spawn. */
  forceSingleThread?: boolean;
}

/** One `analyze()` call awaiting dispatch or resolution. */
interface QueuedRequest {
  fen: string;
  eloInputs: readonly number[];
  priority: boolean;
  leaseId: number;
  source: MaiaErrorSource;
  resolve: (result: MaiaAnalyzeResult) => void;
  reject: (err: Error) => void;
}

interface ReadyWaiter {
  resolve: (backend: 'webgpu' | 'wasm') => void;
  reject: (err: Error) => void;
}

interface LeaseRecord {
  source: MaiaErrorSource;
  onFatal?: () => void;
}

// ─── Module-level singleton state ──────────────────────────────────────────

let worker: Worker | null = null;
let isReady = false;
let backend: 'webgpu' | 'wasm' | null = null;
/** The wasm thread count the worker reported on its last `ready` message — attached to failure-path Sentry context in `maiaWorkerErrors.ts` alongside `hardwareConcurrency`, `null` before the first `ready`. */
let lastReportedNumThreads: number | null = null;
/** How the current worker was spawned — attached to failure captures, `null` before the first spawn. */
let spawnPath: MaiaSpawnPath | null = null;
/** Source of whichever lease most recently triggered a spawn — used to tag Sentry captures that fire before any request is in flight (pre-ready init failures). */
let spawnSource: MaiaErrorSource | null = null;
/**
 * True when the CURRENT worker's init message was
 * sent with `forceSingleThread: true` — set in `constructWorker` (the single
 * funnel every spawn goes through) and read by `handleMessage`'s pre-ready
 * `error` branch to decide whether a threaded-init-timeout is still eligible
 * for the one-time single-thread retry, or whether this replacement ALSO
 * timed out (already single-threaded, so retrying again could never help —
 * treat it as a genuine failure instead of looping forever).
 */
let currentInitForceSingleThread = false;

let nextLeaseId = 1;
const leases = new Map<number, LeaseRecord>();

/** Cached `supportsWasmSimd()` result — `null` until the first `ensureSpawned()` probes it, so repeated calls do not re-validate. */
let simdSupported: boolean | null = null;

/**
 * Bug fix: true once a WebGPU session has failed in this
 * page session. `respawnPinnedToWasm()` only pins the ONE replacement it
 * spawns; if that replacement later died fatally, `worker` went back to
 * `null` and the next `ensureSpawned()` re-probed WebGPU in `'auto'` mode —
 * re-running the same doomed GPU init AND a fresh 45.7 MB model download,
 * once per cycle. WebGPU availability cannot change within a page session,
 * so once it has failed every later spawn is pinned to wasm.
 */
let webgpuFailed = false;

/**
 * True from the moment `spawn()` starts awaiting the
 * shared onnxruntime-web runtime fetch until the Worker has actually been
 * constructed. `ensureSpawned()` re-entry during this window is a no-op
 * rather than a second spawn — the same hazard `workerPool.ts`'s
 * `spawnInFlight` guards for `grade()`. While this is true, `worker`
 * stays `null`, so `dispatchNext()`'s existing `!worker` guard already lets a
 * request enqueue rather than dispatch — no separate "in-flight" branch is
 * needed on the queuing side, only on the re-spawn side.
 */
let spawnInFlight = false;

/**
 * Bumped by `resetModuleState()` (the last-lease-release
 * teardown) — a spawn continuation captures the generation BEFORE its
 * runtime-fetch await and compares against the current value once the fetch
 * resolves, so a `spawn()` that was already in flight when the last lease
 * released constructs nothing into an already-torn-down module state.
 * Mirrors `workerPool.ts`'s `spawnGeneration` for its own `terminate()`.
 */
let spawnGeneration = 0;

/** Requests not yet dispatched to the worker, ordered priority-first, FIFO within each priority tier. */
const queue: QueuedRequest[] = [];
/** The single request currently awaiting the worker's `result`/`error`, or null when idle. */
let inFlight: QueuedRequest | null = null;
/** Callers awaiting `whenReady()` before the worker has reported `ready`. */
const readyWaiters: ReadyWaiter[] = [];

// ─── Dispatch ───────────────────────────────────────────────────────────────

/**
 * Inserts a request into `queue`. Priority requests go after every
 * already-queued priority request but before every non-priority one — FIFO
 * within each tier, never preempting whatever is already `inFlight`. This is
 * what keeps the live chart's ladder inference from queuing behind the
 * FlawChess Engine's MCTS policy calls or the gem sweep's background sweep.
 */
function enqueue(req: QueuedRequest): void {
  if (req.priority) {
    const firstNonPriorityIdx = queue.findIndex((q) => !q.priority);
    if (firstNonPriorityIdx === -1) queue.push(req);
    else queue.splice(firstNonPriorityIdx, 0, req);
  } else {
    queue.push(req);
  }
  ensureSpawned(req.source);
  dispatchNext();
}

/**
 * While set, `dispatchNext()` sends nothing: see `holdMaiaDispatch`. The timer
 * resumes dispatch when the hold runs out.
 */
let dispatchHoldTimer: ReturnType<typeof setTimeout> | null = null;

/**
 * Keeps new inferences off the worker for `durationMs`; queued requests are
 * dispatched when the hold ends. The request already in flight finishes
 * normally. A second call restarts the hold.
 *
 * Bug fix (jerky piece slide on phones): on WebGPU the inference shares the GPU
 * with the compositor that draws the board's piece slide. On the analysis board
 * a navigation used to start the chart's inferences, the next ply's prefetch and
 * the FlawChess search's policy calls right inside the slide, which made it
 * stutter at its start and end on Android (Chrome and Brave, Galaxy Z Fold8)
 * while cached positions, which need no inference, slid smoothly. The page now
 * calls this when the board position changes. Holding at this one dispatch
 * point covers every consumer of the shared worker and needs no React render.
 */
export function holdMaiaDispatch(durationMs: number): void {
  if (dispatchHoldTimer !== null) clearTimeout(dispatchHoldTimer);
  dispatchHoldTimer = setTimeout(() => {
    dispatchHoldTimer = null;
    dispatchNext();
  }, durationMs);
}

/** Dispatches the head of `queue` to the worker, if idle, ready and not held. */
function dispatchNext(): void {
  if (dispatchHoldTimer !== null) return;
  if (inFlight !== null) return;
  if (!worker || !isReady) return;
  const next = queue.shift();
  if (!next) return;
  inFlight = next;
  // The sentinel names the last dispatch if the page gets killed.
  noteMaiaDispatch(next.fen, next.eloInputs.length);
  worker.postMessage({ type: 'analyze', fen: next.fen, eloInputs: next.eloInputs });
}

// ─── Worker lifecycle ───────────────────────────────────────────────────────

/**
 * Detaches the handlers on the current worker and terminates it. The one
 * place every teardown funnels through, so the page-kill sentinel
 * is disarmed on EVERY path a worker stops running — a fatal
 * error, a respawn, the last lease releasing, a test reset.
 */
function terminateWorker(): void {
  disarmMaiaPageKillSentinel();
  if (!worker) return;
  worker.onmessage = null;
  worker.onerror = null;
  worker.terminate();
}

/**
 * Lazily spawns the worker on the first `analyze()`/`whenReady()` call — never
 * eagerly at `acquireMaiaWorker`. Probes WASM-SIMD support BEFORE ever
 * constructing a `Worker` — this is the single choke point every Maia
 * consumer funnels through (bot play, the analysis chart, the gem sweep, and
 * the FlawChess Engine's policy queue all reach the worker via this
 * function), so a device that can never run the model never spends 45.7 MB of
 * mobile data finding out. The probe result is cached in `simdSupported` so
 * repeated `ensureSpawned()` calls do not re-validate.
 *
 * Also guards on `spawnInFlight` — `spawn()`
 * awaits the shared onnxruntime-web runtime fetch before constructing a
 * Worker, so `worker` stays `null` for the whole fetch window. Without this
 * guard, every `analyze()`/`whenReady()` call arriving during that window
 * would re-enter this function and start a SECOND spawn (and a second
 * runtime fetch) rather than joining the one already in flight.
 */
function ensureSpawned(source: MaiaErrorSource): void {
  if (worker) return;
  if (spawnInFlight) return;
  if (simdSupported === null) {
    simdSupported = supportsWasmSimd();
  }
  if (!simdSupported) {
    markEngineAssetsUnsupported('no-wasm-simd');
    // Reported by the store's own `unsupported` capture, not here — the
    // MaiaWorkerError marker keeps useFlawChessEngine from reporting the
    // same rejection a second time as "a provider failed to become ready".
    failAllLeasesAndDropWorker(new MaiaWorkerError('Maia worker: device lacks WASM SIMD', 'unsupported'));
    return;
  }
  spawn(source, webgpuFailed ? 'wasm' : 'auto');
}

/**
 * Async-at-the-seam spawn (the same pattern as
 * `workerPool.ts::ensureSpawned()`): resolves the onnxruntime-web
 * runtime binary (and the backend it implies) BEFORE constructing the
 * Worker, so the worker never probes the adapter itself and never issues its
 * own runtime fetch.
 *
 * `mode: 'auto'` (the normal spawn) joins `ensureOrtRuntime()`'s memoised
 * probe-then-fetch — the adapter decision is made here, once, and every
 * later `analyze()`/`whenReady()` call for the life of the page reuses it.
 * `mode: 'wasm'` (used exactly once, for the respawn after a
 * `webgpu-unavailable` message) calls `fetchWasmOnlyOrtRuntime()` directly:
 * the host already knows the replacement is pinned to wasm, so there is no
 * adapter left to probe and no reason to reuse `ensureOrtRuntime()`'s
 * (differently-backended) memoised promise.
 */
function spawn(source: MaiaErrorSource, mode: 'auto' | 'wasm', forceSingleThread = false): void {
  spawnSource = source;
  spawnInFlight = true;
  const myGeneration = spawnGeneration;

  // Register BOTH ids as in-flight in the SAME
  // synchronous call, before either await — 'ort-runtime' can never be
  // absent from the readiness check while 'maia-model' is still pending, or
  // vice versa. No-op (via `markEngineAssetPending`'s own guard) on a
  // respawn where the id is already registered from the initial spawn.
  markEngineAssetPending('maia-model');
  markEngineAssetPending('ort-runtime');

  // Deliberately TWO separate `.then()` call sites rather than composing an
  // extra `.then()` on top of `fetchWasmOnlyOrtRuntime()`'s return value to
  // unify the two shapes into one `runtimePromise` variable: the test
  // double's synchronous "thenable" pattern (mirrors the
  // `stockfishWorkerSource` mock) only stays synchronous across EXACTLY one
  // `.then()` call layered directly on the mocked function's own return
  // value — composing a second `.then()` before this point would silently
  // reintroduce a real microtask hop for the `mode: 'wasm'` respawn path
  // only, breaking every pre-existing test that asserts on `createdWorkers`
  // immediately after triggering a respawn.
  if (mode === 'wasm') {
    fetchWasmOnlyOrtRuntime().then((runtimeBuffer) => {
      // The last lease released mid-fetch (`resetModuleState()`
      // bumped `spawnGeneration`) — construct nothing into an already-torn-down
      // module state. Mirrors `workerPool.ts::ensureSpawned()`'s
      // `myGeneration !== spawnGeneration` guard for `terminate()`.
      if (myGeneration !== spawnGeneration) return;
      spawnInFlight = false;
      constructWorker(source, 'wasm', runtimeBuffer, 'webgpu-failed-wasm', forceSingleThread);
    });
    return;
  }

  if (isIosWebKit()) {
    // Measured on the reference iPhone 14 Pro (iOS 26.6.1, 2026-09-07):
    // iOS/iPadOS WebKit runs Maia on the CPU wasm backend — the
    // backend maiachess.com ships to the same phone. Every WebGPU shape died
    // seconds after `ready` (onnxruntime-web 1.27.0 and 1.23.0 alike, idle or
    // stepping; FLAWCHESS-AW records carry `ortVersion`), while the wasm
    // backend survived full /analysis sessions by hand with Stockfish and the
    // FlawChess Engine on, at one AND two wasm threads, so
    // `chooseWasmThreadCount()` applies unchanged. No WebGPU probe, no
    // asyncify download on iOS.
    spawnOnIosWebKit(source, myGeneration, forceSingleThread);
    return;
  }

  ensureOrtRuntime().then(({ backend: chosenBackend, buffer: runtimeBuffer }) => {
    if (myGeneration !== spawnGeneration) return;
    spawnInFlight = false;
    constructWorker(
      source,
      chosenBackend,
      runtimeBuffer,
      chosenBackend === 'webgpu' ? 'webgpu' : 'auto-wasm',
      forceSingleThread,
    );
  });
}

/**
 * The iOS/iPadOS spawn shape: CPU wasm backend, no
 * WebGPU probe, so the `webgpu-unavailable` respawn cannot fire on this path.
 * `forceSingleThread` is only ever true here on the post-timeout single-thread
 * retry.
 */
function spawnOnIosWebKit(source: MaiaErrorSource, myGeneration: number, forceSingleThread: boolean): void {
  fetchWasmOnlyOrtRuntime().then((runtimeBuffer) => {
    if (myGeneration !== spawnGeneration) return;
    spawnInFlight = false;
    constructWorker(source, 'wasm', runtimeBuffer, 'ios-wasm', forceSingleThread);
  });
}

/**
 * Constructs a fresh Worker and wires its handlers, once the backend
 * decision and the runtime buffer are both already resolved. `runtimeBuffer`
 * is TRANSFERRED, not copied — a zero-copy pointer handoff rather than a
 * structured clone of 14.0-25.7 MB.
 *
 * Buffer safety: transferring — and thereby detaching — `runtimeBuffer` here
 * is safe because every caller of `getEngineAsset()` (which both
 * `ensureOrtRuntime()` and `fetchWasmOnlyOrtRuntime()` now route through,
 * `ortRuntimeSource.ts`) receives an instance it exclusively owns: a fresh
 * cache read, or an independent copy for a single-flight joiner. No
 * ArrayBuffer is ever retained across calls in `ortRuntimeSource.ts`'s own
 * module scope, so there is no shared value any transfer could detach — a
 * structural guarantee from the cache layer rather than a copy discipline
 * this function has to reason about.
 *
 * No model bytes are transferred: every spawn reads the model from
 * CacheStorage inside `maia-worker.js` itself.
 */
function constructWorker(
  source: MaiaErrorSource,
  chosenBackend: OrtBackend,
  runtimeBuffer: ArrayBuffer | null,
  path: MaiaSpawnPath,
  forceSingleThread = false,
): void {
  let w: Worker;
  try {
    w = new Worker(MAIA_WORKER_PATH);
  } catch (err) {
    // Graceful-degradation floor: a construction failure must not leave every
    // affected promise hanging forever.
    Sentry.captureException(err instanceof Error ? err : new Error(String(err)), {
      tags: { source, backend: 'unknown', maia_failure: 'load' },
    });
    failAllLeasesAndDropWorker(new MaiaWorkerError(String(err), 'load'));
    return;
  }

  worker = w;
  isReady = false;
  backend = null;
  // Bug fix: reset on every respawn, or a pre-ready init failure in a
  // REPLACEMENT worker (e.g. after a webgpu-unavailable respawn) attaches the
  // DEAD worker's numThreads to the Sentry `engine_device` context,
  // contradicting the documented contract ("null before the first ready").
  // constructWorker is the single funnel every spawn (auto AND wasm-pinned
  // respawn) goes through, so resetting here covers every respawn path.
  lastReportedNumThreads = null;
  spawnPath = path;
  // Tracked per-worker so a THIS worker's own
  // pre-ready timeout can tell "first timeout, eligible for the single-
  // thread retry" apart from "already single-threaded, retrying again is
  // pointless" — see `currentInitForceSingleThread`'s own comment.
  currentInitForceSingleThread = forceSingleThread;

  w.onmessage = (e: MessageEvent<WorkerMessage>) => handleMessage(e.data);

  // A Worker whose script fails to load (404 / CSP / syntax error) does NOT
  // throw from `new Worker(...)` — it fires this asynchronous `error` event
  // instead, which the try/catch above can never catch. This is "worker
  // death": reject everything, fire every lease's onFatal, drop the worker so
  // the next analyze()/whenReady() re-spawns.
  w.onerror = (event: ErrorEvent): void => {
    Sentry.captureException(new Error('Maia worker: worker load failure'), {
      tags: { source: spawnSource ?? source, backend: backend ?? 'unknown', maia_failure: 'load' },
      contexts: { worker_error: workerErrorContext(event) },
    });
    failAllLeasesAndDropWorker(new MaiaWorkerError('Maia worker: worker load failure', 'load'));
  };

  // Sent on EVERY spawn — this single
  // assignment covers both the 'auto' spawn and the 'wasm' respawn branch,
  // since both funnel through this one function.
  const initMsg: InitMessage = {
    type: 'init',
    backend: chosenBackend,
    assetCacheName: ENGINE_ASSET_CACHE_NAME,
    assetVersionQuery: ENGINE_ASSET_VERSION_QUERY,
    forceSingleThread,
  };
  const transfer: Transferable[] = [];
  if (runtimeBuffer) {
    initMsg.runtimeBuffer = runtimeBuffer;
    transfer.push(runtimeBuffer);
  }
  w.postMessage(initMsg, transfer);
}

/**
 * Detaches handlers on the dead worker, terminates it, resets the module-level
 * worker state, and spawns a fresh replacement pinned to the wasm backend
 * (`mode: 'wasm'`, never re-probing WebGPU). Shared by the pre-ready
 * `webgpu-unavailable` path and the post-ready mid-inference WebGPU-death
 * fallback — both are "this worker's GPU session is unusable,
 * reclaim its heap and keep going on wasm" situations. `queue` is
 * deliberately left untouched: `spawn()` never touches it, and
 * `dispatchNext()` runs on the replacement's `ready`, servicing whatever was
 * already queued.
 */
function respawnPinnedToWasm(rawMessage: string, breadcrumbMessage: string): void {
  const source = spawnSource ?? 'maia-worker';
  // Announce the fallback in the console, as maia-worker.js's header promises
  // ("the fallback itself is announced with a single console.info line"). A
  // device whose WebGPU EP fails (Linux/RADV: "Program Cast requires f16 but
  // the device does not support it") would otherwise land on wasm with no
  // console trace of WHY. Same shape as the `ready` line below.
  console.info(`[maia-worker] ${breadcrumbMessage} — ${rawMessage}`);
  // WebGPU has now failed for this page session — never re-probe it.
  webgpuFailed = true;
  terminateWorker();
  worker = null;
  isReady = false;
  backend = null;
  // Bug fix: the replacement worker reads the model
  // again via `fetchModelBuffer` (both the pre-ready `webgpu-unavailable`
  // path and this post-ready mid-inference death re-run the full init
  // sequence) — if this respawn follows a completed
  // `markEngineAssetReady('maia-model')`, the store's entry is still
  // `{ done: true, loaded: total }` from the dead worker's earlier success.
  // Without resetting it, `useEngineAssets(['maia-model']).ready`/`.percent`
  // would keep reporting the asset 100% ready throughout the replacement's
  // own init — a real state/reality mismatch a caller gating new work on
  // `.ready` (rather than a provider's own `whenReady()`) could act on.
  //
  // Unconditional: every respawn reads the model through
  // `fetchModelBuffer`'s own cache-first path, which reports full progress
  // IMMEDIATELY on a cache hit — so resetting first and letting the cache-hit
  // report drive the bar back to 100% is correct on every path, cached or not.
  resetEngineAssetForRefetch('maia-model');
  // Also unconditional, for the same reason —
  // this respawn path only ever fires after a WebGPU attempt, i.e. the
  // runtime binary already fetched was the asyncify build — the wasm-only
  // replacement about to be requested (see `spawn(source, 'wasm')` below) is
  // ALWAYS different bytes, so the gate's bar must not keep reporting the
  // asyncify build's already-`done` state while the wasm-only one is
  // resolved fresh (cache hit or genuine fetch).
  resetEngineAssetForRefetch('ort-runtime');
  Sentry.addBreadcrumb({
    category: 'maia',
    level: 'info',
    message: breadcrumbMessage,
    data: { rawMessage },
  });
  spawn(source, 'wasm');
}

/**
 * Named seam (mirrors `respawnPinnedToWasm` above) that keeps `handleMessage`
 * small. Detaches the dying worker, resets module state, and spawns a REPLACEMENT
 * with `forceSingleThread: true` — reusing whichever mode `ensureSpawned`
 * would have chosen (still 'auto' unless WebGPU has separately failed), so
 * the SAME backend is retried and only `numThreads` changes. `queue` is left
 * untouched: this only ever fires pre-ready (nothing has been serviced yet),
 * so the replacement drains it on its own `ready` — same contract as
 * `respawnPinnedToWasm`. A breadcrumb (not a full Sentry capture) mirrors
 * that function's own webgpu-unavailable reporting shape: this path is
 * non-terminal, so a full capture only happens if the single-thread retry
 * ALSO fails (`handleMessage`'s terminal `captureMaiaWorkerError` call).
 */
function respawnPinnedToSingleThread(source: MaiaErrorSource, rawMessage: string): void {
  // Console trace for the same reason as respawnPinnedToWasm: a silent
  // respawn is indistinguishable from a slow first init during browser UAT.
  console.info(`[maia-worker] threaded wasm init timed out — respawning pinned to single-thread — ${rawMessage}`);
  Sentry.addBreadcrumb({
    category: 'maia',
    level: 'warning',
    message: 'Maia worker: threaded wasm init timed out — respawning pinned to single-thread',
    data: { rawMessage, numThreads: lastReportedNumThreads },
  });
  terminateWorker();
  worker = null;
  isReady = false;
  backend = null;
  lastReportedNumThreads = null;
  spawn(source, webgpuFailed ? 'wasm' : 'auto', true);
}

function handleMessage(msg: WorkerMessage): void {
  if (msg.type === 'progress') {
    // Forward directly to the module-level store singleton — the
    // host is already a module singleton and the store is another, so a
    // direct call is the smaller surface and is what makes progress survive
    // component unmount.
    reportEngineAssetProgress('maia-model', msg.loaded, msg.total);
    return;
  }

  if (msg.type === 'ready') {
    isReady = true;
    backend = msg.backend;
    lastReportedNumThreads = msg.numThreads;
    // The only observable surface for the chosen
    // wasm thread count — read during browser UAT via the console, since
    // whenReady()'s Promise<'webgpu' | 'wasm'> signature is deliberately not
    // widened to carry it (would ripple through every caller for no gain).
    console.info(`[maia-worker] ready — backend=${msg.backend} numThreads=${msg.numThreads} ort=${msg.ortVersion ?? '?'}`);
    // From here on a silent page kill leaves a record for the next load.
    armMaiaPageKillSentinel({ backend: msg.backend, numThreads: msg.numThreads, ortVersion: msg.ortVersion ?? null });
    markEngineAssetReady('maia-model');
    // 'ready' fires only after the worker's
    // `InferenceSession.create()` has already succeeded — on EVERY path,
    // including the degraded one where our own runtime fetch returned a null
    // buffer and the worker fell back to `wasmPaths` resolution. Marking
    // 'ort-runtime' done here (never anywhere else) is what keeps the
    // non-dismissible gate from locking a device out forever behind an asset
    // nothing on the degraded path would otherwise ever mark done.
    markEngineAssetReady('ort-runtime');
    const waiters = readyWaiters.splice(0, readyWaiters.length);
    for (const w of waiters) w.resolve(msg.backend);
    dispatchNext();
    return;
  }

  if (msg.type === 'result') {
    const req = inFlight;
    inFlight = null;
    noteMaiaResult();
    if (req) {
      // wdlByElo is read by useMaiaEngine (per-rung WDL on the Maia card);
      // the engine core does not use it.
      req.resolve({ fen: msg.fen, rawPolicyByElo: msg.rawPolicyByElo, wdlByElo: msg.wdlByElo, backend: msg.backend });
    }
    dispatchNext();
    return;
  }

  if (msg.type === 'webgpu-unavailable') {
    // Terminal for THIS worker instance: the
    // WebGPU session/warmup failed and the worker deliberately did NOT
    // double-load a second ORT runtime into its own heap. Detach handlers,
    // terminate, and respawn pinned to wasm — a fresh Worker is the only
    // reliable way to reclaim the ~226 MB heap #1 left alive. `queue` is left
    // intact (this arrives strictly pre-ready, so `inFlight` is always null
    // here — dispatchNext() never sends analyze before `ready`): the fresh
    // worker services every already-queued request, unlike `worker death`
    // below where nothing will ever run again.
    //
    // No model bytes ride along on this message: the replacement worker
    // reads the model from CacheStorage (zero network on a cache hit).
    respawnPinnedToWasm(msg.message, 'Maia worker WebGPU session failed — respawning worker pinned to wasm');
    return;
  }

  // msg.type === 'error' — the only remaining variant. Extracted into its
  // own function to keep `handleMessage` small: this branch (timeout-retry +
  // classification + three settlement shapes) is the bulk of it.
  handleErrorMessage(msg.message);
}

/**
 * Handles `{ type: 'error' }`. Routed through `captureMaiaWorkerError`
 * for bounded classification + stable Sentry grouping. `inFlight`'s own
 * source is used when available (a post-ready error always has one
 * dispatched); otherwise this is a pre-ready init failure and the spawning
 * lease's source is the best available tag.
 */
function handleErrorMessage(rawMessage: string): void {
  const errSource = inFlight?.source ?? spawnSource ?? 'maia-worker';

  // A threaded-init timeout is pre-ready by
  // construction (it fires from inside `InferenceSession.create()`, before
  // `ready` can ever post) and recoverable — retry ONCE pinned to a single
  // thread rather than failing every lease outright over what is really a
  // blocked pthread worker (missing COEP on the threaded runtime's response),
  // not a genuinely broken device. `currentInitForceSingleThread` guards
  // against retrying a worker that was ALREADY single-threaded — that
  // failure is real, not a blocked-pthread artifact, so this can never loop.
  if (!isReady && !currentInitForceSingleThread && THREADED_INIT_TIMEOUT_PATTERN.test(rawMessage)) {
    respawnPinnedToSingleThread(spawnSource ?? errSource, rawMessage);
    return;
  }

  // Dedupe (FLAWCHESS-9V/A3/A5): the returned MaiaWorkerError is what every
  // downstream waiter is rejected with, so `useFlawChessEngine` and
  // `EngineReadyGate` can tell this already-reported failure apart from one
  // nobody has captured yet.
  const reported = captureMaiaWorkerError(rawMessage, {
    source: errSource,
    backend,
    // The thread count in effect when this failure fired —
    // null before the first `ready` (pre-ready init failures never had one).
    numThreads: lastReportedNumThreads,
    spawnPath,
  });

  if (!isReady) {
    // Pre-ready init failure (e.g. onnx session/model-load): nothing will
    // ever service this worker — settle everything as worker death.
    failAllLeasesAndDropWorker(reported);
    return;
  }

  // FLAWCHESS-9D: a mid-inference WebGPU session death (observed on the
  // Android 10 / Chrome Mobile population). The vendored ORT WebGPU bundle
  // throws when it looks up a GPU buffer handle it had already released —
  // that's third-party code we don't patch, so the fix lives at the host
  // level instead of in maia-worker.js. Gated on the active backend only,
  // with no message-pattern match: the branch is self-limiting because the
  // replacement worker is pinned to wasm and reports `backend: 'wasm'`, so
  // it can fire at most once per worker lifetime — a respawn loop is
  // structurally impossible. A false positive here only costs a slower wasm
  // session for the rest of the tab, while a too-narrow pattern list would
  // both leave the bug in place and duplicate classification logic that
  // already lives in maiaWorkerErrors.ts.
  if (backend === 'webgpu') {
    const req = inFlight;
    inFlight = null;
    if (req) req.reject(reported);
    // No ready worker exists at this moment — dispatchNext() runs once the
    // wasm-pinned replacement reports `ready` (same contract as the
    // pre-ready webgpu-unavailable path above).
    respawnPinnedToWasm(rawMessage, 'Maia worker WebGPU session died mid-inference — respawning worker pinned to wasm');
    return;
  }

  // Post-ready error: the worker is still alive, so keep serving the rest of
  // the queue — reject only the in-flight request (matches today's
  // per-consumer behavior).
  const req = inFlight;
  inFlight = null;
  if (req) req.reject(reported);
  dispatchNext();
}

/**
 * "Worker death": rejects every queued AND in-flight promise, rejects every
 * pending `whenReady()` waiter, fires every currently-registered lease's
 * `onFatal`, and drops the worker (WITHOUT clearing `leases` — leases persist
 * until explicitly `release()`d) so the next `analyze()`/`whenReady()` call
 * re-spawns a fresh worker instead of queuing forever behind a dead one.
 * Shared by the pre-ready message-error path and the async `worker.onerror`
 * script-load-failure path — both are the same "nothing will ever service
 * this queue" situation (maiaQueue's self-heal contract, preserved here at
 * the host level).
 *
 * Every caller passes a `MaiaWorkerError` — the failure is already on its way
 * to Sentry (captured here, or by the gate for `'unsupported'`), so downstream
 * waiters rejected with it can skip re-reporting.
 */
function failAllLeasesAndDropWorker(err: MaiaWorkerError): void {
  const stranded = queue.splice(0, queue.length);
  for (const req of stranded) req.reject(err);
  if (inFlight) {
    inFlight.reject(err);
    inFlight = null;
  }
  const waiters = readyWaiters.splice(0, readyWaiters.length);
  for (const w of waiters) w.reject(err);
  for (const lease of leases.values()) lease.onFatal?.();

  // A terminal model-fetch/init failure marks the asset
  // store 'failed' so EngineReadyGate can offer Retry — but NEVER downgrade
  // an already-`'unsupported'` status to the generic `'failed'` one. The
  // SIMD probe already ran (in `ensureSpawned`, above this call site)
  // and determined this device can never run Maia regardless of how many
  // times it retries; offering Retry there would be a lie.
  if (getEngineAssetsSnapshot().status !== 'unsupported') {
    // Bug fix: classify here too, not only for the Sentry tag in
    // captureMaiaWorkerError. Otherwise a session-init memory exhaustion (real
    // prod string, FLAWCHESS-92: onnxruntime "Out of memory" while creating
    // the inference session) reaches the user as generic download-failure
    // copy instead of being told to free device memory.
    // `'unsupported'` cannot reach here (guarded above); the fallback only
    // keeps the type honest.
    markEngineAssetFailed(
      'maia-model',
      err.kind === 'unsupported' ? classifyMaiaWorkerError(err.message) : err.kind,
    );
  }

  terminateWorker();
  worker = null;
  isReady = false;
  backend = null;
}

// ─── Refcounting ────────────────────────────────────────────────────────────

function releaseLease(leaseId: number): void {
  if (!leases.has(leaseId)) return;
  leases.delete(leaseId);

  const err = new Error('Maia worker lease released');
  for (let i = queue.length - 1; i >= 0; i--) {
    if (queue[i]?.leaseId === leaseId) {
      const [removed] = queue.splice(i, 1);
      removed?.reject(err);
    }
  }
  // Reject this lease's in-flight request EARLY if it owns the one running —
  // the worker itself is still computing it (ORT can't be interrupted
  // mid-inference), so `inFlight` is deliberately left in place: the eventual
  // `result`/`error` message resolves/rejects an already-settled promise
  // (a harmless no-op) and `dispatchNext()` proceeds exactly as normal.
  if (inFlight?.leaseId === leaseId) {
    inFlight.reject(err);
  }

  if (leases.size === 0) {
    // Last lease gone — terminate outright and reset every module var so
    // navigating away from /analysis really does free the ~226 MB heap.
    if (worker) worker.postMessage({ type: 'terminate' });
    terminateWorker();
    resetModuleState();
  }
}

function resetModuleState(): void {
  worker = null;
  isReady = false;
  backend = null;
  spawnSource = null;
  // Invalidates any spawn continuation already awaiting the
  // runtime fetch when the last lease released — its generation check will
  // no longer match, so it constructs nothing into this torn-down state.
  spawnGeneration += 1;
  spawnInFlight = false;
  if (dispatchHoldTimer !== null) {
    clearTimeout(dispatchHoldTimer);
    dispatchHoldTimer = null;
  }
  const remainingQueue = queue.splice(0, queue.length);
  for (const req of remainingQueue) req.reject(new Error('Maia worker terminated'));
  if (inFlight) {
    inFlight.reject(new Error('Maia worker terminated'));
    inFlight = null;
  }
  const waiters = readyWaiters.splice(0, readyWaiters.length);
  for (const w of waiters) w.reject(new Error('Maia worker terminated'));
}

// ─── Public surface ─────────────────────────────────────────────────────────

export function acquireMaiaWorker(opts: AcquireMaiaWorkerOptions): MaiaWorkerLease {
  const leaseId = nextLeaseId++;
  leases.set(leaseId, { source: opts.source, onFatal: opts.onFatal });

  return {
    analyze(fen: string, eloInputs: readonly number[]): Promise<MaiaAnalyzeResult> {
      return new Promise<MaiaAnalyzeResult>((resolve, reject) => {
        enqueue({ fen, eloInputs, priority: opts.priority, leaseId, source: opts.source, resolve, reject });
      });
    },
    whenReady(): Promise<'webgpu' | 'wasm'> {
      if (isReady && backend) return Promise.resolve(backend);
      return new Promise<'webgpu' | 'wasm'>((resolve, reject) => {
        readyWaiters.push({ resolve, reject });
        ensureSpawned(opts.source);
      });
    },
    getBackend(): 'webgpu' | 'wasm' | null {
      return backend;
    },
    release(): void {
      releaseLease(leaseId);
    },
  };
}

/** Test-only: drops the singleton so each vitest case starts clean. */
export function resetMaiaWorkerHostForTests(): void {
  try {
    terminateWorker();
  } catch {
    // best-effort — a mock Worker in tests may not implement terminate()
  }
  worker = null;
  isReady = false;
  backend = null;
  spawnSource = null;
  queue.length = 0;
  inFlight = null;
  readyWaiters.length = 0;
  leases.clear();
  nextLeaseId = 1;
  // The module-level SIMD-probe cache must also be cleared, or a test
  // that stubs WebAssembly.validate to false in one case would leak that
  // cached result into every subsequent case in the same file.
  simdSupported = null;
  // The WebGPU pin is page-session state — a test that forces a
  // WebGPU failure in one case must not leak the pin into the next.
  webgpuFailed = false;
  // The in-flight/generation pair must also reset, or a test
  // that leaves a spawn mid-fetch would leak state into the next case.
  spawnInFlight = false;
  spawnGeneration = 0;
  // A test that drives a threaded-init-timeout
  // retry in one case must not leak the pin into the next.
  currentInitForceSingleThread = false;
  lastReportedNumThreads = null;
  spawnPath = null;
}
