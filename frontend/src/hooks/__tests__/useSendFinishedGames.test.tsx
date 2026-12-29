// @vitest-environment jsdom
/**
 * useSendFinishedGames: a game that could not be stored when it ended goes out from the Train page,
 * at once and when the connection is back, but never next to the game's own store request, which
 * waits for the last move (Phase 288 review).
 */
import type { ReactNode } from 'react';
import { act, cleanup, renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider, useMutation } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { botsApi } from '@/api/client';
import { SPARRING_STORE_KEY, useSendFinishedGames } from '@/hooks/useSendFinishedGames';
import { SPARRING_BELTS_QUERY_KEY } from '@/hooks/useSparringBelts';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';
import { enqueuePendingStore, listPendingStore } from '@/lib/botPendingStore';

vi.mock('@/api/client', () => ({ botsApi: { storeGame: vi.fn() } }));

const OWNER = 'trainer@example.com';
const OFFLINE = new AxiosError('Network Error', 'ERR_NETWORK');
const queue = (gameUuid: string): void =>
  enqueuePendingStore(OWNER, {
    gameUuid,
    pgn: '1. e4 e5 *',
    settings: { userColor: 'white', botElo: 1200, blend: 0, baseSeconds: 600, incrementSeconds: 0 },
    enqueuedAt: 1,
  });

function mount(isToday = true) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  const view = renderHook(
    (props: { isToday: boolean }) => {
      useSendFinishedGames(OWNER, props.isToday);
      return useMutation({ mutationKey: SPARRING_STORE_KEY, mutationFn: (done: Promise<void>) => done });
    },
    {
      initialProps: { isToday },
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    },
  );
  return { ...view, invalidate };
}

afterEach(cleanup);
beforeEach(() => {
  localStorage.clear();
  vi.mocked(botsApi.storeGame).mockReset().mockResolvedValue({ game_id: 7 } as never);
});

it('sends the queue on the visit and refreshes the day and the belts', async () => {
  queue('uuid-1');
  const { invalidate } = mount();
  await waitFor(() => expect(listPendingStore(OWNER)).toEqual([]));
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: TRAIN_PROGRESS_QUERY_KEY }));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: SPARRING_BELTS_QUERY_KEY });
});

it('tries again when the connection is back and when Today comes on screen', async () => {
  queue('uuid-1');
  vi.mocked(botsApi.storeGame).mockRejectedValue(OFFLINE);
  const { rerender } = mount(false);
  await waitFor(() => expect(botsApi.storeGame).toHaveBeenCalledTimes(1));
  expect(listPendingStore(OWNER)).toHaveLength(1);
  await act(async () => void window.dispatchEvent(new Event('online')));
  expect(botsApi.storeGame).toHaveBeenCalledTimes(2);
  vi.mocked(botsApi.storeGame).mockResolvedValue({ game_id: 7 } as never);
  await act(async () => rerender({ isToday: true }));
  await waitFor(() => expect(listPendingStore(OWNER)).toEqual([]));
});

it('waits while the finished game is on its way itself', async () => {
  const { result, rerender } = mount(false);
  let done: () => void = () => {};
  await act(async () => result.current.mutate(new Promise((resolve) => (done = resolve))));
  queue('uuid-1');
  await act(async () => rerender({ isToday: true }));
  expect(botsApi.storeGame).not.toHaveBeenCalled();
  await act(async () => done());
  await waitFor(() => expect(botsApi.storeGame).toHaveBeenCalledTimes(1));
});
