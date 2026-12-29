/**
 * useFinishedSparringGame: stores a Sparring game when it ends and reads its score.
 *
 * The store request also closes the game on the server (D-17), after which no answer scores any
 * more. So the last move goes first: the store waits for it, a bounded time. The finished game is
 * already in the offline queue at that point (`finalizeGame`), so leaving during the wait or a
 * failed request loses nothing; the Train page or the bots page sends it (`useSendFinishedGames`).
 * Points of moves that had not arrived by then are lost (D-46).
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import axios from 'axios';
import { botsApi } from '@/api/client';
import { BOT_PERSONA_WINS_QUERY_KEY } from '@/hooks/useBotPersonaWins';
import type { BotGameSettings, UseBotGameState } from '@/hooks/useBotGame';
import { useTier1EnqueueForGame } from '@/hooks/useEnqueueGame';
import { useSparringSummary } from '@/hooks/useSparring';
import { SPARRING_STORE_KEY } from '@/hooks/useSendFinishedGames';
import { shouldRetryStore, toStoreRequest } from '@/hooks/useStoreBotGame';
import { TRAIN_LEADERBOARD_QUERY_KEY } from '@/hooks/useTrainLeaderboard';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';
import { ROUTINE_FROM_PLY } from '@/generated/sparring';
import {
  buildAnalysisLineUrl,
  buildGameAnalysisUrl,
  buildSparringTurnAnalysisUrl,
  buildTrainPuzzleAnalysisUrl,
} from '@/lib/analysisUrl';
import { isStorableBotGame } from '@/lib/botGamePgn';
import { removePendingStore } from '@/lib/botPendingStore';
import type { MoverColor } from '@/lib/liveFlaw';
import type { StoreBotGameRequest, StoreBotGameResponse } from '@/types/bots';
import type { SparringSummaryResponse } from '@/types/sparring';

/** How long the end of the game waits for the last move's request. */
export const LAST_MOVE_WAIT_MS = 3_000;

/** How long "Review game" waits for the score, which says where it opens. */
export const REVIEW_WAIT_MS = 3_000;

const STATUS_UNPROCESSABLE = 422;

/**
 * `saving`: on its way. `unsent`: kept on the device, sent later. `refused`: the server will never
 * take it. `none`: too short to be stored (FLAWCHESS-64, both sides have to move), so it has no
 * score.
 */
export type SparringScore =
  | { status: 'saving' }
  | { status: 'unsent' }
  | { status: 'refused' }
  | { status: 'none' }
  | { status: 'failed' }
  | { status: 'ready'; summary: SparringSummaryResponse };

export interface FinishedSparringGame {
  score: SparringScore;
  analyzeBusy: boolean;
  analyze: () => void;
}

/** The stored game, opened at the first turn that lost points (D-75), else where the questions
 * began: the threats show from there on. */
function sparringAnalysisUrl(
  gameId: number,
  firstLostPly: number | null,
  plyCount: number,
  userColor: MoverColor,
): string {
  if (firstLostPly !== null) return buildSparringTurnAnalysisUrl(gameId, firstLostPly);
  const firstTurn = ROUTINE_FROM_PLY + (userColor === 'white' ? 0 : 1);
  return plyCount < firstTurn
    ? buildGameAnalysisUrl(gameId)
    : buildTrainPuzzleAnalysisUrl(gameId, firstTurn);
}

interface FinishedGame {
  request: StoreBotGameRequest;
  /** Resolves when the last move has arrived, or its wait is over. */
  lastMove: Promise<void>;
}

/** Everything that has to happen after the store is an option of the mutation, not of the call:
 * those are skipped once the dialog is closed (Phase 288 review). */
function useStoreFinishedGame(ownerKey: string | null) {
  const queryClient = useQueryClient();
  return useMutation<StoreBotGameResponse, Error, FinishedGame>({
    mutationKey: SPARRING_STORE_KEY,
    mutationFn: async ({ request, lastMove }) => {
      await lastMove;
      return botsApi.storeGame(request);
    },
    retry: shouldRetryStore,
    // Offline it fails and says so; the queue sends the game later.
    networkMode: 'always',
    onSuccess: (_stored, { request }) => {
      removePendingStore(ownerKey, request.game_uuid);
      for (const queryKey of [
        BOT_PERSONA_WINS_QUERY_KEY,
        TRAIN_PROGRESS_QUERY_KEY,
        TRAIN_LEADERBOARD_QUERY_KEY,
      ]) {
        void queryClient.invalidateQueries({ queryKey });
      }
    },
  });
}

function isRefused(error: Error | null): boolean {
  return axios.isAxiosError(error) && error.response?.status === STATUS_UNPROCESSABLE;
}

export function useFinishedSparringGame(
  game: UseBotGameState,
  settings: BotGameSettings,
  ownerKey: string | null,
  settled: (limitMs: number) => Promise<void>,
): FinishedSparringGame {
  const navigate = useNavigate();
  const store = useStoreFinishedGame(ownerKey);
  const { outcome, pgn, gameUuid, moveHistory } = game;
  const isStorable = isStorableBotGame(moveHistory.length);
  const storedForRef = useRef<string | null>(null);
  const { mutate } = store;
  useEffect(() => {
    if (outcome === null || pgn === null || !isStorable) return;
    if (storedForRef.current === gameUuid) return;
    storedForRef.current = gameUuid;
    const request = toStoreRequest({ gameUuid, pgn, settings, enqueuedAt: Date.now() });
    mutate({ request, lastMove: settled(LAST_MOVE_WAIT_MS) });
  }, [outcome, pgn, gameUuid, isStorable, settings, settled, mutate]);

  const summary = useSparringSummary(gameUuid, store.isSuccess);
  const [isScoreLate, setIsScoreLate] = useState(false);
  const isStored = store.isSuccess;
  useEffect(() => {
    if (!isStored) return;
    const timer = setTimeout(() => setIsScoreLate(true), REVIEW_WAIT_MS);
    return () => clearTimeout(timer);
  }, [isStored]);
  const enqueueTier1 = useTier1EnqueueForGame();
  const gameId = store.data?.game_id ?? null;
  const firstLostPly = summary.data?.first_lost_ply ?? null;
  const analyze = useCallback((): void => {
    if (gameId === null) {
      void navigate(buildAnalysisLineUrl(moveHistory, settings.userColor));
      return;
    }
    // onSettled: a failed enqueue still opens the game (as on the bots page).
    enqueueTier1.mutate(gameId, {
      onSettled: () =>
        void navigate(sparringAnalysisUrl(gameId, firstLostPly, moveHistory.length, settings.userColor)),
    });
  }, [gameId, firstLostPly, enqueueTier1, navigate, moveHistory, settings.userColor]);

  let score: SparringScore = { status: 'saving' };
  if (!isStorable) score = { status: 'none' };
  else if (store.isError) score = { status: isRefused(store.error) ? 'refused' : 'unsent' };
  else if (summary.data !== undefined) score = { status: 'ready', summary: summary.data };
  else if (summary.isError) score = { status: 'failed' };

  return {
    score,
    // Also while the score loads, for a moment: it says where the review opens.
    analyzeBusy:
      (isStorable && !store.isSuccess && !store.isError) ||
      (summary.isLoading && !isScoreLate) ||
      enqueueTier1.isPending,
    analyze,
  };
}
