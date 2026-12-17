// @vitest-environment jsdom
/**
 * BlunderCheckTab: the host composing on mount (resume, empty supply, failures, the
 * single-compose guard T-249-29 / T-251-22), the way out (`onExit`) and the no-analytics
 * guard (D-19), plus the drill loop.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import type { AxiosResponse } from 'axios';
import { act } from '@testing-library/react';
import { StrictMode, useState } from 'react';
import type { ReactElement } from 'react';
import { MemoryRouter, useLocation } from 'react-router';
import { TooltipProvider } from '@/components/ui/tooltip';
import {
  COIN_SOUND_MS,
  FEEDBACK_DISPLAY_MS,
  LEAD_IN_PLY_INTERVAL_MS,
  LEAD_IN_START_DELAY_MS,
  MOVE_REPLY_DELAY_MS,
  POINTS_FLIGHT_LAND_MS,
  applyUcis,
} from '@/lib/blunderCheckDrill';
import { buildTrainPuzzleAnalysisUrl } from '@/lib/analysisUrl';
import type {
  AnswerRequest,
  AnswerResponse,
  BetterMoveRequest,
  BetterMoveResponse,
  BlunderCheckSessionResponse,
  BlunderSolution,
  SessionResultResponse,
  WindowSolution,
  WindowStartResponse,
} from '@/types/blunderCheck';
import type {
  TrainProgressResponse,
  TrainSettingsResponse,
  TrainSettingsUpdate,
} from '@/types/train';
import {
  BLUNDER_CHECK_MODE,
  PHASE_251_PROGRESS_FIELDS,
} from '@/components/train/__tests__/trainProgressFixtures';

const SESSION: BlunderCheckSessionResponse = {
  session_id: 7,
  window_count: 6,
  current_position: 2,
  completed: false,
  session_points: 5,
  windows: [],
};
const SETTINGS: TrainSettingsResponse = {
  timezone: 'UTC',
  weekday_mask: 127,
  puzzles_per_session: 5,
  reminder_enabled: true,
  reminder_hour: 9,
  reminder_intent_at: '2026-01-01T00:00:00Z',
  intro_seen_at: '2026-01-01T00:00:00Z',
  reveal_tour_stage: 3,
  sr_explained_at: '2026-01-01T00:00:00Z',
  has_mobile_subscription: false,
  blunder_check_per_session: 6,
  blunder_check_level: null,
};

/**
 * A progress payload whose blunder-check row does (or does not) still need the level step.
 * `firstSessionDone` defaults to true: a user past the rules stepper, so the host composes on
 * mount. The rules tests pass false.
 */
function progressWith(needsLevel: boolean, firstSessionDone = true): TrainProgressResponse {
  return {
    ...PHASE_251_PROGRESS_FIELDS,
    modes: {
      ...PHASE_251_PROGRESS_FIELDS.modes,
      blunder_check: {
        ...BLUNDER_CHECK_MODE,
        needs_level: needsLevel,
        first_session_done: firstSessionDone,
      },
    },
  } as TrainProgressResponse;
}

const HTTP_CONFLICT = 409;
const HTTP_SERVER_ERROR = 500;
/** Bruno's rules stepper has five steps (`blunderCheckIntroSteps`). */
const RULES_STEP_COUNT = 5;
const LOAD_ERROR_COPY =
  'Failed to load blunder check. Something went wrong. Please try again in a moment.';

const getOpenSession = vi.fn(async (): Promise<BlunderCheckSessionResponse | null> => null);
const composeOrResumeSession = vi.fn(async (): Promise<BlunderCheckSessionResponse> => SESSION);
const startWindow = vi.fn<(sessionId: number, position: number) => Promise<WindowStartResponse>>();
const beginWindow = vi.fn<(sessionId: number, position: number) => Promise<WindowStartResponse>>();
const finishSession = vi.fn<(sessionId: number) => Promise<SessionResultResponse>>();
const answer = vi.fn<
  (sessionId: number, position: number, body: AnswerRequest) => Promise<AnswerResponse>
>();
const submitBetterMove = vi.fn<
  (sessionId: number, position: number, body: BetterMoveRequest) => Promise<BetterMoveResponse>
>();
const getSolution = vi.fn<(sessionId: number, position: number) => Promise<WindowSolution>>();
const getProgress = vi.fn<() => Promise<TrainProgressResponse>>();
const getSettings = vi.fn<() => Promise<TrainSettingsResponse>>();
const updateSettings = vi.fn<(body: TrainSettingsUpdate) => Promise<TrainSettingsResponse>>();

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return {
    ...actual,
    trainApi: {
      ...actual.trainApi,
      getProgress: () => getProgress(),
      getSettings: () => getSettings(),
      updateSettings: (body: TrainSettingsUpdate) => updateSettings(body),
    },
    blunderCheckApi: {
      getOpenSession: () => getOpenSession(),
      composeOrResumeSession: () => composeOrResumeSession(),
      startWindow: (sessionId: number, position: number) => startWindow(sessionId, position),
      beginWindow: (sessionId: number, position: number) => beginWindow(sessionId, position),
      answer: (sessionId: number, position: number, body: AnswerRequest) =>
        answer(sessionId, position, body),
      submitBetterMove: (sessionId: number, position: number, body: BetterMoveRequest) =>
        submitBetterMove(sessionId, position, body),
      getSolution: (sessionId: number, position: number) => getSolution(sessionId, position),
      finishSession: (sessionId: number) => finishSession(sessionId),
    },
  };
});

// The level step's option-change event (the host is the one blunder-check file allowed to track).
const trackFeature = vi.hoisted(() => vi.fn());
vi.mock('@/lib/analytics', async () => {
  const actual = await vi.importActual<typeof import('@/lib/analytics')>('@/lib/analytics');
  return { ...actual, trackFeature };
});

// One grading engine for the whole tab, scripted by the tests (no Worker in jsdom).
const engine = vi.hoisted(() => ({
  isReady: true,
  hasError: false,
  startGrading: vi.fn(),
  abortGrading: vi.fn(),
  restartEngine: vi.fn(),
  gradeMove: vi.fn(),
  startGameMoveSearch: vi.fn(),
  recheckMove: vi.fn(),
}));
vi.mock('@/hooks/useTrainGradingEngine', () => ({
  useTrainGradingEngine: () => engine,
}));
// The solution's move tree runs its own reveal engine; a static one stands in (no Worker in jsdom).
vi.mock('@/hooks/useStockfishEngine', () => ({
  useStockfishEngine: (options: { fen: string | null; enabled: boolean }) => ({
    evalCp: null,
    evalMate: null,
    pvLines: [],
    depth: 0,
    isAnalyzing: false,
    isReady: true,
    currentFen: options.enabled ? options.fen : null,
  }),
}));

// The error phase has no UI trigger until the drill component dispatches FAILED, so the
// "Back to start" test starts the reducer from an error state.
const drillStart = vi.hoisted(() => ({ errored: false }));
vi.mock('@/lib/blunderCheckDrill', async () => {
  const actual = await vi.importActual<typeof import('@/lib/blunderCheckDrill')>(
    '@/lib/blunderCheckDrill',
  );
  return {
    ...actual,
    get initialDrillState() {
      return drillStart.errored ? { phase: 'error', message: 'boom' } : actual.initialDrillState;
    },
  };
});

// The badge counts up unless the user prefers reduced motion; the end screen test wants the
// final number straight away.
// A test that wants the animated path flips `reducedMotion.current` for itself.
const reducedMotion = vi.hoisted(() => ({ current: true }));
vi.mock('@/lib/confetti', async () => {
  const actual = await vi.importActual<typeof import('@/lib/confetti')>('@/lib/confetti');
  return { ...actual, prefersReducedMotion: () => reducedMotion.current };
});

// The reveal action bar renders under the board from `sm` up (phones publish it to the fixed
// bottom bar, which these tests do not mount); jsdom has no matchMedia.
vi.mock('@/hooks/useIsDesktop', () => ({
  useIsDesktop: () => true,
  useIsSmUp: () => true,
  useIsTrainSideLayout: () => true,
  useIsTrainSideBand: () => false,
  useIsPortraitSmBand: () => false,
  useIsTrainShortSide: () => false,
  useIsTrainBandBar: () => false,
  useTrainBoardGutter: (defaultPx: number) => defaultPx,
}));

const playSound = vi.hoisted(() => vi.fn());
const unlockAudio = vi.hoisted(() => vi.fn());
vi.mock('@/lib/sounds', async () => {
  const actual = await vi.importActual<typeof import('@/lib/sounds')>('@/lib/sounds');
  return { ...actual, playSound, unlockAudio };
});

// A light board: the FEN and the drawn arrows are what the drill decides. The latest drop
// handler is kept so a test can play a move the way the real board reports it.
const boardDrop = vi.hoisted(() => ({
  current: null as null | ((from: string, to: string) => boolean),
}));
vi.mock('@/components/board/ChessBoard', () => ({
  ChessBoard: ({
    position,
    lastMove,
    arrows,
    flipped,
    onPieceDrop,
  }: {
    position: string;
    lastMove?: { from: string; to: string } | null;
    arrows?: { startSquare: string; endSquare: string }[];
    flipped?: boolean;
    onPieceDrop?: (from: string, to: string) => boolean;
  }) => {
    boardDrop.current = onPieceDrop ?? null;
    return (
      <div
        data-testid="board-mock"
        data-position={position}
        data-last-move={lastMove ? `${lastMove.from}${lastMove.to}` : ''}
        data-flipped={flipped ? 'true' : 'false'}
        data-arrows={(arrows ?? []).map((a) => `${a.startSquare}${a.endSquare}`).join(',')}
      />
    );
  },
}));

import { BlunderCheckTab } from '@/components/train/blunder-check/BlunderCheckTab';

/** Renders the router's current location so a test can assert where Analyze navigated. */
function LocationProbe() {
  const location = useLocation();
  return <div data-testid="location-probe">{`${location.pathname}${location.search}`}</div>;
}

function httpError(status: number, detail?: string): AxiosError {
  return new AxiosError('failed', 'ERR_BAD_REQUEST', undefined, undefined, {
    status,
    data: detail === undefined ? undefined : { detail },
  } as AxiosResponse);
}

function renderTab(
  onImmersiveChange: (immersive: boolean) => void = vi.fn(),
  onExit: () => void = vi.fn(),
  { strict = false }: { strict?: boolean } = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const tree = (
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <TooltipProvider>
          <BlunderCheckTab onImmersiveChange={onImmersiveChange} onExit={onExit} />
          <LocationProbe />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
  return render(strict ? <StrictMode>{tree}</StrictMode> : tree);
}

beforeEach(() => {
  drillStart.errored = false;
  getOpenSession.mockReset();
  getOpenSession.mockImplementation(async () => null);
  composeOrResumeSession.mockReset();
  composeOrResumeSession.mockImplementation(async () => SESSION);
  getProgress.mockReset();
  getProgress.mockImplementation(async () => progressWith(false));
  getSettings.mockReset();
  getSettings.mockImplementation(async () => SETTINGS);
  updateSettings.mockReset();
  updateSettings.mockImplementation(async (body) => ({
    ...SETTINGS,
    blunder_check_level: body.blunder_check_level ?? null,
  }));
  trackFeature.mockReset();
  startWindow.mockReset();
  // Never resolves by default: a test that needs a window supplies its own response.
  startWindow.mockImplementation(() => new Promise(() => {}));
  // Mirrors the server: Ready answers with the latest start payload past the gate. It never
  // touches the startWindow mock, whose call counts several tests assert.
  beginWindow.mockReset();
  beginWindow.mockImplementation(async () => {
    const lastStart = startWindow.mock.results[startWindow.mock.results.length - 1];
    if (lastStart === undefined || lastStart.type !== 'return') return new Promise(() => {});
    return { ...(await lastStart.value), awaiting_ready: false };
  });
  answer.mockReset();
  submitBetterMove.mockReset();
  getSolution.mockReset();
  getSolution.mockImplementation(async () => BLUNDER_SOLUTION);
  engine.hasError = false;
  engine.startGrading.mockReset();
  engine.restartEngine.mockReset();
  engine.gradeMove.mockReset();
  engine.startGameMoveSearch.mockReset();
  engine.startGameMoveSearch.mockImplementation(async (_fen: string, uci: string) => ({
    moves: [uci],
    evalCp: 10,
    evalMate: null,
  }));
  boardDrop.current = null;
  playSound.mockReset();
  finishSession.mockReset();
});

afterEach(() => {
  cleanup();
  sessionStorage.clear();
});

describe('composing on mount', () => {
  it('composes the session once on mount and shows a loading line meanwhile', async () => {
    composeOrResumeSession.mockImplementation(() => new Promise(() => {}));
    renderTab();

    expect(screen.getByTestId('blunder-check-composing')).not.toBeNull();
    await waitFor(() => expect(composeOrResumeSession).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('blunder-check-btn-back')).toBeNull();
  });

  it('a resumed session shows its open window and points', async () => {
    getOpenSession.mockImplementation(async () => SESSION);
    renderTab();

    await waitFor(() =>
      expect(screen.getByTestId('blunder-check-window-counter').textContent).toBe('3 of 6'),
    );
    expect(screen.getByTestId('train-session-score').textContent).toBe('5 pts');
    expect(composeOrResumeSession).toHaveBeenCalledTimes(1);
  });

  it('a 409 from compose says there are no windows yet, and Back leaves the host', async () => {
    composeOrResumeSession.mockImplementation(async () => {
      throw httpError(HTTP_CONFLICT);
    });
    const onExit = vi.fn();
    renderTab(vi.fn(), onExit);

    await waitFor(() =>
      expect(screen.getByTestId('blunder-check-none-available').textContent).toBe(
        'No blunder-check sequences are available yet. Import and analyze more games, then try again.',
      ),
    );
    expect(screen.queryByTestId('blunder-check-compose-error')).toBeNull();
    fireEvent.click(screen.getByTestId('blunder-check-btn-back'));
    expect(onExit).toHaveBeenCalledTimes(1);
  });

  it('a non-409 compose failure shows the generic load error with a Back button', async () => {
    composeOrResumeSession.mockImplementation(async () => {
      throw httpError(HTTP_SERVER_ERROR);
    });
    const onExit = vi.fn();
    renderTab(vi.fn(), onExit);

    await waitFor(() =>
      expect(screen.getByTestId('blunder-check-compose-error').textContent).toBe(LOAD_ERROR_COPY),
    );
    expect(screen.queryByTestId('blunder-check-none-available')).toBeNull();
    fireEvent.click(screen.getByTestId('blunder-check-btn-back'));
    expect(onExit).toHaveBeenCalledTimes(1);
  });
});

describe('rules stepper before a first session (Phase 282 D-26, AC-13)', () => {
  it('shows Bruno\'s steps instead of composing, and its last button starts the session', async () => {
    getProgress.mockImplementation(async () => progressWith(false, false));
    const onImmersiveChange = vi.fn();
    renderTab(onImmersiveChange);

    await screen.findByTestId('train-rules-blunder-check');
    expect(composeOrResumeSession).not.toHaveBeenCalled();
    expect(screen.queryByTestId('blunder-check-composing')).toBeNull();
    // Immersive from the first paint: the tab bar does not show above the rules.
    expect(onImmersiveChange).toHaveBeenLastCalledWith(true);
    // What the mode trains comes first, for users who skipped the card's text (D-36).
    expect(screen.getByTestId('train-rules-text-blunder-check').textContent).toContain(
      'checking every move before they play it',
    );
    expect(screen.getByTestId('blunder-check-window-counter').textContent).toBe(
      `1 of ${RULES_STEP_COUNT}`,
    );
    const seen: string[] = [];
    for (let step = 1; step < RULES_STEP_COUNT; step += 1) {
      fireEvent.click(screen.getByTestId('btn-train-rules-next-blunder-check'));
      seen.push(screen.getByTestId('train-rules-text-blunder-check').textContent ?? '');
    }
    expect(seen[0]).toContain('Sequences of moves are replayed on the board.');
    // The flow, not the scoring: the point rules stay on the mode card.
    expect(seen.join(' ')).not.toContain('point');
    expect(seen.join(' ')).toMatch(/You have \d+ seconds\./);
    expect(composeOrResumeSession).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId('btn-train-rules-done-blunder-check'));
    await waitFor(() => expect(composeOrResumeSession).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('train-rules-blunder-check')).toBeNull();
  });

  it('Back on the first step leaves the host without composing', async () => {
    getProgress.mockImplementation(async () => progressWith(false, false));
    const onExit = vi.fn();
    renderTab(vi.fn(), onExit);

    fireEvent.click(await screen.findByTestId('btn-train-rules-back-blunder-check'));
    expect(onExit).toHaveBeenCalledTimes(1);
    expect(composeOrResumeSession).not.toHaveBeenCalled();
  });

  it('is skipped once a session has been finished', async () => {
    getProgress.mockImplementation(async () => progressWith(false, true));
    renderTab();

    await waitFor(() => expect(composeOrResumeSession).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('train-rules-blunder-check')).toBeNull();
  });

  it('is skipped on a resume: a session under way was started past the rules', async () => {
    getProgress.mockImplementation(async () => {
      const progress = progressWith(false, false);
      return {
        ...progress,
        modes: {
          ...progress.modes,
          blunder_check: { ...progress.modes.blunder_check, state: 'in_progress' },
        },
      };
    });
    renderTab();

    await waitFor(() => expect(composeOrResumeSession).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('train-rules-blunder-check')).toBeNull();
  });

  it('comes after the level step for a user who needs both', async () => {
    getProgress.mockImplementation(async () => progressWith(true, false));
    renderTab();

    await screen.findByTestId('blunder-check-level-step');
    expect(screen.queryByTestId('train-rules-blunder-check')).toBeNull();
    await waitFor(() =>
      expect(
        (screen.getByTestId('btn-blunder-check-level-start') as HTMLButtonElement).disabled,
      ).toBe(false),
    );
    fireEvent.click(screen.getByTestId('btn-blunder-check-level-start'));

    await screen.findByTestId('train-rules-blunder-check');
    expect(updateSettings).toHaveBeenCalledTimes(1);
    expect(composeOrResumeSession).not.toHaveBeenCalled();
  });
});

describe('level step (D-20)', () => {
  beforeEach(() => {
    getProgress.mockImplementation(async () => progressWith(true));
  });

  it('shows the level step instead of composing when the server says a level is needed', async () => {
    renderTab();

    await screen.findByTestId('blunder-check-level-step');
    expect(
      screen.getByTestId('btn-blunder-check-level-intermediate').getAttribute('aria-pressed'),
    ).toBe('true');
    expect(composeOrResumeSession).not.toHaveBeenCalled();
    expect(screen.queryByTestId('blunder-check-composing')).toBeNull();
  });

  it('saves the picked level first and composes only after the save succeeded', async () => {
    renderTab();

    await screen.findByTestId('blunder-check-level-step');
    await waitFor(() =>
      expect(
        (screen.getByTestId('btn-blunder-check-level-start') as HTMLButtonElement).disabled,
      ).toBe(false),
    );
    fireEvent.click(screen.getByTestId('btn-blunder-check-level-advanced'));
    fireEvent.click(screen.getByTestId('btn-blunder-check-level-start'));

    await waitFor(() => expect(composeOrResumeSession).toHaveBeenCalledTimes(1));
    expect(updateSettings).toHaveBeenCalledTimes(1);
    // The PUT carries the stored schedule values plus the picked level.
    expect(updateSettings.mock.calls[0]?.[0]).toMatchObject({
      weekday_mask: SETTINGS.weekday_mask,
      puzzles_per_session: SETTINGS.puzzles_per_session,
      reminder_enabled: SETTINGS.reminder_enabled,
      reminder_hour: SETTINGS.reminder_hour,
      reminder_intent_at: SETTINGS.reminder_intent_at,
      blunder_check_level: 'advanced',
    });
    expect(updateSettings.mock.invocationCallOrder[0]).toBeLessThan(
      composeOrResumeSession.mock.invocationCallOrder[0] ?? 0,
    );
    expect(trackFeature).toHaveBeenCalledWith('option-change', {
      target: 'train-blunder-check-level',
      value: 'advanced',
    });
  });

  it('a failed level save shows the inline error with a retry and does not compose', async () => {
    updateSettings.mockImplementationOnce(async () => {
      throw httpError(HTTP_SERVER_ERROR);
    });
    renderTab();

    await screen.findByTestId('blunder-check-level-step');
    await waitFor(() =>
      expect(
        (screen.getByTestId('btn-blunder-check-level-start') as HTMLButtonElement).disabled,
      ).toBe(false),
    );
    fireEvent.click(screen.getByTestId('btn-blunder-check-level-start'));

    await screen.findByTestId('blunder-check-level-error');
    expect(composeOrResumeSession).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId('btn-blunder-check-level-start'));
    await waitFor(() => expect(composeOrResumeSession).toHaveBeenCalledTimes(1));
    expect(updateSettings).toHaveBeenCalledTimes(2);
  });

  it('Back on the level step leaves the host without saving or composing', async () => {
    const onExit = vi.fn();
    renderTab(vi.fn(), onExit);

    fireEvent.click(await screen.findByTestId('btn-blunder-check-level-back'));

    expect(onExit).toHaveBeenCalledTimes(1);
    expect(updateSettings).not.toHaveBeenCalled();
    expect(composeOrResumeSession).not.toHaveBeenCalled();
  });

  it('waits for the progress response before composing', async () => {
    let resolveProgress: (progress: TrainProgressResponse) => void = () => {};
    getProgress.mockImplementation(
      () => new Promise<TrainProgressResponse>((resolve) => (resolveProgress = resolve)),
    );
    renderTab();

    expect(screen.getByTestId('blunder-check-composing')).not.toBeNull();
    await act(async () => {});
    expect(composeOrResumeSession).not.toHaveBeenCalled();

    await act(async () => resolveProgress(progressWith(false)));
    await waitFor(() => expect(composeOrResumeSession).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('blunder-check-level-step')).toBeNull();
    expect(updateSettings).not.toHaveBeenCalled();
  });

  it('a progress failure shows the load error with Back instead of composing blind', async () => {
    getProgress.mockImplementation(async () => {
      throw httpError(HTTP_SERVER_ERROR);
    });
    const onExit = vi.fn();
    renderTab(vi.fn(), onExit);

    await screen.findByTestId('blunder-check-compose-error');
    expect(composeOrResumeSession).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId('blunder-check-btn-back'));
    expect(onExit).toHaveBeenCalledTimes(1);
  });
});

describe('no level step when none is needed', () => {
  it('composes on mount with no level screen and no settings write', async () => {
    renderTab();

    await waitFor(() => expect(composeOrResumeSession).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('blunder-check-level-step')).toBeNull();
    expect(updateSettings).not.toHaveBeenCalled();
  });
});

describe('single compose (T-249-29, T-251-22)', () => {
  it('sends one compose request even when the mount effect runs twice (StrictMode)', async () => {
    composeOrResumeSession.mockImplementation(() => new Promise(() => {}));
    renderTab(vi.fn(), vi.fn(), { strict: true });

    await waitFor(() => expect(composeOrResumeSession).toHaveBeenCalledTimes(1));
    await act(async () => {});
    expect(composeOrResumeSession).toHaveBeenCalledTimes(1);
  });
});

describe('error phase', () => {
  it('Back leaves the host', async () => {
    drillStart.errored = true;
    const onExit = vi.fn();
    renderTab(vi.fn(), onExit);

    expect(screen.getByTestId('blunder-check-error').textContent).toContain(LOAD_ERROR_COPY);
    fireEvent.click(screen.getByTestId('blunder-check-btn-reset'));

    expect(onExit).toHaveBeenCalledTimes(1);
  });
});

describe('immersive reporting', () => {
  it('is immersive from the first paint (composing) and clears on unmount', async () => {
    composeOrResumeSession.mockImplementation(() => new Promise(() => {}));
    const onImmersiveChange = vi.fn();
    const { unmount } = renderTab(onImmersiveChange);

    await screen.findByTestId('blunder-check-composing');
    expect(onImmersiveChange).toHaveBeenLastCalledWith(true);
    unmount();
    expect(onImmersiveChange).toHaveBeenLastCalledWith(false);
  });
});

// ─── The window loop (fake timers) ───────────────────────────────────────────

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const LEAD_IN = ['e2e4', 'e7e5'];
const PROMPT_UCI = 'g1f3';
const REPLY_UCI = 'b8c6';
const NEXT_PROMPT_UCI = 'f1c4';
const FRESH_TIMER_MS = 10_000;
/** The first judged move, already answered correctly (a resumed window carries it). */
const ANSWERED_FIRST_MOVE: WindowStartResponse['answered'] = [
  {
    move_index: 1,
    move_uci: PROMPT_UCI,
    reply_uci: REPLY_UCI,
    result: 'correct_safe',
    points_awarded: 1,
  },
];
/** The position before the judged move: 1. e4 e5 played, white to move. */
const PRE_BLUNDER_FEN = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2';
const KEY_UCI = 'd2d4';
const ANALYSIS_GAME_ID = 55;
const ANALYSIS_PLY = 4;
/** What the server hands out after a caught blunder (plan 04's better_move). */
const BETTER_MOVE_TASK = { fen: PRE_BLUNDER_FEN, key_uci: KEY_UCI, server_graded_moves: [] };
const BLUNDER_SOLUTION: BlunderSolution = {
  kind: 'blunder',
  outcome: 'caught',
  is_own: true,
  window_case: 'allowed',
  game_id: ANALYSIS_GAME_ID,
  analysis_ply: ANALYSIS_PLY,
  fen: PRE_BLUNDER_FEN,
  blunder_uci: PROMPT_UCI,
  key_uci: KEY_UCI,
  better_move_uci: KEY_UCI,
  better_move_tier: 'good',
  server_graded_moves: [],
  game_info: null,
  window_points: 3,
  safe_points: 0,
  blunder_points: 2,
  better_move_points: 1,
  feedback: null,
};
const TWO_WINDOW_SESSION: BlunderCheckSessionResponse = {
  session_id: 7,
  window_count: 2,
  current_position: 0,
  completed: false,
  session_points: 0,
  windows: [],
};

function windowStart(overrides: Partial<WindowStartResponse> = {}): WindowStartResponse {
  return {
    position: 0,
    start_fen: START_FEN,
    orientation: 'white',
    lead_in_ucis: LEAD_IN,
    prior_uci: null,
    answered: [],
    prompt: { move_index: 1, move_uci: PROMPT_UCI },
    timer_remaining_ms: FRESH_TIMER_MS,
    move_timer_seconds: 10,
    window_points: 0,
    session_points: 0,
    better_move: null,
    // What start returns for a fresh window: paused on the Ready gate.
    awaiting_ready: true,
    outcome: null,
    ...overrides,
  };
}

function gradedAnswer(overrides: Partial<AnswerResponse> = {}): AnswerResponse {
  return {
    move_index: 1,
    result: 'correct_safe',
    points_awarded: 1,
    window_points: 1,
    session_points: 1,
    window_ended: false,
    outcome: null,
    reply_uci: REPLY_UCI,
    next_prompt: { move_index: 2, move_uci: NEXT_PROMPT_UCI },
    timer_remaining_ms: FRESH_TIMER_MS,
    better_move: null,
    ...overrides,
  };
}

/** Just past the gain badge's landing: the coin is queued at the landing itself (a 0 ms timer). */
const LANDED_MS = POINTS_FLIGHT_LAND_MS + 1;

/** Moves fake time forward and lets the resulting promises and renders settle. */
async function advance(ms: number): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function boardFen(): string {
  return screen.getByTestId('board-mock').getAttribute('data-position') ?? '';
}

function boardArrows(): string {
  return screen.getByTestId('board-mock').getAttribute('data-arrows') ?? '';
}

function buttonDisabled(testId: string): boolean {
  return (screen.getByTestId(testId) as HTMLButtonElement).disabled;
}

/** Presses Ready on the gate and lets the begin request resolve. */
async function pressReady(): Promise<void> {
  fireEvent.click(screen.getByTestId('blunder-check-btn-ready'));
  await advance(50);
}

/** Starts a session, presses Ready and plays the lead-in so the first prompt is open. */
async function reachFirstPrompt(): Promise<void> {
  renderTab();
  await advance(50);
  await advance(50);
  await pressReady();
  // One advance per tick: each tick's timer is scheduled by an effect after a render, which
  // only happens when the act scope of the previous advance closes.
  await advance(LEAD_IN_START_DELAY_MS);
  for (let ply = 0; ply < LEAD_IN.length; ply += 1) {
    await advance(LEAD_IN_PLY_INTERVAL_MS);
  }
}

describe('window loop', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    composeOrResumeSession.mockImplementation(async () => TWO_WINDOW_SESSION);
    startWindow.mockImplementation(async () => windowStart());
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('replays the lead-in, then shows the arrow with the piece still on its source square', async () => {
    renderTab();
    await advance(50);
    await advance(50);

    expect(startWindow).toHaveBeenCalledWith(7, 0);
    // Ready gate: the start position, no arrow, no timer, no answering, only Ready.
    expect(boardFen()).toBe(START_FEN);
    expect(boardArrows()).toBe('');
    expect(buttonDisabled('blunder-check-btn-ready')).toBe(false);
    expect(screen.queryByTestId('blunder-check-btn-safe')).toBeNull();
    expect(screen.queryByTestId('blunder-check-timer')).toBeNull();

    await pressReady();
    // Lead-in: nothing played yet, no arrow, no answering.
    expect(boardFen()).toBe(START_FEN);
    expect(boardArrows()).toBe('');
    expect(buttonDisabled('blunder-check-btn-safe')).toBe(true);

    await advance(LEAD_IN_START_DELAY_MS);
    expect(boardFen()).toBe(applyUcis(START_FEN, LEAD_IN.slice(0, 1)));
    await advance(LEAD_IN_PLY_INTERVAL_MS);
    expect(boardFen()).toBe(applyUcis(START_FEN, LEAD_IN));
    expect(boardArrows()).toBe('');

    // The hand-over tick opens the prompt: the judged move is only an arrow.
    await advance(LEAD_IN_PLY_INTERVAL_MS);
    expect(boardFen()).toBe(applyUcis(START_FEN, LEAD_IN));
    expect(boardArrows()).toBe('g1f3');
    expect(screen.getByText('Good move or blunder?')).not.toBeNull();
    expect(buttonDisabled('blunder-check-btn-safe')).toBe(false);
    expect(buttonDisabled('blunder-check-btn-blunder')).toBe(false);
  });

  it('unlocks audio in the Ready tap, so the first replayed move is heard', async () => {
    renderTab();
    await advance(50);
    await advance(50);
    unlockAudio.mockClear();
    await pressReady();
    expect(unlockAudio).toHaveBeenCalledTimes(1);
  });

  it('plays a move sound for every lead-in ply, the prompted move and the reply, and the question sound for each arrow', async () => {
    answer.mockImplementation(async () => gradedAnswer());
    await reachFirstPrompt();
    const moveSounds = (): number =>
      playSound.mock.calls.filter(([event]) => event === 'move').length;
    const questionSounds = (): number =>
      playSound.mock.calls.filter(([event]) => event === 'question').length;
    // The lead-in plies, then the first prompt's arrow.
    expect(moveSounds()).toBe(LEAD_IN.length);
    expect(questionSounds()).toBe(1);

    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(50);
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(MOVE_REPLY_DELAY_MS);
    await advance(MOVE_REPLY_DELAY_MS);
    // The prompted move and the reply, then the next prompt's arrow.
    expect(moveSounds()).toBe(LEAD_IN.length + 2);
    expect(questionSounds()).toBe(2);
  });

  it('a graded Good plays the move and then the reply, then shows the next arrow', async () => {
    answer.mockImplementation(async () => gradedAnswer());
    await reachFirstPrompt();

    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(0);

    expect(answer).toHaveBeenCalledTimes(1);
    const call = answer.mock.calls[0];
    expect(call?.[0]).toBe(7);
    expect(call?.[1]).toBe(0);
    expect(call?.[2]).toMatchObject({ move_index: 1, answer: 'safe' });
    expect(typeof call?.[2].client_elapsed_ms).toBe('number');
    // The server's point is shown straight away, over the board; it is still flying to the
    // session score, which counts it only once it lands.
    expect(screen.getByTestId('train-points-flash').textContent).toBe('+1');
    expect(screen.getByTestId('train-session-score').textContent).toBe('0 pts');
    // Feedback: the move is still not on the board.
    expect(boardFen()).toBe(applyUcis(START_FEN, LEAD_IN));

    await advance(FEEDBACK_DISPLAY_MS);
    await advance(MOVE_REPLY_DELAY_MS);
    expect(boardFen()).toBe(applyUcis(START_FEN, [...LEAD_IN, PROMPT_UCI]));
    expect(boardArrows()).toBe('');

    await advance(MOVE_REPLY_DELAY_MS);
    expect(boardFen()).toBe(applyUcis(START_FEN, [...LEAD_IN, PROMPT_UCI, REPLY_UCI]));
    expect(boardArrows()).toBe('f1c4');
    expect(buttonDisabled('blunder-check-btn-safe')).toBe(false);
  });

  it('a window-ending answer without a better-move task lands on the solution, and Next starts the next window', async () => {
    // A false alarm is a real no-task ending: a missed blunder now gets the better-move step.
    answer.mockImplementation(async () =>
      gradedAnswer({
        result: 'false_alarm',
        points_awarded: 0,
        window_points: 0,
        session_points: 3,
        window_ended: true,
        outcome: 'false_alarm',
        reply_uci: null,
        next_prompt: null,
        timer_remaining_ms: null,
      }),
    );
    getSolution.mockImplementation(async () => ({
      kind: 'false_alarm',
      outcome: 'false_alarm',
      is_own: true,
      game_id: ANALYSIS_GAME_ID,
      analysis_ply: ANALYSIS_PLY,
      flagged_uci: PROMPT_UCI,
      fen: PRE_BLUNDER_FEN,
      key_uci: KEY_UCI,
      game_info: null,
      window_points: 0,
    }));
    await reachFirstPrompt();

    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(0);
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);

    // A false alarm skips the better-move step.
    expect(screen.queryByTestId('blunder-check-better-move')).toBeNull();
    expect(getSolution).toHaveBeenCalledWith(7, 0);
    expect(screen.getByTestId('blunder-check-solution-heading')).not.toBeNull();
    expect(screen.queryByTestId('blunder-check-btn-safe')).toBeNull();
    expect(screen.getByTestId('train-session-score').textContent).toBe('3 pts');

    startWindow.mockImplementation(async () =>
      windowStart({ position: 1, session_points: 3 }),
    );
    fireEvent.click(screen.getByTestId('btn-train-next'));
    await advance(50);

    expect(startWindow).toHaveBeenLastCalledWith(7, 1);
    expect(screen.getByTestId('blunder-check-window-counter').textContent).toBe('2 of 2');
  });

  it('the countdown does not start during the lead-in or the move + reply animation', async () => {
    answer.mockImplementation(async () => gradedAnswer());
    renderTab();
    await advance(50);
    await advance(50);
    await pressReady();
    await advance(LEAD_IN_START_DELAY_MS);
    expect(screen.getByTestId('blunder-check-timer').textContent).toBe('10');
    await advance(LEAD_IN_PLY_INTERVAL_MS);
    expect(screen.getByTestId('blunder-check-timer').textContent).toBe('10');
    await advance(LEAD_IN_PLY_INTERVAL_MS);
    // The prompt is open and the clock now runs.
    await advance(3_000);
    expect(screen.getByTestId('blunder-check-timer').textContent).toBe('7');

    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(0);
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(MOVE_REPLY_DELAY_MS);
    await advance(MOVE_REPLY_DELAY_MS);
    // The next prompt starts with the server's full countdown, not what was left before.
    expect(screen.getByTestId('blunder-check-timer').textContent).toBe('10');
  });

  it('never says "your move" during the drill (D-09)', async () => {
    renderTab();
    await advance(50);
    await advance(50);
    // The Ready gate is up.
    expect(screen.getByTestId('blunder-check-btn-ready')).not.toBeNull();
    expect(document.body.textContent?.toLowerCase()).not.toContain('your move');
    await pressReady();
    await advance(LEAD_IN_START_DELAY_MS);
    for (let ply = 0; ply < LEAD_IN.length; ply += 1) {
      await advance(LEAD_IN_PLY_INTERVAL_MS);
    }
    expect(document.body.textContent?.toLowerCase()).not.toContain('your move');
  });

  it('the Ready gate of a first session no longer lists the rules (Phase 282 D-26)', async () => {
    getProgress.mockImplementation(async () => progressWith(false, false));
    renderTab();
    await advance(50);
    // The stepper comes first; its last step starts the session.
    for (let step = 1; step < RULES_STEP_COUNT; step += 1) {
      fireEvent.click(screen.getByTestId('btn-train-rules-next-blunder-check'));
    }
    fireEvent.click(screen.getByTestId('btn-train-rules-done-blunder-check'));
    await advance(50);
    await advance(50);
    expect(screen.getByTestId('blunder-check-btn-ready')).not.toBeNull();
    expect(screen.queryByTestId('blunder-check-ready-rules')).toBeNull();
    // The side and turn line is all the gate says.
    expect(screen.getByTestId('blunder-check-ready-copy')).not.toBeNull();
    expect(document.body.textContent).not.toContain('Sequences of moves are replayed');
  });

  it('a fresh window waits on its start position until Ready, untimed (L-02)', async () => {
    // A realistic window: one lead-in ply by the opponent, the user (white) judges the next move.
    const startFen = applyUcis(START_FEN, ['e2e4']);
    startWindow.mockImplementation(async () =>
      windowStart({
        start_fen: startFen,
        lead_in_ucis: ['e7e5'],
        prior_uci: 'e2e4',
        orientation: 'white',
      }),
    );
    renderTab();
    await advance(50);
    await advance(50);

    expect(screen.getByTestId('blunder-check-ready-copy').textContent).toBe(
      'Check out the position: you play white, and your opponent moves next.',
    );
    expect(boardFen()).toBe(startFen);
    // The move that led to the start position is highlighted, as on any board.
    expect(screen.getByTestId('board-mock').getAttribute('data-last-move')).toBe('e2e4');
    // However long the user studies, nothing starts and nothing is sent.
    await advance(60_000);
    expect(boardFen()).toBe(startFen);
    expect(boardArrows()).toBe('');
    expect(beginWindow).not.toHaveBeenCalled();
    expect(answer).not.toHaveBeenCalled();
    expect(document.body.textContent?.toLowerCase()).not.toContain('your move');

    await pressReady();
    expect(beginWindow).toHaveBeenCalledTimes(1);
    expect(beginWindow).toHaveBeenCalledWith(7, 0);
    // L-03: the lead-in runs as before after Ready.
    expect(boardFen()).toBe(startFen);
    await advance(LEAD_IN_START_DELAY_MS);
    expect(boardFen()).toBe(applyUcis(startFen, ['e7e5']));
    // The highlight follows the replayed lead-in move.
    expect(screen.getByTestId('board-mock').getAttribute('data-last-move')).toBe('e7e5');
    await advance(LEAD_IN_PLY_INTERVAL_MS);
    expect(screen.getByTestId('blunder-check-timer').textContent).toBe('10');
    expect(buttonDisabled('blunder-check-btn-safe')).toBe(false);
  });

  it('a mid-sequence gate shows the position reached so far, untimed, and Ready opens the prompt at once (quick 261119-x7t)', async () => {
    // The server settled a stale move 1 as a timeout: the gate stands before move 2.
    const startFen = applyUcis(START_FEN, ['e2e4']);
    startWindow.mockImplementation(async () =>
      windowStart({
        start_fen: startFen,
        lead_in_ucis: ['e7e5'],
        prior_uci: 'e2e4',
        orientation: 'white',
        answered: [
          {
            move_index: 1,
            move_uci: PROMPT_UCI,
            reply_uci: REPLY_UCI,
            result: 'timeout_safe',
            points_awarded: 0,
          },
        ],
        prompt: { move_index: 2, move_uci: NEXT_PROMPT_UCI },
      }),
    );
    renderTab();
    await advance(50);
    await advance(50);

    const played = applyUcis(startFen, ['e7e5', PROMPT_UCI, REPLY_UCI]);
    expect(boardFen()).toBe(played);
    expect(screen.getByTestId('board-mock').getAttribute('data-last-move')).toBe(REPLY_UCI);
    expect(screen.getByTestId('blunder-check-ready-copy').textContent).toBe(
      'Check out the position: you play white, and your side moves next.',
    );
    expect(boardArrows()).toBe('');
    expect(screen.queryByTestId('blunder-check-timer')).toBeNull();
    // However long the user studies, nothing starts and nothing is sent.
    await advance(60_000);
    expect(beginWindow).not.toHaveBeenCalled();
    expect(answer).not.toHaveBeenCalled();

    await pressReady();
    expect(beginWindow).toHaveBeenCalledTimes(1);
    expect(beginWindow).toHaveBeenCalledWith(7, 0);
    // The prompt opens at once on the same board: no lead-in replay, the full countdown.
    expect(boardFen()).toBe(played);
    expect(screen.getByTestId('blunder-check-timer').textContent).toBe('10');
    expect(buttonDisabled('blunder-check-btn-safe')).toBe(false);
    expect(boardArrows()).toBe(NEXT_PROMPT_UCI);
    expect(answer).not.toHaveBeenCalled();
  });

  it('an ended resume (a stale timeout ended the window) opens the solution, not a gate (quick 261119-x7t)', async () => {
    startWindow.mockImplementation(async () =>
      windowStart({
        awaiting_ready: false,
        outcome: 'missed',
        answered: [
          {
            move_index: 1,
            move_uci: PROMPT_UCI,
            reply_uci: REPLY_UCI,
            result: 'timeout_blunder',
            points_awarded: 0,
          },
        ],
        timer_remaining_ms: 0,
      }),
    );
    renderTab();
    await advance(50);
    await advance(50);

    expect(getSolution).toHaveBeenCalledWith(7, 0);
    expect(screen.queryByTestId('blunder-check-btn-ready')).toBeNull();
    expect(answer).not.toHaveBeenCalled();
  });

  it('a double click on Ready sends one begin request', async () => {
    beginWindow.mockImplementation(() => new Promise(() => {}));
    renderTab();
    await advance(50);
    await advance(50);

    fireEvent.click(screen.getByTestId('blunder-check-btn-ready'));
    fireEvent.click(screen.getByTestId('blunder-check-btn-ready'));
    await advance(50);

    expect(beginWindow).toHaveBeenCalledTimes(1);
    expect(buttonDisabled('blunder-check-btn-ready')).toBe(true);
  });

  it('a failed begin ends on the error screen', async () => {
    beginWindow.mockImplementation(async () => {
      throw new Error('begin failed');
    });
    renderTab();
    await advance(50);
    await advance(50);
    fireEvent.click(screen.getByTestId('blunder-check-btn-ready'));
    await advance(50);

    expect(screen.getByTestId('blunder-check-error')).not.toBeNull();
  });

});

describe('timer, timeouts and points', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    composeOrResumeSession.mockImplementation(async () => TWO_WINDOW_SESSION);
    startWindow.mockImplementation(async () => windowStart({ session_points: 5 }));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('plays the low-time sound once, as the ring turns red in the last third', async () => {
    await reachFirstPrompt();

    // The fixture's 10 s timer turns red at 3.33 s left: not yet at 3.4 s.
    await advance(FRESH_TIMER_MS - 3_400);
    expect(playSound).not.toHaveBeenCalledWith('low-time');
    await advance(200);
    expect(playSound).toHaveBeenCalledWith('low-time');
    await advance(2_000);
    expect(playSound.mock.calls.filter(([event]) => event === 'low-time')).toHaveLength(1);
  });

  it('a prompt left alone for 10 s posts a timeout once', async () => {
    answer.mockImplementation(async () =>
      gradedAnswer({ result: 'timeout_safe', points_awarded: 0 }),
    );
    await reachFirstPrompt();

    await advance(FRESH_TIMER_MS - 1_000);
    expect(answer).not.toHaveBeenCalled();
    await advance(1_000);
    expect(answer).toHaveBeenCalledTimes(1);
    expect(answer.mock.calls[0]?.[2]).toMatchObject({ move_index: 1, answer: 'timeout' });

    await advance(FRESH_TIMER_MS);
    expect(answer).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['a good move', 'timeout_safe', false],
    ['the blunder', 'timeout_blunder', true],
  ] as const)(
    'a timeout on %s shows a gray +0 and keeps the session total',
    async (_label, result, ended) => {
      answer.mockImplementation(async () =>
        gradedAnswer({
          result,
          points_awarded: 0,
          window_points: 0,
          session_points: 5,
          window_ended: ended,
          outcome: ended ? 'missed' : null,
          reply_uci: ended ? null : REPLY_UCI,
          next_prompt: ended ? null : { move_index: 2, move_uci: NEXT_PROMPT_UCI },
          timer_remaining_ms: ended ? null : FRESH_TIMER_MS,
        }),
      );
      await reachFirstPrompt();
      expect(screen.getByTestId('train-session-score').textContent).toBe('5 pts');

      await advance(FRESH_TIMER_MS);

      // Owner decision 2026-11-29: a timeout scores 0 and takes nothing away (no pot to lose).
      const flash = screen.getByTestId('train-points-flash');
      expect(flash.textContent).toBe('+0');
      expect(flash.getAttribute('data-flash-points')).toBe('0');
      expect(screen.getByTestId('train-session-score').textContent).toBe('5 pts');
      expect(playSound).toHaveBeenCalledWith('game-loss');
      await advance(LANDED_MS);
      expect(playSound).not.toHaveBeenCalledWith('coin');
    },
  );

  it('a timeout on the last good move clears the sequence without the full-score sound', async () => {
    answer.mockImplementation(async () =>
      gradedAnswer({
        result: 'timeout_safe',
        points_awarded: 0,
        window_ended: true,
        outcome: 'cleared',
        reply_uci: null,
        next_prompt: null,
        timer_remaining_ms: null,
      }),
    );
    await reachFirstPrompt();

    await advance(FRESH_TIMER_MS);
    await advance(5_000);

    expect(playSound).not.toHaveBeenCalledWith('score-full');
  });

  it('a correct Good shows +1, which lands in the session score with the coin sound', async () => {
    answer.mockImplementation(async () => gradedAnswer({ session_points: 6 }));
    await reachFirstPrompt();

    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(0);

    expect(screen.getByTestId('train-points-flash').textContent).toBe('+1');
    // In the air: the score has not counted it and the coin has not dropped.
    expect(screen.getByTestId('train-session-score').textContent).toBe('5 pts');
    expect(playSound).not.toHaveBeenCalledWith('coin');

    // These tests run with reduced motion (see the confetti mock): the badge pops in place, but
    // the score still adds it up at the landing time, as in personalized puzzles.
    await advance(LANDED_MS);

    // Landed: the score adds it up and the coin drops.
    expect(screen.getByTestId('train-session-score').textContent).toBe('6 pts');
    expect(playSound).toHaveBeenCalledWith('coin');
  });

  it('the Good that clears a herring plays the full-score sound after its coin, an earlier Good does not', async () => {
    answer.mockImplementation(async () => gradedAnswer());
    await reachFirstPrompt();
    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(0);
    expect(playSound).not.toHaveBeenCalledWith('score-full');
    cleanup();
    playSound.mockClear();

    answer.mockImplementation(async () =>
      gradedAnswer({
        window_ended: true,
        outcome: 'cleared',
        next_prompt: null,
        timer_remaining_ms: null,
      }),
    );
    await reachFirstPrompt();
    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(LANDED_MS);
    // The last point's coin sounds first; the full-score sound waits for it to finish.
    expect(playSound).toHaveBeenCalledWith('coin');
    expect(playSound).not.toHaveBeenCalledWith('score-full');
    await advance(COIN_SOUND_MS);
    expect(playSound).toHaveBeenCalledWith('score-full');
  });

  it('a piece moved while the question is open shakes the bubble with the nudge border', async () => {
    await reachFirstPrompt();
    const bubble = screen.getByTestId('train-bot-bubble');
    expect(bubble.getAttribute('data-nudge')).toBeNull();

    let accepted: boolean | undefined;
    await act(async () => {
      accepted = boardDrop.current?.('e2', 'e4');
    });

    // The board stays locked; the bubble points at the buttons.
    expect(accepted).toBe(false);
    expect(screen.getByTestId('train-bot-bubble').getAttribute('data-nudge')).toBe('true');
    expect(answer).not.toHaveBeenCalled();
  });

  it('a caught blunder shows +3 and plays the full-score sound, then the coin as it lands', async () => {
    answer.mockImplementation(async () =>
      gradedAnswer({
        result: 'caught',
        points_awarded: 3,
        window_points: 3,
        session_points: 8,
        window_ended: true,
        outcome: 'caught',
        reply_uci: null,
        next_prompt: null,
        timer_remaining_ms: null,
      }),
    );
    await reachFirstPrompt();

    fireEvent.click(screen.getByTestId('blunder-check-btn-blunder'));
    await advance(0);

    expect(screen.getByTestId('train-points-flash').textContent).toBe('+3');
    expect(playSound).toHaveBeenCalledWith('score-full');
    expect(playSound).not.toHaveBeenCalledWith('coin');

    await advance(LANDED_MS);
    expect(playSound).toHaveBeenCalledWith('coin');
  });

  it('D-18: a reload resumes on the prompt with the server remaining time, not a fresh 10 s', async () => {
    startWindow.mockImplementation(async () =>
      windowStart({
        answered: ANSWERED_FIRST_MOVE,
        awaiting_ready: false,
        prompt: { move_index: 2, move_uci: NEXT_PROMPT_UCI },
        timer_remaining_ms: 6_000,
      }),
    );
    answer.mockImplementation(async () =>
      gradedAnswer({ move_index: 2, result: 'timeout_safe', points_awarded: 0 }),
    );
    renderTab();
    await advance(50);
    await advance(50);

    // Straight to the prompt: the answered moves are on the board and the arrow is shown.
    expect(boardFen()).toBe(applyUcis(START_FEN, [...LEAD_IN, PROMPT_UCI, REPLY_UCI]));
    expect(boardArrows()).toBe('f1c4');
    expect(screen.getByTestId('blunder-check-timer').textContent).toBe('6');

    await advance(5_000);
    expect(answer).not.toHaveBeenCalled();
    await advance(1_000);
    expect(answer).toHaveBeenCalledTimes(1);
    expect(answer.mock.calls[0]?.[2]).toMatchObject({ move_index: 2, answer: 'timeout' });
  });

  it('D-18: a prompt with no time left posts a timeout right after load', async () => {
    startWindow.mockImplementation(async () =>
      windowStart({
        answered: ANSWERED_FIRST_MOVE,
        awaiting_ready: false,
        prompt: { move_index: 2, move_uci: NEXT_PROMPT_UCI },
        timer_remaining_ms: 0,
      }),
    );
    answer.mockImplementation(async () =>
      gradedAnswer({ move_index: 2, result: 'timeout_safe', points_awarded: 0 }),
    );
    renderTab();
    await advance(50);
    await advance(50);
    await advance(0);

    expect(answer).toHaveBeenCalledTimes(1);
    expect(answer.mock.calls[0]?.[2]).toMatchObject({ move_index: 2, answer: 'timeout' });
  });

  it('a 409 stale_prompt re-fetches the window via start, and the server state wins', async () => {
    answer.mockImplementationOnce(async () => {
      throw httpError(HTTP_CONFLICT, 'stale_prompt');
    });
    await reachFirstPrompt();
    expect(startWindow).toHaveBeenCalledTimes(1);
    startWindow.mockImplementation(async () =>
      windowStart({
        answered: ANSWERED_FIRST_MOVE,
        awaiting_ready: false,
        prompt: { move_index: 2, move_uci: NEXT_PROMPT_UCI },
        timer_remaining_ms: 9_000,
        session_points: 6,
      }),
    );

    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(0);
    await advance(0);

    expect(startWindow).toHaveBeenCalledTimes(2);
    expect(startWindow).toHaveBeenLastCalledWith(7, 0);
    expect(boardFen()).toBe(applyUcis(START_FEN, [...LEAD_IN, PROMPT_UCI, REPLY_UCI]));
    expect(boardArrows()).toBe('f1c4');
    expect(screen.getByTestId('blunder-check-timer').textContent).toBe('9');
    expect(screen.getByTestId('train-session-score').textContent).toBe('6 pts');
    expect(buttonDisabled('blunder-check-btn-safe')).toBe(false);
  });

  it('any other answer failure ends the drill in the error state', async () => {
    answer.mockImplementation(async () => {
      throw httpError(HTTP_SERVER_ERROR);
    });
    await reachFirstPrompt();

    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(0);

    expect(screen.getByTestId('blunder-check-error')).not.toBeNull();
  });
});

/**
 * FLAWCHESS-DJ: the same session played on two devices. The device that fell behind gets a 409
 * for a window that already ended elsewhere and must resync from the server, not error out.
 */
describe('session moved on elsewhere (cross-device resync)', () => {
  const MOVED_ON: BlunderCheckSessionResponse = { ...TWO_WINDOW_SESSION, current_position: 1 };

  beforeEach(() => {
    vi.useFakeTimers();
    composeOrResumeSession.mockImplementation(async () => TWO_WINDOW_SESSION);
    startWindow.mockImplementation(async () => windowStart());
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  /** The first start answers the 409; every later start loads its window. */
  function firstStartConflicts(detail: string): void {
    startWindow.mockImplementationOnce(async () => {
      throw httpError(HTTP_CONFLICT, detail);
    });
    startWindow.mockImplementation(async (_sessionId, position) => windowStart({ position }));
  }

  it.each(['window_ended', 'previous_window_open'])(
    'a 409 %s on start jumps to the window the server says is next',
    async (detail) => {
      firstStartConflicts(detail);
      getOpenSession.mockImplementation(async () => MOVED_ON);
      const onExit = vi.fn();
      renderTab(vi.fn(), onExit);
      await advance(50);
      await advance(50);

      expect(startWindow).toHaveBeenCalledTimes(2);
      expect(startWindow).toHaveBeenLastCalledWith(7, 1);
      expect(screen.queryByTestId('blunder-check-error')).toBeNull();
      expect(buttonDisabled('blunder-check-btn-ready')).toBe(false);
      expect(onExit).not.toHaveBeenCalled();
    },
  );

  it('finishes the session when every window ended elsewhere', async () => {
    firstStartConflicts('window_ended');
    getOpenSession.mockImplementation(async () => ({ ...MOVED_ON, current_position: null }));
    finishSession.mockImplementation(() => new Promise(() => {}));
    renderTab();
    await advance(50);
    await advance(50);

    expect(finishSession).toHaveBeenCalledWith(7);
    expect(startWindow).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('blunder-check-error')).toBeNull();
  });

  it('a 409 window_ended on an answer jumps to the next window', async () => {
    answer.mockImplementation(async () => {
      throw httpError(HTTP_CONFLICT, 'window_ended');
    });
    await reachFirstPrompt();
    getOpenSession.mockImplementation(async () => MOVED_ON);
    startWindow.mockImplementation(async (_sessionId, position) => windowStart({ position }));

    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(50);
    await advance(50);

    expect(startWindow).toHaveBeenLastCalledWith(7, 1);
    expect(screen.queryByTestId('blunder-check-error')).toBeNull();
    expect(buttonDisabled('blunder-check-btn-ready')).toBe(false);
  });

  it('a 409 session_closed leaves the drill without an error screen', async () => {
    firstStartConflicts('session_closed');
    const onExit = vi.fn();
    renderTab(vi.fn(), onExit);
    await advance(50);
    await advance(50);

    expect(onExit).toHaveBeenCalledTimes(1);
    expect(startWindow).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('blunder-check-error')).toBeNull();
  });

  it.each([
    ['no session is open any more', null],
    ['another session is the open one', { ...MOVED_ON, session_id: 8 }],
  ])('leaves the drill when %s', async (_label, open) => {
    firstStartConflicts('window_ended');
    getOpenSession.mockImplementation(async () => open);
    const onExit = vi.fn();
    renderTab(vi.fn(), onExit);
    await advance(50);
    await advance(50);

    expect(onExit).toHaveBeenCalledTimes(1);
    expect(startWindow).toHaveBeenCalledTimes(1);
  });

  it('keeps the error screen when the progress cannot be fetched', async () => {
    firstStartConflicts('window_ended');
    getOpenSession.mockImplementation(async () => {
      throw httpError(HTTP_SERVER_ERROR);
    });
    renderTab();
    await advance(50);
    await advance(50);

    expect(screen.getByTestId('blunder-check-error')).not.toBeNull();
  });

  it('keeps the error screen for a 409 the drill does not know', async () => {
    firstStartConflicts('not_started');
    renderTab();
    await advance(50);
    await advance(50);

    expect(screen.getByTestId('blunder-check-error')).not.toBeNull();
    expect(startWindow).toHaveBeenCalledTimes(1);
  });
});

describe('better move and solution (D-12, D-14, D-17)', () => {
  const CAUGHT = (): AnswerResponse =>
    gradedAnswer({
      result: 'caught',
      points_awarded: 2,
      window_points: 2,
      session_points: 2,
      window_ended: true,
      outcome: 'caught',
      reply_uci: null,
      next_prompt: null,
      timer_remaining_ms: null,
      better_move: BETTER_MOVE_TASK,
    });
  const GRADED_GOOD: BetterMoveResponse = {
    tier: 'good',
    points_awarded: 1,
    window_points: 3,
    session_points: 3,
  };

  beforeEach(() => {
    vi.useFakeTimers();
    composeOrResumeSession.mockImplementation(async () => TWO_WINDOW_SESSION);
    startWindow.mockImplementation(async () => windowStart());
    answer.mockImplementation(async () => CAUGHT());
    submitBetterMove.mockImplementation(async () => GRADED_GOOD);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  /** Catches the blunder and waits out the feedback so the better-move board is up. */
  async function reachBetterMove(): Promise<void> {
    await reachFirstPrompt();
    fireEvent.click(screen.getByTestId('blunder-check-btn-blunder'));
    await advance(0);
    await advance(FEEDBACK_DISPLAY_MS);
  }

  /** Plays a move on the better-move board the way the board reports it. */
  async function playBoardMove(from: string, to: string): Promise<void> {
    await act(async () => {
      boardDrop.current?.(from, to);
    });
  }

  it('a caught blunder opens the pre-blunder board with the "Good call" prompt and starts the anchor search', async () => {
    await reachBetterMove();

    expect(screen.getByTestId('blunder-check-better-move-prompt').textContent).toBe(
      'Good call! +2 Now find a better move.',
    );
    expect(boardFen()).toBe(PRE_BLUNDER_FEN);
    // The move that led here keeps its squares lit (the caught blunder was never played).
    expect(screen.getByTestId('board-mock').getAttribute('data-last-move')).toBe('e7e5');
    expect(engine.startGrading).toHaveBeenCalledWith(PRE_BLUNDER_FEN, KEY_UCI);
    // The catch's points are already in the session score: its badge landed there during the
    // feedback, with the coin.
    expect(screen.getByTestId('train-session-score').textContent).toBe('2 pts');
    expect(playSound).toHaveBeenCalledWith('coin');
  });

  /** A "safe" call (or a timeout) on the blunder: 0 points, the better move is offered. */
  const MISSED = (result: 'missed' | 'timeout_blunder'): AnswerResponse =>
    gradedAnswer({
      result,
      points_awarded: 0,
      window_points: 2,
      session_points: 2,
      window_ended: true,
      outcome: 'missed',
      reply_uci: null,
      next_prompt: null,
      timer_remaining_ms: null,
      better_move: BETTER_MOVE_TASK,
    });

  it('a missed blunder shows the better-move board with the missed copy, and the solution loads only after the better move is graded', async () => {
    answer.mockImplementation(async () => MISSED('missed'));
    await reachFirstPrompt();
    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(0);
    await advance(FEEDBACK_DISPLAY_MS);

    expect(screen.getByTestId('blunder-check-better-move-prompt').textContent).toBe(
      'That was a blunder. Now find a better move.',
    );
    expect(screen.queryByTestId('blunder-check-pill-catch')).toBeNull();
    expect(boardFen()).toBe(PRE_BLUNDER_FEN);
    expect(engine.startGrading).toHaveBeenCalledWith(PRE_BLUNDER_FEN, KEY_UCI);
    // The solution (and its key) is not requested before the better move is graded.
    expect(getSolution).not.toHaveBeenCalled();

    submitBetterMove.mockImplementation(async () => ({
      tier: 'good',
      points_awarded: 1,
      window_points: 3,
      session_points: 3,
    }));
    await playBoardMove('d2', 'd4');
    await advance(0);
    expect(getSolution).not.toHaveBeenCalled();
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);

    expect(getSolution).toHaveBeenCalledWith(7, 0);
  });

  it('a timeout on the blunder names it a blunder before asking for the better move', async () => {
    answer.mockImplementation(async () => MISSED('timeout_blunder'));
    await reachFirstPrompt();
    fireEvent.click(screen.getByTestId('blunder-check-btn-safe'));
    await advance(0);
    await advance(FEEDBACK_DISPLAY_MS);

    expect(screen.getByTestId('blunder-check-better-move-prompt').textContent).toBe(
      "Time's up, and that was a blunder. Now find a better move.",
    );
    expect(screen.queryByTestId('blunder-check-pill-catch')).toBeNull();
  });

  it('the key move posts at once as good, shows +1 with the full-score sound, then the solution opens', async () => {
    await reachBetterMove();

    await playBoardMove('d2', 'd4');
    await advance(0);

    expect(engine.gradeMove).not.toHaveBeenCalled();
    expect(submitBetterMove).toHaveBeenCalledTimes(1);
    expect(submitBetterMove).toHaveBeenCalledWith(7, 0, { played_uci: KEY_UCI, client_tier: 'good' });
    expect(screen.getByTestId('train-points-flash').textContent).toBe('+1');
    expect(playSound).toHaveBeenCalledWith('score-full');
    // The server's totals replace the client's: the +1 lands in the session score.
    expect(screen.getByTestId('train-session-score').textContent).toBe('2 pts');
    await advance(LANDED_MS);
    expect(screen.getByTestId('train-session-score').textContent).toBe('3 pts');

    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);

    expect(getSolution).toHaveBeenCalledWith(7, 0);
    expect(screen.getByTestId('blunder-check-solution-heading').textContent).toBe('Blunder caught');
    expect(screen.getByTestId('train-session-score').textContent).toBe('3 pts');
    expect(screen.getByTestId('btn-train-analyze')).not.toBeNull();
  });

  it('Next moves on at once: the points are in the total already, nothing is banked', async () => {
    // Bug guard for the pot removal (owner decision 2026-11-29): Next used to hold the solution
    // while the pot slid into the total, with a run of coins.
    reducedMotion.current = false;
    try {
      await reachBetterMove();
      await playBoardMove('d2', 'd4');
      await advance(FEEDBACK_DISPLAY_MS);
      await advance(50);
      expect(screen.getByTestId('train-session-score').textContent).toBe('3 pts');
      startWindow.mockImplementation(async () => windowStart({ position: 1, session_points: 3 }));
      const startsBefore = startWindow.mock.calls.length;

      playSound.mockClear();
      fireEvent.click(screen.getByTestId('btn-train-next'));
      await advance(50);

      expect(startWindow).toHaveBeenCalledTimes(startsBefore + 1);
      expect(startWindow).toHaveBeenLastCalledWith(7, 1);
      expect(playSound).not.toHaveBeenCalledWith('coin');
      expect(screen.getByTestId('train-session-score').textContent).toBe('3 pts');
    } finally {
      reducedMotion.current = true;
    }
  });

  it('the caught solution also shows the Best and Game chips, with the engine lines searched', async () => {
    await reachBetterMove();
    await playBoardMove('d2', 'd4');
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);

    // The better move was the key, so Your and Best share one chip next to the Game chip.
    expect(screen.getByTestId('train-chip-your').getAttribute('data-roles')).toBe('your best');
    expect(screen.getByTestId('train-chip-game-san').textContent).toBe('Nf3');
    expect(engine.startGameMoveSearch).toHaveBeenCalledWith(PRE_BLUNDER_FEN, KEY_UCI);
    expect(engine.startGameMoveSearch).toHaveBeenCalledWith(PRE_BLUNDER_FEN, PROMPT_UCI);
  });

  it('Analyze deep-links to the analysis board at the blunder position', async () => {
    await reachBetterMove();
    await playBoardMove('d2', 'd4');
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);

    fireEvent.click(screen.getByTestId('btn-train-analyze'));
    await advance(0);

    expect(screen.getByTestId('location-probe').textContent).toBe(
      buildTrainPuzzleAnalysisUrl(ANALYSIS_GAME_ID, ANALYSIS_PLY),
    );
  });

  /** Reaches the caught solution, leaves through Analyze and unmounts the tab (the route change). */
  async function analyzeAndLeave(): Promise<void> {
    await reachBetterMove();
    await playBoardMove('d2', 'd4');
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);
    fireEvent.click(screen.getByTestId('btn-train-analyze'));
    await advance(0);
    cleanup();
  }

  it('Analyze then Back lands on the same solution, without composing a new session', async () => {
    await analyzeAndLeave();
    composeOrResumeSession.mockClear();
    getOpenSession.mockImplementation(async () => TWO_WINDOW_SESSION);
    const onImmersiveChange = vi.fn();

    renderTab(onImmersiveChange);

    // Restored at the mount: no compose, no window or solution refetch. With an empty query cache
    // the solution waits for the session read.
    expect(screen.queryByTestId('blunder-check-composing')).toBeNull();
    expect(composeOrResumeSession).not.toHaveBeenCalled();
    expect(onImmersiveChange).toHaveBeenLastCalledWith(true);
    await advance(50);
    expect(screen.getByTestId('blunder-check-solution-heading').textContent).toBe('Blunder caught');
    // The restored solution shows the session total with the window's points in it.
    expect(screen.getByTestId('train-session-score').textContent).toBe('3 pts');
    expect(getSolution).toHaveBeenCalledTimes(1);

    // Next still continues the session from the restored solution.
    startWindow.mockImplementation(async () => windowStart({ position: 1, session_points: 3 }));
    fireEvent.click(screen.getByTestId('btn-train-next'));
    await advance(50);
    expect(startWindow).toHaveBeenLastCalledWith(7, 1);
  });

  it('a reload on the last solution opens it again, and its Next shows the score (SEED-261216-s5b)', async () => {
    // The window's last move completed the session, so no Start leads back to the solution.
    composeOrResumeSession.mockImplementation(async () => ({ ...TWO_WINDOW_SESSION, window_count: 1 }));
    await reachBetterMove();
    await playBoardMove('d2', 'd4');
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);
    expect(screen.getByTestId('blunder-check-solution-heading')).not.toBeNull();
    cleanup();
    composeOrResumeSession.mockClear();
    getOpenSession.mockImplementation(async () => ({
      ...TWO_WINDOW_SESSION,
      window_count: 1,
      current_position: null,
      completed: true,
    }));
    finishSession.mockImplementation(() => new Promise(() => {}));
    const onExit = vi.fn();

    renderTab(vi.fn(), onExit);
    await advance(50);

    expect(screen.getByTestId('blunder-check-solution-heading').textContent).toBe('Blunder caught');
    expect(onExit).not.toHaveBeenCalled();
    expect(composeOrResumeSession).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId('btn-train-next'));
    await advance(50);
    expect(finishSession).toHaveBeenCalledWith(7);
    expect(sessionStorage.getItem('blunder_check_solution_cache')).toBeNull();
  });

  it('a solution before the last one is cached by Analyze only', async () => {
    await reachBetterMove();
    await playBoardMove('d2', 'd4');
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);

    expect(screen.getByTestId('blunder-check-solution-heading')).not.toBeNull();
    expect(sessionStorage.getItem('blunder_check_solution_cache')).toBeNull();
  });

  it('a restored solution waits until the server has named the session of the caller', async () => {
    composeOrResumeSession.mockImplementation(async () => ({ ...TWO_WINDOW_SESSION, window_count: 1 }));
    await reachBetterMove();
    await playBoardMove('d2', 'd4');
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);
    cleanup();
    let answer: (open: BlunderCheckSessionResponse | null) => void = () => {};
    getOpenSession.mockImplementation(
      () => new Promise<BlunderCheckSessionResponse | null>((resolve) => { answer = resolve; }),
    );
    const onExit = vi.fn();

    renderTab(vi.fn(), onExit);
    await advance(50);
    expect(screen.getByTestId('blunder-check-restoring')).not.toBeNull();
    expect(screen.queryByTestId('blunder-check-solution-heading')).toBeNull();

    answer(null);
    await advance(50);
    expect(screen.queryByTestId('blunder-check-solution-heading')).toBeNull();
    expect(onExit).toHaveBeenCalled();
  });

  it('a restored solution of another session drops back to Today (T-251-21)', async () => {
    await analyzeAndLeave();
    composeOrResumeSession.mockClear();
    getOpenSession.mockImplementation(async () => ({ ...TWO_WINDOW_SESSION, session_id: 8 }));
    const onExit = vi.fn();

    renderTab(vi.fn(), onExit);
    await advance(50);

    expect(onExit).toHaveBeenCalledTimes(1);
    expect(composeOrResumeSession).not.toHaveBeenCalled();
    expect(sessionStorage.getItem('blunder_check_solution_cache')).toBeNull();
  });

  it('a stale restored solution is dropped even when the exit unmounts the host at once', async () => {
    // Regression: the page's onExit unmounts the host in the same commit as the reset, so
    // the entry must be cleared before the exit, not by a later effect of the host.
    await analyzeAndLeave();
    getOpenSession.mockImplementation(async () => null);
    function Host(): ReactElement | null {
      const [active, setActive] = useState(true);
      if (!active) return null;
      return <BlunderCheckTab onImmersiveChange={() => {}} onExit={() => setActive(false)} />;
    }
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <TooltipProvider>
            <Host />
          </TooltipProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await advance(50);

    expect(screen.queryByTestId('blunder-check-solution-heading')).toBeNull();
    expect(sessionStorage.getItem('blunder_check_solution_cache')).toBeNull();
  });

  it('Next drops the cached solution', async () => {
    await reachBetterMove();
    await playBoardMove('d2', 'd4');
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);
    fireEvent.click(screen.getByTestId('btn-train-analyze'));
    await advance(0);
    expect(sessionStorage.getItem('blunder_check_solution_cache')).not.toBeNull();

    fireEvent.click(screen.getByTestId('btn-train-next'));
    await advance(50);

    expect(sessionStorage.getItem('blunder_check_solution_cache')).toBeNull();
  });

  it('Next on the solution starts the next window', async () => {
    await reachBetterMove();
    await playBoardMove('d2', 'd4');
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);
    startWindow.mockImplementation(async () => windowStart({ position: 1, session_points: 3 }));

    fireEvent.click(screen.getByTestId('btn-train-next'));
    await advance(50);

    expect(startWindow).toHaveBeenLastCalledWith(7, 1);
    expect(screen.getByTestId('blunder-check-window-counter').textContent).toBe('2 of 2');
  });

  it('an off-key move the server did not grade is graded by the browser engine and posts the phone tier', async () => {
    engine.gradeMove.mockImplementation(async () => ({ moveTier: 'inaccuracy' }));
    submitBetterMove.mockImplementation(async () => ({
      tier: 'inaccuracy',
      points_awarded: 1,
      window_points: 4,
      session_points: 4,
    }));
    await reachBetterMove();

    await playBoardMove('g1', 'f3');
    await advance(0);

    expect(engine.gradeMove).toHaveBeenCalledWith(PRE_BLUNDER_FEN, 'g1f3');
    expect(submitBetterMove).toHaveBeenCalledWith(7, 0, {
      played_uci: 'g1f3',
      client_tier: 'inaccuracy',
    });
    expect(screen.getByTestId('train-points-flash').textContent).toBe('+1');
    expect(playSound).toHaveBeenCalledWith('score-partial');
  });

  it('a move the server graded itself posts its server tier without the engine', async () => {
    answer.mockImplementation(async () => ({
      ...CAUGHT(),
      better_move: {
        ...BETTER_MOVE_TASK,
        server_graded_moves: [{ uci: 'g1f3', tier: 'wrong' as const }],
      },
    }));
    submitBetterMove.mockImplementation(async () => ({
      tier: 'wrong',
      points_awarded: 0,
      window_points: 2,
      session_points: 2,
    }));
    await reachBetterMove();

    await playBoardMove('g1', 'f3');
    await advance(0);

    expect(engine.gradeMove).not.toHaveBeenCalled();
    expect(submitBetterMove).toHaveBeenCalledWith(7, 0, { played_uci: 'g1f3', client_tier: 'wrong' });
    expect(screen.getByTestId('train-points-flash').textContent).toBe('+0');
    // REGRESSION: a +0 is the gray badge that pops in place, not a green gain flying away.
    const flash = screen.getByTestId('train-points-flash');
    expect(flash.getAttribute('data-flash-points')).toBe('0');
    expect(flash.className).toContain('animate-blunder-check-points-pop');
    expect(playSound).toHaveBeenCalledWith('game-loss');
  });

  it('an illegal drop is refused and posts nothing', async () => {
    await reachBetterMove();

    await playBoardMove('d2', 'd5');
    await advance(0);

    expect(submitBetterMove).not.toHaveBeenCalled();
    expect(screen.getByTestId('blunder-check-better-move-prompt')).not.toBeNull();
  });

  it('a grading failure shows the retry copy, and Retry re-grades the same move', async () => {
    engine.gradeMove.mockImplementationOnce(async () => {
      throw new Error('Grading timed out');
    });
    engine.gradeMove.mockImplementation(async () => ({ moveTier: 'good' }));
    await reachBetterMove();

    await playBoardMove('g1', 'f3');
    await advance(0);

    expect(screen.getByTestId('blunder-check-grade-error').textContent).toContain(
      "Couldn't check your move.",
    );
    expect(submitBetterMove).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId('blunder-check-btn-retry-grade'));
    await advance(0);
    await advance(0);

    expect(engine.restartEngine).not.toHaveBeenCalled();
    expect(engine.gradeMove).toHaveBeenCalledTimes(2);
    expect(submitBetterMove).toHaveBeenCalledWith(7, 0, { played_uci: 'g1f3', client_tier: 'good' });
  });

  it('Retry restarts a dead engine first', async () => {
    engine.hasError = true;
    engine.gradeMove.mockImplementationOnce(async () => {
      throw new Error('Grading engine failed to load');
    });
    await reachBetterMove();
    await playBoardMove('g1', 'f3');
    await advance(0);

    fireEvent.click(screen.getByTestId('blunder-check-btn-retry-grade'));
    await advance(0);

    expect(engine.restartEngine).toHaveBeenCalledTimes(1);
  });

  it('a failed solution load keeps the screen with a Retry', async () => {
    getSolution.mockImplementationOnce(async () => {
      throw httpError(HTTP_SERVER_ERROR);
    });
    await reachBetterMove();
    await playBoardMove('d2', 'd4');
    await advance(FEEDBACK_DISPLAY_MS);
    await advance(50);

    expect(screen.getByTestId('blunder-check-solution-error').textContent).toContain(
      'Failed to load the solution.',
    );

    fireEvent.click(screen.getByTestId('blunder-check-btn-retry-solution'));
    await advance(50);

    expect(getSolution).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId('blunder-check-solution-heading').textContent).toBe('Blunder caught');
  });
});

describe('session end screen (D-14)', () => {
  const RESULT: SessionResultResponse = {
    session_id: 7,
    session_points: 7,
    points_possible: 9,
    score_pct: 77,
    windows: [
      { position: 0, outcome: 'caught', points_scored: 4, points_possible: 4 },
      { position: 1, outcome: 'missed', points_scored: 3, points_possible: 5 },
    ],
  };

  beforeEach(() => {
    vi.useFakeTimers();
    composeOrResumeSession.mockImplementation(async () => TWO_WINDOW_SESSION);
    startWindow.mockImplementation(async (_sessionId, position) => windowStart({ position }));
    answer.mockImplementation(async () =>
      gradedAnswer({
        result: 'caught',
        points_awarded: 2,
        window_ended: true,
        outcome: 'caught',
        reply_uci: null,
        next_prompt: null,
        timer_remaining_ms: null,
      }),
    );
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  /** Plays one window to its outcome panel and clicks Next. */
  async function finishWindowWithBlunderCall(): Promise<void> {
    await pressReady();
    await advance(LEAD_IN_START_DELAY_MS);
    for (let ply = 0; ply < LEAD_IN.length; ply += 1) {
      await advance(LEAD_IN_PLY_INTERVAL_MS);
    }
    fireEvent.click(screen.getByTestId('blunder-check-btn-blunder'));
    await advance(0);
    await advance(FEEDBACK_DISPLAY_MS);
    // The solution loads, then Next.
    await advance(50);
    fireEvent.click(screen.getByTestId('btn-train-next'));
    await advance(50);
  }

  /** Starts the session and plays both windows, leaving the tab at the finish call. */
  async function playTwoWindows(): Promise<void> {
    renderTab();
    await advance(50);
    await advance(50);
    await finishWindowWithBlunderCall();
    await finishWindowWithBlunderCall();
  }

  it('shows the server points and Score % after the last window', async () => {
    finishSession.mockImplementation(async () => RESULT);
    await playTwoWindows();

    expect(finishSession).toHaveBeenCalledTimes(1);
    expect(finishSession).toHaveBeenCalledWith(7);
    expect(screen.getByTestId('blunder-check-end-screen')).not.toBeNull();
    expect(screen.getByTestId('train-score-percentage').textContent).toBe('77%');
    // The Train score screen's result sound for the band (confetti is off: reduced motion).
    expect(playSound).toHaveBeenCalledWith('game-win'); // 77% is the green band
    expect(screen.getByTestId('train-score-total').textContent).toBe('Points: 7/9');
    expect(screen.getByTestId('train-score-bubble').textContent).toContain('Strong session.');
    // No schedule, leaderboard or reminders for blunder check yet (Phase 251).
    expect(screen.queryByTestId('train-score-next-session')).toBeNull();
    // A summary by outcome, not one line per sequence; outcomes with no sequence are left out.
    expect(screen.getByTestId('blunder-check-end-sequences').textContent).toBe('Sequences: 2');
    expect(screen.getByTestId('blunder-check-end-blunders').textContent).toBe(
      'Caught: 1 · Missed: 1',
    );
    expect(screen.queryByTestId('blunder-check-end-clean')).toBeNull();
  });

  it('a failed finish shows the retry copy, and a successful retry shows the end screen', async () => {
    finishSession.mockImplementationOnce(async () => {
      throw httpError(HTTP_SERVER_ERROR);
    });
    finishSession.mockImplementation(async () => RESULT);
    await playTwoWindows();

    expect(screen.getByTestId('blunder-check-finish-error-copy').textContent).toBe(
      'Failed to finish the session. Something went wrong. Please try again in a moment.',
    );
    expect(screen.queryByTestId('blunder-check-end-screen')).toBeNull();

    fireEvent.click(screen.getByTestId('blunder-check-btn-retry'));
    await advance(50);

    expect(finishSession).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId('blunder-check-end-screen')).not.toBeNull();
  });

  // Prod bug of 2026-12-03 (FLAWCHESS-DJ again): the session was resized from 6 to 12 on another
  // page while this drill was running. The drill finished after its own last window, the server
  // refused with 409 `windows_open`, and Retry could never succeed.
  it('a 409 windows_open on finish carries on with the sequences the session grew by', async () => {
    const grownWindowCount = 4;
    const nextOpenPosition = 2;
    finishSession.mockImplementationOnce(async () => {
      throw httpError(HTTP_CONFLICT, 'windows_open');
    });
    getOpenSession.mockImplementation(async () => ({
      ...TWO_WINDOW_SESSION,
      window_count: grownWindowCount,
      current_position: nextOpenPosition,
    }));
    await playTwoWindows();
    await advance(50);

    expect(finishSession).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('blunder-check-finish-error')).toBeNull();
    expect(startWindow).toHaveBeenLastCalledWith(7, nextOpenPosition);
    expect(screen.getByTestId('blunder-check-window-counter').textContent).toBe(
      `${nextOpenPosition + 1} of ${grownWindowCount}`,
    );
    expect(buttonDisabled('blunder-check-btn-ready')).toBe(false);
  });

  it('a 409 windows_open whose resync fails keeps the retry copy', async () => {
    finishSession.mockImplementation(async () => {
      throw httpError(HTTP_CONFLICT, 'windows_open');
    });
    getOpenSession.mockImplementation(async () => {
      throw httpError(HTTP_SERVER_ERROR);
    });
    await playTwoWindows();
    await advance(50);

    expect(screen.getByTestId('blunder-check-finish-error')).not.toBeNull();
    // The way out when every retry fails.
    fireEvent.click(screen.getByTestId('blunder-check-btn-finish-back'));
    expect(screen.queryByTestId('blunder-check-finish-error')).toBeNull();
  });

  it('Done leaves the host, and the end screen is not immersive', async () => {
    finishSession.mockImplementation(async () => RESULT);
    const onImmersiveChange = vi.fn();
    const onExit = vi.fn();
    renderTab(onImmersiveChange, onExit);
    await advance(50);
    await advance(50);
    await finishWindowWithBlunderCall();
    await finishWindowWithBlunderCall();
    expect(screen.getByTestId('blunder-check-end-screen')).not.toBeNull();
    expect(onImmersiveChange).toHaveBeenLastCalledWith(false);

    expect(onExit).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId('btn-train-done'));

    expect(onExit).toHaveBeenCalledTimes(1);
  });
});

describe('D-19: no Umami event for blunder check', () => {
  // process.cwd() is frontend/ under `npm test`; plain strings because jsdom's URL is not
  // accepted by node:fs.
  const SRC = join(process.cwd(), 'src');
  // Built from parts so this file does not contain the strings it forbids elsewhere.
  const ANALYTICS_IMPORT = ['@/lib', 'analytics'].join('/');
  const UMAMI_ATTRIBUTE = ['data-umami', 'event'].join('-');
  // The end screen (leaderboard link) and the host (the level step's option-change, a settings
  // row overwritten in place) are the only blunder-check files that may track an event.
  const ANALYTICS_EXEMPT_FILES = ['BlunderCheckEndScreen.tsx', 'BlunderCheckTab.tsx'];

  function sourceFiles(dir: string): string[] {
    return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
      const child = join(dir, entry.name);
      return entry.isDirectory() ? sourceFiles(child) : [child];
    });
  }

  it('no blunder-check source imports the analytics module (bar the end screen link and the host level option) or sets an Umami attribute', () => {
    const files = [
      ...sourceFiles(join(SRC, 'components/train/blunder-check')),
      join(SRC, 'hooks/useBlunderCheckSession.ts'),
      join(SRC, 'hooks/useMoveTimer.ts'),
      join(SRC, 'lib/blunderCheckDrill.ts'),
    ];
    expect(files.length).toBeGreaterThan(3);
    for (const file of files) {
      const source = readFileSync(file, 'utf8');
      // Phase 251 (D-24): the end screen's "See the leaderboard" link is a browser-only navigation,
      // not a DB-held fact, so it alone may send a nav-click. The data-attribute rule still holds.
      // Test files may mock the analytics module (the host test asserts the level event).
      const exempt = file.includes('__tests__') || ANALYTICS_EXEMPT_FILES.some((name) => file.endsWith(name));
      if (!exempt) {
        expect(source, file).not.toContain(ANALYTICS_IMPORT);
      }
      expect(source, file).not.toContain(UMAMI_ATTRIBUTE);
    }
  });
});
