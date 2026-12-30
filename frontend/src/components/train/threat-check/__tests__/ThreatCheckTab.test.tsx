// @vitest-environment jsdom
/**
 * ThreatCheckTab: the Threat Check drill's host on its own route (Phase 282 D-21, D-26, D-27).
 *
 * With a Start request it shows the one-time level step and Spike's rules, then starts or
 * resumes the day's session; without one (a reload, a deep link) it only resumes, and returns to
 * the Today card when no session is open. Also covers which screen a resume or a reload lands on
 * (D-23) and the session closed under the drill (D-16). The drill, the solution and the end
 * screen are stubs here.
 */
import { StrictMode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AxiosError, AxiosHeaders } from 'axios';
import { MemoryRouter } from 'react-router';
import { TooltipProvider } from '@/components/ui/tooltip';
import {
  PHASE_251_PROGRESS_FIELDS,
  SPARRING_MODE_OFF,
  THREAT_CHECK_MODE,
} from '@/components/train/__tests__/trainProgressFixtures';
import {
  MODE_OFF_DETAIL,
  NO_SUPPLY_DETAIL,
  OPEN_WINDOWS_DETAIL,
  WINDOW_OPEN_DETAIL,
} from '@/hooks/useThreatCheckSession';
import {
  readThreatSolutionMarker,
  saveThreatSolutionMarker,
  unseenSolutionPosition,
} from '@/lib/threatCheckSolutionMarker';
import { installFakeWakeLock } from '@/hooks/__tests__/fakeWakeLock';
import type { ThreatSolutionView } from '@/lib/threatCheckSolutionMarker';
import { PublishedRulesBar } from '@/components/train/__tests__/PublishedRulesBar';
import { MODE_RULES } from '@/lib/trainRules';
import type { ThreatCheckSessionResponse, ThreatSessionResult, ThreatWindowProgress } from '@/types/threatCheck';
import type {
  TrainModeState,
  TrainProgressResponse,
  TrainSettingsResponse,
  TrainSettingsUpdate,
} from '@/types/train';

const api = vi.hoisted(() => ({
  getOpenSession: vi.fn(),
  startSession: vi.fn(),
  finishSession: vi.fn(),
  getSolution: vi.fn(),
}));
const train = vi.hoisted(() => ({
  getProgress: vi.fn(),
  getSettings: vi.fn(),
  updateSettings: vi.fn(),
}));
vi.mock('@/api/client', () => ({ threatCheckApi: api, trainApi: train }));
const SOLUTION_VIEW = vi.hoisted((): ThreatSolutionView => {
  const tree = { rootFocus: null, currentPath: [], sidelinePaths: [['g7g6']] };
  return { step: 'question', questionIdx: 1, side: 'game', trees: { pass: tree, game: tree } };
});
// The session's engine: which phases have one (jsdom has no Worker).
const gradingEngine = vi.hoisted(() => ({ enabled: [] as boolean[] }));
vi.mock('@/hooks/useTrainGradingEngine', () => ({
  useTrainGradingEngine: ({ enabled }: { enabled: boolean }) => {
    gradingEngine.enabled.push(enabled);
    return {};
  },
}));
const unlockAudio = vi.hoisted(() => vi.fn());
vi.mock('@/lib/sounds', () => ({ unlockAudio }));
// The level step's option-change is the host's only event.
const trackFeature = vi.hoisted(() => vi.fn());
vi.mock('@/lib/analytics', async () => {
  const actual = await vi.importActual<typeof import('@/lib/analytics')>('@/lib/analytics');
  return { ...actual, trackFeature };
});
vi.mock('@/components/train/threat-check/ThreatCheckDrill', () => ({
  ThreatCheckDrill: ({
    position,
    persona,
    onOver,
    onEnded,
    onSessionClosed,
    onSessionChanged,
  }: {
    position: number;
    persona: { id: string };
    onOver: () => void;
    onEnded: () => void;
    onSessionClosed: () => void;
    onSessionChanged: () => void;
  }) => (
    <div data-testid="drill-stub" data-persona={persona.id}>
      <button type="button" data-testid="drill-stub-over" onClick={onOver}>
        Over
      </button>
      <button type="button" data-testid="drill-stub-ended" onClick={onEnded}>
        Ended
      </button>
      <span data-testid="drill-stub-position">{position}</span>
      <button type="button" data-testid="drill-stub-closed" onClick={onSessionClosed}>
        Session closed
      </button>
      <button type="button" data-testid="drill-stub-changed" onClick={onSessionChanged}>
        Session changed
      </button>
    </div>
  ),
}));
vi.mock('@/components/train/threat-check/ThreatCheckSolution', () => ({
  ThreatCheckSolution: ({
    persona,
    onNext,
    onAnalyze,
    restoredView,
  }: {
    persona: { id: string };
    onNext: () => void;
    onAnalyze: (view: ThreatSolutionView) => void;
    restoredView: ThreatSolutionView | null;
  }) => (
    <div data-testid="solution-stub" data-persona={persona.id} data-restored={JSON.stringify(restoredView)}>
      <button type="button" data-testid="solution-stub-analyze" onClick={() => onAnalyze(SOLUTION_VIEW)}>
        Analyze
      </button>
      <button type="button" data-testid="solution-stub-next" onClick={onNext}>
        Next
      </button>
    </div>
  ),
}));
vi.mock('@/components/train/threat-check/ThreatCheckEndScreen', () => ({
  ThreatCheckEndScreen: ({ result, onDone }: { result: { score_pct: number }; onDone: () => void }) => (
    <div data-testid="end-stub" data-score={result.score_pct}>
      <button type="button" data-testid="end-stub-done" onClick={onDone}>
        Done
      </button>
    </div>
  ),
}));

import { MAX_SESSION_RESYNCS, SUPPLY_MAX_RETRIES, SUPPLY_RETRY_MS, ThreatCheckTab } from '../ThreatCheckTab';

const HTTP_CONFLICT = 409;
const HTTP_SERVER_ERROR = 500;
const SESSION_ID = 7;
const RULES_STEP_COUNT = MODE_RULES.threat_check.steps.length;

const SETTINGS: TrainSettingsResponse = {
  timezone: 'UTC',
  weekday_mask: 127,
  puzzles_per_session: 6,
  reminder_enabled: true,
  reminder_hour: 9,
  reminder_intent_at: '2026-01-01T00:00:00Z',
  intro_seen_at: '2026-01-01T00:00:00Z',
  reveal_tour_stage: 3,
  sr_explained_at: '2026-01-01T00:00:00Z',
  has_mobile_subscription: false,
  blunder_check_per_session: 6,
  blunder_check_level: null,
  threat_check_per_session: 3,
  sparring_games_per_day: 0,
};

/** The progress a host reads its two gates from. */
function progressWith({
  needsLevel = false,
  firstSessionDone = true,
  state = 'pending',
}: {
  needsLevel?: boolean;
  firstSessionDone?: boolean;
  state?: TrainModeState;
} = {}): TrainProgressResponse {
  return {
    ...PHASE_251_PROGRESS_FIELDS,
    modes: {
      ...PHASE_251_PROGRESS_FIELDS.modes,
      blunder_check: { ...PHASE_251_PROGRESS_FIELDS.modes.blunder_check, needs_level: needsLevel },
      threat_check: { ...THREAT_CHECK_MODE, first_session_done: firstSessionDone, state },
      sparring: SPARRING_MODE_OFF,
    },
  } as TrainProgressResponse;
}

const PENDING: ThreatWindowProgress = {
  position: 0,
  state: 'pending',
  outcome: null,
  points_scored: 0,
  points_possible: null,
};

/** A session just composed: its first window is still to play. */
const FRESH_SESSION: ThreatCheckSessionResponse = {
  session_id: SESSION_ID,
  window_count: 3,
  current_position: 0,
  session_points: 0,
  completed: false,
  windows: [PENDING, { ...PENDING, position: 1 }, { ...PENDING, position: 2 }],
};

/** An open session whose one window has ended: its solution was never left. */
const PLAYED_SESSION: ThreatCheckSessionResponse = {
  session_id: SESSION_ID,
  window_count: 1,
  current_position: null,
  session_points: 3,
  completed: false,
  windows: [{ position: 0, state: 'ended', outcome: 'cleared', points_scored: 3, points_possible: 3 }],
};

const RESULT: ThreatSessionResult = {
  session_id: SESSION_ID,
  session_points: 3,
  points_possible: 3,
  score_pct: 100,
  windows: PLAYED_SESSION.windows,
};

const ENDED: ThreatWindowProgress = {
  position: 0,
  state: 'ended',
  outcome: 'missed',
  points_scored: 0,
  points_possible: 3,
};

/** Window 0 has ended; window 1 is in the given state. */
function midSession(second: 'pending' | 'active'): ThreatCheckSessionResponse {
  return {
    session_id: SESSION_ID,
    window_count: 2,
    current_position: 1,
    session_points: 0,
    completed: false,
    windows: [ENDED, { position: 1, state: second, outcome: null, points_scored: 0, points_possible: null }],
  };
}

function httpError(status: number, detail?: string): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', { headers }, null, {
    status,
    statusText: 'Error',
    headers,
    config: { headers },
    data: detail === undefined ? {} : { detail },
  });
}

interface Callbacks {
  onImmersiveChange: ReturnType<typeof vi.fn<(immersive: boolean) => void>>;
  onExit: ReturnType<typeof vi.fn<() => void>>;
  onStarted: ReturnType<typeof vi.fn<() => void>>;
}

function renderTab(startRequested: boolean, { strict = false }: { strict?: boolean } = {}): Callbacks {
  const callbacks: Callbacks = { onImmersiveChange: vi.fn(), onExit: vi.fn(), onStarted: vi.fn() };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const tree = (
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <TooltipProvider>
          <ThreatCheckTab startRequested={startRequested} {...callbacks} />
          <PublishedRulesBar />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
  render(strict ? <StrictMode>{tree}</StrictMode> : tree);
  return callbacks;
}

/** Steps through Spike's rules to the last button and presses it. */
function passRules(): void {
  for (let step = 1; step < RULES_STEP_COUNT; step += 1) {
    fireEvent.click(screen.getByTestId('btn-train-rules-next-threat-check'));
  }
  fireEvent.click(screen.getByTestId('btn-train-rules-done-threat-check'));
}

beforeEach(() => {
  // The stubbed solution ignores its data; the host only needs the request to resolve.
  api.getSolution.mockResolvedValue({ questions: [] });
  api.getOpenSession.mockResolvedValue(null);
  api.startSession.mockResolvedValue(FRESH_SESSION);
  api.finishSession.mockResolvedValue(RESULT);
  train.getProgress.mockImplementation(async () => progressWith());
  train.getSettings.mockResolvedValue(SETTINGS);
  train.updateSettings.mockImplementation(async (body: TrainSettingsUpdate) => ({
    ...SETTINGS,
    blunder_check_level: body.blunder_check_level ?? null,
  }));
});

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  sessionStorage.clear();
});

describe('ThreatCheckTab with a Start request (the Today card\'s Start)', () => {
  it('starts the session at once for a user past the rules, immersive from the first paint', async () => {
    const { onImmersiveChange, onStarted, onExit } = renderTab(true);

    expect(screen.getByTestId('threat-check-opening')).toBeTruthy();
    expect(onImmersiveChange).toHaveBeenLastCalledWith(true);
    expect((await screen.findByTestId('drill-stub-position')).textContent).toBe('0');
    expect(api.startSession).toHaveBeenCalledTimes(1);
    expect(onStarted).toHaveBeenCalledTimes(1);
    expect(onExit).not.toHaveBeenCalled();
    expect(screen.queryByTestId('train-rules-threat-check')).toBeNull();
    expect(screen.queryByTestId('blunder-check-level-step')).toBeNull();
    // The host tracks nothing: the session row records the start.
    expect(trackFeature).not.toHaveBeenCalled();
  });

  it('sends one start request even when the mount effect runs twice (StrictMode)', async () => {
    renderTab(true, { strict: true });

    await screen.findByTestId('drill-stub');
    expect(api.startSession).toHaveBeenCalledTimes(1);
  });

  it('keeps the phone awake through the drill and the solution, and lets it sleep at the score', async () => {
    api.startSession.mockResolvedValue({ ...FRESH_SESSION, window_count: 1, windows: [PENDING] });
    const { request, release, uninstall } = installFakeWakeLock();
    try {
      renderTab(true);
      expect(request).not.toHaveBeenCalled();
      fireEvent.click(await screen.findByTestId('drill-stub-ended'));
      await screen.findByTestId('solution-stub');
      expect(request).toHaveBeenCalledTimes(1);
      expect(release).not.toHaveBeenCalled();
      fireEvent.click(screen.getByTestId('solution-stub-next'));
      await screen.findByTestId('end-stub');
      expect(release).toHaveBeenCalledTimes(1);
    } finally {
      uninstall();
    }
  });

  it('waits for the progress response before starting', async () => {
    let resolveProgress: (progress: TrainProgressResponse) => void = () => undefined;
    train.getProgress.mockImplementation(
      () => new Promise<TrainProgressResponse>((resolve) => (resolveProgress = resolve)),
    );
    renderTab(true);

    await waitFor(() => expect(train.getProgress).toHaveBeenCalled());
    expect(api.startSession).not.toHaveBeenCalled();
    await act(async () => resolveProgress(progressWith()));
    // The start refreshes the progress, and that second read never settles here: the first
    // window must not wait for it.
    await screen.findByTestId('drill-stub');
    expect(api.startSession).toHaveBeenCalledTimes(1);
    expect(train.getProgress).toHaveBeenCalledTimes(2);
  });

  it('shows Spike\'s rules before a first session, and their last button starts it (D-26, AC-13)', async () => {
    train.getProgress.mockImplementation(async () => progressWith({ firstSessionDone: false }));
    const { onStarted } = renderTab(true);

    const rules = await screen.findByTestId('train-rules-threat-check');
    expect(rules.querySelector('[data-testid="train-bot-bubble"]')?.getAttribute('aria-label')).toBe(
      'Spike the Hedgehog',
    );
    expect(screen.getByTestId('train-rules-text-threat-check').textContent).toBe(
      MODE_RULES.threat_check.steps[0]?.text,
    );
    expect(screen.getByTestId('train-rules-board-threat-check')).toBeTruthy();
    expect(api.startSession).not.toHaveBeenCalled();
    expect(screen.queryByTestId('threat-check-opening')).toBeNull();

    passRules();
    expect((await screen.findByTestId('drill-stub-position')).textContent).toBe('0');
    expect(api.startSession).toHaveBeenCalledTimes(1);
    expect(onStarted).toHaveBeenCalledTimes(1);
    // The rules' Start is a tap: the drill's sounds play from timers.
    expect(unlockAudio).toHaveBeenCalled();
    expect(screen.queryByTestId('train-rules-threat-check')).toBeNull();
  });

  it('Back on the rules\' first step leaves without starting', async () => {
    train.getProgress.mockImplementation(async () => progressWith({ firstSessionDone: false }));
    const { onExit } = renderTab(true);

    fireEvent.click(await screen.findByTestId('btn-train-rules-back-threat-check'));
    expect(onExit).toHaveBeenCalledTimes(1);
    expect(api.startSession).not.toHaveBeenCalled();
  });

  it('skips the rules on a resume: a session under way was started past them', async () => {
    train.getProgress.mockImplementation(async () =>
      progressWith({ firstSessionDone: false, state: 'in_progress' }),
    );
    api.startSession.mockResolvedValue(midSession('active'));
    renderTab(true);

    expect((await screen.findByTestId('drill-stub-position')).textContent).toBe('1');
    expect(screen.queryByTestId('train-rules-threat-check')).toBeNull();
    expect(api.getSolution).not.toHaveBeenCalled();
  });

  it('asks for the level once, with Threat Check\'s copy, then shows the rules, then starts (D-21, AC-9)', async () => {
    train.getProgress.mockImplementation(async () => progressWith({ needsLevel: true, firstSessionDone: false }));
    renderTab(true);

    const step = await screen.findByTestId('blunder-check-level-step');
    expect(step.textContent).toContain('show what they threaten');
    expect(step.textContent).not.toContain('good or blunder');
    expect(screen.queryByTestId('train-rules-threat-check')).toBeNull();
    await waitFor(() =>
      expect((screen.getByTestId('btn-blunder-check-level-start') as HTMLButtonElement).disabled).toBe(false),
    );
    fireEvent.click(screen.getByTestId('btn-blunder-check-level-beginner'));
    fireEvent.click(screen.getByTestId('btn-blunder-check-level-start'));

    // The level is the shared one: it is stored as the Blunder Check level.
    await screen.findByTestId('train-rules-threat-check');
    expect(train.updateSettings).toHaveBeenCalledTimes(1);
    expect(train.updateSettings.mock.calls[0]?.[0]).toMatchObject({ blunder_check_level: 'beginner' });
    expect(trackFeature).toHaveBeenCalledWith('option-change', {
      target: 'train-blunder-check-level',
      value: 'beginner',
    });
    expect(api.startSession).not.toHaveBeenCalled();

    passRules();
    await screen.findByTestId('drill-stub');
    expect(api.startSession).toHaveBeenCalledTimes(1);
  });

  it('a failed level save shows the error and starts nothing', async () => {
    train.getProgress.mockImplementation(async () => progressWith({ needsLevel: true }));
    train.updateSettings.mockRejectedValue(httpError(HTTP_SERVER_ERROR));
    renderTab(true);

    await screen.findByTestId('blunder-check-level-step');
    await waitFor(() =>
      expect((screen.getByTestId('btn-blunder-check-level-start') as HTMLButtonElement).disabled).toBe(false),
    );
    fireEvent.click(screen.getByTestId('btn-blunder-check-level-start'));

    await waitFor(() => expect(train.updateSettings).toHaveBeenCalledTimes(1));
    expect(screen.getByTestId('blunder-check-level-step')).toBeTruthy();
    expect(api.startSession).not.toHaveBeenCalled();
  });

  it('resumes onto the solution of the last ended window when its Next was never pressed (D-23)', async () => {
    api.startSession.mockResolvedValue(midSession('pending'));
    renderTab(true);

    expect(await screen.findByTestId('solution-stub')).toBeTruthy();
    expect(api.getSolution).toHaveBeenCalledWith(SESSION_ID, 0);
    expect(screen.queryByTestId('drill-stub')).toBeNull();
    // Next goes on with the window after it and forgets the solution.
    fireEvent.click(screen.getByTestId('solution-stub-next'));
    expect((await screen.findByTestId('drill-stub-position')).textContent).toBe('1');
    expect(readThreatSolutionMarker()).toBeNull();
  });

  it('has a grading engine while a session is on screen, none before it and none on its score (282 D-33)', async () => {
    gradingEngine.enabled.length = 0;
    api.startSession.mockResolvedValue(PLAYED_SESSION);
    renderTab(true);
    expect(gradingEngine.enabled.at(-1)).toBe(false);
    await screen.findByTestId('solution-stub');
    expect(gradingEngine.enabled.at(-1)).toBe(true);
    const opened = gradingEngine.enabled.indexOf(true);
    fireEvent.click(screen.getByTestId('solution-stub-next'));
    await screen.findByTestId('end-stub');
    expect(gradingEngine.enabled.at(-1)).toBe(false);
    // One Worker for the whole session: no gap between its first screen and its score.
    expect(gradingEngine.enabled.slice(opened, gradingEngine.enabled.lastIndexOf(true))).not.toContain(false);
  });

  it('a Start that answers today\'s finished session shows its score, not a solution (D-15)', async () => {
    api.startSession.mockResolvedValue({ ...PLAYED_SESSION, completed: true });
    const { onImmersiveChange, onExit } = renderTab(true);

    const end = await screen.findByTestId('end-stub');
    expect(end.getAttribute('data-score')).toBe('100');
    // The mutation passes its own context as a second argument.
    expect(api.finishSession.mock.calls[0]?.[0]).toBe(SESSION_ID);
    expect(api.getSolution).not.toHaveBeenCalled();
    expect(screen.queryByTestId('solution-stub')).toBeNull();
    // The score screen is not immersive: the tab bar is back.
    expect(onImmersiveChange).toHaveBeenLastCalledWith(false);
    fireEvent.click(screen.getByTestId('end-stub-done'));
    expect(onExit).toHaveBeenCalledTimes(1);
  });

  it('finishing the last window ends on the score, with no way to start another session (D-15)', async () => {
    api.startSession.mockResolvedValue(PLAYED_SESSION);
    renderTab(true);

    fireEvent.click(await screen.findByTestId('solution-stub-next'));
    await screen.findByTestId('end-stub');
    expect(api.finishSession).toHaveBeenCalledTimes(1);
    expect(api.startSession).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('threat-check-btn-again')).toBeNull();
    expect(screen.queryByTestId('threat-check-btn-start')).toBeNull();
  });

  describe('no sequences ready: the session starts by itself (Phase 282 D-18)', () => {
    beforeEach(() => {
      // Real time still passes for the async utilities; the retry timer is advanced by hand.
      vi.useFakeTimers({ shouldAdvanceTime: true });
    });
    afterEach(() => {
      vi.useRealTimers();
    });

    async function advance(ms: number): Promise<void> {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(ms);
      });
    }

    it('says the sequences are being prepared and starts once they are ready, without a tap', async () => {
      api.startSession.mockRejectedValueOnce(httpError(HTTP_CONFLICT, NO_SUPPLY_DETAIL));
      const { onExit, onStarted } = renderTab(true);

      const line = await screen.findByTestId('threat-check-no-supply');
      expect(line.textContent).toContain('being prepared');
      expect(line.textContent).toContain('starts by itself');
      // Nothing to press while the host asks again by itself, only the way back.
      expect(screen.queryByTestId('threat-check-btn-retry-start')).toBeNull();
      expect(screen.getByTestId('threat-check-btn-back')).toBeTruthy();
      expect(onStarted).not.toHaveBeenCalled();

      // Not before the interval has passed (real time moves the fake clock a little too).
      await advance(SUPPLY_RETRY_MS / 2);
      expect(api.startSession).toHaveBeenCalledTimes(1);
      await advance(SUPPLY_RETRY_MS / 2);
      await screen.findByTestId('drill-stub');
      expect(api.startSession).toHaveBeenCalledTimes(2);
      expect(onStarted).toHaveBeenCalledTimes(1);
      expect(onExit).not.toHaveBeenCalled();
    });

    it('asks once per interval while the preparation runs, and the line stays on screen', async () => {
      api.startSession.mockRejectedValue(httpError(HTTP_CONFLICT, NO_SUPPLY_DETAIL));
      renderTab(true);
      await screen.findByTestId('threat-check-no-supply');

      for (let repeat = 1; repeat <= 3; repeat += 1) {
        await advance(SUPPLY_RETRY_MS);
        await waitFor(() => expect(api.startSession).toHaveBeenCalledTimes(1 + repeat));
        // No flicker back to the plain wait between two requests.
        expect(screen.getByTestId('threat-check-no-supply')).toBeTruthy();
      }
    });

    it('gives up after the last repeat and offers Try again, which starts a new round', async () => {
      api.startSession.mockRejectedValue(httpError(HTTP_CONFLICT, NO_SUPPLY_DETAIL));
      renderTab(true);
      await screen.findByTestId('threat-check-no-supply');

      for (let repeat = 1; repeat <= SUPPLY_MAX_RETRIES; repeat += 1) {
        await advance(SUPPLY_RETRY_MS);
        await waitFor(() => expect(api.startSession).toHaveBeenCalledTimes(1 + repeat));
      }
      const exhausted = await screen.findByTestId('threat-check-no-supply-exhausted');
      expect(exhausted.textContent).toContain('not ready yet');
      expect(screen.queryByTestId('threat-check-no-supply')).toBeNull();
      // No further request by itself.
      await advance(SUPPLY_RETRY_MS * 3);
      expect(api.startSession).toHaveBeenCalledTimes(1 + SUPPLY_MAX_RETRIES);

      fireEvent.click(screen.getByTestId('threat-check-btn-retry-start'));
      await screen.findByTestId('threat-check-no-supply');
      expect(api.startSession).toHaveBeenCalledTimes(2 + SUPPLY_MAX_RETRIES);
      await advance(SUPPLY_RETRY_MS);
      await waitFor(() => expect(api.startSession).toHaveBeenCalledTimes(3 + SUPPLY_MAX_RETRIES));
    });

    it('Back returns to the Today card, and nothing is asked after the host is gone', async () => {
      api.startSession.mockRejectedValue(httpError(HTTP_CONFLICT, NO_SUPPLY_DETAIL));
      const { onExit } = renderTab(true);

      await screen.findByTestId('threat-check-no-supply');
      fireEvent.click(screen.getByTestId('threat-check-btn-back'));
      expect(onExit).toHaveBeenCalledTimes(1);
      cleanup();
      await advance(SUPPLY_RETRY_MS * 2);
      expect(api.startSession).toHaveBeenCalledTimes(1);
    });
  });

  it('returns to the Today card when the mode was switched off elsewhere (D-16)', async () => {
    api.startSession.mockRejectedValue(httpError(HTTP_CONFLICT, MODE_OFF_DETAIL));
    const { onExit } = renderTab(true);

    await waitFor(() => expect(onExit).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('drill-stub')).toBeNull();
  });

  it('any other start failure shows the error with Try again and Back', async () => {
    api.startSession.mockRejectedValue(httpError(HTTP_SERVER_ERROR));
    const { onExit } = renderTab(true);

    expect((await screen.findByTestId('threat-check-start-error')).textContent).toBe(
      'Failed to start a session. Something went wrong. Please try again in a moment.',
    );
    expect(screen.queryByTestId('threat-check-no-supply')).toBeNull();
    expect(screen.getByTestId('threat-check-btn-retry-start')).toBeTruthy();
    expect(onExit).not.toHaveBeenCalled();
  });

  it('a failed progress read shows the load error with Back and starts nothing', async () => {
    train.getProgress.mockRejectedValue(httpError(HTTP_SERVER_ERROR));
    const { onExit } = renderTab(true);

    expect((await screen.findByTestId('threat-check-load-error')).textContent).toBe(
      'Failed to load Threat Check. Something went wrong. Please try again in a moment.',
    );
    expect(api.startSession).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId('threat-check-btn-back'));
    expect(onExit).toHaveBeenCalledTimes(1);
  });

  it('a second Try again while the first is on its way sends no second start', async () => {
    api.startSession.mockRejectedValueOnce(httpError(HTTP_SERVER_ERROR));
    renderTab(true);
    const retry = await screen.findByTestId('threat-check-btn-retry-start');
    // The retried start stays on its way.
    api.startSession.mockReturnValue(new Promise<ThreatCheckSessionResponse>(() => undefined));

    fireEvent.click(retry);
    fireEvent.click(retry);
    await waitFor(() => expect(api.startSession).toHaveBeenCalledTimes(2));
    await act(async () => {
      await Promise.resolve();
    });
    expect(api.startSession).toHaveBeenCalledTimes(2);
  });

  describe('a session resized on another device after its start (review finding, Phase 282)', () => {
    it('a longer session: the refused finish reads it again and plays its next window', async () => {
      // This device read a session of one window; another device then made it two.
      api.startSession.mockResolvedValue(PLAYED_SESSION);
      api.finishSession.mockRejectedValueOnce(httpError(HTTP_CONFLICT, OPEN_WINDOWS_DETAIL));
      api.getOpenSession.mockResolvedValue(midSession('pending'));
      renderTab(true);

      fireEvent.click(await screen.findByTestId('solution-stub-next'));
      // Straight to the new window: the solution before it was seen already.
      expect((await screen.findByTestId('drill-stub-position')).textContent).toBe('1');
      expect(screen.queryByTestId('threat-check-btn-retry-finish')).toBeNull();
      expect(api.finishSession).toHaveBeenCalledTimes(1);
    });

    it('a window taken out of the session: the drill hands over and the session is finished', async () => {
      // All windows the shorter session keeps have ended; it was not finished yet.
      api.getOpenSession.mockResolvedValue(PLAYED_SESSION);
      renderTab(true);

      fireEvent.click(await screen.findByTestId('drill-stub-changed'));
      await screen.findByTestId('end-stub');
      expect(api.finishSession).toHaveBeenCalledTimes(1);
    });

    it('a session closed in the meantime ends on its score', async () => {
      api.getOpenSession.mockResolvedValue(null);
      renderTab(true);

      fireEvent.click(await screen.findByTestId('drill-stub-changed'));
      await screen.findByTestId('end-stub');
    });

    it('switched off during the better move: the refused solution ends on the score', async () => {
      // The last window ended, its solution is still to be seen; the server keeps it back, as the
      // session could be opened again today with its better move still to play.
      api.startSession.mockResolvedValue(PLAYED_SESSION);
      api.getSolution.mockRejectedValue(httpError(HTTP_CONFLICT, WINDOW_OPEN_DETAIL));
      api.getOpenSession.mockResolvedValue(null);
      renderTab(true);

      await screen.findByTestId('end-stub');
      expect(api.getSolution).toHaveBeenCalledTimes(1);
      expect(api.finishSession).toHaveBeenCalledTimes(1);
      expect(readThreatSolutionMarker()).toBeNull();
    });

    it('a solution refused while the session is open goes back to the window being played', async () => {
      api.startSession.mockResolvedValue(PLAYED_SESSION);
      api.getSolution.mockRejectedValue(httpError(HTTP_CONFLICT, WINDOW_OPEN_DETAIL));
      api.getOpenSession.mockResolvedValue(midSession('pending'));
      renderTab(true);

      expect((await screen.findByTestId('drill-stub-position')).textContent).toBe('1');
      expect(api.finishSession).not.toHaveBeenCalled();
    });

    it('a server that keeps refusing the finish ends on the failure, not in a loop', async () => {
      api.startSession.mockResolvedValue(PLAYED_SESSION);
      api.finishSession.mockRejectedValue(httpError(HTTP_CONFLICT, OPEN_WINDOWS_DETAIL));
      // The re-read keeps answering a session with nothing left to play.
      api.getOpenSession.mockResolvedValue(PLAYED_SESSION);
      renderTab(true);

      fireEvent.click(await screen.findByTestId('solution-stub-next'));
      expect(await screen.findByTestId('threat-check-btn-retry-finish')).toBeTruthy();
      expect(api.finishSession).toHaveBeenCalledTimes(1 + MAX_SESSION_RESYNCS);
    });
  });

  it('a session closed under the drill ends on its score (D-16)', async () => {
    renderTab(true);

    fireEvent.click(await screen.findByTestId('drill-stub-closed'));
    await screen.findByTestId('end-stub');
    // The mutation passes its own context as a second argument.
    expect(api.finishSession.mock.calls[0]?.[0]).toBe(SESSION_ID);
  });
});

describe('ThreatCheckTab without a Start request (a reload, a deep link, Back from Analysis)', () => {
  it('never starts a session: with none open it returns to the Today card', async () => {
    api.getOpenSession.mockResolvedValue(null);
    // A first-time user: the visit must not even show the rules.
    train.getProgress.mockImplementation(async () => progressWith({ firstSessionDone: false, needsLevel: true }));
    const { onExit, onStarted } = renderTab(false);

    await waitFor(() => expect(onExit).toHaveBeenCalledTimes(1));
    expect(api.startSession).not.toHaveBeenCalled();
    expect(onStarted).not.toHaveBeenCalled();
    expect(screen.queryByTestId('train-rules-threat-check')).toBeNull();
    expect(screen.queryByTestId('blunder-check-level-step')).toBeNull();
  });

  it('resumes the open session on its next window, without a start request', async () => {
    api.getOpenSession.mockResolvedValue(midSession('active'));
    const { onExit, onStarted } = renderTab(false);

    expect((await screen.findByTestId('drill-stub-position')).textContent).toBe('1');
    expect(api.startSession).not.toHaveBeenCalled();
    expect(api.getSolution).not.toHaveBeenCalled();
    expect(onExit).not.toHaveBeenCalled();
    // Not a Start tap: the feature-route step is not recorded here.
    expect(onStarted).not.toHaveBeenCalled();
  });

  it('reopens the solution after a reload without a click, with the same host (D-23)', async () => {
    api.getOpenSession.mockResolvedValue(midSession('pending'));
    saveThreatSolutionMarker({ sessionId: SESSION_ID, position: 0, personaId: 'wall-800' });
    renderTab(false);

    const solution = await screen.findByTestId('solution-stub');
    expect(solution.getAttribute('data-persona')).toBe('wall-800');
    expect(api.getSolution).toHaveBeenCalledWith(SESSION_ID, 0);
    // A read, not a start.
    expect(api.startSession).not.toHaveBeenCalled();
    expect(readThreatSolutionMarker()).toEqual({ sessionId: SESSION_ID, position: 0, personaId: 'wall-800' });
  });

  it('keeps the drill\'s bot on its solution and through a reload (D-23)', async () => {
    // Enough rounds that a bot drawn again would show: the marker must name the one on screen.
    for (let round = 0; round < 8; round += 1) {
      sessionStorage.clear();
      api.getOpenSession.mockResolvedValue(midSession('active'));
      renderTab(false);
      const bot = (await screen.findByTestId('drill-stub')).getAttribute('data-persona');
      fireEvent.click(screen.getByTestId('drill-stub-ended'));
      expect((await screen.findByTestId('solution-stub')).getAttribute('data-persona')).toBe(bot);
      expect(readThreatSolutionMarker()?.personaId).toBe(bot);
      cleanup();
    }
  });

  it('reopens the last solution of a session its last window completed, then shows the score (D-23)', async () => {
    api.getOpenSession.mockResolvedValue({ ...PLAYED_SESSION, completed: true });
    saveThreatSolutionMarker({ sessionId: SESSION_ID, position: 0, personaId: 'wall-800' });
    const { onExit } = renderTab(false);

    expect((await screen.findByTestId('solution-stub')).getAttribute('data-persona')).toBe('wall-800');
    expect(onExit).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId('solution-stub-next'));
    expect(await screen.findByTestId('end-stub')).toBeTruthy();
    expect(readThreatSolutionMarker()).toBeNull();
  });

  it('a reload while the last grade is still on screen reopens its solution', async () => {
    api.getOpenSession.mockResolvedValue(FRESH_SESSION);
    renderTab(false);
    fireEvent.click(await screen.findByTestId('drill-stub-over'));
    const bot = screen.getByTestId('drill-stub').getAttribute('data-persona');
    expect(readThreatSolutionMarker()).toMatchObject({ sessionId: SESSION_ID, position: 0, personaId: bot });
  });

  it('a completed session without its marker returns to the Today card', async () => {
    api.getOpenSession.mockResolvedValue({ ...PLAYED_SESSION, completed: true });
    const { onExit } = renderTab(false);

    await waitFor(() => expect(onExit).toHaveBeenCalledTimes(1));
    expect(api.getSolution).not.toHaveBeenCalled();
    expect(api.finishSession).not.toHaveBeenCalled();
  });

  it('Back from Analyze hands the solution what was on screen, and a reload after it too (D-31)', async () => {
    api.getOpenSession.mockResolvedValue(midSession('pending'));
    renderTab(false);
    expect((await screen.findByTestId('solution-stub')).getAttribute('data-restored')).toBe('null');
    const persona = screen.getByTestId('solution-stub').getAttribute('data-persona');
    fireEvent.click(screen.getByTestId('solution-stub-analyze'));

    for (let visit = 0; visit < 2; visit += 1) {
      cleanup();
      renderTab(false);
      const solution = await screen.findByTestId('solution-stub');
      expect(JSON.parse(solution.getAttribute('data-restored') ?? '')).toEqual(SOLUTION_VIEW);
      expect(solution.getAttribute('data-persona')).toBe(persona);
    }
  });

  it('a malformed view in the marker costs only the view (D-31)', async () => {
    api.getOpenSession.mockResolvedValue(midSession('pending'));
    const view = { ...SOLUTION_VIEW, trees: { pass: 'broken' } } as unknown as ThreatSolutionView;
    saveThreatSolutionMarker({ sessionId: SESSION_ID, position: 0, personaId: 'wall-800', view });
    renderTab(false);

    const solution = await screen.findByTestId('solution-stub');
    expect(solution.getAttribute('data-persona')).toBe('wall-800');
    expect(solution.getAttribute('data-restored')).toBe('null');
  });

  it('reopens a solution still to be seen without a marker too (a closed tab, a second device)', async () => {
    api.getOpenSession.mockResolvedValue(midSession('pending'));
    renderTab(false);

    expect(await screen.findByTestId('solution-stub')).toBeTruthy();
    expect(api.getSolution).toHaveBeenCalledWith(SESSION_ID, 0);
  });

  it('drops a marker that no longer names the solution to resume onto', async () => {
    // The session went on (window 1 was started on another device) since the marker was written.
    api.getOpenSession.mockResolvedValue(midSession('active'));
    saveThreatSolutionMarker({ sessionId: SESSION_ID, position: 0, personaId: 'wall-800' });
    renderTab(false);

    expect((await screen.findByTestId('drill-stub-position')).textContent).toBe('1');
    expect(readThreatSolutionMarker()).toBeNull();
    expect(screen.queryByTestId('solution-stub')).toBeNull();
    expect(api.getSolution).not.toHaveBeenCalled();
  });

  it('drops the marker of another session and returns to the Today card', async () => {
    api.getOpenSession.mockResolvedValue(null);
    saveThreatSolutionMarker({ sessionId: SESSION_ID, position: 0, personaId: 'wall-800' });
    const { onExit } = renderTab(false);

    await waitFor(() => expect(onExit).toHaveBeenCalledTimes(1));
    expect(readThreatSolutionMarker()).toBeNull();
  });

  it('a failed open-session read shows the load error with Back', async () => {
    api.getOpenSession.mockRejectedValue(httpError(HTTP_SERVER_ERROR));
    const { onExit } = renderTab(false);

    expect(await screen.findByTestId('threat-check-load-error')).toBeTruthy();
    expect(onExit).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId('threat-check-btn-back'));
    expect(onExit).toHaveBeenCalledTimes(1);
    expect(api.startSession).not.toHaveBeenCalled();
  });
});

describe('unseenSolutionPosition', () => {
  it('is null for a session whose first window is still to play', () => {
    expect(unseenSolutionPosition(FRESH_SESSION)).toBeNull();
  });

  it('is the last ended window while the next one is pending', () => {
    expect(unseenSolutionPosition(midSession('pending'))).toBe(0);
    expect(unseenSolutionPosition(midSession('active'))).toBeNull();
  });

  it('is the last window of a session that was never finished', () => {
    expect(unseenSolutionPosition(PLAYED_SESSION)).toBe(0);
  });
});
