/**
 * trainRules: the steps of the rules steppers (Phase 282 D-07, D-26; Sparring in Phase 288).
 *
 * One stepper component (`TrainRulesStepper`) shows a mode's rules, spoken by the mode's coach,
 * before the first sequence of a user who never finished a session in that mode and again from
 * the "Rules" entry on the mode card. This module holds what it shows: the coach, the steps and
 * a static example board per step.
 *
 * Each mode opens with a step that says in one sentence what it trains (D-36): not everyone
 * reads "Why and how it works" on the card before the first start.
 *
 * Blunder Check's texts are `blunderCheckIntroSteps`. Threat Check's steps after the first: what
 * a threat is, the biggest one counts, what is not a threat, then timer
 * and points. Every step of both modes has a board: the stepper uses the drills' layout, which
 * is built around one. Threat Check's boards are positions of the grader fixture
 * (`tests/fixtures/threat_check/grader_fixture.json`), so each example is graded exactly as the
 * step says: `pawn-attacks-bishop`, `overlay-9-smaller-capture-next-to-a-piece` and
 * `pawn-attacks-defended-pawn`.
 *
 * Blunder Check's first board is the fool's mate, one unchecked move that loses. The others
 * follow one opening trap from Black's side (1.e4 e5 2.Bc4 Nc6 3.Qh5):
 * the move about to be judged, the blunder 3...Nf6?? (4.Qxf7 is mate) beside the better 3...Qe7,
 * and an ordinary good move. Each board shows its step.
 */

import {
  BETTER_MOVE_POINTS,
  NO_THREAT_POINTS,
  QUESTION_SECONDS,
  SMALLER_THREAT_POINTS,
  THREAT_POINTS,
} from '@/generated/threatCheck';
import {
  BELT_LADDER,
  CRITICAL_GUESS_POINTS,
  CRITICAL_MOVE_MAX_POINTS,
  MIN_SCORED_TURNS_TO_BANK,
  SPARRING_NO_THREAT_POINTS,
  SPARRING_SMALLER_THREAT_POINTS,
  SPARRING_THREAT_POINTS,
} from '@/generated/sparring';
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
import { FIRST_ROUTINE_MOVE } from '@/lib/sparringCopy';
import { BLUNDER_CHECK_MOVE_TIMER_SECONDS, blunderCheckIntroSteps } from '@/lib/trainBotCopy';

/** The modes that have a rules stepper. */
export type RulesMode = 'blunder_check' | 'threat_check' | 'sparring';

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
  board: RulesBoard;
}

export interface ModeRules {
  /** testid segment (kebab-case). */
  slug: 'blunder-check' | 'threat-check' | 'sparring';
  /** The mode's coach on the landing card: Bruno the Badger, Spike the Hedgehog, Fury the Wolverine. */
  coachId: PersonaId;
  steps: readonly RulesStep[];
}

const THREAT_CHECK_STEPS: readonly RulesStep[] = [
  {
    text: 'Many blunders are missed threats, so this drill trains you to ask one question after every opponent move: "What is the threat?"',
    // The next step's position, before its answer is drawn.
    board: {
      fen: 'rnbq1rk1/pppp1ppp/4pn2/8/1bPP4/P1N5/1PQ1PPPP/R1B1KBNR b KQ - 0 5',
      flipped: true,
      arrows: [],
      lastMove: { from: 'a2', to: 'a3' },
      // One line on a 375px phone: a second one would make every step's board smaller.
      caption: 'White has just played a3.',
    },
  },
  {
    text: 'Sequences come from real games, yours too once you import them. A threat is what your opponent would do if you passed your move: win material or give mate. Here the pawn has just stepped up to your bishop. You answer by drawing the threat as an arrow, from the pawn to the bishop.',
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
      // One line on a 375px phone, where every line under the board costs it height.
      caption: 'Thick: the biggest threat. Thin: a smaller one.',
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
    text: `You have ${QUESTION_SECONDS} seconds for each question. The biggest threat earns ${THREAT_POINTS} points, a smaller one ${SMALLER_THREAT_POINTS}, and a correct No threat ${NO_THREAT_POINTS}. A wrong answer scores nothing and the sequence goes on. After its last question, find a good move for ${BETTER_MOVE_POINTS} more points.`,
    // The first two steps' position again, now with the arrow graded.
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
    // 1.f3 e5 2.g4?? Qh4 mate. Not the trap below, which would give away its answer.
    fen: 'rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3',
    flipped: false,
    arrows: [],
    lastMove: { from: 'd8', to: 'h4' },
    squareMarkers: [{ square: 'g4', severity: 'blunder' }],
    caption: 'One unchecked move, g4, and Qh4 is mate.',
  },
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

const SPARRING_STEPS: readonly RulesStep[] = [
  {
    text: `The drills ask one question at a time. Here you play a whole game against a bot and use them all. The game starts as usual, and from move ${FIRST_ROUTINE_MOVE} the bot asks you to think out loud.`,
    // 1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.c3 Nf6 5.d3 d6.
    board: {
      fen: 'r1bqk2r/ppp2ppp/2np1n2/2b1p3/2B1P3/2PP1N2/PP3PPP/RNBQK2R w KQkq - 0 6',
      flipped: false,
      arrows: [],
      lastMove: { from: 'd7', to: 'd6' },
      caption: `Move ${FIRST_ROUTINE_MOVE}: from here on the bot asks.`,
    },
  },
  {
    text: 'After each move of the bot: what is the threat? Draw it as an arrow, or press No threat. The bot only tells you whether you were right, so you can look again.',
    board: {
      fen: 'rnbq1rk1/pppp1ppp/4pn2/8/1bPP4/P1N5/1PQ1PPPP/R1B1KBNR b KQ - 0 5',
      flipped: true,
      arrows: [{ from: 'a3', to: 'b4', color: THREAT_CHECK_ARROW_KEY }],
      lastMove: { from: 'a2', to: 'a3' },
      caption: 'The threat: the pawn takes the bishop.',
    },
  },
  {
    text: 'On some moves: is there one critical move, or are there several good ones? One critical move means that the best move is clearly better than all others. You hear the answer after your move.',
    board: {
      // The blunder check's trap after 3...Nf6, from the other side.
      fen: 'r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4',
      flipped: false,
      arrows: [{ from: 'h5', to: 'f7', color: MOVE_QUALITY_GOOD }],
      lastMove: { from: 'g8', to: 'f6' },
      caption: 'One critical move: Qxf7 is mate.',
    },
  },
  {
    text: 'Then your move. It shows as a preview first: is it safe? Play it, or take it back for free. On quiet turns, after a correct No threat, it is played at once. Your clock runs all the time, so budget it.',
    board: {
      fen: BLUNDER_CHECK_TRAP_FEN,
      flipped: true,
      arrows: [{ from: 'g8', to: 'f6', color: MOVE_QUALITY_PENDING }],
      lastMove: BLUNDER_CHECK_TRAP_LAST_MOVE,
      caption: 'Nf6 would allow Qxf7 mate. Take it back.',
    },
  },
  {
    text: `A threat earns ${SPARRING_THREAT_POINTS} points (a smaller one ${SPARRING_SMALLER_THREAT_POINTS}, a correct No threat ${SPARRING_NO_THREAT_POINTS}), the critical question ${CRITICAL_GUESS_POINTS}, and a critical move up to ${CRITICAL_MOVE_MAX_POINTS}. A blunder costs you what the turn has earned. Winning earns none. Once the game is decided and at least ${MIN_SCORED_TURNS_TO_BANK} of your moves have scored, your points are banked and the questions stop.`,
    board: {
      fen: 'rnbq1rk1/pppp1ppp/4pn2/8/1bPP4/P1N5/1PQ1PPPP/R1B1KBNR b KQ - 0 5',
      flipped: true,
      arrows: [{ from: 'a3', to: 'b4', color: THREAT_CHECK_ARROW_CORRECT }],
      lastMove: { from: 'a2', to: 'a3' },
      caption: `The biggest threat: ${SPARRING_THREAT_POINTS} points.`,
    },
  },
];

export const MODE_RULES: Record<RulesMode, ModeRules> = {
  blunder_check: {
    slug: 'blunder-check',
    // Bruno the Badger.
    coachId: 'wall-1400',
    steps: blunderCheckIntroSteps(BLUNDER_CHECK_MOVE_TIMER_SECONDS).map((text, i) => ({
      text,
      // In bounds: one board per text (asserted in TrainRulesStepper.test.tsx).
      board: BLUNDER_CHECK_BOARDS[i]!,
    })),
  },
  threat_check: {
    slug: 'threat-check',
    // Spike the Hedgehog.
    coachId: 'wall-1000',
    steps: THREAT_CHECK_STEPS,
  },
  sparring: {
    slug: 'sparring',
    // Fury the Wolverine.
    coachId: 'attacker-1400',
    steps: SPARRING_STEPS,
  },
};

/** The rules lines under "Why and how it works" on the Sparring card. */
export const SPARRING_RULES: readonly string[] = [
  `Play a bot of your choice, 10+0 or slower. The questions start at move ${FIRST_ROUTINE_MOVE}.`,
  'After each bot move, draw its threat as an arrow or press No threat.',
  // D-81: the threats under the Maia cut (D-63, D-77), without which full points for a missed one look like a bug.
  `Missing a threat that is very hard for your level costs nothing. Finding it earns the full ${SPARRING_THREAT_POINTS} points.`,
  'On some moves, say whether there is one critical move or several good ones.',
  'Check the preview of your own move, then confirm it or take it back for free.',
  `Once the game is decided and at least ${MIN_SCORED_TURNS_TO_BANK} of your moves have scored, your points are banked and the questions stop.`,
  `Win a full game with all three checks on to earn the next belt of that row of bots, from yellow (Score % of ${BELT_LADDER[0][1]}) to black (${BELT_LADDER[BELT_LADDER.length - 1]?.[1]}).`,
  'This card wears your best belt at your level.',
];

/** The rules lines under "Why and how it works" on the Threat Check card. */
export const THREAT_CHECK_RULES: readonly string[] = [
  `After each opponent move you have ${QUESTION_SECONDS} seconds: draw their biggest threat as an arrow, or press No threat.`,
  `The biggest threat earns ${THREAT_POINTS} points, a smaller one ${SMALLER_THREAT_POINTS}, a correct No threat ${NO_THREAT_POINTS}.`,
  `After the last question you play a good move yourself, without a clock, for ${BETTER_MOVE_POINTS} more points.`,
  'A wrong answer or running out of time scores nothing, and the sequence goes on. The solution follows at its end.',
  'Once you have imported games, about half the sequences come from them and end on a threat you missed. The rest come from players at your level.',
];
