// @vitest-environment jsdom
/**
 * TrainScoreScreen.test.tsx — the fire-once-on-mount green-band confetti burst and its
 * `prefersReducedMotion` guard.
 *
 * Extended with the per-band result sound, the smaller yellow-band burst, and
 * the badge's reduced-motion animation opt-out.
 *
 * Extended again with the score bubble — mocks
 * `useTrainSettings`/`useTrainOnboarding` directly (this suite deliberately
 * stays free of a `QueryClientProvider`, mirroring the existing
 * `useTrainReminderSlot` mock immediately below) rather than reaching for
 * TrainSolveScreen.test.tsx's `trainApi.getSettings` + real-provider pattern.
 *
 * Extended again with the guest branch —
 * for a guest, the bubble's `actions` slot renders `SignupAskActions` (which
 * calls `useNavigate` and `useAuth`, mocked below mirroring
 * `SignupAskActions.test.tsx`'s own shape) and the reminder control/below-row
 * are both suppressed.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ReactElement } from 'react';
import { MemoryRouter } from 'react-router';
import { TrainScoreScreen } from '@/components/train/TrainScoreScreen';
import type { TrainScoreScreenProps } from '@/components/train/TrainScoreScreen';
import type { SolvedResult, TrainModeState, TrainProgressResponse, TrainSettingsResponse } from '@/types/train';
import { TrainTodayActionsContext } from '@/components/train/trainTodayActions';
import {
  BLUNDER_CHECK_MODE,
  PHASE_251_PROGRESS_FIELDS,
  SPARRING_MODE_OFF,
  THREAT_CHECK_MODE,
} from '@/components/train/__tests__/trainProgressFixtures';
import type { TrainSessionScore } from '@/lib/trainScore';
import { GUEST_SIGNUP_ASK_SCORE } from '@/lib/trainBotCopy';
import { isUpdateSessionActive } from '@/lib/updateReload';
import { SCORE_COUNT_UP_DURATION_MS } from '@/components/train/TrainScoreBadge';

const mockNavigate = vi.fn();
vi.mock('react-router', async () => {
  const actual = await vi.importActual<typeof import('react-router')>('react-router');
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  };
});

const mockLogoutForPromotion = vi.fn();
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({
    logoutForPromotion: mockLogoutForPromotion,
  }),
}));

// The reminder slot
// depends on a QueryClientProvider (usePushCapability/useTrainSettings both
// call useQuery), which this suite deliberately stays free of — mocked so
// individual tests can switch between "renders null" (the hidden-slot shape)
// and "renders a stub btn-train-remind-me" (the both-slots shape) without
// re-mocking per test.
//
// `TrainScoreScreen` calls
// `useTrainReminderSlot()` directly (not a wrapper component) so it can
// place `control` (the row cell) and `belowRow` (overflow content — error
// copy, iOS instructions, the Android offer, the QR block) in two different
// rows. Both mocks are independently controllable per test.
const reminderSlotMock = vi.fn<() => ReactElement | null>(() => null);
const reminderBelowRowMock = vi.fn<() => ReactElement | null>(() => null);
vi.mock('@/components/train/useTrainReminderSlot', () => ({
  useTrainReminderSlot: () => ({ control: reminderSlotMock(), belowRow: reminderBelowRowMock() }),
}));

const fireWinConfetti = vi.fn();
const firePartialConfetti = vi.fn();
const prefersReducedMotion = vi.fn<() => boolean>();
const playSound = vi.fn();

vi.mock('@/lib/confetti', () => ({
  fireWinConfetti: (...args: unknown[]) => fireWinConfetti(...args),
  firePartialConfetti: (...args: unknown[]) => firePartialConfetti(...args),
  prefersReducedMotion: () => prefersReducedMotion(),
}));

vi.mock('@/lib/sounds', () => ({
  playSound: (...args: unknown[]) => playSound(...args),
}));

// The rank lines issue their own query, and this suite has no
// QueryClientProvider, so the component is stubbed; it only needs to prove the
// session id is passed and the element sits right under the Points line.
vi.mock('@/components/train/TrainScoreRankLines', () => ({
  TrainScoreRankLines: ({ sessionId }: { sessionId: number | null }) => (
    <div data-testid="train-score-rank-lines" data-session-id={String(sessionId)} />
  ),
}));

// "Already seen" by default (a past timestamp on all three
// onboarding columns) so every PRE-EXISTING test in this file keeps seeing
// the one-liner variant, exactly as it did before the bubble landed — mirrors
// TrainSolveScreen.test.tsx's identical default-fixture rationale.
const PAST_TIMESTAMP = '2026-01-01T00:00:00Z';
const SETTINGS_FIXTURE: TrainSettingsResponse = {
  timezone: 'Europe/Zurich',
  weekday_mask: 127,
  puzzles_per_session: 10,
  reminder_enabled: false,
  reminder_hour: 18,
  reminder_intent_at: null,
  intro_seen_at: PAST_TIMESTAMP,
  reveal_tour_stage: 3,
  sr_explained_at: PAST_TIMESTAMP,
  has_mobile_subscription: false,
};
const getSettingsMock = vi.fn<() => { data: TrainSettingsResponse | undefined }>(() => ({
  data: SETTINGS_FIXTURE,
}));
vi.mock('@/hooks/useTrainSettings', () => ({
  useTrainSettings: () => getSettingsMock(),
}));

// The D-12 continue action reads the shared progress query; this suite has no
// QueryClientProvider, so the hook is mocked and each test sets the other mode's state.
const progressMock = vi.fn<() => { data: TrainProgressResponse | undefined }>(() => ({ data: undefined }));
vi.mock('@/hooks/useTrainProgress', () => ({
  useTrainProgress: () => progressMock(),
}));

const stampMock = vi.fn();
vi.mock('@/hooks/useTrainOnboarding', () => ({
  useTrainOnboarding: () => ({ stamp: stampMock, isPending: false }),
}));

const NEXT_SESSION_DATE = '2026-08-01';
const PRACTICE_RATIONALE_TEXT =
  'Practice teaches you when to calculate and when a quick good move is enough.';

const onDone = vi.fn();

function makeSolvedResult(overrides: Partial<SolvedResult> = {}): SolvedResult {
  return {
    correct_guess: true,
    move_quality: 'good',
    source: 'sr_item',
    item_status: 'active',
    due_date: '2026-07-28',
    ...overrides,
  };
}

function renderScoreScreen(
  score: TrainSessionScore,
  overrides: Partial<TrainScoreScreenProps> = {},
) {
  // MemoryRouter as a `wrapper` (not inline) so the tests' own `rerender`
  // calls keep it: the zero-game branch renders ImportAskActions, a <Link>.
  return render(
    <TrainScoreScreen
      score={score}
      nextSessionDate={NEXT_SESSION_DATE}
      onDone={onDone}
      solvedOutcomes={[]}
      noOwnPuzzles={false}
      hasGames={true}
      isGuest={false}
      sessionId={42}
      {...overrides}
    />,
    { wrapper: MemoryRouter },
  );
}

describe('TrainScoreScreen rank lines', () => {
  afterEach(() => {
    cleanup();
  });

  it('renders the rank lines right under the Points line, carrying the session id', () => {
    renderScoreScreen({ total: 12, max: 20 });
    const total = screen.getByTestId('train-score-total');
    const lines = screen.getByTestId('train-score-rank-lines');
    expect(total.nextElementSibling).toBe(lines);
    expect(lines.getAttribute('data-session-id')).toBe('42');
  });

  it('puts the badge left of the details, with points, ranks and next session in the details', () => {
    renderScoreScreen({ total: 12, max: 20 });
    const summary = screen.getByTestId('train-score-summary');
    const details = screen.getByTestId('train-score-details');
    expect(summary.children[0]).toBe(screen.getByTestId('train-score-badge'));
    expect(summary.children[1]).toBe(details);
    expect(details.contains(screen.getByTestId('train-score-total'))).toBe(true);
    expect(details.contains(screen.getByTestId('train-score-rank-lines'))).toBe(true);
    expect(details.contains(screen.getByTestId('train-score-next-session'))).toBe(true);
  });

  it('keeps the details when there is no badge (max: 0)', () => {
    renderScoreScreen({ total: 0, max: 0 });
    const summary = screen.getByTestId('train-score-summary');
    expect(summary.children).toHaveLength(1);
    expect(summary.children[0]).toBe(screen.getByTestId('train-score-details'));
  });
});

describe('TrainScoreScreen next session day', () => {
  // A Friday. Only Date is faked, so RTL's async helpers keep working.
  const FRIDAY_NOON = new Date('2026-07-31T12:00:00Z');
  const MISSED_ONE = [makeSolvedResult({ correct_guess: false, move_quality: 'wrong' })];

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(FRIDAY_NOON);
    prefersReducedMotion.mockReturnValue(true);
    getSettingsMock.mockReturnValue({ data: SETTINGS_FIXTURE });
  });

  afterEach(() => {
    vi.useRealTimers();
    cleanup();
  });

  it.each([
    ['2026-08-01', 'See you tomorrow.', 'Next session: tomorrow'],
    ['2026-08-04', 'See you Tuesday.', 'Next session: Tuesday'],
    ['2026-08-07', 'See you on Aug 7.', 'Next session: Aug 7'],
  ])('next session %s: the bubble and the line name the same day', (nextSessionDate, bubble, line) => {
    renderScoreScreen({ total: 12, max: 20 }, { nextSessionDate, solvedOutcomes: MISSED_ONE });
    expect(screen.getByTestId('train-score-bubble-returns').textContent).toContain(bubble);
    expect(screen.getByTestId('train-score-next-session').textContent).toBe(line);
  });
});

describe('TrainScoreScreen score ring', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    cleanup();
  });

  it('under reduced motion the number and the arc are final from the first render', () => {
    prefersReducedMotion.mockReturnValue(true);
    renderScoreScreen({ total: 36, max: 45 });
    expect(screen.getByTestId('train-score-percentage').textContent).toBe('80%');
    expect(screen.getByTestId('train-score-ring-arc').getAttribute('stroke-dasharray')).toBe('80 100');
  });

  it('otherwise it starts at zero with no arc and counts up to the final value', async () => {
    prefersReducedMotion.mockReturnValue(false);
    // The first frame already lands past the duration, so the test does not wait it out.
    vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) =>
      setTimeout(() => callback(performance.now() + SCORE_COUNT_UP_DURATION_MS), 0),
    );
    vi.stubGlobal('cancelAnimationFrame', (id: number) => clearTimeout(id));
    renderScoreScreen({ total: 36, max: 45 });
    expect(screen.getByTestId('train-score-percentage').textContent).toBe('0%');
    expect(screen.queryByTestId('train-score-ring-arc')).toBeNull();
    await waitFor(() => {
      expect(screen.getByTestId('train-score-percentage').textContent).toBe('80%');
    });
    expect(screen.getByTestId('train-score-ring-arc').getAttribute('stroke-dasharray')).toBe('80 100');
    expect(screen.getByTestId('train-score-badge').getAttribute('aria-label')).toBe('80%');
  });

  it('prints a yellow score in the ink of its band', () => {
    prefersReducedMotion.mockReturnValue(true);
    renderScoreScreen({ total: 27, max: 45 });
    const number = screen.getByTestId('train-score-percentage');
    expect(number.textContent).toBe('60%');
    expect(number.style.color).toBe('var(--train-yellow-ink)');
  });

  it('draws no arc at 0%', () => {
    prefersReducedMotion.mockReturnValue(true);
    renderScoreScreen({ total: 0, max: 45 });
    expect(screen.getByTestId('train-score-percentage').textContent).toBe('0%');
    expect(screen.queryByTestId('train-score-ring-arc')).toBeNull();
  });
});

describe('TrainScoreScreen update-reload hold', () => {
  afterEach(() => {
    cleanup();
  });

  it('holds update reloads while rendered and releases them on unmount', () => {
    expect(isUpdateSessionActive()).toBe(false);

    const { unmount } = renderScoreScreen({ total: 12, max: 20 });
    expect(isUpdateSessionActive()).toBe(true);

    unmount();
    expect(isUpdateSessionActive()).toBe(false);
  });
});

describe('TrainScoreScreen', () => {
  beforeEach(() => {
    fireWinConfetti.mockReset();
    firePartialConfetti.mockReset();
    playSound.mockReset();
    prefersReducedMotion.mockReset();
    prefersReducedMotion.mockReturnValue(false);
    onDone.mockReset();
    reminderSlotMock.mockReturnValue(null);
    reminderBelowRowMock.mockReturnValue(null);
    getSettingsMock.mockReset();
    getSettingsMock.mockReturnValue({ data: SETTINGS_FIXTURE });
    stampMock.mockReset();
    mockNavigate.mockReset();
    mockLogoutForPromotion.mockReset();
  });

  afterEach(() => {
    cleanup();
  });

  it('a green-band score fires fireWinConfetti exactly once on mount', () => {
    renderScoreScreen({ total: 20, max: 20 });
    expect(fireWinConfetti).toHaveBeenCalledTimes(1);
  });

  it('a green-band score with prefersReducedMotion true does not fire confetti, and the total/percentage still render', () => {
    prefersReducedMotion.mockReturnValue(true);
    renderScoreScreen({ total: 20, max: 20 });
    expect(fireWinConfetti).not.toHaveBeenCalled();
    expect(screen.getByTestId('train-score-total')).not.toBeNull();
    expect(screen.getByTestId('train-score-percentage')).not.toBeNull();
  });

  // The permanently-disabled "Train again" CTA was removed — it could
  // never enable (no same-day resume path), so it read as broken rather than as
  // a completed session. A pressable "Done" back to the landing replaced it.
  it('renders no Train-again CTA', () => {
    renderScoreScreen({ total: 20, max: 20 });
    expect(screen.queryByTestId('btn-train-again')).toBeNull();
  });

  it('the Done button is enabled and calls onDone once when pressed', () => {
    renderScoreScreen({ total: 20, max: 20 });
    const done = screen.getByTestId('btn-train-done');
    expect((done as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(done);
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it('a yellow-band score fires only the smaller partial burst', () => {
    renderScoreScreen({ total: 12, max: 20 });
    expect(fireWinConfetti).not.toHaveBeenCalled();
    expect(firePartialConfetti).toHaveBeenCalledTimes(1);
  });

  it('a red-band score does not fire confetti', () => {
    renderScoreScreen({ total: 4, max: 20 });
    expect(fireWinConfetti).not.toHaveBeenCalled();
    expect(firePartialConfetti).not.toHaveBeenCalled();
  });

  it('a null-band score (max: 0) does not fire confetti and renders no percentage line', () => {
    renderScoreScreen({ total: 0, max: 0 });
    expect(fireWinConfetti).not.toHaveBeenCalled();
    expect(firePartialConfetti).not.toHaveBeenCalled();
    expect(screen.queryByTestId('train-score-percentage')).toBeNull();
    expect(screen.queryByTestId('train-score-badge')).toBeNull();
  });

  it('a re-render with the same props does not fire a second burst', () => {
    const { rerender } = renderScoreScreen({ total: 20, max: 20 });
    expect(fireWinConfetti).toHaveBeenCalledTimes(1);
    rerender(
      <TrainScoreScreen
        score={{ total: 20, max: 20 }}
        nextSessionDate={NEXT_SESSION_DATE}
        onDone={onDone}
        solvedOutcomes={[]}
        noOwnPuzzles={false}
        hasGames={true}
        isGuest={false}
      />,
    );
    expect(fireWinConfetti).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['green', { total: 20, max: 20 }, 'game-win'],
    ['yellow', { total: 12, max: 20 }, 'score-partial'],
    ['red', { total: 4, max: 20 }, 'game-loss'],
  ] as const)('a %s-band score plays its result sound exactly once', (_band, score, event) => {
    renderScoreScreen(score);
    expect(playSound).toHaveBeenCalledTimes(1);
    expect(playSound).toHaveBeenCalledWith(event);
  });

  it('a null-band score (max: 0) plays no result sound', () => {
    renderScoreScreen({ total: 0, max: 0 });
    expect(playSound).not.toHaveBeenCalled();
  });

  it('reduced motion suppresses confetti but still plays the result sound', () => {
    prefersReducedMotion.mockReturnValue(true);
    renderScoreScreen({ total: 12, max: 20 });
    expect(firePartialConfetti).not.toHaveBeenCalled();
    expect(playSound).toHaveBeenCalledWith('score-partial');
  });

  it('the badge animates by default and drops the animation class under reduced motion', () => {
    renderScoreScreen({ total: 12, max: 20 });
    expect(screen.getByTestId('train-score-badge').className).toContain(
      'animate-train-score-badge-pop',
    );
    cleanup();

    prefersReducedMotion.mockReturnValue(true);
    renderScoreScreen({ total: 12, max: 20 });
    expect(screen.getByTestId('train-score-badge').className).not.toContain(
      'animate-train-score-badge-pop',
    );
  });

  // Row hierarchy and ordering.
  describe('the score-screen button row', () => {
    it('with the slot hidden, the row has exactly one element child and it is Done, with flex-1', () => {
      renderScoreScreen({ total: 20, max: 20 });
      const row = screen.getByTestId('train-score-button-row');
      expect(row.children).toHaveLength(1);
      expect(row.children[0]).toBe(screen.getByTestId('btn-train-done'));
      expect(screen.getByTestId('btn-train-done').className).toContain('flex-1');
    });

    it('with the slot present, the row is Remind me first then Done, in that DOM order', () => {
      reminderSlotMock.mockReturnValue(<div data-testid="btn-train-remind-me" />);
      renderScoreScreen({ total: 20, max: 20 });
      const row = screen.getByTestId('train-score-button-row');
      expect(row.children).toHaveLength(2);
      expect(row.children[0]?.getAttribute('data-testid')).toBe('btn-train-remind-me');
      expect(row.children[1]?.getAttribute('data-testid')).toBe('btn-train-done');
    });

    it('Done renders variant="default" (the brand-brown solid fill)', () => {
      renderScoreScreen({ total: 20, max: 20 });
      // Asserted via a stable fragment of button.tsx's own "default" variant
      // class string, not by re-implementing the variant map.
      expect(screen.getByTestId('btn-train-done').className).toContain('bg-brand-brown');
    });
  });

  // Overflow content (error copy, iOS
  // instructions, the Android offer, the QR block) never crowds into the
  // cramped two-cell row — it renders on its own full-width line below it.
  describe('below-row overflow content', () => {
    it('with no below-row content, only the row itself renders — no extra empty line', () => {
      reminderSlotMock.mockReturnValue(<div data-testid="btn-train-remind-me" />);
      renderScoreScreen({ total: 20, max: 20 });
      expect(screen.queryByTestId('train-reminder-error-line')).toBeNull();
      expect(screen.queryByTestId('train-ios-reminder-instructions')).toBeNull();
    });

    it('the row keeps its two-cell shape (control + Done) even when below-row content is present', () => {
      reminderSlotMock.mockReturnValue(<div data-testid="btn-train-remind-me" />);
      reminderBelowRowMock.mockReturnValue(
        <p data-testid="train-reminder-error-line">Couldn&apos;t turn on reminders. Try again.</p>,
      );
      renderScoreScreen({ total: 20, max: 20 });

      const row = screen.getByTestId('train-score-button-row');
      expect(row.children).toHaveLength(2);
      expect(row.children[0]?.getAttribute('data-testid')).toBe('btn-train-remind-me');
      expect(row.children[1]?.getAttribute('data-testid')).toBe('btn-train-done');
      // The below-row content must NOT be a child of the row itself.
      expect(screen.getByTestId('train-reminder-error-line').closest('[data-testid="train-score-button-row"]')).toBeNull();
    });

    it('below-row content renders after (below) the button row in DOM order', () => {
      reminderSlotMock.mockReturnValue(<div data-testid="btn-train-remind-me" />);
      reminderBelowRowMock.mockReturnValue(
        <p data-testid="train-reminder-error-line">Couldn&apos;t turn on reminders. Try again.</p>,
      );
      renderScoreScreen({ total: 20, max: 20 });

      const row = screen.getByTestId('train-score-button-row');
      const errorLine = screen.getByTestId('train-reminder-error-line');
      expect(row.compareDocumentPosition(errorLine) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });
  });

  // The confirmed "Reminders on…" line is
  // non-interactive, so it moves below the row too — `control` is `null`
  // once subscribed, exactly like the hidden-slot shape from this screen's
  // point of view.
  describe('confirmed-state placement — control null, Done alone spans full width', () => {
    it('with control null and below-row content present (the confirmed shape), the row has exactly one child — Done — with flex-1, and no dead space beside it', () => {
      reminderSlotMock.mockReturnValue(null);
      reminderBelowRowMock.mockReturnValue(
        <span data-testid="train-reminder-confirmed">Reminders on — 16:00 on your training days</span>,
      );
      renderScoreScreen({ total: 20, max: 20 });

      const row = screen.getByTestId('train-score-button-row');
      expect(row.children).toHaveLength(1);
      expect(row.children[0]).toBe(screen.getByTestId('btn-train-done'));
      expect(screen.getByTestId('btn-train-done').className).toContain('flex-1');
      // The confirmed line itself is outside the row, below it.
      expect(
        screen.getByTestId('train-reminder-confirmed').closest('[data-testid="train-score-button-row"]'),
      ).toBeNull();
    });

    it('the confirmed line renders after (below) the button row in DOM order', () => {
      reminderSlotMock.mockReturnValue(null);
      reminderBelowRowMock.mockReturnValue(
        <span data-testid="train-reminder-confirmed">Reminders on — 16:00 on your training days</span>,
      );
      renderScoreScreen({ total: 20, max: 20 });

      const row = screen.getByTestId('train-score-button-row');
      const confirmedLine = screen.getByTestId('train-reminder-confirmed');
      expect(row.compareDocumentPosition(confirmedLine) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });
  });

  // The score bubble, before the reminder ask. It carries the practice
  // rationale on the first completed session and says nothing about returns.
  describe('the score bubble', () => {
    it('renders BEFORE the button row in the JSX return', () => {
      renderScoreScreen({ total: 20, max: 20 });
      const bubble = screen.getByTestId('train-score-bubble');
      const row = screen.getByTestId('train-score-button-row');
      expect(bubble.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it('renders no bubble copy while settings is still loading (data === undefined)', () => {
      getSettingsMock.mockReturnValue({ data: undefined });
      renderScoreScreen({ total: 20, max: 20 }, { solvedOutcomes: [makeSolvedResult()] });
      expect(screen.queryByTestId('train-score-bubble-returns')).toBeNull();
      // The bubble chrome (persona/avatar row) still renders — no layout jump.
      expect(screen.getByTestId('train-score-bubble')).not.toBeNull();
    });

    it('sr_explained_at === null with at least one missed item renders the rationale and the habit line and stamps exactly once', () => {
      getSettingsMock.mockReturnValue({
        data: { ...SETTINGS_FIXTURE, sr_explained_at: null },
      });
      renderScoreScreen(
        { total: 12, max: 20 },
        {
          solvedOutcomes: [
            makeSolvedResult({ correct_guess: false, move_quality: 'wrong', due_date: '2026-07-26' }),
          ],
        },
      );
      const text = screen.getByTestId('train-score-bubble-returns').textContent ?? '';
      expect(text).toContain(PRACTICE_RATIONALE_TEXT);
      expect(text).toContain('Reminders build the habit that makes Train work.');
      expect(text).not.toMatch(/come back|comes back|coming back|in \d+ days/);
      expect(stampMock).toHaveBeenCalledTimes(1);
      expect(stampMock).toHaveBeenCalledWith('sr_explained');
    });

    it('the first-completed copy survives the stamp writing sr_explained_at back into the settings cache', () => {
      getSettingsMock.mockReturnValue({
        data: { ...SETTINGS_FIXTURE, sr_explained_at: null },
      });
      const { rerender } = renderScoreScreen(
        { total: 12, max: 20 },
        {
          solvedOutcomes: [
            makeSolvedResult({ correct_guess: false, move_quality: 'wrong', due_date: '2026-07-26' }),
          ],
        },
      );
      expect(stampMock).toHaveBeenCalledTimes(1);
      // The stamp's onSuccess setQueryData: the same hook now reports a stamped row.
      getSettingsMock.mockReturnValue({ data: SETTINGS_FIXTURE });
      rerender(
        <TrainScoreScreen
          score={{ total: 12, max: 20 }}
          nextSessionDate={NEXT_SESSION_DATE}
          onDone={onDone}
          solvedOutcomes={[
            makeSolvedResult({ correct_guess: false, move_quality: 'wrong', due_date: '2026-07-26' }),
          ]}
          noOwnPuzzles={false}
          hasGames={true}
          isGuest={false}
        />,
      );
      const text = screen.getByTestId('train-score-bubble-returns').textContent ?? '';
      expect(text).toContain(PRACTICE_RATIONALE_TEXT);
      expect(text).toContain('Reminders build the habit that makes Train work.');
      expect(stampMock).toHaveBeenCalledTimes(1);
    });

    it('sr_explained_at non-null renders the one-liner and never stamps', () => {
      vi.useFakeTimers({ toFake: ['Date'] });
      vi.setSystemTime(new Date('2026-07-31T12:00:00Z'));
      renderScoreScreen(
        { total: 12, max: 20 },
        {
          solvedOutcomes: [
            makeSolvedResult({ correct_guess: false, move_quality: 'wrong', due_date: '2026-07-26' }),
          ],
        },
      );
      const text = screen.getByTestId('train-score-bubble-returns').textContent ?? '';
      vi.useRealTimers();
      expect(text).toContain('See you tomorrow.');
      expect(text).not.toContain(PRACTICE_RATIONALE_TEXT);
      expect(stampMock).not.toHaveBeenCalled();
    });

    it('a first no-own-puzzles session carries the rationale in line 1, no return counts, and stamps exactly once', () => {
      getSettingsMock.mockReturnValue({
        data: { ...SETTINGS_FIXTURE, sr_explained_at: null },
      });
      renderScoreScreen(
        { total: 0, max: 0 },
        { noOwnPuzzles: true, solvedOutcomes: [] },
      );
      const text = screen.getByTestId('train-score-bubble-returns').textContent ?? '';
      expect(text).toContain(PRACTICE_RATIONALE_TEXT);
      expect(text).toContain('Those puzzles came from games of players at your level.');
      expect(text).not.toMatch(/come back|comes back|coming back/);
      expect(stampMock).toHaveBeenCalledTimes(1);
      expect(stampMock).toHaveBeenCalledWith('sr_explained');
    });

    it('a later no-own-puzzles session says nothing comes back yet, no rationale, and never stamps', () => {
      renderScoreScreen({ total: 0, max: 0 }, { noOwnPuzzles: true, solvedOutcomes: [] });
      const text = screen.getByTestId('train-score-bubble-returns').textContent ?? '';
      expect(text).toContain(
        'Those came from games of players at your level, so nothing comes back yet.',
      );
      expect(text).not.toContain(PRACTICE_RATIONALE_TEXT);
      expect(stampMock).not.toHaveBeenCalled();
    });

    it('a first perfect session carries the rationale after "Nothing got away today." and stamps exactly once', () => {
      getSettingsMock.mockReturnValue({
        data: { ...SETTINGS_FIXTURE, sr_explained_at: null },
      });
      renderScoreScreen(
        { total: 20, max: 20 },
        { solvedOutcomes: [makeSolvedResult({ due_date: '2026-07-26' })] },
      );
      const text = screen.getByTestId('train-score-bubble-returns').textContent ?? '';
      expect(text).toContain(`Nothing got away today. ${PRACTICE_RATIONALE_TEXT}`);
      expect(text).toContain('Reminders build the habit that makes Train work.');
      expect(stampMock).toHaveBeenCalledTimes(1);
      expect(stampMock).toHaveBeenCalledWith('sr_explained');
    });

    it('a later perfect session reads "Nothing got away today." without the rationale and never stamps', () => {
      renderScoreScreen(
        { total: 20, max: 20 },
        { solvedOutcomes: [makeSolvedResult({ due_date: '2026-07-26' })] },
      );
      const text = screen.getByTestId('train-score-bubble-returns').textContent ?? '';
      expect(text).toContain('Nothing got away today.');
      expect(text).not.toContain(PRACTICE_RATIONALE_TEXT);
      expect(stampMock).not.toHaveBeenCalled();
    });

    it('on a phone with reminders already on, a perfect session closes with the understanding tip, never "Turn on Remind me"', () => {
      // Regression (2026-09-28): mobile used to resolve the ask to
      // `remind_me` regardless of `has_mobile_subscription`.
      const uaSpy = vi
        .spyOn(navigator, 'userAgent', 'get')
        .mockReturnValue('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)');
      getSettingsMock.mockReturnValue({
        data: { ...SETTINGS_FIXTURE, reminder_enabled: true, has_mobile_subscription: true },
      });
      renderScoreScreen(
        { total: 20, max: 20 },
        { solvedOutcomes: [makeSolvedResult({ due_date: '2026-07-26' })] },
      );
      const text = screen.getByTestId('train-score-bubble-returns').textContent ?? '';
      uaSpy.mockRestore();
      expect(text).toContain('Nothing got away today.');
      expect(text).toContain('analyze why the moves work or fail');
      expect(text).not.toContain('Remind me');
    });

    it('renders no position number, game id or ply anywhere in the bubble text', () => {
      renderScoreScreen(
        { total: 12, max: 20 },
        {
          solvedOutcomes: [
            makeSolvedResult({ correct_guess: false, move_quality: 'wrong', due_date: '2026-07-26' }),
          ],
        },
      );
      const text = screen.getByTestId('train-score-bubble-returns').textContent ?? '';
      // The fixture's own would-be identifiers (position/game_id/ply) never
      // appear anywhere in SolvedResult or the rendered text.
      expect(text).not.toMatch(/\bposition\s*\d/i);
      expect(text).not.toMatch(/\bgame\s*(id)?\s*\d/i);
      expect(text).not.toMatch(/\bply\s*\d/i);
    });
  });

  // The guest branch replaces the reminder
  // ask with the sign-up ask and drops the reminder slot/QR block entirely.
  describe('the guest branch', () => {
    it('a guest no-own-puzzles fixture renders the sign-up ask pair inside the bubble and neither reminder stub, with both reminder mocks configured non-null', () => {
      reminderSlotMock.mockReturnValue(<div data-testid="btn-train-remind-me" />);
      reminderBelowRowMock.mockReturnValue(
        <p data-testid="train-reminder-guest-check-stub">stub</p>,
      );
      renderScoreScreen({ total: 0, max: 0 }, { isGuest: true, noOwnPuzzles: true });

      const bubble = screen.getByTestId('train-score-bubble');
      expect(bubble.querySelector('[data-testid="btn-signup-why-train-score"]')).not.toBeNull();
      expect(bubble.querySelector('[data-testid="btn-signup-free-train-score"]')).not.toBeNull();
      expect(screen.getByTestId('train-score-bubble-returns').textContent ?? '').toContain(
        GUEST_SIGNUP_ASK_SCORE,
      );
      expect(screen.queryByTestId('btn-train-remind-me')).toBeNull();
      expect(screen.queryByTestId('train-reminder-guest-check-stub')).toBeNull();
    });

    it('the same guest fixture still renders btn-train-done', () => {
      reminderSlotMock.mockReturnValue(<div data-testid="btn-train-remind-me" />);
      reminderBelowRowMock.mockReturnValue(
        <p data-testid="train-reminder-guest-check-stub">stub</p>,
      );
      renderScoreScreen({ total: 0, max: 0 }, { isGuest: true, noOwnPuzzles: true });
      expect(screen.getByTestId('btn-train-done')).not.toBeNull();
    });

    it('a registered fixture with the identical non-null reminder mocks renders the reminder control and below-row, and no btn-signup- element', () => {
      reminderSlotMock.mockReturnValue(<div data-testid="btn-train-remind-me" />);
      reminderBelowRowMock.mockReturnValue(
        <p data-testid="train-reminder-guest-check-stub">stub</p>,
      );
      renderScoreScreen({ total: 20, max: 20 }, { isGuest: false });

      expect(screen.getByTestId('btn-train-remind-me')).not.toBeNull();
      expect(screen.getByTestId('train-reminder-guest-check-stub')).not.toBeNull();
      const signupElements = document.querySelectorAll('[data-testid^="btn-signup-"]');
      expect(signupElements.length).toBe(0);
    });

    it('a registered zero-game no-own-puzzles session renders the Import games button in the bubble, no sign-up pair', () => {
      renderScoreScreen({ total: 0, max: 0 }, { isGuest: false, hasGames: false, noOwnPuzzles: true });
      const bubble = screen.getByTestId('train-score-bubble');
      const link = bubble.querySelector('[data-testid="btn-import-games-train-score"]');
      expect(link?.getAttribute('href')).toBe('/library/import');
      expect(document.querySelectorAll('[data-testid^="btn-signup-"]').length).toBe(0);
    });

    it('a guest without games keeps the sign-up pair, no Import games button', () => {
      renderScoreScreen({ total: 0, max: 0 }, { isGuest: true, hasGames: false, noOwnPuzzles: true });
      expect(screen.queryByTestId('btn-import-games-train-score')).toBeNull();
      expect(screen.getByTestId('btn-signup-free-train-score')).not.toBeNull();
    });

    it('the registered screen renders no bubble actions row (byte-identity: TrainBotBubble receives actions=undefined)', () => {
      renderScoreScreen({ total: 20, max: 20 }, { isGuest: false });
      const bubble = screen.getByTestId('train-score-bubble');
      // TrainBotBubble only renders its actions row (class fragment
      // `justify-end`, see TrainBotBubble.tsx) when `actions !== undefined`.
      // For a registered user `actions` is `undefined`, so this row must be
      // entirely absent — the registered DOM is unchanged from before this
      // plan touched the file.
      expect(bubble.querySelector('.justify-end')).toBeNull();
    });
  });
});

describe('TrainScoreScreen continue with Blunder Check (D-12)', () => {
  const startPuzzles = vi.fn();
  const startBlunderCheck = vi.fn();

  function progressWithBlunderCheckState(state: TrainModeState): { data: TrainProgressResponse } {
    return {
      data: {
        ...PHASE_251_PROGRESS_FIELDS,
        modes: {
          ...PHASE_251_PROGRESS_FIELDS.modes,
          blunder_check: { ...BLUNDER_CHECK_MODE, state },
        },
      } as TrainProgressResponse,
    };
  }

  function renderWithActions() {
    return render(
      <TrainTodayActionsContext.Provider value={{ startPuzzles, startBlunderCheck }}>
        <TrainScoreScreen
          score={{ total: 12, max: 20 }}
          nextSessionDate={NEXT_SESSION_DATE}
          onDone={onDone}
          solvedOutcomes={[]}
          noOwnPuzzles={false}
          hasGames={true}
          isGuest={false}
          sessionId={42}
        />
      </TrainTodayActionsContext.Provider>,
      { wrapper: MemoryRouter },
    );
  }

  beforeEach(() => {
    getSettingsMock.mockReturnValue({ data: SETTINGS_FIXTURE });
    prefersReducedMotion.mockReturnValue(true);
  });

  afterEach(() => {
    cleanup();
    progressMock.mockReset();
    progressMock.mockReturnValue({ data: undefined });
    startPuzzles.mockReset();
    startBlunderCheck.mockReset();
    onDone.mockReset();
  });

  it.each<TrainModeState>(['pending', 'in_progress'])(
    'offers the continue button as primary while Blunder Check is %s, and starts it on click',
    (state) => {
      progressMock.mockReturnValue(progressWithBlunderCheckState(state));
      renderWithActions();
      const button = screen.getByTestId('btn-train-continue-blunder-check');
      expect(button.textContent).toBe('Continue with Blunder Check');
      fireEvent.click(button);
      expect(startBlunderCheck).toHaveBeenCalledTimes(1);
      expect(startPuzzles).not.toHaveBeenCalled();
      // Done is still there, as the secondary action.
      fireEvent.click(screen.getByTestId('btn-train-done'));
      expect(onDone).toHaveBeenCalledTimes(1);
    },
  );

  it.each<TrainModeState>(['done', 'off'])(
    'shows no continue button while Blunder Check is %s, and Done stays',
    (state) => {
      progressMock.mockReturnValue(progressWithBlunderCheckState(state));
      renderWithActions();
      expect(screen.queryByTestId('btn-train-continue-blunder-check')).toBeNull();
      expect(screen.getByTestId('btn-train-done')).toBeTruthy();
    },
  );

  it('shows no continue button before the progress has loaded', () => {
    renderWithActions();
    expect(screen.queryByTestId('btn-train-continue-blunder-check')).toBeNull();
  });

  describe('with Threat Check, the third mode (Phase 282 D-27)', () => {
    const startThreatCheck = vi.fn();

    function progressWithStates(
      blunderCheck: TrainModeState,
      threatCheck: TrainModeState,
    ): { data: TrainProgressResponse } {
      return {
        data: {
          ...PHASE_251_PROGRESS_FIELDS,
          modes: {
            ...PHASE_251_PROGRESS_FIELDS.modes,
            blunder_check: { ...BLUNDER_CHECK_MODE, state: blunderCheck },
            threat_check: { ...THREAT_CHECK_MODE, state: threatCheck },
            sparring: SPARRING_MODE_OFF,
          },
        } as TrainProgressResponse,
      };
    }

    function renderWithThreeActions() {
      return render(
        <TrainTodayActionsContext.Provider value={{ startPuzzles, startBlunderCheck, startThreatCheck, startSparring: vi.fn(), openRules: vi.fn() }}>
          <TrainScoreScreen
            score={{ total: 12, max: 20 }}
            nextSessionDate={NEXT_SESSION_DATE}
            onDone={onDone}
            solvedOutcomes={[]}
            noOwnPuzzles={false}
            hasGames={true}
            isGuest={false}
            sessionId={42}
          />
        </TrainTodayActionsContext.Provider>,
        { wrapper: MemoryRouter },
      );
    }

    afterEach(() => {
      startThreatCheck.mockReset();
    });

    it('Blunder Check comes first while both drills are owed', () => {
      progressMock.mockReturnValue(progressWithStates('pending', 'pending'));
      renderWithThreeActions();

      expect(screen.getByTestId('btn-train-continue-blunder-check')).toBeTruthy();
      expect(screen.queryByTestId('btn-train-continue-threat-check')).toBeNull();
    });

    it.each<TrainModeState>(['done', 'off'])(
      'hands off to Threat Check once Blunder Check is %s',
      (blunderCheck) => {
        progressMock.mockReturnValue(progressWithStates(blunderCheck, 'pending'));
        renderWithThreeActions();

        const button = screen.getByTestId('btn-train-continue-threat-check');
        expect(button.textContent).toBe('Continue with Threat Check');
        fireEvent.click(button);
        expect(startThreatCheck).toHaveBeenCalledTimes(1);
        expect(startBlunderCheck).not.toHaveBeenCalled();
        expect(startPuzzles).not.toHaveBeenCalled();
      },
    );

    it('resumes a Threat Check session left open', () => {
      progressMock.mockReturnValue(progressWithStates('done', 'in_progress'));
      renderWithThreeActions();

      expect(screen.getByTestId('btn-train-continue-threat-check')).toBeTruthy();
    });

    it('offers nothing when both drills are done or off', () => {
      progressMock.mockReturnValue(progressWithStates('done', 'off'));
      renderWithThreeActions();

      expect(screen.queryByTestId('btn-train-continue-blunder-check')).toBeNull();
      expect(screen.queryByTestId('btn-train-continue-threat-check')).toBeNull();
      expect(screen.getByTestId('btn-train-done')).toBeTruthy();
    });
  });
});
