/**
 * Threat Check drill logic (Phase 273): pure helpers and the window reducer.
 *
 * The board shows the question position with the player to move; the answer is an OPPONENT move
 * drawn as an arrow (D-11), legal once the player passes. The piece never moves. Grading is the
 * server's: nothing here knows the key (AC-9).
 *
 * Window flow (D-09): Ready gate (the position before the opponent's move, untimed) -> the moves
 * toward the question animate -> the question with its clock -> the graded answer's feedback (a
 * drawn arrow is held on the board for it, Phase 282 D-39) ->
 * the next question's moves, or the window's end: after the last question one good move on the
 * board (Phase 282 D-33), then the solution. The window is played through (Phase 283): a wrong
 * answer shows its grade and the next question follows, without the answer (that waits for the
 * solution). A question that ran out while the trainer was away leaves the window at a Ready gate
 * between two questions, so no clock starts on their return.
 */

import { Chess } from 'chess.js';
import { applyUcis } from '@/lib/blunderCheckDrill';
import { QUESTION_SECONDS } from '@/generated/threatCheck';
import type { BetterMoveResponse } from '@/types/blunderCheck';
import type {
  ThreatAnswerResponse,
  ThreatBetterMoveTask,
  ThreatOutcome,
  ThreatPrompt,
  ThreatResult,
  ThreatWindowStartResponse,
} from '@/types/threatCheck';

const FEN_TURN_FIELD = 1;
const FEN_EP_FIELD = 3;
const FEN_FULLMOVE_FIELD = 5;
const SQUARES_LEN = 4;
const MS_PER_SECOND = 1_000;
/** An arrow onto the last rank is sent as a queen promotion; the server matches by squares only. */
const PROMOTION_PIECE = 'q';
/** How long the last grade stays on the board before a window's solution opens. */
export const THREAT_CLOSING_MS = 1_200;

/**
 * The position after the player passes: the other side to move, no en-passant square. Black's
 * pass ends the move, so the move number goes up as it would after a real move (UAT round 5: the
 * solution numbered White's threat with the move Black had just passed on).
 */
export function nullMoveFen(fen: string): string {
  const fields = fen.split(' ');
  const blackPasses = fields[FEN_TURN_FIELD] === 'b';
  fields[FEN_TURN_FIELD] = blackPasses ? 'w' : 'b';
  fields[FEN_EP_FIELD] = '-';
  const fullmove = Number(fields[FEN_FULLMOVE_FIELD]);
  if (blackPasses && Number.isInteger(fullmove)) fields[FEN_FULLMOVE_FIELD] = String(fullmove + 1);
  return fields.join(' ');
}

/**
 * The opponent move an arrow from `from` to `to` draws on the question position, as UCI, or null
 * when it is not a legal opponent move after the pass (a player's piece, an empty square, an
 * unreachable target). A promotion is sent as a queen; the server matches by squares only.
 */
export function opponentArrowUci(fen: string, from: string, to: string): string | null {
  let board: Chess;
  try {
    board = new Chess(nullMoveFen(fen));
  } catch {
    return null;
  }
  const moves = board.moves({ verbose: true }).filter((m) => m.from === from && m.to === to);
  // Bug fix (273 close review): chess.js lists the knight promotion first, so the first match
  // sent a promotion as a knight and a wrong promotion arrow read "b8=N is not the threat".
  const move = moves.find((m) => m.promotion === PROMOTION_PIECE) ?? moves[0];
  if (move === undefined) return null;
  return `${from}${to}${move.promotion ?? ''}`;
}

/** A line's moves as SAN, from the position the line starts in; stops at the first illegal move. */
export function lineSans(fen: string, ucis: readonly string[]): string[] {
  const board = new Chess(fen);
  const sans: string[] = [];
  for (const uci of ucis) {
    try {
      const move = board.move({
        from: uci.slice(0, 2),
        to: uci.slice(2, SQUARES_LEN),
        promotion: uci.length > SQUARES_LEN ? uci.slice(SQUARES_LEN) : undefined,
      });
      sans.push(move.san);
    } catch {
      break;
    }
  }
  return sans;
}

/** Whether the other side has a legal capture on the square `uci` lands on, once it is played. */
export function canTakeBack(fen: string, uci: string): boolean {
  const board = new Chess(fen);
  try {
    board.move({ from: uci.slice(0, 2), to: uci.slice(2, SQUARES_LEN), promotion: uci.slice(SQUARES_LEN) || undefined });
  } catch {
    return false;
  }
  return board.moves({ verbose: true }).some((move) => move.to === uci.slice(2, SQUARES_LEN));
}

export function sameSquares(a: string | null, b: string | null): boolean {
  return a !== null && b !== null && a.slice(0, SQUARES_LEN) === b.slice(0, SQUARES_LEN);
}

// ---------------------------------------------------------------------------
// Copy (neutral for own and foreign windows; "your game" only when is_own, AC-12)
// ---------------------------------------------------------------------------

const RESULT_COPY: Record<ThreatResult, string> = {
  caught: 'Threat spotted',
  correct_none: 'Correct, no threat',
  accepted_unclear: 'Accepted',
  missed: 'Missed threat',
  wrong_arrow: 'Not the threat',
  false_alarm: 'False alarm',
  timeout: 'Time is up',
  smaller_threat: 'A threat, but not the biggest',
};

export function resultCopy(result: ThreatResult): string {
  return RESULT_COPY[result];
}

/**
 * What the host says about the last answer before asking for a good move (Phase 282 D-33). After a
 * miss it points at the arrows: they are the answer the trainer did not give. `hasThreat` is false
 * only on a position without a key, where nothing is drawn.
 */
export function betterMovePrompt(result: ThreatResult, hasThreat: boolean): string {
  const inRed = hasThreat ? ' The threat is in red.' : '';
  switch (result) {
    case 'caught':
      return 'Threat spotted!';
    case 'correct_none':
    case 'accepted_unclear':
      return `${RESULT_COPY[result]}.`;
    case 'smaller_threat':
      return 'A threat, but a bigger one is in red.';
    case 'missed':
      return 'You missed the threat in red.';
    case 'wrong_arrow':
      return `Not the threat.${inRed}`;
    case 'false_alarm':
      return 'False alarm.';
    case 'timeout':
      return `Time's up.${inRed}`;
  }
}

const OUTCOME_HEADLINE: Record<ThreatOutcome, string> = {
  cleared: 'Every move answered correctly',
  missed: 'A threat was missed',
  wrong_arrow: 'The arrow was not the threat',
  false_alarm: 'False alarm: that move threatens nothing',
  timeout: 'Time ran out',
};

// D-70: a window that ran to its end with a smaller threat drawn somewhere is cleared, but not
// "answered correctly".
const CLEARED_WITH_SMALLER_HEADLINE = 'Every move answered, but a bigger threat was missed';

/**
 * `results`: the window's answers, to tell a clean clear from one with a smaller threat. Phase 283:
 * a window is played through, so it can hold several wrong answers. The outcome names the first
 * one only, and the headline then counts the right answers instead.
 */
export function outcomeHeadline(outcome: ThreatOutcome, results: readonly ThreatResult[] = []): string {
  if (outcome === 'cleared' && results.includes('smaller_threat')) return CLEARED_WITH_SMALLER_HEADLINE;
  const wrong = results.filter((result) => resultTone(result) === 'wrong').length;
  if (outcome === 'cleared' || wrong <= 1) return OUTCOME_HEADLINE[outcome];
  return `${results.length - wrong} of ${results.length} moves answered correctly`;
}

/** Full marks. A smaller threat (D-70) is not: see `resultTone`. */
export function isCorrect(result: ThreatResult): boolean {
  return result === 'caught' || result === 'correct_none' || result === 'accepted_unclear';
}

export type ResultTone = 'correct' | 'partial' | 'wrong';

/** How a grade reads on screen: its colour, sound and chip mark. */
export function resultTone(result: ThreatResult): ResultTone {
  if (isCorrect(result)) return 'correct';
  return result === 'smaller_threat' ? 'partial' : 'wrong';
}

// ---------------------------------------------------------------------------
// Window reducer
// ---------------------------------------------------------------------------

export interface WindowView {
  startFen: string;
  orientation: 'white' | 'black';
  priorUci: string | null;
  isOwn: boolean;
  /** The moves on the board, from the start position. */
  shown: string[];
  answered: number;
  windowPoints: number;
}

export interface PromptView {
  idx: number;
  path: string[];
  /** performance.now() of the server's deadline (it already counts the animation allowance). */
  deadline: number;
}

/** A question on screen: its clock runs from `startedAt` until the prompt's deadline. */
export interface QuestionClock {
  startedAt: number;
  durationMs: number;
}

/**
 * The last graded answer: held on the question's own board with its points badge, then shown
 * while the next question's moves play (or before the solution).
 */
export interface GradeFlash {
  result: ThreatResult;
  points: number;
  arrow: string | null;
  /** Unique per answer, so the points badge re-mounts. */
  id: string;
}

/** The better-move step (Phase 282 D-33): its task and the grade of the question before it. */
export interface BetterMoveStepView {
  task: ThreatBetterMoveTask;
  result: ThreatResult;
  points: number;
}

export type WindowState =
  | { phase: 'loading' }
  | { phase: 'ready'; win: WindowView }
  | { phase: 'beginning'; win: WindowView }
  | { phase: 'animating'; win: WindowView; prompt: PromptView; flash: GradeFlash | null }
  | {
      phase: 'question';
      win: WindowView;
      prompt: PromptView;
      flash: GradeFlash | null;
      clock: QuestionClock;
    }
  | { phase: 'grading'; win: WindowView; prompt: PromptView; arrow: string | null; clock: QuestionClock }
  | { phase: 'holding'; win: WindowView; prompt: PromptView; flash: GradeFlash }
  | { phase: 'closing'; win: WindowView; flash: GradeFlash; task: ThreatBetterMoveTask | null }
  | { phase: 'better_move'; win: WindowView; step: BetterMoveStepView }
  | { phase: 'better_move_grading'; win: WindowView; step: BetterMoveStepView; playedUci: string }
  | { phase: 'better_move_feedback'; win: WindowView; step: BetterMoveStepView; response: BetterMoveResponse }
  | { phase: 'ended'; win: WindowView }
  | { phase: 'error'; message: string };

export type WindowEvent =
  | { type: 'LOADED'; response: ThreatWindowStartResponse; now: number }
  | { type: 'READY' }
  | { type: 'ANIMATE_TICK'; now: number }
  | { type: 'SUBMIT'; arrow: string | null }
  | { type: 'RESYNC' }
  | { type: 'GRADED'; response: ThreatAnswerResponse; now: number }
  | { type: 'HOLD_DONE' }
  | { type: 'CLOSING_DONE' }
  | { type: 'BETTER_MOVE_SUBMITTED'; playedUci: string }
  | { type: 'BETTER_MOVE_GRADED'; response: BetterMoveResponse }
  | { type: 'BETTER_MOVE_DONE' }
  | { type: 'FAILED'; message: string };

function promptView(prompt: ThreatPrompt, now: number): PromptView {
  return { idx: prompt.question_idx, path: prompt.path_ucis, deadline: now + prompt.timer_remaining_ms };
}

const QUESTION_MS = QUESTION_SECONDS * MS_PER_SECOND;

function clockAt(prompt: PromptView, now: number): QuestionClock {
  return { startedAt: now, durationMs: Math.min(QUESTION_MS, Math.max(0, prompt.deadline - now)) };
}

function windowView(response: ThreatWindowStartResponse): WindowView {
  return {
    startFen: response.start_fen,
    orientation: response.orientation,
    priorUci: response.prior_uci,
    isOwn: response.is_own,
    shown: response.prompt?.path_ucis ?? response.shown_ucis,
    answered: response.answered.length,
    windowPoints: response.window_points,
  };
}

/** A window whose questions are over: its better move is still to be played, or it has ended. */
function afterLastAnswer(response: ThreatWindowStartResponse, win: WindowView): WindowState {
  const last = response.answered.at(-1);
  if (response.better_move === null || last === undefined) return { phase: 'ended', win };
  const step = { task: response.better_move, result: last.result, points: last.points_awarded };
  return { phase: 'better_move', win, step };
}

/**
 * `gateShown`: the moves on the board at the Ready gate this response answers (a begin), else
 * null (a start or a reload).
 */
function loaded(response: ThreatWindowStartResponse, now: number, gateShown: string[] | null): WindowState {
  const win = windowView(response);
  if (response.outcome !== null) return afterLastAnswer(response, win);
  if (response.prompt === null) return { phase: 'ready', win };
  const prompt = promptView(response.prompt, now);
  // The begin response plays the moves toward its question (D-09): from the start position at the
  // first gate, from the last answered question at a gate between two questions (Phase 283).
  if (gateShown !== null) return { phase: 'animating', win: { ...win, shown: gateShown }, prompt, flash: null };
  // A reload of a later open question shows it at once: the server's clock kept running.
  if (response.answered.length === 0) {
    return { phase: 'animating', win: { ...win, shown: [] }, prompt, flash: null };
  }
  return {
    phase: 'question',
    win: { ...win, shown: prompt.path },
    prompt,
    flash: null,
    clock: clockAt(prompt, now),
  };
}

function animateTick(state: Extract<WindowState, { phase: 'animating' }>, now: number): WindowState {
  const shown = state.prompt.path.slice(0, state.win.shown.length + 1);
  const win = { ...state.win, shown };
  return shown.length >= state.prompt.path.length
    ? { phase: 'question', win, prompt: state.prompt, flash: state.flash, clock: clockAt(state.prompt, now) }
    : { ...state, win };
}

function graded(
  state: Extract<WindowState, { phase: 'grading' }>,
  response: ThreatAnswerResponse,
  now: number,
): WindowState {
  const flash: GradeFlash = {
    result: response.result,
    points: response.points_awarded,
    arrow: state.arrow,
    id: `${state.prompt.idx}`,
  };
  const win = { ...state.win, answered: state.win.answered + 1, windowPoints: response.window_points };
  if (response.window_ended || response.next_prompt === null) {
    return { phase: 'closing', win, flash, task: response.better_move };
  }
  // The server's clock allows FEEDBACK_HOLD_MS after every answer (Phase 283 D-19: the grade, the
  // points badge and a drawn arrow stay up, whatever the answer was) and MOVE_ANIMATION_MS per
  // move, counted from the grade. Any other wait here would come out of the next question's time.
  const prompt = promptView(response.next_prompt, now);
  return { phase: 'holding', win, prompt, flash };
}

/** The last grade was on screen long enough: the better move, or the solution without one. */
function closed(state: Extract<WindowState, { phase: 'closing' }>): WindowState {
  const { win, flash, task } = state;
  if (task === null) return { phase: 'ended', win };
  return { phase: 'better_move', win, step: { task, result: flash.result, points: flash.points } };
}

export function windowReducer(state: WindowState, event: WindowEvent): WindowState {
  switch (event.type) {
    case 'LOADED':
      return loaded(event.response, event.now, state.phase === 'beginning' ? state.win.shown : null);
    case 'FAILED':
      return { phase: 'error', message: event.message };
    case 'READY':
      return state.phase === 'ready' ? { phase: 'beginning', win: state.win } : state;
    case 'ANIMATE_TICK':
      return state.phase === 'animating' ? animateTick(state, event.now) : state;
    case 'SUBMIT':
      return state.phase === 'question'
        ? { phase: 'grading', win: state.win, prompt: state.prompt, arrow: event.arrow, clock: state.clock }
        : state;
    case 'RESYNC':
      return { phase: 'loading' };
    case 'GRADED':
      return state.phase === 'grading' ? graded(state, event.response, event.now) : state;
    case 'HOLD_DONE':
      return state.phase === 'holding' ? { ...state, phase: 'animating' } : state;
    case 'CLOSING_DONE':
      return state.phase === 'closing' ? closed(state) : state;
    case 'BETTER_MOVE_SUBMITTED':
      return state.phase === 'better_move'
        ? { phase: 'better_move_grading', win: state.win, step: state.step, playedUci: event.playedUci }
        : state;
    case 'BETTER_MOVE_GRADED':
      return state.phase === 'better_move_grading'
        ? { phase: 'better_move_feedback', win: state.win, step: state.step, response: event.response }
        : state;
    case 'BETTER_MOVE_DONE':
      return state.phase === 'better_move_feedback' ? { phase: 'ended', win: state.win } : state;
  }
}

/** The board position of a window state (the start position with the shown moves played). */
export function windowFen(win: WindowView): string {
  return applyUcis(win.startFen, win.shown);
}

/** The last move on the board, for the highlight: the last shown move, else the prior move. */
export function lastShownUci(win: WindowView): string | null {
  return win.shown.at(-1) ?? win.priorUci;
}
