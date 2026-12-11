/**
 * Threat Check drill logic (Phase 273): the null-move arrow legality (D-11) and the window
 * reducer's flow (D-09).
 */
import { describe, expect, it } from 'vitest';
import {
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
import type { ThreatAnswerResponse, ThreatWindowStartResponse } from '@/types/threatCheck';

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
    question_seconds: 10,
    window_points: 0,
    session_points: 0,
    outcome: null,
    ...over,
  };
}

const PROMPT = { question_idx: 1, path_ucis: ['d1h5'], timer_remaining_ms: 10_400 };

function graded(over: Partial<ThreatAnswerResponse> = {}): ThreatAnswerResponse {
  return {
    question_idx: 1,
    result: 'caught',
    points_awarded: 3,
    window_points: 3,
    session_points: 3,
    window_ended: false,
    outcome: null,
    next_prompt: { question_idx: 2, path_ucis: ['d1h5', 'g8f6', 'h5f7'], timer_remaining_ms: 10_800 },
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
    // The clock is the server's deadline from the question's start, capped at 10 s.
    expect(state.clock.durationMs).toBe(10_000);

    state = windowReducer(state, { type: 'SUBMIT', arrow: 'h5f7' });
    expect(state.phase).toBe('grading');
    state = windowReducer(state, { type: 'GRADED', response: graded(), now: 5_000 });
    // The next moves animate at once, with the grade on screen.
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
    expect(state.phase).toBe('animating');
    if (state.phase !== 'animating') return;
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
