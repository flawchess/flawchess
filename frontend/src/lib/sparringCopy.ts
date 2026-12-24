/**
 * sparringCopy: what the coach says during a Sparring game (Phase 288). Pure text: which line
 * belongs to which state of the routine.
 *
 * The missed threat is never named during the game (D-28), so a wrong answer only says "look
 * again".
 */

import { MAX_SCORED_TURNS, ROUTINE_FROM_PLY } from '@/generated/sparring';
import type { RoutineNote, RoutinePhase, RoutineState, SkipReason } from '@/lib/sparringRoutine';
import { resultTone } from '@/lib/threatCheckDrill';
import type { ResultTone } from '@/lib/threatCheckDrill';
import type { BotGameOutcome } from '@/lib/botGameEnd';
import type { MoverColor } from '@/lib/liveFlaw';
import type {
  SparringBankReason,
  SparringCheckSummary,
  SparringCriticalFeedback,
  SparringMoveFeedback,
  SparringMoveTier,
  SparringNotRankedReason,
  SparringPoints,
  SparringSummaryResponse,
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
  caught: 'Threat spotted.',
  smaller_threat: "A threat, but there's a bigger one.",
  correct_none: 'Correct, no threat.',
  accepted_unclear: 'Accepted, this one is unclear.',
  missed: 'There is a threat. Look again.',
  wrong_arrow: 'Not the threat. Look again.',
  false_alarm: 'False alarm.',
};

const MOVE_TIER_NOTE: Record<SparringMoveTier, string> = {
  good: 'Good move.',
  inaccuracy: 'Your move was inaccurate.',
  wrong: 'Your move was not good enough.',
};

function guessNote({ one_critical, correct }: SparringCriticalFeedback): string {
  const truth = one_critical ? 'only one critical move' : 'several good moves';
  return correct ? `Right, ${truth}.` : `There ${one_critical ? 'was' : 'were'} ${truth}.`;
}

function moveNote(critical: SparringCriticalFeedback | null, move: SparringMoveFeedback | null): CoachNote {
  const parts: string[] = [];
  if (critical !== null) parts.push(guessNote(critical));
  if (move !== null) {
    if (move.is_blunder) parts.push('That was a blunder.');
    else parts.push(move.tier === null ? 'Safe move.' : MOVE_TIER_NOTE[move.tier]);
  }
  return { text: parts.join(' '), tone: moveTone(critical, move) };
}

export function moveTone(critical: SparringCriticalFeedback | null, move: SparringMoveFeedback | null): ResultTone {
  if (move?.is_blunder === true || move?.tier === 'wrong') return 'wrong';
  const isPartial = critical?.correct === false || move?.tier === 'inaccuracy';
  return isPartial ? 'partial' : 'correct';
}

/** The last result in one line. */
export function noteCopy(note: RoutineNote): CoachNote {
  switch (note.kind) {
    case 'threat':
      return { text: THREAT_NOTE[note.feedback.result], tone: resultTone(note.feedback.result) };
    case 'unscored':
      return { text: "No grade in time, so this one doesn't count.", tone: 'neutral' };
    case 'move':
      return moveNote(note.critical, note.move);
  }
}

export const BANKED_COPY: Record<SparringBankReason, string> = {
  decided: 'This game is decided, so your points are safe. No more questions, just finish it.',
  limit: `${MAX_SCORED_TURNS} moves scored, that's all for one game. Your points are safe. No more questions.`,
};

const DETACHED_COPY = 'Nothing more is scored in this game. Play on if you like.';

const SKIP_COPY: Record<SkipReason, string> = {
  opening: `Play your opening. My questions start at move ${FIRST_ROUTINE_MOVE}.`,
  repeated: 'We have been here before, so no questions.',
  single_move: 'There is only one legal move.',
  server: 'Your move.',
};

/** What the coach asks or says at the player's turn. */
export function promptCopy(state: RoutineState, phase: RoutinePhase, previewSan: string | null): string {
  switch (phase) {
    case 'idle':
      return idleCopy(state);
    case 'threat':
      return "What's the biggest threat?";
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
  return "Let's see the reply.";
}

export const NOT_RANKED_COPY: Record<SparringNotRankedReason, string> = {
  no_rating: 'Not on the leaderboards: import your games first, so we know your rating.',
  bot_too_weak: 'Not on the leaderboards: this bot is too weak for your rating.',
};

// ---------------------------------------------------------------------------
// The result
// ---------------------------------------------------------------------------

const PERCENT = 100;

/** The Score %, or null when nothing was scored. */
export function scorePercent({ scored, possible }: SparringPoints): number | null {
  return possible === 0 ? null : Math.round((PERCENT * scored) / possible);
}

export function resultTileCopy(outcome: BotGameOutcome, userColor: MoverColor): string {
  if (outcome.reason === 'draw') return 'Draw';
  return outcome.winner === userColor ? 'Won' : 'Lost';
}

type SummaryLineKey = 'threat' | 'critical_guess' | 'critical_move' | 'safe_move';

const SUMMARY_LABELS: Record<SummaryLineKey, string> = {
  threat: 'Threats',
  critical_guess: 'One critical or several',
  critical_move: 'Moves after that question',
  safe_move: 'Safe moves',
};

const SUMMARY_ORDER: readonly SummaryLineKey[] = ['threat', 'critical_guess', 'critical_move', 'safe_move'];

export interface SummaryLine extends SparringCheckSummary {
  key: SummaryLineKey;
  label: string;
}

/** The result's lines: only the checks that were on and asked something. */
export function summaryLines(summary: SparringSummaryResponse): SummaryLine[] {
  return SUMMARY_ORDER.flatMap((key) => {
    const check = summary[key];
    return check === null || check.count === 0 ? [] : [{ key, label: SUMMARY_LABELS[key], ...check }];
  });
}
