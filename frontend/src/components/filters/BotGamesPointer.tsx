import { useUserProfile } from '@/hooks/useUserProfile';
import { botGamesShown, type BotGamesSurface } from '@/lib/botGames';

/**
 * The one-line pointer that replaced the Opponent filter (Phase 278 D-03): says
 * whether bot games are part of this panel's population and where to change it.
 * The setting itself lives on the Settings panel (BotGamesCard); the server
 * applies it, so this line only reports it. Renders nothing until the profile
 * has loaded rather than guessing a state.
 */
export function BotGamesPointer({ surface }: { surface: BotGamesSurface }) {
  const { data: profile } = useUserProfile();
  if (!profile) return null;
  const shown = botGamesShown(profile, surface);
  return (
    <p data-testid="filter-bot-games-pointer" className="text-sm text-muted-foreground">
      Bot games: {shown ? 'shown' : 'hidden'}. Change in Settings.
    </p>
  );
}
