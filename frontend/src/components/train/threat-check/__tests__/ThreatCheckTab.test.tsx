// @vitest-environment jsdom
/**
 * ThreatCheckTab (Phase 273): the session host's start and end states. The drill and the solution
 * are not rendered here (a session whose windows have all ended goes straight to its score).
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AxiosError, AxiosHeaders } from 'axios';
import { NO_SUPPLY_DETAIL } from '@/hooks/useThreatCheckSession';
import type { ThreatCheckSessionResponse, ThreatSessionResult } from '@/types/threatCheck';

const api = vi.hoisted(() => ({
  getOpenSession: vi.fn(),
  startSession: vi.fn(),
  finishSession: vi.fn(),
}));
vi.mock('@/api/client', () => ({ threatCheckApi: api }));
vi.mock('@/lib/sounds', () => ({ unlockAudio: vi.fn() }));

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
      <ThreatCheckTab onImmersiveChange={() => undefined} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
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
    const again = await screen.findByTestId('threat-check-btn-again');

    // The next session is still being prepared: the start answers 409.
    api.startSession.mockRejectedValueOnce(noSupplyError());
    fireEvent.click(again);

    expect(await screen.findByTestId('threat-check-no-supply')).toBeTruthy();
    expect(screen.queryByTestId('threat-check-end')).toBeNull();
    expect(screen.getByTestId('threat-check-btn-start').textContent).toBe('Start');
  });
});
