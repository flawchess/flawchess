// @vitest-environment jsdom
/**
 * ThreatCheckTab (Phase 273): the session host's start and end states, and which screen a resume
 * or a reload lands on (Phase 282 D-23). The drill and the solution are stubs here.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AxiosError, AxiosHeaders } from 'axios';
import { TooltipProvider } from '@/components/ui/tooltip';
import { NO_SUPPLY_DETAIL } from '@/hooks/useThreatCheckSession';
import {
  readThreatSolutionMarker,
  saveThreatSolutionMarker,
  unseenSolutionPosition,
} from '@/lib/threatCheckSolutionMarker';
import type { ThreatCheckSessionResponse, ThreatSessionResult, ThreatWindowProgress } from '@/types/threatCheck';

const api = vi.hoisted(() => ({
  getOpenSession: vi.fn(),
  startSession: vi.fn(),
  finishSession: vi.fn(),
  getSolution: vi.fn(),
}));
vi.mock('@/api/client', () => ({ threatCheckApi: api }));
vi.mock('@/lib/sounds', () => ({ unlockAudio: vi.fn() }));
vi.mock('@/components/train/threat-check/ThreatCheckDrill', () => ({
  ThreatCheckDrill: ({ position }: { position: number }) => <div data-testid="drill-stub">{position}</div>,
}));
vi.mock('@/components/train/threat-check/ThreatCheckSolution', () => ({
  ThreatCheckSolution: ({ persona, onNext }: { persona: { id: string }; onNext: () => void }) => (
    <div data-testid="solution-stub" data-persona={persona.id}>
      <button type="button" data-testid="solution-stub-next" onClick={onNext}>
        Next
      </button>
    </div>
  ),
}));

import { ThreatCheckTab } from '../ThreatCheckTab';

const HTTP_CONFLICT = 409;
const SESSION_ID = 7;

/** A session whose one window has ended: the start goes straight to the finish. */
const PLAYED_SESSION: ThreatCheckSessionResponse = {
  session_id: SESSION_ID,
  window_count: 1,
  current_position: null,
  session_points: 3,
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
    windows: [ENDED, { position: 1, state: second, outcome: null, points_scored: 0, points_possible: null }],
  };
}

function noSupplyError(): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError('Conflict', 'ERR_BAD_REQUEST', { headers }, null, {
    status: HTTP_CONFLICT,
    statusText: 'Conflict',
    headers,
    config: { headers },
    data: { detail: NO_SUPPLY_DETAIL },
  });
}

function renderTab(): void {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <ThreatCheckTab onImmersiveChange={() => undefined} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  // The stubbed solution ignores its data; the host only needs the request to resolve.
  api.getSolution.mockResolvedValue({ questions: [] });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  sessionStorage.clear();
});

describe('ThreatCheckTab', () => {
  it('shows the "being prepared" line when Play another session finds no session ready', async () => {
    api.getOpenSession.mockResolvedValue(PLAYED_SESSION);
    api.startSession.mockResolvedValueOnce(PLAYED_SESSION);
    // Finishing closes the session, so the open-session query it refreshes finds none.
    api.finishSession.mockImplementation(() => {
      api.getOpenSession.mockResolvedValue(null);
      return Promise.resolve(RESULT);
    });
    renderTab();

    fireEvent.click(await screen.findByRole('button', { name: 'Resume' }));
    // D-23: the last window's Next was never pressed, so its solution comes first.
    fireEvent.click(await screen.findByTestId('solution-stub-next'));
    const again = await screen.findByTestId('threat-check-btn-again');

    // The next session is still being prepared: the start answers 409.
    api.startSession.mockRejectedValueOnce(noSupplyError());
    fireEvent.click(again);

    expect(await screen.findByTestId('threat-check-no-supply')).toBeTruthy();
    expect(screen.queryByTestId('threat-check-end')).toBeNull();
    expect(screen.getByTestId('threat-check-btn-start').textContent).toBe('Start');
  });

  it('resumes onto the solution of the last ended window when its Next was never pressed', async () => {
    const session = midSession('pending');
    api.getOpenSession.mockResolvedValue(session);
    api.startSession.mockResolvedValueOnce(session);
    renderTab();

    fireEvent.click(await screen.findByRole('button', { name: 'Resume' }));

    expect(await screen.findByTestId('solution-stub')).toBeTruthy();
    expect(api.getSolution).toHaveBeenCalledWith(SESSION_ID, 0);
    expect(screen.queryByTestId('drill-stub')).toBeNull();
    // Next goes on with the window after it and forgets the solution.
    fireEvent.click(screen.getByTestId('solution-stub-next'));
    expect((await screen.findByTestId('drill-stub')).textContent).toBe('1');
    expect(readThreatSolutionMarker()).toBeNull();
  });

  it('resumes onto the next window once it was started', async () => {
    const session = midSession('active');
    api.getOpenSession.mockResolvedValue(session);
    api.startSession.mockResolvedValueOnce(session);
    renderTab();

    fireEvent.click(await screen.findByRole('button', { name: 'Resume' }));

    expect((await screen.findByTestId('drill-stub')).textContent).toBe('1');
    expect(api.getSolution).not.toHaveBeenCalled();
  });

  it('reopens the solution after a reload without a click, with the same host', async () => {
    api.getOpenSession.mockResolvedValue(midSession('pending'));
    saveThreatSolutionMarker({ sessionId: SESSION_ID, position: 0, personaId: 'wall-800' });
    renderTab();

    const solution = await screen.findByTestId('solution-stub');
    expect(solution.getAttribute('data-persona')).toBe('wall-800');
    expect(api.getSolution).toHaveBeenCalledWith(SESSION_ID, 0);
    // A read, not a start: the open session was already loaded.
    expect(api.startSession).not.toHaveBeenCalled();
    expect(readThreatSolutionMarker()).toEqual({ sessionId: SESSION_ID, position: 0, personaId: 'wall-800' });
  });

  it('drops a marker that no longer names the solution to resume onto', async () => {
    // The session went on (window 1 was started on another device) since the marker was written.
    api.getOpenSession.mockResolvedValue(midSession('active'));
    saveThreatSolutionMarker({ sessionId: SESSION_ID, position: 0, personaId: 'wall-800' });
    renderTab();

    expect(await screen.findByRole('button', { name: 'Resume' })).toBeTruthy();
    await waitFor(() => expect(readThreatSolutionMarker()).toBeNull());
    expect(screen.queryByTestId('solution-stub')).toBeNull();
    expect(api.getSolution).not.toHaveBeenCalled();
  });

  it('drops the marker of another session', async () => {
    api.getOpenSession.mockResolvedValue(null);
    saveThreatSolutionMarker({ sessionId: SESSION_ID, position: 0, personaId: 'wall-800' });
    renderTab();

    expect(await screen.findByRole('button', { name: 'Start' })).toBeTruthy();
    await waitFor(() => expect(readThreatSolutionMarker()).toBeNull());
  });
});

describe('unseenSolutionPosition', () => {
  it('is null for a session whose first window is still to play', () => {
    const fresh: ThreatCheckSessionResponse = {
      ...midSession('pending'),
      current_position: 0,
      windows: [{ ...ENDED, state: 'pending', outcome: null, points_possible: null }],
    };
    expect(unseenSolutionPosition(fresh)).toBeNull();
  });

  it('is the last ended window while the next one is pending', () => {
    expect(unseenSolutionPosition(midSession('pending'))).toBe(0);
    expect(unseenSolutionPosition(midSession('active'))).toBeNull();
  });

  it('is the last window of a session that was never finished', () => {
    expect(unseenSolutionPosition(PLAYED_SESSION)).toBe(0);
  });
});
