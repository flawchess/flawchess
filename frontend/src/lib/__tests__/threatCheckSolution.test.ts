/**
 * Threat Check solution logic (Phase 273): which threat a question shows and the colours of its
 * lines. The rendered variants are in `ThreatCheckSolution.test.tsx`.
 */
import { describe, expect, it } from 'vitest';
import { THREAT_CHECK_ARROW_DRAWN_WRONG, THREAT_CHECK_ARROW_KEY } from '@/lib/theme';
import {
  betterMoveArrows,
  betterMoveCopy,
  litUcis,
  questionExplanation,
  refutationFor,
  replyFocus,
  replyLineModel,
  smallerThreatUcis,
  solutionLines,
} from '@/lib/threatCheckSolution';
import { SMALLER_THREAT_ARROW_WIDTH, TRAIN_PLAYED_MOVE_ARROW_WIDTH } from '@/lib/trainArrows';
import type {
  ThreatBetterMoveSolution,
  ThreatGradedLine,
  ThreatSolutionQuestion,
  ThreatWindowSolution,
} from '@/types/threatCheck';

/** 1. e4 e5 2. Bc4 Nc6 3. Qh5: black to move, white threatens Qxf7#. */
const QUESTION_FEN = 'r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3';
const MATE_UCI = 'h5f7';
const BISHOP_UCI = 'c4f7';

function line(move: string, over: Partial<ThreatGradedLine> = {}): ThreatGradedLine {
  return {
    move,
    pv: [move],
    es_after: null,
    gain: null,
    material: null,
    mate_ply: null,
    win_depth: null,
    kind: 'threat',
    forced: true,
    parry: false,
    delay: false,
    pays: 0,
    smaller: false,
    refuted: false,
    close: false,
    ...over,
  };
}

function question(over: Partial<ThreatSolutionQuestion> = {}): ThreatSolutionQuestion {
  return {
    question_idx: 1,
    ply: 5,
    fen: QUESTION_FEN,
    last_move_uci: 'd1h5',
    verdict: 'threat',
    key_ucis: [BISHOP_UCI, MATE_UCI],
    lines: [line(MATE_UCI, { mate_ply: 1 }), line(BISHOP_UCI, { material: 1 })],
    answer: 'no_threat',
    arrow_uci: null,
    result: 'missed',
    points_awarded: 0,
    points_possible: 3,
    arrow_line: null,
    best_uci: null,
    report: null,
    ...over,
  };
}

function solution(questions: ThreatSolutionQuestion[], refutationUci: string | null): ThreatWindowSolution {
  return {
    is_own: false,
    game_id: 1,
    kind: 'anchored',
    outcome: 'missed',
    orientation: 'black',
    window_points: 0,
    points_possible: 6,
    questions,
    played_uci: 'g8f6',
    played_cost: null,
    refutation_uci: refutationUci,
    game_flaw: null,
    better_move: null,
    game_info: null,
  };
}

describe('a timeout without a threat to show', () => {
  it('says so, unless the position was borderline', () => {
    const timeout = { result: 'timeout' as const, key_ucis: [], lines: [] };
    expect(questionExplanation(question({ ...timeout, verdict: 'none' }), null)).toBe(
      'Time ran out. There was no threat.',
    );
    expect(questionExplanation(question({ ...timeout, verdict: 'unclear' }), null)).toBe(
      'Time ran out. The position was borderline, without a clear threat.',
    );
  });
});

describe('a drawn move the engine refutes (282 D-45)', () => {
  // Black passes, Bxf7+ is answered by Ke7 in this made-up line.
  const refuted = line(BISHOP_UCI, { pv: [BISHOP_UCI, 'e8e7'], kind: 'quiet', forced: false, refuted: true, gain: -0.2 });
  const drawn = { answer: 'arrow' as const, arrow_uci: BISHOP_UCI };

  it('names the strong answer on a question without a threat', () => {
    const q = question({ ...drawn, verdict: 'none', key_ucis: [], lines: [refuted], result: 'false_alarm' });
    expect(questionExplanation(q, null)).toBe('Bxf7+ is no threat: Ke7 is a strong answer.');
  });

  it('names the strong answer for a parry that loses to one (exf3 Rxe7)', () => {
    const q = question({
      ...drawn,
      verdict: 'none',
      key_ucis: [],
      lines: [],
      result: 'false_alarm',
      arrow_line: { ...refuted, parry: true },
    });
    expect(questionExplanation(q, null)).toBe('Bxf7+ is no threat: Ke7 is a strong answer.');
  });

  it('names the strong answer and the threat next to one', () => {
    const lines = [line(MATE_UCI, { mate_ply: 1 }), refuted];
    const q = question({ ...drawn, key_ucis: [MATE_UCI], lines, result: 'wrong_arrow' });
    expect(questionExplanation(q, null)).toBe(
      'Bxf7+ is no threat: Ke7 is a strong answer. The threat was Qxf7#.',
    );
  });
});

describe('a drawn parry (D-65, Disagree reports 15 and 23)', () => {
  // Black to move; after the pass White's Bxf3 is met by Nxf3 or gxf3, and Be2 steps aside.
  const TRADE_FEN = '4k3/8/8/8/6b1/5N2/6P1/4K3 w - - 0 1';
  const parried = (pv: string[]) =>
    question({
      fen: TRADE_FEN,
      verdict: 'none',
      key_ucis: [],
      lines: [line(pv[0] ?? '', { pv, kind: 'quiet', forced: false, parry: true, gain: 0.02 })],
      answer: 'arrow',
      arrow_uci: pv[0] ?? null,
      result: 'false_alarm',
    });

  it('names the recapture for a capture the player takes back', () => {
    expect(questionExplanation(parried(['g4f3', 'g2f3']), null)).toBe('Bxf3 is no threat: you take back with gxf3.');
  });

  it('says it can be taken back when the engine line plays something else first', () => {
    expect(questionExplanation(parried(['g4f3', 'e1f2', 'f3g2']), null)).toBe('Bxf3 is no threat: you can take back.');
  });

  it('keeps the parry sentence for a quiet move', () => {
    expect(questionExplanation(parried(['g4e6', 'f3e5']), null)).toBe(
      'Be6 only saves a piece you could have taken. That is no threat.',
    );
  });
});

describe('a win about as strong as the key (rule round 10)', () => {
  const drawn = (over: Partial<ThreatGradedLine>) =>
    question({
      key_ucis: [MATE_UCI],
      lines: [line(MATE_UCI, { mate_ply: 1 }), line(BISHOP_UCI, { kind: 'near', material: 1, ...over })],
      answer: 'arrow',
      arrow_uci: BISHOP_UCI,
      result: 'smaller_threat',
      points_awarded: 1,
    });

  it('does not call the key bigger', () => {
    expect(questionExplanation(drawn({ close: true }), null)).toBe(
      'Bxf7+ wins material too, but the main threat was Qxf7#.',
    );
  });

  it('is not listed or drawn as a smaller threat when it was not the answer', () => {
    const missed = { ...drawn({ close: true }), answer: 'no_threat' as const, arrow_uci: null, result: 'missed' as const };
    expect(questionExplanation(missed, null)).toBe('The opponent threatened Qxf7#.');
    expect(smallerThreatUcis(missed)).toEqual([]);
  });
});

describe('the game reply as the shown threat (D-33, D-57)', () => {
  const first = question({ result: 'caught', answer: 'arrow', arrow_uci: null });
  const anchor = question({ question_idx: 2 });
  const window = solution([first, anchor], BISHOP_UCI);

  it('applies to the anchor question only', () => {
    expect(refutationFor(window, anchor)).toBe(BISHOP_UCI);
    expect(refutationFor(window, first)).toBeNull();
  });

  it('keeps the heaviest threat on an earlier question whose key holds the reply too', () => {
    // The bishop capture is what the game played two moves later; here the mate is the threat.
    const shown = solutionLines(window, first, false).map((l) => l.chip.san);
    expect(shown).toEqual(['Qxf7#']);
    expect(questionExplanation(first, refutationFor(window, first))).toContain('Qxf7#');
  });
});

describe('the drawn arrow on the solution', () => {
  it('is red and thin on a smaller threat, neutral on a miss (D-70, 282 D-29)', () => {
    const smaller = question({
      key_ucis: [MATE_UCI],
      lines: [line(MATE_UCI, { mate_ply: 1 }), line(BISHOP_UCI, { smaller: true, pays: 1, forced: false })],
      answer: 'arrow',
      arrow_uci: BISHOP_UCI,
      result: 'smaller_threat',
      points_awarded: 1,
    });
    const wrong = question({ key_ucis: [MATE_UCI], answer: 'arrow', arrow_uci: BISHOP_UCI, result: 'wrong_arrow' });
    const drawn = (q: ThreatSolutionQuestion) => solutionLines(solution([q], null), q, true)[0];
    expect(drawn(smaller)?.chip.arrowColor).toBe(THREAT_CHECK_ARROW_KEY);
    expect(drawn(smaller)?.arrowWidth).toBe(SMALLER_THREAT_ARROW_WIDTH);
    expect(drawn(wrong)?.chip.arrowColor).toBe(THREAT_CHECK_ARROW_DRAWN_WRONG);
    expect(drawn(wrong)?.arrowWidth).toBe(TRAIN_PLAYED_MOVE_ARROW_WIDTH);
  });

  it('is red on a catch, not the drill green (D-29)', () => {
    const caught = question({ answer: 'arrow', arrow_uci: MATE_UCI, result: 'caught', points_awarded: 3 });
    const [line] = solutionLines(solution([caught], null), caught, false);
    expect(line?.chip.roles).toEqual(['your', 'threat']);
    expect(line?.chip.arrowColor).toBe(THREAT_CHECK_ARROW_KEY);
  });
});

describe('the smaller threats (D-29)', () => {
  const PAWN_UCI = 'h5e5';
  const ROOK_UCI = 'c4d5';
  const withSmaller = (over: Partial<ThreatSolutionQuestion> = {}): ThreatSolutionQuestion =>
    question({
      key_ucis: [MATE_UCI],
      lines: [
        line(MATE_UCI, { mate_ply: 1 }),
        line(PAWN_UCI, { smaller: true, pays: 1, forced: false }),
        line(ROOK_UCI, { smaller: true, pays: 3, forced: false }),
        line('h5g4', { kind: 'quiet', forced: false }),
      ],
      ...over,
    });

  it('names them after the threat, the heaviest first, and draws the same list', () => {
    const q = withSmaller();
    expect(questionExplanation(q, null)).toBe('The opponent threatened Qxf7#. Smaller threats: Bd5, Qxe5+.');
    expect(smallerThreatUcis(q)).toEqual([ROOK_UCI, PAWN_UCI]);
  });

  it('leaves out the drawn one, which has its own sentence', () => {
    const q = withSmaller({ answer: 'arrow', arrow_uci: PAWN_UCI, result: 'smaller_threat', points_awarded: 1 });
    expect(smallerThreatUcis(q)).toEqual([ROOK_UCI]);
    expect(questionExplanation(q, null)).toBe(
      'Qxe5+ is a threat, but there was a bigger one: Qxf7#. Smaller threat: Bd5.',
    );
  });

  it('has none on a question without a threat', () => {
    expect(smallerThreatUcis(withSmaller({ verdict: 'none', key_ucis: [] }))).toEqual([]);
  });

  it('lights with the threat chip only', () => {
    const q = withSmaller({ answer: 'arrow', arrow_uci: 'h5g4', result: 'wrong_arrow' });
    const lines = solutionLines(solution([q], null), q, false);
    const smaller = smallerThreatUcis(q);
    expect(litUcis(lines, 'threat', smaller)).toEqual([MATE_UCI, ...smaller]);
    expect(litUcis(lines, 'your', smaller)).toEqual(['h5g4']);
    expect(litUcis(lines, null, smaller)).toBeNull();
  });
});

const BEST_UCI = 'g7g6';
const GAME_UCI = 'g8f6';

function withReply(over: Partial<ThreatBetterMoveSolution> = {}): ThreatWindowSolution {
  return {
    ...solution([question({ question_idx: 1 }), question({ question_idx: 2 })], MATE_UCI),
    better_move: { best_uci: BEST_UCI, played_uci: 'd8e7', tier: 'good', points_awarded: 1, points_possible: 1, ...over },
  };
}

describe('the better-move board (282 D-33)', () => {
  it('draws every threat red and the smaller ones thin, one arrow per square pair', () => {
    const arrows = betterMoveArrows({
      fen: QUESTION_FEN,
      key_uci: BEST_UCI,
      server_graded_moves: [],
      threat_ucis: [MATE_UCI, BISHOP_UCI, 'e7e8q', 'e7e8r'],
      smaller_ucis: ['h5e5'],
    });
    expect(arrows.map((a) => `${a.startSquare}${a.endSquare}`)).toEqual(['h5f7', 'c4f7', 'e7e8', 'h5e5']);
    expect(new Set(arrows.map((a) => a.color))).toEqual(new Set([THREAT_CHECK_ARROW_KEY]));
    expect(arrows.map((a) => a.width)).toEqual([
      TRAIN_PLAYED_MOVE_ARROW_WIDTH,
      TRAIN_PLAYED_MOVE_ARROW_WIDTH,
      TRAIN_PLAYED_MOVE_ARROW_WIDTH,
      SMALLER_THREAT_ARROW_WIDTH,
    ]);
  });
});

describe("a question's lines beside the Reply step (282 D-34)", () => {
  const keys = (value: ThreatWindowSolution, idx: number): string[] => {
    const q = value.questions[idx];
    if (q === undefined) return [];
    return solutionLines(value, q, idx === value.questions.length - 1).map((entry) => entry.chip.key);
  };

  it('keeps the game line off the last question when Reply has it, and on it without Reply', () => {
    expect(keys(withReply(), 1)).toEqual(['threat']);
    expect(keys({ ...withReply(), better_move: null }, 1)).toEqual(['threat', 'game']);
  });

  it("adds the player's best move, from the question itself, and never shows more than three lines", () => {
    const q = question({ best_uci: BEST_UCI, answer: 'arrow', arrow_uci: 'h5g4', result: 'wrong_arrow' });
    const lines = solutionLines(solution([q], null), q, true);
    expect(lines.map((entry) => [entry.chip.key, entry.side])).toEqual([
      ['your', 'pass'],
      ['threat', 'pass'],
      ['best', 'game'],
    ]);
    expect(lines[2]?.chip).toMatchObject({ label: 'Best', san: 'g6', quality: 'best' });
  });

  it('drops a best move that cannot be played there', () => {
    const q = question({ best_uci: 'a1a8' });
    expect(solutionLines(solution([q], null), q, false).map((entry) => entry.chip.key)).toEqual(['threat']);
  });
});

describe('the Reply step (282 D-34)', () => {
  const q = question({ question_idx: 2 });

  it("holds the trainer's move with its grade, the best move and the game's blunder", () => {
    const model = replyLineModel(withReply({ tier: 'inaccuracy' }), q);
    expect(model).toMatchObject({
      fen: QUESTION_FEN,
      your: { uci: 'd8e7', quality: 'inaccuracy' },
      bestUci: BEST_UCI,
      game: { uci: GAME_UCI, quality: 'blunder' },
    });
    expect(model !== null && replyFocus(model)).toBe('your');
  });

  it('shows a replayed blunder as the blunder it is', () => {
    expect(replyLineModel(withReply({ played_uci: GAME_UCI, tier: 'wrong' }), q)?.your?.quality).toBe('blunder');
  });

  it("opens on the game's move when none was played", () => {
    const model = replyLineModel(withReply({ played_uci: null, tier: null }), q);
    expect(model?.your).toBeNull();
    expect(model !== null && replyFocus(model)).toBe('game');
  });

  it('does not exist for a sequence that ended before its last question', () => {
    const early = solution([question()], null);
    expect(replyLineModel(early, question())).toBeNull();
    expect(betterMoveCopy(early, question())).toBeNull();
  });

  it.each([
    [{ played_uci: BEST_UCI, tier: 'good' as const }, 'You found the best move, g6', '.'],
    [{}, 'You played a good move, Qe7', '. Best was g6.'],
    [{ tier: 'inaccuracy' as const }, 'You played an inaccuracy, Qe7', '. Best was g6.'],
    [{ tier: 'wrong' as const, points_awarded: 0 }, 'You played a mistake, Qe7', '. Best was g6.'],
    [{ played_uci: GAME_UCI, tier: 'wrong' as const }, "You played the game's blunder, Nf6", '. Best was g6.'],
    [{ played_uci: null, tier: null, points_awarded: 0 }, 'You played no move here', '. Best was g6.'],
  ])('says what was played: %o', (over, before, after) => {
    expect(betterMoveCopy(withReply(over), q)).toMatchObject({ before, after });
  });
});
