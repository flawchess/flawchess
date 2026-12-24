/**
 * useSparringThreats: the threats stored for a Sparring game, drawn on its moves on the analysis
 * board for every player (Phase 288 D9). During the game the coach only says right or wrong, so
 * this is where a missed threat shows. No new searches: a position without a stored grade and
 * every variation stay without arrows.
 */

import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { sparringApi } from '@/api/client';
import type { PositionThreats } from '@/hooks/analysis/usePositionThreats';

const NO_THREATS: PositionThreats = { threats: [], smaller: [] };

/**
 * `mainlinePly`: the 0-based index of the game move that led to the board's position, -1 off the
 * main line. `isBotGame` saves the request for the games that cannot be Sparring games; for a
 * regular bot game the server answers with an empty list.
 */
export function useSparringThreats(
  gameId: number | null,
  isBotGame: boolean,
  mainlinePly: number,
): PositionThreats {
  const { data } = useQuery({
    queryKey: ['sparring', 'threats', gameId],
    // Only runs with an id (`enabled`).
    queryFn: () => sparringApi.getThreats(gameId!),
    enabled: gameId !== null && isBotGame,
    // A finished game's grades do not change any more.
    staleTime: Infinity,
  });
  const byPly = useMemo(
    () => new Map(data?.turns.map(({ ply, threats, smaller }) => [ply, { threats, smaller }])),
    [data],
  );
  // The server counts the moves played before the position.
  return mainlinePly < 0 ? NO_THREATS : (byPly.get(mainlinePly + 1) ?? NO_THREATS);
}
