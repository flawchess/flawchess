// @vitest-environment jsdom
/**
 * Analysis page tests.
 *
 * Verifies the Analysis page observable behaviors:
 * - Shell renders with required testids
 * - ?line= param seeds a free-play opening main line
 * - Malformed ?line= degrades to standard start without throwing
 * - "Loading engine..." chrome shows while isReady=false, board stays interactive
 * - Engine ready hides the loading chrome
 * - FlawChess Engine eval-bar precedence — see the dedicated
 *   describe block below.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { EVAL_CHART_SLIDER_HEIGHT_CLASS } from '@/components/library/EvalChart';
import { PIECE_SLIDE_QUIET_MS } from '@/hooks/analysis/useSlideSettledValue';
import { Profiler } from 'react';
import { flushSync } from 'react-dom';
import { MemoryRouter, useNavigate } from 'react-router';
import {
  BEST_MOVE_ARROW,
  MAIA_ACCENT,
  GREAT_ACCENT,
  ARROW_OPACITY,
  STOCKFISH_SECONDARY_ALPHA_MIN,
  STOCKFISH_SECONDARY_LINE,
} from '@/lib/theme';
import { stockfishSecondaryArrowColor } from '@/lib/engineArrowGrades';
import {
  BOARD_ARROW_STORAGE_KEYS,
  ENGINE_TOGGLE_STORAGE_KEYS,
  SETTINGS_STORAGE_KEYS,
  setEngineToggle,
} from '@/lib/engineSettings';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { TooltipProvider } from '@/components/ui/tooltip';
import { sparringApi } from '@/api/client';
import type { SparringReviewResponse } from '@/types/sparring';
import { toListPlies } from '@/lib/gamePlies';
import type { GameFlawCard, EvalPoint, TacticLinesResponse } from '@/types/library';
import { sniffPastedInput } from '@/lib/pastedGame';
import { savePastedGameHandoff } from '@/lib/pastedGameHandoff';
import {
  MAIA_MODEL_BYTES_FALLBACK,
  markEngineAssetFailed,
  markEngineAssetReady,
  markEngineAssetsUnsupported,
  reportEngineAssetProgress,
  resetEngineAssetForRefetch,
  resetEngineAssetsForTests,
} from '@/lib/engine/engineAssetProgress';

// ── Mock useStockfishEngine: jsdom has no real Worker for the classic engine file.
// Drive isReady/pvLines states deterministically via the mutable engineState object.
const engineState: {
  evalCp: number | null;
  evalMate: number | null;
  pvLines: unknown[];
  depth: number;
  isAnalyzing: boolean;
  isReady: boolean;
  /** The FEN `pvLines` currently belongs to. Defaults
   *  to `null` so pre-existing tests that never set it exercise the "no
   *  position asserted stale" default; the race-condition regression test
   *  below is the one place that drives this deliberately out of sync with
   *  `position` to reproduce the same-flush staleness window. */
  currentFen: string | null;
} = {
  evalCp: null,
  evalMate: null,
  pvLines: [],
  depth: 0,
  isAnalyzing: false,
  isReady: false,
  currentFen: null,
};

// Every `multiPv` the page passed to the free-run engine,
// in call order — the page-level proof that the settings drive search breadth.
const stockfishMultiPvCalls: number[] = [];

vi.mock('@/hooks/useStockfishEngine', () => ({
  // `currentFen` defaults to `null` in engineState so
  // it must normally mirror whichever `fen` the hook was called with
  // (matches the real hook: currentFen is committed in the SAME effect run
  // as the fen it was reset for, so it is NEVER stale relative to the fen
  // the hook itself was just invoked with). The stale-race regression test
  // below is the one place that overrides `engineState.currentFen` to an
  // EXPLICIT (non-null) FEN string to simulate the hook's own reset not
  // having landed yet for the new `fen` argument.
  useStockfishEngine: (options: { fen: string | null; multiPv: number }) => {
    stockfishMultiPvCalls.push(options.multiPv);
    return {
      ...engineState,
      currentFen: engineState.currentFen ?? options.fen,
    };
  },
}));

// Mock isLowPowerDevice: useGemSweep.ts's device
// gate reads navigator.hardwareConcurrency, which jsdom leaves at 0/undefined
// — isLowPowerDevice() would read this test environment as "low power" and
// permanently disable the sweep's dedicated instances (enabled: false always)
// unless pinned deterministically, mirroring useGemSweep.test.ts.
vi.mock('@/lib/engine/workerPool', () => ({
  isLowPowerDevice: () => false,
}));

// Mock useStockfishGradingEngine: jsdom has no real Worker for
// this SECOND classic engine file either. Deterministic gradeMap stub via the
// mutable gradingState — the grading hook's own behavior is covered by
// useStockfishGradingEngine.test.ts. Every
// call's options are captured into gradingCalls so tests can assert the
// shared run's (fen, enabled, candidateSans) across toggle combinations.
interface GradingMoveGrade {
  evalCp: number | null;
  evalMate: number | null;
  depth: number;
  /** Retained grading PV — optional, mirrors MoveGrade. */
  pv?: string[];
}
const gradingState: { gradeMap: Map<string, GradingMoveGrade>; isGrading: boolean } = {
  gradeMap: new Map(),
  isGrading: false,
};
const gradingCalls: { fen: string | null; candidateSans: string[]; enabled: boolean }[] = [];

// Analysis renders THREE useStockfishGradingEngine instances per commit, in
// hook order: the shared PRIMARY run (FC∪Maia candidate union for the current
// position) first, then useGemSweep's OWN
// dedicated instance — called unconditionally every render, always idle
// (fen: null) unless the sweep has dispatched a candidate — then the
// on-demand gem parent-grade run LAST (useGemSweep is wired in Analysis.tsx
// BEFORE the live gemGrading call, since needParentGemGrade — which
// gemGrading depends on — must exist before it can be passed to the sweep as
// liveBusy). The gating tests below assert the primary run, so they read the
// third-to-last call (skipping BOTH trailing engine calls).
function lastPrimaryGradingCall(): { fen: string | null; candidateSans: string[]; enabled: boolean } | undefined {
  return gradingCalls[gradingCalls.length - 3];
}
/** The sweep's OWN dedicated grading instance's most recent call — the
 *  isolation proof's whole reason for existing (the SECOND of the three
 *  calls per commit per the ordering note above). */
function lastSweepGradingCall(): { fen: string | null; candidateSans: string[]; enabled: boolean } | undefined {
  return gradingCalls[gradingCalls.length - 2];
}
/** The live per-node gem-grading instance's most recent call (Analysis.tsx's
 *  OWN `gemGrading`, NOT the sweep's dedicated instance — the LAST of the
 *  three calls per commit per the ordering note above). */
function lastLiveGemGradingCall(): { fen: string | null; candidateSans: string[]; enabled: boolean } | undefined {
  return gradingCalls[gradingCalls.length - 1];
}

vi.mock('@/hooks/useStockfishGradingEngine', () => ({
  useStockfishGradingEngine: (options: {
    fen: string | null;
    candidateSans: string[];
    enabled: boolean;
  }) => {
    gradingCalls.push(options);
    return {
      gradeMap: gradingState.gradeMap,
      // The real hook reports which FEN the map belongs to; the mock's
      // mutable gradeMap is by convention always "for" the position under test,
      // so it belongs to whatever fen Analysis passed in (null when empty).
      gradeMapFen: gradingState.gradeMap.size > 0 ? options.fen : null,
      isGrading: gradingState.isGrading,
      isReady: false,
    };
  },
}));

// Mock useMaiaEngine: jsdom has no real Worker for the classic Maia worker file
// either. Deterministic curve stub via the mutable maiaState —
// the Maia surfaces' own behavior is covered by useMaiaEngine.test.ts /
// MovesByRatingChart.test.tsx. expectedScoreAtSelectedElo drives the Maia bar fill.
// `perElo` defaults to [] (no move-quality-bar/position-verdict rendering);
// The mirror-image label test overrides it with a single rung so
// MaiaMoveQualityBar's totalMass > 0 gate lets computePositionVerdict run.
const maiaState: {
  expectedScoreAtSelectedElo: number | null;
  perElo: { elo: number; moveProbabilities: Record<string, number> }[];
  /** null (the default) mirrors `perElo.length > 0` — the ordinary complete-
   *  ladder case almost every test in this file exercises. A test may
   *  override with an explicit false to simulate a coarse-only (partial)
   *  result (see the dedicated invariant test below). */
  isLadderComplete: boolean | null;
} = {
  expectedScoreAtSelectedElo: null,
  perElo: [],
  isLadderComplete: null,
};

// Analysis renders TWO useMaiaEngine instances per
// commit, in hook order: the live `maia` call first, then useGemSweep's OWN
// dedicated instance second — called unconditionally every render, always
// idle (fen: null) unless the sweep has dispatched a candidate. maiaCalls
// records every call's full options, the mechanism the isolation
// proof needs ("which instance got which fen").
const maiaCalls: { fen: string | null; enabled: boolean; selectedElo: number }[] = [];
function lastLiveMaiaCall(): { fen: string | null; enabled: boolean; selectedElo: number } | undefined {
  return maiaCalls[maiaCalls.length - 2];
}
function lastSweepMaiaCall(): { fen: string | null; enabled: boolean; selectedElo: number } | undefined {
  return maiaCalls[maiaCalls.length - 1];
}

vi.mock('@/hooks/useMaiaEngine', () => ({
  useMaiaEngine: (options: { fen: string | null; enabled: boolean; selectedElo: number }) => {
    maiaCalls.push(options);
    return {
      perElo: maiaState.perElo,
      // By mock convention, a non-empty `perElo` always
      // represents a COMPLETE ladder (this suite has no coarse/partial
      // fixtures — that split is covered by useMaiaEngine.test.ts /
      // MaiaMoveQualityBar.test.tsx / useGemSweep.test.ts's own dedicated
      // invariant tests), mirroring the existing `resultFen` convention below.
      isLadderComplete: maiaState.isLadderComplete ?? maiaState.perElo.length > 0,
      expectedScoreAtSelectedElo: maiaState.expectedScoreAtSelectedElo,
      wdl: null,
      isReady: false,
      isAnalyzing: false,
      // The real hook reports which FEN the curve belongs to; the mock's
      // mutable perElo is by convention always "for" the position under test.
      resultFen: maiaState.perElo.length > 0 ? options.fen : null,
    };
  },
}));

// Mock useFlawChessEngine: jsdom has no real Worker for the pool this
// hook creates either. Deterministic stub via the mutable flawChessState — the
// hook's own throttle/abort behavior is covered by useFlawChessEngine.test.ts.
// isReady defaults to true so the FlawChess card's pre-ready skeleton doesn't mask
// the shell/eval-bar assertions below; individual tests override rankedLines to
// drive the eval-bar precedence.
const flawChessState: {
  rankedLines: {
    rootMove: string;
    practicalScore: number;
    objectiveEvalCp: number | null;
    objectiveEvalMate: number | null;
    modalPath: string[];
    modalStats: { objectiveEvalCp: number | null; objectiveEvalMate: number | null; maiaProb: number | null }[];
    visits: number;
  }[];
  isSearching: boolean;
  isReady: boolean;
  /** The running expansion count the card header renders. */
  nodesEvaluated: number;
  /** The FEN `rankedLines` currently belongs to.
   *  `null` (the default) mirrors whichever `fen` the mocked hook was called
   *  with — see `useStockfishEngine`'s identical mock override above for the
   *  full rationale. */
  currentFen: string | null;
} = {
  rankedLines: [],
  isSearching: false,
  isReady: true,
  nodesEvaluated: 0,
  currentFen: null,
};

// Every call's `extraRootMoves` option is
// captured into flawChessCalls so tests can assert the derived
// extraRootMoves value/identity across re-renders — mirrors the
// gradingCalls/lastPrimaryGradingCall idiom above.
const flawChessCalls: { extraRootMoves: string[] | undefined; enabled: boolean }[] = [];
function lastFlawChessCall(): { extraRootMoves: string[] | undefined; enabled: boolean } | undefined {
  return flawChessCalls[flawChessCalls.length - 1];
}

vi.mock('@/hooks/useFlawChessEngine', () => ({
  useFlawChessEngine: (options: { fen: string | null; enabled: boolean; extraRootMoves?: string[] }) => {
    flawChessCalls.push({ extraRootMoves: options.extraRootMoves, enabled: options.enabled });
    return {
      rankedLines: flawChessState.rankedLines,
      nodesEvaluated: flawChessState.nodesEvaluated,
      budgetExhausted: false,
      isSearching: flawChessState.isSearching,
      isReady: flawChessState.isReady,
      // Mirrors whichever `fen` the hook was called
      // with unless a test explicitly overrides `flawChessState.currentFen`
      // to simulate a stale/lagging reset.
      currentFen: flawChessState.currentFen ?? options.fen,
    };
  },
}));

/** Minimal RankedLine-shaped fixture matching flawChessState's element type
 *  — mirrors FlawChessAgreementVerdict.test.tsx's own `fcLine`. */
function fcLine(rootMove: string): {
  rootMove: string;
  practicalScore: number;
  objectiveEvalCp: number | null;
  objectiveEvalMate: number | null;
  modalPath: string[];
  modalStats: { objectiveEvalCp: number | null; objectiveEvalMate: number | null; maiaProb: number | null }[];
  visits: number;
} {
  return {
    rootMove,
    practicalScore: 0.5,
    objectiveEvalCp: null,
    objectiveEvalMate: null,
    modalPath: [rootMove],
    modalStats: [{ objectiveEvalCp: null, objectiveEvalMate: null, maiaProb: null }],
    visits: 1,
  };
}

// Mock useUserProfile: no real network in this shell-level test. The threat-arrows test sets the flags.
const profileState: { data: { beta_enabled: boolean; is_superuser: boolean } | undefined } = { data: undefined };
vi.mock('@/hooks/useUserProfile', () => ({
  useUserProfile: () => ({ data: profileState.data, isError: false }),
}));

// Every `enabled` the page passed to the threat-arrows query, in call order.
const threatArrowsEnabledCalls: boolean[] = [];
vi.mock('@/hooks/analysis/usePositionThreats', () => {
  const none = { threats: [], smaller: [] };
  return {
    usePositionThreats: (_fen: string, enabled: boolean) => {
      threatArrowsEnabledCalls.push(enabled);
      return none;
    },
  };
});

// The real fast forward, with every node the page passed to it, in call order.
const fastForwardNodeCalls: (number | null)[] = [];
vi.mock('@/hooks/useFastForward', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/hooks/useFastForward')>();
  return {
    ...original,
    useFastForward: (options: Parameters<typeof original.useFastForward>[0]) => {
      fastForwardNodeCalls.push(options.currentNodeId);
      return original.useFastForward(options);
    },
  };
});

// Mock useTacticLines and useLibraryGame: free-play shell tests have no tactic/game
// params, so both default to empty stubs — no real network needed. The
// tags-relocation test opts into game mode by setting libraryGameState.data before
// rendering with a `?game_id=` param.
const libraryGameState: { data: GameFlawCard | undefined } = { data: undefined };
// Per-gameId fixtures, so a test can drive a SAME-PAGE game
// switch (?game_id=1 -> ?game_id=2) the way "Analyze full game" does. Empty by
// default — when a gameId has no entry the hook falls back to
// libraryGameState.data, which is exactly the previous single-fixture behavior.
const libraryGameById = new Map<number, GameFlawCard>();
// Per-ply tactic-lines fixtures read at call time, so the Explain bar tests can register
// the stored lines for a flaw ply. Empty by default (every other test sees no data).
const tacticLinesByPly = new Map<number, TacticLinesResponse>();
/** Every ply the page asked lines for. */
const tacticLinePlies: number[] = [];
vi.mock('@/hooks/useLibrary', () => ({
  useTacticLines: (_gameId: number | null, ply: number | null, enabled: boolean) => {
    if (enabled && ply != null) tacticLinePlies.push(ply);
    return {
      data: enabled && ply != null ? tacticLinesByPly.get(ply) : undefined,
      isFetching: false,
      isError: false,
    };
  },
  useLibraryGame: (gameId: number | null) => ({
    data: (gameId != null ? libraryGameById.get(gameId) : undefined) ?? libraryGameState.data,
    isError: false,
  }),
}));

// Mock useFlawFilterStore: Analysis.tsx calls this unconditionally for tactic
// visibility, and (the tags-relocation test) SeverityBadge — rendered inside
// AnalysisTagsPanel, now exercised for the first time in this file — also calls
// the hook directly and reads `flawFilter.severity` without a null guard. A
// realistic DEFAULT_FLAW_FILTER-shaped object (not null) is required for any
// game-mode render, not just the tags-relocation test.
vi.mock('@/hooks/useFlawFilterStore', () => ({
  useFlawFilterStore: () => [
    { severity: [], tags: [], tacticFamilies: [], tacticOrientation: 'either', tacticDepthMin: 0, tacticDepthMax: 11 },
    vi.fn(),
  ],
}));

// NOTE: useAnalysisBoard is NOT mocked — it is pure in-memory and must run for real
// so ?line= seeding is genuinely exercised.

// useAnalysisBoard emits real move sounds, which would
// otherwise construct real HTMLAudioElements and call play()/pause() — jsdom
// doesn't implement either, so every test in this suite would log "Not
// implemented" virtual-console noise. Mocked the same way the Train suites
// already do (see TrainSolveScreen.test.tsx).
vi.mock('@/lib/sounds', () => ({
  playSound: vi.fn(),
  unlockAudio: vi.fn(),
  useMuted: () => false,
  setMuted: vi.fn(),
}));

// jsdom shims required by react-chessboard and responsive components.
//
// `(pointer: coarse)` answers TRUE here on purpose. It is the
// query ChessBoard's `showAnimations` reads, and jsdom performs no layout — so
// letting the board animate makes react-chessboard's animation effect throw
// "Square width not found" (dist/index.esm.js:5317) on every position change.
// This preserves the pre-existing test behaviour exactly: the old gate was
// `!('ontouchstart' in window)`, and jsdom DOES define `ontouchstart`, so
// animations were already off in this environment. `(min-width: 1024px)` answers TRUE
// as well, so the default render is the desktop frame's two-column layout (board controls
// under the board, move-list header); every other query keeps `matches: false`.
const DESKTOP_FRAME_QUERY = /min-width:\s*1024px/;
Object.defineProperty(window, 'matchMedia', {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: /pointer:\s*coarse/.test(query) || DESKTOP_FRAME_QUERY.test(query),
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as unknown as { ResizeObserver: typeof ResizeObserverStub }).ResizeObserver =
  ResizeObserverStub;

if (!('scrollTo' in window) || typeof window.scrollTo !== 'function') {
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
}

// jsdom has no scrollIntoView implementation. Only reached in game mode (the
// tags-relocation test below renders game_id=1 for the first time in this file), where
// HorizontalMoveList's active-move effect calls it unconditionally.
if (typeof Element.prototype.scrollIntoView !== 'function') {
  Element.prototype.scrollIntoView = vi.fn();
}

afterEach(() => {
  cleanup();
  // Reset engine state to defaults after each test.
  engineState.evalCp = null;
  engineState.evalMate = null;
  engineState.pvLines = [];
  engineState.depth = 0;
  engineState.isAnalyzing = false;
  engineState.isReady = false;
  engineState.currentFen = null;
  maiaState.expectedScoreAtSelectedElo = null;
  maiaState.perElo = [];
  maiaState.isLadderComplete = null;
  flawChessState.rankedLines = [];
  flawChessState.isSearching = false;
  flawChessState.isReady = true;
  flawChessState.nodesEvaluated = 0;
  flawChessState.currentFen = null;
  gradingState.gradeMap = new Map();
  gradingState.isGrading = false;
  gradingCalls.length = 0;
  maiaCalls.length = 0;
  flawChessCalls.length = 0;
  stockfishMultiPvCalls.length = 0;
  threatArrowsEnabledCalls.length = 0;
  fastForwardNodeCalls.length = 0;
  profileState.data = undefined;
  for (const key of Object.values(BOARD_ARROW_STORAGE_KEYS)) localStorage.removeItem(key);
  for (const key of Object.values(SETTINGS_STORAGE_KEYS)) localStorage.removeItem(key);
  // Engine switches persist: many tests click one off and the
  // next test must start with all engines on.
  for (const key of Object.values(ENGINE_TOGGLE_STORAGE_KEYS)) localStorage.removeItem(key);
  libraryGameState.data = undefined;
  libraryGameById.clear();
  tacticLinesByPly.clear();
  resetEngineAssetsForTests();
  // Warm cache is the DEFAULT for every test in this file — the
  // returning-user state — so no test suddenly renders a modal over the page it
  // asserts against. This writes the localStorage seen flags through the
  // real production path (markEngineAssetReady), the same one the gate reads
  // via engineGateRequired(). The dedicated gate describe below opts out
  // explicitly, clearing localStorage in its own beforeEach. All three required
  // assets ('ort-runtime' included) must be primed or engineGateRequired()
  // stays true for every test in this file.
  markEngineAssetReady('maia-model');
  markEngineAssetReady('stockfish-wasm');
  markEngineAssetReady('ort-runtime');
});

// Late import after vi.mock calls — Analysis.tsx is a default export (required by React.lazy).
import AnalysisPage from '../Analysis';
import { EXPLAIN_FORK_PREVIEW_MS } from '@/hooks/analysis/useExplainLineEntry';

// ── Render helper ──────────────────────────────────────────────────────────────
function renderAnalysis(initialPath = '/analysis') {
  // QueryClientProvider is required by useTacticLines (TanStack Query).
  // Tactic-mode tests that need real query behavior will supply their own client
  // via a dedicated test file (Analysis.tactic.test.tsx).
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialPath]}>
        <TooltipProvider>
          <AnalysisPage />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/**
 * Opens a tab of the analysis panel. The Maia and FlawChess cards live on their own tabs in
 * both layouts since Phase 267, and Radix only mounts the active tab's content.
 */
function openAnalysisTab(tab: 'moves' | 'eval' | 'human' | 'flawchess' | 'stats'): void {
  fireEvent.mouseDown(screen.getByTestId(`analysis-tab-${tab}`), { button: 0, ctrlKey: false });
}

/**
 * Flips a Maia or FlawChess engine switch. The switches live in Settings since the Phase 267
 * UAT dropped the card headers, so the tests drive the store the Settings switch writes; the
 * page re-renders through its `useEngineToggles` subscription.
 */
function toggleEngine(engine: 'maia' | 'flawChess'): void {
  const isOn = localStorage.getItem(ENGINE_TOGGLE_STORAGE_KEYS[engine]) !== '0';
  act(() => setEngineToggle(engine, !isOn));
}

// ── Tests ──────────────────────────────────────────────────────────────────────

/**
 * The page keeps its engines idle (`fen: null`) for PIECE_SLIDE_QUIET_MS after a
 * board move, so anything that needs the engines to see the new position waits
 * that pause out first.
 */
const SLIDE_WAIT_MARGIN_MS = 50;
async function waitOutPieceSlide(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, PIECE_SLIDE_QUIET_MS + SLIDE_WAIT_MARGIN_MS));
  });
}

describe('Analysis page shell', () => {
  it('renders shell with required testids', () => {
    renderAnalysis();

    expect(screen.getByTestId('analysis-page')).toBeTruthy();
    expect(screen.getByTestId('analysis-board')).toBeTruthy();
    expect(screen.getByTestId('analysis-eval-bar')).toBeTruthy();
    // The FlawChess Engine is on by default, so its bar takes
    // left-slot precedence over Maia (see the dedicated describe block below
    // for the Maia fallback case).
    expect(screen.getByTestId('analysis-flawchess-eval-bar')).toBeTruthy();
  });

  it('seeds a free-play opening main line from a valid ?line= param', () => {
    // 1. e4 e5 2. Nf3 as a UCI line — loadMainLine replays it as the main line
    // and lands the cursor at the end (white to move, 3rd move).
    renderAnalysis('/analysis?line=e2e4,e7e5,g1f3');

    // The page must render without error, and the shell must be present. The
    // seeded moves must appear in the variation tree / move list.
    expect(screen.getByTestId('analysis-page')).toBeTruthy();
    expect(screen.getByTestId('analysis-board')).toBeTruthy();
    // The responsive move list renders both breakpoints; ≥1 "Nf3" node proves
    // the line was seeded as the main line.
    expect(screen.getAllByText('Nf3').length).toBeGreaterThan(0);
  });

  it('degrades to the start position on a malformed ?line= without throwing (security)', () => {
    // parseAnalysisLineParam keeps the legal prefix (here: none) and stops — a
    // hand-typed bad URL must render the start position, not crash the board.
    expect(() => {
      renderAnalysis('/analysis?line=not-a-real-uci-line');
    }).not.toThrow();

    expect(screen.getByTestId('analysis-page')).toBeTruthy();
  });

  it('shows engine-loading chrome while isReady=false, board stays present', () => {
    // Default engineState has isReady: false — engine is loading.
    // The FlawChess Engine suppresses the standalone Stockfish search while it is
    // enabled (mutual exclusion, default ON), so the Stockfish card's own
    // loading skeleton only shows once FlawChess is toggled off.
    renderAnalysis();
    openAnalysisTab('flawchess');
    toggleEngine('flawChess');

    // The loading skeleton (a content-loading animation, not "Loading engine…" text)
    // must appear in the engine card.
    const loading = screen.getByTestId('analysis-engine-loading');
    expect(loading).toBeTruthy();
    expect(loading.getAttribute('aria-busy')).toBe('true');
    // Board must remain present — never blocked on engine readiness.
    expect(screen.getByTestId('analysis-board')).toBeTruthy();
  });

  it('hides the engine-loading chrome when isReady=true', () => {
    engineState.isReady = true;

    renderAnalysis();

    expect(screen.queryByTestId('analysis-engine-loading')).toBeNull();
  });

  it('shows the standalone Stockfish top lines in the default state (both switches ON), not a merged placeholder', () => {
    // Both engineEnabled and flawChessEnabled default to true — the state every
    // first-time visitor lands in. Post un-merge, the Stockfish search runs
    // independently of the FlawChess Engine, so the card shows its own top-2
    // lines (never a "merged" message).
    engineState.isReady = true;
    engineState.pvLines = [{ moves: ['e2e4'], evalCp: 30, evalMate: null, depth: 12 }];

    renderAnalysis();

    expect(screen.queryByTestId('analysis-engine-merged-message')).toBeNull();
    expect(screen.getByTestId('engine-line-0-move-0')).toBeTruthy();
    expect(screen.queryByTestId('analysis-engine-loading')).toBeNull();
  });
});

// Engine on/off switches report through trackFeature.
describe('Analysis page: threat arrows are for admins only (282 D-50)', () => {
  it('asks the server for an admin, not for a beta tester whose old switch is still on', () => {
    localStorage.setItem(BOARD_ARROW_STORAGE_KEYS.threatArrows, '1');
    profileState.data = { beta_enabled: true, is_superuser: false };
    renderAnalysis();
    expect(threatArrowsEnabledCalls.length).toBeGreaterThan(0);
    expect(threatArrowsEnabledCalls).not.toContain(true);
    cleanup();

    profileState.data = { beta_enabled: false, is_superuser: true };
    renderAnalysis();
    expect(threatArrowsEnabledCalls).toContain(true);
  });
});

describe('Analysis page: engine toggle tracking', () => {
  let track: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    track = vi.fn();
    window.umami = { track, identify: vi.fn() };
    window.history.pushState({}, '', '/analysis');
  });

  afterEach(() => {
    delete window.umami;
    window.history.pushState({}, '', '/');
  });

  it('sends nothing on render and one toggle event per FlawChess switch click', () => {
    renderAnalysis();
    expect(track).not.toHaveBeenCalled();

    // Engines start enabled, so the first click turns the engine off.
    openAnalysisTab('flawchess');
    // Opening the tab is its own (tab-switch) event; this test counts the toggle events.
    track.mockClear();
    fireEvent.click(screen.getByTestId('btn-analysis-flawchess-toggle'));
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('toggle', {
      page: 'analysis',
      target: 'engine-flawchess',
      value: 'off',
    });

    fireEvent.click(screen.getByTestId('btn-analysis-flawchess-toggle'));
    expect(track).toHaveBeenCalledTimes(2);
    expect(track).toHaveBeenLastCalledWith('toggle', {
      page: 'analysis',
      target: 'engine-flawchess',
      value: 'on',
    });
  });

  it('sends nothing on render or when an engine switch changes in Settings', () => {
    renderAnalysis();
    expect(track).not.toHaveBeenCalled();
    // A change made in Settings reports there (SettingsPanel.test.tsx); the page seeing the
    // store change sends nothing more.
    toggleEngine('flawChess');
    toggleEngine('maia');
    expect(track).not.toHaveBeenCalled();
  });
});

describe('Analysis page: persisted engine switches', () => {
  let track: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    track = vi.fn();
    window.umami = { track, identify: vi.fn() };
    window.history.pushState({}, '', '/analysis');
  });

  afterEach(() => {
    delete window.umami;
    window.history.pushState({}, '', '/');
  });

  it('restores a persisted-off FlawChess switch silently', () => {
    localStorage.setItem(ENGINE_TOGGLE_STORAGE_KEYS.flawChess, '0');
    renderAnalysis();
    // Hydration from storage is not a user action: no toggle event.
    expect(track).not.toHaveBeenCalled();
    openAnalysisTab('flawchess');
    expect(screen.getByTestId('btn-analysis-flawchess-toggle').getAttribute('aria-checked')).toBe('false');
    expect(lastFlawChessCall()?.enabled).toBe(false);
  });

  it('keeps a switched-off Maia engine off after a remount', () => {
    const first = renderAnalysis();
    openAnalysisTab('human');
    toggleEngine('maia');
    expect(localStorage.getItem(ENGINE_TOGGLE_STORAGE_KEYS.maia)).toBe('0');
    first.unmount();
    maiaCalls.length = 0;

    renderAnalysis();
    expect(lastLiveMaiaCall()?.enabled).toBe(false);
  });

  it('never mounts the non-dismissible engine-ready gate behind a persisted-off engine', () => {
    localStorage.clear();
    resetEngineAssetsForTests();
    localStorage.setItem(ENGINE_TOGGLE_STORAGE_KEYS.stockfish, '0');
    renderAnalysis();
    expect(screen.queryByTestId('engine-ready-gate')).toBeNull();
  });
});

// ─── Mobile-layout test helper ────────────────────────────────────────────
//
// useAnalysisLayoutMode renders EXACTLY ONE of the three layouts per mount
// (mobile/mid/desktop never coexist — see the comment on that hook), so the
// desktop and mobile `analysis-engine-loading` slots cannot both be present
// in the same render. The default test config (window.matchMedia always
// `matches: false`, set up top-of-file) yields the DESKTOP layout; the mobile
// layout is forced the same way `Mobile Stats tab` (above) does it. Used by
// the gate describe below to prove mobile/desktop parity.

/** Forces the mobile takeover layout for the duration of a test (mirrors the
 *  `Mobile Stats tab` describe block's own override above). */
function withMobileLayout(run: () => void): void {
  const origMatchMedia = window.matchMedia;
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    // pointer:coarse stays TRUE so the board does not animate in jsdom (see the
    // top-of-file shim note); max-width drives the mobile takeover layout.
    matches: /max-width/.test(query) || /pointer:\s*coarse/.test(query),
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
  try {
    run();
  } finally {
    window.matchMedia = origMatchMedia;
  }
}

describe('Analysis page: engine readiness gate', () => {
  // Undo the outer `afterEach`'s default warm-cache priming (both assets
  // pre-seen) — this describe block exercises the gate predicate itself, so
  // every test here needs explicit, genuinely clean control over cache state
  // (mirrors the `engine-ready-gate` describe in useBotGame.test.ts).
  beforeEach(() => {
    localStorage.clear();
    resetEngineAssetsForTests();
  });

  it('cold cache mounts the gate, with no Start button of any kind (analysis auto-closes, never a click)', () => {
    renderAnalysis();

    const gate = screen.getByTestId('engine-ready-gate');
    expect(gate).toBeTruthy();
    expect(screen.queryByTestId('btn-engine-start')).toBeNull();
  });

  it('exactly one progress element is rendered on the whole page', () => {
    renderAnalysis();

    expect(screen.getByTestId('engine-ready-gate')).toBeTruthy();
    expect(screen.getAllByRole('progressbar')).toHaveLength(1);
  });

  it('marking all three assets ready closes the gate on its own — no click, no button, ever present', () => {
    renderAnalysis();

    expect(screen.queryByTestId('btn-engine-start')).toBeNull();

    act(() => {
      markEngineAssetReady('maia-model');
      markEngineAssetReady('stockfish-wasm');
      markEngineAssetReady('ort-runtime');
    });

    expect(screen.queryByTestId('engine-ready-gate')).toBeNull();
    expect(screen.queryByTestId('btn-engine-start')).toBeNull();
  });

  it('after the auto-close, resetting the Maia asset for refetch does not bring the gate back (one-shot initializer, not a live predicate)', () => {
    renderAnalysis();

    act(() => {
      markEngineAssetReady('maia-model');
      markEngineAssetReady('stockfish-wasm');
      markEngineAssetReady('ort-runtime');
    });
    expect(screen.queryByTestId('engine-ready-gate')).toBeNull();

    // Mid-session self-heal path (WebGPU->wasm respawn) resets an asset's
    // progress without touching `status` — must NOT re-open a gate the user
    // has already passed.
    act(() => {
      resetEngineAssetForRefetch('maia-model');
    });

    expect(screen.queryByTestId('engine-ready-gate')).toBeNull();
  });

  it('warm cache (all three seen flags written before render) mounts no gate', () => {
    markEngineAssetReady('maia-model');
    markEngineAssetReady('stockfish-wasm');
    markEngineAssetReady('ort-runtime');

    renderAnalysis();

    expect(screen.queryByTestId('engine-ready-gate')).toBeNull();
  });

  it('an unsupported store status mounts no gate, and the page and board containers are both present', () => {
    markEngineAssetsUnsupported('no-wasm-simd');

    renderAnalysis();

    expect(screen.queryByTestId('engine-ready-gate')).toBeNull();
    expect(screen.getByTestId('analysis-page')).toBeTruthy();
    expect(screen.getByTestId('analysis-board')).toBeTruthy();
  });

  it('the mobile layout mounts the gate on a cold cache exactly as desktop does, with no Start button', () => {
    withMobileLayout(() => {
      renderAnalysis();

      const gate = screen.getByTestId('engine-ready-gate');
      expect(gate).toBeTruthy();
      expect(screen.queryByTestId('btn-engine-start')).toBeNull();
    });
  });

  it('with the store in its failed state, the analysis gate renders the retry button', () => {
    markEngineAssetFailed('maia-model');

    renderAnalysis();

    // Not clicked: jsdom implements no real navigation, so the
    // `window.location.reload()` retry handler can't be exercised here.
    expect(screen.getByTestId('btn-engine-retry')).toBeTruthy();
  });

  // With the store actually downloading, the
  // rendered page contains exactly one progress element in total — the
  // gate's — proving both that the inline per-card readouts are gone AND
  // that the modal's bar is the only progress surface anywhere on the page.
  it('with the store driven into its downloading state, the rendered page contains exactly one progress element in total (the gate\'s)', () => {
    reportEngineAssetProgress('stockfish-wasm', 30, 100);

    renderAnalysis();

    expect(screen.getByTestId('engine-ready-gate')).toBeTruthy();
    expect(screen.getAllByRole('progressbar')).toHaveLength(1);
  });

  // ─── Analysis() re-renders only on
  // status transitions, proven by RENDER COUNT — not merely by reading the
  // gate's rendered output, which would pass under the old page-wide
  // `useEngineAssets` subscription too and prove nothing. `Profiler`'s
  // `onRender` fires once per commit
  // of the profiled subtree, so it counts actual re-renders anywhere in
  // `<AnalysisPage>` — including `EngineReadyGate`, which independently
  // subscribes to full byte-level progress via its OWN `useEngineAssets`
  // call and is EXPECTED to re-render on its own notification cadence. That
  // is a different subscription than the one this test targets, so the test
  // reaches Start and lets the gate unmount (`engineGateOpen` is a one-shot)
  // before measuring — isolating Analysis()'s own `useEngineAssetStatus`
  // subscription from the gate's.
  it("Analysis() does NOT re-render on a store notification that leaves status unchanged, but DOES re-render on a status transition (render count)", () => {
    let renderCount = 0;
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/analysis']}>
          <TooltipProvider>
            <Profiler id="analysis-render-count" onRender={() => { renderCount += 1; }}>
              <AnalysisPage />
            </Profiler>
          </TooltipProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    act(() => {
      markEngineAssetReady('maia-model');
      markEngineAssetReady('stockfish-wasm');
      markEngineAssetReady('ort-runtime');
    });
    // Readiness alone closes the analysis gate — no click, no button.
    expect(screen.queryByTestId('engine-ready-gate')).toBeNull();

    // Baseline after the auto-close — only what follows counts, and
    // EngineReadyGate (the confounding independent subscriber) is gone for
    // good.
    renderCount = 0;

    // A byte-only progress report on an already-ready asset: status stays
    // 'ready' throughout (the `!== 'ready'` guard in
    // reportEngineAssetProgress never flips it back to 'downloading').
    act(() => {
      reportEngineAssetProgress('maia-model', MAIA_MODEL_BYTES_FALLBACK, MAIA_MODEL_BYTES_FALLBACK);
    });
    expect(renderCount).toBe(0);

    // resetEngineAssetForRefetch ALWAYS notifies
    // but never touches `status` — the store-level notification fires, and
    // Analysis() still must not re-render.
    act(() => {
      resetEngineAssetForRefetch('maia-model');
    });
    expect(renderCount).toBe(0);

    // A real status transition — must re-render.
    act(() => {
      markEngineAssetsUnsupported('no-wasm-simd');
    });
    expect(renderCount).toBeGreaterThan(0);
  });
});

describe('Maia eval bar perspective', () => {
  // Reads the Maia bar's white-share fill height. The white fill is the first
  // absolutely-positioned child div (same convention as EvalBar.test.tsx).
  function maiaWhiteFillPercent(): number {
    const bar = screen.getByTestId('analysis-maia-eval-bar');
    const whiteFill = bar.querySelector('div');
    if (!whiteFill) throw new Error('Maia white fill div not found');
    return parseFloat(whiteFill.style.height.replace('%', ''));
  }

  // Maia's WDL is the side-to-MOVE's perspective. The bar's fill must be
  // WHITE-relative, so a black-to-move expected score of 0.8 (Black favored) must
  // render as a ~20% white fill — NOT 80% (the pre-fix inverted behavior).
  //
  // The FlawChess Engine takes left-slot precedence over Maia
  // by default, so these tests toggle it off first to exercise the Maia
  // bar specifically (the FC-precedence describe block below covers the
  // FC-enabled path).
  it('inverts the expected score to white-POV when Black is to move', () => {
    maiaState.expectedScoreAtSelectedElo = 0.8;
    // Black to move (after 1. e4).
    renderAnalysis('/analysis?line=e2e4');
    openAnalysisTab('flawchess');
    toggleEngine('flawChess');

    expect(maiaWhiteFillPercent()).toBeCloseTo(20, 1);
  });

  it('uses the expected score directly (white-POV) when White is to move', () => {
    maiaState.expectedScoreAtSelectedElo = 0.8;
    // White to move (after 1. e4 e5 2. Nf3 Nf6 — both knights out).
    renderAnalysis('/analysis?line=e2e4,e7e5,g1f3,g8f6');
    openAnalysisTab('flawchess');
    toggleEngine('flawChess');

    expect(maiaWhiteFillPercent()).toBeCloseTo(80, 1);
  });
});

describe('FlawChess Engine card header node count', () => {
  it('reads "FlawChess, <elo> ELO, <n> Nodes" while the engine is on and nodes have landed', () => {
    flawChessState.nodesEvaluated = 137;
    renderAnalysis();

    openAnalysisTab('flawchess');
    const header = screen.getByTestId('analysis-flawchess-info').textContent ?? '';
    expect(header).toMatch(/FlawChess, \d+ ELO, 137 Nodes/);
  });

  it('omits the node suffix before the first snapshot lands (0 nodes), mirroring the Stockfish "Depth" gate', () => {
    flawChessState.nodesEvaluated = 0;
    renderAnalysis();

    openAnalysisTab('flawchess');
    const header = screen.getByTestId('analysis-flawchess-info').textContent ?? '';
    expect(header).toMatch(/FlawChess, \d+ ELO/);
    expect(header).not.toContain('Nodes');
  });

  it('omits the node suffix when the engine is toggled off', () => {
    flawChessState.nodesEvaluated = 137;
    renderAnalysis();
    openAnalysisTab('flawchess');
    toggleEngine('flawChess');

    expect(screen.getByTestId('analysis-flawchess-info').textContent).not.toContain('Nodes');
  });
});

describe('Maia and FlawChess card headers (Phase 267 UAT)', () => {
  // A headerless trial below lg was reverted (owner): the title and info icon tell a new user
  // what each card is. Both frames keep the header with its switch and the info icon.
  for (const [frame, wrap] of [
    ['desktop frame', (run: () => void) => run()],
    ['phone frame', withMobileLayout],
  ] as const) {
    it(`keeps both headers with their switches and info icons on the ${frame}`, () => {
      wrap(() => {
        renderAnalysis();

        openAnalysisTab('human');
        const maiaHeader = screen.getByTestId('maia-human-header');
        expect(maiaHeader.textContent).toContain('Human Move Probability');
        expect(within(maiaHeader).getByTestId('btn-analysis-maia-toggle')).toBeTruthy();
        expect(within(maiaHeader).getByTestId('maia-info-popover')).toBeTruthy();
        expect(within(screen.getByTestId('maia-human-footer')).getByTestId('analysis-elo-selector')).toBeTruthy();

        openAnalysisTab('flawchess');
        const fcHeader = screen.getByTestId('analysis-flawchess-info');
        expect(within(fcHeader).getByTestId('btn-analysis-flawchess-toggle')).toBeTruthy();
        expect(within(fcHeader).getByTestId('flawchess-info-popover')).toBeTruthy();
      });
    });
  }
});

describe('FlawChess Engine eval-bar precedence', () => {
  it('shows the FlawChess eval bar in the left slot when the FlawChess Engine is enabled', () => {
    // FlawChess Engine is on by default — its bar takes left-slot
    // precedence over Maia.
    renderAnalysis();

    expect(screen.getByTestId('analysis-flawchess-eval-bar')).toBeTruthy();
    expect(screen.queryByTestId('analysis-maia-eval-bar')).toBeNull();
  });

  it('falls back to the Maia eval bar in the left slot once the FlawChess Engine is toggled off', () => {
    renderAnalysis();

    openAnalysisTab('flawchess');
    toggleEngine('flawChess');

    expect(screen.getByTestId('analysis-maia-eval-bar')).toBeTruthy();
    expect(screen.queryByTestId('analysis-flawchess-eval-bar')).toBeNull();
  });

  it('renders the FlawChess card and the Maia panel on their own tabs (no 3-column human column)', () => {
    renderAnalysis();
    expect(screen.queryByTestId('analysis-human-column')).toBeNull();

    openAnalysisTab('flawchess');
    expect(screen.getByTestId('analysis-flawchess-panel')).toBeTruthy();
    expect(screen.queryByTestId('maia-human-panel')).toBeNull();

    openAnalysisTab('human');
    expect(screen.getByTestId('maia-human-panel')).toBeTruthy();
    expect(screen.queryByTestId('analysis-flawchess-panel')).toBeNull();
  });
});

describe('Grading run gating', () => {
  it('runs the shared grading run whenever EITHER switch is on, and stops only when both are off', () => {
    renderAnalysis();

    // (maiaEnabled=true, flawChessEnabled=true) — the default state.
    let lastCall = lastPrimaryGradingCall();
    expect(lastCall?.enabled).toBe(true);
    expect(lastCall?.fen).not.toBeNull();

    // (maiaEnabled=false, flawChessEnabled=true) — OR gating keeps it enabled.
    openAnalysisTab('human');
    toggleEngine('maia');
    lastCall = lastPrimaryGradingCall();
    expect(lastCall?.enabled).toBe(true);
    expect(lastCall?.fen).not.toBeNull();

    // (maiaEnabled=false, flawChessEnabled=false) — both off, the run is
    // disabled; fen/enabled stay paired on the SAME condition (the worker
    // must never be alive-but-positionless).
    openAnalysisTab('flawchess');
    toggleEngine('flawChess');
    lastCall = lastPrimaryGradingCall();
    expect(lastCall?.enabled).toBe(false);
    expect(lastCall?.fen).toBeNull();

    // (maiaEnabled=true, flawChessEnabled=false) — OR gating re-enables it.
    openAnalysisTab('human');
    toggleEngine('maia');
    lastCall = lastPrimaryGradingCall();
    expect(lastCall?.enabled).toBe(true);
    expect(lastCall?.fen).not.toBeNull();
  });

  it('excludes the free run\'s top-2 root SANs from the grading union while it is still analyzing, and includes them once it has committed', () => {
    // Mid-search: pvLines empty (cleared on FEN change), isAnalyzing true —
    // freeRunCommitted must be false, so the free run contributes nothing.
    engineState.isReady = true;
    engineState.isAnalyzing = true;
    engineState.pvLines = [];

    renderAnalysis();

    let lastCall = lastPrimaryGradingCall();
    expect(lastCall?.candidateSans).not.toContain('Nf3');
    expect(lastCall?.candidateSans).not.toContain('e4');

    // Committed: pvLines populated AND isAnalyzing false — the free run's
    // top-2 root SANs (g1f3 -> Nf3, e2e4 -> e4) must now join the union.
    // Toggling an unrelated switch forces the re-render that re-reads the
    // mutable engineState (the mock is not itself reactive React state).
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 30, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];

    openAnalysisTab('human');
    toggleEngine('maia');

    lastCall = lastPrimaryGradingCall();
    expect(lastCall?.candidateSans).toContain('Nf3');
    expect(lastCall?.candidateSans).toContain('e4');
  });
});

describe('Reconciled eval provenance', () => {
  it('a move graded by both the free run and the grading run displays the grading value (grading-first precedence)', () => {
    // buildEvalLookup resolves grading-first, so a
    // move graded by BOTH sources must now resolve to the grading (deeper,
    // depth-parity) value, not the free run's shallower placeholder.
    engineState.isReady = true;
    engineState.pvLines = [{ moves: ['e2e4'], evalCp: 310, evalMate: null, depth: 18 }];
    // objectiveEvalCp seeded at 80 (the grading run's own value) to prove
    // reconciliation OVERRIDES the raw RankedLine field, not merely echoes it.
    flawChessState.rankedLines = [
      {
        rootMove: 'e2e4',
        practicalScore: 0.6,
        objectiveEvalCp: 80,
        objectiveEvalMate: null,
        modalPath: ['e2e4'],
        modalStats: [{ objectiveEvalCp: 80, objectiveEvalMate: null, maiaProb: 0.5 }],
        visits: 5,
      },
    ];
    gradingState.gradeMap = new Map([['e4', { evalCp: 80, evalMate: null, depth: 10 }]]);

    renderAnalysis();

    // The FC card's badge aria-label carries "objectively <cp>" — under
    // grading-first precedence it must read the grading run's +0.8, never
    // the free run's shallower +3.1.
    openAnalysisTab('flawchess');
    const badge = screen.getByLabelText(/Line 1: practically/);
    expect(badge.getAttribute('aria-label')).toContain('objectively +0.8');
    expect(badge.getAttribute('aria-label')).not.toContain('objectively +3.1');
  });

  it('mirror-image label case: a non-bestSan move with the strictly higher reconciled eval becomes the chart\'s Best, and the free-run bestSan is demoted', () => {
    // Free run's own pick is e4 (bestSan).
    engineState.isReady = true;
    engineState.pvLines = [{ moves: ['e2e4'], evalCp: 20, evalMate: null, depth: 18 }];
    // The grading run grades BOTH e4 and Nf3, with Nf3 (NOT the free-run
    // bestSan) resolving to the strictly higher reconciled eval — the exact
    // mirror-image scenario the reconciledBestUci pin fixes.
    gradingState.gradeMap = new Map([
      ['e4', { evalCp: 20, evalMate: null, depth: 10 }],
      ['Nf3', { evalCp: 300, evalMate: null, depth: 10 }],
    ]);
    // A single Maia rung with both SANs present (any elo — nearestByElo picks
    // this single rung regardless of the selected ELO default) so
    // MaiaMoveQualityBar's totalMass > 0 gate lets computePositionVerdict run
    // and shownSans (selectCandidatesByMass) includes both candidates.
    maiaState.perElo = [{ elo: 1500, moveProbabilities: { e4: 0.3, Nf3: 0.7 } }];

    renderAnalysis();

    // qualityBySan's designatedBestSan is now the reconciled argmax's SAN
    // (Nf3, cp 300) — NOT the free-run bestSan (e4, cp 20) — so the position
    // verdict's prose names Nf3 as the accurate/best move and demotes e4 to
    // "objectively looser" (a non-best label), never the reverse.
    openAnalysisTab('human');
    const verdictEls = screen.getAllByTestId('maia-position-verdict');
    expect(verdictEls.length).toBeGreaterThan(0);
    const text = verdictEls[0]!.textContent ?? '';
    expect(text).toContain('Nf3');
    expect(text).toContain('accurate move');
    expect(text).toContain('e4');
    expect(text).toContain('objectively looser');
  });

  it("the verdict's FC-pick and SF-best evals both resolve through evalLookup, so a stale/inflated raw RankedLine eval never leaks through", () => {
    engineState.isReady = true;
    engineState.pvLines = [{ moves: ['g1f3'], evalCp: 130, evalMate: null, depth: 18 }];
    // A deliberately inflated raw objectiveEvalCp (999) simulates the "Qc7
    // +2.8 vs O-O +1.3" bug class — reconciliation must
    // replace it with the shared grading run's own value (40) before it ever
    // reaches the verdict, making a FC-pick-exceeds-SF-best reading impossible.
    flawChessState.rankedLines = [
      {
        rootMove: 'e2e4',
        practicalScore: 0.55,
        objectiveEvalCp: 999,
        objectiveEvalMate: null,
        modalPath: ['e2e4'],
        modalStats: [{ objectiveEvalCp: 999, objectiveEvalMate: null, maiaProb: 0.5 }],
        visits: 5,
      },
    ];
    // The SF side is the reconciled global
    // argmax (`reconciledBestUci`), not raw `engine.pvLines[0]` — so the free
    // run's own top pick (Nf3/g1f3) must ALSO be graded here (matching its own
    // eval, 130) for the verdict to still name it as the SF side. Without this
    // second entry, e4 (the only graded candidate) would win the reconciled
    // argmax instead, which is correct behavior but not what THIS test
    // (evalLookup resolution, not argmax selection) is proving.
    gradingState.gradeMap = new Map([
      ['e4', { evalCp: 40, evalMate: null, depth: 10 }],
      ['Nf3', { evalCp: 130, evalMate: null, depth: 10 }],
    ]);

    renderAnalysis();

    openAnalysisTab('flawchess');
    const sentence = screen.getByTestId('flawchess-verdict-sentence');
    expect(sentence.textContent).toContain('+1.3');
    expect(sentence.textContent).toContain('+0.4');
    expect(sentence.textContent).not.toContain('+10.0');
  });

  it("shows the grading (reconciled) value for the verdict's Stockfish side even when the SAME move is graded differently by the two sources", () => {
    // `stockfishLine` must not be the raw `engine.pvLines[0]`, which would
    // bypass evalLookup entirely (a coverage gap even under free-run-first
    // precedence, since that call site would never go through the lookup).
    // Both sources grade the SAME move (e4): the free run's
    // shallower +2.0, the grading run's deeper (and now authoritative) +0.8.
    engineState.isReady = true;
    engineState.pvLines = [{ moves: ['e2e4'], evalCp: 200, evalMate: null, depth: 18 }];
    flawChessState.rankedLines = [
      {
        rootMove: 'e2e4',
        practicalScore: 0.6,
        objectiveEvalCp: 200,
        objectiveEvalMate: null,
        modalPath: ['e2e4'],
        modalStats: [{ objectiveEvalCp: 200, objectiveEvalMate: null, maiaProb: 0.5 }],
        visits: 5,
      },
    ];
    gradingState.gradeMap = new Map([['e4', { evalCp: 80, evalMate: null, depth: 10 }]]);

    renderAnalysis();

    // Aligned tier (FC and SF both play e4) — the sentence cites ONE eval for
    // the shared pick. It must be the reconciled grading value (+0.8), never
    // the stale free-run value (+2.0) a raw engine.pvLines[0] read would show.
    openAnalysisTab('flawchess');
    const sentence = screen.getByTestId('flawchess-verdict-sentence');
    expect(sentence.textContent).toContain('+0.8');
    expect(sentence.textContent).not.toContain('+2.0');
  });

  it("the Stockfish card's line 1 IS the reconciled global argmax — with the grading run's own PV — even when the free run never searched that move", () => {
    // The shape: the free run's own top pick (e4-analog for
    // Rad1) is outranked by a grading-union candidate (Nf3-analog for Bc1)
    // that never appears in engine.pvLines. Pre-fix the card kept showing the
    // free run's own 2 lines; now it lists the reconciled top-2 so the card,
    // arrow, chart crown, and verdict all name the same best move.
    engineState.isReady = true;
    engineState.depth = 18;
    engineState.pvLines = [{ moves: ['e2e4', 'e7e5'], evalCp: 20, evalMate: null, depth: 18 }];
    gradingState.gradeMap = new Map([
      ['e4', { evalCp: 20, evalMate: null, depth: 22, pv: ['e2e4', 'e7e5'] }],
      ['Nf3', { evalCp: 300, evalMate: null, depth: 22, pv: ['g1f3', 'b8c6'] }],
    ]);

    renderAnalysis();

    // Line 1's first chip renders the grading PV's root move (Nf3), not the
    // free run's e4; its badge carries the grading eval.
    expect(screen.getByTestId('engine-line-0-move-0').textContent).toBe('Nf3');
    expect(screen.getByLabelText('Line 1: +3.0')).toBeTruthy();
    // The grading PV's continuation renders too (retained pv, not a bare root).
    expect(screen.getByTestId('engine-line-0-move-1').textContent).toBe('Nc6');
    // The demoted free-run pick is line 2 with ITS reconciled eval.
    expect(screen.getByTestId('engine-line-1-move-0').textContent).toBe('e4');
    expect(screen.getByLabelText('Line 2: +0.2')).toBeTruthy();
  });

  it('the sf-0 board arrow follows the reconciled-argmax square, not the free run\'s own pick, when a Maia/FC-only candidate is the global argmax', () => {
    // jsdom performs no real layout — clientWidth defaults to 0, which makes
    // ChessBoard's ArrowOverlay compute degenerate (NaN) zero-length SVG
    // paths. Stub a nonzero measured width so the overlay's geometry is real
    // and two different target squares produce two different `d` strings.
    const clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);

    const captureSfArrowPath = (): string | null => {
      const overlay = document.querySelector('[data-testid="arrow-overlay"]');
      const sfPath = overlay?.querySelector(`path[fill="${BEST_MOVE_ARROW}"]`);
      return sfPath?.getAttribute('d') ?? null;
    };

    try {
      // Baseline: no grading data yet — reconciledBestUci is null, so the
      // arrow falls back to the free run's own top pick (e2e4).
      engineState.isReady = true;
      engineState.pvLines = [{ moves: ['e2e4'], evalCp: 20, evalMate: null, depth: 18 }];
      const { unmount } = renderAnalysis();
      const baselinePath = captureSfArrowPath();
      expect(baselinePath).not.toBeNull();
      unmount();

      // Grading lands: Nf3 (an FC/Maia-only candidate that never appears in
      // engine.pvLines) resolves to the strictly higher reconciled eval — the
      // exact scenario the arrow must follow, not the free run's e4.
      gradingState.gradeMap = new Map([
        ['e4', { evalCp: 20, evalMate: null, depth: 10 }],
        ['Nf3', { evalCp: 300, evalMate: null, depth: 10 }],
      ]);
      renderAnalysis();
      const reconciledPath = captureSfArrowPath();
      expect(reconciledPath).not.toBeNull();
      expect(reconciledPath).not.toBe(baselinePath);
    } finally {
      clientWidthSpy.mockRestore();
    }
  });
});

// Structural-only coverage: jsdom performs no real CSS
// layout, so the 100dvh lock / breakpoint switching / board height-aware sizing are
// manual-verification only. What IS testable here is
// the JSX reorder itself: AnalysisTagsPanel must render in the RIGHT column, after
// the engine card and move list, not in its old home under the eval chart.
function buildGame(overrides: Partial<GameFlawCard> = {}): GameFlawCard {
  return {
    game_id: 1,
    user_result: 'win',
    played_at: null,
    time_control_bucket: null,
    platform: 'chess.com',
    platform_url: null,
    white_username: 'alice',
    black_username: 'bob',
    white_rating: null,
    black_rating: null,
    opening_name: null,
    opening_eco: null,
    user_color: 'white',
    ply_count: 1,
    termination: null,
    time_control_str: null,
    result_fen: null,
    severity_counts: { inaccuracy: 0, mistake: 0, blunder: 0 },
    chips: [],
    analysis_state: 'analyzed',
    // Non-null on all four — the exact evalChartReady gate Analysis.tsx checks
    // before mounting AnalysisTagsPanel/EvalChart.
    eval_series: [
      { ply: 0, es: 0.5, eval_cp: 20, eval_mate: null, clock_seconds: null, move_seconds: null, best_move: null },
      { ply: 1, es: 0.52, eval_cp: 25, eval_mate: null, clock_seconds: null, move_seconds: null, best_move: null },
    ],
    // AnalysisTagsPanel.tsx returns null when analysis_state !== 'analyzed' OR
    // flaw_markers is empty — at least one marker is required to actually mount it.
    flaw_markers: [
      {
        ply: 0,
        severity: 'inaccuracy',
        tags: [],
        is_user: true,
        move_san: 'e4',
        allowed_tactic_motif: null,
        allowed_tactic_confidence: null,
        allowed_tactic_depth: null,
        missed_tactic_motif: null,
        missed_tactic_confidence: null,
        missed_tactic_depth: null,
      },
    ],
    phase_transitions: { middlegame_ply: null, endgame_ply: null },
    moves: ['e4'],
    // null = the standard start, which is what every
    // fixture here except the custom-start test below wants.
    initial_fen: null,
    active_eval_status: null,
    // 0 = no known opening prefix — every ply is
    // eligible for the sweep/gem cascade by default. Every eval_series entry
    // above also defaults best_move to null, so selectSweepCandidates finds
    // ZERO candidates for the base fixture regardless of this value — tests
    // that need real sweep candidates set both explicitly.
    opening_ply_count: 0,
    ...overrides,
  };
}

describe('Settings drive search breadth, grading union and arrows', () => {
  const FIVE_FREE_RUN_LINES = [
    { multipv: 1, moves: ['e2e4'], evalCp: 40, evalMate: null, depth: 18 },
    { multipv: 2, moves: ['d2d4'], evalCp: 30, evalMate: null, depth: 18 },
    { multipv: 3, moves: ['g1f3'], evalCp: 20, evalMate: null, depth: 18 },
    { multipv: 4, moves: ['c2c4'], evalCp: 10, evalMate: null, depth: 18 },
    { multipv: 5, moves: ['b1c3'], evalCp: 0, evalMate: null, depth: 18 },
  ];

  function lastFreeRunMultiPv(): number | undefined {
    return stockfishMultiPvCalls[stockfishMultiPvCalls.length - 1];
  }

  it('free-run MultiPV is 2 at the defaults (the floor that keeps pvLines[1] for the injection)', () => {
    renderAnalysis();
    expect(lastFreeRunMultiPv()).toBe(2);
  });

  it('free-run MultiPV stays 2 with SF lines 1 and SF arrows 0 (floor, never 1)', () => {
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfLines, '1');
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfArrows, '0');
    renderAnalysis();
    expect(lastFreeRunMultiPv()).toBe(2);
  });

  it('free-run MultiPV follows SF lines 4', () => {
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfLines, '4');
    renderAnalysis();
    expect(lastFreeRunMultiPv()).toBe(4);
  });

  it('free-run MultiPV follows SF arrows 3 when SF lines is 1', () => {
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfLines, '1');
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfArrows, '3');
    renderAnalysis();
    expect(lastFreeRunMultiPv()).toBe(3);
  });

  it('a committed four-line free run joins the grading union in full at SF lines 4 (not just its top 2)', () => {
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfLines, '4');
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = FIVE_FREE_RUN_LINES.slice(0, 4);

    renderAnalysis();

    const sans = lastPrimaryGradingCall()?.candidateSans ?? [];
    expect(sans).toEqual(expect.arrayContaining(['e4', 'd4', 'Nf3', 'c4']));
  });

  it('with Maia and FlawChess off, the phone Eval tab still reaches 5 rows from the free run at SF lines 5', () => {
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfLines, '5');
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = FIVE_FREE_RUN_LINES;

    withMobileLayout(() => {
      renderAnalysis();
      openAnalysisTab('human');
      toggleEngine('maia');
      openAnalysisTab('flawchess');
      toggleEngine('flawChess');
      openAnalysisTab('eval');

      for (let line = 0; line < 5; line++) {
        expect(screen.getByTestId(`engine-line-${line}-move-0`)).toBeTruthy();
      }
      expect(screen.queryByTestId('engine-line-5-move-0')).toBeNull();
    });
  });

  // Phase 267 UAT: D-12 capped the strip at 3 from lg, so SF lines 4 and 5 showed only 3.
  it('the pinned Stockfish strip shows every line of the SF lines setting from lg (5 of 5)', () => {
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfLines, '5');
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = FIVE_FREE_RUN_LINES;

    renderAnalysis();
    const strip = screen.getByTestId('analysis-stockfish-strip');
    for (let line = 0; line < 5; line++) {
      expect(within(strip).getByTestId(`engine-line-${line}-move-0`)).toBeTruthy();
    }
    expect(within(strip).queryByTestId('engine-line-5-move-0')).toBeNull();
  });

  it('SF arrows 2 with two graded candidates draw one solid and one translucent Stockfish arrow, distinct squares', () => {
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfArrows, '2');
    const clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);
    try {
      engineState.isReady = true;
      engineState.pvLines = [{ moves: ['e2e4'], evalCp: 20, evalMate: null, depth: 18 }];
      gradingState.gradeMap = new Map([
        ['e4', { evalCp: 20, evalMate: null, depth: 10 }],
        ['Nf3', { evalCp: 300, evalMate: null, depth: 10 }],
      ]);

      renderAnalysis();

      const overlay = document.querySelector('[data-testid="arrow-overlay"]');
      const solid = overlay?.querySelectorAll(`path[fill="${BEST_MOVE_ARROW}"]`) ?? [];
      // Both grades are depth 10 (the arrow-grade gate), so the translucent arrow takes
      // its graded alpha. Nf3 +300 is the top; e4 +20 drops by at least the blunder
      // threshold, so it sits at the alpha floor.
      const gradedColor = stockfishSecondaryArrowColor({
        quality: 'blunder',
        alpha: STOCKFISH_SECONDARY_ALPHA_MIN,
      });
      const translucent = overlay?.querySelectorAll(`path[fill="${gradedColor}"]`) ?? [];
      expect(solid).toHaveLength(1);
      expect(translucent).toHaveLength(1);
      expect(solid[0]?.getAttribute('d')).not.toBe(translucent[0]?.getAttribute('d'));
      // The badge on that arrow carries its alpha (times the board ARROW_OPACITY) as marker group opacity, so
      // the alpha reaches ChessBoard on both the arrow and the badge.
      expect(
        document.querySelectorAll(`g[opacity="${STOCKFISH_SECONDARY_ALPHA_MIN * ARROW_OPACITY}"]`).length,
      ).toBeGreaterThan(0);
    } finally {
      clientWidthSpy.mockRestore();
    }
  });

  it('at the defaults (1 arrow) exactly one solid Stockfish arrow and no translucent one draws', () => {
    const clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);
    try {
      engineState.isReady = true;
      engineState.pvLines = [
        { multipv: 1, moves: ['e2e4'], evalCp: 20, evalMate: null, depth: 18 },
        { multipv: 2, moves: ['d2d4'], evalCp: 10, evalMate: null, depth: 18 },
      ];

      renderAnalysis();

      const overlay = document.querySelector('[data-testid="arrow-overlay"]');
      expect(overlay?.querySelectorAll(`path[fill="${BEST_MOVE_ARROW}"]`)).toHaveLength(1);
      expect(overlay?.querySelectorAll(`path[fill="${STOCKFISH_SECONDARY_LINE}"]`)).toHaveLength(0);
    } finally {
      clientWidthSpy.mockRestore();
    }
  });

  it('SF arrows 0 hides the Stockfish board arrows while the Stockfish card keeps rendering', () => {
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfArrows, '0');
    const clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);
    try {
      engineState.isReady = true;
      engineState.pvLines = [{ multipv: 1, moves: ['e2e4'], evalCp: 20, evalMate: null, depth: 18 }];

      renderAnalysis();

      const overlay = document.querySelector('[data-testid="arrow-overlay"]');
      expect(overlay?.querySelectorAll(`path[fill="${BEST_MOVE_ARROW}"]`) ?? []).toHaveLength(0);
      expect(screen.getByTestId('engine-line-0-move-0')).toBeTruthy();
    } finally {
      clientWidthSpy.mockRestore();
    }
  });
});

describe('Analysis two-column layout (Phase 267)', () => {
  const tabIds = (): string[] =>
    screen.getAllByRole('tab').map((t) => (t.getAttribute('data-testid') ?? '').replace('analysis-tab-', ''));

  it('AC-1: board column | Stockfish strip above Moves | Maia | FlawChess | Stats, no Eval tab, no 3-column tree', () => {
    libraryGameState.data = buildGame();
    renderAnalysis('/analysis?game_id=1');

    const grid = screen.getByTestId('analysis-two-column');
    const panel = screen.getByTestId('analysis-right-panel');
    expect(grid.children).toHaveLength(2);
    expect(grid.children[0]!.contains(screen.getByTestId('analysis-board'))).toBe(true);
    expect(grid.children[1]).toBe(panel);

    const strip = within(panel).getByTestId('analysis-stockfish-strip');
    expect(within(strip).getByTestId('analysis-engine-card')).toBeTruthy();
    const tabList = within(panel).getByRole('tablist');
    expect(strip.compareDocumentPosition(tabList) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(tabIds()).toEqual(['moves', 'human', 'flawchess', 'stats']);
    expect(screen.queryByTestId('analysis-human-column')).toBeNull();
    // Board controls at the bottom of the right panel from lg (Phase 267 UAT), after the tab
    // list, not under the board and not in a phone footer.
    const controls = within(panel).getByTestId('analysis-board-controls');
    expect(within(controls).getByTestId('board-btn-forward')).toBeTruthy();
    expect(tabList.compareDocumentPosition(controls) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(grid.children[0] as HTMLElement).queryByTestId('board-btn-forward')).toBeNull();
    expect(screen.queryByTestId('analysis-mobile-footer')).toBeNull();
  });

  it('AC-1: free play has no Stats tab', () => {
    renderAnalysis();
    expect(tabIds()).toEqual(['moves', 'human', 'flawchess']);
  });

  it('AC-3: the strip shows on every tab and keeps its DOM node across tab switches', () => {
    libraryGameState.data = buildGame();
    renderAnalysis('/analysis?game_id=1');

    const strip = screen.getByTestId('analysis-stockfish-strip');
    for (const tab of ['human', 'flawchess', 'stats', 'moves'] as const) {
      openAnalysisTab(tab);
      expect(screen.getByTestId('analysis-stockfish-strip')).toBe(strip);
      expect(strip.isConnected).toBe(true);
    }
  });

  it('the board controls show on every tab and keep their DOM node across tab switches', () => {
    libraryGameState.data = buildGame();
    renderAnalysis('/analysis?game_id=1');

    const controls = screen.getByTestId('analysis-board-controls');
    for (const tab of ['human', 'flawchess', 'stats', 'moves'] as const) {
      openAnalysisTab(tab);
      expect(screen.getByTestId('analysis-board-controls')).toBe(controls);
      expect(within(controls).getByTestId('board-btn-forward')).toBeTruthy();
    }
  });

  it('AC-4: the Moves card holds the move list, then the move-info strip, then the eval chart at the bottom', () => {
    libraryGameState.data = buildGame();
    renderAnalysis('/analysis?game_id=1');

    const card = screen.getByTestId('analysis-movelist-card');
    const order = Array.from(card.children).map((el) => el.getAttribute('data-testid'));
    expect(order).toEqual(['analysis-movelist-header', 'analysis-variation-tree', 'analysis-movelist-footer']);
    // The chart sits under the strip so it stays put while the strip grows (Phase 270 follow-up),
    // both on the footer's band.
    const footer = screen.getByTestId('analysis-movelist-footer');
    expect(Array.from(footer.children).map((el) => el.getAttribute('data-testid'))).toEqual([
      'analysis-explain-bar',
      'analysis-eval-chart',
    ]);
    expect(footer.className).toContain('bg-card-band');
    expect(within(screen.getByTestId('analysis-eval-chart')).getByTestId('analysis-eval-chart-slider')).toBeTruthy();
  });

  it('AC-4: free play has no eval chart, the move list takes the space', () => {
    renderAnalysis();
    expect(screen.getByTestId('analysis-movelist-card')).toBeTruthy();
    expect(screen.queryByTestId('analysis-eval-chart')).toBeNull();
  });

  it('AC-4: an unanalyzed game has no chart, a pending one shows the Analyzing state in its slot', () => {
    const unanalyzed = {
      analysis_state: 'no_engine_analysis' as const,
      severity_counts: null,
      chips: [],
      eval_series: null,
      flaw_markers: null,
      phase_transitions: null,
      moves: ['e4', 'e5'],
    };
    libraryGameState.data = buildGame({ ...unanalyzed, active_eval_status: null });
    renderAnalysis('/analysis?game_id=1');
    expect(screen.queryByTestId('analysis-eval-chart')).toBeNull();
    cleanup();

    libraryGameState.data = buildGame({ ...unanalyzed, active_eval_status: 'pending' });
    renderAnalysis('/analysis?game_id=1');
    const slot = within(screen.getByTestId('analysis-eval-chart')).getByTestId('analysis-eval-chart-pending');
    expect(within(slot).getByTestId('analyzing-1')).toBeTruthy();
    // The heights of the chart's plot and slider, so nothing moves when the chart lands.
    const reserved = Array.from(slot.children).map((el) => el.className);
    expect(reserved.slice(0, 2)).toEqual(['h-[64px]', EVAL_CHART_SLIDER_HEIGHT_CLASS]);
  });

  it('D-11: the Stats tab holds the accuracy table and the Missed/Allowed/Context chips', () => {
    libraryGameState.data = buildGame({ chips: ['lucky'] });
    renderAnalysis('/analysis?game_id=1');
    openAnalysisTab('stats');
    const stats = screen.getByRole('tabpanel');
    // section="panel": both blocks in one panel, like the Library game card.
    const panel = within(stats).getByTestId('analysis-tags-panel');
    expect(within(panel).getByTestId('move-stats-accuracy-white-1')).toBeTruthy();
    expect(within(panel).getByTestId('analysis-tags-block-1')).toBeTruthy();
    expect(within(panel).getByTestId('context-column-1')).toBeTruthy();
  });

  // Mutation-proof coverage: useBoardStageSize's measured board width is otherwise
  // indistinguishable from a hardcoded 0 in every OTHER test in this file (jsdom has no
  // layout). Stub the measured boxes so the board's pixel size proves the measurement path:
  // from lg the board takes the row less the panel's 360px minimum (D-08), and the height
  // left on screen.
  describe('board size from the measured boxes (D-08)', () => {
    let widthSpy: ReturnType<typeof vi.spyOn>;
    let heightSpy: ReturnType<typeof vi.spyOn>;
    const stubBoxes = (width: number, height: number): void => {
      widthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(width);
      heightSpy = vi.spyOn(Element.prototype, 'clientHeight', 'get').mockReturnValue(height);
    };
    afterEach(() => {
      widthSpy.mockRestore();
      heightSpy.mockRestore();
    });

    it('width-bound: 800 - 16 gap - 360 panel minimum - 56 eval bars = 368', () => {
      stubBoxes(800, 700);
      renderAnalysis();
      const board = screen.getByTestId('analysis-board');
      expect(board.style.width).toBe('368px');
      expect(board.style.height).toBe('368px');
      expect(screen.getByTestId('analysis-two-column').style.gridTemplateColumns).toBe(
        '424px minmax(360px, 560px)',
      );
    });

    it('height-bound: the board fills the 700px left on screen, the panel fills the same height (no Feedback-button clearance since the nav item)', () => {
      stubBoxes(2000, 700);
      renderAnalysis();
      expect(screen.getByTestId('analysis-board').style.width).toBe('700px');
      expect(screen.getByTestId('analysis-right-panel').style.height).toBe('700px');
    });

    it('a very large screen stops at the 960px desktop ceiling', () => {
      stubBoxes(3000, 1500);
      renderAnalysis();
      expect(screen.getByTestId('analysis-board').style.width).toBe('960px');
    });
  });
});

// Free-play `?orientation=` auto-flip. Board squares
// only render once ChessBoard measures a nonzero width (jsdom performs no
// real layout) — mirrors the Gem-moves block's own clientWidth stub below.
//
// Empirically pinned (once, via a throwaway dump): in the
// UNFLIPPED (white-oriented) default, react-chessboard v5's own squareRenderer
// emits square-a8 BEFORE square-a1 in DOM order (black's back rank first).
// So the orientation-independent assertion is: white-oriented => a8 precedes
// a1 in the DOM (a1BeforeA8 === false); black-oriented (flipped) => a1
// precedes a8 (a1BeforeA8 === true).
describe('Board auto-orientation', () => {
  let clientWidthSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);
  });

  afterEach(() => {
    clientWidthSpy.mockRestore();
  });

  function a1BeforeA8(): boolean {
    const a1 = screen.getByTestId('square-a1');
    const a8 = screen.getByTestId('square-a8');
    return (a1.compareDocumentPosition(a8) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
  }

  it('?line=…&orientation=black renders the board BLACK-oriented', () => {
    renderAnalysis('/analysis?line=e2e4,e7e5&orientation=black');

    expect(a1BeforeA8()).toBe(true);
  });

  it('?line=…&orientation=white renders the board WHITE-oriented', () => {
    renderAnalysis('/analysis?line=e2e4,e7e5&orientation=white');

    expect(a1BeforeA8()).toBe(false);
  });

  it('?line=… with NO orientation param still renders WHITE-oriented (no Openings regression)', () => {
    renderAnalysis('/analysis?line=e2e4,e7e5');

    expect(a1BeforeA8()).toBe(false);
  });

  it('a malformed ?orientation= value does not throw and renders WHITE-oriented', () => {
    expect(() => {
      renderAnalysis('/analysis?line=e2e4&orientation=sideways');
    }).not.toThrow();

    expect(a1BeforeA8()).toBe(false);
  });

  it("game mode's existing auto-flip from gameData.user_color is unchanged", () => {
    libraryGameState.data = buildGame({ user_color: 'black' });

    renderAnalysis('/analysis?game_id=1');

    expect(a1BeforeA8()).toBe(true);
  });
});

// Gem-move detection wiring. Real navigation (board
// clicks + move-list clicks) drives useAnalysisBoard for real (it is NOT mocked),
// so these are genuine integration tests of the parent-position caches
// (maiaCurveByFen/gradeSummaryByFen), the gemCandidate memo, and the gemByNode
// sticky cache — not just unit coverage of classifyGem itself (that lives in
// gemMove.test.ts).
describe('Gem moves', () => {
  // Board squares only render once ChessBoard measures a nonzero width (jsdom
  // performs no real layout) — mirrors the sf-0 arrow test's own clientWidth stub
  // above, scoped per-test here since every test in this block needs it.
  let clientWidthSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);
  });

  afterEach(() => {
    clientWidthSpy.mockRestore();
  });

  // Click-to-click move (CLAUDE.md board convention: two clicks, source then
  // target) — bubbles through react-chessboard's own square wrapper onClick.
  function playMove(from: string, to: string): void {
    fireEvent.click(screen.getByTestId(`square-${from}`));
    fireEvent.click(screen.getByTestId(`square-${to}`));
  }

  // Seeds a qualifying gem at the CURRENT (parent) position: `bestSan` beats
  // `otherSan` by a huge expected-score gap (0.50, far above MISTAKE_DROP=0.1)
  // and is rare for the mover at the given rung(s) (<= GEM_MAIA_MAX_PROB=0.1).
  // `evalCp` is WHITE-POV (evalToExpectedScore's own convention) — `mover`
  // flips the sign so `bestSan` reads as the mover's best move regardless of
  // color (a Black gem needs a NEGATIVE cp to read as good for Black).
  function seedGemGrading(
    bestSan: string,
    otherSan: string,
    options: {
      mover?: 'white' | 'black';
      perElo?: { elo: number; moveProbabilities: Record<string, number> }[];
    } = {},
  ): void {
    const { mover = 'white', perElo } = options;
    const sign = mover === 'white' ? 1 : -1;
    gradingState.gradeMap = new Map([
      [bestSan, { evalCp: 300 * sign, evalMate: null, depth: 10 }],
      [otherSan, { evalCp: -300 * sign, evalMate: null, depth: 10 }],
    ]);
    maiaState.perElo = perElo ?? [
      { elo: 1500, moveProbabilities: { [bestSan]: 0.01, [otherSan]: 0.99 } },
    ];
  }

  // Forces a re-render without touching chess position, so the FEN-keyed caches
  // re-read already-mutated mock state (gradingState/maiaState) at the position
  // that is STILL current — mirrors the "Grading run gating" describe block's own
  // toggle-forcing pattern above (mutating the mutable mock objects alone does not
  // trigger a React re-render).
  function forceRerenderAtCurrentPosition(): void {
    openAnalysisTab('human');
    toggleEngine('maia');
    toggleEngine('maia');
    openAnalysisTab('moves');
  }

  // The violet gem SquareMarker renders as a MAIA_ACCENT-filled circle inside the
  // board's arrow-overlay SVG (boardMarkers.tsx's SquareMarkerBadge gem branch).
  function boardGemMarkerPresent(): boolean {
    const overlay = document.querySelector('[data-testid="arrow-overlay"]');
    return overlay?.querySelector(`circle[fill="${MAIA_ACCENT}"]`) != null;
  }

  // The move-list GemIcon renders the SAME MAIA_ACCENT-filled circle (GemIcon.tsx),
  // scoped to the desktop move list so it never matches the board's own marker.
  function moveListGemIconPresent(): boolean {
    const tree = screen.getByTestId('variation-tree-desktop');
    return tree.querySelector(`circle[fill="${MAIA_ACCENT}"]`) != null;
  }

  // The blue "great" SquareMarker renders as a
  // GREAT_ACCENT-filled circle inside the board's arrow-overlay SVG
  // (boardMarkers.tsx's SquareMarkerBadge great branch) — mirrors
  // boardGemMarkerPresent exactly, one hue apart.
  function boardGreatMarkerPresent(): boolean {
    const overlay = document.querySelector('[data-testid="arrow-overlay"]');
    return overlay?.querySelector(`circle[fill="${GREAT_ACCENT}"]`) != null;
  }

  // The move-list GreatMoveIcon renders the SAME GREAT_ACCENT-filled circle
  // (GreatMoveIcon.tsx), scoped to the desktop move list — mirrors
  // moveListGemIconPresent.
  function moveListGreatIconPresent(): boolean {
    const tree = screen.getByTestId('variation-tree-desktop');
    return tree.querySelector(`circle[fill="${GREAT_ACCENT}"]`) != null;
  }

  it('classifies a freely-played WHITE move as a gem, painting the violet board marker (white move, free node, squareMarkers assembly)', () => {
    seedGemGrading('Nf3', 'd4');

    renderAnalysis();
    playMove('g1', 'f3');

    expect(boardGemMarkerPresent()).toBe(true);
    expect(moveListGemIconPresent()).toBe(true);
  });

  it('LOAD-BEARING: an 11-rung coarse curve at the PARENT position is never written into maiaCurveByFen, so the same move never classifies as a gem', () => {
    seedGemGrading('Nf3', 'd4');
    // Simulate the coarse-only shape: perElo is non-empty (would have passed
    // the retired `perElo.length === 0` proxy) but isLadderComplete is false.
    maiaState.isLadderComplete = false;

    renderAnalysis();
    playMove('g1', 'f3');

    expect(boardGemMarkerPresent()).toBe(false);
    expect(moveListGemIconPresent()).toBe(false);
  });

  it('move-list gem badge popover explains the rule and cites the ELO + Maia probability (follow-on)', async () => {
    // Seeded at elo 1500 with Nf3 at 1% probability (see seedGemGrading default).
    seedGemGrading('Nf3', 'd4');

    renderAnalysis();
    playMove('g1', 'f3');
    expect(moveListGemIconPresent()).toBe(true);

    // Open the popover on the desktop move-list gem badge (Radix toggles on click).
    const tree = screen.getByTestId('variation-tree-desktop');
    fireEvent.click(within(tree).getByTestId('gem-move-popover'));

    // Content is portaled to document.body — the heading (free play = the user's
    // own move), the rule line, plus the ELO + probability.
    // (getByText/findByText throw when absent, so a non-throwing return IS the assertion.)
    expect(await screen.findByText(/Nice, you found a gem move!/i)).toBeTruthy();
    expect(screen.getByText(/rarely find/i)).toBeTruthy();
    expect(screen.getByText(/At 1500 ELO/)).toBeTruthy();
    expect(screen.getByText(/1% chance of being played/)).toBeTruthy();
  });

  it('gem popover heading names the opponent when the opponent played the gem (unanalyzed-game fallback path — no eval_series)', async () => {
    // A game-mode fixture with
    // eval_series present now routes through the STORED tier instead (see
    // the "Stored gem/great consumption" describe block below), which never
    // calls seedGemGrading/classifyGem. This test keeps proving the
    // live-at-cursor byOpponent framing still works for the ONE game-mode
    // case that genuinely has no stored row to consult: an UNANALYZED game
    // (eval_series: null) — the documented fallback scenario. Parent =
    // after 1. e4 e5 (White to move); Nf3 (ply 2) is a WHITE move, so with
    // user_color=black the gem was played by the OPPONENT.
    libraryGameState.data = buildGame({
      moves: ['e4', 'e5', 'Nf3'],
      flaw_markers: null,
      eval_series: null,
      phase_transitions: null,
      user_color: 'black',
    });
    seedGemGrading('Nf3', 'Bc4');

    renderAnalysis('/analysis?game_id=1&ply=1');
    fireEvent.click(
      within(screen.getByTestId('variation-tree-desktop')).getByRole('button', { name: /Nf3/ }),
    );
    expect(moveListGemIconPresent()).toBe(true);

    const tree = screen.getByTestId('variation-tree-desktop');
    fireEvent.click(within(tree).getByTestId('gem-move-popover'));

    expect(await screen.findByText(/Your opponent found a gem move!/i)).toBeTruthy();
    expect(screen.getByText(/At 1500 ELO/)).toBeTruthy();
  });

  it('classifies a freely-played BLACK move as a gem (both colors)', () => {
    // A throwaway White move (1. Nc3) reaches a Black-to-move parent position —
    // its own grading/Maia data is irrelevant to the assertion below.
    gradingState.gradeMap = new Map([['Nc3', { evalCp: 0, evalMate: null, depth: 10 }]]);
    maiaState.perElo = [{ elo: 1500, moveProbabilities: { Nc3: 0.5 } }];

    renderAnalysis();
    playMove('b1', 'c3');

    // Seed the gem setup for the NEW (Black-to-move) parent position, then force a
    // re-render so the FEN-keyed caches pick it up while it is still current
    // (the cache must be populated WHILE the parent is current).
    seedGemGrading('Nf6', 'h6', { mover: 'black' });
    forceRerenderAtCurrentPosition();

    playMove('g8', 'f6');

    expect(boardGemMarkerPresent()).toBe(true);
  });

  it('classifies a gem on a MAINLINE game node reached via the move list (mainline coverage, unanalyzed-game fallback path)', () => {
    // An ANALYZED game's mainline gem now
    // comes from the stored tier (see the "Stored gem/great consumption"
    // describe block below) — this test keeps the original coverage
    // ("gemActive has no isGameMode/isOnMainLine exclusion") alive for the
    // one game-mode mainline scenario that still legitimately falls back to
    // live detection: an UNANALYZED game (no eval_series/stored rows yet).
    libraryGameState.data = buildGame({
      moves: ['e4', 'e5', 'Nf3'],
      flaw_markers: null,
      eval_series: null,
      phase_transitions: null,
    });
    // Parent position = after 1. e4 e5 (White to move) — landing directly at
    // mainLine[1] (?ply=1) so the caches populate for THIS exact FEN on mount,
    // before navigating to mainLine[2] (Nf3).
    seedGemGrading('Nf3', 'Bc4');

    renderAnalysis('/analysis?game_id=1&ply=1');
    fireEvent.click(
      within(screen.getByTestId('variation-tree-desktop')).getByRole('button', { name: /Nf3/ }),
    );

    expect(boardGemMarkerPresent()).toBe(true);
  });

  // The STORED gem/great consumption
  // proof, nested here to reuse this describe block's clientWidthSpy/helper
  // functions (boardGemMarkerPresent, moveListGemIconPresent, etc.). An
  // analyzed game's mainline now renders gem/great directly from
  // EvalPoint.best_move_tier/maia_prob: no seedGemGrading, no maiaState
  // wiring, no live Maia/Stockfish call of any kind — the counterpart to
  // every OTHER test in this outer describe, which covers the live-engine
  // fallback (off-mainline / unanalyzed games) instead.
  describe('Stored gem/great consumption', () => {
  // A minimal 3-ply analyzed game (e4 e5 Nf3), overriding the ply-2 EvalPoint
  // with a stored tier. `bestMove` defaults to the UCI of the actually-played
  // Nf3 (g1f3) — classify_best_move only ever stores a row for a ply where
  // the played move equals the engine's own best move.
  function buildAnalyzedGame(
    ply2Overrides: { best_move_tier: 'gem' | 'great' | null; maia_prob: number | null },
    gameOverrides: Partial<GameFlawCard> = {},
  ): GameFlawCard {
    return buildGame({
      moves: ['e4', 'e5', 'Nf3'],
      flaw_markers: [],
      opening_ply_count: 0,
      eval_series: [
        {
          ply: 0,
          es: 0.5,
          eval_cp: 20,
          eval_mate: null,
          clock_seconds: null,
          move_seconds: null,
          best_move: null,
          best_move_tier: null,
          maia_prob: null,
        } as EvalPoint,
        {
          ply: 1,
          es: 0.5,
          eval_cp: 20,
          eval_mate: null,
          clock_seconds: null,
          move_seconds: null,
          best_move: null,
          best_move_tier: null,
          maia_prob: null,
        } as EvalPoint,
        {
          ply: 2,
          es: 0.7,
          eval_cp: 300,
          eval_mate: null,
          clock_seconds: null,
          move_seconds: null,
          best_move: 'g1f3',
          ...ply2Overrides,
        } as EvalPoint,
      ],
      ...gameOverrides,
    });
  }

  it('renders the stored GEM badge on the board and move list, with no live grading/Maia call (proves the marker is sourced from stored data)', () => {
    libraryGameState.data = buildAnalyzedGame({ best_move_tier: 'gem', maia_prob: 0.01 });

    renderAnalysis('/analysis?game_id=1&ply=1');
    fireEvent.click(
      within(screen.getByTestId('variation-tree-desktop')).getByRole('button', { name: /Nf3/ }),
    );

    expect(boardGemMarkerPresent()).toBe(true);
    expect(moveListGemIconPresent()).toBe(true);
    // No live compute: seedGemGrading/maiaState were never set for this test
    // (gradingState.gradeMap/maiaState.perElo stay at their module defaults),
    // and the live per-node gem-grading instance never received a real fen.
    expect(lastLiveGemGradingCall()?.fen).toBeNull();
  });

  it('renders the stored GREAT badge (blue "!") on the board and move list, with no live grading/Maia call', () => {
    libraryGameState.data = buildAnalyzedGame({ best_move_tier: 'great', maia_prob: 0.35 });

    renderAnalysis('/analysis?game_id=1&ply=1');
    fireEvent.click(
      within(screen.getByTestId('variation-tree-desktop')).getByRole('button', { name: /Nf3/ }),
    );

    expect(boardGreatMarkerPresent()).toBe(true);
    expect(moveListGreatIconPresent()).toBe(true);
    expect(lastLiveGemGradingCall()?.fen).toBeNull();
  });

  it('a mainline ply with best_move_tier=null renders NO marker and never triggers a live grade (row-absence is authoritative)', () => {
    libraryGameState.data = buildAnalyzedGame({ best_move_tier: null, maia_prob: null });
    // If the stored-null verdict were ever treated as "unknown" instead of
    // "checked, not a gem/great", a live fallback would try to grade this
    // ply — seed data that WOULD classify as a gem if the live path ran, so
    // a regression here fails LOUD instead of silently passing either way.
    seedGemGrading('Nf3', 'Bc4');

    renderAnalysis('/analysis?game_id=1&ply=1');
    fireEvent.click(
      within(screen.getByTestId('variation-tree-desktop')).getByRole('button', { name: /Nf3/ }),
    );

    expect(boardGemMarkerPresent()).toBe(false);
    expect(boardGreatMarkerPresent()).toBe(false);
    expect(moveListGemIconPresent()).toBe(false);
    expect(moveListGreatIconPresent()).toBe(false);
    // The live fallback must never have been consulted for this ply either.
    expect(lastLiveGemGradingCall()?.fen).toBeNull();
  });

  it("the popover shows the stored maia_prob stat and the OPPONENT'S heading when the opponent played the stored gem", async () => {
    // The analyzed board INTENTIONALLY shows BOTH players' stored gems/greats
    // (a deliberate feature): the board is a study surface, distinct
    // from the user-only badges/eval-chart dots/cycling. Nf3 (ply 2) is a WHITE
    // move; user_color=black makes it the OPPONENT'S, so the popover names the opponent.
    libraryGameState.data = buildAnalyzedGame(
      { best_move_tier: 'gem', maia_prob: 0.01 },
      { user_color: 'black' },
    );

    renderAnalysis('/analysis?game_id=1&ply=1');
    fireEvent.click(
      within(screen.getByTestId('variation-tree-desktop')).getByRole('button', { name: /Nf3/ }),
    );
    expect(moveListGemIconPresent()).toBe(true);

    const tree = screen.getByTestId('variation-tree-desktop');
    fireEvent.click(within(tree).getByTestId('gem-move-popover'));

    expect(await screen.findByText(/Your opponent found a gem move!/i)).toBeTruthy();
    expect(screen.getByText(/At 1500 ELO/)).toBeTruthy();
    expect(screen.getByText(/1% chance of being played/)).toBeTruthy();
  });
  });

  // Remaining "Gem moves" live-fallback coverage
  // continues below — mostly free-play renderAnalysis()
  // (no game_id, never a stored tier). The severity-precedence test below still
  // uses a game-mode fixture with no `best_move_tier` set, so the stored gate ALSO suppresses
  // its gem badge now (in addition to the severity-precedence rule it was
  // written to prove) — its "no gem badge" assertions still hold, though the
  // isolation of "severity alone suppresses it" is weaker than before; the
  // dedicated stored-vs-severity precedence is proven directly in
  // boardMarkers.test.tsx / VariationTree, not required to be re-proven here.
  it('a backend severity badge on the same square suppresses the board gem — one square never renders two badges', () => {
    // Same mainline setup as the mainline-gem test above, but the played move (Nf3,
    // ply 2) ALSO carries a backend-precomputed severity marker. The backend
    // (server Stockfish) and the live WASM pass legitimately diverge (eval
    // non-determinism), so both pipelines can flag the same square — the
    // severity badge wins and the gem yields.
    libraryGameState.data = buildGame({
      moves: ['e4', 'e5', 'Nf3'],
      flaw_markers: [
        {
          ply: 2,
          severity: 'mistake',
          tags: [],
          is_user: true,
          move_san: 'Nf3',
          allowed_tactic_motif: null,
          allowed_tactic_confidence: null,
          allowed_tactic_depth: null,
          missed_tactic_motif: null,
          missed_tactic_confidence: null,
          missed_tactic_depth: null,
        },
      ],
    });
    seedGemGrading('Nf3', 'Bc4');

    renderAnalysis('/analysis?game_id=1&ply=1');
    fireEvent.click(
      within(screen.getByTestId('variation-tree-desktop')).getByRole('button', { name: /Nf3/ }),
    );

    // The backend severity glyph ("?") renders on the board; the violet gem
    // circle must NOT stack on top of it.
    const overlay = document.querySelector('[data-testid="arrow-overlay"]');
    expect(overlay?.textContent).toContain('?');
    expect(boardGemMarkerPresent()).toBe(false);
    // Same rule in the move list: the severity icon wins,
    // the gem icon must not render for that move either.
    expect(moveListGemIconPresent()).toBe(false);
  });

  it('sticky: the move-list gem badge persists after navigating away and back', () => {
    seedGemGrading('Nf3', 'd4');

    renderAnalysis();
    playMove('g1', 'f3');
    expect(moveListGemIconPresent()).toBe(true);

    // Navigate away: a further (non-gem) reply moves currentNodeId off the gem
    // node entirely.
    playMove('e7', 'e5');
    expect(boardGemMarkerPresent()).toBe(false);

    // Navigate back to the gem node via the move list — gemByNode's sticky entry
    // (not a live re-derivation, since the mover's OWN parent-position data is
    // unrelated to the current position now) must still paint the badge.
    fireEvent.click(
      within(screen.getByTestId('variation-tree-desktop')).getByRole('button', { name: /Nf3/ }),
    );

    expect(moveListGemIconPresent()).toBe(true);
    expect(boardGemMarkerPresent()).toBe(true);
  });

  it('an in-flight (still-streaming) grading pass never seeds the gem cache — no gem badge latches from partial data', () => {
    // Identical qualifying setup to the white-move test above, EXCEPT the
    // grading run is still streaming (isGrading=true) — the mid-stream summary
    // must not be cached, so no gem can classify (completeness
    // gate; the one-way gemByNode latch would otherwise persist a false gem).
    seedGemGrading('Nf3', 'd4');
    gradingState.isGrading = true;

    renderAnalysis();
    playMove('g1', 'f3');

    expect(boardGemMarkerPresent()).toBe(false);
    expect(moveListGemIconPresent()).toBe(false);
  });

  it('gem resolution is a one-way sticky latch across ELO-slider moves — board and move-list badges both persist once resolved', () => {
    // Two rungs at the SAME (parent) position: rare at 1500 (qualifies C1), common
    // at 2600 (would fail C1 for a fresh node). C2 (the parent grade) is untouched
    // by the ELO change. Once the node is RESOLVED as a gem it is a
    // one-way latch: raising the ELO does not un-mark it. The board now reads the
    // SAME sticky gemByNode resolution the move list does, so the two can never
    // disagree, and the popover discloses the detection ELO.
    seedGemGrading('Nf3', 'd4', {
      perElo: [
        { elo: 1500, moveProbabilities: { Nf3: 0.01, d4: 0.99 } },
        { elo: 2600, moveProbabilities: { Nf3: 0.5, d4: 0.5 } },
      ],
    });

    renderAnalysis();
    playMove('g1', 'f3');
    expect(boardGemMarkerPresent()).toBe(true);
    expect(moveListGemIconPresent()).toBe(true);

    // Move the ELO slider to the ladder max (2600) — Radix's End key clamps to it
    // (mirrors EloSelector.test.tsx's own Home-key clamp-to-min precedent).
    openAnalysisTab('human');
    const eloThumb = within(screen.getByTestId('analysis-elo-selector')).getByRole('slider');
    eloThumb.focus();
    fireEvent.keyDown(eloThumb, { key: 'End' });
    // The move list is on the Moves tab (Phase 267: the slider sits on the Maia tab).
    openAnalysisTab('moves');

    // Both badges persist — the resolution is a one-way sticky latch; the
    // board no longer re-derives C1 live (it tracks gemByNode, not a live memo).
    expect(boardGemMarkerPresent()).toBe(true);
    expect(moveListGemIconPresent()).toBe(true);
  });

  it('the ELO slider does not change an already-resolved gem\'s stamped rung', async () => {
    // Free play, default pinned rung (no gameData/profile) is 1500 — matches
    // seedGemGrading's default single rung below.
    seedGemGrading('Nf3', 'd4');

    renderAnalysis();
    playMove('g1', 'f3');
    expect(moveListGemIconPresent()).toBe(true);

    // Move the ELO slider to the ladder max (2600):
    // this used to re-derive the gem's rung (nearestByElo against the live
    // selectedElo); it must now do nothing to an already-resolved gem's rung.
    openAnalysisTab('human');
    const eloThumb = within(screen.getByTestId('analysis-elo-selector')).getByRole('slider');
    eloThumb.focus();
    fireEvent.keyDown(eloThumb, { key: 'End' });
    // The move list is on the Moves tab (Phase 267: the slider sits on the Maia tab).
    openAnalysisTab('moves');

    // The badge survives the slider change (existing sticky-latch
    // guarantee)...
    expect(moveListGemIconPresent()).toBe(true);

    // ...and its STAMPED rung is unchanged — still 1500 (pinned to the
    // mover's own rating-at-game-time, never the live selectedElo).
    const tree = screen.getByTestId('variation-tree-desktop');
    fireEvent.click(within(tree).getByTestId('gem-move-popover'));
    expect(await screen.findByText(/At 1500 ELO/)).toBeTruthy();
    expect(screen.queryByText(/At 2600 ELO/)).toBeNull();
  });
});

// A book ply that ALSO carries an inaccuracy-severity
// flaw must still render its book marker in the variation tree. The move list's
// resolveMarkerIcon only draws a glyph for blunder/mistake severities (no
// inaccuracy glyph there, unlike the board's `!?`), so the book fold must not
// defer to an inaccuracy-only entry — otherwise the ply renders NOTHING. This is
// a page-level test on purpose: the render side (resolveMarkerIcon) was already
// correct; the bug was the moveListMarkers fold guard suppressing book:true.
describe('Book marker on an inaccuracy-severity ply', () => {
  it('an inaccuracy-severity book ply still renders the BookIcon in the move list', () => {
    // ply 0 (e4) is the ONLY book ply (opening_ply_count=1) AND carries an
    // inaccuracy with a missed motif — so flawMarkerByNodeId creates a
    // severity:'inaccuracy' entry (line 1289: motif OR blunder/mistake).
    // Inaccuracy draws no move-list glyph, so without the fix the book fold
    // defers to it and the ply is blank — and since it is the sole book ply, the
    // "Opening theory" title vanishes entirely (a clean second book ply would mask
    // the bug by always rendering its own book badge).
    libraryGameState.data = buildGame({
      moves: ['e4', 'e5'],
      opening_ply_count: 1,
      flaw_markers: [
        {
          ply: 0,
          severity: 'inaccuracy',
          tags: [],
          is_user: true,
          move_san: 'e4',
          allowed_tactic_motif: null,
          allowed_tactic_confidence: null,
          allowed_tactic_depth: null,
          missed_tactic_motif: 'fork',
          missed_tactic_confidence: 0.9,
          missed_tactic_depth: 12,
        },
      ],
    });

    renderAnalysis('/analysis?game_id=1');

    // BookIcon renders an aria-hidden SVG carrying the "Opening theory" title
    // (same detection as VariationTree unit test 16). With the pre-fix guard this
    // title is absent — the inaccuracy entry suppressed the book badge and no
    // severity glyph exists for inaccuracy, so the marker slot rendered nothing.
    const desktopTree = screen.getByTestId('variation-tree-desktop');
    const titles = Array.from(desktopTree.querySelectorAll('title')).map((t) => t.textContent);
    expect(titles).toContain('Opening theory');
  });
});

// The move list used to suppress the opponent's tactic tags (is_user gate in
// useAnalysisGemMarkers); they now show for both colors.
describe('Opponent tactic tags in the move list', () => {
  it("renders the opponent flaw's missed and allowed tactic chips", () => {
    libraryGameState.data = buildGame({
      moves: ['e4', 'e5'],
      flaw_markers: [
        {
          ply: 1,
          severity: 'blunder',
          tags: [],
          is_user: false,
          move_san: 'e5',
          allowed_tactic_motif: 'pin',
          allowed_tactic_confidence: 0.9,
          allowed_tactic_depth: 1,
          missed_tactic_motif: 'fork',
          missed_tactic_confidence: 0.9,
          missed_tactic_depth: 0,
        },
      ],
    });

    renderAnalysis('/analysis?game_id=1');

    const desktopTree = screen.getByTestId('variation-tree-desktop');
    expect(desktopTree.querySelector('[data-testid^="flaw-inline-tag-missed-"]')).not.toBeNull();
    expect(desktopTree.querySelector('[data-testid^="flaw-inline-tag-allowed-"]')).not.toBeNull();
  });

  // UAT: only one tactic line is open at a time; opening a chip closes the previous line.
  it('opening a second tactic chip closes the previously opened line', () => {
    const base = buildExplainGame();
    libraryGameState.data = {
      ...base,
      flaw_markers: [
        { ...explainMarker(2, 'Qh5', true, 'blunder'), missed_tactic_motif: 'fork', missed_tactic_confidence: 0.9, missed_tactic_depth: 1 },
        { ...explainMarker(3, 'Nc6', false, 'mistake'), allowed_tactic_motif: 'pin', allowed_tactic_confidence: 0.9, allowed_tactic_depth: 1 },
      ],
    };
    tacticLinesByPly.set(2, tacticLinesFixture({ missed_moves: ['Nf3', 'Nc6'], missed_motif: 'fork', missed_depth: 1 }));
    tacticLinesByPly.set(
      3,
      tacticLinesFixture({ allowed_moves: ['Nc6', 'Bc4'], allowed_motif: 'pin', allowed_depth: 1, flaw_ply: 3, flaw_severity: 'mistake' }),
    );
    renderAnalysis('/analysis?game_id=1');

    const tree = (): HTMLElement => screen.getByTestId('variation-tree-desktop');
    const chip = (orientation: 'missed' | 'allowed'): HTMLElement =>
      tree().querySelector(`[data-testid^="flaw-inline-tag-${orientation}-"]`) as HTMLElement;

    fireEvent.click(chip('missed'));
    expect(within(tree()).queryAllByText('Nf3')).toHaveLength(1);

    fireEvent.click(chip('allowed'));
    expect(within(tree()).queryAllByText('Bc4')).toHaveLength(1);
    expect(within(tree()).queryAllByText('Nf3')).toHaveLength(0);
    expect(chip('missed').getAttribute('aria-label')).toContain('Click to expand');
    expect(chip('allowed').getAttribute('aria-label')).toContain('Click to collapse');
  });
});

// Live-polling analysis board with an in-place
// pending pill. useLibraryGame itself is mocked (see the module mock above),
// so these tests drive the pill/moves/no-remount behaviors by mutating the
// mutable libraryGameState.data between renders and forcing a re-render, the
// same pattern the "Grading run gating" and Gem-moves blocks above use.
describe('Live-polling analysis board with an in-place pending pill', () => {
  let clientWidthSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);
  });

  afterEach(() => {
    clientWidthSpy.mockRestore();
  });

  // Forces a re-render without touching the chess position, so the mock's
  // already-mutated libraryGameState.data is re-read on the next render
  // (mirrors the Gem-moves block's forceRerenderAtCurrentPosition).
  function forceRerender(): void {
    openAnalysisTab('human');
    toggleEngine('maia');
    toggleEngine('maia');
    openAnalysisTab('moves');
  }

  function playMove(from: string, to: string): void {
    fireEvent.click(screen.getByTestId(`square-${from}`));
    fireEvent.click(screen.getByTestId(`square-${to}`));
  }

  it("shows the Pending… pill and a navigable move list for an unanalyzed game-mode card with active_eval_status='pending'", () => {
    libraryGameState.data = buildGame({
      analysis_state: 'no_engine_analysis',
      severity_counts: null,
      chips: [],
      eval_series: null,
      flaw_markers: null,
      phase_transitions: null,
      moves: ['e4', 'e5'],
      active_eval_status: 'pending',
    });

    renderAnalysis('/analysis?game_id=1');

    expect(screen.getByTestId('analyzing-1').textContent).toContain('Pending');
    // Move list renders from gameData.moves — imported-unanalyzed
    // dead end no longer shows an empty board.
    expect(screen.getAllByText('e5').length).toBeGreaterThan(0);
    // No real eval chart (slider) yet — the pill occupies the chart's slot instead.
    expect(screen.queryByTestId('analysis-eval-chart-slider')).toBeNull();
  });

  it("shows the Analyzing… pill when active_eval_status='leased'", () => {
    libraryGameState.data = buildGame({
      analysis_state: 'no_engine_analysis',
      severity_counts: null,
      chips: [],
      eval_series: null,
      flaw_markers: null,
      phase_transitions: null,
      moves: ['e4', 'e5'],
      active_eval_status: 'leased',
    });

    renderAnalysis('/analysis?game_id=1');

    expect(screen.getByTestId('analyzing-1').textContent).toContain('Analyzing');
  });

  it('renders no pill and no Analyze button when active_eval_status is null (unanalyzed, unqueued) — never dispatches sweep work', () => {
    libraryGameState.data = buildGame({
      analysis_state: 'no_engine_analysis',
      severity_counts: null,
      chips: [],
      eval_series: null,
      flaw_markers: null,
      phase_transitions: null,
      moves: ['e4', 'e5'],
      active_eval_status: null,
    });

    renderAnalysis('/analysis?game_id=1');

    expect(screen.queryByTestId('analyzing-1')).toBeNull();
    // The Library-page "Analyze" pill lives on a different page/component
    // (NoAnalysisState.tsx) — never rendered on /analysis itself, so this is a
    // no-op assertion here by construction; kept for parity with the pre-172
    // version of this test rather than removed.
    expect(screen.queryByTestId('btn-analyze-game-1')).toBeNull();
    // No eval data => no free prefilter =>
    // the sweep's own dedicated instances never enable, regardless of how long
    // the page stays mounted — this stays the lazy per-node path, untouched.
    expect(lastSweepMaiaCall()?.enabled).toBe(false);
    expect(lastSweepGradingCall()?.enabled).toBe(false);
  });

  it('Reset to start goes to the starting position (ply 0), not the first move, and keeps the tree and sidelines', () => {
    libraryGameState.data = buildGame({ moves: ['e4', 'e5'] });
    renderAnalysis('/analysis?game_id=1');
    const desktopTree = () => screen.getByTestId('variation-tree-desktop');
    // A sideline after 1. e4: c5 instead of e5 (node 2).
    fireEvent.click(within(desktopTree()).getByTestId('variation-node-0'));
    playMove('c7', 'c5');
    expect(within(desktopTree()).getByTestId('variation-node-2').getAttribute('aria-current')).toBe('step');

    fireEvent.click(screen.getByTestId('board-btn-reset'));

    // Root: no move is current, Reset/Back disable, and the main line and the sideline are kept.
    expect(within(desktopTree()).queryAllByText(/./, { selector: '[aria-current="step"]' })).toHaveLength(0);
    expect(screen.getByTestId('board-btn-reset')).toHaveProperty('disabled', true);
    expect(screen.getByTestId('board-btn-back')).toHaveProperty('disabled', true);
    expect(within(desktopTree()).getByTestId('variation-node-1')).toBeTruthy();
    expect(within(desktopTree()).getByTestId('variation-node-2')).toBeTruthy();
  });

  it('More menu "Open on lichess": the shown main-line position, the branch point on a sideline, the start at the root, the board\'s orientation', () => {
    libraryGameState.data = buildGame({
      platform: 'lichess',
      platform_url: 'https://lichess.org/abcd1234',
      moves: ['e4', 'e5', 'Nf3'],
    });
    renderAnalysis('/analysis?game_id=1');
    const desktopTree = () => screen.getByTestId('variation-tree-desktop');
    const more = () => screen.getAllByTestId('analysis-btn-more')[0]!;
    // Radix menus open on Enter, never on a bare click; Escape closes it again.
    const openMore = (): void => {
      fireEvent.keyDown(more(), { key: 'Enter' });
    };
    const platformHref = (): string | null => {
      openMore();
      const href = screen.getByTestId('analysis-menu-open-on-platform').getAttribute('href');
      fireEvent.keyDown(screen.getByTestId('analysis-more-menu'), { key: 'Escape' });
      return href;
    };

    // 1... e5 (node 1) is the position after 2 half-moves.
    fireEvent.click(within(desktopTree()).getByTestId('variation-node-1'));
    expect(platformHref()).toBe('https://lichess.org/abcd1234#2');

    // A two-move sideline off 1. e4 (1... c5 2. Nf3): still the position after 1. e4.
    fireEvent.click(within(desktopTree()).getByTestId('variation-node-0'));
    playMove('c7', 'c5');
    playMove('g1', 'f3');
    expect(within(desktopTree()).getByTestId('variation-node-4').getAttribute('aria-current')).toBe('step');
    expect(platformHref()).toBe('https://lichess.org/abcd1234#1');

    // The root is the starting position; a sideline off the root (1. d4) branches from it too.
    fireEvent.click(screen.getByTestId('board-btn-reset'));
    expect(platformHref()).toBe('https://lichess.org/abcd1234#0');
    playMove('d2', 'd4');
    expect(platformHref()).toBe('https://lichess.org/abcd1234#0');

    // The link opens with the side the board currently shows at the bottom.
    openMore();
    fireEvent.click(screen.getByTestId('analysis-menu-flip'));
    expect(platformHref()).toBe('https://lichess.org/abcd1234/black#0');
  });

  it('More menu has no "Open on" item in free play or for a game without a platform link', () => {
    const openMore = (): void => {
      fireEvent.keyDown(screen.getAllByTestId('analysis-btn-more')[0]!, { key: 'Enter' });
    };
    // buildGame's default has platform_url null (and a FlawChess bot game links nowhere).
    libraryGameState.data = buildGame({ moves: ['e4', 'e5'] });
    renderAnalysis('/analysis?game_id=1');
    openMore();
    expect(screen.getByTestId('analysis-menu-flip')).toBeTruthy();
    expect(screen.queryByTestId('analysis-menu-open-on-platform')).toBeNull();
    cleanup();

    libraryGameState.data = undefined;
    renderAnalysis('/analysis');
    openMore();
    expect(screen.getByTestId('analysis-menu-flip')).toBeTruthy();
    expect(screen.queryByTestId('analysis-menu-open-on-platform')).toBeNull();
  });

  it('an open report form keeps its comment when the analysis lands (292 review)', async () => {
    const part = { scored: 0, possible: 3 };
    const review: SparringReviewResponse = {
      pending: 0,
      score: null,
      turns: [
        {
          ply: 2,
          threats: [],
          smaller: [],
          wrong_arrow: null,
          points: part,
          threat: { result: 'false_alarm', correct: false, points: part, hidden: null, no_clear_threat: false },
          critical: null,
          move: null,
          report_reasons: ['not_a_threat', 'other'],
          report: null,
        },
      ],
    };
    vi.spyOn(sparringApi, 'getReview').mockResolvedValue(review);
    const moves = ['e4', 'e5', 'Nf3'];
    libraryGameState.data = buildGame({
      platform: 'flawchess',
      analysis_state: 'no_engine_analysis',
      severity_counts: null,
      chips: [],
      eval_series: null,
      flaw_markers: null,
      phase_transitions: null,
      moves,
      active_eval_status: 'pending',
    });
    // Stepped there, not opened by its chip: Best and Punish may take the strip.
    renderAnalysis('/analysis?game_id=1&ply=1');
    const button = await screen.findByTestId('btn-disagree');
    fireEvent.click(button);
    fireEvent.change(screen.getByTestId('disagree-comment'), { target: { value: 'half written' } });

    libraryGameState.data = buildGame({ platform: 'flawchess', moves });
    forceRerender();
    expect(screen.queryByTestId('analyzing-1')).toBeNull();
    // The strip and its button are new elements, the form is not.
    expect(button.isConnected).toBe(false);
    expect(screen.getByTestId<HTMLTextAreaElement>('disagree-comment').value).toBe('half written');
    fireEvent.click(screen.getByTestId('disagree-btn-cancel'));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByTestId('btn-disagree')));
  });

  it('when the card flips from unanalyzed to analyzed with an IDENTICAL moves array, loadMainLine does not re-fire — the cursor and a user-built sideline survive, and the pill is replaced by the eval chart', () => {
    libraryGameState.data = buildGame({
      analysis_state: 'no_engine_analysis',
      severity_counts: null,
      chips: [],
      eval_series: null,
      flaw_markers: null,
      phase_transitions: null,
      moves: ['e4', 'e5'],
      active_eval_status: 'pending',
    });

    renderAnalysis('/analysis?game_id=1');
    expect(screen.getByTestId('analyzing-1')).toBeTruthy();

    const desktopTree = () => screen.getByTestId('variation-tree-desktop');

    // Navigate the cursor back to node 0 (after 1. e4, Black to move) — off the
    // end of the seeded main line.
    fireEvent.click(within(desktopTree()).getByTestId('variation-node-0'));
    expect(within(desktopTree()).getByTestId('variation-node-0').getAttribute('aria-current')).toBe(
      'step',
    );

    // Play a sideline diverging from the book main line (c5 instead of e5) —
    // forks a new node (id 2, since loadMainLine(['e4','e5']) consumed ids 0/1).
    playMove('c7', 'c5');
    expect(within(desktopTree()).getByTestId('variation-node-2').getAttribute('aria-current')).toBe(
      'step',
    );
    expect(within(desktopTree()).getAllByText('c5').length).toBeGreaterThan(0);

    // The eval job completes: analysis_state flips to 'analyzed' with the SAME
    // moves array (byte-identical to what loadMainLine already seeded).
    libraryGameState.data = buildGame({
      analysis_state: 'analyzed',
      moves: ['e4', 'e5'],
      active_eval_status: null,
    });
    forceRerender();

    // No remount: the sideline node (id 2, "c5") still exists and is still the
    // current node — loadMainLine was NOT called a second time (it would have
    // reset the tree to mainLine's end, wiping the sideline and moving the
    // cursor to node 1).
    expect(within(desktopTree()).getByTestId('variation-node-2').getAttribute('aria-current')).toBe(
      'step',
    );
    expect(within(desktopTree()).getAllByText('c5').length).toBeGreaterThan(0);
    // Pill gone, eval chart present.
    expect(screen.queryByTestId('analyzing-1')).toBeNull();
    expect(screen.getByTestId('analysis-eval-chart-slider')).toBeTruthy();
  });

  it('a bot game opened while tier-1 analysis is still running still never arms the sweep once the evals land — the stored path owns the mainline the instant eval_series exists', async () => {
    libraryGameState.data = buildGame({
      analysis_state: 'no_engine_analysis',
      severity_counts: null,
      chips: [],
      eval_series: null,
      flaw_markers: null,
      phase_transitions: null,
      moves: ['e4', 'e5'],
      active_eval_status: 'leased',
    });

    renderAnalysis('/analysis?game_id=1');

    // Before the transition: no eval data reaches evalChartReady, so the free
    // prefilter has nothing to work with — the sweep's dedicated
    // instances stay disabled the entire time the card is mid-analysis.
    expect(lastSweepMaiaCall()?.enabled).toBe(false);
    expect(lastSweepGradingCall()?.enabled).toBe(false);

    // The eval job completes: eval_series/moves/opening_ply_count arrive with
    // an eligible candidate (best_move === the played move, out of book).
    libraryGameState.data = buildGame({
      analysis_state: 'analyzed',
      moves: ['e4', 'e5'],
      opening_ply_count: 0,
      eval_series: [
        {
          ply: 0,
          es: 0.5,
          eval_cp: 20,
          eval_mate: null,
          clock_seconds: null,
          move_seconds: null,
          best_move: 'e2e4',
        },
        {
          ply: 1,
          es: 0.5,
          eval_cp: 20,
          eval_mate: null,
          clock_seconds: null,
          move_seconds: null,
          best_move: null,
        },
      ],
      flaw_markers: [],
      active_eval_status: null,
    });
    forceRerender();

    // The SAME transition that used to arm the
    // sweep ALSO flips gameHasStoredBestMoveData true (it mirrors
    // eval_series readiness) — the sweep's own `!gameHasStoredBestMoveData`
    // gate keeps it permanently disabled from this point on, even though its
    // free-prefilter candidate (e4) still qualifies structurally. Give the
    // transition a tick to settle, then assert it stays off.
    forceRerender();
    expect(lastSweepMaiaCall()?.enabled).toBe(false);
    expect(lastSweepGradingCall()?.enabled).toBe(false);
  });
});

// On the mobile takeover layout the Move Stats / accuracy panel
// lives in the "Stats" tab. Regression: the Stats trigger + content used to gate on
// evalChartReady ONLY, so the tab was ADDED to an already-mounted Radix <Tabs> at the
// moment evals landed — a post-mount tab insertion that failed to render in place on
// mobile (the panel stayed "completely absent" until a full page reload, even though
// the eval chart had appeared). Fix: gate on (evalChartReady || evalPending) so the tab
// is present throughout analysis (Analyzing pill first, then the panel), never added
// late.
describe('Mobile Stats tab: present during analysis, then the MoveStats panel', () => {
  const origMatchMedia = window.matchMedia;
  let clientWidthSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    // Force the mobile takeover: useAnalysisLayoutMode returns 'mobile' when the
    // max-width mobile media query matches.
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      // pointer:coarse stays TRUE so the board does not animate in jsdom (see
      // the top-of-file shim note); max-width drives the mobile takeover.
      matches: /max-width/.test(query) || /pointer:\s*coarse/.test(query),
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })) as unknown as typeof window.matchMedia;
    clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(360);
  });

  afterEach(() => {
    window.matchMedia = origMatchMedia;
    clientWidthSpy.mockRestore();
  });

  // Board flip (in the footer's More menu) is a re-render trigger that needs no tab
  // switch, unlike the desktop block's Maia toggle which is buried inside a tab here.
  // Radix menus open on Enter or pointerdown, never on a bare click.
  function forceRerender(): void {
    fireEvent.keyDown(screen.getByTestId('analysis-btn-more'), { key: 'Enter' });
    fireEvent.click(screen.getByTestId('analysis-menu-flip'));
  }

  it('the footer has More instead of Flip, and no PGN/FEN button', () => {
    renderAnalysis('/analysis');
    const footer = screen.getByTestId('analysis-mobile-footer');
    expect(within(footer).getByTestId('analysis-btn-more')).toBeTruthy();
    expect(screen.queryByTestId('board-btn-flip')).toBeNull();
    expect(screen.queryByTestId('analysis-btn-paste')).toBeNull();
  });

  it('renders the Stats tab trigger while analysis is still pending — not only once evals land', () => {
    libraryGameState.data = buildGame({
      analysis_state: 'no_engine_analysis',
      severity_counts: null,
      chips: [],
      eval_series: null,
      flaw_markers: null,
      phase_transitions: null,
      moves: ['e4', 'e5'],
      active_eval_status: 'leased',
    });

    renderAnalysis('/analysis?game_id=1');

    // The mobile takeover is active (Moves tab is the default) and the game is
    // mid-analysis. The regression: the Stats tab (which hosts the MoveStats / accuracy
    // panel) must ALREADY be in the tab strip here. The old evalChartReady-only gate
    // left it absent until evals arrived, then added it to the already-mounted <Tabs>
    // at that transition — a post-mount insertion that never rendered in place on
    // mobile (panel "completely absent" until a reload). The tab body only mounts when
    // active (Radix), so the trigger's presence is what this asserts.
    expect(screen.getByTestId('analysis-tab-eval')).toBeTruthy(); // confirms mobile tab strip
    expect(screen.getByTestId('analysis-tab-stats')).toBeTruthy();

    // Evals land in place: analysis_state flips to 'analyzed'. The Stats tab persists
    // (no remove/re-add churn) — same trigger, no reload needed.
    libraryGameState.data = buildGame({
      analysis_state: 'analyzed',
      moves: ['e4', 'e5'],
      active_eval_status: null,
    });
    forceRerender();

    expect(screen.getByTestId('analysis-tab-stats')).toBeTruthy();
  });

  it('omits the Stats tab for an idle unanalyzed game with no active eval job', () => {
    // No active job (active_eval_status null) and unanalyzed: neither evalChartReady nor
    // evalPending, so the Stats tab is correctly absent (nothing to show, no analysis in
    // flight) — the gate is (evalChartReady || evalPending), not "always in game mode".
    libraryGameState.data = buildGame({
      analysis_state: 'no_engine_analysis',
      severity_counts: null,
      chips: [],
      eval_series: null,
      flaw_markers: null,
      phase_transitions: null,
      moves: ['e4', 'e5'],
      active_eval_status: null,
    });

    renderAnalysis('/analysis?game_id=1');

    expect(screen.getByTestId('analysis-tab-eval')).toBeTruthy();
    expect(screen.queryByTestId('analysis-tab-stats')).toBeNull();
  });

  // The Moves tab is the default, and the eval chart slot with its badge is on the Eval tab here:
  // without the badge in the move-info strip nothing says that the game is still being analyzed.
  it('shows the Pending / Analyzing badge in the move-info strip until the analysis lands', () => {
    const unanalyzed = {
      analysis_state: 'no_engine_analysis' as const,
      severity_counts: null,
      chips: [],
      eval_series: null,
      flaw_markers: null,
      phase_transitions: null,
      moves: ['e4', 'e5'],
    };
    const stripBadge = () => within(screen.getByTestId('analysis-explain-bar')).queryByTestId('analyzing-1');

    libraryGameState.data = buildGame({ ...unanalyzed, active_eval_status: 'pending' });
    renderAnalysis('/analysis?game_id=1');
    expect(stripBadge()?.textContent).toContain('Pending');

    libraryGameState.data = buildGame({ ...unanalyzed, active_eval_status: 'leased' });
    forceRerender();
    expect(stripBadge()?.textContent).toContain('Analyzing');

    libraryGameState.data = buildGame({ analysis_state: 'analyzed', moves: ['e4', 'e5'], active_eval_status: null });
    forceRerender();
    expect(screen.getByTestId('analysis-explain-bar')).toBeTruthy();
    expect(stripBadge()).toBeNull();
  });

  // Regression: when the live poll lands analysis while the user is on the mobile Moves
  // tab, the move-quality icons must appear in place (no manual tab switch). The Moves
  // subtree is keyed on the analysis-ready transition so it remounts exactly when
  // analysis lands, matching the manual tab-switch that previously was the only way to
  // surface the icons.
  it('surfaces move-quality icons on the Moves tab when analysis lands via the live poll', () => {
    libraryGameState.data = buildGame({
      analysis_state: 'no_engine_analysis',
      severity_counts: null,
      chips: [],
      eval_series: null,
      flaw_markers: null,
      phase_transitions: null,
      moves: ['e4', 'e5'],
      active_eval_status: 'pending',
    });

    renderAnalysis('/analysis?game_id=1');

    const moveList = () => screen.getByTestId('variation-tree-desktop');
    // No severity glyph while analysis is pending.
    expect(within(moveList()).queryByText('??')).toBeNull();

    // Analysis lands: IDENTICAL moves array, now with a blunder marker on e4 (ply 0).
    libraryGameState.data = buildGame({
      analysis_state: 'analyzed',
      moves: ['e4', 'e5'],
      active_eval_status: null,
      flaw_markers: [
        {
          ply: 0,
          severity: 'blunder',
          tags: [],
          is_user: true,
          move_san: 'e4',
          allowed_tactic_motif: null,
          allowed_tactic_confidence: null,
          allowed_tactic_depth: null,
          missed_tactic_motif: null,
          missed_tactic_confidence: null,
          missed_tactic_depth: null,
        },
      ],
    });
    forceRerender();

    // The Moves-tab list shows the blunder "??" glyph without a manual tab switch.
    expect(within(moveList()).getAllByText('??').length).toBeGreaterThan(0);
  });
});

// Sweep demotion: an analyzed game's `!gameHasStoredBestMoveData` gate keeps the
// sweep permanently disabled the instant `eval_series` exists. There is
// consequently no reachable game-mode scenario in which the sweep dispatches a
// candidate through Analysis.tsx's real wiring, so tests of "the sweep yields to
// a busy live engine" and "the sweep's dedicated Maia/grading instances never
// collide with the live path's own instances" cannot arm the sweep here. The
// underlying invariants are covered elsewhere:
//   - the pure yield-to-cursor scheduler decision (`nextSweepDispatch`,
//     `liveBusy` checked first) is unit-tested directly in gemSweep.test.ts;
//   - the dedicated (never-shared) Maia/grading instance wiring inside the
//     hook is unit-tested directly in useGemSweep.test.ts, driving the hook
//     with `enabled: true` independent of Analysis.tsx's now-permanent gate.
// What Analysis.tsx CAN still prove — and the two tests below assert — is
// that the demotion gate itself holds even when every OTHER precondition for
// a dispatch (an eligible candidate, an idle live engine, or a mid-cascade
// candidate) would otherwise be satisfied.
describe('Sweep demotion', () => {
  let clientWidthSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);
  });

  afterEach(() => {
    clientWidthSpy.mockRestore();
  });

  it('never dispatches a sweep candidate for an analyzed game even when the live engine is idle and a real candidate exists', async () => {
    // The sweep's would-be candidate is ply 0 (e4), whose parent is the start
    // FEN — the same fixture shape that would otherwise arm the sweep.
    const ROOT_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

    libraryGameState.data = buildGame({
      moves: ['e4', 'e5'],
      opening_ply_count: 0,
      eval_series: [
        {
          ply: 0,
          es: 0.5,
          eval_cp: 20,
          eval_mate: null,
          clock_seconds: null,
          move_seconds: null,
          best_move: 'e2e4', // matches sanToUci(ROOT_FEN, 'e4') — would be a candidate.
        },
        {
          ply: 1,
          es: 0.5,
          eval_cp: 20,
          eval_mate: null,
          clock_seconds: null,
          move_seconds: null,
          best_move: null,
        },
      ],
      flaw_markers: [],
    });
    maiaState.perElo = [{ elo: 1500, moveProbabilities: { e4: 0.01, e5: 0.99 } }];

    renderAnalysis('/analysis?game_id=1&ply=1');

    // No live engine busy, a real candidate exists — every
    // precondition for a dispatch is satisfied. The sweep must still be OFF.
    expect(lastSweepMaiaCall()?.enabled).toBe(false);
    expect(lastSweepGradingCall()?.enabled).toBe(false);

    // Give the idle-callback fallback (setTimeout(cb, 1)) ample time to fire
    // if it somehow still could.
    await new Promise((resolve) => setTimeout(resolve, 60));

    expect(lastSweepMaiaCall()?.fen).toBeNull();
    expect(lastSweepMaiaCall()?.fen).not.toBe(ROOT_FEN);
    expect(lastSweepGradingCall()?.fen).toBeNull();
    expect(lastSweepGradingCall()?.fen).not.toBe(ROOT_FEN);
  });

  it("the sweep's dedicated instances stay idle throughout an analyzed game, while the live per-node instances work normally", async () => {
    const ROOT_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

    libraryGameState.data = buildGame({
      moves: ['e4', 'e5', 'Nf3'],
      opening_ply_count: 0,
      eval_series: [
        {
          ply: 0,
          es: 0.5,
          eval_cp: 20,
          eval_mate: null,
          clock_seconds: null,
          move_seconds: null,
          best_move: 'e2e4',
        },
        { ply: 1, es: 0.5, eval_cp: 20, eval_mate: null, clock_seconds: null, move_seconds: null, best_move: null },
        { ply: 2, es: 0.5, eval_cp: 20, eval_mate: null, clock_seconds: null, move_seconds: null, best_move: null },
      ],
      flaw_markers: [],
    });
    // Low probability for an OFF-MAINLINE move (Nc3, diverging from the
    // stored mainline's Nf3) — passes C1 for the live path.
    maiaState.perElo = [{ elo: 1500, moveProbabilities: { Nc3: 0.01, Nf3: 0.9 } }];

    renderAnalysis('/analysis?game_id=1&ply=1');

    // Play a FREE move that diverges from the stored mainline (Nc3 instead of
    // Nf3) — an off-mainline node has no stored row by construction, so the
    // live per-node gem mechanism still engages normally under the demoted
    // sweep, proving the two are independently gated.
    fireEvent.click(screen.getByTestId('square-b1'));
    fireEvent.click(screen.getByTestId('square-c3'));

    await waitFor(() => {
      // The live instances are enabled — the sweep's dedicated instances stay
      // permanently disabled and idle throughout.
      expect(lastLiveGemGradingCall()?.enabled).toBe(true);
      expect(lastLiveMaiaCall()?.enabled).toBe(true);
      expect(lastSweepGradingCall()?.enabled).toBe(false);
      expect(lastSweepMaiaCall()?.enabled).toBe(false);
      expect(lastSweepGradingCall()?.fen).toBeNull();
      expect(lastSweepGradingCall()?.fen).not.toBe(ROOT_FEN);
      expect(lastSweepMaiaCall()?.fen).toBeNull();
    });
  });
});

describe('Analysis-board Stockfish root injection', () => {
  it('stays at the sentinel (stable identity across re-renders) while the free run has not committed', () => {
    engineState.isReady = true;
    engineState.isAnalyzing = true;
    engineState.pvLines = [];

    renderAnalysis();

    const first = lastFlawChessCall()?.extraRootMoves;
    expect(first).toEqual([]);

    // Force a re-render (toggling an unrelated switch) — the sentinel's
    // reference must be unchanged.
    openAnalysisTab('human');
    toggleEngine('maia');
    const second = lastFlawChessCall()?.extraRootMoves;
    expect(second).toBe(first);
  });

  it('injects both settled root moves (ascending-UCI sorted) when neither is an organic FlawChess candidate', () => {
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 30, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];
    // Non-empty organic set (so disagreement is distinguishable from
    // ignorance) that contains NEITHER settled move.
    flawChessState.rankedLines = [fcLine('d2d4')];

    renderAnalysis();

    expect(lastFlawChessCall()?.extraRootMoves).toEqual(['e2e4', 'g1f3']);
  });

  it('stays at the sentinel when the organic set already contains BOTH settled moves (no wasteful re-run)', () => {
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 30, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];
    flawChessState.rankedLines = [fcLine('e2e4'), fcLine('g1f3')];

    renderAnalysis();

    expect(lastFlawChessCall()?.extraRootMoves).toEqual([]);
  });

  it('injects only the ONE settled move missing from the organic set', () => {
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 30, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];
    flawChessState.rankedLines = [fcLine('g1f3')];

    renderAnalysis();

    expect(lastFlawChessCall()?.extraRootMoves).toEqual(['e2e4']);
  });

  it('keeps the SAME extraRootMoves reference when engine.pvLines is replaced by a new array with the SAME first moves (restart-storm guard)', () => {
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 30, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];
    // Organic set already covers both settled moves, so nothing is injectable
    // — extraRootMoves must be the shared sentinel.
    flawChessState.rankedLines = [fcLine('e2e4'), fcLine('g1f3')];

    renderAnalysis();
    const before = lastFlawChessCall()?.extraRootMoves;
    expect(before).toEqual([]);

    // A brand-new array object (simulating a Stockfish info-line update
    // during the pre-commit window) holding the SAME first moves.
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 32, evalMate: null, depth: 19 },
      { moves: ['e2e4'], evalCp: 26, evalMate: null, depth: 19 },
    ];
    openAnalysisTab('human');
    toggleEngine('maia');

    const after = lastFlawChessCall()?.extraRootMoves;
    expect(after).toBe(before);
  });

  it('holds the latch: once injected, a later rankedLines update that now CONTAINS the injected move does not reset extraRootMoves to the sentinel (no second restart)', () => {
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 30, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];
    flawChessState.rankedLines = [fcLine('d2d4')];

    renderAnalysis();
    expect(lastFlawChessCall()?.extraRootMoves).toEqual(['e2e4', 'g1f3']);

    // The search has now incorporated both injected moves into rankedLines —
    // the latch must hold and NOT reset extraRootMoves to the sentinel.
    flawChessState.rankedLines = [fcLine('d2d4'), fcLine('e2e4'), fcLine('g1f3')];
    openAnalysisTab('human');
    toggleEngine('maia');

    expect(lastFlawChessCall()?.extraRootMoves).toEqual(['e2e4', 'g1f3']);
  });

  it('stays at the sentinel when the organic rankedLines set is empty (disagreement is indistinguishable from ignorance)', () => {
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [{ moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 }];
    flawChessState.rankedLines = [];

    renderAnalysis();

    expect(lastFlawChessCall()?.extraRootMoves).toEqual([]);
  });

  it('stays at the sentinel while engine.pvLines is empty (mirrors the standalone-Stockfish-off case)', () => {
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [];
    flawChessState.rankedLines = [fcLine('d2d4')];

    renderAnalysis();

    expect(lastFlawChessCall()?.extraRootMoves).toEqual([]);
  });

  it('filters out an illegal/stale UCI before it reaches the budget, keeping only the legal settled move', () => {
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      // 'e2e5' is not a legal one-move pawn jump from the starting position.
      { moves: ['e2e5'], evalCp: 10, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];
    flawChessState.rankedLines = [fcLine('d2d4')];

    renderAnalysis();

    expect(lastFlawChessCall()?.extraRootMoves).toEqual(['e2e4']);
  });

  it('resets to the sentinel on FEN change and clears the latch, so a later disagreement on the NEW position injects again', async () => {
    const clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);

    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 30, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];
    flawChessState.rankedLines = [fcLine('d2d4')];

    renderAnalysis();
    expect(lastFlawChessCall()?.extraRootMoves).toEqual(['e2e4', 'g1f3']);

    // Play a real move (1.e4) — the position changes. Seed the NEW position's
    // fixtures (a fresh disagreement) before completing the move so this
    // render cycle picks them up.
    fireEvent.click(screen.getByTestId('square-e2'));
    engineState.pvLines = [
      { moves: ['e7e5'], evalCp: 10, evalMate: null, depth: 18 },
      { moves: ['c7c5'], evalCp: 5, evalMate: null, depth: 18 },
    ];
    flawChessState.rankedLines = [fcLine('d7d6')];
    fireEvent.click(screen.getByTestId('square-e4'));
    await waitOutPieceSlide();

    // The latch cleared for the new position, so this fresh disagreement
    // injects again rather than staying latched/stuck at the sentinel.
    expect(lastFlawChessCall()?.extraRootMoves).toEqual(['c7c5', 'e7e5']);

    clientWidthSpy.mockRestore();
  });

  // ─── Reset on engine-side disable ────────────────

  it('resets extraRootMoves to the sentinel when the Stockfish engine switch is turned off, and keeps it there through a later navigation', () => {
    const clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);

    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 30, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];
    flawChessState.rankedLines = [fcLine('d2d4')];

    renderAnalysis();
    // Latch an injection first, exactly as the earlier latch test does.
    expect(lastFlawChessCall()?.extraRootMoves).toEqual(['e2e4', 'g1f3']);

    // The Stockfish switch lives in Settings (Phase 267 UAT): flip the store it writes.
    act(() => setEngineToggle('stockfish', false));
    expect(lastFlawChessCall()?.extraRootMoves).toEqual([]);

    // Navigate to a new position while the switch stays off — must stay at
    // the sentinel, not resurrect the previously latched array.
    fireEvent.click(screen.getByTestId('square-e2'));
    fireEvent.click(screen.getByTestId('square-e4'));
    expect(lastFlawChessCall()?.extraRootMoves).toEqual([]);

    clientWidthSpy.mockRestore();
  });

  it('resets extraRootMoves to the sentinel when the FlawChess engine switch is turned off, and keeps it there through a later navigation', () => {
    const clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);

    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 30, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];
    flawChessState.rankedLines = [fcLine('d2d4')];

    renderAnalysis();
    expect(lastFlawChessCall()?.extraRootMoves).toEqual(['e2e4', 'g1f3']);

    openAnalysisTab('flawchess');
    toggleEngine('flawChess');
    expect(lastFlawChessCall()?.extraRootMoves).toEqual([]);

    fireEvent.click(screen.getByTestId('square-e2'));
    fireEvent.click(screen.getByTestId('square-e4'));
    expect(lastFlawChessCall()?.extraRootMoves).toEqual([]);

    clientWidthSpy.mockRestore();
  });

  it('keeps the SAME sentinel reference across an unrelated re-render while an engine side stays off', () => {
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 30, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];
    flawChessState.rankedLines = [fcLine('d2d4')];

    renderAnalysis();
    // The Stockfish switch lives in Settings (Phase 267 UAT): flip the store it writes.
    act(() => setEngineToggle('stockfish', false));
    const first = lastFlawChessCall()?.extraRootMoves;
    expect(first).toEqual([]);

    openAnalysisTab('human');
    toggleEngine('maia');
    const second = lastFlawChessCall()?.extraRootMoves;
    expect(second).toBe(first);
  });

  it('does NOT commit a spurious latch from a stale previous-position pvLines/rankedLines pairing that is coincidentally ALSO legal in the new position', async () => {
    // Reproduces this race: this effect can run
    // in the SAME passive-effect flush as useFlawChessEngine's/
    // useStockfishEngine's OWN FEN-reset effects, whose setState calls only
    // take effect on the NEXT render — so on the render where `position`
    // just changed, `engine.pvLines`/`flawChessEngine.rankedLines` can still
    // belong to the PREVIOUS position. `bestSanFromPv`'s incidental legality
    // check is NOT a reliable guard against this: a stale UCI is frequently
    // ALSO legal in the new position when navigation preserves side-to-move
    // parity. The prior committed regression test (below, "resets to the
    // sentinel on FEN change...") does NOT exercise this: it hand-mutates the
    // mock's data to the NEW position's fixtures BEFORE firing the
    // position-changing click, which does not match production's
    // asynchronous reset timing. THIS test instead defers the mock's data
    // update until AFTER the position-changing clicks, explicitly holding
    // `currentFen` at the OLD position throughout — simulating the hook's
    // own reset not having landed yet.
    const clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(400);

    // The real starting FEN (mirrors ROOT_FEN used elsewhere in this file) —
    // used below as an explicit non-null override so the mock's `currentFen`
    // does NOT auto-mirror `options.fen` (which changes every render); a
    // fixed literal is required here specifically BECAUSE the mock has no
    // memory of its own across renders the way the real hook's state does.
    const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

    // Ply 0 (start position): a genuine disagreement — 'g1f3'/'e2e4' are
    // settled Stockfish moves, neither is an organic FlawChess candidate —
    // establishes the "prior" pvLines/rankedLines pairing that will become
    // stale once we navigate away. currentFen is left at its default (null,
    // mirrors `options.fen`) for this FIRST render only, so the baseline
    // injection below is genuinely fresh/correct — matching production.
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [
      { moves: ['g1f3'], evalCp: 30, evalMate: null, depth: 18 },
      { moves: ['e2e4'], evalCp: 25, evalMate: null, depth: 18 },
    ];
    flawChessState.rankedLines = [fcLine('d2d4')];

    renderAnalysis();
    expect(lastFlawChessCall()?.extraRootMoves).toEqual(['e2e4', 'g1f3']);

    // Freeze currentFen at the START position's FEN so it does NOT track
    // `position` through the two moves below. This simulates the hooks'
    // async reset never catching up during this navigation — an
    // exaggeration of the real one-render lag, but sufficient to prove the
    // specific coincidental-legality failure mode.
    engineState.currentFen = START_FEN;
    flawChessState.currentFen = START_FEN;

    // Ply 0 -> 1: White plays 1.d4. Side to move flips to Black, so the
    // stale 'g1f3'/'e2e4' (White moves) are illegal here — the race cannot
    // manifest on this ply (matches production: wrong-side-to-move breaks
    // the incidental-legality coincidence).
    fireEvent.click(screen.getByTestId('square-d2'));
    fireEvent.click(screen.getByTestId('square-d4'));

    // Ply 1 -> 2: Black plays 1...d5. Side to move flips back to White,
    // and NEITHER d4 nor d5 touched the g1 knight or the e2 pawn — so the
    // STALE 'g1f3'/'e2e4' are (coincidentally) ALSO legal in this brand-new
    // position, despite being computed from an entirely different position's
    // organic/settled data. Without the fix, this is exactly where the
    // spurious latch commits.
    fireEvent.click(screen.getByTestId('square-d7'));
    fireEvent.click(screen.getByTestId('square-d5'));
    await waitOutPieceSlide();

    // Now simulate the hooks' own async reset finally landing for the new
    // position (post 1.d4 d5): fresh, correct data showing NO real
    // disagreement — both settled Stockfish moves are already organic
    // FlawChess candidates.
    engineState.pvLines = [
      { moves: ['c2c4'], evalCp: 15, evalMate: null, depth: 18 },
      { moves: ['g1f3'], evalCp: 12, evalMate: null, depth: 18 },
    ];
    flawChessState.rankedLines = [fcLine('c2c4'), fcLine('g1f3')];
    // currentFen must equal whatever `position` now is; read the mock's own
    // forwarded fen via a throwaway render is unnecessary — the sentinel
    // constant `null` re-enables the mock's "mirror options.fen" default,
    // which is exactly "the hook has caught up to the current position".
    engineState.currentFen = null;
    flawChessState.currentFen = null;
    openAnalysisTab('human');
    toggleEngine('maia');

    // With the fix: no spurious latch ever committed for the post-1.d4
    // d5 position, so once genuinely-fresh (non-disagreeing) data lands, the
    // effect correctly resets to the sentinel. Without the fix: the stale
    // pairing incorrectly latched ['e2e4', 'g1f3'] the moment the race
    // manifested above, and the "exactly once" guarantee then
    // permanently blocks this effect from ever re-evaluating for that
    // position again — so this assertion would see the stale, wrong value
    // instead of the sentinel.
    expect(lastFlawChessCall()?.extraRootMoves).toEqual([]);

    clientWidthSpy.mockRestore();
  });

  it("wires the verdict's lookup to the UNSLICED rankedLines: the practical line populates for a Stockfish pick ranked below the visible top 2", () => {
    engineState.isReady = true;
    engineState.isAnalyzing = false;
    engineState.pvLines = [{ moves: ['g1f3'], evalCp: 300, evalMate: null, depth: 18 }];
    // The FC top pick (e2e4) gets a real objective eval via the grading map so
    // the verdict classifier doesn't bail on a null eval.
    gradingState.gradeMap = new Map([['e4', { evalCp: 40, evalMate: null, depth: 10 }]]);
    // 5 organic rankedLines with the Stockfish pick (g1f3 / Nf3) at index 3 —
    // below the default FlawChess line count (2), so `reconciledRankedLines` (the visible top-2)
    // would NOT contain it, proving the verdict's own prop must be unsliced.
    flawChessState.rankedLines = [
      fcLine('e2e4'),
      fcLine('d2d4'),
      fcLine('c2c4'),
      fcLine('g1f3'),
      fcLine('b2b3'),
    ];

    renderAnalysis();

    openAnalysisTab('flawchess');
    fireEvent.focus(screen.getByTestId('flawchess-verdict-move-Nf3'));
    const tooltip = screen.getByTestId('flawchess-verdict-tooltip-Nf3').textContent ?? '';
    expect(tooltip).toMatch(/FlawChess \(practical\)/);
  });
});

// ── Regression: same-page game switch reseeds the board ────────
//
// The Paste trigger stays visible while viewing an existing ?game_id= game,
// and the paste modal's "Analyze full game" persists the pasted game then
// navigates to the NEW game's ?game_id= URL on the SAME mounted page.
//
// The seeding effects used to be guarded by one-shot booleans
// (`hasLoadedMainLine` / `hasNavigatedToInitialPly`), written when a mounted
// Analysis page was assumed to be exactly one of {game, line, fen} forever. With
// the guard already spent by game A, the game-mode seeding effect early-returned
// on arrival of game B: the URL, PlayerBar, eval chart and flaw panel all showed
// game B while the board and move list silently kept showing game A — the
// "silently wrong position" failure class. The guards are now keyed on
// `game:<gameId>`.
//
// These tests drive the navigation directly rather than through PasteModal: the
// defect is in Analysis.tsx's seeding guards, and any same-page game_id change
// (including browser back/forward between two games) reproduces it.
describe('Analysis same-page game switch', () => {
  function NavigateButton({ to }: { to: string }) {
    const navigate = useNavigate();
    return (
      <button data-testid="test-navigate" onClick={() => navigate(to)}>
        go
      </button>
    );
  }

  function renderWithNavigation(initialPath: string, to: string) {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={[initialPath]}>
          <TooltipProvider>
            <NavigateButton to={to} />
            <AnalysisPage />
          </TooltipProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  }

  function moveListText(): string {
    return screen.getByTestId('analysis-variation-tree').textContent ?? '';
  }

  it('reseeds the board when navigating from one game to another', async () => {
    libraryGameById.set(1, buildGame({ game_id: 1, moves: ['e4'], ply_count: 1 }));
    libraryGameById.set(2, buildGame({ game_id: 2, moves: ['d4', 'd5'], ply_count: 2 }));

    renderWithNavigation('/analysis?game_id=1', '/analysis?game_id=2');

    // Game A is on the board.
    await waitFor(() => expect(moveListText()).toContain('e4'));

    fireEvent.click(screen.getByTestId('test-navigate'));

    // Game B's moves replace game A's — the regression is the board keeping 'e4'.
    await waitFor(() => expect(moveListText()).toContain('d4'));
    expect(moveListText()).toContain('d5');
    expect(moveListText()).not.toContain('e4');
  });

  it('reseeds even when the two games have the same move count', async () => {
    // Same ply_count on both sides: the pre-fix initial-ply effect keyed its
    // dependency on `mainLine.length`, which does not change between two
    // equal-length games, so nothing downstream of the seed re-ran. Guards the
    // `mainLine`-identity dependency that replaced it.
    libraryGameById.set(1, buildGame({ game_id: 1, moves: ['e4'], ply_count: 1 }));
    libraryGameById.set(2, buildGame({ game_id: 2, moves: ['d4'], ply_count: 1 }));

    renderWithNavigation('/analysis?game_id=1', '/analysis?game_id=2');

    await waitFor(() => expect(moveListText()).toContain('e4'));

    fireEvent.click(screen.getByTestId('test-navigate'));

    await waitFor(() => expect(moveListText()).toContain('d4'));
    expect(moveListText()).not.toContain('e4');
  });
});

// ── Custom-start games seed from their own root ────────
//
// Game mode used to call loadMainLine(moves, STARTING_FEN) unconditionally. For a
// chess.com thematic / custom-position game (or a pasted [SetUp] PGN) those SANs
// are illegal from the standard start, so chess.js 1.4 threw and the whole
// /analysis page unmounted through the ErrorBoundary (Sentry FLAWCHESS-96).
// Regression: fast forward watched the page's deferred copy of the board, which lags behind on a slow
// page, so a run took its own late step for a click elsewhere and stopped after a few moves.
describe('Fast forward follows the live board', () => {
  it('gets the new node with the urgent render, before the deferred page catches up', () => {
    libraryGameState.data = buildGame({ moves: ['e4', 'e5', 'Nf3'] });
    renderAnalysis('/analysis?game_id=1&ply=0');
    const before = fastForwardNodeCalls.at(-1);
    // Outside act(), which would also run the deferred render.
    vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', false);
    try {
      flushSync(() => screen.getByTestId('board-btn-forward').click());
      expect(before).toBe(0);
      expect(fastForwardNodeCalls.at(-1)).toBe(1);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

describe('Custom-start games in game mode', () => {
  // Evans Gambit thematic position after 4. b4 — Black to move. This is the
  // family of positions behind the production reports.
  const EVANS_GAMBIT_FEN = 'r1bqk1nr/pppp1ppp/2n5/2b1p3/1PB1P3/5N2/P1PP1PPP/RNBQK2R b KQkq b3 0 4';

  function moveListText(): string {
    return screen.getByTestId('analysis-variation-tree').textContent ?? '';
  }

  beforeEach(() => {
    tacticLinePlies.length = 0;
    libraryGameById.clear();
    libraryGameState.data = undefined;
  });

  it('seeds from the game initial_fen so its mainline actually loads', async () => {
    // Bxb4 and c3 are legal from EVANS_GAMBIT_FEN and illegal from the standard
    // start — which is exactly what makes this a regression test rather than a
    // tautology. Under the old hardcoded STARTING_FEN the move list is empty.
    libraryGameState.data = buildGame({
      moves: ['Bxb4', 'c3'],
      ply_count: 2,
      user_color: 'black',
      initial_fen: EVANS_GAMBIT_FEN,
    });

    renderAnalysis('/analysis?game_id=1');

    await waitFor(() => expect(moveListText()).toContain('Bxb4'));
    expect(moveListText()).toContain('c3');
    // It opens on the chosen position itself, before the first move (Phase 293, AC-13).
    await waitFor(() =>
      expect(screen.getByTestId('analysis-variation-tree').querySelector('[aria-current="step"]')).toBeNull(),
    );
  });

  it('opens a stored ply of a Black-to-move game on its move and asks for the lines by stored ply', async () => {
    const base = buildGame();
    libraryGameState.data = toListPlies(
      buildGame({
        moves: ['Bxb4', 'c3', 'Ba5'],
        user_color: 'black',
        initial_fen: EVANS_GAMBIT_FEN,
        first_ply: 1,
        eval_series: [1, 2, 3, 4].map((ply) => ({ ...base.eval_series![0]!, ply })),
        flaw_markers: [{ ...base.flaw_markers![0]!, ply: 3, severity: 'mistake', move_san: 'Ba5' }],
      }),
    );

    renderAnalysis('/analysis?game_id=1&ply=3');

    await waitFor(() => expect(moveListText()).toContain('Ba5'));
    const tree = screen.getByTestId('analysis-variation-tree');
    await waitFor(() => expect(tree.querySelector('[aria-current="step"]')?.textContent).toContain('Ba5'));
    expect(moveListText()).toMatch(/4\D+Bxb4.*5\D*c3/);
    expect(tacticLinePlies).toContain(3);
    expect(tacticLinePlies).not.toContain(2);
  });

  it('leaves standard-start games on the standard start (null initial_fen)', async () => {
    // The 99.95% path: `initial_fen ?? STARTING_FEN` must be byte-identical to
    // the old behavior, so this guards against "fixed the rare case, broke the
    // common one".
    libraryGameState.data = buildGame({ moves: ['e4', 'e5'], ply_count: 2 });

    renderAnalysis('/analysis?game_id=1');

    await waitFor(() => expect(moveListText()).toContain('e4'));
    expect(moveListText()).toContain('e5');
    await waitFor(() =>
      expect(
        screen.getByTestId('analysis-variation-tree').querySelector('[aria-current="step"]')?.textContent,
      ).toContain('e4'),
    );
  });
});

// ── Import-tab paste handoff consume ─────────────────────
describe('Import-tab paste handoff consume', () => {
  afterEach(() => {
    // A leaked handoff must not contaminate the file's other render tests —
    // takePastedGameHandoff() is already destructive on every consume path
    // (the mount effect always calls it), but a test that never mounts must
    // still not leave a stale entry for the next test in this file.
    sessionStorage.clear();
    libraryGameById.clear();
    libraryGameState.data = undefined;
  });

  function pgnResult(movetext: string): Extract<PasteParseResult, { kind: 'pgn' }> {
    const result = sniffPastedInput(movetext);
    if (result.kind !== 'pgn') throw new Error('expected a pgn-kind sniff result');
    return result;
  }

  function fenResult(fen: string): Extract<PasteParseResult, { kind: 'fen' }> {
    const result = sniffPastedInput(fen);
    if (result.kind !== 'fen') throw new Error('expected a fen-kind sniff result');
    return result;
  }

  it('a kind: pgn handoff written before render seeds the mainline', () => {
    savePastedGameHandoff({
      result: pgnResult('1. e4 e5 2. Nf3 Nc6'),
      userColor: 'white',
    });

    renderAnalysis('/analysis');

    expect(screen.getAllByText('Nf3').length).toBeGreaterThan(0);
  });

  it('the same handoff with userColor: black renders the parsed White/Black header line', () => {
    savePastedGameHandoff({
      result: pgnResult('[White "Magnus"]\n[Black "Hikaru"]\n\n1. e4 e5 2. Nf3 Nc6'),
      userColor: 'black',
    });

    renderAnalysis('/analysis');

    expect(screen.getAllByText(/Magnus/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Hikaru/).length).toBeGreaterThan(0);
  });

  it('a kind: fen handoff renders without throwing and leaves analysis-page present', () => {
    savePastedGameHandoff({
      result: fenResult('rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1'),
      userColor: 'white',
    });

    expect(() => renderAnalysis('/analysis')).not.toThrow();
    expect(screen.getByTestId('analysis-page')).toBeTruthy();
  });

  it('a handoff present alongside ?game_id= does NOT seed the pasted game (game mode wins)', () => {
    libraryGameById.set(1, buildGame({ moves: ['d4'] }));
    savePastedGameHandoff({
      result: pgnResult('1. e4 e5 2. Nf3 Nc6'),
      userColor: 'white',
    });

    renderAnalysis('/analysis?game_id=1');

    expect(screen.queryAllByText('Nf3').length).toBe(0);
  });

  it('a second render with only one handoff written seeds it the first time and starts bare the second (one-shot)', () => {
    savePastedGameHandoff({
      result: pgnResult('1. e4 e5 2. Nf3 Nc6'),
      userColor: 'white',
    });

    const { unmount } = renderAnalysis('/analysis');
    expect(screen.getAllByText('Nf3').length).toBeGreaterThan(0);
    unmount();

    renderAnalysis('/analysis');
    expect(screen.queryAllByText('Nf3').length).toBe(0);
  });
});

// ── Explain bar (SEED-208) ─────────────────────────────────────────────────────

const EXPLAIN_FEN = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2';

function explainMarker(
  ply: number,
  san: string,
  isUser: boolean,
  severity: 'inaccuracy' | 'mistake' | 'blunder',
) {
  return {
    ply,
    severity,
    tags: [],
    is_user: isUser,
    move_san: san,
    allowed_tactic_motif: null,
    allowed_tactic_confidence: null,
    allowed_tactic_depth: null,
    missed_tactic_motif: null,
    missed_tactic_confidence: null,
    missed_tactic_depth: null,
  };
}

function buildExplainGame(): GameFlawCard {
  const point = (ply: number): EvalPoint => ({
    ply,
    es: 0.5,
    eval_cp: 20,
    eval_mate: null,
    clock_seconds: null,
    move_seconds: null,
    best_move: null,
  });
  return buildGame({
    moves: ['e4', 'e5', 'Qh5', 'Nc6'],
    ply_count: 4,
    user_color: 'white',
    eval_series: [point(0), point(1), point(2), point(3)],
    flaw_markers: [explainMarker(2, 'Qh5', true, 'blunder'), explainMarker(3, 'Nc6', false, 'mistake')],
  });
}

function tacticLinesFixture(overrides: Partial<TacticLinesResponse>): TacticLinesResponse {
  return {
    missed_moves: null,
    missed_depth: null,
    missed_tactic_ply_index: null,
    missed_motif: null,
    missed_eval_cp: null,
    missed_eval_mate: null,
    allowed_moves: null,
    allowed_depth: null,
    allowed_tactic_ply_index: null,
    allowed_motif: null,
    allowed_eval_cp: null,
    allowed_eval_mate: null,
    position_fen: EXPLAIN_FEN,
    flaw_move_san: null,
    best_move_uci: null,
    flaw_ply: 2,
    flaw_severity: 'blunder',
    ...overrides,
  };
}

describe('Explain bar', () => {
  let track: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    track = vi.fn();
    window.umami = { track, identify: vi.fn() };
    window.history.pushState({}, '', '/analysis');
  });

  afterEach(() => {
    delete window.umami;
    window.history.pushState({}, '', '/');
  });

  // `hidden: true` on the role queries: when this describe runs first in the file (a -t filter) the
  // engine-gate dialog is open and Radix aria-hides everything outside it, which makes the bar
  // inaccessible to getByRole although it is rendered and clickable. The count still holds.
  const currentSan = (): string | null =>
    within(screen.getByTestId('variation-tree-desktop'))
      .getAllByText(/./, { selector: '[aria-current="step"]' })
      .at(0)?.textContent ?? null;

  it('Best grafts the missed line on the owner blunder, previews the pre-flaw position, then lands on its first move', async () => {
    libraryGameState.data = buildExplainGame();
    tacticLinesByPly.set(
      2,
      tacticLinesFixture({
        missed_moves: ['Nf3', 'Nc6'],
        allowed_moves: ['Qh5', 'Nc6', 'Bc4'],
        flaw_move_san: 'Qh5',
      }),
    );
    renderAnalysis('/analysis?game_id=1&ply=2');

    const bar = within(screen.getByTestId('analysis-movelist-card')).getByTestId('analysis-explain-bar');
    expect(bar.getAttribute('data-state')).toBe('explain');
    expect(within(bar).getByTestId('analysis-explain-headline-text').textContent).toBe('Qh5');
    expect(
      within(bar)
        .getAllByRole('button', { hidden: true })
        .map((b) => b.getAttribute('data-testid')),
    ).toEqual(['btn-analysis-explain-best', 'btn-analysis-explain-punish']);
    expect(track).not.toHaveBeenCalledWith('board-tool', expect.anything());

    fireEvent.click(within(bar).getByTestId('btn-analysis-explain-best'));

    // UAT: the board first steps back to the position before the blunder (ply 1, e5).
    expect(currentSan()).toBe('e5');
    await waitFor(() => expect(currentSan()).toBe('Nf3'), { timeout: EXPLAIN_FORK_PREVIEW_MS * 3 });
    expect(track).toHaveBeenCalledWith('board-tool', { page: 'analysis', target: 'explain-best' });

    // Inside the line: the flaw headline stays, then stepper and Got it; no Punish (UAT).
    expect(bar.getAttribute('data-state')).toBe('got-it');
    expect(within(bar).getByTestId('analysis-explain-headline-text').textContent).toBe('Qh5');
    expect(within(bar).queryByTestId('btn-analysis-explain-punish')).toBeNull();
    fireEvent.click(within(bar).getByTestId('btn-analysis-explain-line-forward'));
    expect(currentSan()).toBe('Nc6');
    fireEvent.click(within(bar).getByTestId('btn-analysis-explain-line-back'));
    expect(currentSan()).toBe('Nf3');
    fireEvent.click(within(bar).getByTestId('btn-analysis-explain-got-it'));

    const tree = screen.getByTestId('variation-tree-desktop');
    expect(currentSan()).toBe('Qh5');
    expect(within(tree).queryAllByText('Nf3')).toHaveLength(0);
    expect(bar.getAttribute('data-state')).toBe('explain');
    expect(track).toHaveBeenCalledWith('board-tool', { page: 'analysis', target: 'explain-close' });
  });

  it('Punish lands on the refutation for the opponent mistake and Got it returns to the flaw move', () => {
    libraryGameState.data = buildExplainGame();
    tacticLinesByPly.set(
      3,
      tacticLinesFixture({
        allowed_moves: ['Nc6', 'Bc4'],
        flaw_move_san: 'Nc6',
        flaw_ply: 3,
        flaw_severity: 'mistake',
      }),
    );
    renderAnalysis('/analysis?game_id=1&ply=3');

    const bar = screen.getByTestId('analysis-explain-bar');
    expect(within(bar).getByTestId('analysis-explain-headline-text').textContent).toBe('Nc6');
    // No missed PV stored: Best is disabled, Punish works.
    expect((within(bar).getByTestId('btn-analysis-explain-best') as HTMLButtonElement).disabled).toBe(true);

    fireEvent.click(within(bar).getByTestId('btn-analysis-explain-punish'));
    expect(currentSan()).toBe('Bc4');
    expect(bar.getAttribute('data-orientation')).toBe('allowed');
    expect(within(bar).queryByTestId('btn-analysis-explain-best')).toBeNull();

    fireEvent.click(within(bar).getByTestId('btn-analysis-explain-got-it'));
    expect(currentSan()).toBe('Nc6');
    expect(within(screen.getByTestId('variation-tree-desktop')).queryAllByText('Bc4')).toHaveLength(0);
  });

  it('shows no Best / Punish buttons while the tactic lines have not resolved (no flash)', () => {
    libraryGameState.data = buildExplainGame();
    renderAnalysis('/analysis?game_id=1&ply=2');
    // Since the strip always describes the move (lib/moveInfo.ts), a button-less info row may
    // show here; what must not flash is the Best / Punish offer.
    expect(screen.queryByTestId('btn-analysis-explain-best')).toBeNull();
    expect(screen.queryByTestId('btn-analysis-explain-punish')).toBeNull();
    for (const bar of screen.queryAllByTestId('analysis-explain-bar')) {
      expect(bar.dataset.state).toBe('info');
    }
  });
});

// Placement: the bar mounts exactly once per layout (mobile above the footer, mid under the
// board controls), never inside the shared Moves tab. jsdom has no layout, so these assert
// DOM position only.
describe('Explain bar placement', () => {
  const origMatchMedia = window.matchMedia;
  let clientWidthSpy: ReturnType<typeof vi.spyOn> | null = null;

  // Mirrors the 'Mobile Stats tab' override; pointer:coarse stays true so the board does
  // not animate in jsdom.
  function stubMatchMedia(matchesQuery: (query: string) => boolean): void {
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: matchesQuery(query) || /pointer:\s*coarse/.test(query),
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })) as unknown as typeof window.matchMedia;
  }

  beforeEach(() => {
    window.history.pushState({}, '', '/analysis');
  });

  afterEach(() => {
    window.matchMedia = origMatchMedia;
    clientWidthSpy?.mockRestore();
    clientWidthSpy = null;
    window.history.pushState({}, '', '/');
  });

  function seedOwnerBlunderLines(): void {
    libraryGameState.data = buildExplainGame();
    tacticLinesByPly.set(
      2,
      tacticLinesFixture({
        missed_moves: ['Nf3', 'Nc6'],
        allowed_moves: ['Qh5', 'Nc6', 'Bc4'],
        flaw_move_san: 'Qh5',
      }),
    );
  }

  /**
   * The strip sits at the bottom of the Moves tab's card, and only the Moves tab has it (Phase 267
   * D-04). Only the eval chart may follow it (two-column layout), so the chart stays put while the
   * strip grows (Phase 270 follow-up).
   */
  function expectStripIsMovesCardFooter(): HTMLElement {
    const bars = screen.getAllByTestId('analysis-explain-bar');
    expect(bars).toHaveLength(1);
    const bar = bars[0]!;
    const card = screen.getByTestId('analysis-movelist-card');
    const footer = screen.getByTestId('analysis-movelist-footer');
    expect(footer.parentElement).toBe(card);
    expect(card.lastElementChild).toBe(footer);
    expect(bar.parentElement).toBe(footer);
    const after = bar.nextElementSibling;
    expect(after === null || after.getAttribute('data-testid') === 'analysis-eval-chart').toBe(true);
    expect(after?.nextElementSibling ?? null).toBeNull();
    return bar;
  }

  function expectNoStripOnOtherTabs(tabs: readonly ('human' | 'flawchess' | 'stats' | 'eval')[]): void {
    for (const tab of tabs) {
      openAnalysisTab(tab);
      expect(screen.queryByTestId('analysis-explain-bar')).toBeNull();
    }
    openAnalysisTab('moves');
    expect(screen.getByTestId('analysis-explain-bar')).toBeTruthy();
  }

  it('mobile (360px): the strip is the Moves card footer, not a row above the phone footer; Best flips it to got-it', () => {
    stubMatchMedia((q) => /max-width/.test(q));
    clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(360);
    seedOwnerBlunderLines();
    renderAnalysis('/analysis?game_id=1&ply=2');

    const bar = expectStripIsMovesCardFooter();
    expect(screen.getByTestId('analysis-mobile-footer').previousElementSibling).not.toBe(bar);

    fireEvent.click(within(bar).getByTestId('btn-analysis-explain-best'));
    expect(bar.getAttribute('data-state')).toBe('got-it');
  });

  it('mobile (360px): the strip shows on the Moves tab only', () => {
    stubMatchMedia((q) => /max-width/.test(q));
    clientWidthSpy = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(360);
    seedOwnerBlunderLines();
    renderAnalysis('/analysis?game_id=1&ply=2');

    expectStripIsMovesCardFooter();
    expectNoStripOnOtherTabs(['eval', 'human', 'flawchess', 'stats']);
  });

  it('move info: every layout describes a move without lines, phones included (D-16)', () => {
    // ply=1 (1. e4) has no flaw, so there is no Best / Punish offer.
    const layouts: ((q: string) => boolean)[] = [
      (q) => /max-width/.test(q), // phone takeover
      () => false, // two-column, phone frame (768-1023px)
      (q) => DESKTOP_FRAME_QUERY.test(q), // two-column, desktop frame
    ];
    for (const matches of layouts) {
      stubMatchMedia(matches);
      seedOwnerBlunderLines();
      renderAnalysis('/analysis?game_id=1&ply=1');
      const bar = expectStripIsMovesCardFooter();
      expect(bar.getAttribute('data-state')).toBe('info');
      expect(within(bar).getByTestId('analysis-move-info-headline')).toBeTruthy();
      cleanup();
    }
  });

  it('two-column (768px and up): one strip, the Moves card footer, on the Moves tab only', () => {
    for (const matches of [() => false, (q: string) => DESKTOP_FRAME_QUERY.test(q)]) {
      stubMatchMedia(matches);
      seedOwnerBlunderLines();
      renderAnalysis('/analysis?game_id=1&ply=2');

      expectStripIsMovesCardFooter();
      expect(screen.queryByTestId('analysis-tab-eval')).toBeNull();
      expectNoStripOnOtherTabs(['human', 'flawchess', 'stats']);
      cleanup();
    }
  });

  it('two-column below lg (768-1023px, unfolded foldables): the phone footer replaces the in-column controls', () => {
    stubMatchMedia((q) => /max-width:\s*1199px/.test(q));
    seedOwnerBlunderLines();
    renderAnalysis('/analysis?game_id=1&ply=2');

    const footer = screen.getByTestId('analysis-mobile-footer');
    expect(within(footer).getByTestId('analysis-btn-more')).toBeTruthy();
    expect(screen.getAllByTestId('board-btn-forward')).toHaveLength(1);
    expect(within(footer).getByTestId('board-btn-forward')).toBeTruthy();
    expect(screen.queryByTestId('board-btn-flip')).toBeNull();
    expect(screen.queryByTestId('analysis-btn-paste')).toBeNull();
  });

  it('two-column below lg: the footer is pinned, except on a phone held sideways (816x528 is a zoomed foldable)', () => {
    /** `max-height` queries match as in a viewport this tall. */
    const renderAtHeight = (height: number): HTMLElement => {
      stubMatchMedia((q) => {
        const maxHeight = /max-height:\s*([\d.]+)px/.exec(q)?.[1];
        return maxHeight !== undefined ? height <= Number(maxHeight) : /max-width:\s*1199px/.test(q);
      });
      seedOwnerBlunderLines();
      renderAnalysis('/analysis?game_id=1&ply=2');
      return screen.getByTestId('analysis-mobile-footer');
    };

    expect(renderAtHeight(528).className).toMatch(/\bfixed\b/);
    cleanup();
    expect(renderAtHeight(430).className).not.toMatch(/\bfixed\b/);
  });

  it('mid from lg (1024-1199px): the in-column controls end in the More menu, no phone footer', () => {
    stubMatchMedia((q) => /max-width:\s*1199px/.test(q) || /min-width:\s*1024px/.test(q));
    seedOwnerBlunderLines();
    renderAnalysis('/analysis?game_id=1&ply=2');

    expect(screen.queryByTestId('analysis-mobile-footer')).toBeNull();
    const controls = screen.getByTestId('analysis-board-controls');
    expect(within(controls).getByTestId('analysis-btn-more')).toBeTruthy();
    // The More menu replaced the desktop flip button and the move-list header's PGN/FEN dropdown.
    expect(screen.queryByTestId('board-btn-flip')).toBeNull();
    expect(screen.queryByTestId('analysis-btn-paste')).toBeNull();
    expect(within(screen.getByTestId('analysis-movelist-header')).queryByRole('button')).toBeNull();
  });

  it('D-08: an inaccuracy ply offers no Best / Punish even with usable tactic-line data', () => {
    const base = buildExplainGame();
    libraryGameState.data = {
      ...base,
      flaw_markers: [...(base.flaw_markers ?? []), explainMarker(1, 'e5', false, 'inaccuracy')],
    };
    tacticLinesByPly.set(
      1,
      tacticLinesFixture({ allowed_moves: ['e5', 'Nf3'], flaw_move_san: 'e5', flaw_ply: 1 }),
    );
    renderAnalysis('/analysis?game_id=1&ply=1');
    // The strip may describe the move (an info row), but never offers the lines.
    expect(screen.queryByTestId('btn-analysis-explain-best')).toBeNull();
    for (const bar of screen.queryAllByTestId('analysis-explain-bar')) {
      expect(bar.dataset.state).toBe('info');
    }
  });

  it('free play shows no bar', () => {
    renderAnalysis('/analysis');
    expect(screen.queryByTestId('analysis-explain-bar')).toBeNull();
  });
});
