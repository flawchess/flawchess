/**
 * How a game ended, as badges on the final position: the loser's king carries the reason
 * (checkmate, resignation, timeout, abandoned), a draw puts ½ on both kings. The winner gets no
 * badge. Same idea as lichess's end-of-game glyphs and chess.com's result effects.
 *
 * Pure and React-free. The badges themselves are drawn by `boardMarkers`
 * (`SquareMarker.gameEnd`).
 */

import { Chess } from 'chess.js';

import type { SquareMarker } from '@/components/board/boardMarkers';
import type { BotGameOutcome } from '@/lib/botGameEnd';
import type { MoverColor } from '@/lib/liveFlaw';
import type { UserResult } from '@/types/api';

export type GameEndReason = 'checkmate' | 'resignation' | 'timeout' | 'abandoned';

export type GameEnd = { reason: GameEndReason; loser: MoverColor } | { reason: 'draw' };

/** The badge kinds a marker can carry. */
export type GameEndBadgeKind = GameEnd['reason'];

/** The fields of a stored game (Library, Openings, Analysis) the end is read from. */
export interface StoredGameResult {
  termination: string | null;
  user_result: UserResult;
  user_color: string;
  ply_count: number | null;
}

/** Below one move by each side nobody "left" a game: it never started (lichess `noStart`). */
const MIN_PLIES_FOR_ABANDONED = 2;

const DRAW: GameEnd = { reason: 'draw' };

function isGameEndReason(termination: string | null): termination is GameEndReason {
  return (
    termination === 'checkmate' ||
    termination === 'resignation' ||
    termination === 'timeout' ||
    termination === 'abandoned'
  );
}

/**
 * The end of a stored game, or null when there is nothing to show: an unknown termination
 * (cheat detection, a pasted PGN without a reason) or a game that never started.
 */
export function storedGameEnd(game: StoredGameResult): GameEnd | null {
  const { termination, user_result: userResult, user_color: userColor } = game;
  if (termination === 'abandoned' && (game.ply_count ?? 0) < MIN_PLIES_FOR_ABANDONED) return null;
  // The result decides, not the reason: a drawn game is a draw also when its reason is unknown.
  if (userResult === 'draw') return DRAW;
  if (!isGameEndReason(termination)) return null;
  const userIsWhite = userColor === 'white';
  const whiteLost = userResult === 'loss' ? userIsWhite : !userIsWhite;
  return { reason: termination, loser: whiteLost ? 'white' : 'black' };
}

/** The end the position itself shows, on any line: checkmate or stalemate. `fen` must be a full FEN. */
export function positionGameEnd(fen: string): GameEnd | null {
  try {
    const chess = new Chess(fen);
    if (chess.isCheckmate()) {
      return { reason: 'checkmate', loser: chess.turn() === 'w' ? 'white' : 'black' };
    }
    return chess.isStalemate() ? DRAW : null;
  } catch {
    // The Analysis board can hold a pasted FEN chess.js rejects: no end to show.
    return null;
  }
}

/** The end of a finished bot game, or null while it is running. */
export function botGameEnd(outcome: BotGameOutcome | null): GameEnd | null {
  if (outcome === null) return null;
  if (outcome.reason === 'draw') return DRAW;
  if (outcome.winner === undefined) return null;
  return { reason: outcome.reason, loser: outcome.winner === 'white' ? 'black' : 'white' };
}

/** The square of a side's king, or null. Reads the piece placement only, so a board FEN works too. */
function kingSquare(fen: string, color: MoverColor): string | null {
  const king = color === 'white' ? 'K' : 'k';
  const ranks = (fen.split(' ')[0] ?? '').split('/');
  for (const [rankIndex, rank] of ranks.entries()) {
    let file = 0;
    for (const char of rank) {
      if (char === king) return `${'abcdefgh'.charAt(file)}${ranks.length - rankIndex}`;
      const emptySquares = Number(char);
      file += Number.isNaN(emptySquares) ? 1 : emptySquares;
    }
  }
  return null;
}

/**
 * Adds the badges of `end` to a board's markers. A king that made the last move already has a
 * move badge on its square: both live on ONE marker then (the boards key markers by square), and
 * boardMarkers draws them side by side.
 */
export function withGameEndMarkers(
  markers: SquareMarker[],
  fen: string,
  end: GameEnd | null,
): SquareMarker[] {
  if (end === null) return markers;
  const colors: MoverColor[] = end.reason === 'draw' ? ['white', 'black'] : [end.loser];
  let result = markers;
  for (const color of colors) {
    const square = kingSquare(fen, color);
    if (square === null) continue;
    const index = result.findIndex((marker) => marker.square === square);
    result =
      index === -1
        ? [...result, { square, gameEnd: end.reason }]
        : result.map((marker, i) => (i === index ? { ...marker, gameEnd: end.reason } : marker));
  }
  return result;
}
