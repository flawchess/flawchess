/**
 * Threat Check drill logic (Phase 273): the null-move arrow legality (D-11) and the window
 * reducer's flow (D-09).
 */
import { describe, expect, it } from 'vitest';
import {
  betterMovePrompt,
  isCorrect,
  lastShownUci,
  nullMoveFen,
  opponentArrowUci,
  outcomeHeadline,
  resultCopy,
  resultTone,
  windowFen,
  windowReducer,
} from '@/lib/threatCheckDrill';
import type { WindowState } from '@/lib/threatCheckDrill';
import type { ThreatAnswerResponse, ThreatBetterMoveTask, ThreatWindowStartResponse } from '@/types/threatCheck';

/** 1. e4 e5 2. Bc4 Nc6 3. Qh5: black to move, white threatens Qxf7#. */
const QUESTION_FEN = 'r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3';
/** The position before 3. Qh5 (the Ready gate). */
const START_FEN = 'r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/8/PPPP1PPP/RNBQK1NR w KQkq - 2 3';

function startResponse(over: Partial<ThreatWindowStartResponse> = {}): ThreatWindowStartResponse {
  return {
    position: 0,
    start_fen: START_FEN,
    orientation: 'black',
    prior_uci: 'b8c6',
    is_own: false,
    awaiting_ready: true,
    shown_ucis: [],
    answered: [],
    prompt: null,
    question_seconds: 12,
    window_points: 0,
    session_points: 0,
    outcome: null,
    better_move: null,
    ...over,
  };
}

const PROMPT = { question_idx: 1, path_ucis: ['d1h5'], timer_remaining_ms: 12_400 };

function graded(over: Partial<ThreatAnswerResponse> = {}): ThreatAnswerResponse {
  return {
    question_idx: 1,
    result: 'caught',
    points_awarded: 3,
    window_points: 3,
    session_points: 3,
    window_ended: false,
    outcome: null,
    next_prompt: { question_idx: 2, path_ucis: ['d1h5', 'g8f6', 'h5f7'], timer_remaining_ms: 12_800 },
    better_move: null,
    ...over,
  };
}

describe('nullMoveFen / opponentArrowUci', () => {
  it('passes the move to the other side and clears en passant', () => {
    const fen = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq e6 0 2';
    expect(nullMoveFen(fen).split(' ').slice(1, 4)).toEqual(['b', 'KQkq', '-']);
  });

  it("counts Black's pass as the end of the move, White's not", () => {
    // White passes move 2: Black still plays move 2.
    expect(nullMoveFen('rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2').split(' ')[5]).toBe('2');
    // Black passes move 3: White plays move 4.
    expect(nullMoveFen(QUESTION_FEN).split(' ').slice(1, 6)).toEqual(['w', 'KQkq', '-', '3', '4']);
  });

  it('accepts an opponent move and refuses the player own pieces and impossible moves', () => {
    expect(opponentArrowUci(QUESTION_FEN, 'h5', 'f7')).toBe('h5f7');
    // A black (player) piece: not an answer.
    expect(opponentArrowUci(QUESTION_FEN, 'g8', 'f6')).toBeNull();
    // A white piece, but not a legal move.
    expect(opponentArrowUci(QUESTION_FEN, 'h5', 'a1')).toBeNull();
    // An empty square.
    expect(opponentArrowUci(QUESTION_FEN, 'e3', 'e4')).toBeNull();
  });
});

describe('a promotion arrow', () => {
  // White (the player) to move; Black's b-pawn promotes on b1 or takes on a1 or c1.
  const PROMOTION_FEN = '4k3/8/8/8/8/8/1p4PP/R1B3K1 w - - 0 40';

  it('is sent as a queen, by a push and by a capture', () => {
    // chess.js lists the knight first: the first match sent b2b1n.
    expect(opponentArrowUci(PROMOTION_FEN, 'b2', 'b1')).toBe('b2b1q');
    expect(opponentArrowUci(PROMOTION_FEN, 'b2', 'a1')).toBe('b2a1q');
  });
});

describe('windowReducer', () => {
  it('walks Ready gate -> animation -> question -> grade -> next question -> closing', () => {
    let state: WindowState = windowReducer({ phase: 'loading' }, {
      type: 'LOADED',
      response: startResponse(),
      now: 0,
    });
    expect(state.phase).toBe('ready');
    if (state.phase !== 'ready') return;
    expect(windowFen(state.win)).toBe(START_FEN);
    expect(lastShownUci(state.win)).toBe('b8c6');

    state = windowReducer(state, { type: 'READY' });
    expect(state.phase).toBe('beginning');
    state = windowReducer(state, {
      type: 'LOADED',
      response: startResponse({ awaiting_ready: false, prompt: PROMPT }),
      now: 1_000,
    });
    expect(state.phase).toBe('animating');
    state = windowReducer(state, { type: 'ANIMATE_TICK', now: 1_400 });
    expect(state.phase).toBe('question');
    if (state.phase !== 'question') return;
    expect(windowFen(state.win)).toBe(QUESTION_FEN);
    // The clock is the server's deadline from the question's start, capped at 12 s.
    expect(state.clock.durationMs).toBe(12_000);

    state = windowReducer(state, { type: 'SUBMIT', arrow: 'h5f7' });
    expect(state.phase).toBe('grading');
    state = windowReducer(state, { type: 'GRADED', response: graded(), now: 5_000 });
    // D-39: the graded arrow is held on its own position, then the next moves play.
    expect(state.phase).toBe('holding');
    if (state.phase !== 'holding') return;
    expect(windowFen(state.win)).toBe(QUESTION_FEN);
    expect(state.flash.arrow).toBe('h5f7');
    state = windowReducer(state, { type: 'HOLD_DONE' });
    expect(state.phase).toBe('animating');
    if (state.phase !== 'animating') return;
    expect(state.flash?.result).toBe('caught');
    expect(state.win.windowPoints).toBe(3);

    state = windowReducer(state, { type: 'ANIMATE_TICK', now: 5_400 });
    state = windowReducer(state, { type: 'ANIMATE_TICK', now: 5_800 });
    expect(state.phase).toBe('question');
    state = windowReducer(state, { type: 'SUBMIT', arrow: null });
    state = windowReducer(state, {
      type: 'GRADED',
      response: graded({ question_idx: 2, result: 'missed', points_awarded: 0, window_ended: true, outcome: 'missed', next_prompt: null }),
      now: 9_000,
    });
    expect(state.phase).toBe('closing');
    state = windowReducer(state, { type: 'CLOSING_DONE' });
    expect(state.phase).toBe('ended');
  });

  it('holds the feedback after "No threat" too, before the next moves play (Phase 283 D-19)', () => {
    let state: WindowState = windowReducer(
      { phase: 'loading' },
      { type: 'LOADED', response: startResponse({ awaiting_ready: false, prompt: PROMPT }), now: 0 },
    );
    state = windowReducer(state, { type: 'ANIMATE_TICK', now: 400 });
    state = windowReducer(state, { type: 'SUBMIT', arrow: null });
    state = windowReducer(state, { type: 'GRADED', response: graded({ result: 'correct_none' }), now: 5_000 });
    // Until Phase 283 only a drawn arrow was held, and this answer played on at once.
    expect(state.phase).toBe('holding');
    if (state.phase !== 'holding') return;
    expect(state.flash.arrow).toBeNull();
    expect(windowFen(state.win)).toBe(QUESTION_FEN);
    expect(windowReducer(state, { type: 'HOLD_DONE' }).phase).toBe('animating');
  });

  describe('a window played through (Phase 283)', () => {
    const NEXT = { question_idx: 2, path_ucis: ['d1h5', 'g8f6', 'h5f7'], timer_remaining_ms: 12_800 };

    function onQuestion(): WindowState {
      const state = windowReducer(
        { phase: 'loading' },
        { type: 'LOADED', response: startResponse({ awaiting_ready: false, prompt: PROMPT }), now: 0 },
      );
      return windowReducer(state, { type: 'ANIMATE_TICK', now: 400 });
    }

    it('holds a wrong arrow with its grade and no points, then plays on to the next question', () => {
      let state = windowReducer(onQuestion(), { type: 'SUBMIT', arrow: 'c4f7' });
      const wrong = graded({ result: 'wrong_arrow', points_awarded: 0, window_points: 0, session_points: 0 });
      state = windowReducer(state, { type: 'GRADED', response: wrong, now: 5_000 });
      expect(state.phase).toBe('holding');
      if (state.phase !== 'holding') return;
      expect(state.flash).toEqual({ result: 'wrong_arrow', points: 0, arrow: 'c4f7', id: '1' });
      expect(resultTone(state.flash.result)).toBe('wrong');
      expect(state.win.answered).toBe(1);
      state = windowReducer(state, { type: 'HOLD_DONE' });
      state = windowReducer(state, { type: 'ANIMATE_TICK', now: 6_300 });
      state = windowReducer(state, { type: 'ANIMATE_TICK', now: 6_700 });
      expect(state.phase).toBe('question');
      if (state.phase !== 'question') return;
      expect(state.prompt.idx).toBe(2);
      // The grade stays on screen while the next question is asked.
      expect(state.flash?.result).toBe('wrong_arrow');
    });

    it.each(['missed', 'false_alarm', 'timeout'] as const)('goes on after "%s" too', (result) => {
      const arrow = result === 'false_alarm' ? 'c4f7' : null;
      let state = windowReducer(onQuestion(), { type: 'SUBMIT', arrow });
      state = windowReducer(state, {
        type: 'GRADED',
        response: graded({ result, points_awarded: 0, window_points: 0, next_prompt: NEXT }),
        now: 5_000,
      });
      // The feedback is held whatever the answer was (D-19).
      expect(state.phase).toBe('holding');
      if (state.phase !== 'holding') return;
      expect(state.flash).toMatchObject({ result, points: 0 });
      expect(state.prompt.idx).toBe(2);
    });

    it('waits at a Ready gate between two questions and plays on from the board it shows', () => {
      // The first question ran out while the trainer was away: the reload settles it, and the
      // next one waits for Ready so that no clock starts on the return.
      const answered = [{ question_idx: 1, result: 'timeout' as const, points_awarded: 0, arrow_uci: null }];
      let state: WindowState = windowReducer(
        { phase: 'loading' },
        { type: 'LOADED', response: startResponse({ shown_ucis: ['d1h5'], answered }), now: 0 },
      );
      expect(state.phase).toBe('ready');
      if (state.phase !== 'ready') return;
      expect(windowFen(state.win)).toBe(QUESTION_FEN);
      expect(state.win.answered).toBe(1);
      state = windowReducer(state, { type: 'READY' });
      state = windowReducer(state, {
        type: 'LOADED',
        response: startResponse({ awaiting_ready: false, shown_ucis: [], answered, prompt: NEXT }),
        now: 1_000,
      });
      // Only the two moves after the last question play, not the sequence from its start.
      expect(state.phase).toBe('animating');
      if (state.phase !== 'animating') return;
      expect(state.win.shown).toEqual(['d1h5']);
      state = windowReducer(state, { type: 'ANIMATE_TICK', now: 1_400 });
      expect(state.phase).toBe('animating');
      state = windowReducer(state, { type: 'ANIMATE_TICK', now: 1_800 });
      expect(state.phase).toBe('question');
      if (state.phase !== 'question') return;
      expect(state.win.shown).toEqual(NEXT.path_ucis);
      expect(state.clock.durationMs).toBe(12_000);
    });

    it('counts the right answers in the headline of a window with several wrong ones', () => {
      // One wrong answer keeps its own headline, as before.
      expect(outcomeHeadline('missed', ['missed', 'caught', 'correct_none'])).toBe('A threat was missed');
      expect(outcomeHeadline('false_alarm', ['false_alarm', 'caught', 'missed', 'correct_none'])).toBe(
        '2 of 4 moves answered correctly',
      );
      // A smaller threat is not a wrong answer.
      expect(outcomeHeadline('timeout', ['timeout', 'smaller_threat', 'wrong_arrow'])).toBe(
        '1 of 3 moves answered correctly',
      );
    });
  });

  it('shows a reloaded later question at once, with the clock the server has left', () => {
    const state = windowReducer({ phase: 'loading' }, {
      type: 'LOADED',
      response: startResponse({
        awaiting_ready: false,
        answered: [{ question_idx: 1, result: 'caught', points_awarded: 3, arrow_uci: 'h5f7' }],
        prompt: { question_idx: 2, path_ucis: ['d1h5', 'g8f6', 'h5f7'], timer_remaining_ms: 4_000 },
      }),
      now: 0,
    });
    expect(state.phase).toBe('question');
    if (state.phase !== 'question') return;
    expect(state.win.shown).toHaveLength(3);
    expect(state.clock.durationMs).toBe(4_000);
  });

  it('opens an ended window straight on its end', () => {
    const state = windowReducer({ phase: 'loading' }, {
      type: 'LOADED',
      response: startResponse({ awaiting_ready: false, outcome: 'cleared' }),
      now: 0,
    });
    expect(state.phase).toBe('ended');
  });

  it('ignores an answer outside a question', () => {
    const ready = windowReducer({ phase: 'loading' }, { type: 'LOADED', response: startResponse(), now: 0 });
    expect(windowReducer(ready, { type: 'SUBMIT', arrow: 'h5f7' })).toBe(ready);
  });
});

describe('the better move after the last question (282 D-33)', () => {
  const TASK: ThreatBetterMoveTask = {
    fen: QUESTION_FEN,
    key_uci: 'g7g6',
    server_graded_moves: [],
    threat_ucis: ['h5f7'],
    smaller_ucis: [],
  };
  const GRADE = { tier: 'good', points_awarded: 1, window_points: 1, session_points: 4 } as const;

  function closing(over: Partial<ThreatAnswerResponse>): WindowState {
    const question: WindowState = windowReducer({ phase: 'loading' }, {
      type: 'LOADED',
      response: startResponse({
        awaiting_ready: false,
        answered: [{ question_idx: 1, result: 'caught', points_awarded: 3, arrow_uci: null }],
        prompt: { ...PROMPT, question_idx: 2 },
      }),
      now: 0,
    });
    const grading = windowReducer(question, { type: 'SUBMIT', arrow: 'h5f7' });
    return windowReducer(grading, {
      type: 'GRADED',
      response: graded({ question_idx: 2, window_ended: true, next_prompt: null, ...over }),
      now: 1_000,
    });
  }

  it('comes after the last grade was on screen, then one move, its grade and the end', () => {
    let state = closing({ result: 'missed', points_awarded: 0, outcome: 'missed', better_move: TASK });
    expect(state.phase).toBe('closing');
    state = windowReducer(state, { type: 'CLOSING_DONE' });
    expect(state).toMatchObject({ phase: 'better_move', step: { task: TASK, result: 'missed', points: 0 } });
    state = windowReducer(state, { type: 'BETTER_MOVE_SUBMITTED', playedUci: 'g7g6' });
    expect(state).toMatchObject({ phase: 'better_move_grading', playedUci: 'g7g6' });
    // A second move while the first is graded changes nothing.
    expect(windowReducer(state, { type: 'BETTER_MOVE_SUBMITTED', playedUci: 'g8f6' })).toBe(state);
    state = windowReducer(state, { type: 'BETTER_MOVE_GRADED', response: GRADE });
    expect(state).toMatchObject({ phase: 'better_move_feedback', response: GRADE });
    expect(windowReducer(state, { type: 'BETTER_MOVE_DONE' }).phase).toBe('ended');
  });

  it('is skipped when the server hands out no task', () => {
    const state = closing({ result: 'missed', outcome: 'missed', better_move: null });
    expect(windowReducer(state, { type: 'CLOSING_DONE' }).phase).toBe('ended');
  });

  it('opens on a reload during the step, with the last answer it follows', () => {
    const state = windowReducer({ phase: 'loading' }, {
      type: 'LOADED',
      response: startResponse({
        awaiting_ready: false,
        outcome: 'cleared',
        shown_ucis: ['d1h5'],
        answered: [
          { question_idx: 1, result: 'correct_none', points_awarded: 1, arrow_uci: null },
          { question_idx: 2, result: 'caught', points_awarded: 3, arrow_uci: 'h5f7' },
        ],
        better_move: TASK,
      }),
      now: 0,
    });
    expect(state).toMatchObject({ phase: 'better_move', step: { task: TASK, result: 'caught', points: 3 } });
    if (state.phase !== 'better_move') return;
    expect(windowFen(state.win)).toBe(QUESTION_FEN);
  });

  it('names the last answer, and points at the red arrows only where a threat was missed', () => {
    expect(betterMovePrompt('caught', true)).toBe('Threat spotted!');
    expect(betterMovePrompt('missed', true)).toBe('You missed the threat in red.');
    expect(betterMovePrompt('wrong_arrow', true)).toBe('Not the threat. The threat is in red.');
    expect(betterMovePrompt('smaller_threat', true)).toBe('A threat, but a bigger one is in red.');
    expect(betterMovePrompt('timeout', true)).toBe("Time's up. The threat is in red.");
    expect(betterMovePrompt('timeout', false)).toBe("Time's up.");
  });
});

describe('a smaller threat (D-70)', () => {
  it('is partial: not full marks, not wrong', () => {
    expect(isCorrect('smaller_threat')).toBe(false);
    expect(resultTone('smaller_threat')).toBe('partial');
    expect(resultTone('caught')).toBe('correct');
    expect(resultTone('wrong_arrow')).toBe('wrong');
    expect(resultCopy('smaller_threat')).toBe('A threat, but not the biggest');
  });

  it('keeps the window going with its point on screen', () => {
    let state: WindowState = windowReducer(
      { phase: 'loading' },
      { type: 'LOADED', response: startResponse({ awaiting_ready: false, prompt: PROMPT }), now: 0 },
    );
    state = windowReducer(state, { type: 'ANIMATE_TICK', now: 400 });
    expect(state.phase).toBe('question');
    state = windowReducer(state, { type: 'SUBMIT', arrow: 'c4f7' });
    const response = graded({ result: 'smaller_threat', points_awarded: 1, window_points: 1, session_points: 1 });
    state = windowReducer(state, { type: 'GRADED', response, now: 5_000 });
    expect(state.phase).toBe('holding');
    if (state.phase !== 'holding') return;
    expect(state.flash).toMatchObject({ result: 'smaller_threat', points: 1, arrow: 'c4f7' });
  });

  it('changes the headline of a cleared window', () => {
    expect(outcomeHeadline('cleared', ['caught', 'correct_none'])).toBe('Every move answered correctly');
    expect(outcomeHeadline('cleared', ['smaller_threat', 'caught'])).toBe(
      'Every move answered, but a bigger threat was missed',
    );
    // A window that ended on a wrong answer keeps that answer's headline.
    expect(outcomeHeadline('missed', ['smaller_threat', 'missed'])).toBe('A threat was missed');
  });
});
