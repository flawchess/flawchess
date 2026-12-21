// @vitest-environment jsdom
/**
 * Train.solveLoop.test.tsx — the end-to-end gate for the Train solve loop:
 * start a session, guess-lock the board,
 * play exactly one move, and see server-verified guess + client-graded move
 * verdicts.
 *
 * `ChessBoard` is mocked (mirrors Bots.test.tsx's precedent) so the test
 * drives the real `onPieceDrop` prop directly via a stub button instead of
 * fighting react-chessboard's drag/click internals — the mock exposes the
 * `position` prop it received via a data attribute so the board-lock
 * assertion (drop before guess leaves position unchanged) is a real
 * behavioral check, not a DOM-drag simulation.
 *
 * A fake `globalThis.Worker` answers `uci`->`uciok`, `isready`->`readyok`,
 * and every `go` with `info ... score cp 20 ... pv e2e4` then
 * `bestmove e2e4` — the test always plays e2e4, so grading takes the
 * exact-match fast path (no second search needed to reach a verdict).
 */
import { PublishedRevealBar } from '@/components/train/__tests__/PublishedRevealBar';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  act,
  cleanup,
  configure,
  render,
  screen,
  waitFor,
  fireEvent,
} from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { waitForReveal } from '@/components/train/__tests__/revealTestUtils';
import { MemoryRouter } from 'react-router';
import { TooltipProvider } from '@/components/ui/tooltip';
import { saveTrainRevealCache } from '@/lib/trainRevealCache';
import type { CachedTrainReveal } from '@/lib/trainRevealCache';
import type {
  TrainSessionResponse,
  SolveResponse,
  SolvedResult,
  TrainProgressResponse,
  TrainSettingsResponse,
} from '@/types/train';
import type { UserProfile } from '@/types/users';
import { PHASE_251_PROGRESS_FIELDS } from '@/components/train/__tests__/trainProgressFixtures';

// Train.tsx is profile-gated (startSession() only fires
// once useUserProfile() resolves to a non-guest profile). This file's
// `@/api/client` mock spreads `...actual`, so `apiClient` is the REAL axios
// instance and useUserProfile would never resolve under jsdom — leaving
// `profile` undefined and startSession() permanently unfired. A settled
// non-guest profile keeps this tracer's existing assertions unchanged.
// `hasImportedGames` is also imported from this module by
// Train.tsx, so the whole-module mock above must provide it too — the
// literal `true` keeps this tracer on the has_games audience, matching every
// assertion in this file.
vi.mock('@/hooks/useUserProfile', () => ({
  useUserProfile: () => ({
    data: {
      is_guest: false,
    } as UserProfile,
    isError: false,
  }),
  hasImportedGames: () => true,
}));

// ─── ResizeObserver stub ────────────────────────────────────────────────────
// jsdom has no ResizeObserver; TrainSolveScreen's useFitBoardToViewport
// observes its board column with one (same per-file stub precedent as
// Bots.test.tsx / Analysis.test.tsx).

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as unknown as { ResizeObserver: typeof ResizeObserverStub }).ResizeObserver =
  ResizeObserverStub;

// ─── ChessBoard mock ────────────────────────────────────────────────────────

vi.mock('@/components/board/ChessBoard', () => ({
  ChessBoard: ({
    position,
    onPieceDrop,
  }: {
    position: string;
    onPieceDrop: (source: string, target: string) => boolean;
  }) => (
    <div data-testid="chessboard" data-position={position}>
      <button data-testid="test-drop-e2e4" onClick={() => onPieceDrop('e2', 'e4')}>
        drop e2e4
      </button>
    </div>
  ),
}));

// Flake fix: the per-test `}, 15000)` timeouts below were necessary but NOT
// sufficient. testing-library's async utilities carry their own, independent
// ceiling — `waitFor` defaults to 1000ms regardless of the Vitest test timeout —
// so on a loaded machine under the full parallel `vitest run` a single
// `waitFor` could blow while the test as a whole had 15s of headroom left. That
// surfaced as a bare `waitFor` stack with no assertion message. This file's
// slowest test measures ~6s even on an idle box, so give the async utils
// headroom proportional to the per-test budget.
const ASYNC_UTIL_TIMEOUT_MS = 10000;
configure({ asyncUtilTimeout: ASYNC_UTIL_TIMEOUT_MS });

// ─── trainApi mock ──────────────────────────────────────────────────────────

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

const SESSION_RESPONSE: TrainSessionResponse = {
  session_id: 1,
  session_date: '2026-07-25',
  expires_on: '2026-07-26',
  puzzle_count: 1,
  requested_count: 1,
  solved_count: 0,
  blob_pending_count: 0,
  puzzles: [
    { position: 1, game_id: 100, ply: 20, fen: START_FEN, side_to_move: 'white', last_move_uci: 'd7d5' },
  ],
  solved_results: [],
  own_puzzle_count: 5,
};

const SOLVE_RESPONSE: SolveResponse = {
  correct_guess: true,
  correct_move: true,
  move_quality: 'good',
  puzzle_type: 'sharp',
  item_status: 'active',
  streak: 1,
  due_date: '2026-07-28',
  session_complete: true,
};

// This tracer doesn't exercise the intro stepper, so the
// default fixture reports "already seen" (a past timestamp) — otherwise the
// solve screen's first puzzle would render the intro instead of the regular
// guess prompt this file's assertions expect.
const SETTINGS_RESPONSE: TrainSettingsResponse = {
  timezone: 'UTC',
  weekday_mask: 127,
  puzzles_per_session: 5,
  reminder_enabled: false,
  reminder_hour: 9,
  reminder_intent_at: null,
  intro_seen_at: '2026-01-01T00:00:00Z',
  reveal_tour_stage: 3,
  sr_explained_at: '2026-01-01T00:00:00Z',
  has_mobile_subscription: false,
};

// Phase 269: the mount reads GET /train/sessions/current and Start composes. `readSession` is
// the session the server's read returns (null: none yet); the compose resumes what the read
// saw, like the server does for an open session, else returns a fresh SESSION_RESPONSE.
let lastReadSession: TrainSessionResponse | null = null;
const readSession = vi.fn(async (): Promise<TrainSessionResponse | null> => SESSION_RESPONSE);
const getCurrentSession = vi.fn(async () => {
  lastReadSession = await readSession();
  return { today: '2026-07-25', session: lastReadSession };
});
const composeOrResumeSession = vi.fn(async () => lastReadSession ?? SESSION_RESPONSE);
const solvePuzzle = vi.fn(async () => SOLVE_RESPONSE);
// The keepalive transport of every non-Next review flush
// (fires from the deferred unmount flush at RTL cleanup, so it must exist).
// Every review flush uses the keepalive transport (Next too);
// the mock splits it by `exit` into these two spies.
const exitFlush = vi.fn<(sessionId: number, position: number, body: unknown) => void>();
const nextFlush = vi.fn<(sessionId: number, position: number, body: unknown) => void>();
const getSettings = vi.fn(async () => SETTINGS_RESPONSE);
// The level step's save (the only settings write these tests reach).
const updateSettings = vi.fn(async (body: unknown) => {
  void body;
  return SETTINGS_RESPONSE;
});
const revealPuzzle = vi.fn(async () => ({
  game_id: 100,
  ply: 20,
  fen: START_FEN,
  played_in_game_san: null,
  played_in_game_move_uci: null,
  puzzle_type: 'sharp' as const,
  source: 'sr_item' as const,
  has_tactic_lines: false,
}));

// TrainStreakCard (rendered by every non-loading/error landing state) calls
// useTrainProgress() -> trainApi.getProgress internally. Without a resolved
// mock it stays in its loading skeleton forever (no queryFn -> react-query
// never settles) — harmless for the earlier tests here (they never assert on
// the card), but the completed-session score regression test below DOES need
// the 'completed' landing's Points today line to actually resolve.
const DEFAULT_TRAIN_PROGRESS: TrainProgressResponse = {
  session_streak_count: 0,
  shield_level: 0,
  current_week_completed: 0,
  current_week_required: null,
  streak_reset_notice: false,
  mastered_count: 0,
  parked_count: 0,
  waiting_count: 0,
  pool_state: 'available',
  next_due_date: null,
  badge_visible: false,
  ...PHASE_251_PROGRESS_FIELDS,
};
const getProgress = vi.fn(async () => DEFAULT_TRAIN_PROGRESS);

// The landing's TrainLeaderboardCard calls trainApi.getLeaderboard.
// Empty boards, null viewers and null pass targets keep it inert here.
const EMPTY_LEADERBOARD_BOARD = { rows: [], viewer: null, last_week: null };
const getLeaderboard = vi.fn(async () => ({
  week_start: '2032-01-05',
  week_end: '2032-01-12',
  seconds_remaining: 388800,
  points: EMPTY_LEADERBOARD_BOARD,
  accuracy: EMPTY_LEADERBOARD_BOARD,
}));

// The landing's TrainMedalDialogHost calls trainApi.getUnclaimedMedals.
// An empty list keeps the dialog closed; claimMedals is never reached.
const getUnclaimedMedals = vi.fn(async () => ({ medals: [] }));
const claimMedals = vi.fn(async () => undefined);

// TrainReveal (mounted once the verdict lands) also fetches the
// game card via libraryApi.getGame — mocked to reject deterministically
// (fast, no real network call) since this tracer doesn't exercise the game
// card itself (that's TrainReveal.test.tsx's job).
vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return {
    ...actual,
    trainApi: {
      getCurrentSession: () => getCurrentSession(),
      composeOrResumeSession: () => composeOrResumeSession(),
      solvePuzzle: (sessionId: number, body: unknown) => solvePuzzle(sessionId, body),
      revealPuzzle: (sessionId: number, position: number) => revealPuzzle(sessionId, position),
      getSettings: () => getSettings(),
      updateSettings: (body: unknown) => updateSettings(body),
      getProgress: () => getProgress(),
      getLeaderboard: () => getLeaderboard(),
      getUnclaimedMedals: () => getUnclaimedMedals(),
      claimMedals: () => claimMedals(),
    },
    postReviewKeepalive: (sessionId: number, position: number, body: unknown) =>
      ((body as { exit?: string }).exit === 'next' ? nextFlush : exitFlush)(sessionId, position, body),
    libraryApi: {
      ...actual.libraryApi,
      getGame: vi.fn().mockRejectedValue(new Error('not exercised by this tracer')),
      getTacticLines: vi.fn().mockRejectedValue(new Error('not exercised by this tracer')),
    },
  };
});

// ─── Fake Worker ────────────────────────────────────────────────────────────

// Tracks the width from the last `setoption name MultiPV value N`
// message and emits one `info ... multipv K ...` line per requested rank on
// a mount search, still emitting a single rank for width-1 searches.
class FakeWorker {
  onmessage: ((e: MessageEvent<string>) => void) | null = null;
  terminated = false;
  goCount = 0;
  private width = 1;

  postMessage(msg: string | { progressPort: unknown }): void {
    // useStockfishEngine also hands the worker a
    // `{ progressPort }` MessageChannel port before the 'uci' handshake —
    // this fake has no progress-reporting to simulate, so it just ignores
    // any non-string payload.
    if (typeof msg !== 'string') return;
    if (msg === 'uci') {
      this.emit('uciok');
    } else if (msg === 'isready') {
      this.emit('readyok');
    } else if (msg.startsWith('setoption name MultiPV value ')) {
      const width = parseInt(msg.slice('setoption name MultiPV value '.length), 10);
      this.width = Number.isFinite(width) && width > 0 ? width : 1;
    } else if (msg.startsWith('go ')) {
      this.goCount += 1;
      queueMicrotask(() => {
        for (let rank = 1; rank <= this.width; rank++) {
          this.emit(`info depth 10 multipv ${rank} score cp ${20 - rank} nodes 1000 pv e2e4`);
        }
        this.emit('bestmove e2e4');
      });
    }
  }

  terminate(): void {
    this.terminated = true;
  }

  private emit(data: string): void {
    this.onmessage?.(new MessageEvent('message', { data }));
  }
}

let fakeWorker: FakeWorker;

// ─── Render helper ──────────────────────────────────────────────────────────

async function renderTrainPage() {
  const TrainPage = (await import('@/pages/Train')).default;
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <MemoryRouter initialEntries={['/train']}>
      <QueryClientProvider client={queryClient}>
        {/* The reveal bar's BoardControls use tooltips (the App shell provides this). */}
        <TooltipProvider>
          <TrainPage />
          {/* The stacked layout's reveal controls live in the shell's fixed bottom bar. */}
          <PublishedRevealBar />
        </TooltipProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe('Train solve loop (end-to-end tracer)', () => {
  beforeEach(() => {
    fakeWorker = new FakeWorker();
    vi.stubGlobal(
      'Worker',
      vi.fn(function (this: unknown) {
        return fakeWorker;
      }),
    );
    // Model a portrait tablet: `sm` up but below the side layout (collapsed verdict
    // strip, as the strip assertions below expect). The stacked layout publishes its
    // reveal controls to the shell's fixed bar, which PublishedRevealBar stands in for.
    vi.stubGlobal(
      'matchMedia',
      vi.fn().mockImplementation((query: string) => ({
        matches: query === '(min-width: 640px)',
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    );
    lastReadSession = null;
    readSession.mockClear();
    getCurrentSession.mockClear();
    composeOrResumeSession.mockClear();
    updateSettings.mockClear();
    getProgress.mockReset();
    getProgress.mockImplementation(async () => DEFAULT_TRAIN_PROGRESS);
    solvePuzzle.mockClear();
    revealPuzzle.mockClear();
    nextFlush.mockClear();
    exitFlush.mockClear();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    sessionStorage.clear();
    // useStockfishEngine writes a
    // `flawchess.engineAsset.seen.stockfish-wasm` localStorage flag on
    // readyok (markEngineAssetReady) — clear it so it cannot leak into a
    // later test's own localStorage.length assertions (jsdom's localStorage
    // persists across tests within a file unless explicitly cleared).
    localStorage.clear();
  });

  // Per-test timeout: this end-to-end tracer transforms/mounts the whole Train
  // page and flakes past Vitest's 5s default under the full parallel `vitest
  // run` on a loaded machine (passes alone in ~1s) — same failure shape as the
  // openings.tsv SAN-parity test, fixed the same way (timeout, not less
  // coverage).
  it('locks the board until a guess is committed, then grades exactly one move end to end', async () => {
    await renderTrainPage();

    // Train.tsx fires the session read automatically on mount (auto-entering
    // the LOOP is forbidden, not this read). The landing screen shows its
    // loading state until that resolves.
    await waitFor(() => expect(screen.getByTestId('btn-train-start')).not.toBeNull());
    // Phase 269: the mount only reads; it never composes (or stamps) a session.
    expect(getCurrentSession).toHaveBeenCalledTimes(1);
    expect(composeOrResumeSession).not.toHaveBeenCalled();
    // The landing asked for unclaimed medals (empty here), so
    // no medal dialog shows on the landing or once the loop is entered.
    await waitFor(() => expect(getUnclaimedMedals).toHaveBeenCalled());
    expect(screen.queryByTestId('train-medal-dialog')).toBeNull();
    fireEvent.click(screen.getByTestId('btn-train-start'));

    await waitFor(() => expect(screen.getByTestId('chessboard')).not.toBeNull());
    expect(screen.queryByTestId('train-medal-dialog')).toBeNull();
    // Start composes (or resumes) exactly once; the server stamps the press for
    // the activity dashboard in that same call.
    expect(composeOrResumeSession).toHaveBeenCalledTimes(1);
    expect(getCurrentSession).toHaveBeenCalledTimes(1);

    // Board-lock: a drop attempt BEFORE any guess is committed leaves the
    // rendered position unchanged.
    expect(screen.getByTestId('chessboard').getAttribute('data-position')).toBe(START_FEN);
    fireEvent.click(screen.getByTestId('test-drop-e2e4'));
    expect(screen.getByTestId('chessboard').getAttribute('data-position')).toBe(START_FEN);
    // No answer-key data requested before the attempt.
    expect(revealPuzzle).not.toHaveBeenCalled();

    // Commit the "critical" guess — the board unlocks.
    fireEvent.click(screen.getByTestId('btn-train-guess-critical'));

    // The drop is accepted (board-lock coverage for "after the guess" lives
    // in TrainSolveScreen.test.tsx; this tracer only proves the end-to-end
    // wire-up, not every intermediate board-position transition).
    await act(async () => {
      fireEvent.click(screen.getByTestId('test-drop-e2e4'));
    });

    await waitForReveal();
    // Below `lg` (the stub above) shows the collapsed verdict strip: its pill
    // is the puzzle total (guess 1 + good move 2).
    expect(screen.getByTestId('train-verdict-strip-points').textContent).toBe('+3');
    fireEvent.click(screen.getByTestId('train-verdict-strip'));
    expect(screen.getByTestId('train-bot-pill-guess').textContent).toBe('+1');
    // The move verdict is the expanded verdict's move pill (a good move scores 2),
    // not a separate row and no longer a check mark.
    expect(screen.getByTestId('train-bot-pill-move').textContent).toBe('+2');
    expect(screen.getByTestId('btn-train-next')).not.toBeNull();

    // Once the reveal opens, the board snaps back to the puzzle
    // position — the played move is reported in the verdict text above, not
    // left on the board.
    expect(screen.getByTestId('chessboard').getAttribute('data-position')).toBe(START_FEN);

    expect(solvePuzzle).toHaveBeenCalledTimes(1);
    const [sessionId, body] = solvePuzzle.mock.calls[0] as [number, Record<string, unknown>];
    expect(sessionId).toBe(1);
    expect(body).toMatchObject({ position: 1, guess: 'critical', played_move: 'e2e4', move_quality: 'good' });

    // The reveal's own best-line fetch DOES fire once the
    // verdict has landed — gated on the solve response being present, never
    // before it.
    await waitFor(() => expect(revealPuzzle).toHaveBeenCalledTimes(1));
    expect(revealPuzzle).toHaveBeenCalledWith(1, 1);
  }, 15000);

  it('no session yet: the landing offers Start, which composes with a spinner and then enters the loop (Phase 269)', async () => {
    readSession.mockResolvedValueOnce(null);
    let resolveCompose: (session: TrainSessionResponse) => void = () => undefined;
    composeOrResumeSession.mockImplementationOnce(
      () =>
        new Promise<TrainSessionResponse>((resolve) => {
          resolveCompose = resolve;
        }),
    );
    await renderTrainPage();

    await waitFor(() => expect(screen.getByTestId('btn-train-start')).not.toBeNull());
    expect(composeOrResumeSession).not.toHaveBeenCalled();
    expect(screen.queryByTestId('train-start-spinner')).toBeNull();

    fireEvent.click(screen.getByTestId('btn-train-start'));

    await waitFor(() => expect(screen.getByTestId('train-start-spinner')).not.toBeNull());
    expect((screen.getByTestId('btn-train-start') as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByTestId('chessboard')).toBeNull();

    await act(async () => {
      resolveCompose(SESSION_RESPONSE);
    });

    await waitFor(() => expect(screen.getByTestId('chessboard')).not.toBeNull());
    expect(composeOrResumeSession).toHaveBeenCalledTimes(1);
  });

  // Regression: the puzzles never asked for a level, so a user without rated games who started
  // there got puzzles from 1500-rated players under "players at your level" copy.
  describe('level step before a first puzzles session', () => {
    const NEEDS_LEVEL_PROGRESS: TrainProgressResponse = {
      ...DEFAULT_TRAIN_PROGRESS,
      modes: {
        ...DEFAULT_TRAIN_PROGRESS.modes,
        blunder_check: {
          ...DEFAULT_TRAIN_PROGRESS.modes.blunder_check,
          has_rated_games: false,
          needs_level: true,
        },
      },
    };

    beforeEach(() => {
      getProgress.mockImplementation(async () => NEEDS_LEVEL_PROGRESS);
    });

    it('Start asks for the level, saves it and only then composes', async () => {
      readSession.mockResolvedValueOnce(null);
      await renderTrainPage();
      await waitFor(() => expect(screen.getByTestId('btn-train-start')).not.toBeNull());

      fireEvent.click(screen.getByTestId('btn-train-start'));

      await waitFor(() => expect(screen.getByTestId('blunder-check-level-step')).not.toBeNull());
      expect(screen.getByTestId('blunder-check-level-effect').textContent).toContain(
        'your puzzles come from games of players at this level',
      );
      expect(screen.queryByTestId('btn-train-start')).toBeNull();
      expect(composeOrResumeSession).not.toHaveBeenCalled();
      // The settings must be in before Start can send the full-replace PUT.
      await waitFor(() =>
        expect(
          (screen.getByTestId('btn-blunder-check-level-start') as HTMLButtonElement).disabled,
        ).toBe(false),
      );

      fireEvent.click(screen.getByTestId('btn-blunder-check-level-advanced'));
      fireEvent.click(screen.getByTestId('btn-blunder-check-level-start'));

      await waitFor(() => expect(updateSettings).toHaveBeenCalledTimes(1));
      expect(updateSettings.mock.calls[0]?.[0]).toMatchObject({ blunder_check_level: 'advanced' });
      await waitFor(() => expect(screen.getByTestId('chessboard')).not.toBeNull());
      expect(composeOrResumeSession).toHaveBeenCalledTimes(1);
      // The save precedes the compose, so the session is built from the stored level.
      expect(updateSettings.mock.invocationCallOrder[0]).toBeLessThan(
        composeOrResumeSession.mock.invocationCallOrder[0] ?? 0,
      );
    });

    it('Back returns to the landing without saving or composing', async () => {
      readSession.mockResolvedValueOnce(null);
      await renderTrainPage();
      await waitFor(() => expect(screen.getByTestId('btn-train-start')).not.toBeNull());
      fireEvent.click(screen.getByTestId('btn-train-start'));
      await waitFor(() => expect(screen.getByTestId('blunder-check-level-step')).not.toBeNull());

      fireEvent.click(screen.getByTestId('btn-blunder-check-level-back'));

      await waitFor(() => expect(screen.getByTestId('btn-train-start')).not.toBeNull());
      expect(screen.queryByTestId('blunder-check-level-step')).toBeNull();
      expect(updateSettings).not.toHaveBeenCalled();
      expect(composeOrResumeSession).not.toHaveBeenCalled();
    });

    it('an open session starts without asking: its puzzles are already composed', async () => {
      await renderTrainPage();
      await waitFor(() => expect(screen.getByTestId('btn-train-start')).not.toBeNull());

      fireEvent.click(screen.getByTestId('btn-train-start'));

      await waitFor(() => expect(screen.getByTestId('chessboard')).not.toBeNull());
      expect(screen.queryByTestId('blunder-check-level-step')).toBeNull();
      expect(updateSettings).not.toHaveBeenCalled();
    });
  });

  it('resume: clicking "Resume session" enters the loop at the next unsolved puzzle', async () => {
    const REMAINING_FEN = 'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3';
    // Bug repro: the backend's resume path (load_session_puzzles)
    // returns ONLY the not-yet-attempted puzzles, ordered by position — NOT a
    // full 12-entry array with the first 7 already solved. A frontend that
    // seeds currentIndex from solved_count (7) indexes past the end of this
    // 1-entry array and never finds a puzzle, so the Resume click renders
    // nothing.
    readSession.mockResolvedValueOnce({
      session_id: 2,
      session_date: '2026-07-25',
      expires_on: '2026-07-26',
      puzzle_count: 12,
      requested_count: 12,
      solved_count: 7,
      blob_pending_count: 0,
      puzzles: [
        { position: 8, game_id: 200, ply: 30, fen: REMAINING_FEN, side_to_move: 'white', last_move_uci: 'c8e6' },
      ],
      solved_results: [],
      own_puzzle_count: 5,
    });

    await renderTrainPage();

    await waitFor(() => expect(screen.getByTestId('btn-train-resume')).not.toBeNull());
    expect(screen.getByTestId('btn-train-resume').textContent).toBe('Resume');
    expect(screen.getByTestId('train-launcher-badge-puzzles').textContent).toBe('5');
    fireEvent.click(screen.getByTestId('btn-train-resume'));

    // The click must actually enter the solve loop on the first remaining puzzle.
    await waitFor(() => expect(screen.getByTestId('chessboard')).not.toBeNull());
    expect(screen.getByTestId('chessboard').getAttribute('data-position')).toBe(REMAINING_FEN);
    // The progress indicator must count the 7 already-solved puzzles too.
    expect(screen.getByTestId('train-progress').textContent).toBe('8 of 12');
  });

  // Regression (FLAWCHESS-64): pressing Next used to leave TrainReveal mounted
  // for one commit with the NEXT puzzle's position and the PREVIOUS puzzle's
  // verdict (resetSolve runs in a puzzle-keyed effect, which React fires after
  // the child's query-subscribe effect). The reveal query key flipped to the
  // unattempted position and fetched, and the backend answered 409 "Puzzle not
  // yet attempted" — reported in production as an AxiosError on /train with
  // queryKey ["train-reveal", 69, 1].
  it('Next does not fetch the reveal for the next, unattempted puzzle (FLAWCHESS-64)', async () => {
    const NEXT_FEN = 'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3';
    readSession.mockResolvedValueOnce({
      session_id: 69,
      session_date: '2026-07-25',
      expires_on: '2026-07-26',
      puzzle_count: 2,
      requested_count: 2,
      solved_count: 0,
      blob_pending_count: 0,
      puzzles: [
        { position: 0, game_id: 100, ply: 20, fen: START_FEN, side_to_move: 'white', last_move_uci: 'd7d5' },
        { position: 1, game_id: 200, ply: 30, fen: NEXT_FEN, side_to_move: 'white', last_move_uci: 'c8e6' },
      ],
      solved_results: [],
      own_puzzle_count: 5,
    });
    solvePuzzle.mockResolvedValueOnce({ ...SOLVE_RESPONSE, session_complete: false });

    await renderTrainPage();
    await waitFor(() => expect(screen.getByTestId('btn-train-start')).not.toBeNull());
    fireEvent.click(screen.getByTestId('btn-train-start'));
    await waitFor(() => expect(screen.getByTestId('chessboard')).not.toBeNull());
    fireEvent.click(screen.getByTestId('btn-train-guess-critical'));
    await act(async () => {
      fireEvent.click(screen.getByTestId('test-drop-e2e4'));
    });
    await waitFor(() => expect(revealPuzzle).toHaveBeenCalledWith(69, 0));
    revealPuzzle.mockClear();

    fireEvent.click(screen.getByTestId('btn-train-next'));
    await waitFor(() => expect(screen.getByTestId('train-guess-prompt')).not.toBeNull());
    // The next puzzle has not been attempted — a reveal GET for it 409s.
    expect(revealPuzzle.mock.calls).toEqual([]);
    // The review flush for puzzle 0 went out before the loop advanced.
    expect(nextFlush).toHaveBeenCalledTimes(1);
    expect(nextFlush).toHaveBeenCalledWith(69, 0, expect.objectContaining({ exit: 'next' }));
    // Next set the Next-flushed guard, so the advance never also sends a keepalive flush.
    expect(exitFlush).not.toHaveBeenCalled();
  }, 15000);

  it('a resumed session with server-recorded solved_results shows the resumed score, not a restart from zero', async () => {
    const REMAINING_FEN = 'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3';
    const RESUMED_SESSION_ID = 3;
    // The resumed score comes entirely from the session response's own
    // `solved_results` — server data, not a device-local localStorage tally —
    // so the resumed sessionSolvedCount denominator (7 x TRAIN_POINTS_PER_PUZZLE
    // = 21) must combine with these SERVER-RECORDED outcomes, never
    // restart from 0. Seven entries summing to 10 points (three at 2 points
    // — correct guess + inaccuracy — plus four at 1 point — correct guess +
    // wrong move).
    const RESUMED_SOLVED_RESULTS: SolvedResult[] = [
      { correct_guess: true, move_quality: 'inaccuracy', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' },
      { correct_guess: true, move_quality: 'inaccuracy', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' },
      { correct_guess: true, move_quality: 'inaccuracy', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' },
      { correct_guess: true, move_quality: 'wrong', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' },
      { correct_guess: true, move_quality: 'wrong', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' },
      { correct_guess: true, move_quality: 'wrong', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' },
      { correct_guess: true, move_quality: 'wrong', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' },
    ];
    readSession.mockResolvedValueOnce({
      session_id: RESUMED_SESSION_ID,
      session_date: '2026-07-25',
      expires_on: '2026-07-26',
      puzzle_count: 12,
      requested_count: 12,
      solved_count: 7,
      blob_pending_count: 0,
      puzzles: [
        { position: 8, game_id: 200, ply: 30, fen: REMAINING_FEN, side_to_move: 'white', last_move_uci: 'c8e6' },
      ],
      solved_results: RESUMED_SOLVED_RESULTS,
      own_puzzle_count: 5,
    });

    await renderTrainPage();

    await waitFor(() => expect(screen.getByTestId('btn-train-resume')).not.toBeNull());
    fireEvent.click(screen.getByTestId('btn-train-resume'));

    await waitFor(() => expect(screen.getByTestId('train-session-score')).not.toBeNull());
    // The resumed score at once: a restored solve flies nothing in.
    expect(screen.getByTestId('train-session-score').textContent).toBe('10 pts');
  });

  it('REGRESSION: a completed session with server-recorded solved_results shows the correct non-zero score on a device that never saw the original solve responses', async () => {
    // The reproduced production bug: user 28, drill_sessions.id=27 — 6 solved
    // rows, 5 guess points + 9 move points = 14 of a possible 18. Before this
    // fix, `sessionScore` was seeded ONLY from a localStorage tally keyed by
    // session_id — a device that never itself ran the solve mutations (a
    // fresh mount, a second device, an incognito tab) rendered "0 of 18" for
    // the exact same session the solving device correctly showed "14 of 18"
    // for. This test asserts the correct total with browser storage
    // completely empty throughout — it is the case that must fail before the
    // useTrainSession fix (verified via a mutation check: reverting the
    // sessionScore seed in the session mutation's onSuccess back to a
    // constant 0 makes this assertion fail).
    expect(localStorage.length).toBe(0);
    const PROD_REPRO_SOLVED_RESULTS: SolvedResult[] = [
      { correct_guess: true, move_quality: 'good', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' }, // 1 + 2 = 3
      { correct_guess: true, move_quality: 'good', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' }, // 3
      { correct_guess: true, move_quality: 'good', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' }, // 3
      { correct_guess: true, move_quality: 'inaccuracy', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' }, // 1 + 1 = 2
      { correct_guess: true, move_quality: 'inaccuracy', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' }, // 2
      { correct_guess: false, move_quality: 'inaccuracy', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' }, // 0 + 1 = 1
    ]; // total = 3+3+3+2+2+1 = 14, max = 6 * TRAIN_POINTS_PER_PUZZLE (3) = 18
    readSession.mockResolvedValueOnce({
      session_id: 27,
      session_date: '2026-07-25',
      expires_on: '2026-07-26',
      puzzle_count: 6,
      requested_count: 6,
      solved_count: 6,
      blob_pending_count: 0,
      puzzles: [],
      solved_results: PROD_REPRO_SOLVED_RESULTS,
      own_puzzle_count: 5,
    });

    await renderTrainPage();

    await waitFor(() => expect(screen.getByTestId('train-launcher-done-puzzles')).not.toBeNull());
    expect(screen.getByTestId('train-launcher-done-puzzles').textContent).toBe('Done today, 14 points');
    // Never touched browser storage for the score — the whole point of this
    // test. The streak hero's last-seen snapshot is unrelated
    // cosmetic state and is the only key allowed.
    expect(
      Object.keys(localStorage).filter((k) => !k.startsWith('flawchess_train_streak_last_seen:')),
    ).toEqual([]);
    // Same per-test timeout precedent as the other whole-Train-page mounts in
    // this file (project_frontend_heavy_test_timeout_flake) — this test
    // mounts the full page including TrainStreakCard/TrainScheduleSettings,
    // which flakes past Vitest's 5s default under the full parallel run.
  }, 15000);

  // ─── Analyze -> browser back restores the solved reveal ──

  const SOLVED_FEN = START_FEN;
  const RESTORE_REMAINING_FEN =
    'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3';

  function makeCachedReveal(sessionId: number): CachedTrainReveal {
    return {
      sessionId,
      puzzle: {
        position: 1,
        game_id: 100,
        ply: 20,
        fen: SOLVED_FEN,
        side_to_move: 'white',
        last_move_uci: 'd7d5',
      },
      verdict: {
        correct_guess: true,
        correct_move: false,
        move_quality: 'wrong',
        puzzle_type: 'sharp',
        item_status: 'active',
        streak: 0,
        due_date: null,
        session_complete: false,
      },
      guess: 'critical',
      playedMoveUci: 'g1f3',
      gradeResult: {
        moveTier: 'wrong',
        bestMoveUci: 'e2e4',
        esBefore: 0.55,
        esAfter: 0.48,
        bestLine: { moves: ['e2e4', 'e7e5'], evalCp: 30, evalMate: null },
        playedLine: { moves: ['g1f3', 'd7d5'], evalCp: -10, evalMate: null },
      },
    };
  }

  it('mounts straight into the cached solved reveal after Analyze -> back, then Next continues the resumed loop', async () => {
    const SESSION_ID = 4;
    saveTrainRevealCache(makeCachedReveal(SESSION_ID));
    // The resumed session no longer contains the solved puzzle — only the
    // remaining one — exactly the state a real back-navigation lands in.
    readSession.mockResolvedValueOnce({
      session_id: SESSION_ID,
      session_date: '2026-07-25',
      expires_on: '2026-07-26',
      puzzle_count: 2,
      requested_count: 2,
      solved_count: 1,
      blob_pending_count: 0,
      puzzles: [
        { position: 2, game_id: 200, ply: 30, fen: RESTORE_REMAINING_FEN, side_to_move: 'white', last_move_uci: 'c8e6' },
      ],
      solved_results: [{ correct_guess: true, move_quality: 'wrong', source: 'sr_item', item_status: 'active', due_date: '2026-07-28' }],
      own_puzzle_count: 5,
    });

    await renderTrainPage();

    // No start/resume press — the reveal restores directly from the cache.
    await waitForReveal();
    expect(screen.getByTestId('chessboard').getAttribute('data-position')).toBe(SOLVED_FEN);
    // The restored puzzle is the most recently SOLVED one (1 of 2), not the
    // next unsolved (which the general formula would report as 2 of 2).
    expect(screen.getByTestId('train-progress').textContent).toBe('1 of 2');
    // Verdicts render from the cache: guess correct, move incorrect. The restored
    // strip is collapsed, so open it to read the pills.
    expect(screen.getByTestId('train-verdict-strip').getAttribute('aria-expanded')).toBe('false');
    expect(screen.getByTestId('train-verdict-strip-points').textContent).toBe('+1');
    fireEvent.click(screen.getByTestId('train-verdict-strip'));
    expect(screen.getByTestId('train-bot-pill-guess').textContent).toBe('+1');
    expect(screen.getByTestId('train-bot-pill-move').textContent).toBe('+0');
    // No mount grading search for an already-solved puzzle — the grading
    // engine handshakes but never receives a `go`. The
    // restored reveal's own eval bar DOES analyze the solved position (it
    // shares the same gate — `showReveal` — as the reveal panel itself,
    // and a restored reveal already has a landed verdict), so `goCount`
    // reaches exactly 1 from the eval bar's Worker — this harness stubs
    // every `new Worker()` call to the SAME `fakeWorker` singleton, so a
    // single shared counter covers every engine instance.
    await waitFor(() => expect(fakeWorker.goCount).toBe(1));

    // Next leaves restore mode: cache cleared, loop continues at the resumed
    // queue's head, and the fresh puzzle gets its own mount search (its own
    // eval bar stays off — no verdict yet), so the shared counter grows by
    // exactly one more.
    fireEvent.click(screen.getByTestId('btn-train-next'));
    await waitFor(() => expect(screen.getByTestId('train-guess-prompt')).not.toBeNull());
    expect(screen.getByTestId('chessboard').getAttribute('data-position')).toBe(RESTORE_REMAINING_FEN);
    expect(screen.getByTestId('train-progress').textContent).toBe('2 of 2');
    expect(sessionStorage.getItem('train_reveal_cache')).toBeNull();
    await waitFor(() => expect(fakeWorker.goCount).toBe(2));
  }, 15000);

  it('drops a cached reveal from a different session and shows the start screen instead', async () => {
    saveTrainRevealCache(makeCachedReveal(999));

    await renderTrainPage();

    // SESSION_RESPONSE's session_id is 1 — the 999 cache must be discarded.
    await waitFor(() => expect(screen.getByTestId('btn-train-start')).not.toBeNull());
    expect(screen.queryByTestId('train-reveal')).toBeNull();
    expect(sessionStorage.getItem('train_reveal_cache')).toBeNull();
  });
});
