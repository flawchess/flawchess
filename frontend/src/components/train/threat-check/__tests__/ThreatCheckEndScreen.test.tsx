// @vitest-environment jsdom
/**
 * ThreatCheckEndScreen.test.tsx: the Threat Check score screen (Phase 282 D-27): the Score %,
 * the summary by outcome, the leaderboard link, no second session, and the hand-off to the next
 * mode that is still owed today. The sound and confetti celebration is mocked so nothing plays
 * under jsdom.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router';

vi.mock('@/lib/trainScoreCelebration', () => ({ celebrateScore: vi.fn() }));

// The hand-off reads the shared progress query; this suite has no QueryClientProvider, so the
// hook is mocked and each test sets the mode states.
const progressMock = vi.fn<() => { data: TrainProgressResponse | undefined }>(() => ({ data: undefined }));
vi.mock('@/hooks/useTrainProgress', () => ({
  useTrainProgress: () => progressMock(),
}));

const track = vi.fn();
const UMAMI_ATTRIBUTE = ['data-umami', 'event'].join('-');

import { ThreatCheckEndScreen } from '@/components/train/threat-check/ThreatCheckEndScreen';
import { TrainTodayActionsContext } from '@/components/train/trainTodayActions';
import {
  BLUNDER_CHECK_MODE,
  PHASE_251_PROGRESS_FIELDS,
  PUZZLES_MODE,
  SPARRING_MODE_OFF,
  THREAT_CHECK_MODE,
} from '@/components/train/__tests__/trainProgressFixtures';
import { LEADERBOARD_MODE_STORAGE_KEY } from '@/lib/trainLeaderboard';
import type { ThreatSessionResult } from '@/types/threatCheck';
import type { TrainModeState, TrainProgressResponse } from '@/types/train';

const RESULT: ThreatSessionResult = {
  session_id: 7,
  session_points: 9,
  points_possible: 12,
  score_pct: 75,
  windows: [
    { position: 0, state: 'ended', outcome: 'cleared', points_scored: 6, points_possible: 6 },
    { position: 1, state: 'ended', outcome: 'missed', points_scored: 3, points_possible: 3 },
    { position: 2, state: 'ended', outcome: 'timeout', points_scored: 0, points_possible: 3 },
  ],
};

function PathProbe() {
  return <div data-testid="path-probe">{useLocation().pathname}</div>;
}

const startPuzzles = vi.fn();
const startBlunderCheck = vi.fn();
const startThreatCheck = vi.fn();

function renderEndScreen(onDone: () => void = () => undefined, result: ThreatSessionResult = RESULT): void {
  render(
    <TrainTodayActionsContext.Provider value={{ startPuzzles, startBlunderCheck, startThreatCheck, startSparring: vi.fn(), openRules: vi.fn() }}>
      <MemoryRouter initialEntries={['/train/threat-check']}>
        <ThreatCheckEndScreen result={result} onDone={onDone} />
        <PathProbe />
      </MemoryRouter>
    </TrainTodayActionsContext.Provider>,
  );
}

/** Progress with Threat Check just finished and the two other modes in the given states. */
function progressWith(puzzles: TrainModeState, blunderCheck: TrainModeState): { data: TrainProgressResponse } {
  return {
    data: {
      ...PHASE_251_PROGRESS_FIELDS,
      modes: {
        puzzles: { ...PUZZLES_MODE, state: puzzles },
        blunder_check: { ...BLUNDER_CHECK_MODE, state: blunderCheck },
        threat_check: { ...THREAT_CHECK_MODE, state: 'done' },
        sparring: SPARRING_MODE_OFF,
      },
    } as TrainProgressResponse,
  };
}

beforeEach(() => {
  window.history.pushState({}, '', '/train/threat-check');
  window.umami = { track } as unknown as typeof window.umami;
});

afterEach(() => {
  cleanup();
  track.mockReset();
  startPuzzles.mockReset();
  startBlunderCheck.mockReset();
  startThreatCheck.mockReset();
  delete window.umami;
  localStorage.clear();
  progressMock.mockReset();
  progressMock.mockReturnValue({ data: undefined });
});

describe('ThreatCheckEndScreen: the score', () => {
  it('shows the server\'s Score % and points on the shared score view', () => {
    renderEndScreen();

    const screenEl = screen.getByTestId('threat-check-end');
    expect(screenEl.querySelector('[data-testid="train-score-screen"]')).not.toBeNull();
    // The ring counts up from 0, so the final value is read from its label.
    expect(screen.getByTestId('train-score-badge').getAttribute('aria-label')).toBe('75%');
    expect(screen.getByTestId('train-score-total').textContent).toBe('Points: 9/12');
  });

  it('sums the sequences up by outcome and leaves empty outcomes out', () => {
    renderEndScreen();

    expect(screen.getByTestId('threat-check-end-sequences').textContent).toBe('Sequences: 3');
    expect(screen.getByTestId('threat-check-end-cleared').textContent).toBe('No mistake: 1');
    expect(screen.getByTestId('threat-check-end-ended').textContent).toBe('Missed threat: 1 · Out of time: 1');
  });

  it('drops a summary line that has nothing to count', () => {
    renderEndScreen(undefined, {
      ...RESULT,
      windows: [{ position: 0, state: 'ended', outcome: 'cleared', points_scored: 6, points_possible: 6 }],
    });

    expect(screen.getByTestId('threat-check-end-cleared').textContent).toBe('No mistake: 1');
    expect(screen.queryByTestId('threat-check-end-ended')).toBeNull();
  });

  it('offers no second session: a day holds one (D-15)', () => {
    renderEndScreen();

    expect(screen.queryByTestId('threat-check-btn-again')).toBeNull();
    expect(screen.getByTestId('threat-check-end').textContent).not.toContain('another session');
  });

  it('Done calls onDone and does not navigate by itself', () => {
    const onDone = vi.fn();
    renderEndScreen(onDone);

    fireEvent.click(screen.getByTestId('btn-train-done'));
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId('path-probe').textContent).toBe('/train/threat-check');
  });
});

describe('ThreatCheckEndScreen: the leaderboard link (D-27)', () => {
  it('stores the Threat Check mode and opens the leaderboard tab', () => {
    renderEndScreen();

    const link = screen.getByTestId('btn-threat-check-leaderboard');
    expect(link.textContent).toBe('See the leaderboard');
    fireEvent.click(link);
    expect(localStorage.getItem(LEADERBOARD_MODE_STORAGE_KEY)).toBe('threat_check');
    expect(screen.getByTestId('path-probe').textContent).toBe('/train/leaderboard');
  });

  it('sends one nav-click with its own source, as an event call not a data attribute', () => {
    renderEndScreen();

    const link = screen.getByTestId('btn-threat-check-leaderboard');
    expect(link.getAttribute(UMAMI_ATTRIBUTE)).toBeNull();
    fireEvent.click(link);
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('nav-click', {
      page: 'train',
      target: 'train',
      value: 'threat-check-score-screen',
    });
  });
});

describe('ThreatCheckEndScreen: the hand-off to the next owed mode (D-27)', () => {
  it.each<TrainModeState>(['pending', 'in_progress'])(
    'offers the puzzles first while they are %s, whatever Blunder Check owes',
    (state) => {
      progressMock.mockReturnValue(progressWith(state, 'pending'));
      renderEndScreen();

      const button = screen.getByTestId('btn-train-continue-puzzles');
      expect(button.textContent).toBe('Continue with Puzzles');
      expect(screen.queryByTestId('btn-train-continue-blunder-check')).toBeNull();
      fireEvent.click(button);
      expect(startPuzzles).toHaveBeenCalledTimes(1);
      expect(startBlunderCheck).not.toHaveBeenCalled();
    },
  );

  it.each<TrainModeState>(['done', 'off'])(
    'offers Blunder Check when the puzzles are %s and it is still owed',
    (state) => {
      progressMock.mockReturnValue(progressWith(state, 'in_progress'));
      renderEndScreen();

      const button = screen.getByTestId('btn-train-continue-blunder-check');
      expect(button.textContent).toBe('Continue with Blunder Check');
      fireEvent.click(button);
      expect(startBlunderCheck).toHaveBeenCalledTimes(1);
      expect(startPuzzles).not.toHaveBeenCalled();
    },
  );

  it('offers nothing once the day is done, and never Threat Check itself', () => {
    progressMock.mockReturnValue(progressWith('done', 'off'));
    renderEndScreen();

    expect(screen.queryByTestId('btn-train-continue-puzzles')).toBeNull();
    expect(screen.queryByTestId('btn-train-continue-blunder-check')).toBeNull();
    expect(screen.queryByTestId('btn-train-continue-threat-check')).toBeNull();
    expect(screen.getByTestId('btn-train-done')).not.toBeNull();
  });

  it('never hands off to itself, also while its own row still reads in progress (a stale cache)', () => {
    const stale = progressWith('done', 'done');
    stale.data.modes.threat_check = { ...THREAT_CHECK_MODE, state: 'in_progress' };
    progressMock.mockReturnValue(stale);
    renderEndScreen();

    expect(screen.queryByTestId('btn-train-continue-threat-check')).toBeNull();
    expect(startThreatCheck).not.toHaveBeenCalled();
  });
});
