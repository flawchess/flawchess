import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  HEALTH_TIMEOUT_MS,
  dismissOutageNotice,
  isApiOutageNoticeVisible,
  isGatewayStatus,
  OUTAGE_NOTICE_DELAY_MS,
  OUTAGE_POLL_INTERVAL_MS,
  reportGatewayError,
  subscribeToApiOutage,
  subscribeToApiRecovery,
} from '@/lib/apiOutage';
import { queryClient } from '@/lib/queryClient';

/** Enough polls to pass the notice delay. */
const LONG_OUTAGE_MS = OUTAGE_NOTICE_DELAY_MS + OUTAGE_POLL_INTERVAL_MS;

let healthStatus: number | 'network error' | 'no answer';
const fetchMock = vi.fn(async (_url: string, init: RequestInit) => {
  if (healthStatus === 'no answer') {
    await new Promise((_resolve, reject) => init.signal?.addEventListener('abort', reject));
  }
  if (healthStatus === 'network error') throw new TypeError('Failed to fetch');
  return new Response(null, { status: healthStatus as number });
});

describe('apiOutage', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    fetchMock.mockClear();
    vi.stubGlobal('fetch', fetchMock);
    vi.spyOn(queryClient, 'invalidateQueries').mockResolvedValue();
  });

  afterEach(async () => {
    // End a watch that a failing test left behind: the module state is shared.
    healthStatus = 200;
    await vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS + HEALTH_TIMEOUT_MS);
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('ignores a single 503 of an endpoint while the API itself is healthy', async () => {
    healthStatus = 200;
    reportGatewayError();
    await vi.advanceTimersByTimeAsync(LONG_OUTAGE_MS);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith('/api/health', expect.objectContaining({ cache: 'no-store' }));
    expect(isApiOutageNoticeVisible()).toBe(false);
    expect(queryClient.invalidateQueries).not.toHaveBeenCalled();
  });

  it('shows no notice for a normal restart, but loads the failed data again', async () => {
    healthStatus = 502;
    reportGatewayError();
    // The longest run of 502s seen in a normal deploy: 17 s.
    await vi.advanceTimersByTimeAsync(20_000);
    expect(isApiOutageNoticeVisible()).toBe(false);
    healthStatus = 200;
    await vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS);
    expect(isApiOutageNoticeVisible()).toBe(false);
    expect(queryClient.invalidateQueries).toHaveBeenCalledTimes(1);
  });

  it.each([502, 503, 504, 521, 'network error', 'no answer'] as const)(
    'shows the notice during a long outage (%s) and removes it when the API is back',
    async (status) => {
      const listener = vi.fn();
      const unsubscribe = subscribeToApiOutage(listener);
      healthStatus = status;
      reportGatewayError();
      await vi.advanceTimersByTimeAsync(LONG_OUTAGE_MS + HEALTH_TIMEOUT_MS);
      expect(isApiOutageNoticeVisible()).toBe(true);
      expect(listener).toHaveBeenCalledTimes(1);
      expect(queryClient.invalidateQueries).not.toHaveBeenCalled();

      healthStatus = 200;
      await vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS + HEALTH_TIMEOUT_MS);
      expect(isApiOutageNoticeVisible()).toBe(false);
      expect(listener).toHaveBeenCalledTimes(2);
      expect(queryClient.invalidateQueries).toHaveBeenCalledTimes(1);
      unsubscribe();
    },
  );

  it('does not count the time a phone slept towards the notice', async () => {
    healthStatus = 502;
    reportGatewayError();
    await vi.advanceTimersByTimeAsync(0);
    // Timers stand still during sleep, the clock does not.
    vi.setSystemTime(Date.now() + 10 * 60_000);
    await vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(isApiOutageNoticeVisible()).toBe(false);
  });

  it('keeps watching when a deploy replaces Caddy and Cloudflare answers 521 in between', async () => {
    healthStatus = 502;
    reportGatewayError();
    await vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS);
    healthStatus = 521;
    await vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS);
    expect(queryClient.invalidateQueries).not.toHaveBeenCalled();
    healthStatus = 502;
    await vi.advanceTimersByTimeAsync(LONG_OUTAGE_MS);
    expect(isApiOutageNoticeVisible()).toBe(true);
  });

  it('refetches what failed and leaves healthy data alone', async () => {
    vi.mocked(queryClient.invalidateQueries).mockRestore();
    await queryClient.prefetchQuery({ queryKey: ['healthy'], queryFn: () => 'data' });
    await queryClient.prefetchQuery({
      queryKey: ['failed'],
      queryFn: () => Promise.reject(new Error('502')),
      retry: false,
    });
    healthStatus = 502;
    reportGatewayError();
    await vi.advanceTimersByTimeAsync(0);
    healthStatus = 200;
    await vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS);
    expect(queryClient.getQueryState(['healthy'])?.isInvalidated).toBe(false);
    expect(queryClient.getQueryState(['failed'])?.isInvalidated).toBe(true);
    queryClient.clear();
  });

  it('knows the statuses of Caddy and of Cloudflare', () => {
    expect([502, 503, 504, 520, 521, 522, 530].every(isGatewayStatus)).toBe(true);
    expect([200, 401, 404, 429, 500, 501, 505, 519, 531].some(isGatewayStatus)).toBe(false);
  });

  it('tells a page about the recovery, once per outage and not without one', async () => {
    const onRecovered = vi.fn();
    const unsubscribe = subscribeToApiRecovery(onRecovered);
    healthStatus = 200;
    reportGatewayError();
    await vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS);
    expect(onRecovered).not.toHaveBeenCalled();

    healthStatus = 502;
    reportGatewayError();
    await vi.advanceTimersByTimeAsync(LONG_OUTAGE_MS);
    healthStatus = 200;
    await vi.advanceTimersByTimeAsync(LONG_OUTAGE_MS);
    expect(onRecovered).toHaveBeenCalledTimes(1);
    unsubscribe();
  });

  it('stays closed for the rest of the outage, and shows again in the next one', async () => {
    healthStatus = 502;
    reportGatewayError();
    await vi.advanceTimersByTimeAsync(LONG_OUTAGE_MS);
    dismissOutageNotice();
    await vi.advanceTimersByTimeAsync(LONG_OUTAGE_MS);
    expect(isApiOutageNoticeVisible()).toBe(false);
    healthStatus = 200;
    await vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS);

    healthStatus = 502;
    reportGatewayError();
    await vi.advanceTimersByTimeAsync(LONG_OUTAGE_MS);
    expect(isApiOutageNoticeVisible()).toBe(true);
  });

  it('runs one watch however many requests fail, and can watch again later', async () => {
    healthStatus = 502;
    reportGatewayError();
    reportGatewayError();
    reportGatewayError();
    await vi.advanceTimersByTimeAsync(0);
    expect(fetchMock).toHaveBeenCalledTimes(1);

    healthStatus = 200;
    await vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    reportGatewayError();
    await vi.advanceTimersByTimeAsync(0);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});
