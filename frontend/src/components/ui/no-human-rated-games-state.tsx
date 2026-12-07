import { EmptyState } from '@/components/ui/empty-state';
import { useUserProfile } from '@/hooks/useUserProfile';
import { DEFAULT_FILTERS, FILTER_DOT_FIELDS, areFiltersEqual } from '@/components/filters/FilterPanel';
import type { FilterState } from '@/components/filters/FilterPanel';

// Named empty state for a user whose imported games exist but whose analytics
// population is emptied by the Rated default with bot games off (the
// statistics default, Phase 278). One-directional import
// from FilterPanel — FilterPanel must not import this module.

/**
 * True only when the CURRENT filters are exactly the analytics defaults (no
 * other filter is also narrowing the population) AND the user has at least
 * one imported game.
 *
 * The second condition matters because the copy asserts a cause ("none are
 * rated games against humans") — it may only be shown when the Rated
 * default is the ONLY thing narrowing the population. If the user has also
 * set a time control, platform, or date filter, the existing generic "try
 * adjusting your filters" state stays correct and this one must not claim
 * a cause it can't back up.
 */
export function shouldShowNoHumanRatedGames(
  filters: FilterState,
  totalGames: number | null,
): boolean {
  return (
    totalGames !== null
    && totalGames > 0
    && areFiltersEqual(filters, DEFAULT_FILTERS, FILTER_DOT_FIELDS)
  );
}

interface NoHumanRatedGamesStateProps {
  /**
   * Accepts `number | null` so callers need no `?? 0`;
   * shouldShowNoHumanRatedGames already guarantees a positive count whenever
   * this is shown.
   */
  totalGames: number | null;
}

export function NoHumanRatedGamesState({ totalGames }: NoHumanRatedGamesStateProps) {
  const count = totalGames ?? 0;
  // With "Include bot games in statistics" already on, the population held no
  // bot games either, so the Settings sentence would point to a no-op (code
  // review, Phase 278).
  const { data: profile } = useUserProfile();
  const botGamesIncluded = profile?.bot_games_in_statistics === true;
  const head = `You have ${count} games, but none are rated games against humans.`;
  const subtitle = botGamesIncluded
    ? `${head} Set the Rated filter to All or Casual for unrated games.`
    : `${head} Set the Rated filter to All or Casual for unrated games, or turn on "Include bot games in statistics" in Settings for games against bots.`;
  return (
    <EmptyState
      layout="page"
      data-testid="empty-no-human-rated-games"
      title="No rated games against humans"
      subtitle={subtitle}
    />
  );
}
