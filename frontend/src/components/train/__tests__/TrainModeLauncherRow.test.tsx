// @vitest-environment jsdom
/**
 * TrainModeLauncherRow.test.tsx: one launcher row in the four D-09 states for the three modes
 * (Threat Check since Phase 282).
 * Start / Resume call the page's actions from `TrainTodayActionsContext`; plan 251-10 extends
 * this file for the level step.
 */
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { TrainModeLauncherRow } from '@/components/train/TrainModeLauncherRow';
import type { TrainLauncherMode } from '@/components/train/TrainModeLauncherRow';
import { TrainTodayActionsContext } from '@/components/train/trainTodayActions';
import {
  BLUNDER_CHECK_MODE,
  PUZZLES_MODE,
  SPARRING_MODE,
  THREAT_CHECK_MODE,
} from '@/components/train/__tests__/trainProgressFixtures';
import type { TrainModeProgress } from '@/types/train';

const startPuzzles = vi.fn();
const startBlunderCheck = vi.fn();
const startThreatCheck = vi.fn();
const startSparring = vi.fn();
const START_ACTIONS = {
  puzzles: startPuzzles,
  blunder_check: startBlunderCheck,
  threat_check: startThreatCheck,
  sparring: startSparring,
} as const;
const BASE_PROGRESS: Record<TrainLauncherMode, TrainModeProgress> = {
  puzzles: PUZZLES_MODE,
  blunder_check: BLUNDER_CHECK_MODE,
  threat_check: THREAT_CHECK_MODE,
  sparring: SPARRING_MODE,
};

afterEach(() => {
  cleanup();
  startPuzzles.mockReset();
  startBlunderCheck.mockReset();
  startThreatCheck.mockReset();
  startSparring.mockReset();
});

function Wrapper({ children }: { children: ReactNode }): ReactNode {
  return (
    <TrainTodayActionsContext.Provider
      value={{ startPuzzles, startBlunderCheck, startThreatCheck, startSparring, openRules: vi.fn() }}
    >
      {children}
    </TrainTodayActionsContext.Provider>
  );
}

function renderRow(
  mode: TrainLauncherMode,
  progress: Partial<TrainModeProgress>,
  extra: Partial<Parameters<typeof TrainModeLauncherRow>[0]> = {},
): void {
  const base = BASE_PROGRESS[mode];
  render(
    <TrainModeLauncherRow mode={mode} progress={{ ...base, ...progress }} pointsToday={0} {...extra} />,
    { wrapper: Wrapper },
  );
}

const MODES: ReadonlyArray<{
  mode: TrainLauncherMode;
  slug: string;
  startId: string;
  resumeId: string;
}> = [
  {
    mode: 'puzzles',
    slug: 'puzzles',
    startId: 'btn-train-start',
    resumeId: 'btn-train-resume',
  },
  {
    mode: 'blunder_check',
    slug: 'blunder-check',
    startId: 'btn-train-blunder-check-start',
    resumeId: 'btn-train-blunder-check-start',
  },
  {
    mode: 'threat_check',
    slug: 'threat-check',
    startId: 'btn-train-threat-check-start',
    resumeId: 'btn-train-threat-check-start',
  },
];

describe.each(MODES)('TrainModeLauncherRow: $mode', ({ mode, slug, startId, resumeId }) => {
  const rowId = `train-launcher-row-${slug}`;

  it('pending: badge with the count, no "N left" line, and a Start button that starts the mode', () => {
    renderRow(mode, { state: 'pending', remaining: 5, pending: 5 });

    expect(screen.getByTestId(rowId).dataset.state).toBe('pending');
    expect(screen.getByTestId(`train-launcher-badge-${slug}`).textContent).toBe('5');
    // Phase 251 UAT: the red badge carries the count, so there is no second line.
    expect(screen.queryByTestId(`train-launcher-status-${slug}`)).toBeNull();
    const button = screen.getByTestId(startId);
    expect(button.textContent).toBe('Start');
    fireEvent.click(button);
    // The mode's own action, and no other mode's.
    for (const [key, action] of Object.entries(START_ACTIONS)) {
      expect(action).toHaveBeenCalledTimes(key === mode ? 1 : 0);
    }
  });

  it('the count badge is red while the day is open and grey once it is complete (282 D-30)', () => {
    renderRow(mode, { state: 'pending', remaining: 5, pending: 5 });
    const due = screen.getByTestId(`train-launcher-badge-${slug}`);
    expect(due.dataset.state).toBe('due');
    expect(due.className).toContain('bg-red-500');
    cleanup();

    renderRow(mode, { state: 'pending', remaining: 5, pending: 5 }, { dayComplete: true });
    const done = screen.getByTestId(`train-launcher-badge-${slug}`);
    expect(done.textContent).toBe('5');
    expect(done.dataset.state).toBe('done');
    expect(done.className).toContain('bg-(--badge-done)');
    // The mode stays playable: Start is still there.
    expect(screen.getByTestId(startId)).not.toBeNull();
  });

  it('pending with nothing counted toward the badge (off a scheduled day): no badge, Start stays', () => {
    renderRow(mode, { state: 'pending', remaining: 5, pending: 0 });

    expect(screen.queryByTestId(`train-launcher-badge-${slug}`)).toBeNull();
    expect(screen.getByTestId(startId)).not.toBeNull();
  });

  it('in progress: badge with the remaining count and a Resume button', () => {
    renderRow(mode, { state: 'in_progress', remaining: 3, pending: 0 });

    expect(screen.getByTestId(`train-launcher-badge-${slug}`).textContent).toBe('3');
    expect(screen.queryByTestId(`train-launcher-status-${slug}`)).toBeNull();
    expect(screen.getByTestId(resumeId).textContent).toBe('Resume');
  });

  it('done: checkmark and "Done today, N points", no badge and no button', () => {
    renderRow(mode, { state: 'done', remaining: 0, pending: 0 }, { pointsToday: 17 });

    expect(screen.getByTestId(rowId).dataset.state).toBe('done');
    expect(screen.getByTestId(`train-launcher-check-${slug}`)).not.toBeNull();
    expect(screen.getByTestId(`train-launcher-done-${slug}`).textContent).toBe('Done today, 17 points');
    expect(screen.queryByTestId(`train-launcher-badge-${slug}`)).toBeNull();
    expect(screen.queryByTestId(startId)).toBeNull();
    expect(screen.queryByTestId(resumeId)).toBeNull();
  });

  it('done with a game left: a failed Start says so in place of the points', () => {
    renderRow('sparring', { state: 'done', remaining: 0 }, { startError: true, override: { action: 'start', status: null } });
    expect(screen.getByTestId('train-launcher-status-sparring').textContent).toBe("Couldn't start. Please try again.");
    expect(screen.queryByTestId('train-launcher-done-sparring')).toBeNull();
  });

  it('done with nothing to start: an older failed Start is not shown', () => {
    renderRow('blunder_check', { state: 'done', remaining: 0 }, { startError: true });
    expect(screen.getByTestId('train-launcher-done-blunder-check').textContent).toContain('Done today');
    expect(screen.queryByTestId('train-launcher-status-blunder-check')).toBeNull();
  });

  it('off: muted row saying Off with no Start, and no Turn on button without a handler', () => {
    renderRow(mode, { state: 'off', size: 0, remaining: 0, pending: 0 });

    expect(screen.getByTestId(rowId).dataset.state).toBe('off');
    expect(screen.getByTestId(`train-launcher-status-${slug}`).textContent).toBe('Off');
    expect(screen.queryByTestId(`train-launcher-badge-${slug}`)).toBeNull();
    expect(screen.queryByTestId(startId)).toBeNull();
    expect(screen.queryByTestId(`btn-train-launcher-turn-on-${slug}`)).toBeNull();
  });

  it('off: the Turn on button calls the handler with the mode', () => {
    const onTurnOn = vi.fn();
    renderRow(mode, { state: 'off', size: 0, remaining: 0, pending: 0 }, { onTurnOn });

    fireEvent.click(screen.getByTestId(`btn-train-launcher-turn-on-${slug}`));
    expect(onTurnOn).toHaveBeenCalledWith(mode);
  });

  it('disabled: Start is disabled', () => {
    renderRow(mode, { state: 'pending', remaining: 2, pending: 2 }, { disabled: true });

    expect(screen.getByTestId(startId).hasAttribute('disabled')).toBe(true);
  });

  it('nothing left in a pending row says so (no badge to carry it)', () => {
    renderRow(mode, { state: 'pending', remaining: 0, pending: 0 });

    expect(screen.getByTestId(`train-launcher-status-${slug}`).textContent).toBe('Nothing waiting');
  });
});

describe('TrainModeLauncherRow: puzzles route dot', () => {
  it('puts the route dot inside the puzzles Start button when asked', () => {
    renderRow('puzzles', { state: 'pending', remaining: 4, pending: 4 }, { showRouteDot: true });

    expect(screen.getByTestId('btn-train-start').querySelector('[data-testid="train-start-notification-dot"]')).not.toBeNull();
  });

  it('renders no dot by default', () => {
    renderRow('puzzles', { state: 'pending', remaining: 4, pending: 4 });
    expect(screen.queryByTestId('train-start-notification-dot')).toBeNull();
    cleanup();

    renderRow('threat_check', { state: 'pending', remaining: 3, pending: 3 });
    expect(screen.queryByTestId('train-threat-check-start-notification-dot')).toBeNull();
  });
});

describe('TrainModeLauncherRow: Threat Check route dot (Phase 282 D-27)', () => {
  it('puts its own dot inside the Threat Check Start, and inside Resume', () => {
    renderRow('threat_check', { state: 'pending', remaining: 3, pending: 3 }, { showRouteDot: true });
    expect(
      screen
        .getByTestId('btn-train-threat-check-start')
        .querySelector('[data-testid="train-threat-check-start-notification-dot"]'),
    ).not.toBeNull();
    // Not the puzzles step's dot: each step has its own testid.
    expect(screen.queryByTestId('train-start-notification-dot')).toBeNull();
    cleanup();

    renderRow('threat_check', { state: 'in_progress', remaining: 2, pending: 2 }, { showRouteDot: true });
    expect(screen.getByTestId('btn-train-threat-check-start').textContent).toContain('Resume');
    expect(screen.getByTestId('train-threat-check-start-notification-dot')).not.toBeNull();
  });

  it('shows no dot on a done or an off row: there is no Start to point at', () => {
    renderRow('threat_check', { state: 'done', remaining: 0, pending: 0 }, { showRouteDot: true });
    expect(screen.queryByTestId('train-threat-check-start-notification-dot')).toBeNull();
    cleanup();

    renderRow('threat_check', { state: 'off', size: 0, remaining: 0, pending: 0 }, { showRouteDot: true });
    expect(screen.queryByTestId('train-threat-check-start-notification-dot')).toBeNull();
  });
});

describe('Blunder Check pitch (Phase 251 UAT)', () => {
  it('is no longer on the row: it moved into the dismissable launch notice', () => {
    renderRow('blunder_check', { state: 'pending', first_session_done: false });
    expect(screen.queryByTestId('train-launcher-pitch-blunder-check')).toBeNull();
  });
});

describe('TrainModeLauncherRow: a Sparring game in progress', () => {
  const resume = { action: 'resume', status: 'Game in progress' } as const;

  it('can be resumed after the mode was switched off', () => {
    renderRow('sparring', { state: 'off' }, { override: resume, onTurnOn: vi.fn() });
    expect(screen.getByTestId('train-launcher-row-sparring').textContent).toContain('Game in progress');
    fireEvent.click(screen.getByTestId('btn-train-sparring-start'));
    expect(startSparring).toHaveBeenCalledTimes(1);
  });

  it('without one the switched-off mode offers only to turn it on', () => {
    renderRow('sparring', { state: 'off' }, { override: { action: null, status: 'No games left today' }, onTurnOn: vi.fn() });
    expect(screen.getByTestId('btn-train-launcher-turn-on-sparring')).toBeTruthy();
    expect(screen.queryByText('No games left today')).toBeNull();
  });
});
