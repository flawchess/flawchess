/** sparringRating: the player's rating in Sparring, a Lichess rapid rating (`app/services/sparring_rating.py`). */

import type { SparringRatingSource } from '@/types/sparring';
import type { UserProfile } from '@/types/users';

export interface PlayerRating {
  value: number;
  source: SparringRatingSource;
}

export function sparringRatingOf(
  profile: Pick<UserProfile, 'sparring_rating' | 'sparring_rating_source'>,
): PlayerRating | null {
  const { sparring_rating: value, sparring_rating_source: source } = profile;
  // Both are missing while an older server answers, and the source alone while the page is newer than it.
  return value == null ? null : { value, source: source ?? 'imported_games' };
}
