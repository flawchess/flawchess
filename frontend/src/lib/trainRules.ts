/**
 * trainRules: the steps of the two rules steppers (Phase 282 D-07, D-26).
 *
 * One stepper component (`TrainRulesStepper`) shows a mode's rules, spoken by the mode's coach,
 * before the first sequence of a user who never finished a session in that mode and again from
 * the "Rules" entry on the mode card. This module holds what it shows: the coach, the steps and
 * an optional static example board per step.
 *
 * Blunder Check keeps its four texts (`blunderCheckIntroSteps`), unchanged. Threat Check's
 * steps are new: what a threat is, the biggest one counts, what is not a threat, then timer
 * and points. Its boards are positions of the grader fixture
 * (`tests/fixtures/threat_check/grader_fixture.json`), so each example is graded exactly as the
 * step says: `pawn-attacks-bishop`, `overlay-9-smaller-capture-next-to-a-piece` and
 * `pawn-attacks-defended-pawn`.
 */

import {
  NO_THREAT_POINTS,
  QUESTION_SECONDS,
  SMALLER_THREAT_POINTS,
  THREAT_POINTS,
} from '@/generated/threatCheck';
import type { PersonaId } from '@/lib/personas/personaRegistry';
import {
  THREAT_CHECK_ARROW_DRAWN_WRONG,
  THREAT_CHECK_ARROW_KEY,
  THREAT_CHECK_ARROW_PARTIAL,
} from '@/lib/theme';
import { BLUNDER_CHECK_MOVE_TIMER_SECONDS, blunderCheckIntroSteps } from '@/lib/trainBotCopy';

/** The modes that have a rules stepper. */
export type RulesMode = 'blunder_check' | 'threat_check';

export interface RulesArrow {
  from: string;
  to: string;
  color: string;
}

/** A static example position: never playable, the arrows are part of the picture. */
export interface RulesBoard {
  fen: string;
  /** True when the trainer plays Black, so the board is seen from Black's side. */
  flipped: boolean;
  arrows: readonly RulesArrow[];
  /** The opponent move that led to the position, highlighted. */
  lastMove?: { from: string; to: string };
  /** One line under the board that says what the arrows mean. */
  caption: string;
}

export interface RulesStep {
  text: string;
  board?: RulesBoard;
}

export interface ModeRules {
  /** testid segment (kebab-case). */
  slug: 'blunder-check' | 'threat-check';
  /** The mode's coach on the landing card: Bruno the Badger, Spike the Hedgehog. */
  coachId: PersonaId;
  steps: readonly RulesStep[];
}

const THREAT_CHECK_STEPS: readonly RulesStep[] = [
  {
    text: 'A threat is what your opponent would do if you passed your move: win material or give mate. Here the pawn has just stepped up to your bishop. You answer by drawing the threat as an arrow, from the pawn to the bishop.',
    board: {
      fen: 'rnbq1rk1/pppp1ppp/4pn2/8/1bPP4/P1N5/1PQ1PPPP/R1B1KBNR b KQ - 0 5',
      flipped: true,
      arrows: [{ from: 'a3', to: 'b4', color: THREAT_CHECK_ARROW_KEY }],
      lastMove: { from: 'a2', to: 'a3' },
      caption: 'The threat: the pawn takes the bishop.',
    },
  },
  {
    text: 'Sometimes there is more than one threat. Then the biggest one is the answer. Here the pawn can take your bishop or your pawn, and the bishop is worth more. An arrow on the smaller threat still earns a part of the points.',
    board: {
      fen: 'rnbqk2r/ppp1ppbp/5np1/4p3/3P1B2/2N5/PPP2PPP/R2QKBNR w KQkq - 0 6',
      flipped: false,
      arrows: [
        { from: 'e5', to: 'd4', color: THREAT_CHECK_ARROW_PARTIAL },
        { from: 'e5', to: 'f4', color: THREAT_CHECK_ARROW_KEY },
      ],
      caption: 'Red: the biggest threat. Yellow: a smaller one.',
    },
  },
  {
    text: 'Not every capture is a threat. If you can simply take back, it is a trade, and a move that only saves a piece you attack is a parry. When your opponent threatens nothing, press No threat.',
    board: {
      fen: 'rnbqkbnr/ppp1pppp/8/3p4/2PP4/8/PP2PPPP/RNBQKBNR b KQkq - 0 2',
      flipped: true,
      arrows: [{ from: 'c4', to: 'd5', color: THREAT_CHECK_ARROW_DRAWN_WRONG }],
      lastMove: { from: 'c2', to: 'c4' },
      caption: 'No threat: if the pawn takes, you take back.',
    },
  },
  {
    text: `You have ${QUESTION_SECONDS} seconds for each question. The biggest threat earns ${THREAT_POINTS} points, a smaller one ${SMALLER_THREAT_POINTS}, and a correct No threat ${NO_THREAT_POINTS}. A wrong answer ends the sequence and shows you the solution.`,
  },
];

export const MODE_RULES: Record<RulesMode, ModeRules> = {
  blunder_check: {
    slug: 'blunder-check',
    // Bruno the Badger.
    coachId: 'wall-1400',
    steps: blunderCheckIntroSteps(BLUNDER_CHECK_MOVE_TIMER_SECONDS).map((text) => ({ text })),
  },
  threat_check: {
    slug: 'threat-check',
    // Spike the Hedgehog.
    coachId: 'wall-1000',
    steps: THREAT_CHECK_STEPS,
  },
};

/** The rules lines under "Why and how it works" on the Threat Check card. */
export const THREAT_CHECK_RULES: readonly string[] = [
  `After each opponent move you have ${QUESTION_SECONDS} seconds: draw their biggest threat as an arrow, or press No threat.`,
  `The biggest threat earns ${THREAT_POINTS} points, a smaller one ${SMALLER_THREAT_POINTS}, a correct No threat ${NO_THREAT_POINTS}.`,
  'A wrong answer or running out of time ends the sequence and shows the solution.',
  'Sequences come from real games. Some may be your own.',
];
