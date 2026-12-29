/** sparringReview (Phase 288 D-73, AC-26): the words of a turn, and only its scored parts. */
import { describe, expect, it } from 'vitest';
import { reviewParts } from '@/lib/sparringReview';
import type { SparringMoveFeedback, SparringThreatFeedback, SparringTurnReview } from '@/types/sparring';

const EMPTY: SparringTurnReview = {
  ply: 18,
  threats: [],
  smaller: [],
  wrong_arrow: null,
  points: { scored: 0, possible: 0 },
  threat: null,
  critical: null,
  move: null,
};
const ONE = { scored: 1, possible: 1 };

const texts = (patch: Partial<SparringTurnReview>): string[] =>
  reviewParts({ ...EMPTY, ...patch }).map(({ text }) => text);
const threat = (patch: Partial<SparringThreatFeedback>): string[] =>
  texts({ threat: { result: 'accepted_unclear', correct: true, points: ONE, ...patch } });
const move = (patch: Partial<SparringMoveFeedback>): string[] =>
  texts({ move: { is_blunder: false, tier: null, points: ONE, ...patch } });

describe('reviewParts', () => {
  it('lists the parts in the order they were asked, each with its points', () => {
    expect(
      reviewParts({
        ...EMPTY,
        threat: { result: 'missed', correct: false, points: { scored: 0, possible: 3 } },
        critical: { one_critical: true, correct: true, points: ONE },
        move: { is_blunder: false, tier: 'inaccuracy', points: { scored: 2, possible: 3 } },
      }),
    ).toEqual([
      { key: 'threat', text: 'Threat missed', points: { scored: 0, possible: 3 } },
      { key: 'guess', text: 'Guessed one critical', points: ONE },
      { key: 'move', text: 'Inaccurate move', points: { scored: 2, possible: 3 } },
    ]);
  });

  it('names the answer to the threat question', () => {
    expect(threat({ result: 'caught' })).toEqual(['Threat spotted']);
    expect(threat({ result: 'correct_none' })).toEqual(['No threat, right']);
    expect(threat({ result: 'false_alarm' })).toEqual(['False alarm']);
    expect(threat({})).toEqual(['Unclear, accepted']);
    expect(threat({ no_clear_threat: true })).toEqual(['No clear threat']);
    expect(threat({ hidden: 'missed' })).toEqual(['Hidden threat']);
    expect(threat({ hidden: 'spotted' })).toEqual(['Hidden threat spotted']);
  });

  it('names the move, a blunder first', () => {
    expect(move({})).toEqual(['Safe move']);
    expect(move({ tier: 'good' })).toEqual(['Good move']);
    expect(move({ tier: 'wrong' })).toEqual(['Weak move']);
    expect(move({ tier: 'wrong', is_blunder: true })).toEqual(['Blunder']);
  });

  it.each([
    [true, true, 'Guessed one critical'],
    [true, false, 'Guessed several'],
    [false, true, 'Guessed several'],
    [false, false, 'Guessed one critical'],
  ])('names the guess of the player, not the truth (one critical: %s, correct: %s)', (one_critical, correct, text) => {
    const points = { scored: correct ? 1 : 0, possible: 1 };
    expect(texts({ critical: { one_critical, correct, points } })).toEqual([text]);
  });

  it('leaves out a move that was not scored', () => {
    expect(move({ points: null })).toEqual([]);
  });
});
