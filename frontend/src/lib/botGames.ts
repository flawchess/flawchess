import type { UserProfile } from '@/types/users';

/**
 * Which bot-games setting governs a surface (Phase 278). Mirrors
 * `app/services/bot_games_scope.py`: "lists" = the Library Games and Flaws tabs,
 * "statistics" = Openings, Endgames, Global Stats and the Library Stats tab.
 * The server resolves the setting per endpoint; the frontend only displays it.
 */
export type BotGamesSurface = 'lists' | 'statistics';

export function botGamesShown(
  profile: Pick<UserProfile, 'bot_games_in_lists' | 'bot_games_in_statistics'>,
  surface: BotGamesSurface,
): boolean {
  return surface === 'lists' ? profile.bot_games_in_lists : profile.bot_games_in_statistics;
}
