/**
 * blunderCheckDrill: the pure state machine of the blunder-check drill (Phase 249).
 *
 * One window runs: loading -> Ready gate -> lead-in replay -> prompt -> grading -> feedback ->
 * (move + reply -> next prompt) ... -> window ended. The Ready gate is untimed: the server
 * issues the gate's prompt and starts its clock only at begin (L-05). The gate stands before
 * move 1 on a fresh window, or mid-sequence on the position reached so far when the server
 * settled a stale prompt on resume; a stale timeout that ended the window resumes straight onto
 * its solution (quick 261119-x7t). A blunder, caught or missed, then asks
 * for a better move (better_move -> grading -> feedback); every ended window ends on its
 * solution screen (solution_loading -> solution). After the last window the session is
 * finished. The reducer is pure: no timers, no I/O. The component that hosts it
 * (BlunderCheckTab and the drill under it) schedules the ticks with the constants
 * below and feeds the server's responses back in as events. Points are always the
 * server's numbers (Pitfall 13), never derived here.
 */

import { Chess } from 'chess.js';
import type { TrainPointsFlashState } from '@/components/train/TrainPointsFlash';
import { applyUciMoveFen } from '@/lib/engine/treeCommon';
import type { SoundEvent } from '@/lib/sounds';
import type {
  AnswerKind,
  AnsweredMove,
  AnswerResponse,
  BetterMoveResponse,
  BetterMoveTask,
  BetterMoveTier,
  BlunderCheckSessionResponse,
  Prompt,
  SessionResultResponse,
  WindowOutcome,
  WindowSolution,
  WindowStartResponse,
} from '@/types/blunderCheck';

/** Delay before the first lead-in ply is replayed once the server has begun the window (Ready). */
export const LEAD_IN_START_DELAY_MS = 400;
/** Gap between two lead-in plies; the last gap hands over to the prompt. */
export const LEAD_IN_PLY_INTERVAL_MS = 700;
/** Gap between feedback end and the prompted move, and between that move and the reply. */
export const MOVE_REPLY_DELAY_MS = 600;
/** How long the graded answer's feedback stays up before the move and reply are played. */
export const FEEDBACK_DISPLAY_MS = 900;
/**
 * Mirrors the backend `PROMPT_ANIMATION_ALLOWANCE_S` (app/services/blunder_check_grading.py):
 * the server stamps `prompted_at` when it issues a prompt, so every client animation
 * between that stamp and the countdown start (a fresh window's start delay and lead-in
 * plies, or after an answer the feedback, the move and the reply) must fit inside this
 * budget, or the user loses real time (D-12, D-18).
 */
export const PROMPT_ANIMATION_BUDGET_MS = 3000;

/** The user-facing name of each window outcome (outcome panel and end screen). */
export const WINDOW_OUTCOME_LABELS: Record<WindowOutcome, string> = {
  cleared: 'Clear',
  caught: 'Caught',
  missed: 'Missed',
  false_alarm: 'False alarm',
};

const UNEXPECTED_RESPONSE_MESSAGE = 'Unexpected blunder-check response';
export const MS_PER_SECOND = 1000;
/** Remaining share of the move's time at or below which the countdown turns amber. */
const TIMER_WARN_FRACTION = 2 / 3;
/** Remaining share at or below which it turns red; the low-time sound starts here too. */
const TIMER_DANGER_FRACTION = 1 / 3;

/** The countdown's color band: equal thirds of the move's time (4 s each at 12 s). */
export type TimerZone = 'safe' | 'warn' | 'danger';

/**
 * Which third of the move's time is left (Phase 251 UAT). The ring colors by it, and the drill
 * starts the low-time sound on `danger`, so the sound always plays as the ring turns red.
 */
export function timerZone(remainingMs: number, totalMs: number): TimerZone {
  if (remainingMs <= totalMs * TIMER_DANGER_FRACTION) return 'danger';
  if (remainingMs <= totalMs * TIMER_WARN_FRACTION) return 'warn';
  return 'safe';
}

/**
 * The FEN after playing `ucis` from `startFen`. Throws on an illegal move: the server's
 * lines are legal, so an illegal one is a broken payload and must not draw a wrong board.
 */
export function applyUcis(startFen: string, ucis: readonly string[]): string {
  let fen = startFen;
  for (const uci of ucis) {
    const next = applyUciMoveFen(fen, uci);
    if (next === null) throw new Error('Illegal move in blunder-check line');
    fen = next;
  }
  return fen;
}

/** The session the drill is running, fixed once it is composed or resumed. */
export interface DrillSession {
  sessionId: number;
  windowCount: number;
}

/** What the board needs for the current window. */
export interface DrillWindow {
  position: number;
  startFen: string;
  orientation: 'white' | 'black';
  /** The replayed plies before the first judged move. */
  leadInUcis: readonly string[];
  /** Every UCI already played on the board, in order, starting from `startFen`. */
  shownUcis: readonly string[];
  /** The game move that led to `startFen`: the last-move highlight while nothing is shown yet. */
  priorUci: string | null;
  /** The full per-move countdown (the ring's 100%), from the server's move_timer_seconds. */
  moveTimerMs: number;
}

/** Fields every in-window phase carries. */
interface InWindow {
  session: DrillSession;
  sessionPoints: number;
  window: DrillWindow;
}

/** What every phase after the window's last answer carries (the better move, then the solution). */
interface WindowEnded extends InWindow {
  prompt: Prompt;
  graded: AnswerResponse;
  outcome: WindowOutcome;
}

export type DrillState =
  | { phase: 'idle' }
  | { phase: 'loading_window'; session: DrillSession; position: number; sessionPoints: number }
  // Start position shown, waiting for Ready: nothing plays and nothing is answerable.
  | ({ phase: 'ready_gate'; prompt: Prompt; timerMs: number } & InWindow)
  // Ready pressed, the begin request is in flight.
  | ({ phase: 'beginning'; prompt: Prompt; timerMs: number } & InWindow)
  | ({ phase: 'lead_in'; prompt: Prompt; timerMs: number } & InWindow)
  | ({ phase: 'prompt'; prompt: Prompt; timerMs: number } & InWindow)
  | ({ phase: 'grading'; prompt: Prompt } & InWindow)
  | ({ phase: 'feedback'; prompt: Prompt; graded: AnswerResponse } & InWindow)
  | ({
      phase: 'advancing';
      prompt: Prompt;
      graded: AnswerResponse;
      /** 0: the prompted move is next to be shown; 1: the opponent's reply is. */
      step: 0 | 1;
    } & InWindow)
  | ({ phase: 'better_move'; task: BetterMoveTask } & WindowEnded)
  | ({ phase: 'better_move_grading'; task: BetterMoveTask; playedUci: string } & WindowEnded)
  | ({
      phase: 'better_move_feedback';
      task: BetterMoveTask;
      playedUci: string;
      betterMove: BetterMoveResponse;
    } & WindowEnded)
  | ({ phase: 'solution_loading' } & WindowEnded)
  | ({ phase: 'solution'; solution: WindowSolution } & WindowEnded)
  | { phase: 'finishing'; session: DrillSession; position: number; sessionPoints: number }
  | { phase: 'session_end'; result: SessionResultResponse }
  | { phase: 'error'; message: string };

export type DrillEvent =
  | { type: 'SESSION_READY'; session: BlunderCheckSessionResponse }
  | { type: 'SESSION_RESYNCED'; session: BlunderCheckSessionResponse }
  | { type: 'WINDOW_LOADED'; response: WindowStartResponse }
  | { type: 'READY_CONFIRMED' }
  | { type: 'WINDOW_BEGUN'; response: WindowStartResponse }
  | { type: 'LEAD_IN_TICK' }
  | { type: 'ANSWER_SUBMITTED'; answer: AnswerKind }
  | { type: 'ANSWER_GRADED'; response: AnswerResponse }
  | { type: 'FEEDBACK_DONE' }
  | { type: 'BETTER_MOVE_SUBMITTED'; playedUci: string }
  | { type: 'BETTER_MOVE_GRADED'; response: BetterMoveResponse }
  | { type: 'SOLUTION_LOADED'; solution: WindowSolution }
  | { type: 'ADVANCE_TICK' }
  | { type: 'NEXT_WINDOW' }
  | { type: 'SESSION_FINISHED'; result: SessionResultResponse }
  | { type: 'FAILED'; message: string }
  | { type: 'RESET' };

export const initialDrillState: DrillState = { phase: 'idle' };

/** The 409 `detail` when the client's prompt is no longer the open one: re-fetch the window. */
export const STALE_PROMPT_DETAIL = 'stale_prompt';
/** The 409 `detail`s that say the session moved on elsewhere: re-fetch the session's progress. */
export const SESSION_MOVED_DETAILS: readonly string[] = ['window_ended', 'previous_window_open'];
/** The 409 `detail` of a session that was finished elsewhere: nothing is left to play here. */
export const SESSION_CLOSED_DETAIL = 'session_closed';
/** The 409 `detail` of a finish refused because the session still has open windows (it grew elsewhere). */
export const WINDOWS_OPEN_DETAIL = 'windows_open';
/** Every 409 `detail` the drill recovers from by itself, so none of them is a bug to report. */
export const RECOVERABLE_CONFLICT_DETAILS: readonly string[] = [
  STALE_PROMPT_DETAIL,
  ...SESSION_MOVED_DETAILS,
  SESSION_CLOSED_DETAIL,
];

/** A freshly composed or resumed session: load its current window, or finish it when none is left open. */
function sessionReady(response: BlunderCheckSessionResponse): DrillState {
  const session: DrillSession = {
    sessionId: response.session_id,
    windowCount: response.window_count,
  };
  if (response.current_position === null) {
    return {
      phase: 'finishing',
      session,
      position: response.window_count - 1,
      sessionPoints: response.session_points,
    };
  }
  return {
    phase: 'loading_window',
    session,
    position: response.current_position,
    sessionPoints: response.session_points,
  };
}

/**
 * The session moved on without this client (the same session played on another device):
 * restart from the server's progress, whatever window this client was on.
 *
 * Bug fix (FLAWCHESS-DJ): the client used to trust its own window counter. A phone left on a
 * window's solution asked for the next window after a desktop had already played it, the
 * server answered 409 `window_ended`, and the drill ended on the generic error screen.
 */
function sessionResynced(state: DrillState, response: BlunderCheckSessionResponse): DrillState {
  if (state.phase === 'idle' || state.phase === 'error' || state.phase === 'session_end') {
    return state;
  }
  return sessionReady(response);
}

/** The moves and replies already played on the board, in order. */
function answeredUcis(answered: readonly AnsweredMove[]): string[] {
  return answered.flatMap((move) =>
    move.reply_uci === null ? [move.move_uci] : [move.move_uci, move.reply_uci],
  );
}

/**
 * A reload onto a window that already ended: the better-move step for a caught or missed blunder,
 * else the window's solution. The ending answer's grade is rebuilt from the last answered row, and the
 * ending move itself was never played on the board (as after an in-session ending answer).
 *
 * Bug fix (Phase 249 review): the drill used to skip to the next sequence on a better-move
 * reload, so the better move's points could never be earned.
 * Bug fix (quick 261119-x7t): a stale prompt the server settled as a window-ending timeout
 * (missed on the blunder ply, cleared on a herring's last move) resumes onto the window's
 * solution instead of an error or a dead clock. Since quick 261123-lb8 a stale timeout on the
 * blunder resumes into the better-move step instead, like any other missed blunder.
 */
function endedWindowResumed(
  session: DrillSession,
  response: WindowStartResponse,
  outcome: WindowOutcome,
  task: BetterMoveTask | null,
): DrillState {
  const last = response.answered[response.answered.length - 1];
  if (last === undefined) return { phase: 'error', message: UNEXPECTED_RESPONSE_MESSAGE };
  const graded: AnswerResponse = {
    move_index: last.move_index,
    result: last.result,
    points_awarded: last.points_awarded,
    window_points: response.window_points,
    session_points: response.session_points,
    window_ended: true,
    outcome,
    reply_uci: null,
    next_prompt: null,
    timer_remaining_ms: null,
    better_move: task,
  };
  const ended: WindowEnded = {
    session,
    sessionPoints: response.session_points,
    window: {
      position: response.position,
      startFen: response.start_fen,
      orientation: response.orientation,
      leadInUcis: response.lead_in_ucis,
      // The ending move itself was never played on the board.
      shownUcis: [...response.lead_in_ucis, ...answeredUcis(response.answered.slice(0, -1))],
      priorUci: response.prior_uci,
      moveTimerMs: response.move_timer_seconds * MS_PER_SECOND,
    },
    prompt: response.prompt,
    graded,
    outcome,
  };
  if (task !== null) return { phase: 'better_move', task, ...ended };
  return { phase: 'solution_loading', ...ended };
}

/**
 * The window as the server describes it. A reload of an ended window goes back into its
 * better-move step or on to its solution. A window on its Ready gate (`awaiting_ready`) waits
 * there untimed: a fresh one shows nothing, a mid-sequence one (the server settled a stale
 * prompt) shows the lead-in and the answered moves with their replies. After Ready (or a reload
 * past it) the window resumes: with answers, or after a stale_prompt from grading (the server's
 * state wins), it goes straight to the prompt, because a replay would burn the user's real
 * countdown time; with none answered it replays its lead-in.
 */
function windowFromServer(
  session: DrillSession,
  response: WindowStartResponse,
  forceResume: boolean,
): DrillState {
  if (response.better_move !== null) {
    // The server names the outcome: 'caught', or 'missed' for a blunder let through (quick
    // 261123-lb8). The fallback keeps an older payload working.
    return endedWindowResumed(session, response, response.outcome ?? 'caught', response.better_move);
  }
  if (response.outcome !== null) {
    return endedWindowResumed(session, response, response.outcome, null);
  }
  const resumed = !response.awaiting_ready && (response.answered.length > 0 || forceResume);
  // Bug fix (quick 261119-x7t): a gate could only be the start position before. After a stale
  // prompt was settled it opens mid-sequence, on the position reached so far.
  const showsPlayedMoves = resumed || response.answered.length > 0;
  const window: DrillWindow = {
    position: response.position,
    startFen: response.start_fen,
    orientation: response.orientation,
    leadInUcis: response.lead_in_ucis,
    shownUcis: showsPlayedMoves
      ? [...response.lead_in_ucis, ...answeredUcis(response.answered)]
      : [],
    priorUci: response.prior_uci,
    moveTimerMs: response.move_timer_seconds * MS_PER_SECOND,
  };
  const common = {
    session,
    sessionPoints: response.session_points,
    window,
    prompt: response.prompt,
    // D-18: the server's remaining time, never topped up on a resume.
    timerMs: response.timer_remaining_ms,
  };
  if (response.awaiting_ready) return { phase: 'ready_gate', ...common };
  return resumed ? { phase: 'prompt', ...common } : { phase: 'lead_in', ...common };
}

/** The window just loaded (from loading, or re-fetched after a stale_prompt during grading). */
function windowLoaded(state: DrillState, response: WindowStartResponse): DrillState {
  if (state.phase !== 'loading_window' && state.phase !== 'grading') return state;
  return windowFromServer(state.session, response, state.phase === 'grading');
}

/** Ready pressed on the gate: the begin request goes out (a repeat press changes nothing). */
function readyConfirmed(state: DrillState): DrillState {
  if (state.phase !== 'ready_gate') return state;
  return { ...state, phase: 'beginning' };
}

/** The server began the window: its clock runs from now, so the lead-in replays. */
function windowBegun(state: DrillState, response: WindowStartResponse): DrillState {
  if (state.phase !== 'beginning') return state;
  // A begin response on the gate again would loop forever: treat it as a broken payload.
  if (response.awaiting_ready) return { phase: 'error', message: UNEXPECTED_RESPONSE_MESSAGE };
  return windowFromServer(state.session, response, false);
}

/** One lead-in step: show the next ply, or hand over to the prompt once all are shown. */
function leadInTick(state: DrillState): DrillState {
  if (state.phase !== 'lead_in') return state;
  const nextUci = state.window.leadInUcis[state.window.shownUcis.length];
  if (nextUci === undefined) return { ...state, phase: 'prompt' };
  return {
    ...state,
    window: { ...state.window, shownUcis: [...state.window.shownUcis, nextUci] },
  };
}

/** Accepted only while a prompt is open, so a late timeout after a click is ignored. */
function answerSubmitted(state: DrillState): DrillState {
  if (state.phase !== 'prompt') return state;
  const { session, sessionPoints, window, prompt } = state;
  return { phase: 'grading', session, sessionPoints, window, prompt };
}

function answerGraded(state: DrillState, response: AnswerResponse): DrillState {
  if (state.phase !== 'grading') return state;
  return {
    phase: 'feedback',
    session: state.session,
    // Always the server's totals (Pitfall 13).
    sessionPoints: response.session_points,
    window: state.window,
    prompt: state.prompt,
    graded: response,
  };
}

/**
 * The answer feedback is over. An open window plays the move and reply; an ended one goes to
 * the better-move step after a blunder, caught or missed (the server hands out the task only
 * then) or straight to its solution (cleared, false alarm).
 */
function answerFeedbackDone(state: Extract<DrillState, { phase: 'feedback' }>): DrillState {
  const { session, sessionPoints, window, prompt, graded } = state;
  if (!graded.window_ended) {
    return { phase: 'advancing', session, sessionPoints, window, prompt, graded, step: 0 };
  }
  if (graded.outcome === null) return { phase: 'error', message: UNEXPECTED_RESPONSE_MESSAGE };
  const ended: WindowEnded = {
    session,
    sessionPoints,
    window,
    prompt,
    graded,
    outcome: graded.outcome,
  };
  if (graded.better_move !== null) {
    return { phase: 'better_move', task: graded.better_move, ...ended };
  }
  return { phase: 'solution_loading', ...ended };
}

/** The better-move feedback is over: on to the solution. */
function betterMoveFeedbackDone(
  state: Extract<DrillState, { phase: 'better_move_feedback' }>,
): DrillState {
  const { session, sessionPoints, window, prompt, graded, outcome } = state;
  return { phase: 'solution_loading', session, sessionPoints, window, prompt, graded, outcome };
}

function feedbackDone(state: DrillState): DrillState {
  if (state.phase === 'feedback') return answerFeedbackDone(state);
  if (state.phase === 'better_move_feedback') return betterMoveFeedbackDone(state);
  return state;
}

/** The user played a legal move on the better-move board: it is graded next. */
function betterMoveSubmitted(state: DrillState, playedUci: string): DrillState {
  if (state.phase !== 'better_move') return state;
  return { ...state, phase: 'better_move_grading', playedUci };
}

/** The server's better-move grade: its totals replace the client's (Pitfall 13). */
function betterMoveGraded(state: DrillState, response: BetterMoveResponse): DrillState {
  if (state.phase !== 'better_move_grading') return state;
  return {
    ...state,
    phase: 'better_move_feedback',
    sessionPoints: response.session_points,
    betterMove: response,
  };
}

function solutionLoaded(state: DrillState, solution: WindowSolution): DrillState {
  if (state.phase !== 'solution_loading') return state;
  const { session, sessionPoints, window, prompt, graded, outcome } = state;
  return { phase: 'solution', session, sessionPoints, window, prompt, graded, outcome, solution };
}

/** Plays the prompted move on the first tick and the opponent's reply on the second, then prompts again. */
function advanceTick(state: DrillState): DrillState {
  if (state.phase !== 'advancing') return state;
  const { window, graded } = state;
  if (state.step === 0) {
    const shownUcis = [...window.shownUcis, state.prompt.move_uci];
    return { ...state, step: 1, window: { ...window, shownUcis } };
  }
  if (graded.next_prompt === null) return { phase: 'error', message: UNEXPECTED_RESPONSE_MESSAGE };
  const shownUcis =
    graded.reply_uci === null ? window.shownUcis : [...window.shownUcis, graded.reply_uci];
  return {
    phase: 'prompt',
    session: state.session,
    sessionPoints: state.sessionPoints,
    window: { ...window, shownUcis },
    prompt: graded.next_prompt,
    // The server's countdown for the fresh prompt.
    timerMs: graded.timer_remaining_ms ?? 0,
  };
}

/** The next window, or finishing after the last one. */
function nextWindow(state: DrillState): DrillState {
  if (state.phase !== 'solution') return state;
  const { session, sessionPoints } = state;
  const position = state.window.position;
  if (position + 1 < session.windowCount) {
    return { phase: 'loading_window', session, position: position + 1, sessionPoints };
  }
  return { phase: 'finishing', session, position, sessionPoints };
}

function sessionFinished(state: DrillState, result: SessionResultResponse): DrillState {
  if (state.phase !== 'finishing') return state;
  return { phase: 'session_end', result };
}

/**
 * The largest the drill board column grows to in the landscape band below lg, and the width of
 * the boardless session screens. On desktop the board fits the screen instead (Phase 268,
 * BlunderCheckStage); phones use the full width.
 */
export const BLUNDER_CHECK_BOARD_MAX_WIDTH_PX = 600;

/**
 * The gain badge's flight from the board to the session total in the progress row
 * (TrainPointsFlash, blunder-check pace): it pops in over the board, then flies and shrinks into the
 * header. The whole animation takes POINTS_FLIGHT_MS; the badge reaches the total at
 * POINTS_FLIGHT_LAND_MS (the keyframes' landing stop), which is when the total adds the
 * points up and the coins play. Both stay under FEEDBACK_DISPLAY_MS: a window's last
 * answer swaps the screen when the feedback ends.
 */
export const POINTS_FLIGHT_MS = 850;
export const POINTS_FLIGHT_LAND_MS = 780;

/** Length of the coin clip (`coin`, Coin.mp3). */
export const COIN_SOUND_MS = 500;
/**
 * A cleared herring's full-score sound waits for the last point's coin: the coin plays as
 * the badge lands, and the full-score sound follows once it has sounded.
 */
export const CLEARED_SOUND_DELAY_MS = POINTS_FLIGHT_LAND_MS + COIN_SOUND_MS;

/** Where a run of steps stands, "n of m". */
interface StepProgress {
  position: number;
  windowCount: number;
}

/** What the progress row above the board shows. */
export interface DrillProgress extends StepProgress {
  /** The session's points, the server's number (it already counts a gain still in the air). */
  total: number;
  /** The gain flying into the total right now, or null. */
  landing: TrainPointsFlashState | null;
}

/** The stage's progress: a running session, or the steps of the rules (no points). */
export type StageProgress = DrillProgress | StepProgress;

/** The id suffix of a better move's landing (answered moves use their move index). */
const BETTER_MOVE_LANDING_ID = 'better';

/**
 * The gain of the phase on screen, or null when no points are flying in.
 *
 * Owner decision 2026-11-29: points used to wait in the sequence's pot and were banked into the
 * total on Next, because a timeout could still take them away. Timeouts now just score 0, so
 * every point is final when awarded and flies straight into the total, as in personalized
 * puzzles.
 */
function landingOf(state: Extract<DrillState, { window: DrillWindow }>): TrainPointsFlashState | null {
  const prefix = `${state.session.sessionId}:${state.window.position}`;
  switch (state.phase) {
    // Kept through the move + reply, so the landing is not cut short.
    case 'feedback':
    case 'advancing':
      return state.graded.points_awarded > 0
        ? { points: state.graded.points_awarded, id: `${prefix}:${state.graded.move_index}` }
        : null;
    case 'better_move_feedback':
      return state.betterMove.points_awarded > 0
        ? { points: state.betterMove.points_awarded, id: `${prefix}:${BETTER_MOVE_LANDING_ID}` }
        : null;
    default:
      return null;
  }
}

/** The progress of the running session, or null on the start, error and end screens. */
export function drillProgress(state: DrillState): DrillProgress | null {
  switch (state.phase) {
    // The end screen (session_end) carries its own points and Score %.
    case 'idle':
    case 'error':
    case 'session_end':
      return null;
    case 'loading_window':
    case 'finishing':
      return {
        position: state.position,
        windowCount: state.session.windowCount,
        total: state.sessionPoints,
        landing: null,
      };
    default:
      return {
        position: state.window.position,
        windowCount: state.session.windowCount,
        total: state.sessionPoints,
        landing: landingOf(state),
      };
  }
}

const UCI_SQUARE_LENGTH = 2;

/**
 * The sound of playing `uci` from `fen` (check wins over capture, else a plain move: the
 * bot game's taxonomy), or null for an illegal move.
 */
export function moveSoundFor(fen: string, uci: string): SoundEvent | null {
  const chess = new Chess(fen);
  try {
    const move = chess.move({
      from: uci.slice(0, UCI_SQUARE_LENGTH),
      to: uci.slice(UCI_SQUARE_LENGTH, UCI_SQUARE_LENGTH * 2),
      promotion: uci.slice(UCI_SQUARE_LENGTH * 2) || undefined,
    });
    if (chess.inCheck()) return 'check';
    return move.captured !== undefined ? 'capture' : 'move';
  } catch {
    return null;
  }
}

/**
 * The tier the server decides for a better move without the phone's engine (D-17): the key
 * move is always good, and the server's graded moves carry their own tier. Null means the
 * move is off-key and the browser engine grades it (the same residual as personalized puzzles).
 */
export function serverDecidedTier(task: BetterMoveTask, playedUci: string): BetterMoveTier | null {
  if (playedUci === task.key_uci) return 'good';
  const graded = task.server_graded_moves.find((move) => move.uci === playedUci);
  return graded === undefined ? null : graded.tier;
}

export function drillReducer(state: DrillState, event: DrillEvent): DrillState {
  switch (event.type) {
    case 'RESET':
      return initialDrillState;
    case 'FAILED':
      return { phase: 'error', message: event.message };
    case 'SESSION_READY':
      return state.phase === 'idle' ? sessionReady(event.session) : state;
    case 'SESSION_RESYNCED':
      return sessionResynced(state, event.session);
    case 'WINDOW_LOADED':
      return windowLoaded(state, event.response);
    case 'READY_CONFIRMED':
      return readyConfirmed(state);
    case 'WINDOW_BEGUN':
      return windowBegun(state, event.response);
    case 'LEAD_IN_TICK':
      return leadInTick(state);
    case 'ANSWER_SUBMITTED':
      return answerSubmitted(state);
    case 'ANSWER_GRADED':
      return answerGraded(state, event.response);
    case 'FEEDBACK_DONE':
      return feedbackDone(state);
    case 'BETTER_MOVE_SUBMITTED':
      return betterMoveSubmitted(state, event.playedUci);
    case 'BETTER_MOVE_GRADED':
      return betterMoveGraded(state, event.response);
    case 'SOLUTION_LOADED':
      return solutionLoaded(state, event.solution);
    case 'ADVANCE_TICK':
      return advanceTick(state);
    case 'NEXT_WINDOW':
      return nextWindow(state);
    case 'SESSION_FINISHED':
      return sessionFinished(state, event.result);
  }
}
