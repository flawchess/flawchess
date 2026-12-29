/**
 * sparringRoutine: the thinking routine of a Sparring game as a pure reducer (Phase 288).
 *
 * The server decides what is asked, what scores and when the points are banked. The client works
 * out one thing by itself, whether a turn has a threat question (`planTurn`), so the question
 * appears without a round trip; the server's answer corrects it.
 *
 * Every server response goes through one reducer event (`SERVER`), whatever request it answers,
 * because they can arrive in any order: the grade of a turn while its question is open, the grade
 * of a move after the bot has replied, the answer for a turn whose position is not on the board yet.
 */

import { Chess } from 'chess.js';
import { MAX_TAKEN_BACK, ROUTINE_FROM_PLY } from '@/generated/sparring';
import type {
  SparringAnswer,
  SparringBankReason,
  SparringCriticalFeedback,
  SparringMoveFeedback,
  SparringMoveRequest,
  SparringPoints,
  SparringThreatFeedback,
  SparringTurnResponse,
} from '@/types/sparring';

/** Which questions a game asks, and whether answers are graded during it. */
export interface SparringConfig {
  threat: boolean;
  critical: boolean;
  blunder: boolean;
  liveFeedback: boolean;
}

/** Why nothing is asked at a turn. `server`: the server says so, for a reason of its own. */
export type SkipReason = 'opening' | 'repeated' | 'single_move' | 'server';

export interface TurnPlan {
  /** Moves played before the position. */
  ply: number;
  skip: SkipReason | null;
  asksThreat: boolean;
}

/** Why the server takes no more part in this game. */
export type DetachReason = 'game_over' | 'moves_differ';

export interface RoutineTurn extends TurnPlan {
  answered: boolean;
  /** null before the answer, and when only the server still knows it (after a reload). */
  answer: SparringAnswer | null;
  /** The server has the answer. */
  answerReceived: boolean;
  /** Live feedback: the verdict is awaited, the clock is held. */
  waiting: boolean;
  /** The verdict did not come in time (D2). */
  unscored: boolean;
  threat: SparringThreatFeedback | null;
  askCritical: boolean;
  /** "One critical move" (true) or "several"; null while unanswered. */
  guess: boolean | null;
  /** The player's clock when the turn began. The times below count from here, so they leave out what
   * the clock leaves out: the wait for a verdict and a hidden tab. */
  openedClockMs: number;
  answerMs: number | null;
  guessMs: number | null;
  /** Moves tried under confirmation and not played (UCI, in order, the first MAX_TAKEN_BACK). */
  takenBack: string[];
}

/** The last result, as the coach's feedback line shows it. */
export type RoutineNote =
  | { kind: 'threat'; feedback: SparringThreatFeedback }
  | { kind: 'unscored' }
  | { kind: 'move'; critical: SparringCriticalFeedback | null; move: SparringMoveFeedback | null };

export interface RoutineGain {
  points: number;
  id: string;
}

export interface RoutineState {
  /** The player's turn on the board, null while the bot is to move. */
  turn: RoutineTurn | null;
  /** The answer for a turn whose position is not on the board yet. */
  early: SparringTurnResponse | null;
  banked: SparringBankReason | null;
  detached: DetachReason | null;
  /** The points so far, live feedback only. `pointsRank` orders the responses they came with. */
  points: SparringPoints;
  pointsRank: number;
  /** The points badge over the board. */
  gain: RoutineGain | null;
  note: RoutineNote | null;
  /** The turn of the player's last move: only that move's feedback is shown. */
  playedPly: number;
  /** The last turn whose move feedback was shown, so a repeated response shows it once. */
  movePly: number;
  /** The player has answered a threat question in this game. Missing in games saved before it existed. */
  hasAnsweredThreat?: boolean;
}

export const INITIAL_ROUTINE: RoutineState = {
  turn: null,
  early: null,
  banked: null,
  detached: null,
  points: { scored: 0, possible: 0 },
  pointsRank: -1,
  gain: null,
  note: null,
  playedPly: -1,
  movePly: -1,
  hasAnsweredThreat: false,
};

/** Which request a response answers. */
export type ResponseSource = 'turn' | 'answer' | 'move';
/** The order the requests of one turn are sent in. */
const SOURCE_ORDER: Record<ResponseSource, number> = { turn: 0, answer: 1, move: 2 };
const SOURCES = Object.keys(SOURCE_ORDER).length;

export type RoutineEvent =
  /** `clockMs`: the player's clock at that moment. */
  | { type: 'OPEN_TURN'; plan: TurnPlan; clockMs: number }
  | { type: 'ANSWER'; answer: SparringAnswer; wait: boolean; clockMs: number }
  | { type: 'SERVER'; source: ResponseSource; response: SparringTurnResponse }
  /** The wait for the verdict of this turn is over without one. */
  | { type: 'GIVE_UP'; ply: number }
  | { type: 'GUESS'; oneCritical: boolean; clockMs: number }
  /** A previewed move is off the board again, for another one or for none. */
  | { type: 'TAKE_BACK'; uci: string }
  /** The player's move is on the board. */
  | { type: 'PLAY' }
  | { type: 'DETACH'; reason: DetachReason };

// ---------------------------------------------------------------------------
// The client's own reading of a position
// ---------------------------------------------------------------------------

/** FEN fields that make two positions the same for the repetition rule: pieces, side, castling, en passant. */
const POSITION_KEY_FIELDS = 4;

function positionKey(fen: string): string {
  return fen.split(' ').slice(0, POSITION_KEY_FIELDS).join(' ');
}

/** The game's moves as UCI, from its SAN history. Stops at a move that does not parse. */
export function uciMoves(moveHistory: readonly string[]): string[] {
  const chess = new Chess();
  const moves: string[] = [];
  for (const san of moveHistory) {
    try {
      moves.push(chess.move(san).lan);
    } catch {
      break;
    }
  }
  return moves;
}

/**
 * What the player is asked in the position after `moves`. Mirrors `_has_routine` in
 * `app/services/sparring_service.py`: nothing in the opening (D-11), in a position that was on the
 * board before, or with one legal move (D-12); no threat question in check (D3).
 */
export function planTurn(moves: readonly string[], config: SparringConfig): TurnPlan {
  const ply = moves.length;
  if (ply < ROUTINE_FROM_PLY) return { ply, skip: 'opening', asksThreat: false };
  const chess = new Chess();
  const seen = new Set<string>([positionKey(chess.fen())]);
  let repeated = false;
  for (const uci of moves) {
    try {
      chess.move(uci);
    } catch {
      return { ply, skip: 'server', asksThreat: false };
    }
    const key = positionKey(chess.fen());
    repeated = seen.has(key);
    seen.add(key);
  }
  if (repeated) return { ply, skip: 'repeated', asksThreat: false };
  if (chess.moves().length <= 1) return { ply, skip: 'single_move', asksThreat: false };
  return { ply, skip: null, asksThreat: config.threat && !chess.inCheck() };
}

// ---------------------------------------------------------------------------
// Reducer
// ---------------------------------------------------------------------------

/** Never negative: a reload can bring back a clock that is a little ahead. */
function turnMs(turn: RoutineTurn, clockMs: number): number {
  return Math.max(0, Math.round(turn.openedClockMs - clockMs));
}

function openedTurn(plan: TurnPlan, clockMs: number): RoutineTurn {
  return {
    ...plan,
    answered: false,
    answer: null,
    answerReceived: false,
    waiting: false,
    unscored: false,
    threat: null,
    askCritical: false,
    guess: null,
    openedClockMs: clockMs,
    answerMs: null,
    guessMs: null,
    takenBack: [],
  };
}

function hasVerdict(turn: RoutineTurn | null): boolean {
  return turn !== null && (turn.threat !== null || turn.unscored);
}

/**
 * The total of the latest request. Bug fix (Phase 288 review): a turn's request and its answer wait
 * for the same grade, so the turn's older total could arrive second and set the points back.
 */
function withPoints(state: RoutineState, response: SparringTurnResponse, source: ResponseSource): RoutineState {
  const rank = response.ply * SOURCES + SOURCE_ORDER[source];
  if (response.points === null || rank < state.pointsRank) return state;
  return { ...state, points: response.points, pointsRank: rank };
}

/** Judged, but worth nothing and costing nothing. */
export function isEmptyPart({ scored, possible }: SparringPoints): boolean {
  return scored === 0 && possible === 0;
}

/**
 * The feedback of the last move. A move that got through turns later (an outage) only counts its
 * points: the coach's line would read as if it were about the current position.
 */
function withMoveFeedback(state: RoutineState, response: SparringTurnResponse): RoutineState {
  const { critical, move, ply } = response;
  if ((critical === null && move === null) || ply <= state.movePly) return state;
  if (ply < state.playedPly) return state;
  // A safe move is 0 of 0 (D-90): it comes with almost every move and shows no badge.
  const parts = [critical?.points ?? null, move?.points ?? null]
    .filter((part) => part !== null)
    .filter((part) => !isEmptyPart(part));
  return {
    ...state,
    movePly: ply,
    // The verdict on the threat in front of the player matters more than the move before it.
    note: hasVerdict(state.turn) ? state.note : { kind: 'move', critical, move },
    // Nothing scored: no badge, not even a zero. Below zero, a blunder took back the turn's points.
    gain:
      parts.length === 0
        ? state.gain
        : { points: parts.reduce((sum, part) => sum + part.scored, 0), id: `move-${ply}` },
  };
}

/** The verdict ends the wait. One that comes after the player was let go is not shown (D2). */
function withVerdict(
  state: RoutineState,
  turn: RoutineTurn,
  response: SparringTurnResponse,
  source: ResponseSource,
): RoutineState {
  if (hasVerdict(turn)) return { ...state, turn };
  if (response.threat !== null) {
    return {
      ...state,
      turn: { ...turn, waiting: false, threat: response.threat },
      note: { kind: 'threat', feedback: response.threat },
      gain: { points: response.threat.points.scored, id: `threat-${turn.ply}` },
    };
  }
  // Only the answer's own request is the end of the wait: the turn's request may have been read
  // before the answer was stored.
  const over = response.late || (source === 'answer' && turn.waiting);
  if (!over) return { ...state, turn };
  return { ...state, turn: { ...turn, waiting: false, unscored: true }, note: { kind: 'unscored' } };
}

function applyResponse(
  state: RoutineState,
  response: SparringTurnResponse,
  source: ResponseSource,
): RoutineState {
  let next = withMoveFeedback(withPoints(state, response, source), response);
  if (response.banked !== null) next = { ...next, banked: response.banked };
  const { turn } = next;
  // The grade is there before the bot's move is on the board: kept for the turn it belongs to.
  if (turn === null || response.ply > turn.ply) {
    if (source !== 'turn') return next;
    // Kept with it: whether this position is what banked the points (`restoredRoutine`), not a turn before it.
    const wasBanked = state.banked !== null && (state.early?.banked ?? null) === null;
    return { ...next, early: wasBanked ? { ...response, banked: null } : response };
  }
  if (response.ply < turn.ply || response.moved) return next;
  if (!response.routine) {
    const skip = turn.skip ?? 'server';
    return { ...next, turn: { ...turn, skip, asksThreat: false, waiting: false } };
  }
  const merged: RoutineTurn = {
    ...turn,
    skip: null,
    asksThreat: response.asks_threat,
    answered: turn.answered || response.answered,
    answerReceived: turn.answerReceived || response.answered,
    askCritical: turn.askCritical || response.ask_critical,
  };
  return withVerdict(next, merged, response, source);
}

export function routineReducer(state: RoutineState, event: RoutineEvent): RoutineState {
  switch (event.type) {
    case 'OPEN_TURN': {
      const opened: RoutineState = { ...state, turn: openedTurn(event.plan, event.clockMs), early: null };
      const { early } = state;
      return early?.ply === event.plan.ply ? applyResponse(opened, early, 'turn') : opened;
    }
    case 'ANSWER': {
      if (state.turn === null || state.turn.answered) return state;
      const turn = {
        ...state.turn,
        answered: true,
        answer: event.answer,
        waiting: event.wait,
        answerMs: turnMs(state.turn, event.clockMs),
      };
      return { ...state, turn, note: null, hasAnsweredThreat: true };
    }
    case 'SERVER':
      return applyResponse(state, event.response, event.source);
    case 'GIVE_UP':
      if (state.turn?.ply !== event.ply || !state.turn.waiting) return state;
      return {
        ...state,
        turn: { ...state.turn, waiting: false, unscored: true },
        note: { kind: 'unscored' },
      };
    case 'GUESS':
      if (state.turn === null) return state;
      return {
        ...state,
        turn: { ...state.turn, guess: event.oneCritical, guessMs: turnMs(state.turn, event.clockMs) },
        note: null,
      };
    case 'TAKE_BACK':
      if (state.turn === null || state.turn.takenBack.length >= MAX_TAKEN_BACK) return state;
      return {
        ...state,
        turn: { ...state.turn, takenBack: [...state.turn.takenBack, event.uci] },
      };
    case 'PLAY':
      return {
        ...state,
        turn: null,
        early: null,
        note: null,
        playedPly: state.turn?.ply ?? state.playedPly,
      };
    case 'DETACH':
      return {
        ...state,
        detached: event.reason,
        turn: state.turn === null ? null : { ...state.turn, waiting: false },
      };
  }
}

/**
 * The state a reload continues from. An answer whose verdict was still awaited is asked again
 * unless the server turns out to have it, and nothing kept for a bot move that was not on the
 * board: the bot chooses again (D-29).
 */
export function restoredRoutine(saved: RoutineState): RoutineState {
  const { turn, early } = saved;
  return {
    ...saved,
    early: null,
    // Bug fix (review): banked by such a move. The next one can be another, and the server says again.
    banked: early !== null && early.banked !== null ? null : saved.banked,
    gain: null,
    turn:
      turn !== null && turn.waiting
        ? { ...turn, waiting: false, answered: false, answer: null, answerMs: null }
        : turn,
  };
}

// ---------------------------------------------------------------------------
// What is on screen, and what goes to the server
// ---------------------------------------------------------------------------

/** What the player is to do right now. `idle`: the bot is to move. */
export type RoutinePhase = 'idle' | 'threat' | 'waiting' | 'critical' | 'confirm' | 'move';

/** True while the turn is part of the routine: it is asked about, confirmed and scored. */
export function hasRoutine(state: RoutineState): boolean {
  return (
    state.turn !== null &&
    state.turn.skip === null &&
    state.banked === null &&
    state.detached === null
  );
}

/** The bot has just said "Correct, no threat." and does not ask the critical question. */
function isQuietTurn({ turn }: RoutineState): boolean {
  return turn?.threat?.result === 'correct_none' && !turn.askCritical;
}

/**
 * Whether the player's move waits for "Play it". Not on a quiet turn (D-89): the confirmation came with
 * every move and was clicked away, and few blunders fall there. With live feedback off there is no
 * verdict here, so every move is confirmed: a move played at once would give the verdict away.
 */
export function confirmsMove(state: RoutineState, config: SparringConfig): boolean {
  return config.blunder && hasRoutine(state) && !isQuietTurn(state);
}

export function phaseOf(state: RoutineState, hasPreview: boolean): RoutinePhase {
  const { turn } = state;
  if (turn === null) return 'idle';
  // A move already on the board keeps its confirmation, whatever arrives meanwhile.
  if (hasPreview) return 'confirm';
  if (!hasRoutine(state)) return 'move';
  if (turn.waiting) return 'waiting';
  if (turn.asksThreat && !turn.answered) return 'threat';
  if (turn.askCritical && turn.guess === null) return 'critical';
  return 'move';
}

/** The request that goes with a played move, or null when the turn has no routine. */
export function moveRequestFor(
  state: RoutineState,
  moves: string[],
  move: string,
  config: SparringConfig,
  clockMs: number,
): SparringMoveRequest | null {
  const { turn } = state;
  if (turn === null || !hasRoutine(state)) return null;
  return {
    moves,
    move,
    guessed_critical: turn.guess,
    gave_up: config.liveFeedback && turn.unscored,
    answer: turn.answerReceived ? null : turn.answer,
    taken_back: turn.takenBack,
    answer_ms: turn.answerMs,
    guess_ms: turn.guessMs,
    move_ms: turnMs(turn, clockMs),
  };
}

// ---------------------------------------------------------------------------
// Move preview (D5)
// ---------------------------------------------------------------------------

/** A move shown on the board and not played yet. */
export interface MovePreview {
  from: string;
  to: string;
  uci: string;
  san: string;
  /** The position after it. */
  fen: string;
}

function tryMove(fen: string, from: string, to: string): MovePreview | null {
  try {
    // Auto-queen, as `attemptMove` in useBotGameMoves.
    const move = new Chess(fen).move({ from, to, promotion: 'q' });
    return { from, to, uci: move.lan, san: move.san, fen: move.after };
  } catch {
    return null;
  }
}

/**
 * The preview after a drop on the board, or null when the board shows the live position again.
 * With a preview on the board a drop is a change of mind: the previewed piece moves on from where
 * it stood, back to its square takes the move back, and another piece is tried from the live position.
 */
export function previewAfterDrop(
  fen: string,
  current: MovePreview | null,
  from: string,
  to: string,
): MovePreview | null {
  if (current === null) return tryMove(fen, from, to);
  if (from !== current.to) return tryMove(fen, from, to) ?? current;
  if (to === current.from) return null;
  return tryMove(fen, current.from, to) ?? current;
}
