// @vitest-environment jsdom
/**
 * TrainStartScreen.test.tsx — coverage for all six landing states
 * (plus loading/error).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import type { ReactNode } from 'react';
import {
  PHASE_251_PROGRESS_FIELDS,
  THREAT_CHECK_MODE,
} from '@/components/train/__tests__/trainProgressFixtures';
import { TrainTodayActionsContext } from '@/components/train/trainTodayActions';
import { MemoryRouter } from 'react-router';
import { OUTAGE_POLL_INTERVAL_MS, reportGatewayError } from '@/lib/apiOutage';
import { GUEST_SIGNUP_ASK_SCORE, IMPORT_ASK_LANDING } from '@/lib/trainBotCopy';

// TrainStartScreen calls useTrainProgress() directly (for the
// tailored empty states) AND renders <TrainStreakCard />
// internally, which calls the SAME hook — mocked once here
// with a mutable module-level object so every call site reads the identical
// resolved value per test, mirroring App.test.tsx's `trainProgressData`
// pattern (TrainStreakCard.test.tsx covers the
// hook's own loading/error/populated states in isolation).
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

let trainProgressMock: {
  data: TrainProgressResponse | undefined;
  isPending: boolean;
  isError: boolean;
} = {
  data: DEFAULT_TRAIN_PROGRESS,
  isPending: false,
  isError: false,
};

vi.mock('@/hooks/useTrainProgress', () => ({
  useTrainProgress: () => trainProgressMock,
}));

// The streak card's rank line reads useTrainLeaderboard, which needs a
// QueryClientProvider this suite deliberately does not add. A pending query
// renders the line's reserved row, which is all these landing tests need.
vi.mock('@/hooks/useTrainLeaderboard', () => ({
  useTrainLeaderboard: () => ({ data: undefined, isPending: true, isError: false }),
}));

// Same for the belt on the Sparring card; without data it keeps its place empty.
vi.mock('@/hooks/useSparringBelts', () => ({ useSparringBelts: () => ({ data: undefined }) }));

// The streak hero keys its last-seen snapshot on the profile email.
vi.mock('@/hooks/useUserProfile', () => ({
  useUserProfile: () => ({ data: { email: 'user@example.com' }, isPending: false, isError: false }),
}));

// The guest landing bubble renders <SignupAskActions />,
// which calls useAuth (mocked mirroring SignupAskActions.test.tsx's shape).
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({
    logoutForPromotion: vi.fn(),
  }),
}));

// TrainStartScreen renders <TrainScheduleSettings /> internally,
// which calls useTrainSettings() — mocked here with a resolved stub
// (TrainScheduleSettings.test.tsx covers the hook's own loading/error/save
// states in isolation) so the six pre-existing landing-state assertions keep
// passing without a QueryClientProvider.
// `save` synchronously invokes its `onSuccess` callback AND updates
// `mockTrainSettingsData` in place, mirroring the real hook's "writes the
// fresh row into its own cache on success" behavior —
// this lets the "onSettingsSaved wiring" test below exercise the real
// TrainScheduleSettings -> TrainStartScreen -> caller callback chain without
// a QueryClientProvider or real network mock. Without this, the mock's
// `data` would keep reporting stale values forever after a save, and
// TrainScheduleSettings's "already matches what the server confirmed" guard
// would never trip — re-firing `save()` on every unrelated re-render.
// 2026-09-14 (rotating landing host): `intro_seen_at` is read by the header;
// null keeps Tank as the host so the pre-existing assertions stay put.
// `undefined` stands for settings that have not loaded yet.
let mockTrainSettingsData:
  | undefined
  | {
  timezone: string;
  weekday_mask: number;
  puzzles_per_session: number;
  blunder_check_per_session: number;
  blunder_check_level: 'beginner' | 'intermediate' | 'advanced' | null;
  threat_check_per_session: number;
  sparring_games_per_day: number;
  intro_seen_at: string | null;
  reveal_tour_stage: 0 | 1 | 2 | 3;
  sr_explained_at: string | null;
  has_mobile_subscription: boolean;
} = {
  timezone: 'UTC',
  weekday_mask: 127,
  puzzles_per_session: 6,
  blunder_check_per_session: 6,
  blunder_check_level: null,
  threat_check_per_session: 0,
  sparring_games_per_day: 0,
  intro_seen_at: null,
  reveal_tour_stage: 0,
  sr_explained_at: null,
  has_mobile_subscription: true,
};

// The guest landing sign-up ask waits until the guest has
// completed a session (`sr_explained_at`, stamped by its score screen).
const SESSION_COMPLETED = {
  intro_seen_at: '2026-07-01T10:00:00Z',
  reveal_tour_stage: 3 as const,
  sr_explained_at: '2026-07-01T10:20:00Z',
};

const saveMock = vi.fn(
  (
    body: {
      weekdayMask: number;
      puzzlesPerSession: number;
      blunderCheckPerSession: number;
      threatCheckPerSession: number;
      sparringGamesPerDay: number;
    },
    opts?: { onSuccess?: () => void },
  ) => {
    // Every saved size is written back, as the server echoes it: a field left out would never
    // match the draft, and the draft would save again without end.
    mockTrainSettingsData = {
      ...mockTrainSettingsData,
      weekday_mask: body.weekdayMask,
      puzzles_per_session: body.puzzlesPerSession,
      blunder_check_per_session: body.blunderCheckPerSession,
      threat_check_per_session: body.threatCheckPerSession,
      sparring_games_per_day: body.sparringGamesPerDay,
    };
    opts?.onSuccess?.();
  },
);

vi.mock('@/hooks/useTrainSettings', () => ({
  useTrainSettings: () => ({
    data: mockTrainSettingsData,
    isPending: false,
    isError: false,
    save: saveMock,
    isSaving: false,
    isSaveError: false,
    isSaveSuccess: false,
  }),
}));

// TrainScheduleSettings also calls usePushCapability(),
// which internally calls useQuery() — mocked here for the same reason as
// useTrainSettings above (a real hook call would throw "No QueryClient set"
// without a QueryClientProvider this file deliberately does not add).
// `available: false` keeps the reminder block absent, matching this file's
// six landing-state assertions exactly as they were (TrainScheduleSettings.test.tsx
// covers the reminder block itself).
//
// This is mutable because TrainReminderResurfaceBanner gates
// on the capability probe too, so a banner test asserting the CTA
// renders must ALSO say push is available. The default stays `available:
// false` so the six landing-state assertions are untouched; only the
// banner-ordering block below opts in.
let capabilityMock = {
  isResolved: true,
  available: false,
  vapidPublicKey: null as string | null,
  permission: 'default' as NotificationPermission,
};

vi.mock('@/hooks/usePushCapability', () => ({
  usePushCapability: () => capabilityMock,
}));

// TrainStartScreen mounts
// <TrainReminderResurfaceBanner /> as an ADDITIVE first element, never a
// seventh `resolveLandingState` branch — mocked here so the six pre-existing
// landing-state assertions below stay unaffected (`shouldResurface: false`
// by default renders nothing, matching today's behavior exactly).
let resurfaceMock: { shouldResurface: boolean } = { shouldResurface: false };

vi.mock('@/hooks/useReminderResurface', () => ({
  useReminderResurface: () => ({
    shouldResurface: resurfaceMock.shouldResurface,
    dismiss: vi.fn(),
    isResolved: true,
    markSubscribed: vi.fn(),
  }),
  TRAIN_RESURFACE_DISMISSED_KEY: 'train-resurface-dismissed',
}));

// The real bubble needs a QueryClientProvider (it owns a TanStack
// mutation), which this suite deliberately lacks. A stub exposing the props
// proves what the Train landing hands it; FeedbackAskBubble.test.tsx covers
// the bubble itself.
vi.mock('@/components/feedback/FeedbackAskBubble', () => ({
  FeedbackAskBubble: ({
    surface,
    activeDays,
    avatarSize,
  }: {
    surface: string;
    activeDays: number;
    avatarSize?: string;
  }) => (
    <div
      data-testid={`feedback-ask-${surface}`}
      data-active-days={String(activeDays)}
      data-avatar-size={avatarSize}
    />
  ),
}));

import { TrainStartScreen } from '@/components/train/TrainStartScreen';
import { TRAIN_SETTINGS_SAVE_DEBOUNCE_MS } from '@/hooks/useTrainSettingsDraft';
import type { TrainProgressResponse, TrainPuzzle, TrainSessionResponse } from '@/types/train';

afterEach(() => {
  cleanup();
  startPuzzles.mockReset();
  startBlunderCheck.mockReset();
  startThreatCheck.mockReset();
  trainProgressMock = { data: DEFAULT_TRAIN_PROGRESS, isPending: false, isError: false };
  saveMock.mockClear();
  mockTrainSettingsData = {
    timezone: 'UTC',
    weekday_mask: 127,
    puzzles_per_session: 6,
    blunder_check_per_session: 6,
    blunder_check_level: null,
    // Off by default, like the shared progress fixture; the Phase 282 tests switch it on.
    threat_check_per_session: 0,
    sparring_games_per_day: 0,
    intro_seen_at: null,
    reveal_tour_stage: 0,
    sr_explained_at: null,
    has_mobile_subscription: true,
  };
  resurfaceMock = { shouldResurface: false };
  // Restore the file-wide default so the banner block's opt-in cannot
  // leak into the six landing-state assertions above it.
  capabilityMock = {
    isResolved: true,
    available: false,
    vapidPublicKey: null,
    permission: 'default' as NotificationPermission,
  };
});

const STUB_PUZZLE: TrainPuzzle = {
  position: 4,
  game_id: 1,
  ply: 10,
  fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1',
  side_to_move: 'white',
  last_move_uci: null,
};

const BASE_SESSION: TrainSessionResponse = {
  session_id: 1,
  session_date: '2026-07-25',
  expires_on: '2026-07-26',
  puzzle_count: 10,
  requested_count: 10,
  solved_count: 0,
  blob_pending_count: 0,
  puzzles: [],
  solved_results: [],
  own_puzzle_count: 10,
};

// session_id null and puzzle_count 0 is the shape that reaches the
// 'empty' landing state, which the tailored bodies branch from.
const EMPTY_SESSION: TrainSessionResponse = {
  ...BASE_SESSION,
  session_id: null,
  puzzle_count: 0,
  solved_count: 0,
  blob_pending_count: 0,
};

const startPuzzles = vi.fn();
const startBlunderCheck = vi.fn();
const startThreatCheck = vi.fn();

/** Router plus the Today actions the launcher rows' Start / Resume buttons call. */
function TestWrapper({ children }: { children: ReactNode }) {
  return (
    <MemoryRouter>
      <TrainTodayActionsContext.Provider value={{ startPuzzles, startBlunderCheck, startThreatCheck, startSparring: vi.fn(), openRules: vi.fn() }}>
        {children}
      </TrainTodayActionsContext.Provider>
    </MemoryRouter>
  );
}

function renderScreen(props: Partial<Parameters<typeof TrainStartScreen>[0]> = {}) {
  const onSettingsSaved = vi.fn();
  const onRetry = vi.fn();
  render(
    <TestWrapper>
      <TrainStartScreen
        session={BASE_SESSION}
        today={null}
        isLoading={false}
        isError={false}
        isStarting={false}
        isStartError={false}
        sessionScore={0}
        onSettingsSaved={onSettingsSaved}
        onRetry={onRetry}
        isGuest={false}
        hasGames={true}
        feedbackAskDays={null}
        isVisible={true}
        showRouteDot={false}
        {...props}
      />
    </TestWrapper>,
  );
  return { onSettingsSaved, onRetry };
}

/**
 * A scheduled day with puzzles counted toward the badge: the launcher badge only shows a
 * pending row's count when the server counts it (`pending` > 0), and since Phase 251 UAT the
 * badge is the only place the count appears.
 */
function onScheduledDay(): void {
  trainProgressMock = {
    data: {
      ...DEFAULT_TRAIN_PROGRESS,
      modes: {
        ...DEFAULT_TRAIN_PROGRESS.modes,
        puzzles: { ...DEFAULT_TRAIN_PROGRESS.modes.puzzles, remaining: 6, pending: 6 },
      },
    },
    isPending: false,
    isError: false,
  };
}

describe('TrainStartScreen — refetch after a schedule save', () => {
  it('keeps the landing mounted, with Start disabled until the fresh session lands', () => {
    const props = {
      session: BASE_SESSION,
      today: '2026-07-25',
      isError: false,
      isStarting: false,
      isStartError: false,
      sessionScore: 0,
      onSettingsSaved: vi.fn(),
      onRetry: vi.fn(),
      isGuest: false,
      hasGames: true,
      feedbackAskDays: null,
      isVisible: true,
      showRouteDot: false,
    };
    const { rerender } = render(
      <TestWrapper>
        <TrainStartScreen {...props} isLoading={false} />
      </TestWrapper>,
    );
    expect(screen.getByTestId('filter-weekday-mo')).not.toBeNull();

    rerender(
      <TestWrapper>
        <TrainStartScreen {...props} isLoading={true} />
      </TestWrapper>,
    );
    expect(screen.queryByTestId('train-session-loading')).toBeNull();
    expect(screen.getByTestId('filter-weekday-mo')).not.toBeNull();
    expect(screen.getByTestId('btn-train-start').hasAttribute('disabled')).toBe(true);

    rerender(
      <TestWrapper>
        <TrainStartScreen {...props} isLoading={false} />
      </TestWrapper>,
    );
    expect(screen.getByTestId('filter-weekday-mo')).not.toBeNull();
    expect(screen.getByTestId('btn-train-start').hasAttribute('disabled')).toBe(false);
  });
});

describe('TrainStartScreen — no session yet (Phase 269)', () => {
  it('a re-read with no session keeps the landing mounted, Start disabled, never Loading', () => {
    // Regression: a settings save re-reads the session; with no session yet that re-read used to
    // blank the landing to "Loading…" and unmount the slider the player was dragging.
    renderScreen({ session: null, today: '2026-07-25', isLoading: true });

    expect(screen.queryByTestId('train-session-loading')).toBeNull();
    expect(screen.getByTestId('filter-weekday-mo')).not.toBeNull();
    expect(screen.getByTestId('btn-train-start').hasAttribute('disabled')).toBe(true);
  });

  it('the first read (no today yet) still shows Loading', () => {
    renderScreen({ session: null, today: null, isLoading: true });
    expect(screen.getByTestId('train-session-loading')).not.toBeNull();
  });

  it('no session after the read: Start is enabled and not the empty state', () => {
    renderScreen({ session: null, today: '2026-07-25', isLoading: false });
    expect(screen.getByTestId('btn-train-start').hasAttribute('disabled')).toBe(false);
    expect(screen.queryByText('No puzzles available yet')).toBeNull();
  });
});

describe('TrainStartScreen — six landing states', () => {
  it('loading: renders the muted text-only loading node, nothing else', () => {
    renderScreen({ isLoading: true, session: null });
    expect(screen.getByTestId('train-session-loading')).not.toBeNull();
    expect(screen.queryByTestId('train-start-screen')).toBeNull();
  });

  it('error: shows the shared LoadError text, never the empty-state heading', () => {
    renderScreen({ isError: true, session: null });
    expect(screen.getByText(/Failed to load your training session/)).not.toBeNull();
    expect(screen.queryByText('No puzzles available yet')).toBeNull();
    expect(screen.queryByTestId('train-session-loading')).toBeNull();
  });

  it('error: renders a Retry button that calls onRetry once', () => {
    const { onRetry } = renderScreen({ isError: true, session: null });
    const retry = screen.getByTestId('btn-train-session-retry');
    expect(retry.textContent).toBe('Retry');
    expect(onRetry).not.toHaveBeenCalled();
    fireEvent.click(retry);
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('error: loads again by itself after an API outage, only while the error shows', async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(async () => new Response(null, { status: 502 }));
    vi.stubGlobal('fetch', fetchMock);
    const { onRetry } = renderScreen({ isError: true, session: null });
    reportGatewayError();
    await act(() => vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS));
    expect(onRetry).not.toHaveBeenCalled();
    fetchMock.mockImplementation(async () => new Response(null, { status: 200 }));
    await act(() => vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS));
    expect(onRetry).toHaveBeenCalledTimes(1);

    cleanup();
    const fresh = renderScreen();
    fetchMock.mockImplementationOnce(async () => new Response(null, { status: 502 }));
    reportGatewayError();
    await act(() => vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS));
    expect(fresh.onRetry).not.toHaveBeenCalled();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('fresh state: no Retry button', () => {
    renderScreen();
    expect(screen.queryByTestId('btn-train-session-retry')).toBeNull();
  });

  it('empty: session_id null and puzzle_count 0 renders the placeholder under the Today card, puzzles Start disabled', () => {
    renderScreen({
      session: { ...BASE_SESSION, session_id: null, puzzle_count: 0, solved_count: 0, blob_pending_count: 0 },
    });
    expect(screen.getByText('No puzzles available yet')).not.toBeNull();
    expect(screen.getByText('Analyze more games to build your training pool.')).not.toBeNull();
    expect(screen.getByTestId('train-streak-card')).not.toBeNull();
    expect(screen.getByTestId('btn-train-start').hasAttribute('disabled')).toBe(true);
    // Blunder Check stays reachable from the card.
    expect(screen.getByTestId('btn-train-blunder-check-start').hasAttribute('disabled')).toBe(false);
  });

  it('empty with puzzles off: the card and settings render, never the no-puzzles copy', () => {
    trainProgressMock = {
      data: {
        ...DEFAULT_TRAIN_PROGRESS,
        pool_state: 'no_material',
        modes: {
          ...DEFAULT_TRAIN_PROGRESS.modes,
          puzzles: { ...DEFAULT_TRAIN_PROGRESS.modes.puzzles, state: 'off', size: 0 },
        },
      },
      isPending: false,
      isError: false,
    };
    renderScreen({ session: EMPTY_SESSION });

    expect(screen.getByTestId('train-streak-card')).not.toBeNull();
    expect(screen.getByTestId('train-launcher-row-puzzles').dataset.state).toBe('off');
    expect(screen.queryByText('No puzzles available yet')).toBeNull();
    expect(screen.queryByTestId('train-empty-no-material')).toBeNull();
    expect(screen.queryByTestId('train-empty-exhausted')).toBeNull();
    expect(screen.getByTestId('train-schedule-settings')).not.toBeNull();
  });

  // The puzzle count lives INSIDE the
  // button label, matching the shape 'resume' already used. The state
  // distinction that used to live in two different count sentences ("waiting"
  // vs. "ready") is now carried solely by the still-being-analyzed notice.
  it('fresh: full session shows the puzzle count on its launcher row; Start enters the loop', () => {
    onScheduledDay();
    renderScreen({
      session: { ...BASE_SESSION, puzzle_count: 10, requested_count: 10, blob_pending_count: 0 },
    });
    const btn = screen.getByTestId('btn-train-start');
    expect(btn.textContent).toBe('Start');
    expect(screen.getByTestId('train-launcher-badge-puzzles').textContent).toBe('10');
    expect(screen.queryByText(/still being analyzed/)).toBeNull();
    expect(screen.getByTestId('train-streak-card')).not.toBeNull();
    btn.click();
    expect(startPuzzles).toHaveBeenCalledTimes(1);
  });

  it('fresh: a one-puzzle session shows 1 on its badge', () => {
    onScheduledDay();
    renderScreen({
      session: { ...BASE_SESSION, puzzle_count: 1, requested_count: 1, blob_pending_count: 0 },
    });
    expect(screen.getByTestId('train-launcher-badge-puzzles').textContent).toBe('1');
  });

  it('resume: an open session with solved > 0 and solved < total shows Resume and the puzzles left', () => {
    // A real resume response always carries the remaining unsolved puzzles
    // (load_session_puzzles) — an empty array with progress means completed.
    renderScreen({
      session: { ...BASE_SESSION, puzzle_count: 12, solved_count: 4, puzzles: [STUB_PUZZLE] },
    });
    const btn = screen.getByTestId('btn-train-resume');
    expect(btn.textContent).toBe('Resume');
    expect(screen.getByTestId('train-launcher-badge-puzzles').textContent).toBe('8');
    expect(screen.queryByTestId('btn-train-start')).toBeNull();
    btn.click();
    expect(startPuzzles).toHaveBeenCalledTimes(1);
  });

  it('completed: solved === puzzle_count shows the score recap + next-session date, no Start/Resume button', () => {
    renderScreen({
      session: { ...BASE_SESSION, puzzle_count: 6, solved_count: 6, expires_on: '2026-08-01' },
      sessionScore: 9,
    });
    // The puzzles launcher row carries the done line with the session score.
    expect(screen.getByTestId('train-launcher-done-puzzles').textContent).toBe('Done today, 9 points');
    expect(screen.getByTestId('train-launcher-check-puzzles')).not.toBeNull();
    expect(screen.getByText('Next session: Aug 1, 2026')).not.toBeNull();
    expect(screen.queryByTestId('btn-train-start')).toBeNull();
    expect(screen.queryByTestId('btn-train-resume')).toBeNull();
  });

  it('completed (lazy-eviction shape): solved < puzzle_count but no puzzles left still shows the recap, never a dead Resume button', () => {
    // A session can be marked completed with an unsolved lazily-evicted
    // row, so the completed-in-window response carries solved_count <
    // puzzle_count and an empty puzzles array.
    renderScreen({
      session: { ...BASE_SESSION, puzzle_count: 6, solved_count: 5, expires_on: '2026-08-01' },
      sessionScore: 7,
    });
    expect(screen.getByTestId('train-launcher-done-puzzles').textContent).toBe('Done today, 7 points');
    expect(screen.getByText('Next session: Aug 1, 2026')).not.toBeNull();
    expect(screen.queryByTestId('btn-train-start')).toBeNull();
    expect(screen.queryByTestId('btn-train-resume')).toBeNull();
  });

  /** The top bubble's own `TrainBotBubble`: the mode cards hold bubbles too. */
  const hostBubble = (): HTMLElement =>
    within(screen.getByTestId('train-landing-host')).getByTestId('train-bot-bubble');

  it('Tank the Ox speaks the greeting in a bot bubble, and the old "Train" heading is gone', () => {
    renderScreen();
    expect(hostBubble().getAttribute('aria-label')).toBe('Tank the Ox');
    expect(screen.getByTestId('train-tagline').textContent).toBe(
      "Welcome to boot camp, recruit! You'll learn from the mistakes in your own games and train your instinct for when a position hides a tactic. Start with personalized puzzles, Hilda will show you the ropes.",
    );
    expect(screen.queryByRole('heading', { name: 'Train' })).toBeNull();
  });

  it('once the intro is seen there is no daily greeting: an account with games gets no top bubble, whatever the date', () => {
    mockTrainSettingsData = { ...mockTrainSettingsData, intro_seen_at: '2026-07-01T10:00:00Z' };
    for (const sessionDate of [BASE_SESSION.session_date, '2026-07-26']) {
      renderScreen({ session: { ...BASE_SESSION, session_date: sessionDate } });
      expect(screen.queryByTestId('train-landing-host')).toBeNull();
      expect(screen.queryByTestId('train-tagline')).toBeNull();
      // The landing itself is all there.
      expect(screen.getByTestId('train-streak-card')).not.toBeNull();
      cleanup();
    }
  });

  it('no top bubble while the settings are still loading, so the welcome never flashes for a returning user', () => {
    mockTrainSettingsData = undefined;
    renderScreen();
    expect(screen.queryByTestId('train-landing-host')).toBeNull();
  });

  it('the schedule settings block renders after the Start CTA in the fresh state', () => {
    renderScreen();
    const btn = screen.getByTestId('btn-train-start');
    const settings = screen.getByTestId('train-schedule-settings');
    expect(btn.compareDocumentPosition(settings) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('the top bubble is never phone-hidden: it renders only when it has something to say', () => {
    renderScreen();
    expect(screen.getByTestId('train-landing-host').className).not.toContain('max-sm:hidden');
  });

  it('the sign-up and import asks bring the top bubble back, spoken by Tank without the welcome', () => {
    const expectTankAskOnly = (): void => {
      expect(hostBubble().getAttribute('aria-label')).toBe('Tank the Ox');
      expect(screen.queryByTestId('train-tagline')).toBeNull();
    };
    mockTrainSettingsData = { ...mockTrainSettingsData, ...SESSION_COMPLETED };
    renderScreen({ isGuest: true });
    expect(screen.getByTestId('btn-signup-free-train-landing')).not.toBeNull();
    expectTankAskOnly();
    cleanup();

    renderScreen({ isGuest: false, hasGames: false });
    expect(screen.getByTestId('btn-import-games-train-landing')).not.toBeNull();
    expectTankAskOnly();
    cleanup();

    // A guest who has not completed a session has no ask, so there is no bubble.
    mockTrainSettingsData = { ...mockTrainSettingsData, sr_explained_at: null };
    renderScreen({ isGuest: true });
    expect(screen.queryByTestId('train-landing-host')).toBeNull();
  });

  it('a persisted schedule-settings edit calls onSettingsSaved, so the stale mount-time session gets re-fetched', async () => {
    const { onSettingsSaved } = renderScreen();
    expect(onSettingsSaved).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId('filter-weekday-fr'));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, TRAIN_SETTINGS_SAVE_DEBOUNCE_MS + 100));
    });

    expect(saveMock).toHaveBeenCalledTimes(1);
    expect(onSettingsSaved).toHaveBeenCalledTimes(1);
  });
});

describe('TrainStartScreen — a session with no own puzzles, guest sign-up ask in the host bubble', () => {
  it('own_puzzle_count 0: renders like any fresh session, with the plain Start CTA', () => {
    onScheduledDay();
    renderScreen({
      session: { ...BASE_SESSION, puzzle_count: 8, requested_count: 8, own_puzzle_count: 0 },
    });
    expect(screen.queryByText(/analyzing your games/)).toBeNull();
    expect(screen.getByTestId('btn-train-start').textContent).toBe('Start');
    expect(screen.getByTestId('train-launcher-badge-puzzles').textContent).toBe('8');
  });

  it('guest: the host bubble carries the score-screen sign-up sentence and both action buttons', () => {
    mockTrainSettingsData = { ...mockTrainSettingsData, ...SESSION_COMPLETED };
    renderScreen({ isGuest: true, session: { ...BASE_SESSION, own_puzzle_count: 0 } });
    expect(screen.getByTestId('train-landing-signup-ask').textContent).toBe(GUEST_SIGNUP_ASK_SCORE);
    expect(screen.getByTestId('btn-signup-why-train-landing')).not.toBeNull();
    const signUp = screen.getByTestId('btn-signup-free-train-landing');
    expect(signUp.getAttribute('data-umami-event')).toBe('signup-cta');
    expect(signUp.getAttribute('data-umami-event-source')).toBe('train-landing');
  });

  it('guest: the ask also renders on the completed landing state', () => {
    mockTrainSettingsData = { ...mockTrainSettingsData, ...SESSION_COMPLETED };
    renderScreen({
      isGuest: true,
      session: { ...BASE_SESSION, puzzle_count: 6, solved_count: 6 },
      sessionScore: 6,
    });
    expect(screen.getByTestId('train-landing-signup-ask')).not.toBeNull();
    expect(screen.getByTestId('btn-signup-free-train-landing')).not.toBeNull();
  });

  // A reload around the end of the session skips the score
  // screen and its sr_explained stamp; today's completed landing still counts.
  it('guest: a completed session today shows the ask even without the sr_explained stamp', () => {
    mockTrainSettingsData = { ...mockTrainSettingsData, ...SESSION_COMPLETED, sr_explained_at: null };
    renderScreen({
      isGuest: true,
      session: { ...BASE_SESSION, puzzle_count: 6, solved_count: 6 },
      sessionScore: 6,
    });
    expect(screen.getByTestId('train-landing-signup-ask')).not.toBeNull();
    expect(screen.getByTestId('btn-signup-free-train-landing')).not.toBeNull();
    expect(screen.getByTestId('train-landing-host').className).not.toContain('max-sm:hidden');
  });

  it('guest who has not completed a session (first visit, or tour done mid-session): no sign-up sentence or buttons', () => {
    renderScreen({ isGuest: true, session: { ...BASE_SESSION, own_puzzle_count: 0 } });
    expect(screen.queryByTestId('train-landing-signup-ask')).toBeNull();
    expect(document.querySelectorAll('[data-testid^="btn-signup-"]')).toHaveLength(0);
    cleanup();

    mockTrainSettingsData = { ...mockTrainSettingsData, ...SESSION_COMPLETED, sr_explained_at: null };
    renderScreen({ isGuest: true, session: { ...BASE_SESSION, own_puzzle_count: 0 } });
    expect(screen.queryByTestId('train-landing-signup-ask')).toBeNull();
    expect(document.querySelectorAll('[data-testid^="btn-signup-"]')).toHaveLength(0);
  });

  it('registered account: no sign-up sentence and no btn-signup- element, with or without own puzzles', () => {
    renderScreen({ isGuest: false, session: { ...BASE_SESSION, own_puzzle_count: 0 } });
    expect(screen.queryByTestId('train-landing-signup-ask')).toBeNull();
    expect(document.querySelectorAll('[data-testid^="btn-signup-"]')).toHaveLength(0);
    cleanup();

    renderScreen({ isGuest: false, session: { ...BASE_SESSION, own_puzzle_count: 4 } });
    expect(screen.queryByTestId('train-landing-signup-ask')).toBeNull();
    expect(document.querySelectorAll('[data-testid^="btn-signup-"]')).toHaveLength(0);
  });
});

describe('TrainStartScreen — the exhausted-day sentence (D-13)', () => {
  const NO_OWN_SESSION: TrainSessionResponse = { ...BASE_SESSION, own_puzzle_count: 0 };

  function firstSessionDone(done: boolean): void {
    trainProgressMock = {
      data: {
        ...DEFAULT_TRAIN_PROGRESS,
        modes: {
          ...DEFAULT_TRAIN_PROGRESS.modes,
          puzzles: {
            ...DEFAULT_TRAIN_PROGRESS.modes.puzzles,
            first_session_done: done,
            remaining: 6,
            pending: 6,
          },
        },
      },
      isPending: false,
      isError: false,
    };
  }

  it('an established user with a fresh no-own session reads the sentence, with no session name', () => {
    firstSessionDone(true);
    renderScreen({ session: NO_OWN_SESSION });
    expect(screen.getByTestId('train-landing-no-own-due').textContent).toBe(
      "None of your own mistakes are due today. Today's puzzles come from similarly rated players.",
    );
    expect(screen.getByTestId('btn-train-start').textContent).toBe('Start');
    expect(screen.getByTestId('train-launcher-badge-puzzles').textContent).toBe(String(NO_OWN_SESSION.puzzle_count));
  });

  it('the sentence also shows in the resume state', () => {
    firstSessionDone(true);
    renderScreen({
      session: { ...NO_OWN_SESSION, puzzle_count: 12, solved_count: 4, puzzles: [STUB_PUZZLE] },
    });
    expect(screen.getByTestId('train-landing-no-own-due')).not.toBeNull();
    expect(screen.getByTestId('btn-train-resume')).not.toBeNull();
  });

  it('shows the sentence on a phone: the host bubble is not phone-hidden', () => {
    firstSessionDone(true);
    renderScreen({ session: NO_OWN_SESSION });
    expect(screen.getByTestId('train-landing-host').className).not.toContain('max-sm:hidden');
  });

  it('is absent when the session holds own puzzles', () => {
    firstSessionDone(true);
    renderScreen({ session: { ...BASE_SESSION, own_puzzle_count: 3 } });
    expect(screen.queryByTestId('train-landing-no-own-due')).toBeNull();
  });

  it('is absent before the user has completed a puzzles session', () => {
    firstSessionDone(false);
    renderScreen({ session: NO_OWN_SESSION });
    expect(screen.queryByTestId('train-landing-no-own-due')).toBeNull();
  });

  it('is absent while the progress query has not loaded', () => {
    trainProgressMock = { data: undefined, isPending: true, isError: false };
    renderScreen({ session: NO_OWN_SESSION });
    expect(screen.queryByTestId('train-landing-no-own-due')).toBeNull();
  });

  it('is absent for an account with no imported games', () => {
    firstSessionDone(true);
    renderScreen({ hasGames: false, session: NO_OWN_SESSION });
    expect(screen.queryByTestId('train-landing-no-own-due')).toBeNull();
  });

  it('is absent in the completed state', () => {
    firstSessionDone(true);
    renderScreen({
      session: { ...NO_OWN_SESSION, puzzle_count: 6, solved_count: 6 },
      sessionScore: 6,
    });
    expect(screen.queryByTestId('train-landing-no-own-due')).toBeNull();
  });
});

describe('TrainStartScreen — no reminder-install ask in the top bubble', () => {
  // The schedule card carries the install QR and the reminder switch, so the bubble no longer
  // repeats it (owner, 2026-12-06). It used to keep the bubble up for most desktop users.
  it('onboarded account without a phone subscription: no reminder sentence and no top bubble', () => {
    mockTrainSettingsData = {
      ...mockTrainSettingsData,
      intro_seen_at: '2026-07-01T10:00:00Z',
      reveal_tour_stage: 3,
      has_mobile_subscription: false,
    };
    renderScreen({ isGuest: false, session: { ...BASE_SESSION, own_puzzle_count: 4 } });
    expect(screen.queryByTestId('train-landing-reminder-ask')).toBeNull();
    expect(screen.queryByTestId('train-landing-host')).toBeNull();
  });

  it('guest without a phone subscription: the sign-up ask shows, no reminder sentence', () => {
    mockTrainSettingsData = { ...mockTrainSettingsData, ...SESSION_COMPLETED, has_mobile_subscription: false };
    renderScreen({ isGuest: true, session: { ...BASE_SESSION, own_puzzle_count: 0 } });
    expect(screen.getByTestId('train-landing-signup-ask')).not.toBeNull();
    expect(screen.queryByTestId('train-landing-reminder-ask')).toBeNull();
  });
});

describe('TrainStartScreen — import ask for a registered zero-game account', () => {
  it('registered, no games: import sentence + Import games button, and no reminder ask', () => {
    mockTrainSettingsData = { ...mockTrainSettingsData, has_mobile_subscription: false };
    renderScreen({ isGuest: false, hasGames: false, session: { ...BASE_SESSION, own_puzzle_count: 0 } });
    expect(screen.getByTestId('train-landing-import-ask').textContent).toBe(IMPORT_ASK_LANDING);
    expect(screen.getByTestId('btn-import-games-train-landing').getAttribute('href')).toBe(
      '/library/import',
    );
    expect(screen.queryByTestId('train-landing-reminder-ask')).toBeNull();
  });

  it('registered, no games, completed session: the import ask stays on the landing', () => {
    renderScreen({
      isGuest: false,
      hasGames: false,
      session: { ...BASE_SESSION, own_puzzle_count: 0, solved_count: BASE_SESSION.puzzle_count },
    });
    expect(screen.getByTestId('btn-import-games-train-landing')).not.toBeNull();
  });

  it('registered with games: no import ask', () => {
    renderScreen({ isGuest: false, hasGames: true });
    expect(screen.queryByTestId('train-landing-import-ask')).toBeNull();
    expect(screen.queryByTestId('btn-import-games-train-landing')).toBeNull();
  });

  it('guest without games: the sign-up ask wins, no import button', () => {
    mockTrainSettingsData = { ...mockTrainSettingsData, ...SESSION_COMPLETED };
    renderScreen({ isGuest: true, hasGames: false, session: { ...BASE_SESSION, own_puzzle_count: 0 } });
    expect(screen.getByTestId('train-landing-signup-ask')).not.toBeNull();
    expect(screen.queryByTestId('btn-import-games-train-landing')).toBeNull();
  });
});

describe('TrainStartScreen — tailored cold/exhausted empty states', () => {
  it('no_material: renders the cold-start heading/subtitle and an Import games link to /library/import, with no progress row', () => {
    trainProgressMock = {
      data: { ...DEFAULT_TRAIN_PROGRESS, pool_state: 'no_material' },
      isPending: false,
      isError: false,
    };
    renderScreen({ session: EMPTY_SESSION });
    expect(screen.getByTestId('train-empty-no-material')).not.toBeNull();
    expect(screen.getByText('Import & analyze your games to start training')).not.toBeNull();
    expect(screen.getByText("Train drills your own blunders once they're analyzed.")).not.toBeNull();
    const link = screen.getByTestId('btn-train-import-games');
    expect(link.getAttribute('href')).toBe('/library/import');
    // The Today card still renders (Blunder Check is reachable), with the puzzles Start disabled.
    expect(screen.getByTestId('train-streak-card')).not.toBeNull();
    expect(screen.getByTestId('btn-train-start').hasAttribute('disabled')).toBe(true);
  });

  it('exhausted: renders "All caught up!", the mastered count, a Next review line, and the progress row', () => {
    trainProgressMock = {
      data: { ...DEFAULT_TRAIN_PROGRESS, pool_state: 'exhausted', mastered_count: 7, next_due_date: '2026-08-03' },
      isPending: false,
      isError: false,
    };
    renderScreen({ session: EMPTY_SESSION });
    const emptyBlock = screen.getByTestId('train-empty-exhausted');
    expect(emptyBlock).not.toBeNull();
    expect(within(emptyBlock).getByText('All caught up!')).not.toBeNull();
    expect(within(emptyBlock).getByText(/7 mastered/)).not.toBeNull();
    expect(within(emptyBlock).getByText(/Next review:/)).not.toBeNull();
    expect(screen.getByTestId('train-streak-card')).not.toBeNull();
  });

  it('exhausted with no next-due date: renders the "Nothing due right now" copy and no "Next review:" text', () => {
    trainProgressMock = {
      data: { ...DEFAULT_TRAIN_PROGRESS, pool_state: 'exhausted', mastered_count: 3, next_due_date: null },
      isPending: false,
      isError: false,
    };
    renderScreen({ session: EMPTY_SESSION });
    const emptyBlock = screen.getByTestId('train-empty-exhausted');
    expect(within(emptyBlock).getByText(/Nothing due right now — nice work\./)).not.toBeNull();
    expect(within(emptyBlock).queryByText(/Next review:/)).toBeNull();
  });

  it('pending progress query: falls back to the generic Phase-190 empty copy, neither tailored testid appears', () => {
    trainProgressMock = { data: undefined, isPending: true, isError: false };
    renderScreen({ session: EMPTY_SESSION });
    expect(screen.getByText('No puzzles available yet')).not.toBeNull();
    expect(screen.queryByTestId('train-empty-no-material')).toBeNull();
    expect(screen.queryByTestId('train-empty-exhausted')).toBeNull();
  });

  it('errored progress query: falls back to the generic Phase-190 empty copy, neither tailored testid appears', () => {
    trainProgressMock = { data: undefined, isPending: false, isError: true };
    renderScreen({ session: EMPTY_SESSION });
    expect(screen.getByText('No puzzles available yet')).not.toBeNull();
    expect(screen.queryByTestId('train-empty-no-material')).toBeNull();
    expect(screen.queryByTestId('train-empty-exhausted')).toBeNull();
  });

  it('pool_state available: falls back to the generic Phase-190 empty copy', () => {
    trainProgressMock = {
      data: { ...DEFAULT_TRAIN_PROGRESS, pool_state: 'available' },
      isPending: false,
      isError: false,
    };
    renderScreen({ session: EMPTY_SESSION });
    expect(screen.getByText('No puzzles available yet')).not.toBeNull();
    expect(screen.queryByTestId('train-empty-no-material')).toBeNull();
    expect(screen.queryByTestId('train-empty-exhausted')).toBeNull();
  });

  it('a non-empty (fresh) session renders no empty state at all, even with a resolved no_material pool_state', () => {
    trainProgressMock = {
      data: { ...DEFAULT_TRAIN_PROGRESS, pool_state: 'no_material' },
      isPending: false,
      isError: false,
    };
    renderScreen();
    expect(screen.queryByTestId('train-empty-no-material')).toBeNull();
    expect(screen.queryByTestId('train-empty-exhausted')).toBeNull();
    expect(screen.queryByText('No puzzles available yet')).toBeNull();
  });
});

describe('TrainStartScreen — re-surface banner (additive, not a seventh state)', () => {
  // The banner also gates on the push-capability probe, so every
  // "banner renders" assertion here needs push to actually be available.
  // Without this the block would be asserting that a push CTA appears while
  // claiming push is unavailable.
  beforeEach(() => {
    capabilityMock = {
      isResolved: true,
      available: true,
      vapidPublicKey: 'test-vapid-key',
      permission: 'default' as NotificationPermission,
    };
  });

  it('shouldResurface false (default): the banner never mounts, in any landing state', () => {
    renderScreen();
    expect(screen.queryByTestId('resurface-banner')).toBeNull();
  });

  it('shouldResurface true but the capability probe unresolved: still nothing', () => {
    resurfaceMock = { shouldResurface: true };
    capabilityMock = {
      isResolved: false,
      available: false,
      vapidPublicKey: null,
      permission: 'default' as NotificationPermission,
    };
    renderScreen();
    expect(screen.queryByTestId('resurface-banner')).toBeNull();
  });

  it('shouldResurface true: the banner renders before the streak card in DOM order within the landing container', () => {
    resurfaceMock = { shouldResurface: true };
    renderScreen();

    const banner = screen.getByTestId('resurface-banner');
    const streakCard = screen.getByTestId('train-streak-card');
    expect(banner.compareDocumentPosition(streakCard) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('shouldResurface true: the banner also renders ahead of the Start CTA (first element in the landing content)', () => {
    resurfaceMock = { shouldResurface: true };
    renderScreen();

    const banner = screen.getByTestId('resurface-banner');
    const startButton = screen.getByTestId('btn-train-start');
    expect(banner.compareDocumentPosition(startButton) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('shouldResurface true in the completed state: the banner still renders ahead of the streak card', () => {
    resurfaceMock = { shouldResurface: true };
    renderScreen({
      session: { ...BASE_SESSION, puzzle_count: 6, solved_count: 6, expires_on: '2026-08-01' },
      sessionScore: 6,
    });

    const banner = screen.getByTestId('resurface-banner');
    const streakCard = screen.getByTestId('train-streak-card');
    expect(banner.compareDocumentPosition(streakCard) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe('TrainStartScreen: no leaderboard card on the landing', () => {
  it('the fresh, completed and exhausted landings render no leaderboard card; exhausted keeps the streak card first', () => {
    renderScreen();
    expect(screen.queryByTestId('train-leaderboard-card')).toBeNull();
    cleanup();
    renderScreen({
      session: { ...BASE_SESSION, puzzle_count: 6, solved_count: 6 },
      sessionScore: 6,
    });
    expect(screen.queryByTestId('train-leaderboard-card')).toBeNull();
    cleanup();
    trainProgressMock = {
      data: { ...DEFAULT_TRAIN_PROGRESS, pool_state: 'exhausted', mastered_count: 4 },
      isPending: false,
      isError: false,
    };
    renderScreen({ session: EMPTY_SESSION });
    expect(screen.queryByTestId('train-leaderboard-card')).toBeNull();
    const streak = screen.getByTestId('train-streak-card');
    const body = screen.getByTestId('train-empty-exhausted');
    expect(streak.compareDocumentPosition(body) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe('TrainStartScreen: Points today and the retired stats card', () => {
  it('only the completed landing shows the puzzles done line (Points today lives on the row now)', () => {
    renderScreen();
    expect(screen.queryByTestId('train-launcher-done-puzzles')).toBeNull();
    cleanup();
    renderScreen({ session: { ...BASE_SESSION, puzzle_count: 12, solved_count: 4, puzzles: [STUB_PUZZLE] } });
    expect(screen.queryByTestId('train-launcher-done-puzzles')).toBeNull();
    cleanup();
    renderScreen({ session: { ...BASE_SESSION, puzzle_count: 8, requested_count: 8, own_puzzle_count: 0 } });
    expect(screen.queryByTestId('train-launcher-done-puzzles')).toBeNull();
    cleanup();
    trainProgressMock = {
      data: { ...DEFAULT_TRAIN_PROGRESS, pool_state: 'exhausted', mastered_count: 4 },
      isPending: false,
      isError: false,
    };
    renderScreen({ session: EMPTY_SESSION });
    expect(screen.queryByTestId('train-launcher-done-puzzles')).toBeNull();
    cleanup();
    renderScreen({ session: { ...BASE_SESSION, puzzle_count: 6, solved_count: 6 }, sessionScore: 6 });
    expect(screen.getByTestId('train-launcher-done-puzzles').textContent).toBe('Done today, 6 points');
    expect(screen.queryByTestId('train-points-today')).toBeNull();
  });

  it('no landing renders the old stats card', () => {
    renderScreen();
    expect(screen.queryByTestId('train-stats-card')).toBeNull();
    cleanup();
    renderScreen({ session: { ...BASE_SESSION, puzzle_count: 6, solved_count: 6 }, sessionScore: 6 });
    expect(screen.queryByTestId('train-stats-card')).toBeNull();
  });
});

describe('TrainStartScreen: milestone feedback ask', () => {
  const INTRO_DONE = '2026-07-01T10:00:00Z';
  const ASK_DAYS = 7;

  beforeEach(() => {
    mockTrainSettingsData = { ...mockTrainSettingsData, intro_seen_at: INTRO_DONE };
  });

  it('intro done + active ask renders Hilda (large) as the top bubble', () => {
    renderScreen({ feedbackAskDays: ASK_DAYS });
    const stub = screen.getByTestId('feedback-ask-train-landing');
    expect(stub.getAttribute('data-active-days')).toBe(String(ASK_DAYS));
    expect(stub.getAttribute('data-avatar-size')).toBe('large');
    expect(screen.queryByTestId('train-tagline')).toBeNull();
    expect(screen.getByTestId('train-landing-host')).not.toBeNull();
  });

  it('the ask outranks the import ask', () => {
    renderScreen({ feedbackAskDays: ASK_DAYS, hasGames: false });
    expect(screen.getByTestId('feedback-ask-train-landing')).not.toBeNull();
    expect(screen.queryByTestId('train-landing-import-ask')).toBeNull();
  });

  it('while the intro is not completed Tank still hosts and no ask renders', () => {
    mockTrainSettingsData = { ...mockTrainSettingsData, intro_seen_at: null };
    renderScreen({ feedbackAskDays: ASK_DAYS });
    expect(screen.queryByTestId('feedback-ask-train-landing')).toBeNull();
    expect(screen.getByTestId('train-tagline')).not.toBeNull();
  });

  it('inactive ask (null): nothing to say, so no top bubble', () => {
    renderScreen({ feedbackAskDays: null });
    expect(screen.queryByTestId('feedback-ask-train-landing')).toBeNull();
    expect(screen.queryByTestId('train-landing-host')).toBeNull();
  });

  it('the completed landing also renders the ask', () => {
    renderScreen({
      session: { ...BASE_SESSION, solved_count: BASE_SESSION.puzzle_count },
      feedbackAskDays: ASK_DAYS,
    });
    expect(screen.getByTestId('feedback-ask-train-landing')).not.toBeNull();
  });
});

describe('TrainStartScreen: isVisible gates the one-shot landing children', () => {
  const ASK_DAYS = 7;

  beforeEach(() => {
    mockTrainSettingsData = { ...mockTrainSettingsData, intro_seen_at: '2026-07-01T10:00:00Z' };
  });

  const COMPLETED_SESSION = { ...BASE_SESSION, puzzle_count: 6, solved_count: 6 };

  function expectNoOneShotChildren(): void {
    expect(screen.queryByTestId('train-landing-host')).toBeNull();
    expect(screen.queryByTestId('feedback-ask-train-landing')).toBeNull();
    expect(screen.queryByTestId('train-streak-card')).toBeNull();
  }

  it('fresh: a hidden landing renders neither the host, the ask nor the streak card', () => {
    renderScreen({ isVisible: false, feedbackAskDays: ASK_DAYS });
    expectNoOneShotChildren();
    expect(screen.getByTestId('train-schedule-settings')).not.toBeNull();
  });

  it('completed: a hidden landing renders neither the host, the ask nor the streak card', () => {
    renderScreen({ isVisible: false, feedbackAskDays: ASK_DAYS, session: COMPLETED_SESSION, sessionScore: 6 });
    expectNoOneShotChildren();
    expect(screen.getByTestId('train-schedule-settings')).not.toBeNull();
  });

  it('exhausted: a hidden landing renders no streak card but keeps the caught-up body', () => {
    trainProgressMock = {
      data: { ...DEFAULT_TRAIN_PROGRESS, pool_state: 'exhausted', mastered_count: 4 },
      isPending: false,
      isError: false,
    };
    renderScreen({ isVisible: false, session: EMPTY_SESSION });
    expectNoOneShotChildren();
    expect(screen.getByTestId('train-empty-exhausted')).not.toBeNull();
  });

  it('flipping isVisible keeps the schedule card on the same DOM node, so a pending save survives', () => {
    const props = {
      session: BASE_SESSION,
      today: '2026-07-25',
      isLoading: false,
      isError: false,
      isStarting: false,
      isStartError: false,
      sessionScore: 0,
      onEnterLoop: vi.fn(),
      onSettingsSaved: vi.fn(),
      isGuest: false,
      hasGames: true,
      feedbackAskDays: ASK_DAYS,
      showRouteDot: false,
    };
    const { rerender } = render(
      <TestWrapper>
        <TrainStartScreen {...props} isVisible={false} />
      </TestWrapper>,
    );
    const hiddenNode = screen.getByTestId('train-schedule-settings');
    expectNoOneShotChildren();

    rerender(
      <TestWrapper>
        <TrainStartScreen {...props} isVisible={true} />
      </TestWrapper>,
    );
    expect(screen.getByTestId('train-schedule-settings')).toBe(hiddenNode);
    expect(screen.getByTestId('train-landing-host')).not.toBeNull();
    expect(screen.getByTestId('train-streak-card')).not.toBeNull();
  });
});

describe('TrainStartScreen — route dot (D-21 / D-03)', () => {
  it('fresh: showRouteDot puts the dot inside the start button', () => {
    renderScreen({ showRouteDot: true });
    const btn = screen.getByTestId('btn-train-start');
    expect(within(btn).queryByTestId('train-start-notification-dot')).not.toBeNull();
  });

  it('no own puzzles: showRouteDot puts the dot inside the start button', () => {
    renderScreen({ showRouteDot: true, session: { ...BASE_SESSION, own_puzzle_count: 0 } });
    const btn = screen.getByTestId('btn-train-start');
    expect(within(btn).queryByTestId('train-start-notification-dot')).not.toBeNull();
  });

  it('resume: showRouteDot puts the dot inside the resume button', () => {
    renderScreen({
      showRouteDot: true,
      session: { ...BASE_SESSION, puzzle_count: 12, solved_count: 4, puzzles: [STUB_PUZZLE] },
    });
    const btn = screen.getByTestId('btn-train-resume');
    expect(within(btn).queryByTestId('train-start-notification-dot')).not.toBeNull();
  });

  it('showRouteDot false renders no dot', () => {
    renderScreen({ showRouteDot: false });
    expect(screen.queryByTestId('train-start-notification-dot')).toBeNull();
  });
});

describe('TrainStartScreen: mode settings rows, Turn on and the two-column layout (plan 251-09)', () => {
  let track: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    track = vi.fn();
    window.umami = { track, identify: vi.fn() };
    window.history.pushState({}, '', '/train');
  });

  afterEach(() => {
    delete window.umami;
    window.history.pushState({}, '', '/');
  });

  function setModeOff(mode: 'puzzles' | 'blunder_check'): void {
    const modes = DEFAULT_TRAIN_PROGRESS.modes;
    trainProgressMock = {
      data: {
        ...DEFAULT_TRAIN_PROGRESS,
        modes: { ...modes, [mode]: { ...modes[mode], state: 'off', size: 0, remaining: 0, pending: 0 } },
      },
      isPending: false,
      isError: false,
    };
    mockTrainSettingsData = {
      ...mockTrainSettingsData,
      ...(mode === 'puzzles' ? { puzzles_per_session: 0 } : { blunder_check_per_session: 0 }),
    };
  }

  async function waitPastDebounce(): Promise<void> {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, TRAIN_SETTINGS_SAVE_DEBOUNCE_MS + 100));
    });
  }

  it('renders both collapsed mode cards between the streak card and the schedule card', () => {
    renderScreen();
    const card = screen.getByTestId('train-streak-card');
    const puzzlesRow = screen.getByTestId('train-mode-settings-puzzles');
    const blunderRow = screen.getByTestId('train-mode-settings-blunder-check');
    const schedule = screen.getByTestId('train-schedule-settings');
    expect(card.compareDocumentPosition(puzzlesRow) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(puzzlesRow.compareDocumentPosition(blunderRow) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(blunderRow.compareDocumentPosition(schedule) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // Collapsed by default: the size is on the card, the rules are not.
    expect(screen.getByTestId('filter-puzzles-per-session')).not.toBeNull();
    expect(screen.queryByTestId('train-mode-how-puzzles')).toBeNull();
    expect(screen.queryByTestId('train-mode-how-blunder-check')).toBeNull();
  });

  it('Turn on in an off puzzles row sets the size to 6 through the draft (one PUT) and sends the action event', async () => {
    setModeOff('puzzles');
    renderScreen();

    fireEvent.click(screen.getByTestId('btn-train-launcher-turn-on-puzzles'));
    expect(track.mock.calls).toEqual([['action', { page: 'train', target: 'train-mode-turn-on-puzzles' }]]);
    await waitPastDebounce();

    expect(saveMock).toHaveBeenCalledTimes(1);
    const body = saveMock.mock.calls[0]?.[0];
    expect(body?.puzzlesPerSession).toBe(6);
    expect(body?.blunderCheckPerSession).toBe(6);
  });

  it('Turn on in an off blunder-check row sets that mode to 6 and leaves puzzles unchanged', async () => {
    setModeOff('blunder_check');
    renderScreen();

    fireEvent.click(screen.getByTestId('btn-train-launcher-turn-on-blunder-check'));
    expect(track.mock.calls).toEqual([
      ['action', { page: 'train', target: 'train-mode-turn-on-blunder-check' }],
    ]);
    await waitPastDebounce();

    expect(saveMock).toHaveBeenCalledTimes(1);
    const body = saveMock.mock.calls[0]?.[0];
    expect(body?.blunderCheckPerSession).toBe(6);
    expect(body?.puzzlesPerSession).toBe(6);
  });

  it('Turn on and a days edit in one burst ride the same PUT', async () => {
    setModeOff('puzzles');
    renderScreen();

    fireEvent.click(screen.getByTestId('btn-train-launcher-turn-on-puzzles'));
    fireEvent.click(screen.getByTestId('filter-weekday-fr'));
    await waitPastDebounce();

    expect(saveMock).toHaveBeenCalledTimes(1);
    const body = saveMock.mock.calls[0]?.[0];
    expect(body?.puzzlesPerSession).toBe(6);
    expect(body?.weekdayMask).toBe(127 ^ (1 << 4));
  });

  it('lays the landing out as a grid: streak, modes, schedule on phones; from lg rows of two (282 D-27, 288)', () => {
    renderScreen();
    const grid = screen.getByTestId('train-landing-grid');
    expect(grid.className).toContain('grid-cols-1');
    expect(grid.className).toContain('lg:grid-cols-2');
    // The first row stretches, so the streak card and the schedule card end level.
    expect(grid.className).not.toContain('items-start');
    const streakCell = screen.getByTestId('train-streak-card').parentElement;
    const scheduleCell = screen.getByTestId('train-schedule-settings').parentElement;
    if (streakCell === null || scheduleCell === null) throw new Error('no grid cell');
    // Row 1 is placed by hand: streak left, schedule right.
    expect(streakCell.className).toContain('lg:col-start-1');
    expect(streakCell.className).toContain('lg:row-start-1');
    expect(scheduleCell.className).toContain('lg:col-start-2');
    expect(scheduleCell.className).toContain('lg:row-start-1');
    // The mode wrappers render no box (`contents`), so the four cards are grid items themselves
    // and fill the rows below two by two: Puzzles beside Blunder Check, Threat Check beside
    // Sparring.
    const modes = screen.getByTestId('train-mode-settings');
    const cards = screen.getByTestId('train-mode-cards');
    expect(modes.className).toBe('contents');
    expect(cards.className).toBe('contents');
    expect([...cards.children].map((card) => card.getAttribute('data-testid'))).toEqual([
      'train-mode-settings-puzzles',
      'train-mode-settings-blunder-check',
      'train-mode-settings-threat-check',
      'train-mode-settings-sparring',
    ]);
    // Phone order is DOM order: Start stays above the schedule.
    expect([...grid.children]).toEqual([streakCell, modes, scheduleCell]);
    // No hand-placed row for the cards: auto-placement skips the schedule cell.
    for (const item of cards.children) {
      expect(item.className).not.toContain('row-start');
      expect(item.className).not.toContain('col-span');
    }
    // The host bubble stays above the grid, full width.
    expect(grid.contains(screen.getByTestId('train-landing-host'))).toBe(false);
  });

  it('Turn on in an off Sparring row sets one game a day and sends the action event', async () => {
    renderScreen();

    fireEvent.click(screen.getByTestId('btn-train-launcher-turn-on-sparring'));
    expect(track.mock.calls).toEqual([
      ['action', { page: 'train', target: 'train-mode-turn-on-sparring' }],
    ]);
    await waitPastDebounce();
    expect(saveMock).toHaveBeenCalledTimes(1);
    expect(saveMock.mock.calls[0]?.[0]?.sparringGamesPerDay).toBe(1);
  });

  it('Turn on in an off Threat Check row sets that mode to its default 6 and sends the action event', async () => {
    // Threat Check is off in the default fixture.
    renderScreen();

    fireEvent.click(screen.getByTestId('btn-train-launcher-turn-on-threat-check'));
    expect(track.mock.calls).toEqual([
      ['action', { page: 'train', target: 'train-mode-turn-on-threat-check' }],
    ]);
    await waitPastDebounce();

    expect(saveMock).toHaveBeenCalledTimes(1);
    const body = saveMock.mock.calls[0]?.[0];
    expect(body?.threatCheckPerSession).toBe(6);
    expect(body?.puzzlesPerSession).toBe(6);
    expect(body?.blunderCheckPerSession).toBe(6);
  });

  it('passes the Threat Check route dot to that mode\'s Start only', () => {
    const modes = DEFAULT_TRAIN_PROGRESS.modes;
    trainProgressMock = {
      data: { ...DEFAULT_TRAIN_PROGRESS, modes: { ...modes, threat_check: THREAT_CHECK_MODE } },
      isPending: false,
      isError: false,
    };
    renderScreen({ showThreatCheckRouteDot: true });

    const start = screen.getByTestId('btn-train-threat-check-start');
    expect(within(start).getByTestId('train-threat-check-start-notification-dot')).not.toBeNull();
    expect(screen.queryByTestId('train-start-notification-dot')).toBeNull();
  });
});
