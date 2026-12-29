// @vitest-environment jsdom
/**
 * useSendFinishedGames: a game that could not be stored when it ended goes out on load, on a page
 * change, when the connection is back, and again and again while it waits, but never next to the game's
 * own store request, which waits for the last move (Phase 288 review).
 */
import type { ReactNode } from 'react';
import { act, cleanup, renderHook } from '@testing-library/react';
import { QueryClient, QueryClientProvider, useMutation } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { botsApi } from '@/api/client';
import {
  RESEND_FIRST_DELAY_MS,
  RESEND_MAX_DELAY_MS,
  useSendFinishedGames,
} from '@/hooks/useSendFinishedGames';
import { SPARRING_BELTS_QUERY_KEY } from '@/hooks/useSparringBelts';
import { FINISHED_GAME_STORE_KEY } from '@/hooks/useStoreBotGame';
import { TRAIN_LEADERBOARD_QUERY_KEY } from '@/hooks/useTrainLeaderboard';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';
import { enqueuePendingStore, listPendingStore } from '@/lib/botPendingStore';

vi.mock('@/api/client', () => ({ botsApi: { storeGame: vi.fn() } }));

const OWNER = 'trainer@example.com';
const DOWN = new AxiosError('Request failed with status code 502', 'ERR_BAD_RESPONSE');
const queue = (gameUuid: string): void =>
  enqueuePendingStore(OWNER, {
    gameUuid,
    pgn: '1. e4 e5 *',
    settings: { userColor: 'white', botElo: 1200, blend: 0, baseSeconds: 600, incrementSeconds: 0 },
    enqueuedAt: 1,
  });
const calls = (): number => vi.mocked(botsApi.storeGame).mock.calls.length;
const pass = (ms: number): Promise<void> => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

function mount(owner: string | null = OWNER) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  const view = renderHook(
    (props: { pathname: string }) => {
      useSendFinishedGames(owner, props.pathname);
      return useMutation({ mutationKey: FINISHED_GAME_STORE_KEY, mutationFn: (done: Promise<void>) => done });
    },
    {
      initialProps: { pathname: '/train/sparring' },
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    },
  );
  return { ...view, invalidate };
}

beforeEach(() => {
  vi.useFakeTimers();
  localStorage.clear();
  vi.mocked(botsApi.storeGame).mockReset().mockResolvedValue({ game_id: 7, created: true });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it('sends the queue on load and refreshes the day, the leaderboard and the belts', async () => {
  queue('uuid-1');
  const { invalidate } = mount();
  await pass(0);
  expect(listPendingStore(OWNER)).toEqual([]);
  for (const queryKey of [TRAIN_PROGRESS_QUERY_KEY, TRAIN_LEADERBOARD_QUERY_KEY, SPARRING_BELTS_QUERY_KEY]) {
    expect(invalidate).toHaveBeenCalledWith({ queryKey });
  }
  await pass(RESEND_MAX_DELAY_MS);
  expect(calls()).toBe(1);
});

it('keeps trying on its own after a deploy blocked the store, without a visit to Train or Bots', async () => {
  queue('uuid-1');
  vi.mocked(botsApi.storeGame).mockRejectedValue(DOWN);
  const { invalidate } = mount();
  await pass(0);
  expect(calls()).toBe(1);
  expect(invalidate).not.toHaveBeenCalled();
  vi.mocked(botsApi.storeGame).mockResolvedValue({ game_id: 7, created: true });
  await pass(RESEND_FIRST_DELAY_MS);
  expect(listPendingStore(OWNER)).toEqual([]);
});

it('waits longer after each failed try, up to the maximum', async () => {
  queue('uuid-1');
  vi.mocked(botsApi.storeGame).mockRejectedValue(DOWN);
  mount();
  await pass(0);
  await pass(RESEND_FIRST_DELAY_MS);
  expect(calls()).toBe(2);
  await pass(RESEND_FIRST_DELAY_MS);
  expect(calls()).toBe(2);
  await pass(RESEND_FIRST_DELAY_MS);
  expect(calls()).toBe(3);
  await pass(RESEND_MAX_DELAY_MS * 3);
  const settled = calls();
  await pass(RESEND_MAX_DELAY_MS);
  expect(calls()).toBe(settled + 1);
});

it('tries at once on a page change and when the connection is back, with one timer left', async () => {
  queue('uuid-1');
  vi.mocked(botsApi.storeGame).mockRejectedValue(DOWN);
  const { rerender } = mount();
  await pass(0);
  rerender({ pathname: '/analysis' });
  await pass(0);
  expect(calls()).toBe(2);
  window.dispatchEvent(new Event('online'));
  await pass(0);
  expect(calls()).toBe(3);
  await pass(RESEND_FIRST_DELAY_MS * 2);
  expect(calls()).toBe(4);
});

it('waits while the finished game is on its way itself, then takes over when that failed', async () => {
  const { result, rerender } = mount();
  let fail: () => void = () => {};
  act(() => result.current.mutate(new Promise((_, reject) => (fail = () => reject(DOWN)))));
  await pass(0);
  queue('uuid-1');
  rerender({ pathname: '/analysis' });
  await pass(RESEND_FIRST_DELAY_MS);
  expect(calls()).toBe(0);
  fail();
  await pass(0);
  expect(calls()).toBe(1);
  expect(listPendingStore(OWNER)).toEqual([]);
});

it('sends nothing before the player is known', async () => {
  queue('uuid-1');
  mount(null);
  await pass(RESEND_FIRST_DELAY_MS);
  expect(calls()).toBe(0);
});
