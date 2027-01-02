/**
 * "Play from here" (Phase 293): a bot game from a position on the analysis board.
 *
 * The chosen position travels to the bots page in the URL (`/bots?fen=…&color=…`), so it is
 * still there after a reload, and after an unfinished game was discarded. From the start of the
 * game on it is part of the game's settings (`BotGameSettings.startFen`), which the saved
 * game, the result's Rematch and the store queue already carry.
 *
 * Pure and React-free.
 */

import { Chess, DEFAULT_POSITION, type Color, type PieceSymbol, type Square } from 'chess.js';

import { plyFromFen } from '@/lib/gamePlies';
import type { MoverColor } from '@/lib/liveFlaw';

export const BOTS_PATH = '/bots';
export const START_FEN_PARAM = 'fen';
export const START_COLOR_PARAM = 'color';

/** A side has at most this many pieces; the engine's search is not made for more. */
const MAX_PIECES_PER_SIDE = 16;
const MAX_PAWNS_PER_SIDE = 8;

/** The position a bot game starts from, and the color suggested for the player. */
export interface StartPosition {
  fen: string;
  userColor: MoverColor;
}

const CASTLING_FIELD = 2;
const EN_PASSANT_FIELD = 3;
const EMPTY_FIELD = '-';
/** Each castling right with the king and rook it needs at home. */
const CASTLING_HOMES: ReadonlyArray<{ right: string; color: Color; king: Square; rook: Square }> = [
  { right: 'K', color: 'w', king: 'e1', rook: 'h1' },
  { right: 'Q', color: 'w', king: 'e1', rook: 'a1' },
  { right: 'k', color: 'b', king: 'e8', rook: 'h8' },
  { right: 'q', color: 'b', king: 'e8', rook: 'a8' },
];

function stands(chess: Chess, square: Square, type: PieceSymbol, color: Color): boolean {
  const piece = chess.get(square);
  return piece?.type === type && piece.color === color;
}

interface DoublePush {
  from: Square;
  to: Square;
}

/** The pawn move that an en passant square stands for, or null when no such move led here. */
function doublePush(chess: Chess, square: string): DoublePush | null {
  const isWhitePush = chess.turn() === 'b';
  const file = square.charAt(0);
  if (!/^[a-h]$/.test(file) || square !== `${file}${isWhitePush ? 3 : 6}`) return null;
  const from = `${file}${isWhitePush ? 2 : 7}` as Square;
  const to = `${file}${isWhitePush ? 4 : 5}` as Square;
  const isPathFree = chess.get(from) === undefined && chess.get(square as Square) === undefined;
  return isPathFree && stands(chess, to, 'p', isWhitePush ? 'w' : 'b') ? { from, to } : null;
}

/**
 * The position without castling rights whose king or rook is not at home, and without an en
 * passant square no pawn has passed. Position editors leave them in, chess.js would play with
 * them, and the server would refuse the game. The en passant square is taken out of the text
 * first, because chess.js puts the missing pawn on the board when it writes such a FEN.
 * Throws for a text that is no position.
 */
function loadWithRealRights(fen: string): Chess {
  const given = fen.split(' ');
  const enPassant = given[EN_PASSANT_FIELD] ?? EMPTY_FIELD;
  const chess = new Chess(given.map((field, i) => (i === EN_PASSANT_FIELD ? EMPTY_FIELD : field)).join(' '));
  const fields = chess.fen().split(' ');
  const rights = CASTLING_HOMES.filter(
    ({ right, color, king, rook }) =>
      fields[CASTLING_FIELD]?.includes(right) &&
      stands(chess, king, 'k', color) &&
      stands(chess, rook, 'r', color),
  );
  fields[CASTLING_FIELD] = rights.map(({ right }) => right).join('') || EMPTY_FIELD;
  if (doublePush(chess, enPassant) !== null) fields[EN_PASSANT_FIELD] = enPassant;
  chess.load(fields.join(' '));
  return chess;
}

/**
 * The position as a game can start from it, or null: not a position, the game is over there, or
 * the server would not analyse the game (python-chess `is_valid`: the side that just moved is in
 * check, too many pieces or pawns, a check that no move can give).
 */
export function playableStartFen(fen: string): string | null {
  let chess: Chess;
  try {
    chess = loadWithRealRights(fen);
  } catch {
    return null;
  }
  if (chess.isGameOver()) return null;
  const mover = chess.turn();
  const waiting: Color = mover === 'w' ? 'b' : 'w';
  const [waitingKing] = chess.findPiece({ type: 'k', color: waiting });
  if (waitingKing === undefined || chess.isAttacked(waitingKing, mover)) return null;
  const pieces = chess.board().flat();
  const isTooMany = (color: Color): boolean => {
    const own = pieces.filter((piece) => piece?.color === color);
    const pawns = own.filter((piece) => piece?.type === 'p');
    return own.length > MAX_PIECES_PER_SIDE || pawns.length > MAX_PAWNS_PER_SIDE;
  };
  if (isTooMany('w') || isTooMany('b') || hasImpossibleCheck(chess, waiting)) return null;
  return chess.fen();
}

/** No move gives three checks, or two along one line through the king. After a double push the
 * check comes from that pawn, or from a piece it had blocked. */
function hasImpossibleCheck(chess: Chess, checkingColor: Color): boolean {
  const [king] = chess.findPiece({ type: 'k', color: chess.turn() });
  if (king === undefined) return true;
  const [first, second, third] = chess.attackers(king, checkingColor);
  if (first === undefined) return false;
  const push = doublePush(chess, chess.fen().split(' ')[EN_PASSANT_FIELD] ?? EMPTY_FIELD);
  if (push !== null) {
    if (second !== undefined) return true;
    const before = new Chess(chess.fen(), { skipValidation: true });
    before.remove(push.to);
    before.put({ type: 'p', color: checkingColor }, push.from);
    return first !== push.to && before.isAttacked(king, checkingColor);
  }
  if (second === undefined) return false;
  if (third !== undefined) return true;
  const offset = (square: Square): [number, number] => [
    square.charCodeAt(0) - king.charCodeAt(0),
    Number(square[1]) - Number(king[1]),
  ];
  const [fileA, rankA] = offset(first);
  const [fileB, rankB] = offset(second);
  const isLine = fileA === 0 || rankA === 0 || Math.abs(fileA) === Math.abs(rankA);
  return isLine && fileA * rankB === fileB * rankA;
}

/** Placement, side to move and castling rights, as the server compares a start position
 * (`canonical_root_fen`): a position that only differs in its counters is the standard start. */
const IDENTITY_FIELDS = 3;

function isStandardStart(fen: string): boolean {
  const identity = (value: string): string => value.split(' ').slice(0, IDENTITY_FIELDS).join(' ');
  return identity(fen) === identity(DEFAULT_POSITION);
}

export function sideToMoveLabel(fen: string): string {
  return plyFromFen(fen) % 2 === 0 ? 'White to move' : 'Black to move';
}

/** Where "Play from here" leads, or null when the position cannot be played. The standard start is
 * no chosen position: it opens the plain roster, for a normal game. */
export function playFromHereUrl(fen: string, userColor: MoverColor): string | null {
  const startFen = playableStartFen(fen);
  if (startFen === null) return null;
  if (isStandardStart(startFen)) return BOTS_PATH;
  const params = new URLSearchParams({ [START_FEN_PARAM]: startFen, [START_COLOR_PARAM]: userColor });
  return `${BOTS_PATH}?${params.toString()}`;
}

/** The chosen position of a bots page URL. Null without one and for anything unplayable, so a
 * hand-typed URL degrades to the plain roster. */
export function parseStartPosition(params: URLSearchParams): StartPosition | null {
  const fen = playableStartFen(params.get(START_FEN_PARAM) ?? '');
  if (fen === null || isStandardStart(fen)) return null;
  return { fen, userColor: params.get(START_COLOR_PARAM) === 'black' ? 'black' : 'white' };
}
