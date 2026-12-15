/**
 * Threat Check drill logic (Phase 273): pure helpers and the window reducer.
 *
 * The board shows the question position with the player to move; the answer is an OPPONENT move
 * drawn as an arrow (D-11), legal once the player passes. The piece never moves. Grading is the
 * server's: nothing here knows the key (AC-9).
 *
 * Window flow (D-09): Ready gate (the position before the opponent's move, untimed) -> the moves
 * toward the question animate -> the question with its clock -> the graded answer's feedback ->
 * the next question's moves, or the window's end and its solution.
 */

import { Chess } from 'chess.js';
import { applyUcis } from '@/lib/blunderCheckDrill';
import { QUESTION_SECONDS } from '@/generated/threatCheck';
import type {
  ThreatAnswerResponse,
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

/** `results`: the window's answers, to tell a clean clear from one with a smaller threat. */
export function outcomeHeadline(outcome: ThreatOutcome, results: readonly ThreatResult[] = []): string {
  if (outcome === 'cleared' && results.includes('smaller_threat')) return CLEARED_WITH_SMALLER_HEADLINE;
  return OUTCOME_HEADLINE[outcome];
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

/** The last graded answer, shown while the next question's moves play (or before the solution). */
export interface GradeFlash {
  result: ThreatResult;
  points: number;
  arrow: string | null;
  /** Unique per answer, so the points badge re-mounts. */
  id: string;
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
  | { phase: 'closing'; win: WindowView; flash: GradeFlash; outcome: ThreatOutcome }
  | { phase: 'ended'; win: WindowView }
  | { phase: 'error'; message: string };

export type WindowEvent =
  | { type: 'LOADED'; response: ThreatWindowStartResponse; now: number }
  | { type: 'READY' }
  | { type: 'ANIMATE_TICK'; now: number }
  | { type: 'SUBMIT'; arrow: string | null }
  | { type: 'RESYNC' }
  | { type: 'GRADED'; response: ThreatAnswerResponse; now: number }
  | { type: 'CLOSING_DONE' }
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

function loaded(response: ThreatWindowStartResponse, now: number): WindowState {
  const win = windowView(response);
  if (response.outcome !== null) return { phase: 'ended', win };
  if (response.prompt === null) return { phase: 'ready', win };
  const prompt = promptView(response.prompt, now);
  // The begin response plays the moves toward the first question (D-09). A reload of a later
  // open question shows it at once: the server's clock kept running.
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
    return { phase: 'closing', win, flash, outcome: response.outcome ?? 'cleared' };
  }
  // The next moves animate at once, with the grade on screen: the server's clock allows
  // MOVE_ANIMATION_MS per move from the grade, so no extra hold may come before them.
  return { phase: 'animating', win, prompt: promptView(response.next_prompt, now), flash };
}

export function windowReducer(state: WindowState, event: WindowEvent): WindowState {
  switch (event.type) {
    case 'LOADED':
      return loaded(event.response, event.now);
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
    case 'CLOSING_DONE':
      return state.phase === 'closing' ? { phase: 'ended', win: state.win } : state;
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
