// @vitest-environment jsdom
/**
 * usePositionThreats (Phase 273 D-68): one request per settled position, never another
 * position's threats, nothing while the setting is off, clocks ignored.
 */
import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider, focusManager, onlineManager } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { threatPositionKey, usePositionThreats } from '@/hooks/analysis/usePositionThreats';

const { getPositionThreats } = vi.hoisted(() => ({ getPositionThreats: vi.fn() }));
vi.mock('@/api/client', () => ({ threatCheckApi: { getPositionThreats } }));
const { captureException } = vi.hoisted(() => ({ captureException: vi.fn() }));
vi.mock('@sentry/react', () => ({ captureException }));

import { queryClient as appQueryClient } from '@/lib/queryClient';

const HANGING = '3r2k1/5ppp/8/8/3N4/7P/5PP1/6K1 w - - 0 1';
const OTHER = '6k1/5ppp/8/8/8/7P/5PP1/6K1 w - - 0 1';
const NONE = { threats: [], smaller: [] };

function wrapper(): (props: { children: ReactNode }) => ReactNode {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

/** The app's own client: its QueryCache handler is the one that reports to Sentry. */
function appWrapper(): (props: { children: ReactNode }) => ReactNode {
  return ({ children }) => <QueryClientProvider client={appQueryClient}>{children}</QueryClientProvider>;
}

function httpError(status: number): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError('Request failed', 'ERR_BAD_RESPONSE', { headers }, null, {
    status,
    statusText: '',
    headers,
    config: { headers },
    data: { detail: 'Engine unavailable' },
  });
}

/** Leave the tab and come back, then drop and regain the connection. */
async function leaveAndReturn(): Promise<void> {
  await act(async () => {
    focusManager.setFocused(false);
    focusManager.setFocused(true);
    onlineManager.setOnline(false);
    onlineManager.setOnline(true);
    await new Promise((resolve) => setTimeout(resolve, 50));
  });
}

afterEach(() => {
  getPositionThreats.mockReset();
  captureException.mockReset();
  appQueryClient.clear();
  focusManager.setFocused(undefined);
});

describe('usePositionThreats', () => {
  it('asks nothing while the setting is off', async () => {
    const { result } = renderHook(() => usePositionThreats(HANGING, false), { wrapper: wrapper() });
    await new Promise((resolve) => setTimeout(resolve, 600));
    expect(getPositionThreats).not.toHaveBeenCalled();
    expect(result.current).toEqual(NONE);
  });

  it('returns the settled position threats, then none the moment the board moves on', async () => {
    getPositionThreats.mockImplementation(async (fen: string) => ({
      fen,
      threats: fen === HANGING ? ['d8d4'] : [],
      smaller: fen === HANGING ? ['d8a8'] : [],
    }));
    const { result, rerender } = renderHook(({ fen }) => usePositionThreats(fen, true), {
      wrapper: wrapper(),
      initialProps: { fen: HANGING },
    });
    await waitFor(() => expect(result.current.threats).toEqual(['d8d4']));
    // D-70: the smaller threats come with the key.
    expect(result.current.smaller).toEqual(['d8a8']);
    expect(getPositionThreats).toHaveBeenCalledTimes(1);

    rerender({ fen: OTHER });
    // Before the new position settles: nothing, not the previous position's arrow.
    expect(result.current).toEqual(NONE);
    await waitFor(() => expect(getPositionThreats).toHaveBeenCalledTimes(2));

    // Back to the first position: cached, no new request.
    rerender({ fen: HANGING });
    await waitFor(() => expect(result.current.threats).toEqual(['d8d4']));
    expect(getPositionThreats).toHaveBeenCalledTimes(2);
  });

  it('keys positions without the move clocks', () => {
    expect(threatPositionKey(HANGING)).toBe(threatPositionKey(HANGING.replace(' 0 1', ' 7 33')));
  });

  // Phase 282 D-24.
  it.each([409, 422, 503])('draws nothing on an expected %i, reports nothing and does not ask again', async (status) => {
    getPositionThreats.mockRejectedValue(httpError(status));
    const { result } = renderHook(() => usePositionThreats(HANGING, true), { wrapper: appWrapper() });
    await waitFor(() => expect(getPositionThreats).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(appQueryClient.getQueryState(['position-threats', threatPositionKey(HANGING)])?.status).toBe('error'),
    );

    await leaveAndReturn();

    expect(result.current).toEqual(NONE);
    expect(captureException).not.toHaveBeenCalled();
    expect(getPositionThreats).toHaveBeenCalledTimes(1);
  });

  it('still reports a failure that is not expected', async () => {
    getPositionThreats.mockRejectedValue(httpError(500));
    renderHook(() => usePositionThreats(HANGING, true), { wrapper: appWrapper() });
    await waitFor(() => expect(captureException).toHaveBeenCalledTimes(1));
  });
});
