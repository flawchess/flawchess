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
 * and points. Every step of both modes has a board: the stepper puts it beside the text in the
 * side layout, like the puzzle reveal. Its boards are positions of the grader fixture
 * (`tests/fixtures/threat_check/grader_fixture.json`), so each example is graded exactly as the
 * step says: `pawn-attacks-bishop`, `overlay-9-smaller-capture-next-to-a-piece` and
 * `pawn-attacks-defended-pawn`.
 *
 * Blunder Check's boards follow one opening trap from Black's side (1.e4 e5 2.Bc4 Nc6 3.Qh5):
 * the move about to be judged, the blunder 3...Nf6?? (4.Qxf7 is mate) beside the better 3...Qe7,
 * and an ordinary good move. Its four texts stay as they are; each board shows its step.
 */

import {
  NO_THREAT_POINTS,
  QUESTION_SECONDS,
  SMALLER_THREAT_POINTS,
  THREAT_POINTS,
} from '@/generated/threatCheck';
import type { SquareMarker } from '@/components/board/boardMarkers';
import type { PersonaId } from '@/lib/personas/personaRegistry';
import {
  MOVE_QUALITY_BLUNDER,
  MOVE_QUALITY_GOOD,
  MOVE_QUALITY_PENDING,
  THREAT_CHECK_ARROW_CORRECT,
  THREAT_CHECK_ARROW_DRAWN_WRONG,
  THREAT_CHECK_ARROW_KEY,
} from '@/lib/theme';
import { BLUNDER_CHECK_MOVE_TIMER_SECONDS, blunderCheckIntroSteps } from '@/lib/trainBotCopy';

/** The modes that have a rules stepper. */
export type RulesMode = 'blunder_check' | 'threat_check';

export interface RulesArrow {
  from: string;
  to: string;
  color: string;
  /** Drawn thin: a smaller threat beside the biggest one (D-29). */
  thin?: boolean;
}

/** A static example position: never playable, the arrows are part of the picture. */
export interface RulesBoard {
  fen: string;
  /** True when the trainer plays Black, so the board is seen from Black's side. */
  flipped: boolean;
  arrows: readonly RulesArrow[];
  /** The opponent move that led to the position, highlighted. */
  lastMove?: { from: string; to: string };
  /** Badges on squares, as the drill draws them (the Good-or-Blunder question, a move's quality). */
  squareMarkers?: readonly SquareMarker[];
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
    text: 'Sequences come from real games, about half of them yours. A threat is what your opponent would do if you passed your move: win material or give mate. Here the pawn has just stepped up to your bishop. You answer by drawing the threat as an arrow, from the pawn to the bishop.',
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
        { from: 'e5', to: 'd4', color: THREAT_CHECK_ARROW_KEY, thin: true },
        { from: 'e5', to: 'f4', color: THREAT_CHECK_ARROW_KEY },
      ],
      // D-29: the solution's convention, a smaller threat is the same red, thin.
      caption: 'Thick red: the biggest threat. Thin red: a smaller one.',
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
    // The first step's position again, now with the arrow graded: every step has a board, so the
    // two-column layout does not collapse on the last one.
    board: {
      fen: 'rnbq1rk1/pppp1ppp/4pn2/8/1bPP4/P1N5/1PQ1PPPP/R1B1KBNR b KQ - 0 5',
      flipped: true,
      arrows: [{ from: 'a3', to: 'b4', color: THREAT_CHECK_ARROW_CORRECT }],
      lastMove: { from: 'a2', to: 'a3' },
      caption: `The biggest threat, drawn in time: ${THREAT_POINTS} points.`,
    },
  },
];

/** 1.e4 e5 2.Bc4 Nc6 3.Qh5, Black to move: Qh5 and Bc4 both aim at f7. */
const BLUNDER_CHECK_TRAP_FEN = 'r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3';
const BLUNDER_CHECK_TRAP_LAST_MOVE = { from: 'd1', to: 'h5' };

/** One board per text of `blunderCheckIntroSteps`, in the same order. */
const BLUNDER_CHECK_BOARDS: readonly RulesBoard[] = [
  {
    fen: BLUNDER_CHECK_TRAP_FEN,
    flipped: true,
    arrows: [],
    lastMove: BLUNDER_CHECK_TRAP_LAST_MOVE,
    caption: 'You play Black. White has just played Qh5.',
  },
  {
    fen: BLUNDER_CHECK_TRAP_FEN,
    flipped: true,
    arrows: [{ from: 'g8', to: 'f6', color: MOVE_QUALITY_PENDING }],
    lastMove: BLUNDER_CHECK_TRAP_LAST_MOVE,
    squareMarkers: [{ square: 'f6', goodOrBlunder: true }],
    caption: 'The arrow shows Nf6. Good or Blunder?',
  },
  {
    fen: BLUNDER_CHECK_TRAP_FEN,
    flipped: true,
    arrows: [
      { from: 'g8', to: 'f6', color: MOVE_QUALITY_BLUNDER },
      { from: 'd8', to: 'e7', color: MOVE_QUALITY_GOOD },
    ],
    lastMove: BLUNDER_CHECK_TRAP_LAST_MOVE,
    squareMarkers: [
      { square: 'f6', severity: 'blunder' },
      { square: 'e7', good: true },
    ],
    caption: 'Nf6 is a blunder: Qxf7 is mate. Qe7 is better.',
  },
  {
    fen: 'rnbqkbnr/pppp1ppp/8/4p3/2B1P3/8/PPPP1PPP/RNBQK1NR b KQkq - 1 2',
    flipped: true,
    arrows: [{ from: 'b8', to: 'c6', color: MOVE_QUALITY_GOOD }],
    lastMove: { from: 'f1', to: 'c4' },
    squareMarkers: [{ square: 'c6', good: true }],
    caption: 'Nc6 is fine: call it Good.',
  },
];

export const MODE_RULES: Record<RulesMode, ModeRules> = {
  blunder_check: {
    slug: 'blunder-check',
    // Bruno the Badger.
    coachId: 'wall-1400',
    steps: blunderCheckIntroSteps(BLUNDER_CHECK_MOVE_TIMER_SECONDS).map((text, i) => ({
      text,
      board: BLUNDER_CHECK_BOARDS[i],
    })),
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
  'About half the sequences come from your imported games and end on a threat you missed. The rest come from players at your level.',
];
