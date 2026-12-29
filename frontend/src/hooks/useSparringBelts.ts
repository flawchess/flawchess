/** The player's Sparring belts (Phase 291): reading them, and noting that a new one was celebrated. */

import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult, UseQueryResult } from '@tanstack/react-query';
import { sparringApi } from '@/api/client';
import type { SparringBeltKey, SparringBeltsResponse } from '@/types/sparring';

export const SPARRING_BELTS_QUERY_KEY = ['sparring', 'belts'] as const;
const CELEBRATE_KEY = ['sparring', 'belts', 'celebrate'] as const;

/** Read on every visit: a game's last grade can have earned a belt since. Not while a belt is being
 * marked as seen, or it would come back as a new one. */
export function useSparringBelts({ enabled = true }: { enabled?: boolean } = {}): UseQueryResult<SparringBeltsResponse> {
  const isCelebrating = useIsMutating({ mutationKey: CELEBRATE_KEY }) > 0;
  return useQuery({
    queryKey: SPARRING_BELTS_QUERY_KEY,
    queryFn: sparringApi.getBelts,
    refetchOnMount: 'always',
    enabled: enabled && !isCelebrating,
  });
}

/** When it fails, the belt stays new and is celebrated again on the next visit. */
export function useCelebrateBelts(): UseMutationResult<void, Error, SparringBeltKey[]> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: CELEBRATE_KEY,
    mutationFn: sparringApi.celebrateBelts,
    onSuccess: (_data, keys) => {
      const isSeen = (entry: SparringBeltKey): boolean =>
        keys.some((key) => key.rung === entry.rung && key.belt === entry.belt);
      queryClient.setQueryData<SparringBeltsResponse>(SPARRING_BELTS_QUERY_KEY, (cached) =>
        cached === undefined
          ? cached
          : { belts: cached.belts.map((entry) => (isSeen(entry) ? { ...entry, celebrated: true } : entry)) },
      );
    },
    // The setup may have opened while the request ran and must not keep the list from before this belt:
    // writing it above makes it look fresh.
    onSettled: () => void queryClient.invalidateQueries({ queryKey: SPARRING_BELTS_QUERY_KEY }),
  });
}
