/**
 * useFinishedSparringGame: stores a Sparring game when it ends and reads its score.
 *
 * The store request also closes the game on the server (D-17), after which no answer scores any
 * more. So the last move goes first: the store waits for it, a bounded time. The finished game is
 * already in the offline queue at that point (`finalizeGame`), so leaving during the wait or a
 * failed request loses nothing; the next visit of Sparring or the bots page sends it.
 */

import { useCallback, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router';
import { useQueryClient } from '@tanstack/react-query';
import { BOT_PERSONA_WINS_QUERY_KEY } from '@/hooks/useBotPersonaWins';
import type { BotGameSettings, UseBotGameState } from '@/hooks/useBotGame';
import { useTier1EnqueueForGame } from '@/hooks/useEnqueueGame';
import { useSparringSummary } from '@/hooks/useSparring';
import { toStoreRequest, useStoreBotGame } from '@/hooks/useStoreBotGame';
import { TRAIN_LEADERBOARD_QUERY_KEY } from '@/hooks/useTrainLeaderboard';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';
import { ROUTINE_FROM_PLY } from '@/generated/sparring';
import {
  buildAnalysisLineUrl,
  buildGameAnalysisUrl,
  buildTrainPuzzleAnalysisUrl,
} from '@/lib/analysisUrl';
import { isStorableBotGame } from '@/lib/botGamePgn';
import { removePendingStore } from '@/lib/botPendingStore';
import type { MoverColor } from '@/lib/liveFlaw';
import type { SparringSummaryResponse } from '@/types/sparring';

/** How long the end of the game waits for the last move's request. */
export const LAST_MOVE_WAIT_MS = 3_000;

/**
 * `saving`: on its way. `offline`: stored on the device, sent later. `none`: too short to be
 * stored (FLAWCHESS-64, both sides have to move), so it has no score.
 */
export type SparringScore =
  | { status: 'saving' }
  | { status: 'offline' }
  | { status: 'none' }
  | { status: 'failed' }
  | { status: 'ready'; summary: SparringSummaryResponse };

export interface FinishedSparringGame {
  score: SparringScore;
  isStored: boolean;
  analyzeBusy: boolean;
  analyze: () => void;
}

/** The stored game, opened where the questions began: the threats show from there on. */
function sparringAnalysisUrl(gameId: number, plyCount: number, userColor: MoverColor): string {
  const firstTurn = ROUTINE_FROM_PLY + (userColor === 'white' ? 0 : 1);
  return plyCount < firstTurn
    ? buildGameAnalysisUrl(gameId)
    : buildTrainPuzzleAnalysisUrl(gameId, firstTurn);
}

export function useFinishedSparringGame(
  game: UseBotGameState,
  settings: BotGameSettings,
  ownerKey: string | null,
  settled: (limitMs: number) => Promise<void>,
): FinishedSparringGame {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const store = useStoreBotGame();
  const { outcome, pgn, gameUuid, moveHistory } = game;
  const isStorable = isStorableBotGame(moveHistory.length);
  const storedForRef = useRef<string | null>(null);
  const { mutate } = store;
  useEffect(() => {
    if (outcome === null || pgn === null || !isStorable) return;
    if (storedForRef.current === gameUuid) return;
    storedForRef.current = gameUuid;
    const request = toStoreRequest({ gameUuid, pgn, settings, enqueuedAt: Date.now() });
    void settled(LAST_MOVE_WAIT_MS).then(() =>
      mutate(request, {
        onSuccess: () => {
          removePendingStore(ownerKey, gameUuid);
          for (const queryKey of [
            BOT_PERSONA_WINS_QUERY_KEY,
            TRAIN_PROGRESS_QUERY_KEY,
            TRAIN_LEADERBOARD_QUERY_KEY,
          ]) {
            void queryClient.invalidateQueries({ queryKey });
          }
        },
      }),
    );
  }, [outcome, pgn, gameUuid, isStorable, settings, ownerKey, settled, mutate, queryClient]);

  const summary = useSparringSummary(gameUuid, store.isSuccess);
  const enqueueTier1 = useTier1EnqueueForGame();
  const gameId = store.data?.game_id ?? null;
  const analyze = useCallback((): void => {
    if (gameId === null) {
      void navigate(buildAnalysisLineUrl(moveHistory, settings.userColor));
      return;
    }
    // onSettled: a failed enqueue still opens the game (as on the bots page).
    enqueueTier1.mutate(gameId, {
      onSettled: () => void navigate(sparringAnalysisUrl(gameId, moveHistory.length, settings.userColor)),
    });
  }, [gameId, enqueueTier1, navigate, moveHistory, settings.userColor]);

  let score: SparringScore = { status: 'saving' };
  if (!isStorable) score = { status: 'none' };
  else if (store.isError) score = { status: 'offline' };
  else if (summary.data !== undefined) score = { status: 'ready', summary: summary.data };
  else if (summary.isError) score = { status: 'failed' };

  return {
    score,
    isStored: store.isSuccess,
    analyzeBusy: (isStorable && !store.isSuccess && !store.isError) || enqueueTier1.isPending,
    analyze,
  };
}
