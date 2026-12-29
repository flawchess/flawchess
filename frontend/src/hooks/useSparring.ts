/** The requests around a Sparring game: its start and its score (Phase 288). The questions during
 * the game are `useSparringRoutine`'s. */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult, UseQueryResult } from '@tanstack/react-query';
import axios from 'axios';
import { sparringApi } from '@/api/client';
import type { BotGameSettings } from '@/hooks/useBotGame';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';
import type { SparringConfig } from '@/lib/sparringRoutine';
import { writeStartedGame } from '@/lib/sparringSnapshot';
import type { SparringGameResponse, SparringSummaryResponse, StartSparringRequest } from '@/types/sparring';

const STATUS_CONFLICT = 409;
/** The score and the review are read again while grades are on their way, this often and this many times at most. */
const PENDING_REFETCH_MS = 2_000;
const PENDING_MAX_REFETCHES = 10;

/** Why the server starts no game: the day's games are used up, or the mode is switched off. */
const START_REFUSALS = ['daily_limit', 'mode_off'] as const;
export type StartRefusal = (typeof START_REFUSALS)[number];

export function startRefusalOf(error: unknown): StartRefusal | null {
  if (!axios.isAxiosError(error) || error.response?.status !== STATUS_CONFLICT) return null;
  const detail: unknown = error.response.data?.detail;
  return START_REFUSALS.find((refusal) => refusal === detail) ?? null;
}

/** The request, and what this device needs to play the game. */
export interface SparringStart {
  request: StartSparringRequest;
  settings: BotGameSettings;
  config: SparringConfig;
}

export function useStartSparring(
  ownerKey: string | null,
): UseMutationResult<SparringGameResponse, Error, SparringStart> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ request }: SparringStart) => sparringApi.startGame(request),
    // Bug fix (review): the setup opens the game, and it can be gone before the answer is there. The
    // server had used the slot, and nothing was left to resume. An option of the mutation, not of the
    // call: those are skipped once the setup is gone.
    onSuccess: (_game, { request, settings, config }) =>
      writeStartedGame(ownerKey, { gameUuid: request.game_uuid, settings, config }),
    // Offline it fails at once: a paused start would open the game, and use its slot, whenever the
    // connection comes back.
    networkMode: 'always',
    meta: { expectedConflictDetails: START_REFUSALS },
    // A slot of the day is used, or the card was stale.
    onSettled: () => void queryClient.invalidateQueries({ queryKey: TRAIN_PROGRESS_QUERY_KEY }),
  });
}

/** `refetchInterval` of a query whose answer counts the turns still being graded. */
export function refetchWhilePending({
  state,
}: {
  state: { data: { pending: number } | undefined; dataUpdateCount: number };
}): number | false {
  const isPending = (state.data?.pending ?? 0) > 0;
  return isPending && state.dataUpdateCount < PENDING_MAX_REFETCHES ? PENDING_REFETCH_MS : false;
}

/** The score of a finished game, once the game is stored (`isStored`). */
export function useSparringSummary(
  gameUuid: string,
  isStored: boolean,
): UseQueryResult<SparringSummaryResponse> {
  return useQuery({
    queryKey: ['sparring', 'summary', gameUuid],
    queryFn: () => sparringApi.getSummary(gameUuid),
    enabled: isStored,
    refetchInterval: refetchWhilePending,
  });
}
