/** How a graded threat answer looks and sounds, in the Threat Check drill and in Sparring. */

import type { BoardArrow } from '@/components/board/ChessBoard';
import { uciToSquares } from '@/lib/sanToSquares';
import type { SoundEvent } from '@/lib/sounds';
import {
  THREAT_CHECK_ARROW_CORRECT,
  THREAT_CHECK_ARROW_PARTIAL,
  THREAT_CHECK_ARROW_WRONG,
} from '@/lib/theme';
import type { ResultTone } from '@/lib/threatCheckDrill';
import { TRAIN_PLAYED_MOVE_ARROW_WIDTH } from '@/lib/trainArrows';
import type { ThreatResult } from '@/types/threatCheck';

// A grade by its tone (D-70: a smaller threat is partial, neither right nor wrong).
export const THREAT_TONE_COLOR: Record<ResultTone, string> = {
  correct: THREAT_CHECK_ARROW_CORRECT,
  partial: THREAT_CHECK_ARROW_PARTIAL,
  wrong: THREAT_CHECK_ARROW_WRONG,
};

/**
 * The grade as a sound, Blunder Check's rule (Phase 283 D-19): a spotted threat gets the
 * full-score sound, a smaller one the partial sound, every answer that earned nothing the
 * 0-points sound. A correct "No threat" (or an accepted answer) is silent here: its sound is the
 * coin, played as its point lands in the session score (TrainSessionScore), like every gain's.
 */
export const THREAT_RESULT_SOUND: Record<ThreatResult, SoundEvent | null> = {
  caught: 'score-full',
  smaller_threat: 'score-partial',
  correct_none: null,
  accepted_unclear: null,
  missed: 'game-loss',
  wrong_arrow: 'game-loss',
  false_alarm: 'game-loss',
  timeout: 'game-loss',
};

/** The answer's arrow, as a list for `ChessBoard`'s `arrows`; empty without a move. */
export function threatArrow(uci: string | null, color: string): BoardArrow[] {
  const squares = uciToSquares(uci);
  if (squares === null) return [];
  return [{ startSquare: squares.from, endSquare: squares.to, color, width: TRAIN_PLAYED_MOVE_ARROW_WIDTH }];
}
