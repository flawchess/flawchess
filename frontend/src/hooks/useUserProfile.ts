import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '@/api/client';
import { TRAIN_LEADERBOARD_QUERY_KEY } from '@/hooks/useTrainLeaderboard';
import type { UserProfile } from '@/types/users';

export const USER_PROFILE_QUERY_KEY = ['userProfile'] as const;

export function useUserProfile() {
  return useQuery<UserProfile>({
    queryKey: USER_PROFILE_QUERY_KEY,
    queryFn: async () => {
      const res = await apiClient.get<UserProfile>('/users/me/profile');
      return res.data;
    },
    staleTime: 300_000, // 5 minutes
  });
}

/**
 * Persist the weekly-leaderboard opt-out through the profile
 * PUT. The response is the full profile, so it replaces the cached profile
 * directly (the switch reads the server's answer), and the cached boards are
 * invalidated so the landing re-ranks without a reload. No Sentry call: the
 * global MutationCache.onError already reports failed mutations.
 */
export function useSetLeaderboardHidden() {
  const queryClient = useQueryClient();
  return useMutation<UserProfile, Error, boolean>({
    mutationFn: async (hidden) => {
      const res = await apiClient.put<UserProfile>('/users/me/profile', {
        leaderboard_hidden: hidden,
      });
      return res.data;
    },
    onSuccess: (profile) => {
      queryClient.setQueryData(USER_PROFILE_QUERY_KEY, profile);
      void queryClient.invalidateQueries({ queryKey: TRAIN_LEADERBOARD_QUERY_KEY });
    },
  });
}

export type BotGamesSettingField = 'bot_games_in_lists' | 'bot_games_in_statistics';

/**
 * Persist one bot-games setting (Phase 278) through the profile PUT. The
 * response replaces the cached profile. The server applies the setting per
 * endpoint and no query key carries it, so every other cached query is
 * invalidated: the open page refetches with the new population.
 */
export function useSetBotGamesSetting() {
  const queryClient = useQueryClient();
  return useMutation<UserProfile, Error, { field: BotGamesSettingField; value: boolean }>({
    mutationFn: async ({ field, value }) => {
      const res = await apiClient.put<UserProfile>('/users/me/profile', { [field]: value });
      return res.data;
    },
    onSuccess: (profile) => {
      queryClient.setQueryData(USER_PROFILE_QUERY_KEY, profile);
      void queryClient.invalidateQueries({
        predicate: (query) => query.queryKey[0] !== USER_PROFILE_QUERY_KEY[0],
      });
    },
  });
}

/**
 * The single definition of the zero-game test: true when the
 * account has imported at least one game from either platform. Shared by the
 * Home redirect and the Train games-less copy branch — never re-derive this
 * sum inline elsewhere.
 */
export function hasImportedGames(profile: UserProfile | undefined | null): boolean {
  return (profile?.chess_com_game_count ?? 0) + (profile?.lichess_game_count ?? 0) > 0;
}
