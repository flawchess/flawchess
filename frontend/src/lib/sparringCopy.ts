/**
 * sparringCopy: what the bot says as the coach of a Sparring game (Phase 288, D-57). Pure text: which
 * line belongs to which state of the routine. The threat is the bot's own, so it says "my threat".
 *
 * The missed threat is never named during the game (D-28), so a wrong answer only says "look
 * again".
 *
 * The coach's panel has a fixed height, so each line of a result has to fit one row of a 375 px phone
 * (about 33 characters) and a line without buttons two rows.
 */

import {
  BOARD_ALWAYS_COUNTS_FROM,
  BOARD_MAX_RATING_DEFICIT,
  BOARD_MAX_RATING_DEFICIT_ESTIMATED,
  BOT_RATING_MIN_GAMES,
  MAX_SCORED_TURNS,
  ROUTINE_FROM_PLY,
} from '@/generated/sparring';
import type { RoutineNote, RoutinePhase, RoutineState, SkipReason } from '@/lib/sparringRoutine';
import { displaySessionPercentage, resolveRatingBand } from '@/lib/trainScore';
import type { TrainRatingBand } from '@/lib/trainScore';
import { resultTone } from '@/lib/threatCheckDrill';
import type { ResultTone } from '@/lib/threatCheckDrill';
import type { PlayerRating } from '@/lib/sparringRating';
import { RUNGS, personaCalibratedElo, personasForRung } from '@/lib/personas/personaRegistry';
import type { Persona } from '@/lib/personas/personaRegistry';
import type {
  SparringBankReason,
  SparringCheckSummary,
  SparringCriticalFeedback,
  SparringMoveFeedback,
  SparringMoveTier,
  SparringNotRankedReason,
  SparringPoints,
  SparringScoreSheet,
  SparringThreatFeedback,
  SparringThreatResult,
} from '@/types/sparring';

const PLIES_PER_MOVE = 2;
/** The move number at which the questions start. */
export const FIRST_ROUTINE_MOVE = ROUTINE_FROM_PLY / PLIES_PER_MOVE + 1;

export type CoachTone = ResultTone | 'neutral';

export interface CoachNote {
  text: string;
  tone: CoachTone;
}

const THREAT_NOTE: Record<SparringThreatResult, string> = {
  caught: 'You spotted my threat.',
  smaller_threat: 'I have a bigger threat.',
  correct_none: 'Correct, no threat.',
  accepted_unclear: 'Unclear, so accepted.',
  missed: 'I have a threat. Look again.',
  wrong_arrow: 'Not my threat. Look again.',
  false_alarm: 'False alarm.',
};

/** Every answer was accepted, because the threat is there but too hard to ask for: players of this
 * level hardly ever see it (D-63, D-66). */
const HIDDEN_THREAT_NOTE: Record<'spotted' | 'missed', CoachNote> = {
  spotted: { text: 'You spotted my hidden threat.', tone: 'correct' },
  missed: { text: 'I have a well-hidden threat.', tone: 'partial' },
};

/** Says why every answer was accepted: "Unclear" alone left the player looking for a threat (D-69). */
const NO_CLEAR_THREAT_NOTE = 'No clear threat, only plans.';

function threatNote({ result, hidden, no_clear_threat }: SparringThreatFeedback): CoachNote {
  if (hidden != null) return HIDDEN_THREAT_NOTE[hidden];
  if (no_clear_threat === true) return { text: NO_CLEAR_THREAT_NOTE, tone: resultTone(result) };
  return { text: THREAT_NOTE[result], tone: resultTone(result) };
}

const TIER_TONE: Record<SparringMoveTier, ResultTone> = {
  good: 'correct',
  inaccuracy: 'partial',
  wrong: 'wrong',
};

/** The move at a critical position. Where several were good it is "Safe move." or a blunder (D-92). */
const MOVE_TIER_NOTE: Record<SparringMoveTier, string> = {
  good: 'Your move was good.',
  inaccuracy: 'Your move was inaccurate.',
  wrong: 'Your move was weak.',
};

/** It shows after the move, when the question is gone, so it says what it is about. */
function guessNote({ one_critical, correct }: SparringCriticalFeedback): CoachNote {
  return {
    text: `${correct ? 'Right' : 'Wrong'}, ${one_critical ? 'only one was' : 'several were'} good.`,
    tone: correct ? 'correct' : 'wrong',
  };
}

function playedNote({ is_blunder, tier }: SparringMoveFeedback): CoachNote {
  if (is_blunder) return { text: 'Your move was a blunder.', tone: 'wrong' };
  if (tier === null) return { text: 'Safe move.', tone: 'correct' };
  return { text: MOVE_TIER_NOTE[tier], tone: TIER_TONE[tier] };
}

/** The guess and the move are two results: in one line, "No, several. Good move." read as a
 * contradiction (owner's UAT). */
function moveNotes(critical: SparringCriticalFeedback | null, move: SparringMoveFeedback | null): CoachNote[] {
  return [...(critical === null ? [] : [guessNote(critical)]), ...(move === null ? [] : [playedNote(move)])];
}

/** Guess and move together, for the sound. */
export function moveTone(critical: SparringCriticalFeedback | null, move: SparringMoveFeedback | null): ResultTone {
  if (move?.is_blunder === true || move?.tier === 'wrong') return 'wrong';
  // Where several moves were good the move often has no points (D-92): a wrong guess is then 0 in all, not a
  // partial score. Without the threat check a safe move earns one.
  if (critical?.correct === false && (move?.points?.scored ?? 0) <= 0) return 'wrong';
  const isPartial = critical?.correct === false || move?.tier === 'inaccuracy';
  return isPartial ? 'partial' : 'correct';
}

/** The last result, a line for each thing it is about. */
export function noteCopy(note: RoutineNote): CoachNote[] {
  switch (note.kind) {
    case 'threat':
      return [threatNote(note.feedback)];
    case 'unscored':
      return [{ text: 'Graded too late, not counted.', tone: 'neutral' }];
    case 'move':
      return moveNotes(note.critical, note.move);
  }
}

export const BANKED_COPY: Record<SparringBankReason, string> = {
  decided: 'Decided! Points are safe, no more questions.',
  limit: `${MAX_SCORED_TURNS} moves scored, that's all. Points are safe.`,
};

const DETACHED_COPY = 'Not scored any more. Play on if you like.';

/** Above the first threat question of a game: out of the opening it was easy to miss (D-84). */
export const FIRST_QUESTION_NOTE: CoachNote = { text: 'My questions start now.', tone: 'neutral' };

const SKIP_COPY: Record<SkipReason, string> = {
  opening: `Play your opening. My questions start at move ${FIRST_ROUTINE_MOVE}.`,
  repeated: 'Seen before, so no questions.',
  single_move: 'Only one legal move.',
  server: 'Your move.',
};

/** What the coach asks or says at the player's turn. */
export function promptCopy(state: RoutineState, phase: RoutinePhase, previewSan: string | null): string {
  switch (phase) {
    case 'idle':
      return idleCopy(state);
    case 'threat':
      return "What's my biggest threat?";
    case 'waiting':
      return 'Checking...';
    case 'critical':
      return 'How many good moves?';
    case 'confirm':
      return `Is ${previewSan ?? 'this move'} safe?`;
    case 'move':
      return moveCopy(state);
  }
}

function moveCopy(state: RoutineState): string {
  if (state.detached !== null) return DETACHED_COPY;
  if (state.banked !== null) return BANKED_COPY[state.banked];
  return SKIP_COPY[state.turn?.skip ?? 'server'];
}

function idleCopy(state: RoutineState): string {
  if (state.detached !== null) return DETACHED_COPY;
  if (state.banked !== null) return BANKED_COPY[state.banked];
  return 'Let me think.';
}

/** Why a game against this bot would not count (D8). Mirrors `not_ranked_reason` in
 * `app/services/sparring_rating.py`; the server has the last word when the game starts. */
export function notRankedReason(persona: Persona, playerRating: PlayerRating | null): SparringNotRankedReason | null {
  if (playerRating === null) return 'no_rating';
  const botRating = personaCalibratedElo(persona);
  if (botRating >= BOARD_ALWAYS_COUNTS_FROM) return null;
  const isEstimated = playerRating.source === 'bot_games';
  const maxDeficit = isEstimated ? BOARD_MAX_RATING_DEFICIT_ESTIMATED : BOARD_MAX_RATING_DEFICIT;
  return botRating < playerRating.value - maxDeficit ? 'bot_too_weak' : null;
}

/** The coach's line above the roster: the player's rating, and what it means for the choice. */
export function rosterCopy(playerRating: PlayerRating | null, hasGames: boolean): string {
  if (playerRating === null) {
    return hasGames
      ? `Pick your sparring partner. I can't work out your rating from your imported games yet, so your games count for belts, but not for the leaderboards. After ${BOT_RATING_MIN_GAMES} games against the named bots on the Bots page I can estimate it.`
      : `Pick your sparring partner. I don't know your rating yet: import your games, or play ${BOT_RATING_MIN_GAMES} against the named bots on the Bots page, if you want to be on the leaderboards.`;
  }
  const isAnyTooWeak = RUNGS.flatMap((rung) => personasForRung(rung)).some(
    (persona) => notRankedReason(persona, playerRating) !== null,
  );
  // A rating from bot games leaves no margin, so a faded bot can be just a little weaker.
  const faded = playerRating.source === 'bot_games' ? 'weaker than that' : 'too weak for you';
  const leaderboards = isAnyTooWeak
    ? `The faded bots are ${faded}: they count for belts, but not for the leaderboards.`
    : 'All of these bots count for belts and the leaderboards.';
  const rating =
    playerRating.source === 'bot_games'
      ? `Going by your bot games, your rating is ~${playerRating.value}.`
      : `Your estimated rating is ~${playerRating.value}.`;
  return `Pick your sparring partner. ${rating} ${leaderboards}`;
}

/** The setup dialog's warnings: a bot that is too weak (D-59), or a check that is off (D-80). Two rows
 * at most on a phone: with more the dialog has to scroll on small ones. */
const TOO_WEAK_WARNING = 'Too easy for leaderboards, only for belts.';
const CHECKS_OFF_WARNING = 'Belts and Score % need all checks.';
/** Where the leaderboards are out of reach anyway: the bot is too weak, or the player has no rating. */
const CHECKS_OFF_BELTS_WARNING = 'Belts need all three checks.';

/** At most one warning. Belts need all checks against every bot (Phase 291), so a check that is off comes first. */
export function setupWarning(notRanked: SparringNotRankedReason | null, isEveryCheckOn: boolean): string | null {
  if (!isEveryCheckOn) return notRanked === null ? CHECKS_OFF_WARNING : CHECKS_OFF_BELTS_WARNING;
  return notRanked === 'bot_too_weak' ? TOO_WEAK_WARNING : null;
}

/** In the setup dialog, beside the checks' label. No warning: it is the same for every
 * bot, and the coach has said it above the roster. */
export const NO_RATING_HINT = 'No leaderboards without a rating.';

/**
 * Why the game is not on the leaderboards. A player with imported games can be without a rating too:
 * chess.com games below 500 have no counterpart on the Lichess scale, so they give none. Telling them
 * to import their games would be wrong.
 */
export function notRankedCopy(reason: SparringNotRankedReason, hasGames: boolean): string {
  if (reason === 'bot_too_weak') return 'Not on the leaderboards: this bot is too weak for your rating.';
  return hasGames
    ? "Not on the leaderboards: we can't work out your rating from your imported games yet."
    : 'Not on the leaderboards: import your games first, so we know your rating.';
}

// ---------------------------------------------------------------------------
// The result
// ---------------------------------------------------------------------------

export interface ScoreRating {
  percentage: number;
  band: TrainRatingBand;
}

/** The Score % and its color band, by the rules of the other Train modes; null when nothing was scored.
 * Never below 0%: a blunder also takes points of the other checks, so its own line can be negative. */
export function scoreRating({ scored, possible }: SparringPoints): ScoreRating | null {
  const total = Math.max(0, scored);
  const percentage = displaySessionPercentage({ total, max: possible });
  return percentage === null ? null : { percentage, band: resolveRatingBand(total / possible) };
}

export const PENDING_GRADES_COPY = 'The last answers are still being graded.';

type SummaryLineKey = 'threat' | 'critical_guess' | 'critical_move' | 'safe_move';

const SUMMARY_LABELS: Record<SummaryLineKey, string> = {
  threat: 'Threat check',
  critical_guess: 'Critical guess',
  critical_move: 'Critical moves',
  safe_move: 'Blunder check',
};

const SUMMARY_ORDER: readonly SummaryLineKey[] = ['threat', 'critical_guess', 'critical_move', 'safe_move'];

export interface SummaryLine extends SparringCheckSummary {
  key: SummaryLineKey;
  label: string;
  /** How many, in place of the points: the check only takes points (D-90). null: the usual numbers. */
  blunders: number | null;
}

/** The blunder check's line. Without the threat check a safe move earns a point, and it is a line like the others. */
function blunderLine(check: SparringCheckSummary, summary: SparringScoreSheet): Pick<SummaryLine, 'label' | 'blunders'> {
  if (summary.threat === null) return { label: SUMMARY_LABELS.safe_move, blunders: null };
  return { label: 'Blunders', blunders: check.count - check.right };
}

/** The result's lines: only the checks that were on and asked something. */
export function summaryLines(summary: SparringScoreSheet): SummaryLine[] {
  return SUMMARY_ORDER.flatMap((key) => {
    const check = summary[key];
    if (check === null || check.count === 0) return [];
    const line = key === 'safe_move' ? blunderLine(check, summary) : { label: SUMMARY_LABELS[key], blunders: null };
    return [{ key, ...line, ...check }];
  });
}
