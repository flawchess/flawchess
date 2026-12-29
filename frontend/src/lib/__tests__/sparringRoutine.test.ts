import { describe, expect, it } from 'vitest';
import { Chess } from 'chess.js';
import { MAX_TAKEN_BACK } from '@/generated/sparring';
import {
  INITIAL_ROUTINE,
  confirmsMove,
  hasRoutine,
  moveRequestFor,
  phaseOf,
  planTurn,
  previewAfterDrop,
  restoredRoutine,
  routineReducer,
  uciMoves,
} from '@/lib/sparringRoutine';
import type { RoutineEvent, RoutineState, SparringConfig } from '@/lib/sparringRoutine';
import type { SparringTurnResponse } from '@/types/sparring';

const ALL_ON: SparringConfig = { threat: true, critical: true, blunder: true, liveFeedback: true };

/** 16 plies of a quiet Italian, White to move. */
const OPENING =
  'e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d3 d7d6 e1g1 e8g8 f1e1 a7a6 c4b3 c5a7'.split(' ');
const PLY = OPENING.length;

function response(patch: Partial<SparringTurnResponse> = {}): SparringTurnResponse {
  return {
    ply: PLY,
    routine: true,
    asks_threat: true,
    graded: false,
    ask_critical: false,
    banked: null,
    answered: false,
    late: false,
    moved: false,
    threat: null,
    critical: null,
    move: null,
    points: null,
    ...patch,
  };
}

const CAUGHT = { result: 'caught', correct: true, points: { scored: 3, possible: 3 } } as const;
const MISSED = { result: 'missed', correct: false, points: { scored: 0, possible: 3 } } as const;

function run(events: RoutineEvent[], from: RoutineState = INITIAL_ROUTINE): RoutineState {
  return events.reduce(routineReducer, from);
}

/** The player's clock when the turn begins, and what it shows at the steps after it. */
const CLOCK = 300_000;
const OPEN: RoutineEvent = { type: 'OPEN_TURN', plan: planTurn(OPENING, ALL_ON), clockMs: CLOCK };
const NONE_ANSWERED: RoutineEvent = { type: 'ANSWER', answer: { kind: 'none' }, wait: true, clockMs: CLOCK - 9_000 };

describe('planTurn', () => {
  it('asks nothing in the opening and the threat question from move 6 on', () => {
    // White and Black: after 8 and 9 half-moves nothing, after 10 and 11 the first question.
    for (const ply of [8, 9]) {
      expect(planTurn(OPENING.slice(0, ply), ALL_ON)).toEqual({ ply, skip: 'opening', asksThreat: false });
    }
    for (const ply of [10, 11]) {
      expect(planTurn(OPENING.slice(0, ply), ALL_ON)).toEqual({ ply, skip: null, asksThreat: true });
    }
  });

  it('keeps the routine but not the threat question when that check is off', () => {
    expect(planTurn(OPENING, { ...ALL_ON, threat: false })).toEqual({ ply: PLY, skip: null, asksThreat: false });
  });

  it('asks nothing in a position that was on the board before', () => {
    const shuffled = [...OPENING, 'b3c2', 'a7b8', 'c2b3', 'b8a7'];
    expect(planTurn(shuffled, ALL_ON).skip).toBe('repeated');
  });

  it('leaves out the threat question in check, and everything with a single legal move', () => {
    const check = [...OPENING, 'h2h3', 'a7f2'];
    expect(planTurn(check, ALL_ON)).toEqual({ ply: check.length, skip: null, asksThreat: false });
    // Nf2+ against the king on h1: Kg1 is the only move.
    const oneMove = [...OPENING, 'b3c4', 'f6g4', 'g1h1', 'g4f2'];
    expect(planTurn(oneMove, ALL_ON).skip).toBe('single_move');
  });
});

describe('confirmsMove', () => {
  const RIGHT_NONE = { result: 'correct_none', correct: true, points: { scored: 1, possible: 1 } } as const;
  const answered = (patch: Partial<SparringTurnResponse>): RoutineState =>
    run([OPEN, NONE_ANSWERED, { type: 'SERVER', source: 'answer', response: response({ graded: true, answered: true, ...patch }) }]);

  it('leaves out only the turns called quiet by the bot (D-89)', () => {
    expect(confirmsMove(answered({ threat: RIGHT_NONE }), ALL_ON)).toBe(false);
    expect(confirmsMove(answered({ threat: RIGHT_NONE, ask_critical: true }), ALL_ON)).toBe(true);
    expect(confirmsMove(answered({ threat: { ...RIGHT_NONE, result: 'false_alarm', correct: false } }), ALL_ON)).toBe(true);
    expect(confirmsMove(answered({ threat: { ...RIGHT_NONE, result: 'accepted_unclear' } }), ALL_ON)).toBe(true);
    expect(confirmsMove(answered({ threat: MISSED }), ALL_ON)).toBe(true);
    // No threat question at all: the check is off, or the player is in check.
    expect(confirmsMove(run([OPEN]), ALL_ON)).toBe(true);
  });

  it('confirms nothing with the blunder check off or without a routine', () => {
    expect(confirmsMove(answered({ threat: MISSED }), { ...ALL_ON, blunder: false })).toBe(false);
    expect(confirmsMove(answered({ banked: 'decided' }), ALL_ON)).toBe(false);
  });
});

describe('routineReducer', () => {
  it('holds the player until the verdict, then lets them move', () => {
    const asked = run([OPEN]);
    expect(phaseOf(asked, false)).toBe('threat');
    const waiting = run([NONE_ANSWERED], asked);
    expect(phaseOf(waiting, false)).toBe('waiting');
    const judged = run(
      [{ type: 'SERVER', source: 'answer', response: response({ graded: true, answered: true, threat: CAUGHT, points: { scored: 3, possible: 3 } }) }],
      waiting,
    );
    expect(phaseOf(judged, false)).toBe('move');
    expect(judged.points).toEqual({ scored: 3, possible: 3 });
    expect(judged.gain).toEqual({ points: 3, id: `threat-${PLY}` });
    expect(judged.note).toEqual({ kind: 'threat', feedback: CAUGHT });
  });

  it('asks the critical question after the verdict and lets the preview win over it', () => {
    const state = run([
      OPEN,
      NONE_ANSWERED,
      { type: 'SERVER', source: 'answer', response: response({ graded: true, answered: true, ask_critical: true, threat: MISSED }) },
    ]);
    expect(phaseOf(state, false)).toBe('critical');
    expect(phaseOf(state, true)).toBe('confirm');
    expect(phaseOf(run([{ type: 'GUESS', oneCritical: true, clockMs: CLOCK }], state), false)).toBe('move');
  });

  it('keeps a grade that arrives before the bot move is on the board', () => {
    const early = run([
      { type: 'SERVER', source: 'turn', response: response({ graded: true, ask_critical: true }) },
    ]);
    expect(early.turn).toBeNull();
    expect(run([OPEN], early).turn?.askCritical).toBe(true);
    // One for another position is dropped.
    const stale = run([{ type: 'SERVER', source: 'turn', response: response({ ply: PLY - 2, ask_critical: true }) }]);
    expect(run([OPEN], stale).turn?.askCritical).toBe(false);
  });

  it('lets the player go when no verdict comes, and ignores one that comes later', () => {
    const gone = run([OPEN, NONE_ANSWERED, { type: 'GIVE_UP', ply: PLY }]);
    expect(phaseOf(gone, false)).toBe('move');
    expect(gone.note).toEqual({ kind: 'unscored' });
    const late = run([{ type: 'SERVER', source: 'answer', response: response({ answered: true, threat: CAUGHT }) }], gone);
    expect(late.note).toEqual({ kind: 'unscored' });
    expect(late.gain).toBeNull();
    // A give-up of another turn changes nothing.
    const waiting = run([OPEN, NONE_ANSWERED]);
    expect(run([{ type: 'GIVE_UP', ply: PLY - 2 }], waiting)).toBe(waiting);
  });

  it('does not end the wait on the answer to the turn request, only on the answer itself', () => {
    const waiting = run([OPEN, NONE_ANSWERED]);
    const turnRead = run([{ type: 'SERVER', source: 'turn', response: response({ graded: true }) }], waiting);
    expect(phaseOf(turnRead, false)).toBe('waiting');
    const answered = run([{ type: 'SERVER', source: 'answer', response: response({ answered: true }) }], waiting);
    expect(answered.turn?.unscored).toBe(true);
  });

  it('shows the feedback of a move once, also when it arrives on the next turn', () => {
    const move = { is_blunder: false, tier: null, points: { scored: 1, possible: 1 } };
    const event: RoutineEvent = {
      type: 'SERVER',
      source: 'move',
      response: response({ moved: true, move, points: { scored: 4, possible: 4 } }),
    };
    const next: RoutineEvent = { type: 'OPEN_TURN', plan: planTurn([...OPENING, 'b1d2', 'c8e6'], ALL_ON), clockMs: CLOCK };
    const state = run([OPEN, { type: 'PLAY' }, next, event]);
    expect(state.turn?.ply).toBe(PLY + 2);
    expect(state.note).toEqual({ kind: 'move', critical: null, move });
    expect(state.points).toEqual({ scored: 4, possible: 4 });
    const answered = run([NONE_ANSWERED], state);
    expect(answered.note).toBeNull();
    expect(run([event], answered).note).toBeNull();
  });

  it('says nothing about a move from an earlier turn, but counts its points', () => {
    // Bug: after an outage the moves were sent again, and "That was a blunder" came turns later.
    const move = { is_blunder: true, tier: null, points: { scored: 0, possible: 1 } };
    const line = [...OPENING, 'b1d2', 'c8e6'];
    const state = run([
      OPEN,
      { type: 'PLAY' },
      { type: 'OPEN_TURN', plan: planTurn(line, ALL_ON), clockMs: CLOCK },
      { type: 'PLAY' },
      { type: 'SERVER', source: 'move', response: response({ moved: true, move, points: { scored: 3, possible: 4 } }) },
    ]);
    expect(state.note).toBeNull();
    expect(state.gain).toBeNull();
    expect(state.points).toEqual({ scored: 3, possible: 4 });
  });

  it('does not let the grade of the last move cover the verdict on the next threat', () => {
    const move = { is_blunder: false, tier: null, points: { scored: 1, possible: 1 } };
    const state = run([
      OPEN,
      { type: 'PLAY' },
      { type: 'OPEN_TURN', plan: planTurn([...OPENING, 'b1d2', 'c8e6'], ALL_ON), clockMs: CLOCK },
      NONE_ANSWERED,
      { type: 'SERVER', source: 'answer', response: response({ ply: PLY + 2, answered: true, threat: MISSED }) },
      { type: 'SERVER', source: 'move', response: response({ moved: true, move }) },
    ]);
    expect(state.note).toEqual({ kind: 'threat', feedback: MISSED });
    expect(state.gain).toEqual({ points: 1, id: `move-${PLY}` });
  });

  it.each([null, { scored: 0, possible: 0 }])('shows no points badge for a move that does not score (%j)', (points) => {
    const move = { is_blunder: false, tier: null, points };
    const state = run([OPEN, { type: 'PLAY' }, { type: 'SERVER', source: 'move', response: response({ moved: true, move }) }]);
    expect(state.gain).toBeNull();
    expect(state.note).toEqual({ kind: 'move', critical: null, move });
  });

  it('shows the points a blunder takes back, with the guess in them', () => {
    const move = { is_blunder: true, tier: 'wrong', points: { scored: -4, possible: 2 } } as const;
    const critical = { one_critical: true, correct: true, points: { scored: 1, possible: 1 } };
    const state = run([OPEN, { type: 'PLAY' }, { type: 'SERVER', source: 'move', response: response({ moved: true, move, critical }) }]);
    expect(state.gain).toEqual({ points: -3, id: `move-${PLY}` });
  });

  it('never lets the points run backwards when answers overtake each other', () => {
    const state = run([
      { type: 'SERVER', source: 'turn', response: response({ ply: PLY + 2, points: { scored: 7, possible: 9 } }) },
      { type: 'SERVER', source: 'move', response: response({ ply: PLY, moved: true, points: { scored: 4, possible: 4 } }) },
    ]);
    expect(state.points).toEqual({ scored: 7, possible: 9 });
  });

  it('keeps the points of the answer when the turn request comes back after it', () => {
    const state = run([
      OPEN,
      NONE_ANSWERED,
      { type: 'SERVER', source: 'answer', response: response({ answered: true, threat: CAUGHT, points: { scored: 13, possible: 16 } }) },
      { type: 'SERVER', source: 'turn', response: response({ points: { scored: 10, possible: 13 } }) },
    ]);
    expect(state.points).toEqual({ scored: 13, possible: 16 });
    // The move's request is the latest of a turn. It can hold fewer: an answer the player no longer
    // waited for is taken out.
    const moved = run(
      [{ type: 'PLAY' }, { type: 'SERVER', source: 'move', response: response({ moved: true, points: { scored: 10, possible: 13 } }) }],
      state,
    );
    expect(moved.points).toEqual({ scored: 10, possible: 13 });
  });

  it('stops asking once the points are banked, and frees a waiting player', () => {
    const state = run([
      OPEN,
      NONE_ANSWERED,
      { type: 'SERVER', source: 'answer', response: response({ routine: false, banked: 'decided' }) },
    ]);
    expect(state.banked).toBe('decided');
    expect(state.turn?.waiting).toBe(false);
    expect(hasRoutine(state)).toBe(false);
    expect(phaseOf(state, false)).toBe('move');
    expect(phaseOf(run([OPEN], { ...state, turn: null }), false)).toBe('move');
  });

  it('plays on without questions when the server has dropped the game', () => {
    const state = run([OPEN, NONE_ANSWERED, { type: 'DETACH', reason: 'game_over' }]);
    expect(state.turn?.waiting).toBe(false);
    expect(phaseOf(state, false)).toBe('move');
    expect(moveRequestFor(state, OPENING, 'b1d2', ALL_ON, CLOCK)).toBeNull();
  });
});

describe('moveRequestFor', () => {
  it('repeats the answer only while the server has not confirmed it', () => {
    const given = run([OPEN, NONE_ANSWERED, { type: 'GIVE_UP', ply: PLY }]);
    expect(moveRequestFor(given, OPENING, 'b1d2', ALL_ON, CLOCK - 20_000)).toEqual({
      moves: OPENING,
      move: 'b1d2',
      guessed_critical: null,
      gave_up: true,
      answer: { kind: 'none' },
      taken_back: [],
      answer_ms: 9_000,
      guess_ms: null,
      move_ms: 20_000,
    });
    const confirmed = run([
      OPEN,
      NONE_ANSWERED,
      { type: 'SERVER', source: 'answer', response: response({ answered: true, threat: CAUGHT }) },
    ]);
    const sent = moveRequestFor(confirmed, OPENING, 'b1d2', ALL_ON, CLOCK);
    expect(sent?.answer).toBeNull();
    expect(sent?.gave_up).toBe(false);
  });

  it('never says "gave up" with live feedback off, where nobody waits (D-27)', () => {
    const state = run([OPEN, { type: 'ANSWER', answer: { kind: 'none' }, wait: false, clockMs: CLOCK }, { type: 'SERVER', source: 'answer', response: response({ answered: true, late: true }) }]);
    expect(moveRequestFor(state, OPENING, 'b1d2', { ...ALL_ON, liveFeedback: false }, CLOCK)?.gave_up).toBe(false);
  });

  it('sends nothing for a turn without a routine', () => {
    const early = OPENING.slice(0, 4);
    const state = run([{ type: 'OPEN_TURN', plan: planTurn(early, ALL_ON), clockMs: CLOCK }]);
    expect(moveRequestFor(state, early, 'f1c4', ALL_ON, CLOCK)).toBeNull();
  });
});

describe('the record of a turn (D-67)', () => {
  const taken = (uci: string): RoutineEvent => ({ type: 'TAKE_BACK', uci });

  it('goes out with the move: what was tried and taken back, and when each step was taken', () => {
    const state = run([
      OPEN,
      NONE_ANSWERED,
      { type: 'SERVER', source: 'answer', response: response({ answered: true, ask_critical: true, threat: CAUGHT }) },
      { type: 'GUESS', oneCritical: false, clockMs: CLOCK - 12_400 },
      taken('h2h3'),
      taken('b1d2'),
      taken('h2h3'),
    ]);
    expect(moveRequestFor(state, OPENING, 'b1d2', ALL_ON, CLOCK - 31_000)).toMatchObject({
      taken_back: ['h2h3', 'b1d2', 'h2h3'],
      answer_ms: 9_000,
      guess_ms: 12_400,
      move_ms: 31_000,
    });
  });

  it('starts anew with every turn and survives a reload', () => {
    const state = run([OPEN, taken('h2h3')]);
    expect(restoredRoutine(state).turn).toEqual(state.turn);
    const next = run([{ type: 'PLAY' }, OPEN], state);
    expect(moveRequestFor(next, OPENING, 'b1d2', ALL_ON, CLOCK)?.taken_back).toEqual([]);
  });

  it('never sends more than the server takes, and no negative time', () => {
    const state = run([OPEN, ...Array.from({ length: MAX_TAKEN_BACK + 5 }, () => taken('h2h3'))]);
    const sent = moveRequestFor(state, OPENING, 'b1d2', ALL_ON, CLOCK + 50);
    expect(sent?.taken_back).toHaveLength(MAX_TAKEN_BACK);
    expect(sent?.move_ms).toBe(0);
  });

  it('drops the time of an answer that is asked again after a reload', () => {
    expect(restoredRoutine(run([OPEN, NONE_ANSWERED])).turn?.answerMs).toBeNull();
  });
});

describe('restoredRoutine', () => {
  it('asks again for an answer whose verdict was awaited at the reload', () => {
    const restored = restoredRoutine(run([OPEN, NONE_ANSWERED]));
    expect(phaseOf(restored, false)).toBe('threat');
    // Unless the server has it.
    const known = run([{ type: 'SERVER', source: 'turn', response: response({ answered: true, graded: true, threat: CAUGHT }) }], restored);
    expect(phaseOf(known, false)).toBe('move');
  });

  it('keeps a finished answer, the guess and the points', () => {
    const state = run([
      OPEN,
      NONE_ANSWERED,
      { type: 'SERVER', source: 'answer', response: response({ answered: true, ask_critical: true, threat: CAUGHT, points: { scored: 3, possible: 3 } }) },
      { type: 'GUESS', oneCritical: false, clockMs: CLOCK },
    ]);
    const restored = restoredRoutine(state);
    expect(restored.turn).toEqual(state.turn);
    expect(restored.points).toEqual({ scored: 3, possible: 3 });
    expect(restored.gain).toBeNull();
  });

  it('forgets the bank of a bot move that was not on the board yet, since the bot chooses again (D-29)', () => {
    const banked = response({ ply: PLY + 2, routine: false, banked: 'decided' });
    const early = run([OPEN, { type: 'PLAY' }, { type: 'SERVER', source: 'turn', response: banked }]);
    expect(early.banked).toBe('decided');
    expect(restoredRoutine(early).banked).toBeNull();

    // The answer can come twice.
    const twice = run([{ type: 'SERVER', source: 'turn', response: banked }], early);
    expect(restoredRoutine(twice).banked).toBeNull();

    // Banked by a turn before it: another bot move changes nothing.
    const late = response({ ply: PLY, moved: true, late: true, banked: 'decided' });
    const before = run([
      OPEN,
      { type: 'PLAY' },
      { type: 'SERVER', source: 'move', response: late },
      { type: 'SERVER', source: 'turn', response: banked },
    ]);
    expect(before.early).not.toBeNull();
    expect(restoredRoutine(before).banked).toBe('decided');

    // On the board it stays: the server is not asked again.
    const line = [...OPENING, 'b1d2', 'c8e6'];
    const onBoard = run([{ type: 'OPEN_TURN', plan: planTurn(line, ALL_ON), clockMs: CLOCK }], early);
    expect(restoredRoutine(onBoard).banked).toBe('decided');
    expect(restoredRoutine(run([{ type: 'PLAY' }], onBoard)).banked).toBe('decided');
  });
});

describe('previewAfterDrop', () => {
  const fen = (() => {
    const chess = new Chess();
    for (const uci of OPENING) chess.move(uci);
    return chess.fen();
  })();

  it('shows a legal move and refuses an illegal one', () => {
    expect(previewAfterDrop(fen, null, 'b1', 'd2')).toMatchObject({ uci: 'b1d2', san: 'Nbd2' });
    expect(previewAfterDrop(fen, null, 'b1', 'b5')).toBeNull();
  });

  it('moves the previewed piece on from where it stood, and back takes the move back', () => {
    const first = previewAfterDrop(fen, null, 'b1', 'd2');
    expect(previewAfterDrop(fen, first, 'd2', 'a3')).toMatchObject({ uci: 'b1a3' });
    expect(previewAfterDrop(fen, first, 'd2', 'b1')).toBeNull();
    expect(previewAfterDrop(fen, first, 'd2', 'd8')).toBe(first);
  });

  it('tries another piece from the live position', () => {
    const first = previewAfterDrop(fen, null, 'b1', 'd2');
    expect(previewAfterDrop(fen, first, 'd3', 'd4')).toMatchObject({ uci: 'd3d4' });
    expect(previewAfterDrop(fen, first, 'e8', 'e7')).toBe(first);
  });
});

describe('uciMoves', () => {
  it('reads the SAN history, promotions included', () => {
    expect(uciMoves(['e4', 'd5', 'exd5', 'c6', 'dxc6', 'Nf6', 'cxb7', 'Nbd7', 'bxa8=Q'])).toEqual([
      'e2e4', 'd7d5', 'e4d5', 'c7c6', 'd5c6', 'g8f6', 'c6b7', 'b8d7', 'b7a8q',
    ]);
  });
});
