/**
 * sparringReview: a Sparring turn on the analysis board in words and points (Phase 288, D-70 to D-75).
 * Pure text, in neutral wording: during the game the bot speaks (`sparringCopy`), here the page does.
 */

import type {
  SparringCriticalFeedback,
  SparringMoveFeedback,
  SparringMoveTier,
  SparringPoints,
  SparringThreatFeedback,
  SparringThreatResult,
  SparringTurnReview,
} from '@/types/sparring';

/** One scored part of a turn: what it was, and what it was worth. */
export interface ReviewPart {
  key: 'threat' | 'guess' | 'move';
  text: string;
  points: SparringPoints;
}

/** What the move info strip shows about a turn. */
export interface TurnBreakdown {
  /** The player's move with its number, e.g. "10. Nf3"; null when the game ended before it. */
  moveText: string | null;
  parts: ReviewPart[];
}

const THREAT_TEXT: Record<SparringThreatResult, string> = {
  caught: 'Threat spotted',
  smaller_threat: 'Smaller threat',
  correct_none: 'No threat, right',
  accepted_unclear: 'Unclear, accepted',
  missed: 'Threat missed',
  // Not "Not the threat", which can mean that there was none, nor "Wrong arrow": the board shows several (D-73).
  wrong_arrow: 'Wrong threat',
  false_alarm: 'False alarm',
};

/** Every answer was accepted: the threat was too hard to ask for (D-63). */
const HIDDEN_THREAT_TEXT = { spotted: 'Hidden threat spotted', missed: 'Hidden threat' } as const;
/** D-69 */
const NO_CLEAR_THREAT_TEXT = 'No clear threat';

const TIER_TEXT: Record<SparringMoveTier, string> = {
  good: 'Good move',
  inaccuracy: 'Inaccurate move',
  wrong: 'Weak move',
};

function threatText({ result, hidden, no_clear_threat }: SparringThreatFeedback): string {
  if (hidden != null) return HIDDEN_THREAT_TEXT[hidden];
  return no_clear_threat === true ? NO_CLEAR_THREAT_TEXT : THREAT_TEXT[result];
}

/** The player's answer to "How many good moves?", in the words of its buttons, as the other parts too say
 * what the player did: "One good, wrong" left open whose answer it was. The points say if it was right. Short, so that
 * a turn keeps to two lines on a 375 px phone. With all three parts, foldables on their side can take a third. */
function guessText({ one_critical, correct }: SparringCriticalFeedback): string {
  const guessedOne = one_critical === correct;
  return guessedOne ? 'Guessed one critical' : 'Guessed several';
}

function moveText({ is_blunder, tier }: SparringMoveFeedback): string {
  if (is_blunder) return 'Blunder';
  return tier === null ? 'Safe move' : TIER_TEXT[tier];
}

/** The scored parts of a turn, in the order they were asked. They add up to the turn's points. */
export function reviewParts({ threat, critical, move }: SparringTurnReview): ReviewPart[] {
  const parts: ReviewPart[] = [];
  if (threat !== null) parts.push({ key: 'threat', text: threatText(threat), points: threat.points });
  if (critical !== null) parts.push({ key: 'guess', text: guessText(critical), points: critical.points });
  // Without points the move was not scored: the points were banked before it (D10).
  if (move !== null && move.points !== null) {
    parts.push({ key: 'move', text: moveText(move), points: move.points });
  }
  return parts;
}
