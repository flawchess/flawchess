import { describe, expect, it } from 'vitest';
import {
  PERSONA_REGISTRY,
  personaCalibratedElo,
  personaRatingIsLowerLimit,
} from '@/lib/personas/personaRegistry';
import { moveTone, noteCopy, notRankedReason, promptCopy, rosterCopy, scoreRating } from '@/lib/sparringCopy';
import type { PlayerRating } from '@/lib/sparringRating';
import { BOARD_ALWAYS_COUNTS_FROM } from '@/generated/sparring';
import { INITIAL_ROUTINE } from '@/lib/sparringRoutine';
import type { RoutineNote, RoutineState, SkipReason } from '@/lib/sparringRoutine';
import type { SparringMoveTier, SparringThreatResult } from '@/types/sparring';

/** One and two rows of the coach's panel on a 375 px phone (longest line measured to fit); its
 * height is fixed. */
const ONE_ROW = 33;
const TWO_ROWS = 48;

const points = { scored: 1, possible: 1 };
const THREATS: SparringThreatResult[] = [
  'caught',
  'smaller_threat',
  'correct_none',
  'accepted_unclear',
  'missed',
  'wrong_arrow',
  'false_alarm',
];
const TIERS: SparringMoveTier[] = ['good', 'inaccuracy', 'wrong'];

const NOTES: RoutineNote[] = [
  { kind: 'unscored' },
  ...(['spotted', 'missed'] as const).map(
    (hidden): RoutineNote => ({
      kind: 'threat',
      feedback: { result: 'accepted_unclear', correct: true, points, hidden },
    }),
  ),
  {
    kind: 'threat',
    feedback: { result: 'accepted_unclear', correct: true, points, no_clear_threat: true },
  },
  ...THREATS.map((result): RoutineNote => ({ kind: 'threat', feedback: { result, correct: true, points } })),
  ...[true, false].flatMap((is_blunder): RoutineNote[] => [
    { kind: 'move', critical: null, move: { is_blunder, tier: null, points } },
    ...[true, false].flatMap((one_critical) =>
      [true, false].flatMap((correct) =>
        TIERS.map(
          (tier): RoutineNote => ({
            kind: 'move',
            critical: { one_critical, correct, points },
            move: { is_blunder, tier, points },
          }),
        ),
      ),
    ),
  ]),
];

function stateWith(patch: Partial<RoutineState>, skip: SkipReason | null = null): RoutineState {
  const turn = {
    ply: 20,
    skip,
    asksThreat: false,
    answered: false,
    answer: null,
    answerReceived: false,
    waiting: false,
    unscored: false,
    threat: null,
    askCritical: false,
    guess: null,
  };
  return { ...INITIAL_ROUTINE, turn, ...patch };
}

describe('the coach’s copy fits the panel', () => {
  it('says every result in one row, and the guess and the move in one each', () => {
    const lines = NOTES.map(noteCopy);
    expect(lines.flat().filter(({ text }) => text.length > ONE_ROW)).toEqual([]);
    expect(Math.max(...lines.map((notes) => notes.length))).toBe(2);
  });

  it('keeps a wrong guess apart from the good move after it', () => {
    const critical = { one_critical: true, correct: false, points };
    const move = { is_blunder: false, tier: 'good', points } as const;
    expect(noteCopy({ kind: 'move', critical, move })).toEqual([
      { text: 'Wrong, only one was good.', tone: 'wrong' },
      { text: 'Your move was good.', tone: 'correct' },
    ]);
  });

  it('calls a threat that was too hard to ask for hidden, not unclear', () => {
    const say = (hidden: 'spotted' | 'missed' | null) =>
      noteCopy({ kind: 'threat', feedback: { result: 'accepted_unclear', correct: true, points, hidden } });
    expect(say('spotted')).toEqual([{ text: 'You spotted my hidden threat.', tone: 'correct' }]);
    expect(say('missed')).toEqual([{ text: 'I have a well-hidden threat.', tone: 'partial' }]);
    expect(say(null)).toEqual([{ text: 'Unclear, so accepted.', tone: 'correct' }]);
  });

  it('says why it accepted the answer when no single move is the threat', () => {
    const feedback = { result: 'accepted_unclear', correct: true, points, hidden: null } as const;
    expect(noteCopy({ kind: 'threat', feedback: { ...feedback, no_clear_threat: true } })).toEqual([
      { text: 'No clear threat, only plans.', tone: 'correct' },
    ]);
    expect(noteCopy({ kind: 'threat', feedback: { ...feedback, no_clear_threat: false } })).toEqual([
      { text: 'Unclear, so accepted.', tone: 'correct' },
    ]);
  });

  it('asks every question in one row and says the rest in two', () => {
    const questions = [
      promptCopy(stateWith({}), 'threat', null),
      promptCopy(stateWith({}), 'critical', null),
      promptCopy(stateWith({}), 'confirm', 'axb8=Q+'),
    ];
    expect(questions.filter((text) => text.length > ONE_ROW)).toEqual([]);

    const lines = [
      stateWith({}),
      stateWith({}, 'repeated'),
      stateWith({}, 'single_move'),
      stateWith({}, 'opening'),
      stateWith({ banked: 'decided' }),
      stateWith({ banked: 'limit' }),
      stateWith({ detached: 'game_over' }),
    ].flatMap((state) => [promptCopy(state, 'move', null), promptCopy(state, 'idle', null)]);
    expect(lines.filter((text) => text.length > TWO_ROWS)).toEqual([]);
  });
});

describe('the sound of a move', () => {
  const guess = (one_critical: boolean, correct: boolean) => ({
    one_critical,
    correct,
    points: { scored: correct ? 1 : 0, possible: 1 },
  });
  const SAFE = { is_blunder: false, tier: null, points: { scored: 0, possible: 0 } };
  const BLUNDER = { is_blunder: true, tier: null, points: { scored: -1, possible: 2 } };
  const rated = (tier: SparringMoveTier) => ({ is_blunder: false, tier, points });

  it('is that of 0 points after a wrong guess where several moves were good (D-92)', () => {
    expect([moveTone(guess(false, false), SAFE), moveTone(guess(false, false), null)]).toEqual(['wrong', 'wrong']);
    expect([moveTone(guess(false, true), SAFE), moveTone(guess(false, true), null)]).toEqual(['correct', 'correct']);
    expect(moveTone(guess(false, true), BLUNDER)).toBe('wrong');
  });

  it('is partial where the move earned points in spite of a wrong guess', () => {
    // A safe move without the threat check.
    expect(moveTone(guess(false, false), { ...SAFE, points })).toBe('partial');
    expect(moveTone(guess(true, false), rated('good'))).toBe('partial');
    expect(moveTone(guess(true, true), rated('inaccuracy'))).toBe('partial');
    expect(moveTone(guess(true, true), rated('good'))).toBe('correct');
    expect(moveTone(null, SAFE)).toBe('correct');
  });
});

describe('the Score % of a line', () => {
  it('is never below 0, and none without points', () => {
    expect(scoreRating({ scored: -1, possible: 2 })).toEqual({ ...scoreRating({ scored: 0, possible: 2 }) });
    expect(scoreRating({ scored: -1, possible: 2 })?.percentage).toBe(0);
    expect(scoreRating({ scored: 0, possible: 0 })).toBeNull();
  });
});

describe('the rating rule of the leaderboards', () => {
  const imported = (value: number): PlayerRating => ({ value, source: 'imported_games' });
  const fromBots = (value: number): PlayerRating => ({ value, source: 'bot_games' });

  // The bot's rating as shown, so that the test holds after a relabelling.
  const bot = { ...PERSONA_REGISTRY['wall-1200'], calibratedLabel: '~1400' };

  it('is the server’s: a bot more than 250 points below the player is too weak', () => {
    expect(notRankedReason(bot, imported(1650))).toBeNull();
    expect(notRankedReason(bot, imported(1651))).toBe('bot_too_weak');
    expect(notRankedReason(bot, imported(900))).toBeNull();
    expect(notRankedReason(bot, null)).toBe('no_rating');
  });

  it('is stricter for a rating from bot games: the bot has to be as strong as the player', () => {
    expect(notRankedReason(bot, fromBots(1400))).toBeNull();
    expect(notRankedReason(bot, fromBots(1401))).toBe('bot_too_weak');
    expect(notRankedReason(PERSONA_REGISTRY['wall-1800'], fromBots(2850))).toBeNull();
  });

  it('lets exactly the bots with a lower limit for a rating ("2400+") always count', () => {
    const all = Object.values(PERSONA_REGISTRY);
    const always = all.filter((persona) => personaCalibratedElo(persona) >= BOARD_ALWAYS_COUNTS_FROM);
    // Fails after a relabelling that moves the top row: change BOARD_ALWAYS_COUNTS_FROM with it.
    expect(always).toEqual(all.filter(personaRatingIsLowerLimit));
    expect(always).toHaveLength(4);
    expect(all.filter((persona) => notRankedReason(persona, imported(3000)) === null)).toEqual(always);
  });

  it('holds for the rows of Phase 289 too: the bottom row counts for beginners only', () => {
    for (const persona of Object.values(PERSONA_REGISTRY).filter(({ rung }) => rung === 600)) {
      expect(notRankedReason(persona, imported(850)), persona.id).toBeNull();
      expect(notRankedReason(persona, imported(1500)), persona.id).toBe('bot_too_weak');
    }
  });

  it('is said with the player’s rating', () => {
    expect(rosterCopy(imported(1778), true)).toMatch(/~1778\. The faded bots are too weak/);
    expect(rosterCopy(imported(800), true)).toMatch(/~800\. All of these bots count/);
    expect(rosterCopy(imported(3000), true)).toMatch(/~3000\. The faded bots are too weak/);
  });

  it('without a rating asks for an import only from players who have not imported', () => {
    expect(rosterCopy(null, false)).toMatch(/import your games/);
    expect(rosterCopy(null, true)).toMatch(/can't work out your rating/);
  });

  it('says where a rating from bot games comes from, and how to get one', () => {
    expect(rosterCopy(fromBots(1160), true)).toMatch(/Going by your bot games, your rating is ~1160\. The faded bots are weaker than that/);
    expect(rosterCopy(null, false)).toMatch(/play 30 against the named bots/);
    expect(rosterCopy(null, true)).toMatch(/After 30 games against the named bots/);
  });
});
