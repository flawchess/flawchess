/**
 * Threat Check solution logic (Phase 273): which threat a question shows and the colours of its
 * lines. The rendered variants are in `ThreatCheckSolution.test.tsx`.
 */
import { describe, expect, it } from 'vitest';
import { THREAT_CHECK_ARROW_DRAWN_WRONG, THREAT_CHECK_ARROW_PARTIAL } from '@/lib/theme';
import { questionExplanation, refutationFor, solutionLines } from '@/lib/threatCheckSolution';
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
  it('has the partial tone for a smaller threat and the wrong tone for a miss (D-70)', () => {
    const smaller = question({
      key_ucis: [MATE_UCI],
      lines: [line(MATE_UCI, { mate_ply: 1 }), line(BISHOP_UCI, { smaller: true, pays: 1, forced: false })],
      answer: 'arrow',
      arrow_uci: BISHOP_UCI,
      result: 'smaller_threat',
      points_awarded: 1,
    });
    const wrong = question({ key_ucis: [MATE_UCI], answer: 'arrow', arrow_uci: BISHOP_UCI, result: 'wrong_arrow' });
    const drawnColor = (q: ThreatSolutionQuestion): string | undefined =>
      solutionLines(solution([q], null), q, true)[0]?.chip.arrowColor;
    expect(drawnColor(smaller)).toBe(THREAT_CHECK_ARROW_PARTIAL);
    expect(drawnColor(wrong)).toBe(THREAT_CHECK_ARROW_DRAWN_WRONG);
  });
});
