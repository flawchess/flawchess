/**
 * Wire types of the Threat Check API (Phase 273; a Train mode for everyone since Phase 282,
 * app/schemas/threat_check.py).
 *
 * Nothing sent before an answer carries a verdict or an accepted move (AC-9): a prompt holds the
 * moves toward the question, a grade holds its own result. The key arrives only with the
 * solution of an ended window.
 */

import type { GameMoveFlaw } from '@/types/train';

export type ThreatVerdict = 'threat' | 'unclear' | 'none';
export type ThreatAnswerKind = 'arrow' | 'no_threat' | 'timeout';
export type ThreatResult =
  | 'caught'
  | 'correct_none'
  | 'accepted_unclear'
  | 'missed'
  | 'wrong_arrow'
  | 'false_alarm'
  | 'timeout'
  // D-70: an arrow on a smaller threat than the key's. One point, and the window goes on.
  | 'smaller_threat';
export type ThreatOutcome = 'cleared' | 'missed' | 'wrong_arrow' | 'false_alarm' | 'timeout';
export type ThreatWindowState = 'pending' | 'active' | 'ended';

export interface ThreatWindowProgress {
  position: number;
  state: ThreatWindowState;
  outcome: ThreatOutcome | null;
  points_scored: number;
  /** Null until the window has ended: the number would give away how many questions hold a threat. */
  points_possible: number | null;
}

export interface ThreatCheckSessionResponse {
  session_id: number;
  window_count: number;
  current_position: number | null;
  session_points: number;
  windows: ThreatWindowProgress[];
  /** True when Start answered with today's finished session (one session per session day,
   * Phase 282 D-15): the client shows its score instead of a drill. */
  completed: boolean;
}

export interface ThreatPrompt {
  question_idx: number;
  /** Every move from the window's start position to the question (the opponent's move last). */
  path_ucis: string[];
  /** Until the server's deadline; includes the animation allowance of the moves still to play. */
  timer_remaining_ms: number;
}

export interface ThreatAnsweredQuestion {
  question_idx: number;
  result: ThreatResult;
  points_awarded: number;
  arrow_uci: string | null;
}

export interface ThreatWindowStartResponse {
  position: number;
  start_fen: string;
  orientation: 'white' | 'black';
  prior_uci: string | null;
  is_own: boolean;
  awaiting_ready: boolean;
  shown_ucis: string[];
  answered: ThreatAnsweredQuestion[];
  prompt: ThreatPrompt | null;
  question_seconds: number;
  window_points: number;
  session_points: number;
  outcome: ThreatOutcome | null;
}

export interface ThreatAnswerRequest {
  question_idx: number;
  kind: ThreatAnswerKind;
  arrow_uci: string | null;
  client_elapsed_ms: number | null;
}

export interface ThreatAnswerResponse {
  question_idx: number;
  result: ThreatResult;
  points_awarded: number;
  window_points: number;
  session_points: number;
  window_ended: boolean;
  outcome: ThreatOutcome | null;
  next_prompt: ThreatPrompt | null;
}

export interface ThreatSessionResult {
  session_id: number;
  session_points: number;
  points_possible: number;
  score_pct: number;
  windows: ThreatWindowProgress[];
}

export interface ThreatGradedLine {
  move: string;
  pv: string[];
  /** null for a forced material win outside the engine's lines (D-55). */
  es_after: number | null;
  gain: number | null;
  material: number | null;
  mate_ply: number | null;
  win_depth: number | null;
  kind: 'threat' | 'near' | 'quiet';
  /** D-55: the opponent forces the material or the mate (the material test). */
  forced: boolean;
  /** D-65: the move only takes away a capture the player could have made with profit. */
  parry: boolean;
  /** D-67: a forced win that another key move makes redundant (it wins as much, or the same pieces, sooner). */
  delay: boolean;
  /** D-70: what the move nets on its own square as a capture (the static exchange); 0 when it is no paying capture. */
  pays: number;
  /** D-70: a paying capture below the material tier: a real threat, but not the biggest, so no accepted arrow. */
  smaller: boolean;
}

/** Phase 282 D-13: the one-tap reasons of a report (mirrors `REPORT_REASONS` on the server). */
export type ThreatReportReason = 'not_a_threat' | 'threat_missed' | 'answer_should_count';

/** The trainer's disagreement with one question's key. */
export interface ThreatQuestionReport {
  reason: ThreatReportReason;
  comment: string | null;
}

export interface ThreatReportRequest extends ThreatQuestionReport {
  question_idx: number;
}

export interface ThreatSolutionQuestion {
  question_idx: number;
  /** D-40: the game ply of this question's position, where Analyze opens the game. */
  ply: number;
  /** The question position, the player to move. */
  fen: string;
  last_move_uci: string;
  verdict: ThreatVerdict;
  key_ucis: string[];
  lines: ThreatGradedLine[];
  answer: ThreatAnswerKind | null;
  arrow_uci: string | null;
  result: ThreatResult;
  points_awarded: number;
  points_possible: number;
  /** D-35: the drawn move's own line when it is not among `lines`. */
  arrow_line: ThreatGradedLine | null;
  /** Phase 282 D-13: the trainer's own report on this question, if one was sent. */
  report: ThreatQuestionReport | null;
}

export interface ThreatWindowSolution {
  is_own: boolean;
  game_id: number | null;
  kind: 'anchored' | 'threat_free';
  outcome: ThreatOutcome;
  orientation: 'white' | 'black';
  window_points: number;
  points_possible: number;
  questions: ThreatSolutionQuestion[];
  /**
   * Anchored window that reached its anchor: the game move and the reply that punished it
   * (D-42, own and foreign games); the move's ES cost for the trainer's own game only.
   */
  played_uci: string | null;
  played_cost: number | null;
  refutation_uci: string | null;
  /**
   * The game blunder as a flaw (tags, type line, facepalm score), for the avatar's game-move
   * line; null before the anchor and when the game or its flaw row is gone.
   */
  game_flaw: GameMoveFlaw | null;
}

/** D-68: the analysis board's threat arrows. The threats of the side that just moved at `fen`
 *  (UCI, the drill's key, unranked); empty when there is none or on a finished game. `smaller`
 *  (D-70) are the paying captures below the material tier: threats too, next to a bigger one. */
export interface PositionThreatsResponse {
  fen: string;
  threats: string[];
  smaller: string[];
}
