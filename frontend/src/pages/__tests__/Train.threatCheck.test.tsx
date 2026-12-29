// @vitest-environment jsdom
/**
 * Train.threatCheck.test.tsx: Threat Check as the third Train mode on the page (Phase 282 D-21,
 * D-26, D-27; AC-9, AC-13). The Today card's Start opens the drill on its own route for any
 * user (no beta flag, guests included), a mere visit of that route never creates a session,
 * the exit returns to the card, and the score screens hand off between the three modes.
 *
 * Mocks mirror Train.blunderCheckToday.test.tsx (profile, ChessBoard, api client, FakeWorker).
 */
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, configure, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { ComponentType } from 'react';
import { useEffect } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, useLocation, useNavigate } from 'react-router';
import type { NavigateFunction } from 'react-router';
import { TooltipProvider } from '@/components/ui/tooltip';
import { PublishedRulesBar } from '@/components/train/__tests__/PublishedRulesBar';
import {
  PHASE_251_PROGRESS_FIELDS,
  SPARRING_MODE_OFF,
  THREAT_CHECK_MODE,
} from '@/components/train/__tests__/trainProgressFixtures';
import { MODE_RULES } from '@/lib/trainRules';
import type { BlunderCheckSessionResponse, SessionResultResponse } from '@/types/blunderCheck';
import type { ThreatCheckSessionResponse, ThreatSessionResult } from '@/types/threatCheck';
import type {
  TrainModeState,
  TrainProgressResponse,
  TrainSessionResponse,
  TrainSettingsResponse,
} from '@/types/train';
import type { FeatureRouteState, UserProfile } from '@/types/users';

/** A registered user without the beta flag: the mode is live for everyone (D-21). */
const PROFILE = {
  is_guest: false,
  beta_enabled: false,
  email: 'runner@example.com',
  feedback_ask: { active: false },
  active_days: 1,
  impersonation: null,
  feature_route: null,
} as unknown as UserProfile;

const profileState = vi.hoisted(() => ({
  isGuest: false,
  featureRoute: null as FeatureRouteState | null,
}));

/** Stable identity per state: the page reads the profile every render. */
const profileCache = new Map<string, UserProfile>();
function currentProfile(): UserProfile {
  const key = `${profileState.isGuest}|${JSON.stringify(profileState.featureRoute)}`;
  let profile = profileCache.get(key);
  if (profile == null) {
    profile = { ...PROFILE, is_guest: profileState.isGuest, feature_route: profileState.featureRoute };
    profileCache.set(key, profile);
  }
  return profile;
}

vi.mock('@/hooks/useUserProfile', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/hooks/useUserProfile')>()),
  useUserProfile: () => ({ data: currentProfile(), isPending: false, isError: false }),
  hasImportedGames: () => true,
}));

vi.mock('@/hooks/useReadiness', () => ({
  useReadiness: () => ({ tier1: true, tier2: true }),
}));

vi.mock('@/hooks/useFeedbackAsk', () => ({
  useFeedbackAsk: () => ({ mutate: vi.fn() }),
}));

// The guest landing's sign-up ask reads the auth context.
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ token: 'test-token', logoutForPromotion: vi.fn() }),
}));

// The audio unlock must run synchronously inside the Start tap (the moves play from timers).
const unlockAudio = vi.hoisted(() => vi.fn());
vi.mock('@/lib/sounds', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/sounds')>()),
  unlockAudio,
}));

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as unknown as { ResizeObserver: typeof ResizeObserverStub }).ResizeObserver =
  ResizeObserverStub;

vi.mock('@/components/board/ChessBoard', () => ({
  ChessBoard: ({ position }: { position: string }) => (
    <div data-testid="chessboard" data-position={position} />
  ),
}));

vi.mock('@/lib/confetti', async () => {
  const actual = await vi.importActual<typeof import('@/lib/confetti')>('@/lib/confetti');
  return { ...actual, fireWinConfetti: vi.fn(), firePartialConfetti: vi.fn() };
});

configure({ asyncUtilTimeout: 10000 });

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const DRILL_PATH = '/train/threat-check';
const FEATURE_ROUTE_URL = '/users/me/feature-route';

const PUZZLE_SESSION: TrainSessionResponse = {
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

const SETTINGS: TrainSettingsResponse = {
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
  blunder_check_per_session: 6,
  blunder_check_level: null,
  threat_check_per_session: 3,
  sparring_games_per_day: 0,
};

interface ModeStates {
  puzzles?: TrainModeState;
  blunderCheck?: TrainModeState;
  threatCheck?: TrainModeState;
  /** False: a first-time Threat Check user, who gets Spike's rules. */
  threatFirstSessionDone?: boolean;
  needsLevel?: boolean;
}

function progressWith({
  puzzles = 'pending',
  blunderCheck = 'pending',
  threatCheck = 'pending',
  threatFirstSessionDone = true,
  needsLevel = false,
}: ModeStates = {}): TrainProgressResponse {
  const modes = PHASE_251_PROGRESS_FIELDS.modes;
  return {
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
    modes: {
      puzzles: { ...modes.puzzles, state: puzzles, remaining: 1, pending: 1 },
      // Past Bruno's rules, so a hand-off to Blunder Check composes at once.
      blunder_check: { ...modes.blunder_check, state: blunderCheck, first_session_done: true, needs_level: needsLevel },
      threat_check: { ...THREAT_CHECK_MODE, state: threatCheck, first_session_done: threatFirstSessionDone },
      sparring: SPARRING_MODE_OFF,
    },
  };
}

const THREAT_SESSION: ThreatCheckSessionResponse = {
  session_id: 9,
  window_count: 3,
  current_position: 0,
  session_points: 0,
  completed: false,
  windows: [
    { position: 0, state: 'pending', outcome: null, points_scored: 0, points_possible: null },
    { position: 1, state: 'pending', outcome: null, points_scored: 0, points_possible: null },
    { position: 2, state: 'pending', outcome: null, points_scored: 0, points_possible: null },
  ],
};
/** Today's session, already finished: the Start shows its score (D-15). */
const THREAT_SESSION_DONE: ThreatCheckSessionResponse = {
  ...THREAT_SESSION,
  current_position: null,
  completed: true,
  session_points: 6,
  windows: THREAT_SESSION.windows.map((w) => ({
    ...w,
    state: 'ended' as const,
    outcome: 'cleared' as const,
    points_scored: 2,
    points_possible: 3,
  })),
};
const THREAT_RESULT: ThreatSessionResult = {
  session_id: 9,
  session_points: 6,
  points_possible: 9,
  score_pct: 66,
  windows: THREAT_SESSION_DONE.windows,
};

const BLUNDER_SESSION: BlunderCheckSessionResponse = {
  session_id: 7,
  window_count: 6,
  current_position: 0,
  session_points: 0,
  windows: [],
};
const BLUNDER_RESULT: SessionResultResponse = {
  session_id: 7,
  session_points: 20,
  points_possible: 30,
  score_pct: 67,
  windows: [],
};

const getProgress = vi.fn(async (): Promise<TrainProgressResponse> => progressWith());
const puzzleCompose = vi.fn(async (): Promise<TrainSessionResponse> => PUZZLE_SESSION);
const blunderCompose = vi.fn(async (): Promise<BlunderCheckSessionResponse> => BLUNDER_SESSION);
const threatOpen = vi.fn(async (): Promise<ThreatCheckSessionResponse | null> => null);
const threatStart = vi.fn(async (): Promise<ThreatCheckSessionResponse> => THREAT_SESSION);
const threatFinish = vi.fn(async (): Promise<ThreatSessionResult> => THREAT_RESULT);
const threatPrepare = vi.fn(async (): Promise<void> => undefined);
const featureRoutePost = vi.fn<(url: string, body?: unknown) => Promise<{ data: FeatureRouteState }>>(async () => ({
  data: { steps: {}, current: null },
}));

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return {
    ...actual,
    apiClient: {
      ...actual.apiClient,
      post: (url: string, body?: unknown) => featureRoutePost(url, body),
    },
    trainApi: {
      getCurrentSession: async () => ({ today: PUZZLE_SESSION.session_date, session: PUZZLE_SESSION }),
      composeOrResumeSession: () => puzzleCompose(),
      solvePuzzle: vi.fn(),
      revealPuzzle: vi.fn(),
      getSettings: async () => SETTINGS,
      updateSettings: vi.fn(),
      getProgress: () => getProgress(),
      getLeaderboard: async () => ({
        week_start: '2032-01-05',
        week_end: '2032-01-12',
        seconds_remaining: 388800,
        points: { rows: [], viewer: null, last_week: null },
        accuracy: { rows: [], viewer: null, last_week: null },
      }),
      getArchive: async () => ({ items: [], total: 0 }),
      getUnclaimedMedals: async () => ({ medals: [] }),
      claimMedals: vi.fn(),
      stampOnboarding: async () => SETTINGS,
    },
    blunderCheckApi: {
      getOpenSession: async () => null,
      composeOrResumeSession: () => blunderCompose(),
      startWindow: () => new Promise(() => {}),
      answer: vi.fn(),
      finishSession: async () => BLUNDER_RESULT,
    },
    threatCheckApi: {
      prepareSession: () => threatPrepare(),
      getOpenSession: () => threatOpen(),
      startSession: () => threatStart(),
      // The window request stays pending: these tests only need the drill shell on screen.
      startWindow: () => new Promise(() => {}),
      beginWindow: () => new Promise(() => {}),
      answer: vi.fn(),
      getSolution: () => new Promise(() => {}),
      finishSession: () => threatFinish(),
    },
    postReviewKeepalive: vi.fn(),
  };
});

class FakeWorker {
  onmessage: ((e: MessageEvent<string>) => void) | null = null;

  postMessage(msg: string | { progressPort: unknown }): void {
    if (typeof msg !== 'string') return;
    if (msg === 'uci') this.emit('uciok');
    else if (msg === 'isready') this.emit('readyok');
  }

  terminate(): void {}

  private emit(data: string): void {
    this.onmessage?.(new MessageEvent('message', { data }));
  }
}

let TrainPage: ComponentType;

/** The router's navigate, for leaving a route the way a nav link or the browser's Back does. */
let routerNavigate: NavigateFunction = () => undefined;

function LocationProbe() {
  const navigate = useNavigate();
  useEffect(() => {
    routerNavigate = navigate;
  }, [navigate]);
  return <div data-testid="location-probe">{useLocation().pathname}</div>;
}

function currentPath(): string {
  return screen.getByTestId('location-probe').textContent ?? '';
}

function renderTrainPage(initialEntries: string[] = ['/train']) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <QueryClientProvider client={queryClient}>
        <TooltipProvider>
          <LocationProbe />
          <TrainPage />
          <PublishedRulesBar />
        </TooltipProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

/** The route-step posts the page has issued so far. */
function routePosts(): unknown[] {
  return featureRoutePost.mock.calls.filter((call) => call[0] === FEATURE_ROUTE_URL).map((call) => call[1]);
}

beforeAll(async () => {
  TrainPage = (await import('@/pages/Train')).default;
});

beforeEach(() => {
  vi.stubGlobal(
    'Worker',
    vi.fn(function (this: unknown) {
      return new FakeWorker();
    }),
  );
  vi.stubGlobal('scrollTo', vi.fn());
  vi.stubGlobal(
    'matchMedia',
    vi.fn().mockImplementation((query: string) => ({
      matches: query === '(min-width: 640px)',
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  );
  getProgress.mockReset();
  getProgress.mockImplementation(async () => progressWith());
  puzzleCompose.mockClear();
  blunderCompose.mockClear();
  threatOpen.mockReset();
  threatOpen.mockImplementation(async () => null);
  threatStart.mockReset();
  threatStart.mockImplementation(async () => THREAT_SESSION);
  threatFinish.mockClear();
  threatPrepare.mockClear();
  featureRoutePost.mockClear();
  unlockAudio.mockClear();
  localStorage.clear();
});

afterEach(() => {
  profileState.isGuest = false;
  profileState.featureRoute = null;
  cleanup();
  vi.unstubAllGlobals();
  sessionStorage.clear();
  localStorage.clear();
});

describe('Train: the landing has four live mode cards (282 D-27, 288)', () => {
  it('shows Threat Check as the third card, live, with no beta flag and no Threats tab', async () => {
    renderTrainPage();

    const start = await screen.findByTestId('btn-train-threat-check-start');
    expect(start.textContent).toBe('Start');
    const cards = screen.getByTestId('train-mode-cards');
    expect([...cards.children].map((card) => card.getAttribute('data-testid'))).toEqual([
      'train-mode-settings-puzzles',
      'train-mode-settings-blunder-check',
      'train-mode-settings-threat-check',
      'train-mode-settings-sparring',
    ]);
    expect(screen.queryByTestId('train-teaser-routine')).toBeNull();
    expect(screen.queryByTestId('tab-train-threat-check')).toBeNull();
    // Opening Train starts nothing.
    await act(async () => {});
    expect(threatStart).not.toHaveBeenCalled();
    expect(threatOpen).not.toHaveBeenCalled();
  });
});

describe('Train: a mode\'s rules on their own page (D-35, AC-13)', () => {
  const openFromCard = async (slug: string): Promise<void> => {
    fireEvent.click(await screen.findByTestId(`btn-train-mode-settings-${slug}`));
    fireEvent.click(await screen.findByTestId(`btn-train-mode-rules-${slug}`));
    await screen.findByTestId(`train-rules-${slug}`);
  };

  it.each([
    ['blunder-check', 'blunder_check', 'Bruno the Badger'],
    ['threat-check', 'threat_check', 'Spike the Hedgehog'],
  ] as const)('%s: the card opens it, Got it returns to the card as it was', async (slug, mode, coach) => {
    renderTrainPage();
    await screen.findByTestId(`btn-train-mode-settings-${slug}`);
    vi.stubGlobal('scrollY', 480);
    await openFromCard(slug);

    expect(currentPath()).toBe(`/train/rules/${slug}`);
    expect(window.scrollTo).toHaveBeenLastCalledWith({ top: 0 });
    expect(screen.queryByTestId('train-tabs')).toBeNull();
    expect(screen.getByTestId(`train-rules-${slug}`).textContent).toContain(coach);
    for (let step = 1; step < MODE_RULES[mode].steps.length; step += 1) {
      fireEvent.click(screen.getByTestId(`btn-train-rules-next-${slug}`));
    }
    expect(screen.getByTestId(`btn-train-rules-done-${slug}`).textContent).toBe('Got it');
    fireEvent.click(screen.getByTestId(`btn-train-rules-done-${slug}`));

    await waitFor(() => expect(currentPath()).toBe('/train'));
    expect(screen.queryByTestId(`train-rules-${slug}`)).toBeNull();
    // The card's Settings footer is still open, at the same place on the page.
    expect(screen.getByTestId(`btn-train-mode-rules-${slug}`)).not.toBeNull();
    expect(window.scrollTo).toHaveBeenLastCalledWith({ top: 480 });
    expect(blunderCompose).not.toHaveBeenCalled();
    expect(threatStart).not.toHaveBeenCalled();
  });

  it('the browser\'s Back closes it, and it opens again at the first step', async () => {
    renderTrainPage();
    await openFromCard('threat-check');
    fireEvent.click(screen.getByTestId('btn-train-rules-next-threat-check'));
    act(() => void routerNavigate(-1));
    await waitFor(() => expect(currentPath()).toBe('/train'));

    fireEvent.click(await screen.findByTestId('btn-train-mode-rules-threat-check'));
    await screen.findByTestId('train-rules-threat-check');
    expect(screen.getByTestId('blunder-check-window-counter').textContent).toMatch(/^1 of /);
  });

  it('Back on the first step of a deep link goes to Today, not out of the app', async () => {
    renderTrainPage(['/train/rules/threat-check']);
    fireEvent.click(await screen.findByTestId('btn-train-rules-back-threat-check'));
    await waitFor(() => expect(currentPath()).toBe('/train'));
    expect(await screen.findByTestId('btn-train-threat-check-start')).not.toBeNull();
  });

  it('closes to Today after a redirect put the rules behind another page (the sign-in)', async () => {
    renderTrainPage(['/elsewhere', '/train/rules/threat-check']);
    fireEvent.click(await screen.findByTestId('btn-train-rules-back-threat-check'));
    await waitFor(() => expect(currentPath()).toBe('/train'));
  });
});

describe('Train: Threat Check from the Today card (D-21, AC-9)', () => {
  it.each([
    ['a registered user without the beta flag', false],
    ['a guest', true],
  ])('Start runs the drill on its own route, immersive, for %s', async (_label, isGuest) => {
    profileState.isGuest = isGuest;
    renderTrainPage();

    fireEvent.click(await screen.findByTestId('btn-train-threat-check-start'));

    // Audio unlocks inside the tap; the drill takes the page over on its own route.
    expect(unlockAudio).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(currentPath()).toBe(DRILL_PATH));
    await waitFor(() => expect(threatStart).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByTestId('train-threat-check-panel')).not.toBeNull());
    expect(screen.queryByTestId('train-tabs')).toBeNull();
    // The landing stays mounted but out of sight, as on the other tabs (its pending saves).
    expect(screen.getByTestId('train-today-panel').className).toContain('hidden');
    // Nothing else was started by the tap.
    expect(blunderCompose).not.toHaveBeenCalled();
    expect(puzzleCompose).not.toHaveBeenCalled();
  });

  it('a first-time user gets Spike\'s rules before the session; their Start starts it (AC-13)', async () => {
    getProgress.mockImplementation(async () => progressWith({ threatFirstSessionDone: false }));
    renderTrainPage();

    fireEvent.click(await screen.findByTestId('btn-train-threat-check-start'));

    const rules = await screen.findByTestId('train-rules-threat-check');
    expect(within(rules).getByTestId('train-rules-text-threat-check').textContent).toBe(
      MODE_RULES.threat_check.steps[0]?.text,
    );
    expect(rules.textContent).toContain('Spike');
    expect(currentPath()).toBe(DRILL_PATH);
    expect(screen.queryByTestId('train-tabs')).toBeNull();
    expect(threatStart).not.toHaveBeenCalled();

    for (let step = 1; step < MODE_RULES.threat_check.steps.length; step += 1) {
      fireEvent.click(screen.getByTestId('btn-train-rules-next-threat-check'));
    }
    fireEvent.click(screen.getByTestId('btn-train-rules-done-threat-check'));
    await waitFor(() => expect(threatStart).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('train-rules-threat-check')).toBeNull();
  });

  it('Back from the rules returns to the Today card without a session', async () => {
    getProgress.mockImplementation(async () => progressWith({ threatFirstSessionDone: false }));
    renderTrainPage();
    fireEvent.click(await screen.findByTestId('btn-train-threat-check-start'));

    fireEvent.click(await screen.findByTestId('btn-train-rules-back-threat-check'));

    await waitFor(() => expect(currentPath()).toBe('/train'));
    expect(await screen.findByTestId('btn-train-threat-check-start')).not.toBeNull();
    expect(screen.getByTestId('train-tabs')).not.toBeNull();
    expect(threatStart).not.toHaveBeenCalled();
  });

  it('a user without a level picks it once on the way in (the shared level step)', async () => {
    getProgress.mockImplementation(async () => progressWith({ needsLevel: true }));
    renderTrainPage();

    fireEvent.click(await screen.findByTestId('btn-train-threat-check-start'));

    const step = await screen.findByTestId('blunder-check-level-step');
    expect(step.textContent).toContain('show what they threaten');
    expect(threatStart).not.toHaveBeenCalled();
  });

  it('records the Threat Check route step once a session has started, not on the tap', async () => {
    const done = { status: 'done', date: '2026-11-01', with_dot: true } as const;
    profileState.featureRoute = {
      steps: {
        import: done,
        train: done,
        bots: done,
        openings: done,
        'openings-played-as': done,
        'openings-filters': done,
        'openings-stats': done,
        endgames: done,
        'library-stats': done,
      },
      current: null,
    };
    renderTrainPage();

    const start = await screen.findByTestId('btn-train-threat-check-start');
    expect(within(start).getByTestId('train-threat-check-start-notification-dot')).not.toBeNull();
    // The puzzles Start has no dot: its own step is done.
    expect(screen.queryByTestId('train-start-notification-dot')).toBeNull();
    expect(routePosts().filter((body) => (body as { action: string }).action === 'done')).toEqual([]);

    fireEvent.click(start);
    await waitFor(() =>
      expect(routePosts()).toContainEqual({ action: 'done', step: 'threat-check' }),
    );
    expect(threatStart).toHaveBeenCalledTimes(1);
  });

  it('does not record the route step when the start finds no sequences ready', async () => {
    const done = { status: 'done', date: '2026-11-01', with_dot: true } as const;
    profileState.featureRoute = { steps: { import: done, train: done }, current: null };
    threatStart.mockImplementation(async () => {
      throw Object.assign(new Error('conflict'), {
        isAxiosError: true,
        response: { status: 409, data: { detail: 'No Threat Check windows available yet' } },
      });
    });
    renderTrainPage();

    fireEvent.click(await screen.findByTestId('btn-train-threat-check-start'));

    expect(await screen.findByTestId('threat-check-no-supply')).not.toBeNull();
    expect(routePosts()).not.toContainEqual({ action: 'done', step: 'threat-check' });
    // Back returns to the card.
    fireEvent.click(screen.getByTestId('threat-check-btn-back'));
    await waitFor(() => expect(currentPath()).toBe('/train'));
    expect(await screen.findByTestId('btn-train-threat-check-start')).not.toBeNull();
  });
});

describe('Train: the landing asks for a first session to be prepared (D-18)', () => {
  it('sends the request when Today comes on screen, for a guest too', async () => {
    profileState.isGuest = true;
    renderTrainPage();

    await screen.findByTestId('btn-train-threat-check-start');
    await waitFor(() => expect(threatPrepare).toHaveBeenCalledTimes(1));
  });

  it('sends nothing from another tab of the page', async () => {
    renderTrainPage(['/train/leaderboard']);

    await screen.findByTestId('train-leaderboard-panel');
    await act(async () => {});
    expect(threatPrepare).not.toHaveBeenCalled();
  });
});

describe('Train: a visit of the drill route never creates a session (D-27)', () => {
  it('coming back to the drill route after leaving it starts nothing (review finding)', async () => {
    // The Start flag outlived a drill left by a nav link or the browser's Back, so Back or
    // Forward onto the route started a session without a tap.
    renderTrainPage();
    fireEvent.click(await screen.findByTestId('btn-train-threat-check-start'));
    await waitFor(() => expect(threatStart).toHaveBeenCalledTimes(1));

    await act(async () => {
      await routerNavigate('/train/leaderboard');
    });
    await screen.findByTestId('train-leaderboard-panel');
    await act(async () => {
      await routerNavigate(DRILL_PATH);
    });

    // A plain visit: it reads the open session (none here) and returns to Today.
    await waitFor(() => expect(currentPath()).toBe('/train'));
    expect(threatStart).toHaveBeenCalledTimes(1);
  });

  it('a deep link without an open session lands on Today, and nothing is started', async () => {
    // A first-time user without a level: not even the gates may show.
    getProgress.mockImplementation(async () => progressWith({ threatFirstSessionDone: false, needsLevel: true }));
    renderTrainPage([DRILL_PATH]);

    await waitFor(() => expect(currentPath()).toBe('/train'));
    expect(await screen.findByTestId('btn-train-threat-check-start')).not.toBeNull();
    expect(threatOpen).toHaveBeenCalled();
    expect(threatStart).not.toHaveBeenCalled();
    expect(screen.queryByTestId('train-rules-threat-check')).toBeNull();
    expect(screen.queryByTestId('blunder-check-level-step')).toBeNull();
  });

  it('a reload with a session open stays in the drill and resumes it, without a start request', async () => {
    threatOpen.mockImplementation(async () => ({
      ...THREAT_SESSION,
      current_position: 1,
      windows: [
        { position: 0, state: 'ended', outcome: 'missed', points_scored: 0, points_possible: 3 },
        { position: 1, state: 'active', outcome: null, points_scored: 0, points_possible: null },
        { position: 2, state: 'pending', outcome: null, points_scored: 0, points_possible: null },
      ],
    }));
    renderTrainPage([DRILL_PATH]);

    await waitFor(() => expect(screen.getByTestId('train-threat-check-panel')).not.toBeNull());
    await waitFor(() => expect(threatOpen).toHaveBeenCalled());
    await act(async () => {});
    expect(currentPath()).toBe(DRILL_PATH);
    expect(threatStart).not.toHaveBeenCalled();
    expect(screen.queryByTestId('train-tabs')).toBeNull();
  });
});

describe('Train: the Threat Check score screen and the hand-off (D-15, D-27)', () => {
  /** Start a session that is already finished today: the host goes straight to its score. */
  async function openScoreScreen(): Promise<void> {
    threatStart.mockImplementation(async () => THREAT_SESSION_DONE);
    renderTrainPage();
    fireEvent.click(await screen.findByTestId('btn-train-threat-check-start'));
    await screen.findByTestId('threat-check-end');
  }

  it('shows the score under the Today tab, with no second session on offer', async () => {
    getProgress.mockImplementation(async () => progressWith({ puzzles: 'done', blunderCheck: 'done' }));
    await openScoreScreen();

    expect(threatFinish).toHaveBeenCalledTimes(1);
    expect(currentPath()).toBe(DRILL_PATH);
    // Not immersive: the tab bar is back, with Today selected.
    expect(screen.getByTestId('tab-train-today').getAttribute('data-state')).toBe('active');
    expect(screen.queryByTestId('threat-check-btn-again')).toBeNull();
    expect(screen.getByTestId('btn-threat-check-leaderboard')).not.toBeNull();
  });

  it('Done returns to the Today card and refreshes its progress', async () => {
    getProgress.mockImplementation(async () => progressWith({ puzzles: 'done', blunderCheck: 'done' }));
    await openScoreScreen();
    const readsBeforeDone = getProgress.mock.calls.length;

    fireEvent.click(screen.getByTestId('btn-train-done'));

    await waitFor(() => expect(currentPath()).toBe('/train'));
    expect(screen.queryByTestId('threat-check-end')).toBeNull();
    expect(await screen.findByTestId('train-mode-settings-threat-check')).not.toBeNull();
    await waitFor(() => expect(getProgress.mock.calls.length).toBeGreaterThan(readsBeforeDone));
  });

  it('Continue with Puzzles returns to Today and enters the solve loop', async () => {
    getProgress.mockImplementation(async () => progressWith({ puzzles: 'pending', blunderCheck: 'pending' }));
    await openScoreScreen();
    unlockAudio.mockClear();

    const button = await screen.findByTestId('btn-train-continue-puzzles');
    expect(screen.queryByTestId('btn-train-continue-blunder-check')).toBeNull();
    fireEvent.click(button);

    // Audio unlocks inside the tap: the start itself runs after the navigation.
    expect(unlockAudio).toHaveBeenCalled();
    await waitFor(() => expect(currentPath()).toBe('/train'));
    await waitFor(() => expect(puzzleCompose).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByTestId('chessboard')).not.toBeNull());
    expect(screen.queryByTestId('threat-check-end')).toBeNull();
    expect(blunderCompose).not.toHaveBeenCalled();
  });

  it('Continue with Blunder Check returns to Today and starts that drill', async () => {
    getProgress.mockImplementation(async () => progressWith({ puzzles: 'done', blunderCheck: 'pending' }));
    await openScoreScreen();

    fireEvent.click(await screen.findByTestId('btn-train-continue-blunder-check'));

    await waitFor(() => expect(currentPath()).toBe('/train'));
    await waitFor(() => expect(blunderCompose).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByTestId('train-blunder-check-panel')).not.toBeNull());
    expect(puzzleCompose).not.toHaveBeenCalled();
  });

  it('the Blunder Check score screen hands off to Threat Check once the puzzles are done', async () => {
    getProgress.mockImplementation(async () => progressWith({ puzzles: 'done', blunderCheck: 'pending' }));
    // Every window already ended: the blunder-check host goes straight to its end screen.
    blunderCompose.mockImplementationOnce(async () => ({ ...BLUNDER_SESSION, current_position: null }));
    renderTrainPage();
    fireEvent.click(await screen.findByTestId('btn-train-blunder-check-start'));
    await screen.findByTestId('blunder-check-end-screen');

    fireEvent.click(await screen.findByTestId('btn-train-continue-threat-check'));

    await waitFor(() => expect(currentPath()).toBe(DRILL_PATH));
    await waitFor(() => expect(threatStart).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('blunder-check-end-screen')).toBeNull();
    expect(screen.queryByTestId('train-blunder-check-panel')).toBeNull();
  });
});
