// @vitest-environment jsdom
/**
 * TrainModeSettings.test.tsx — the per-mode cards on the Train landing (D-08): the launcher row,
 * the pitch and the collapsed settings footer. Rendered through a harness that owns the one shared settings draft the
 * way `TrainStartScreen` does, next to the schedule card, so "one draft, one PUT" is tested
 * across the two components. Real timers (see TrainScheduleSettings.test.tsx for why).
 */
import type { ReactNode } from 'react';
import { MemoryRouter } from 'react-router';
import { TrainTodayActionsContext } from '@/components/train/trainTodayActions';
import type { TrainModeSettingsProps } from '@/components/train/TrainModeSettings';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return {
    ...actual,
    trainApi: {
      ...actual.trainApi,
      getSettings: vi.fn(),
      updateSettings: vi.fn(),
    },
    pushApi: {
      ...actual.pushApi,
      getVapidPublicKey: vi.fn(),
      subscribe: vi.fn(),
    },
  };
});

vi.mock('@/hooks/useInstallPrompt', () => ({
  useInstallPrompt: vi.fn(),
}));

// The rows read the per-mode progress (first_session_done, has_rated_games). A mutable
// module-level object lets each test pick the progress; the rest of the module (the query
// key `useTrainSettings` invalidates) stays real.
let progressMock: { data: TrainProgressResponse | undefined; isPending: boolean; isError: boolean };
vi.mock('@/hooks/useTrainProgress', async () => {
  const actual = await vi.importActual<typeof import('@/hooks/useTrainProgress')>('@/hooks/useTrainProgress');
  return { ...actual, useTrainProgress: () => progressMock };
});

import { trainApi } from '@/api/client';
import { useInstallPrompt } from '@/hooks/useInstallPrompt';
import { TrainModeSettings } from '@/components/train/TrainModeSettings';
import { TrainScheduleSettings } from '@/components/train/TrainScheduleSettings';
import { TRAIN_SETTINGS_SAVE_DEBOUNCE_MS, useTrainSettingsDraft } from '@/hooks/useTrainSettingsDraft';
import {
  BLUNDER_CHECK_MODE,
  PHASE_251_PROGRESS_FIELDS,
  PUZZLES_MODE,
  SPARRING_MODE,
  SPARRING_MODE_OFF,
  THREAT_CHECK_MODE,
  THREAT_CHECK_MODE_OFF,
} from '@/components/train/__tests__/trainProgressFixtures';
import {
  BLUNDER_CHECK_PER_SESSION_MAX,
  BLUNDER_CHECK_PER_SESSION_MIN,
  BLUNDER_CHECK_PER_SESSION_STEP,
  PUZZLES_PER_SESSION_MAX,
  PUZZLES_PER_SESSION_MIN,
  PUZZLES_PER_SESSION_STEP,
  THREAT_CHECK_PER_SESSION_MAX,
  THREAT_CHECK_PER_SESSION_MIN,
  THREAT_CHECK_PER_SESSION_STEP,
} from '@/components/train/TrainModeSettings';
import {
  TRAIN_BLUNDER_CHECK_PER_SESSION_VALUES,
  TRAIN_PUZZLES_PER_SESSION_VALUES,
  TRAIN_SPARRING_GAMES_PER_DAY_VALUES,
  TRAIN_THREAT_CHECK_PER_SESSION_VALUES,
} from '@/lib/analytics';
import { TOUR_SPOTLIGHT_CLASS, TRAIN_NEW_MODE_CARD_CLASS } from '@/lib/theme';
import type {
  TrainBlunderCheckModeProgress,
  TrainModeProgress,
  TrainProgressResponse,
  TrainSettingsResponse,
  TrainSettingsUpdate,
  TrainSparringModeProgress,
  TrainThreatCheckModeProgress,
} from '@/types/train';

const BASE_SETTINGS: TrainSettingsResponse = {
  timezone: 'UTC',
  weekday_mask: 5,
  puzzles_per_session: 12,
  reminder_enabled: false,
  reminder_hour: 18,
  reminder_intent_at: '2026-08-02T12:00:00Z',
  blunder_check_per_session: 6,
  blunder_check_level: null,
  // Threat Check is off in the base settings, so the two-mode tests keep their meaning; the
  // Phase 282 tests switch it on.
  threat_check_per_session: 0,
  sparring_games_per_day: 0,
};

function progressData(
  puzzles: Partial<TrainModeProgress> = {},
  blunderCheck: Partial<TrainBlunderCheckModeProgress> = {},
  threatCheck: TrainThreatCheckModeProgress = THREAT_CHECK_MODE_OFF,
  sparring: TrainSparringModeProgress = SPARRING_MODE_OFF,
): TrainProgressResponse {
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
      puzzles: { ...PUZZLES_MODE, ...puzzles },
      blunder_check: { ...BLUNDER_CHECK_MODE, ...blunderCheck },
      threat_check: threatCheck,
      sparring,
    },
  };
}

type LauncherProps = Omit<TrainModeSettingsProps, 'settingsDraft'>;

function Harness(props: LauncherProps) {
  const settingsDraft = useTrainSettingsDraft();
  return (
    <>
      <TrainModeSettings settingsDraft={settingsDraft} {...props} />
      <TrainScheduleSettings settingsDraft={settingsDraft} isGuest={true} />
      {/* Stands in for the launcher's Turn on, which writes the size through the same draft. */}
      <button
        type="button"
        data-testid="test-outside-turn-on-blunder-check"
        onClick={() => settingsDraft.update({ blunderCheckPerSession: TURN_ON_SIZE })}
      >
        Turn on
      </button>
    </>
  );
}

const TURN_ON_SIZE = 6;

const startPuzzles = vi.fn();
const startBlunderCheck = vi.fn();
const startThreatCheck = vi.fn();
const startSparring = vi.fn();
const openRules = vi.fn();

function renderHarness(props: LauncherProps = {}): void {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <TrainTodayActionsContext.Provider value={{ startPuzzles, startBlunderCheck, startThreatCheck, startSparring, openRules }}>
            {children}
          </TrainTodayActionsContext.Provider>
        </MemoryRouter>
      </QueryClientProvider>
    );
  }
  render(<Harness {...props} />, { wrapper: Wrapper });
}

async function advanceDebounce(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, TRAIN_SETTINGS_SAVE_DEBOUNCE_MS + 100));
  });
}

type Slug = 'puzzles' | 'blunder-check' | 'threat-check' | 'sparring';

async function openRow(slug: Slug): Promise<void> {
  await waitFor(() => {
    expect(screen.getByTestId('filter-weekday-mo').hasAttribute('disabled')).toBe(false);
  });
  fireEvent.click(screen.getByTestId(`btn-train-mode-settings-${slug}`));
}

beforeEach(() => {
  progressMock = { data: progressData(), isPending: false, isError: false };
  vi.mocked(useInstallPrompt).mockReturnValue({
    showAndroidPrompt: false,
    showIOSBanner: false,
    canInstall: false,
    isIOS: false,
    isStandalone: false,
    isMobile: false,
    triggerInstall: vi.fn(),
    dismissAndroid: vi.fn(),
    dismissIOS: vi.fn(),
  });
  vi.mocked(trainApi.getSettings).mockResolvedValue(BASE_SETTINGS);
});

afterEach(() => {
  cleanup();
  startPuzzles.mockReset();
  startBlunderCheck.mockReset();
  startThreatCheck.mockReset();
  startSparring.mockReset();
  openRules.mockReset();
  vi.mocked(trainApi.getSettings).mockReset();
  vi.mocked(trainApi.updateSettings).mockReset();
  vi.mocked(useInstallPrompt).mockReset();
});

describe('TrainModeSettings (tracer): the size slider saves through the shared draft', () => {
  it('renders both rows collapsed, with no slider until a row is opened (D-08)', async () => {
    renderHarness();
    await waitFor(() => {
      expect(screen.getByTestId('filter-weekday-mo').hasAttribute('disabled')).toBe(false);
    });
    expect(screen.getByTestId('train-mode-settings-puzzles')).not.toBeNull();
    expect(screen.getByTestId('train-mode-settings-blunder-check')).not.toBeNull();
    expect(screen.queryByTestId('filter-puzzles-per-session')).toBeNull();
    expect(screen.queryByTestId('filter-blunder-check-per-session')).toBeNull();
  });

  it('moving the blunder-check slider to 9 sends one PUT with blunder_check_per_session 9 and the unchanged puzzles size', async () => {
    vi.mocked(trainApi.updateSettings).mockResolvedValue({ ...BASE_SETTINGS, blunder_check_per_session: 9 });
    renderHarness();
    await openRow('blunder-check');

    const thumb = screen.getByRole('slider', { name: 'Blunder check sequences per session' });
    expect(thumb.getAttribute('aria-valuenow')).toBe('6');
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    expect(screen.getByTestId('train-blunder-check-per-session-value').textContent).toBe('9');
    await advanceDebounce();

    expect(trainApi.updateSettings).toHaveBeenCalledTimes(1);
    const body = vi.mocked(trainApi.updateSettings).mock.calls[0]?.[0] as TrainSettingsUpdate;
    expect(body.blunder_check_per_session).toBe(9);
    expect(body.puzzles_per_session).toBe(BASE_SETTINGS.puzzles_per_session);
    // No level was chosen, so the key is omitted and the stored value is kept.
    expect(body).not.toHaveProperty('blunder_check_level');
  });

  it('a days edit made in the same burst rides the same PUT (one draft, no lost edit)', async () => {
    vi.mocked(trainApi.updateSettings).mockResolvedValue({
      ...BASE_SETTINGS,
      weekday_mask: 21,
      blunder_check_per_session: 9,
    });
    renderHarness();
    await openRow('blunder-check');

    fireEvent.click(screen.getByTestId('filter-weekday-fr'));
    fireEvent.keyDown(screen.getByRole('slider', { name: 'Blunder check sequences per session' }), {
      key: 'ArrowRight',
    });
    await advanceDebounce();

    expect(trainApi.updateSettings).toHaveBeenCalledTimes(1);
    const body = vi.mocked(trainApi.updateSettings).mock.calls[0]?.[0] as TrainSettingsUpdate;
    expect(body.weekday_mask).toBe(5 | (1 << 4));
    expect(body.blunder_check_per_session).toBe(9);
  });

  it('mount and opening a row send no PUT', async () => {
    renderHarness();
    await openRow('blunder-check');
    await advanceDebounce();
    expect(trainApi.updateSettings).not.toHaveBeenCalled();
  });
});

function mockSettings(overrides: Partial<TrainSettingsResponse>): void {
  vi.mocked(trainApi.getSettings).mockResolvedValue({ ...BASE_SETTINGS, ...overrides });
}

const THUMB_NAME: Record<Slug, string> = {
  puzzles: 'Puzzles per session',
  'blunder-check': 'Blunder check sequences per session',
  'threat-check': 'Threat Check sequences per session',
  sparring: 'Sparring games a day',
};

function sizeThumb(slug: Slug): HTMLElement {
  return screen.getByRole('slider', { name: THUMB_NAME[slug] });
}

/**
 * Drives a real pointer drag on the Radix slider (jsdom has no layout, so the track rect and
 * pointer capture are stubbed): the track spans 0..TRACK_WIDTH_PX, so clientX maps linearly
 * onto the slider's min..max.
 */
const TRACK_WIDTH_PX = 1000;

function stubPointerLayout(slug: 'puzzles' | 'blunder-check'): HTMLElement {
  const slider = screen.getByTestId(
    slug === 'puzzles' ? 'filter-puzzles-per-session' : 'filter-blunder-check-per-session',
  );
  slider.getBoundingClientRect = () =>
    ({ left: 0, right: TRACK_WIDTH_PX, width: TRACK_WIDTH_PX, top: 0, bottom: 20, height: 20, x: 0, y: 0 }) as DOMRect;
  slider.setPointerCapture = vi.fn();
  slider.releasePointerCapture = vi.fn();
  slider.hasPointerCapture = () => true;
  return slider;
}

describe('size slider saves on release (WR-03, D-06)', () => {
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

  it('an intermediate drag position never reaches the draft or the PUT; release sends one PUT with the final value', async () => {
    vi.mocked(trainApi.updateSettings).mockResolvedValue({ ...BASE_SETTINGS, blunder_check_per_session: 18 });
    renderHarness();
    await openRow('blunder-check');
    track.mockClear(); // The card's own panel-open event.
    const slider = stubPointerLayout('blunder-check');

    // Slider range is 0..18; clientX 500 of 1000 is 9, 1000 is 18.
    fireEvent.pointerDown(slider, { pointerId: 1, clientX: 500, button: 0 });
    expect(screen.getByTestId('train-blunder-check-per-session-value').textContent).toBe('9');
    // Rest on the intermediate value well past the save debounce: nothing may be sent.
    await advanceDebounce();
    expect(trainApi.updateSettings).not.toHaveBeenCalled();
    // The collapsed summary reads the draft, which still holds the stored size.
    expect(screen.getByTestId('btn-train-mode-settings-blunder-check').textContent).toContain('6 per session');

    fireEvent.pointerMove(slider, { pointerId: 1, clientX: 1000 });
    expect(screen.getByTestId('train-blunder-check-per-session-value').textContent).toBe('18');
    expect(track.mock.calls).toEqual([]);
    fireEvent.pointerUp(slider, { pointerId: 1, clientX: 1000 });
    await advanceDebounce();

    expect(trainApi.updateSettings).toHaveBeenCalledTimes(1);
    const body = vi.mocked(trainApi.updateSettings).mock.calls[0]?.[0] as TrainSettingsUpdate;
    expect(body.blunder_check_per_session).toBe(18);
    // Unmounting flushes the debounced option-change: exactly one event, the final value.
    cleanup();
    expect(track.mock.calls).toEqual([
      ['option-change', { page: 'train', target: 'train-blunder-check-per-session', value: '18' }],
    ]);
  });

  it('after a keyboard commit to Off, an outside size change (Turn on) moves the slider back', async () => {
    vi.mocked(trainApi.updateSettings).mockResolvedValue({ ...BASE_SETTINGS, blunder_check_per_session: 0 });
    renderHarness();
    await openRow('blunder-check');

    // Radix fires onValueCommit before onValueChange on a keyboard step; the local drag
    // position must not stay stuck at the committed value.
    fireEvent.keyDown(sizeThumb('blunder-check'), { key: 'Home' });
    expect(screen.getByTestId('train-blunder-check-per-session-value').textContent).toBe('Off');

    fireEvent.click(screen.getByTestId('test-outside-turn-on-blunder-check'));
    expect(screen.getByTestId('train-blunder-check-per-session-value').textContent).toBe(String(TURN_ON_SIZE));
    expect(sizeThumb('blunder-check').getAttribute('aria-valuenow')).toBe(String(TURN_ON_SIZE));
  });

  it('keeps the never-both-off clamp: the last active slider cannot be committed to 0', async () => {
    mockSettings({ puzzles_per_session: 3, blunder_check_per_session: 0 });
    renderHarness();
    await openRow('puzzles');
    const slider = stubPointerLayout('puzzles');

    fireEvent.pointerDown(slider, { pointerId: 1, clientX: 0, button: 0 });
    fireEvent.pointerUp(slider, { pointerId: 1, clientX: 0 });
    await advanceDebounce();

    expect(sizeThumb('puzzles').getAttribute('aria-valuenow')).toBe('3');
    expect(trainApi.updateSettings).not.toHaveBeenCalled();
  });
});

describe('slider grids (drift guard)', () => {
  it('the tracked value lists match the slider grids, 0 (Off) included', () => {
    const puzzles: string[] = [];
    for (let n = PUZZLES_PER_SESSION_MIN; n <= PUZZLES_PER_SESSION_MAX; n += PUZZLES_PER_SESSION_STEP) {
      puzzles.push(String(n));
    }
    const blunderCheck: string[] = [];
    for (
      let n = BLUNDER_CHECK_PER_SESSION_MIN;
      n <= BLUNDER_CHECK_PER_SESSION_MAX;
      n += BLUNDER_CHECK_PER_SESSION_STEP
    ) {
      blunderCheck.push(String(n));
    }
    expect(PUZZLES_PER_SESSION_MIN).toBe(0);
    expect(BLUNDER_CHECK_PER_SESSION_MIN).toBe(0);
    expect(PUZZLES_PER_SESSION_MAX).toBe(30);
    expect(BLUNDER_CHECK_PER_SESSION_MAX).toBe(18);
    expect([...TRAIN_PUZZLES_PER_SESSION_VALUES]).toEqual(puzzles);
    expect([...TRAIN_BLUNDER_CHECK_PER_SESSION_VALUES]).toEqual(blunderCheck);
  });
});

describe('Off at 0 and the never-both-off clamp (D-04, D-05)', () => {
  it('dragging the puzzles slider to 0 shows Off on the value and the collapsed summary, and saves 0', async () => {
    mockSettings({ puzzles_per_session: 3 });
    vi.mocked(trainApi.updateSettings).mockResolvedValue({ ...BASE_SETTINGS, puzzles_per_session: 0 });
    renderHarness();
    await openRow('puzzles');

    expect(sizeThumb('puzzles').getAttribute('aria-valuemin')).toBe('0');
    fireEvent.keyDown(sizeThumb('puzzles'), { key: 'Home' });

    expect(screen.getByTestId('train-puzzles-per-session-value').textContent).toBe('Off');
    fireEvent.click(screen.getByTestId('btn-train-mode-settings-puzzles'));
    expect(screen.getByTestId('btn-train-mode-settings-puzzles').textContent).toContain('Off');
    await advanceDebounce();

    expect(trainApi.updateSettings).toHaveBeenCalledTimes(1);
    const body = vi.mocked(trainApi.updateSettings).mock.calls[0]?.[0] as TrainSettingsUpdate;
    expect(body.puzzles_per_session).toBe(0);
    expect(body.blunder_check_per_session).toBe(6);
  });

  it('the collapsed summary reads "N per session" when the mode is on', async () => {
    renderHarness();
    await waitFor(() => {
      expect(screen.getByTestId('btn-train-mode-settings-puzzles').textContent).toContain('12 per session');
    });
    expect(screen.getByTestId('btn-train-mode-settings-blunder-check').textContent).toContain('6 per session');
  });

  it('with blunder check off, the puzzles slider stops at 3 and shows the break hint', async () => {
    mockSettings({ blunder_check_per_session: 0 });
    renderHarness();
    await openRow('puzzles');

    expect(sizeThumb('puzzles').getAttribute('aria-valuemin')).toBe('3');
    expect(screen.getByTestId('train-mode-break-hint-puzzles').textContent).toBe(
      'To take a break, untick days in the schedule.',
    );
    // The other row is the one that is off: its own slider may go to 0 and has no hint.
    fireEvent.click(screen.getByTestId('btn-train-mode-settings-blunder-check'));
    expect(sizeThumb('blunder-check').getAttribute('aria-valuemin')).toBe('0');
    expect(screen.queryByTestId('train-mode-break-hint-blunder-check')).toBeNull();
    expect(screen.getByTestId('train-blunder-check-per-session-value').textContent).toBe('Off');
  });

  it('with puzzles off, the blunder-check slider stops at 3 and shows the break hint', async () => {
    mockSettings({ puzzles_per_session: 0 });
    renderHarness();
    await openRow('blunder-check');

    expect(sizeThumb('blunder-check').getAttribute('aria-valuemin')).toBe('3');
    expect(screen.getByTestId('train-mode-break-hint-blunder-check')).not.toBeNull();
  });

  it('Home on the last active slider never saves 0 (the UI cannot send both sizes at 0)', async () => {
    mockSettings({ puzzles_per_session: 3, blunder_check_per_session: 0 });
    renderHarness();
    await openRow('puzzles');

    fireEvent.keyDown(sizeThumb('puzzles'), { key: 'Home' });
    fireEvent.keyDown(sizeThumb('puzzles'), { key: 'ArrowLeft' });
    expect(sizeThumb('puzzles').getAttribute('aria-valuenow')).toBe('3');
    await advanceDebounce();
    expect(trainApi.updateSettings).not.toHaveBeenCalled();
  });
});

describe('How it works (Phase 251 UAT)', () => {
  it('is always shown below the slider, whatever the first-session state', async () => {
    progressMock = {
      data: progressData({ first_session_done: true }, { first_session_done: true }),
      isPending: false,
      isError: false,
    };
    renderHarness();
    await openRow('blunder-check');

    const how = screen.getByTestId('train-mode-how-blunder-check');
    expect(screen.queryByTestId('btn-train-mode-how-blunder-check')).toBeNull();
    expect(how.textContent).toContain('A false alarm ends the sequence');
    expect(how.textContent).not.toContain('never taken away');
    expect(how.textContent).not.toMatch(/\bpot\b/);
    // The motivation line sits above the rules and links GM Noël Studer's video, tracked as outbound.
    const video = screen.getByTestId('train-mode-blunder-check-video-link');
    expect(video.getAttribute('href')).toBe('https://www.youtube.com/watch?v=K9vKzNJAp3U');
    expect(video.getAttribute('data-umami-event')).toBe('outbound-blunder-check-video');
    expect(video.getAttribute('target')).toBe('_blank');
    // The slider comes first in the opened row, How it works after it.
    const slider = screen.getByTestId('filter-blunder-check-per-session');
    expect(slider.compareDocumentPosition(how) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe('level picker (D-17)', () => {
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

  it('shows only for a user without rated games, with Intermediate selected when no level is stored', async () => {
    progressMock = { data: progressData({}, { has_rated_games: false }), isPending: false, isError: false };
    renderHarness();
    await openRow('blunder-check');

    expect(screen.getByTestId('btn-train-level-blunder-check-intermediate').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('btn-train-level-blunder-check-beginner').getAttribute('aria-pressed')).toBe('false');
    expect(screen.getByTestId('btn-train-level-blunder-check-advanced').getAttribute('aria-pressed')).toBe('false');
    expect(screen.getByText('Your level (sets the difficulty in all three drills)')).not.toBeNull();
  });

  it('is absent for a user with rated games', async () => {
    progressMock = { data: progressData({}, { has_rated_games: true }), isPending: false, isError: false };
    renderHarness();
    await openRow('blunder-check');

    expect(screen.queryByTestId('btn-train-level-blunder-check-beginner')).toBeNull();
    expect(screen.queryByText('Your level (sets the difficulty in all three drills)')).toBeNull();
  });

  it('every card shows the picker over the one stored level: a pick in one moves the others', async () => {
    progressMock = { data: progressData({}, { has_rated_games: false }), isPending: false, isError: false };
    vi.mocked(trainApi.updateSettings).mockResolvedValue({ ...BASE_SETTINGS, blunder_check_level: 'advanced' });
    renderHarness();
    await openRow('puzzles');
    fireEvent.click(screen.getByTestId('btn-train-mode-settings-blunder-check'));
    fireEvent.click(screen.getByTestId('btn-train-mode-settings-threat-check'));
    track.mockClear(); // The cards' own panel-open events.

    fireEvent.click(screen.getByTestId('btn-train-level-puzzles-advanced'));

    for (const slug of ['puzzles', 'blunder-check', 'threat-check']) {
      expect(screen.getByTestId(`train-mode-level-picker-${slug}`)).not.toBeNull();
      expect(screen.getByTestId(`btn-train-level-${slug}-advanced`).getAttribute('aria-pressed')).toBe('true');
    }
    // One setting, so one event target whichever card it was picked in.
    expect(track.mock.calls).toEqual([
      ['option-change', { page: 'train', target: 'train-blunder-check-level', value: 'advanced' }],
    ]);
    await advanceDebounce();
    const body = vi.mocked(trainApi.updateSettings).mock.calls[0]?.[0] as TrainSettingsUpdate;
    expect(body.blunder_check_level).toBe('advanced');
  });

  it('is absent from every card for a user with rated games', async () => {
    progressMock = { data: progressData({}, { has_rated_games: true }), isPending: false, isError: false };
    renderHarness();
    await openRow('puzzles');
    fireEvent.click(screen.getByTestId('btn-train-mode-settings-threat-check'));

    expect(screen.queryByTestId('train-mode-level-picker-puzzles')).toBeNull();
    expect(screen.queryByTestId('train-mode-level-picker-threat-check')).toBeNull();
  });

  it('preselects the stored level', async () => {
    mockSettings({ blunder_check_level: 'advanced' });
    progressMock = { data: progressData({}, { has_rated_games: false }), isPending: false, isError: false };
    renderHarness();
    await openRow('blunder-check');

    expect(screen.getByTestId('btn-train-level-blunder-check-advanced').getAttribute('aria-pressed')).toBe('true');
  });

  it('picking Beginner sends blunder_check_level in the next save and one option-change event', async () => {
    progressMock = { data: progressData({}, { has_rated_games: false }), isPending: false, isError: false };
    vi.mocked(trainApi.updateSettings).mockResolvedValue({ ...BASE_SETTINGS, blunder_check_level: 'beginner' });
    renderHarness();
    await openRow('blunder-check');
    track.mockClear(); // The card's own panel-open event.

    fireEvent.click(screen.getByTestId('btn-train-level-blunder-check-beginner'));
    fireEvent.click(screen.getByTestId('btn-train-level-blunder-check-beginner'));
    expect(screen.getByTestId('btn-train-level-blunder-check-beginner').getAttribute('aria-pressed')).toBe('true');
    expect(track.mock.calls).toEqual([
      ['option-change', { page: 'train', target: 'train-blunder-check-level', value: 'beginner' }],
    ]);
    await advanceDebounce();

    expect(trainApi.updateSettings).toHaveBeenCalledTimes(1);
    const body = vi.mocked(trainApi.updateSettings).mock.calls[0]?.[0] as TrainSettingsUpdate;
    expect(body.blunder_check_level).toBe('beginner');
  });
});

describe('Umami tracking of the size sliders', () => {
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

  it('a puzzles slider burst sends exactly one debounced option-change with the final grid value', async () => {
    vi.mocked(trainApi.updateSettings).mockResolvedValue({ ...BASE_SETTINGS, puzzles_per_session: 18 });
    renderHarness();
    await openRow('puzzles');
    track.mockClear(); // The card's own panel-open event.

    fireEvent.keyDown(sizeThumb('puzzles'), { key: 'ArrowRight' });
    fireEvent.keyDown(sizeThumb('puzzles'), { key: 'ArrowRight' });
    expect(track.mock.calls).toEqual([]);

    // Unmounting flushes the pending event.
    cleanup();
    expect(track.mock.calls).toEqual([
      ['option-change', { page: 'train', target: 'train-puzzles-per-session', value: '18' }],
    ]);
  });

  it('a blunder-check slider burst tracks its own target, and 0 is a registered value', async () => {
    renderHarness();
    await openRow('blunder-check');
    track.mockClear(); // The card's own panel-open event.

    fireEvent.keyDown(sizeThumb('blunder-check'), { key: 'Home' });
    cleanup();
    expect(track.mock.calls).toEqual([
      ['option-change', { page: 'train', target: 'train-blunder-check-per-session', value: '0' }],
    ]);
  });

  it('mount and settings load send no events', async () => {
    renderHarness();
    await waitFor(() => {
      expect(screen.getByTestId('filter-weekday-mo').hasAttribute('disabled')).toBe(false);
    });
    await advanceDebounce();
    expect(track.mock.calls).toEqual([]);
  });
});

describe('Umami tracking of the card settings toggle', () => {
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

  it.each(['puzzles', 'blunder-check', 'threat-check'] as const)(
    'opening the %s card sends one panel-open with its own target, closing it sends none',
    async (slug) => {
      renderHarness();
      await openRow(slug);
      const opened = [['panel-open', { page: 'train', target: `train-mode-settings-${slug}` }]];
      expect(track.mock.calls).toEqual(opened);

      const toggle = screen.getByTestId(`btn-train-mode-settings-${slug}`);
      fireEvent.click(toggle);
      expect(toggle.getAttribute('aria-expanded')).toBe('false');
      expect(track.mock.calls).toEqual(opened);
    },
  );
});

describe('mode cards: launcher row and pitch (D-08, D-09)', () => {
  function setModes(
    puzzles: Partial<TrainModeProgress>,
    blunderCheck: Partial<TrainBlunderCheckModeProgress>,
  ): void {
    progressMock = { data: progressData(puzzles, blunderCheck), isPending: false, isError: false };
  }

  it('each card holds its launcher row, the pitch and the settings toggle, puzzles first', () => {
    setModes({ remaining: 6, pending: 6 }, {});
    renderHarness();

    for (const slug of ['puzzles', 'blunder-check'] as const) {
      const card = screen.getByTestId(`train-mode-settings-${slug}`);
      const row = screen.getByTestId(`train-launcher-row-${slug}`);
      const pitch = screen.getByTestId(`train-mode-pitch-${slug}`);
      const toggle = screen.getByTestId(`btn-train-mode-settings-${slug}`);
      expect(card.contains(row) && card.contains(pitch) && card.contains(toggle)).toBe(true);
      expect(row.compareDocumentPosition(pitch) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(pitch.compareDocumentPosition(toggle) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    const puzzles = screen.getByTestId('train-mode-settings-puzzles');
    const blunderCheck = screen.getByTestId('train-mode-settings-blunder-check');
    expect(puzzles.compareDocumentPosition(blunderCheck) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('without imported games the puzzles copy says the blunders come from other players', () => {
    renderHarness({ hasGames: false });

    expect(screen.getByTestId('train-mode-pitch-puzzles').textContent).toBe(
      "I turned blunders by players at your level into puzzles. Import your games and I'll turn yours into puzzles too.",
    );
    fireEvent.click(screen.getByTestId('btn-train-mode-settings-puzzles'));
    const how = screen.getByTestId('train-mode-how-puzzles').textContent ?? '';
    expect(how).toContain('blunders by players at your level');
    expect(how).not.toContain('in your imported games');
  });

  it('highlightPuzzles pulses the puzzles card only, and nothing pulses without it', () => {
    renderHarness({ highlightPuzzles: true });
    expect(screen.getByTestId('train-mode-settings-puzzles').className).toContain(TOUR_SPOTLIGHT_CLASS);
    expect(screen.getByTestId('train-mode-settings-blunder-check').className).not.toContain(TOUR_SPOTLIGHT_CLASS);
    cleanup();
    renderHarness();
    expect(screen.getByTestId('train-mode-settings-puzzles').className).not.toContain(TOUR_SPOTLIGHT_CLASS);
  });

  it('the pitch shows while the card is collapsed, spoken by the mode\'s coach', () => {
    renderHarness();

    expect(screen.queryByTestId('filter-puzzles-per-session')).toBeNull();
    expect(screen.getByTestId('train-mode-pitch-puzzles').textContent).toBe(
      'I turned the blunders from your games into puzzles. Take your time and find the move you missed.',
    );
    expect(screen.getByTestId('train-mode-pitch-blunder-check').textContent).toBe(
      'I dug up stretches of real games, yours too if you imported some. Before each move is played, you call it: good or blunder?',
    );
    // Hilda coaches the puzzles, Bruno Blunder Check. The compact bubble shows the face and
    // names the coach for screen readers only.
    const coachOf = (slug: string): HTMLElement =>
      within(screen.getByTestId(`train-mode-settings-${slug}`)).getByTestId('train-bot-bubble');
    expect(coachOf('puzzles').getAttribute('aria-label')).toBe('Hilda the Hippo');
    expect(coachOf('blunder-check').getAttribute('aria-label')).toBe('Bruno the Badger');
    for (const slug of ['puzzles', 'blunder-check']) {
      expect(within(coachOf(slug)).getByTestId('train-bot-avatar')).not.toBeNull();
      expect(within(coachOf(slug)).queryByTestId('train-bot-name')).toBeNull();
    }
  });

  it('renders no box of its own, so the cards are items of the landing grid, top-aligned (282 D-27)', () => {
    renderHarness();
    // `display: contents`: the landing grid places the notice and the four cards.
    expect(screen.getByTestId('train-mode-settings').className).toBe('contents');
    expect(screen.getByTestId('train-mode-cards').className).toBe('contents');
    // Top-aligned, so opening one card's settings grows that card only.
    for (const slug of ['puzzles', 'blunder-check', 'threat-check']) {
      expect(screen.getByTestId(`train-mode-settings-${slug}`).className).toContain('lg:self-start');
    }
  });

  it('shows the mode name in place of the launcher row while the progress has not loaded', () => {
    progressMock = { data: undefined, isPending: true, isError: false };
    renderHarness();

    expect(screen.queryByTestId('train-launcher-row-puzzles')).toBeNull();
    expect(screen.getByTestId('train-mode-settings-puzzles').textContent).toContain('Personalized Puzzles');
    expect(screen.getByTestId('train-mode-settings-blunder-check').textContent).toContain('Blunder Check');
  });

  it('Blunder Check Start calls startBlunderCheck, puzzles Start calls startPuzzles', () => {
    setModes({ remaining: 6, pending: 6 }, { state: 'pending', remaining: 6 });
    renderHarness();

    fireEvent.click(screen.getByTestId('btn-train-blunder-check-start'));
    expect(startBlunderCheck).toHaveBeenCalledTimes(1);
    expect(startPuzzles).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId('btn-train-start'));
    expect(startPuzzles).toHaveBeenCalledTimes(1);
  });

  it('Blunder Check in progress shows Resume with the remaining count', () => {
    setModes({}, { state: 'in_progress', remaining: 4 });
    renderHarness();

    expect(screen.getByTestId('btn-train-blunder-check-start').textContent).toBe('Resume');
    expect(screen.getByTestId('train-launcher-badge-blunder-check').textContent).toBe('4');
  });

  it('Blunder Check done shows the points recap and no button', () => {
    setModes({}, { state: 'done', remaining: 0, pending: 0, points_today: 17 });
    renderHarness();

    expect(screen.getByTestId('train-launcher-done-blunder-check').textContent).toBe('Done today, 17 points');
    expect(screen.queryByTestId('btn-train-blunder-check-start')).toBeNull();
  });

  it('a mode that is off shows a muted Off row (no Turn on without a handler)', () => {
    setModes({}, { state: 'off', size: 0, remaining: 0, pending: 0 });
    renderHarness();

    expect(screen.getByTestId('train-launcher-row-blunder-check').dataset.state).toBe('off');
    expect(screen.getByTestId('train-launcher-status-blunder-check').textContent).toBe('Off');
    expect(screen.queryByTestId('btn-train-launcher-turn-on-blunder-check')).toBeNull();
  });

  it('passes onTurnOn through to an off row', () => {
    const onTurnOn = vi.fn();
    setModes({ state: 'off', size: 0, remaining: 0, pending: 0 }, {});
    renderHarness({ onTurnOn });

    fireEvent.click(screen.getByTestId('btn-train-launcher-turn-on-puzzles'));
    expect(onTurnOn).toHaveBeenCalledWith('puzzles');
  });

  it('the landing session overrides the puzzles row: resume, done with its points, left count', () => {
    setModes({ remaining: 40, pending: 40 }, {});
    renderHarness({ puzzlesLanding: { state: 'in_progress', left: 8, pointsToday: 0 } });
    expect(screen.getByTestId('btn-train-resume')).not.toBeNull();
    expect(screen.getByTestId('train-launcher-badge-puzzles').textContent).toBe('8');
    cleanup();

    renderHarness({ puzzlesLanding: { state: 'done', left: 0, pointsToday: 9 } });
    expect(screen.getByTestId('train-launcher-done-puzzles').textContent).toBe('Done today, 9 points');
    expect(screen.queryByTestId('btn-train-start')).toBeNull();
  });

  it('without a landing session the puzzles count is the waiting estimate capped at the session size', () => {
    setModes({ size: 6, remaining: 40, pending: 40 }, {});
    renderHarness();

    expect(screen.getByTestId('train-launcher-badge-puzzles').textContent).toBe('6');
  });

  it('a server-off puzzles mode wins over the landing session', () => {
    setModes({ state: 'off', size: 0, remaining: 0, pending: 0 }, {});
    renderHarness({ puzzlesLanding: { state: 'pending', left: 6, pointsToday: 0 } });

    expect(screen.getByTestId('train-launcher-row-puzzles').dataset.state).toBe('off');
    expect(screen.queryByTestId('btn-train-start')).toBeNull();
  });

  it('while the puzzles Start composes, the blunder-check Start is disabled too (Phase 269)', () => {
    // Regression: a blunder-check Start during the compose mounted its drill, then the puzzle
    // loop on top of it once the compose landed.
    setModes({ remaining: 6, pending: 6 }, { state: 'pending', remaining: 6 });
    renderHarness({ puzzlesStartDisabled: true, puzzlesStarting: true });

    expect(screen.getByTestId('btn-train-blunder-check-start').hasAttribute('disabled')).toBe(true);
    expect(screen.getByTestId('train-start-spinner')).not.toBeNull();
  });

  it('puzzlesStartDisabled disables only the puzzles Start', () => {
    setModes({ remaining: 6, pending: 6 }, { state: 'pending', remaining: 6 });
    renderHarness({ puzzlesStartDisabled: true });

    expect(screen.getByTestId('btn-train-start').hasAttribute('disabled')).toBe(true);
    expect(screen.getByTestId('btn-train-blunder-check-start').hasAttribute('disabled')).toBe(false);
  });
});

describe('Threat Check, the third mode card (Phase 282 D-06, D-26, D-27)', () => {
  let track: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    track = vi.fn();
    window.umami = { track, identify: vi.fn() };
    window.history.pushState({}, '', '/train');
    progressMock = { data: progressData({}, {}, THREAT_CHECK_MODE), isPending: false, isError: false };
    mockSettings({ threat_check_per_session: 3 });
  });

  afterEach(() => {
    delete window.umami;
    window.history.pushState({}, '', '/');
  });

  it('is the third card, live, with Spike\'s pitch and its own launcher row', () => {
    renderHarness();

    const card = screen.getByTestId('train-mode-settings-threat-check');
    const blunderCheck = screen.getByTestId('train-mode-settings-blunder-check');
    expect(blunderCheck.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(card).getByTestId('train-bot-bubble').getAttribute('aria-label')).toBe('Spike the Hedgehog');
    expect(screen.getByTestId('train-mode-pitch-threat-check').textContent).toBe(
      'I collected threats that were missed in real games, yours too if you imported some. Can you spot them now?',
    );
    expect(within(card).getByTestId('train-launcher-row-threat-check')).not.toBeNull();
    expect(screen.getByTestId('train-launcher-badge-threat-check').textContent).toBe('3');
  });

  it('Start calls startThreatCheck only', () => {
    renderHarness();

    fireEvent.click(screen.getByTestId('btn-train-threat-check-start'));
    expect(startThreatCheck).toHaveBeenCalledTimes(1);
    expect(startPuzzles).not.toHaveBeenCalled();
    expect(startBlunderCheck).not.toHaveBeenCalled();
  });

  it('in progress shows Resume, done shows the points recap', () => {
    progressMock = {
      data: progressData({}, {}, { ...THREAT_CHECK_MODE, state: 'in_progress', remaining: 2 }),
      isPending: false,
      isError: false,
    };
    renderHarness();
    expect(screen.getByTestId('btn-train-threat-check-start').textContent).toBe('Resume');
    expect(screen.getByTestId('train-launcher-badge-threat-check').textContent).toBe('2');
    cleanup();

    progressMock = {
      data: progressData({}, {}, { ...THREAT_CHECK_MODE, state: 'done', remaining: 0, pending: 0, points_today: 11 }),
      isPending: false,
      isError: false,
    };
    renderHarness();
    expect(screen.getByTestId('train-launcher-done-threat-check').textContent).toBe('Done today, 11 points');
    expect(screen.queryByTestId('btn-train-threat-check-start')).toBeNull();
  });

  it('puts the feature-route dot on its Start only when asked', () => {
    renderHarness();
    expect(screen.queryByTestId('train-threat-check-start-notification-dot')).toBeNull();
    cleanup();

    renderHarness({ showThreatCheckRouteDot: true });
    expect(screen.getByTestId('train-threat-check-start-notification-dot')).not.toBeNull();
    // The puzzles dot is its own flag.
    expect(screen.queryByTestId('train-start-notification-dot')).toBeNull();
  });

  it('the slider runs 0 to 18 in steps of 3 and saves threat_check_per_session', async () => {
    vi.mocked(trainApi.updateSettings).mockResolvedValue({ ...BASE_SETTINGS, threat_check_per_session: 6 });
    renderHarness();
    await openRow('threat-check');

    const thumb = sizeThumb('threat-check');
    expect(thumb.getAttribute('aria-valuemin')).toBe('0');
    expect(thumb.getAttribute('aria-valuemax')).toBe('18');
    expect(thumb.getAttribute('aria-valuenow')).toBe('3');
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    expect(screen.getByTestId('train-threat-check-per-session-value').textContent).toBe('6');
    await advanceDebounce();

    expect(trainApi.updateSettings).toHaveBeenCalledTimes(1);
    const body = vi.mocked(trainApi.updateSettings).mock.calls[0]?.[0] as TrainSettingsUpdate;
    expect(body.threat_check_per_session).toBe(6);
    // The other sizes ride along unchanged.
    expect(body.puzzles_per_session).toBe(12);
    expect(body.blunder_check_per_session).toBe(6);
  });

  it('a slider burst tracks its own target, and the tracked values match the grid', async () => {
    renderHarness();
    await openRow('threat-check');
    track.mockClear(); // The card's own panel-open event.

    fireEvent.keyDown(sizeThumb('threat-check'), { key: 'Home' });
    cleanup();
    expect(track.mock.calls).toEqual([
      ['option-change', { page: 'train', target: 'train-threat-check-per-session', value: '0' }],
    ]);

    const grid: string[] = [];
    for (
      let n = THREAT_CHECK_PER_SESSION_MIN;
      n <= THREAT_CHECK_PER_SESSION_MAX;
      n += THREAT_CHECK_PER_SESSION_STEP
    ) {
      grid.push(String(n));
    }
    expect(THREAT_CHECK_PER_SESSION_MAX).toBe(18);
    expect([...TRAIN_THREAT_CHECK_PER_SESSION_VALUES]).toEqual(grid);
  });

  it('with three modes, a slider stops at 3 only when both other modes are off (D-05)', async () => {
    // Blunder Check off, Threat Check on: the puzzles are not the last active mode.
    mockSettings({ blunder_check_per_session: 0, threat_check_per_session: 3 });
    renderHarness();
    await openRow('puzzles');
    expect(sizeThumb('puzzles').getAttribute('aria-valuemin')).toBe('0');
    expect(screen.queryByTestId('train-mode-break-hint-puzzles')).toBeNull();
    cleanup();

    // Threat Check is the only mode left on.
    mockSettings({ puzzles_per_session: 0, blunder_check_per_session: 0, threat_check_per_session: 3 });
    renderHarness();
    await openRow('threat-check');
    expect(sizeThumb('threat-check').getAttribute('aria-valuemin')).toBe('3');
    expect(screen.getByTestId('train-mode-break-hint-threat-check')).not.toBeNull();
    fireEvent.keyDown(sizeThumb('threat-check'), { key: 'Home' });
    await advanceDebounce();
    expect(sizeThumb('threat-check').getAttribute('aria-valuenow')).toBe('3');
    expect(trainApi.updateSettings).not.toHaveBeenCalled();
  });

  it('shows the shared level picker in its own settings (one level for all three modes)', async () => {
    progressMock = {
      data: progressData({}, { has_rated_games: false }, THREAT_CHECK_MODE),
      isPending: false,
      isError: false,
    };
    renderHarness();
    await openRow('threat-check');

    const card = screen.getByTestId('train-mode-settings-threat-check');
    expect(within(card).getByTestId('train-mode-level-picker-threat-check')).not.toBeNull();
    expect(
      within(card).getByTestId('btn-train-level-threat-check-intermediate').getAttribute('aria-pressed'),
    ).toBe('true');
  });

  it('lists the scoring rules under the slider', async () => {
    renderHarness();
    await openRow('threat-check');

    const how = screen.getByTestId('train-mode-how-threat-check').textContent ?? '';
    expect(how).toContain('Many blunders happen because of missed threats');
    expect(how).toMatch(/\d+ seconds/);
    expect(how).toContain('point');
  });

  it('links the video that inspired the mode, tracked as outbound', async () => {
    renderHarness();
    await openRow('threat-check');

    const video = screen.getByTestId('train-mode-threat-check-video-link');
    expect(video.getAttribute('href')).toBe('https://www.youtube.com/watch?v=mYXvzukRaMY');
    expect(video.getAttribute('data-umami-event')).toBe('outbound-threat-check-video');
    expect(video.getAttribute('target')).toBe('_blank');
  });
});

describe('Sparring, the fourth mode card (Phase 288 AC-17)', () => {
  let track: ReturnType<typeof vi.fn>;
  const show = (mode: Partial<TrainSparringModeProgress> = {}, notices: Partial<TrainProgressResponse> = {}): void => {
    progressMock = {
      data: { ...progressData({}, {}, THREAT_CHECK_MODE, { ...SPARRING_MODE, ...mode }), ...notices },
      isPending: false,
      isError: false,
    };
  };

  beforeEach(() => {
    track = vi.fn();
    window.umami = { track, identify: vi.fn() };
    window.history.pushState({}, '', '/train');
    show();
    mockSettings({ threat_check_per_session: 3, sparring_games_per_day: 1 });
  });

  afterEach(() => {
    delete window.umami;
    window.history.pushState({}, '', '/');
  });

  it("is the fourth card with Sly's pitch, and Start opens Sparring only", async () => {
    renderHarness();
    const card = screen.getByTestId('train-mode-settings-sparring');
    expect(within(card).getByTestId('train-bot-bubble').getAttribute('aria-label')).toBe('Sly the Coyote');
    await waitFor(() => expect(card.textContent).toContain('1 game a day'));
    fireEvent.click(within(card).getByTestId('btn-train-sparring-start'));
    expect(startSparring).toHaveBeenCalledTimes(1);
    expect(startThreatCheck).not.toHaveBeenCalled();
  });

  it('offers Resume while a game is in progress on this device, also without a slot left', () => {
    show({ state: 'in_progress', games_started: 1, remaining: 0, pending: 0 });
    renderHarness({ hasOpenSparringGame: true });
    expect(screen.getByTestId('btn-train-sparring-start').textContent).toBe('Resume');
    expect(screen.getByTestId('train-launcher-status-sparring').textContent).toBe('Game in progress');
  });

  it('says so when the games are used up without the goal', () => {
    show({ state: 'in_progress', games_started: 1, remaining: 0, pending: 0 });
    renderHarness();
    expect(screen.queryByTestId('btn-train-sparring-start')).toBeNull();
    expect(screen.getByTestId('train-launcher-status-sparring').textContent).toBe('No games left today');
  });

  it('a done day shows its points, and Start again once the goal was raised', () => {
    show({ state: 'done', games_started: 1, games_counted: 1, remaining: 0, pending: 0, points_today: 41 });
    renderHarness();
    expect(screen.getByTestId('train-launcher-done-sparring').textContent).toBe('Done today, 41 points');
    expect(screen.queryByTestId('btn-train-sparring-start')).toBeNull();
    cleanup();

    show({ size: 3, state: 'done', games_started: 1, games_counted: 1, remaining: 0, pending: 0, points_today: 41 });
    renderHarness();
    expect(screen.getByTestId('train-launcher-check-sparring')).not.toBeNull();
    expect(screen.getByTestId('btn-train-sparring-start').textContent).toBe('Start');
  });

  it('the slider runs 0 to 3 in steps of 1, saves games a day and tracks the final value', async () => {
    vi.mocked(trainApi.updateSettings).mockResolvedValue({ ...BASE_SETTINGS, sparring_games_per_day: 2 });
    renderHarness();
    await openRow('sparring');
    track.mockClear();
    const thumb = sizeThumb('sparring');
    expect([thumb.getAttribute('aria-valuemin'), thumb.getAttribute('aria-valuemax')]).toEqual(['0', '3']);
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    expect(screen.getByTestId('train-sparring-games-per-day-value').textContent).toBe('2');
    await advanceDebounce();
    expect(vi.mocked(trainApi.updateSettings).mock.calls[0]?.[0]?.sparring_games_per_day).toBe(2);
    cleanup();
    expect(track.mock.calls).toEqual([
      ['option-change', { page: 'train', target: 'train-sparring-games-per-day', value: '2' }],
    ]);
    expect([...TRAIN_SPARRING_GAMES_PER_DAY_VALUES]).toEqual(['0', '1', '2', '3']);
  });

  it('as the only active mode it cannot go below one game (D-05)', async () => {
    mockSettings({ puzzles_per_session: 0, blunder_check_per_session: 0, sparring_games_per_day: 1 });
    renderHarness();
    await openRow('sparring');
    expect(sizeThumb('sparring').getAttribute('aria-valuemin')).toBe('1');
    expect(screen.getByTestId('train-mode-break-hint-sparring')).not.toBeNull();
  });

  it('shows one launch notice at a time, the newest first, with the pill and glow of that mode only', () => {
    show({}, { sparring_notice: true, threat_check_notice: true, blunder_check_notice: true });
    renderHarness();
    expect(screen.getByTestId('train-sparring-notice')).not.toBeNull();
    expect(screen.queryByTestId('train-threat-check-notice')).toBeNull();
    expect(screen.queryByTestId('train-blunder-check-notice')).toBeNull();
    expect(screen.getByTestId('train-launcher-new-sparring').textContent).toBe('New');
    expect(screen.queryByTestId('train-launcher-new-threat-check')).toBeNull();
    fireEvent.click(screen.getByTestId('btn-train-sparring-notice-dismiss'));
    expect(track.mock.calls).toEqual([['action', { page: 'train', target: 'train-sparring-notice-dismiss' }]]);
    cleanup();

    show({}, { threat_check_notice: true, blunder_check_notice: true });
    renderHarness();
    expect(screen.getByTestId('train-threat-check-notice')).not.toBeNull();
    expect(screen.queryByTestId('train-blunder-check-notice')).toBeNull();
  });

  it('has no level picker: the player picks the bot', async () => {
    progressMock = {
      data: progressData({}, { has_rated_games: false }, THREAT_CHECK_MODE, SPARRING_MODE),
      isPending: false,
      isError: false,
    };
    renderHarness();
    await openRow('sparring');
    expect(screen.queryByTestId('train-mode-level-picker-sparring')).toBeNull();
  });
});

describe('the "New" pill and glow on the Threat Check card (Phase 282 D-38)', () => {
  const showNotice = (threat_check_notice: boolean): void => {
    progressMock = {
      data: { ...progressData({}, {}, THREAT_CHECK_MODE), threat_check_notice },
      isPending: false,
      isError: false,
    };
  };

  it('both show on the Threat Check card only, while its launch notice is up', () => {
    showNotice(true);
    renderHarness();
    const card = screen.getByTestId('train-mode-settings-threat-check');
    expect(within(card).getByTestId('train-launcher-new-threat-check').textContent).toBe('New');
    expect(card.className).toContain(TRAIN_NEW_MODE_CARD_CLASS);
    for (const slug of ['puzzles', 'blunder-check']) {
      expect(screen.queryByTestId(`train-launcher-new-${slug}`)).toBeNull();
      expect(screen.getByTestId(`train-mode-settings-${slug}`).className).not.toContain(TRAIN_NEW_MODE_CARD_CLASS);
    }
  });

  it('both are gone without the notice (dismissed, played, resized, expired or a new account)', () => {
    showNotice(false);
    renderHarness();
    expect(screen.queryByTestId('train-launcher-new-threat-check')).toBeNull();
    expect(screen.getByTestId('train-mode-settings-threat-check').className).not.toContain(TRAIN_NEW_MODE_CARD_CLASS);
  });
});

describe('the Rules entry (Phase 282 D-26, D-35, AC-13)', () => {
  beforeEach(() => {
    progressMock = { data: progressData({}, {}, THREAT_CHECK_MODE), isPending: false, isError: false };
    mockSettings({ threat_check_per_session: 3 });
  });

  it.each([
    ['blunder-check', 'blunder_check'],
    ['threat-check', 'threat_check'],
    ['sparring', 'sparring'],
  ] as const)('%s: opens the mode\'s rules page and starts nothing', async (slug, mode) => {
    renderHarness();
    await openRow(slug);

    fireEvent.click(screen.getByTestId(`btn-train-mode-rules-${slug}`));
    expect(openRules.mock.calls).toEqual([[mode]]);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(startBlunderCheck).not.toHaveBeenCalled();
    expect(startThreatCheck).not.toHaveBeenCalled();
  });

  it('the puzzles card has no Rules entry', async () => {
    renderHarness();
    await openRow('puzzles');

    expect(screen.queryByTestId('btn-train-mode-rules-puzzles')).toBeNull();
  });
});
