// @vitest-environment jsdom
/**
 * useThreatCheckSession.test.ts: what the drill does refreshes the shared train progress query,
 * so the Today card (Start or Resume, how many are left, done) and the nav badge are right when
 * the trainer leaves the drill before its score (Phase 282 review).
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement } from 'react';
import type { ReactNode } from 'react';

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return {
    ...actual,
    threatCheckApi: {
      ...actual.threatCheckApi,
      getOpenSession: vi.fn().mockResolvedValue(null),
      startWindow: vi.fn().mockResolvedValue({}),
      getSolution: vi.fn().mockResolvedValue({ questions: [] }),
    },
  };
});

import { useThreatCheckSession } from '@/hooks/useThreatCheckSession';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';

afterEach(() => {
  vi.clearAllMocks();
});

function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client }, children);
  const hook = renderHook(() => useThreatCheckSession(), { wrapper });
  const progressReads = (): number =>
    invalidate.mock.calls.filter(
      ([filters]) => JSON.stringify(filters?.queryKey) === JSON.stringify(TRAIN_PROGRESS_QUERY_KEY),
    ).length;
  return { hook, progressReads };
}

describe('useThreatCheckSession progress refresh', () => {
  it('the first window puts the session under way; a later one changes nothing on the card', async () => {
    const { hook, progressReads } = setup();
    await act(async () => {
      await hook.result.current.startWindow.mutateAsync({ sessionId: 1, position: 0 });
    });
    await waitFor(() => expect(progressReads()).toBe(1));
    await act(async () => {
      await hook.result.current.startWindow.mutateAsync({ sessionId: 1, position: 1 });
    });
    expect(progressReads()).toBe(1);
  });

  it('a solution means its window has ended', async () => {
    const { hook, progressReads } = setup();
    await act(async () => {
      await hook.result.current.solution.mutateAsync({ sessionId: 1, position: 2 });
    });
    await waitFor(() => expect(progressReads()).toBe(1));
  });
});
