/**
 * Wire types of the Sparring API (Phase 288). Mirrors `app/schemas/sparring.py` field for field.
 */

import type { BELT_LADDER } from '@/generated/sparring';
import type { Rung } from '@/lib/personas/personaRegistry';
import type { DisagreeReason, DisagreeReportData } from '@/types/disagreeReport';
import type { ThreatResult } from '@/types/threatCheck';

/** Drill-only results are left out: a Sparring question has no clock of its own. */
export type SparringThreatResult = Exclude<ThreatResult, 'timeout'>;

/** Why nothing more is asked in this game (D10). */
export type SparringBankReason = 'decided' | 'limit';

/** Why a game does not count on the boards (D8). */
export type SparringNotRankedReason = 'no_rating' | 'bot_too_weak';

/** Where the player's rating comes from. */
export type SparringRatingSource = 'imported_games' | 'bot_games';

/** A move's quality after a critical question. Mirrors `MoveTier` in `app/services/train_score.py`. */
export type SparringMoveTier = 'good' | 'inaccuracy' | 'wrong';

export interface StartSparringRequest {
  /** Minted here; the finished game is stored under the same one. */
  game_uuid: string;
  user_color: 'white' | 'black';
  persona_id: string;
  /** The bot's rating as shown to the player. */
  bot_rating: number;
  /** Base seconds, as in `StoreBotGameRequest.tc_preset` ("600+5"). */
  tc_preset: string;
  check_threat: boolean;
  check_critical: boolean;
  check_blunder: boolean;
  live_feedback: boolean;
}

/** The local day a game belongs to (D7). */
export interface SparringDay {
  /** Games a day by the settings: the goal, and the most that can be started. */
  goal: number;
  /** Games of the day that count to the goal. */
  counted: number;
  /** Slots used, one per started game (see `TrainSparringModeProgress`). */
  slots_used: number;
  completed: boolean;
}

export interface SparringGameResponse {
  game_uuid: string;
  day: SparringDay;
  counts_points: boolean;
  counts_score: boolean;
  not_ranked: SparringNotRankedReason | null;
}

export type SparringAnswer = { kind: 'arrow'; arrow_uci: string } | { kind: 'none' };

/** Every request about a turn carries the game so far, so none depends on one that got lost. */
export interface SparringTurnRequest {
  moves: string[];
}

export interface SparringAnswerRequest extends SparringTurnRequest {
  answer: SparringAnswer;
}

export interface SparringMoveRequest extends SparringTurnRequest {
  move: string;
  /** "One critical move" (true) or "several" (false); null when the question was not shown. */
  guessed_critical: boolean | null;
  /** The client stopped waiting for the verdict (D2): the threat answer is unscored. */
  gave_up: boolean;
  /** The threat answer once more, for a server that never got it. */
  answer: SparringAnswer | null;
  /** For the record only (D-67): the moves tried under confirmation and not played, in order. */
  taken_back: string[];
  /** Time on the player's clock since the bot's move appeared, at each step; null without the step. */
  answer_ms: number | null;
  guess_ms: number | null;
  move_ms: number;
}

export interface SparringPoints {
  scored: number;
  possible: number;
}

export interface SparringThreatFeedback {
  result: SparringThreatResult;
  correct: boolean;
  points: SparringPoints;
  /** The bot has a threat that is too hard to ask for, so every answer was accepted (D-63): whether
   * the player's arrow was it. Absent in a game saved before this field existed. */
  hidden?: 'spotted' | 'missed' | null;
  /** Accepted because the bot has good moves and none of them stands out as the threat (D-69).
   * Absent in a game saved before this field existed. */
  no_clear_threat?: boolean;
}

export interface SparringCriticalFeedback {
  one_critical: boolean;
  correct: boolean;
  points: SparringPoints;
}

export interface SparringMoveFeedback {
  is_blunder: boolean;
  tier: SparringMoveTier | null;
  /** null when the move does not score: the points were banked before it (D10). 0 of 0 for a move that was
   * only safe, below 0 for a blunder that took back the turn's points (D-90). */
  points: SparringPoints | null;
}

/** What the player may know of a turn right now. The feedback fields need live feedback. */
export interface SparringTurnResponse {
  /** Moves played before the position. */
  ply: number;
  routine: boolean;
  asks_threat: boolean;
  graded: boolean;
  /** Known once graded. */
  ask_critical: boolean;
  banked: SparringBankReason | null;
  answered: boolean;
  late: boolean;
  moved: boolean;
  threat: SparringThreatFeedback | null;
  critical: SparringCriticalFeedback | null;
  move: SparringMoveFeedback | null;
  /** The points of the game so far. */
  points: SparringPoints | null;
}

/** One line of the result. */
export interface SparringCheckSummary {
  count: number;
  right: number;
  points: SparringPoints;
}

/** The statistics of a game that is over: in the result dialog and on the analysis board (D-78). */
export interface SparringScoreSheet {
  points: SparringPoints;
  /** null for a check that was off. */
  threat: SparringCheckSummary | null;
  critical_guess: SparringCheckSummary | null;
  critical_move: SparringCheckSummary | null;
  safe_move: SparringCheckSummary | null;
}

/** A belt that is earned, and stored on the server. */
export type EarnedBelt = (typeof BELT_LADDER)[number][0];
/** Everyone starts with the white belt. */
export type BeltColor = 'white' | EarnedBelt;

/** An earned belt of one row of bots (Phase 291). */
export interface SparringBeltKey {
  rung: Rung;
  belt: EarnedBelt;
}

export interface SparringBelt extends SparringBeltKey {
  /** The Score % of the game that earned it. */
  score: number;
  celebrated: boolean;
}

export interface SparringBeltsResponse {
  belts: SparringBelt[];
}

/** The belt a win earned, or the next one of its row and what the game lacked. */
export interface SparringGameBelt extends SparringBeltKey {
  outcome: 'earned' | 'too_low' | 'too_short' | 'checks_off';
}

export interface SparringSummaryResponse extends SparringScoreSheet {
  status: 'open' | 'finished' | 'abandoned';
  outcome: 'win' | 'loss' | 'draw' | null;
  banked: SparringBankReason | null;
  /** Turns whose grade is still on its way. */
  pending: number;
  /** The first turn that lost points (D-75), as moves played before it; null when none did. */
  first_lost_ply: number | null;
  counts_points: boolean;
  counts_score: boolean;
  not_ranked: SparringNotRankedReason | null;
  counts_to_goal: boolean;
  day: SparringDay;
  /** null: not a win, not judged yet, or nothing left to earn on this row. */
  belt: SparringGameBelt | null;
}

/** One turn on the analysis board (D9, D-70): the position after `ply` moves, the player to move. */
export interface SparringTurnReview {
  ply: number;
  threats: string[];
  smaller: string[];
  /** The player's arrow when it was no threat (D-74). */
  wrong_arrow: string | null;
  /** 0 of 0: nothing of the turn was scored. */
  points: SparringPoints;
  /** null for a part that was not asked or not scored. */
  threat: SparringThreatFeedback | null;
  critical: SparringCriticalFeedback | null;
  move: SparringMoveFeedback | null;
  /** What the player can disagree with (Phase 292), by the parts that lost points; empty: nothing. */
  report_reasons: DisagreeReason[];
  /** The player's own report. */
  report: DisagreeReportData | null;
}

export interface SparringReviewResponse {
  /** Turns whose grade is still on its way, right after the game. */
  pending: number;
  turns: SparringTurnReview[];
  /** null: not a finished Sparring game of this player. */
  score: SparringScoreSheet | null;
}
