/**
 * Wire types of the blunder-check drill API (Phase 249).
 *
 * Hand-mirrored from `app/schemas/blunder_check.py`: field names and the string
 * literal unions match the Pydantic models exactly. The server owns every grade
 * and every point total (Pitfall 13), so the client never derives either.
 */

import type { TrainMoveTier } from '@/lib/trainScore';
import type { TimeControlBucket } from '@/types/endgames';
import type { FacepalmType } from '@/types/library';
import type { ServerGradedMove, TacticSlot } from '@/types/train';

export type WindowOutcome = 'cleared' | 'caught' | 'missed' | 'false_alarm';
export type WindowState = 'pending' | 'active' | 'ended';
export type AnswerKind = 'safe' | 'blunder' | 'timeout';
export type AnswerResult =
  | 'correct_safe'
  | 'false_alarm'
  | 'caught'
  | 'missed'
  | 'timeout_safe'
  | 'timeout_blunder';

/** Progress of one window: the outcome is known only once the window has ended. */
export interface WindowProgress {
  position: number;
  state: WindowState;
  outcome: WindowOutcome | null;
  points_scored: number;
}

/** Session header plus the per-window progress strip. */
export interface BlunderCheckSessionResponse {
  session_id: number;
  window_count: number;
  /** Lowest position still to play (its better move included); null when there is none or the session is completed. */
  current_position: number | null;
  session_points: number;
  windows: WindowProgress[];
  /** The last answer or better move completes the session, so its last solution is still on screen then. */
  completed: boolean;
}

/** The one judged move the user must rate right now; its UCI is the arrow on the board. */
export interface Prompt {
  move_index: number;
  move_uci: string;
}

/** A judged move already answered, with the opponent reply that followed it (if any). */
export interface AnsweredMove {
  move_index: number;
  move_uci: string;
  reply_uci: string | null;
  result: AnswerResult;
  points_awarded: number;
}

/** Window start (or reload) and begin: the lead-in, the answered moves so far and the single open prompt. */
export interface WindowStartResponse {
  position: number;
  start_fen: string;
  orientation: 'white' | 'black';
  lead_in_ucis: string[];
  /** The game move that led to `start_fen` (last-move highlight on the Ready gate), or null. */
  prior_uci: string | null;
  answered: AnsweredMove[];
  prompt: Prompt;
  timer_remaining_ms: number;
  move_timer_seconds: number;
  window_points: number;
  session_points: number;
  /**
   * Set only on a reload after a caught or missed blunder whose better move is still open:
   * `answered` then ends with the blunder move and `prompt` repeats it.
   */
  better_move: BetterMoveTask | null;
  /**
   * True while the window waits on its Ready gate (no open prompt row, so no clock runs):
   * `prompt` is then the gate's judged move (the first on a fresh window, the next one after
   * the server settled a stale prompt), `answered` holds the moves already played and
   * `timer_remaining_ms` is the full countdown the prompt will get. False on begin and on
   * reloads after Ready.
   */
  awaiting_ready: boolean;
  /**
   * The window's outcome when this response describes an ended window: a stale timeout that
   * ended it gives 'missed' or 'cleared', a caught or missed window waiting for its better
   * move gives 'caught' or 'missed'. Null otherwise.
   */
  outcome: WindowOutcome | null;
}

/** One answer to the open prompt; the server grades it. */
export interface AnswerRequest {
  move_index: number;
  answer: AnswerKind;
  client_elapsed_ms: number;
}

/** The better-move task, handed out when a blunder window ends on the blunder, caught or missed. */
export interface BetterMoveTask {
  fen: string;
  key_uci: string;
  server_graded_moves: ServerGradedMove[];
}

/** The server's grade for one answer plus what the user may see next. */
export interface AnswerResponse {
  move_index: number;
  result: AnswerResult;
  points_awarded: number;
  window_points: number;
  session_points: number;
  window_ended: boolean;
  outcome: WindowOutcome | null;
  reply_uci: string | null;
  next_prompt: Prompt | null;
  timer_remaining_ms: number | null;
  better_move: BetterMoveTask | null;
}

/** One finished window in the session result. */
export interface WindowResultItem {
  position: number;
  outcome: WindowOutcome;
  points_scored: number;
  points_possible: number;
}

/** Finished session: points, points possible and Score %. */
export interface SessionResultResponse {
  session_id: number;
  session_points: number;
  points_possible: number;
  score_pct: number;
  windows: WindowResultItem[];
}

/** The better-move grade of one off-key move, the same three tiers as personalized puzzles. */
export type BetterMoveTier = TrainMoveTier;

/** The better move the user played; `client_tier` is the phone's reading for an off-key move. */
export interface BetterMoveRequest {
  played_uci: string;
  client_tier: BetterMoveTier;
}

/** The server's grade of the better move: the tier decides the points (+1 / +1 / +0: an inaccuracy counts in full). */
export interface BetterMoveResponse {
  tier: BetterMoveTier;
  points_awarded: number;
  window_points: number;
  session_points: number;
}

/** Neutral facts of a stranger's game (D-09): no usernames, emails or user ids. */
export interface GameInfo {
  time_control_str: string | null;
  time_control_bucket: TimeControlBucket | null;
  played_at: string | null;
  mover_rating: number | null;
}

export type BlunderWindowCase = 'allowed' | 'pure_miss' | 'mixed';

/** What the blunder allowed or missed (Phase 261 D-09), for the one-line type description. */
export type BlunderTypeLine =
  | 'allowed_material'
  | 'allowed_mate'
  | 'missed_material'
  | 'missed_mate';

/** The avatar feedback after a caught or missed blunder (Phase 261 D-03). */
export interface BlunderFeedback {
  /** The Facepalm score snapshotted when the window was served (D-04), raw 0..1. */
  score: number;
  /**
   * The blunder's facepalm type from the same snapshot (264 D-23): with the score, the line's
   * badge opens the facepalm popover. Absent on a solution cached before the field existed.
   */
  facepalm_type?: FacepalmType | null;
  type_line: BlunderTypeLine | null;
  /** True for a subtle blunder: shown as the "hard to catch" line (D-07). */
  hard_to_catch: boolean;
}

/** Solution of a caught or missed blunder window. */
export interface BlunderSolution {
  kind: 'blunder';
  outcome: 'caught' | 'missed';
  is_own: boolean;
  window_case: BlunderWindowCase;
  game_id: number | null;
  analysis_ply: number;
  fen: string;
  blunder_uci: string;
  key_uci: string;
  better_move_uci: string | null;
  better_move_tier: BetterMoveTier | null;
  /** The server-graded moves at the blunder position (the key included), best first. */
  server_graded_moves: ServerGradedMove[];
  game_info: GameInfo | null;
  window_points: number;
  /** The breakdown of `window_points`: the safe calls before the blunder. */
  safe_points: number;
  /** The points for calling the blunder (0 when it was missed). */
  blunder_points: number;
  /** The points of the better move, null when none was played. */
  better_move_points: number | null;
  /** Null for a window served before Phase 261 (and a solution cached before the release). */
  feedback: BlunderFeedback | null;
  /**
   * The blunder's visible tactic tags (Phase 264), already gated by the server. OPTIONAL: a
   * solution cached before the release has neither field.
   */
  allowed_tactic?: TacticSlot | null;
  missed_tactic?: TacticSlot | null;
  /** The window was missed because the blunder move's timer ran out: no call was made. Optional as above. */
  timed_out?: boolean;
  /**
   * Phase 280: set when the window was a second or third chance at a blunder the user let
   * through before. Only the ended window says so; nothing names a repeat during play.
   * Optional as above.
   */
  second_chance?: SecondChance | null;
}

/** A repeat's place in its chain (Phase 280): the attempt and when the blunder was first missed. */
export interface SecondChance {
  /** 2 = second chance, 3 = third and last chance. */
  attempt: 2 | 3;
  /** ISO time of the first miss; null when the game was deleted since. */
  first_missed_at: string | null;
}

/** Solution of a cleared herring window: every judged move was fine. */
export interface HerringSolution {
  kind: 'herring';
  outcome: 'cleared';
  is_own: boolean;
  game_id: number | null;
  analysis_ply: number;
  fen: string;
  /** Every ply from `fen` on, the judged moves and the replies between them, in order. */
  sequence_ucis: string[];
  game_info: GameInfo | null;
  window_points: number;
}

/**
 * Solution of a false alarm: the flagged move, its game and the best move at its position.
 * Never the window's case or the blunder the user did not reach (D-10).
 */
export interface FalseAlarmSolution {
  kind: 'false_alarm';
  outcome: 'false_alarm';
  is_own: boolean;
  game_id: number | null;
  analysis_ply: number;
  flagged_uci: string;
  fen: string;
  /** Stockfish's stored best move at the flagged position, null when there is none. */
  key_uci: string | null;
  game_info: GameInfo | null;
  window_points: number;
}

/** A solution that shows lines: a caught or missed blunder, or a false alarm. */
export type LinesSolution = BlunderSolution | FalseAlarmSolution;

export type WindowSolution = BlunderSolution | HerringSolution | FalseAlarmSolution;
