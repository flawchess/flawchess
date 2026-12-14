/**
 * Threat Check solution logic (Phase 273): which threat a question shows and the colours of its
 * lines. The rendered variants are in `ThreatCheckSolution.test.tsx`.
 */
import { describe, expect, it } from 'vitest';
import { THREAT_CHECK_ARROW_DRAWN_WRONG, THREAT_CHECK_ARROW_KEY } from '@/lib/theme';
import {
  litUcis,
  questionExplanation,
  refutationFor,
  smallerThreatUcis,
  solutionLines,
} from '@/lib/threatCheckSolution';
import { SMALLER_THREAT_ARROW_WIDTH, TRAIN_PLAYED_MOVE_ARROW_WIDTH } from '@/lib/trainArrows';
import type { ThreatGradedLine, ThreatSolutionQuestion, ThreatWindowSolution } from '@/types/threatCheck';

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
  };
}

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
    expect(line?.chip.roles).toEqual(['your', 'best']);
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
    expect(litUcis(lines, 'best', smaller)).toEqual([MATE_UCI, ...smaller]);
    expect(litUcis(lines, 'your', smaller)).toEqual(['h5g4']);
    expect(litUcis(lines, null, smaller)).toBeNull();
  });
});
