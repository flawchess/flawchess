import { describe, expect, it } from 'vitest';
import { noteCopy, promptCopy } from '@/lib/sparringCopy';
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
  it('says every result in one row', () => {
    const texts = NOTES.map((note) => noteCopy(note).text);
    expect(texts.filter((text) => text.length > ONE_ROW)).toEqual([]);
    expect(new Set(texts)).toContain('Right, one critical. Good move.');
    expect(new Set(texts)).toContain('No, several. Blunder.');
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
