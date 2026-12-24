/**
 * Deep links to the position resulting from the move at `ply` on the originating
 * platform, oriented to the user's side where the platform supports it.
 *
 * Used both for the Flaws card (deep-link to the flawed move's resulting position)
 * and the Games card (deep-link to whatever move the eval-chart slider is parked on).
 *
 * `ply` is a 0-indexed half-move (the move at `ply` is the (ply+1)-th half-move).
 * Both platforms count half-moves from the start, where "N" means the position
 * AFTER N half-moves (N=0 is the starting position). To land on the position right
 * after the move at `ply` — with that move highlighted — we navigate to `ply + 1`.
 *
 * - **lichess** — append a `/{color}` orientation suffix (lichess defaults to
 *   white's POV; `/black` flips the board) plus a `#{n}` ply fragment, e.g.
 *   https://lichess.org/abcd1234/black#42.
 * - **chess.com** — rewrite the game URL to the analysis board with a `move` query
 *   param (e.g. https://www.chess.com/analysis/game/live/123?tab=details-tab&move=42).
 *   chess.com has no documented board-orientation URL param, so it is not flipped.
 *
 * Falls back to the plain game URL when the chess.com URL has an unexpected shape,
 * and returns null when no platform URL is available.
 */

// chess.com game URLs are https://www.chess.com/game/{live|daily}/{id}.
const CHESS_COM_GAME_RE = /^(https?:\/\/(?:www\.)?chess\.com)\/game\/(live|daily)\/(\d+)/i;

/**
 * Bot games played on FlawChess itself. Their `platform_url`
 * IS populated (it is the same in-app `/analysis?game_id=` URL the PGN's `[Site]`
 * header carries), but it is SELF-REFERENTIAL — there is no external platform to
 * send the user to. Both link builders return null for it, so the cards render no
 * "Open game on platform" external-link icon: every card already has an in-app
 * Analyze / View game button pointing at that exact page, and a second control
 * opening a NEW TAB back to our own app would be redundant and confusing.
 * `PlatformIcon` likewise renders nothing for this platform.
 */
const SELF_HOSTED_PLATFORM = 'flawchess';

/** True for a game played on FlawChess itself, against a bot. */
export function isSelfHostedPlatform(platform: string | undefined): boolean {
  return platform?.toLowerCase() === SELF_HOSTED_PLATFORM;
}

export function platformPlyUrl(
  platform: string,
  platformUrl: string | null,
  ply: number,
  userColor: string,
): string | null {
  // Navigate to the position AFTER the move at `ply` so the board shows that move.
  return platformPositionUrl(platform, platformUrl, ply + 1, userColor);
}

/**
 * Deep link to the position after `halfMoves` half-moves of the game (0 = the
 * starting position), the count both platforms use natively. `platformPlyUrl` is the
 * same link addressed by a 0-indexed move; the analysis board's "Open on ..." item
 * calls this directly because it also links the starting position, which no move
 * index names. `orientation` is the side at the bottom of the board (lichess only).
 */
export function platformPositionUrl(
  platform: string,
  platformUrl: string | null,
  halfMoves: number,
  orientation: string,
): string | null {
  if (!platformUrl) return null;
  const p = platform.toLowerCase();
  if (isSelfHostedPlatform(p)) return null;

  if (p === 'lichess') {
    // Default orientation is white's POV; append /black to flip to black's side.
    const suffix = orientation.toLowerCase() === 'black' ? '/black' : '';
    return `${platformUrl}${suffix}#${halfMoves}`;
  }

  if (p === 'chess.com') {
    const match = platformUrl.match(CHESS_COM_GAME_RE);
    const origin = match?.[1];
    const gameType = match?.[2];
    const gameId = match?.[3];
    if (origin && gameType && gameId) {
      return `${origin}/analysis/game/${gameType}/${gameId}?tab=details-tab&move=${halfMoves}`;
    }
    // Unexpected chess.com URL shape — open the game at its final position.
    return platformUrl;
  }

  // Unknown platform: no per-move deep link — open the game.
  return platformUrl;
}

/** True when the platform supports a per-ply deep link (lichess + chess.com). */
export function supportsPlyDeepLink(platform: string): boolean {
  const p = platform.toLowerCase();
  return p === 'lichess' || p === 'chess.com';
}

/**
 * Game-level link to the originating platform, oriented to the user's side where
 * the platform supports it. lichess defaults to white's POV; appending `/black`
 * flips the board to black's side (e.g. https://lichess.org/abcd1234/black).
 * chess.com and unknown platforms have no documented orientation URL param, so
 * they are returned unchanged. Returns null when no platform URL is available.
 */
export function gamePlatformUrl(
  platform: string,
  platformUrl: string | null,
  userColor: string,
): string | null {
  if (!platformUrl) return null;
  if (isSelfHostedPlatform(platform)) return null;
  if (platform.toLowerCase() === 'lichess' && userColor.toLowerCase() === 'black') {
    return `${platformUrl}/black`;
  }
  return platformUrl;
}
