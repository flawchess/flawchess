/**
 * useSendFinishedGames: sends the finished bot games that could not be stored when they ended, from
 * the Train page (Phase 288). One of them may be a Sparring game, which counts to its day.
 *
 * Bug fix (Phase 288 review): only Sparring's own route sent them. When the day's last game ended
 * offline, its card had no button left, so nothing led there and the day stayed open.
 */

import { useCallback, useEffect, useRef } from 'react';
import { useIsMutating, useQueryClient } from '@tanstack/react-query';
import { SPARRING_BELTS_QUERY_KEY } from '@/hooks/useSparringBelts';
import { useDrainPendingStore } from '@/hooks/useStoreBotGame';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';
import { listPendingStore } from '@/lib/botPendingStore';

/** The store request of a Sparring game that has just ended, its wait for the last move included.
 * The queue waits for it: storing closes the game, so the last move has to go first. */
export const SPARRING_STORE_KEY = ['sparring', 'store'] as const;

/** Tries on the first visit, whenever Today comes on screen, and when the connection is back. */
export function useSendFinishedGames(ownerKey: string | null, isToday: boolean): void {
  const queryClient = useQueryClient();
  const { drain } = useDrainPendingStore(ownerKey);
  const isStoring = useIsMutating({ mutationKey: SPARRING_STORE_KEY }) > 0;
  const isSendingRef = useRef(false);

  const send = useCallback((): void => {
    if (ownerKey === null || isStoring || isSendingRef.current) return;
    if (listPendingStore(ownerKey).length === 0) return;
    isSendingRef.current = true;
    void drain().then(() => {
      isSendingRef.current = false;
      void queryClient.invalidateQueries({ queryKey: TRAIN_PROGRESS_QUERY_KEY });
      // A win among them may have earned one, and this page has read them already.
      void queryClient.invalidateQueries({ queryKey: SPARRING_BELTS_QUERY_KEY });
    });
  }, [ownerKey, isStoring, drain, queryClient]);

  useEffect(() => {
    send();
    window.addEventListener('online', send);
    return () => window.removeEventListener('online', send);
  }, [send, isToday]);
}
