/**
 * useSendFinishedGames: sends the finished bot games (regular and Sparring) that could not be stored
 * when they ended. Mounted once, in `ProtectedLayout`, so it is the only sender on every signed-in page.
 *
 * Bug fix (2026-12-29): only the Train and Bots pages sent them, once per visit. A Sparring game that
 * ended during a deploy got a 502, the player went on to the analysis board, and the game stayed on the
 * phone: points on the leaderboard, but no Library game and no belt.
 */

import { useEffect, useRef } from 'react';
import { useIsMutating, useQueryClient } from '@tanstack/react-query';
import { SPARRING_BELTS_QUERY_KEY } from '@/hooks/useSparringBelts';
import { FINISHED_GAME_STORE_KEY, useDrainPendingStore } from '@/hooks/useStoreBotGame';
import { TRAIN_LEADERBOARD_QUERY_KEY } from '@/hooks/useTrainLeaderboard';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';
import { listPendingStore } from '@/lib/botPendingStore';

/** The wait after a failed try. It doubles each time: a deploy is over in seconds, and every failed try
 * is a Sentry event. */
export const RESEND_FIRST_DELAY_MS = 15_000;
export const RESEND_MAX_DELAY_MS = 600_000;

/** A win among the sent games may have earned a belt, and the open page may have read all of these. */
const STALE_AFTER_SEND = [
  TRAIN_PROGRESS_QUERY_KEY,
  TRAIN_LEADERBOARD_QUERY_KEY,
  SPARRING_BELTS_QUERY_KEY,
] as const;

/** Tries at once on load, on every page change (`pathname`), when the connection is back, and after a
 * game's own store request; then again and again while games are left. */
export function useSendFinishedGames(ownerKey: string | null, pathname: string): void {
  const queryClient = useQueryClient();
  const { drain } = useDrainPendingStore(ownerKey);
  // A game that has just ended sends itself, a Sparring game only after its last move has arrived.
  // Sent from here meanwhile, it would be closed and the points of that move lost.
  const isStoring = useIsMutating({ mutationKey: FINISHED_GAME_STORE_KEY }) > 0;
  const isSendingRef = useRef(false);

  useEffect(() => {
    if (ownerKey === null || isStoring) return;
    let isStopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let delay = RESEND_FIRST_DELAY_MS;

    const send = async (): Promise<void> => {
      const waiting = listPendingStore(ownerKey).length;
      if (waiting === 0) return;
      // A try from before a page change may still run. Then this one only sets the next timer.
      if (!isSendingRef.current) {
        isSendingRef.current = true;
        await drain();
        isSendingRef.current = false;
        if (listPendingStore(ownerKey).length < waiting) {
          for (const queryKey of STALE_AFTER_SEND) void queryClient.invalidateQueries({ queryKey });
        }
      }
      if (isStopped || listPendingStore(ownerKey).length === 0) return;
      clearTimeout(timer);
      timer = setTimeout(trySend, delay);
      delay = Math.min(delay * 2, RESEND_MAX_DELAY_MS);
    };
    const trySend = (): void => void send();

    trySend();
    window.addEventListener('online', trySend);
    return () => {
      isStopped = true;
      clearTimeout(timer);
      window.removeEventListener('online', trySend);
    };
  }, [ownerKey, pathname, isStoring, drain, queryClient]);
}
