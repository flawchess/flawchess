// @vitest-environment jsdom
/**
 * ThreatCheckNotice.test.tsx: the Threat Check launch notice (Phase 282 D-19) above the mode
 * cards: shown while the server flag is set, dismissed optimistically, then re-read from the
 * server. It does not react to the older launch notice's flag.
 */
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return {
    ...actual,
    trainApi: {
      ...actual.trainApi,
      getProgress: vi.fn(),
      dismissThreatCheckNotice: vi.fn(),
    },
  };
});

vi.mock('@/lib/analytics', async () => {
  const actual = await vi.importActual<typeof import('@/lib/analytics')>('@/lib/analytics');
  return { ...actual, trackFeature: vi.fn() };
});

import { trainApi } from '@/api/client';
import { trackFeature } from '@/lib/analytics';
import { ThreatCheckNotice } from '@/components/train/ThreatCheckNotice';
import type { TrainProgressResponse } from '@/types/train';
import { PHASE_251_PROGRESS_FIELDS } from '@/components/train/__tests__/trainProgressFixtures';

const READ_LANDS_MS = 50;
const NOTICE_COPY =
  'New: Threat Check. After each opponent move, spot what they threaten and draw it as an arrow. Your streak now needs just one finished mode a day, so pick whichever you like. You can set the amount or turn Threat Check off in its settings.';

const BASE: TrainProgressResponse = {
  session_streak_count: 3,
  shield_level: 5,
  current_week_completed: 1,
  current_week_required: 2,
  streak_reset_notice: false,
  mastered_count: 5,
  parked_count: 2,
  waiting_count: 0,
  pool_state: 'available',
  next_due_date: null,
  badge_visible: false,
  ...PHASE_251_PROGRESS_FIELDS,
};

afterEach(() => {
  cleanup();
  vi.mocked(trainApi.getProgress).mockReset();
  vi.mocked(trainApi.dismissThreatCheckNotice).mockReset();
  vi.mocked(trackFeature).mockReset();
});

async function renderNotice(flag: boolean): Promise<void> {
  vi.mocked(trainApi.getProgress).mockResolvedValue({ ...BASE, threat_check_notice: flag });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  render(<ThreatCheckNotice />, { wrapper: Wrapper });
  await waitFor(() => expect(trainApi.getProgress).toHaveBeenCalled());
}

describe('ThreatCheckNotice (Phase 282 D-19)', () => {
  it('shows the launch sentence while the server reports the notice', async () => {
    await renderNotice(true);

    const notice = await screen.findByTestId('train-threat-check-notice');
    expect(notice.textContent).toContain(NOTICE_COPY);
    expect(
      screen.getByTestId('btn-train-threat-check-notice-dismiss').getAttribute('aria-label'),
    ).toBe('Dismiss');
  });

  it('shows no notice when the server flag is false (new user, guest, expired, dismissed)', async () => {
    await renderNotice(false);

    expect(screen.queryByTestId('train-threat-check-notice')).toBeNull();
  });

  it('dismiss hides the notice at once, tells the server and tracks it', async () => {
    // The server call never settles: the notice must go away optimistically.
    vi.mocked(trainApi.dismissThreatCheckNotice).mockReturnValue(new Promise(() => undefined));
    await renderNotice(true);

    fireEvent.click(await screen.findByTestId('btn-train-threat-check-notice-dismiss'));

    await waitFor(() => expect(screen.queryByTestId('train-threat-check-notice')).toBeNull());
    expect(trainApi.dismissThreatCheckNotice).toHaveBeenCalledTimes(1);
    expect(trackFeature).toHaveBeenCalledWith('action', {
      target: 'train-threat-check-notice-dismiss',
    });
  });

  it('does not show for the Blunder Check notice\'s flag', async () => {
    vi.mocked(trainApi.getProgress).mockResolvedValue({ ...BASE, blunder_check_notice: true });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <ThreatCheckNotice />
      </QueryClientProvider>,
    );
    await waitFor(() => expect(trainApi.getProgress).toHaveBeenCalled());

    expect(screen.queryByTestId('train-threat-check-notice')).toBeNull();
  });

  it('a progress read already on its way cannot bring the dismissed notice back (review finding)', async () => {
    vi.mocked(trainApi.dismissThreatCheckNotice).mockReturnValue(new Promise(() => undefined));
    vi.mocked(trainApi.getProgress).mockResolvedValue({ ...BASE, threat_check_notice: true });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <ThreatCheckNotice />
      </QueryClientProvider>,
    );
    await screen.findByTestId('train-threat-check-notice');
    // A second read (a window focus) is on its way, and still carries the notice.
    let land: (value: TrainProgressResponse) => void = () => undefined;
    vi.mocked(trainApi.getProgress).mockReturnValue(
      new Promise<TrainProgressResponse>((resolve) => {
        land = resolve;
      }),
    );
    void client.invalidateQueries({ queryKey: ['train', 'progress'] });
    await waitFor(() => expect(trainApi.getProgress).toHaveBeenCalledTimes(2));

    fireEvent.click(screen.getByTestId('btn-train-threat-check-notice-dismiss'));
    await waitFor(() => expect(screen.queryByTestId('train-threat-check-notice')).toBeNull());
    await act(async () => {
      land({ ...BASE, threat_check_notice: true });
      // Long enough for the query to hand a landed read to the component.
      await new Promise((resolve) => setTimeout(resolve, READ_LANDS_MS));
    });
    expect(screen.queryByTestId('train-threat-check-notice')).toBeNull();
  });

  it('invalidates the progress query once the dismissal settles', async () => {
    vi.mocked(trainApi.dismissThreatCheckNotice).mockResolvedValue(undefined);
    await renderNotice(true);
    await screen.findByTestId('train-threat-check-notice');
    expect(trainApi.getProgress).toHaveBeenCalledTimes(1);
    vi.mocked(trainApi.getProgress).mockResolvedValue({ ...BASE, threat_check_notice: false });

    fireEvent.click(screen.getByTestId('btn-train-threat-check-notice-dismiss'));

    await waitFor(() => expect(trainApi.getProgress).toHaveBeenCalledTimes(2));
    expect(screen.queryByTestId('train-threat-check-notice')).toBeNull();
  });
});
