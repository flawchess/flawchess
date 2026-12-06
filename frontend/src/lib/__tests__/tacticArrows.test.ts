/**
 * tacticArrows.ts — the arrow of an opened Best / Punish line (Phase 276 AC-6).
 *
 * The arrow always takes the line's orientation color: green for Best (missed), the
 * Stockfish blue for Punish (allowed), with or without a motif. The depth number alone
 * marks a tactic.
 */
import { describe, expect, it } from 'vitest';
import type { BoardArrow } from '@/components/board/ChessBoard';
import {
  ALLOWED_REPLY_LAYER_KEY,
  buildFlawPlyFacts,
  buildPvArrow,
  buildTacticResolvedMarker,
  withAllowedReplyLabel,
  type FlawPlyFacts,
} from '@/lib/tacticArrows';
import type { EvalPoint, FlawMarker } from '@/types/library';
import {
  BEST_MOVE_ARROW,
  PAYOFF_MOVE_ARROW,
  TAC_ALLOWED_ARROW,
  TAC_ALLOWED_LABEL,
  TAC_MISSED_ARROW,
  TAC_MISSED_LABEL,
  TAC_MISSED_PAYOFF_ARROW,
} from '@/lib/theme';

const MOVE = { from: 'g1', to: 'f3' };

describe('buildPvArrow', () => {
  it('no move, no arrow', () => {
    expect(buildPvArrow(null, 2, false, 'missed')).toEqual([]);
  });

  it('Best line countdown: green with the depth label in the missed label color', () => {
    expect(buildPvArrow(MOVE, 2, false, 'missed')).toEqual([
      expect.objectContaining({
        startSquare: 'g1',
        endSquare: 'f3',
        color: TAC_MISSED_ARROW,
        label: '2',
        labelColor: TAC_MISSED_LABEL,
      }),
    ]);
  });

  it('Punish line countdown: the Stockfish blue with the depth label in the allowed label color', () => {
    const [arrow] = buildPvArrow(MOVE, 1, false, 'allowed');
    expect(arrow).toMatchObject({ color: TAC_ALLOWED_ARROW, label: '1', labelColor: TAC_ALLOWED_LABEL });
    expect(arrow?.color).toBe(BEST_MOVE_ARROW);
  });

  it('a line without a motif (null depth) keeps its color and gets no label', () => {
    const [best] = buildPvArrow(MOVE, null, false, 'missed');
    const [punish] = buildPvArrow(MOVE, null, false, 'allowed');
    expect(best?.color).toBe(TAC_MISSED_ARROW);
    expect(punish?.color).toBe(TAC_ALLOWED_ARROW);
    for (const arrow of [best, punish]) {
      expect(arrow?.label).toBeUndefined();
      expect(arrow?.labelColor).toBeUndefined();
    }
  });

  it('payoff: the lighter variant of the line color, no label', () => {
    const [best] = buildPvArrow(MOVE, 0, true, 'missed');
    const [punish] = buildPvArrow(MOVE, 0, true, 'allowed');
    expect(best?.color).toBe(TAC_MISSED_PAYOFF_ARROW);
    expect(punish?.color).toBe(PAYOFF_MOVE_ARROW);
    for (const arrow of [best, punish]) {
      expect(arrow?.label).toBeUndefined();
      expect(arrow?.labelColor).toBeUndefined();
    }
  });
});

describe('buildTacticResolvedMarker', () => {
  it('a check in the orientation label color', () => {
    expect(buildTacticResolvedMarker('f3', 'missed')).toEqual({
      square: 'f3',
      labelIcon: 'check',
      labelColor: TAC_MISSED_LABEL,
    });
    expect(buildTacticResolvedMarker('f3', 'allowed').labelColor).toBe(TAC_ALLOWED_LABEL);
  });
});

// The depth numbers on the flawed move itself, before a line is opened (owner, 2026-12-06).
describe('buildFlawPlyFacts', () => {
  const point = (ply: number, best_move: string | null): EvalPoint => ({
    ply,
    es: 0.5,
    eval_cp: 20,
    eval_mate: null,
    clock_seconds: null,
    move_seconds: null,
    best_move,
    best_move_tier: null,
    maia_prob: null,
  });
  const marker = (ply: number, overrides: Partial<FlawMarker> = {}): FlawMarker => ({
    ply,
    severity: 'blunder',
    tags: [],
    is_user: true,
    move_san: null,
    allowed_tactic_motif: null,
    allowed_tactic_confidence: null,
    allowed_tactic_depth: null,
    missed_tactic_motif: null,
    missed_tactic_confidence: null,
    missed_tactic_depth: null,
    ...overrides,
  });
  // A distinct move per ply, so reading the wrong row cannot pass.
  const SERIES = [point(4, 'a2a3'), point(5, 'b7b6'), point(6, 'c2c3'), point(7, null)];

  it('should-have-played is best_move[ply], the reply is best_move[ply + 1]', () => {
    const facts = buildFlawPlyFacts(SERIES, [marker(5)]);
    expect(facts.get(5)).toEqual({
      shouldHavePlayed: 'b7b6',
      reply: 'c2c3',
      missedDepthLabel: null,
      allowedDepthLabel: null,
    });
    expect([...facts.keys()]).toEqual([5]);
  });

  it('a missing or null row gives null moves', () => {
    const facts = buildFlawPlyFacts(SERIES, [marker(6), marker(9)]);
    expect(facts.get(6)).toMatchObject({ shouldHavePlayed: 'c2c3', reply: null });
    expect(facts.get(9)).toMatchObject({ shouldHavePlayed: null, reply: null });
    expect(buildFlawPlyFacts(null, null).size).toBe(0);
  });

  it('depth labels read raw depth + 1 for both orientations (no anchor offset), for either player', () => {
    const facts = buildFlawPlyFacts(SERIES, [
      marker(5, {
        is_user: false,
        missed_tactic_motif: 'fork',
        missed_tactic_depth: 0,
        allowed_tactic_motif: 'pin',
        allowed_tactic_depth: 2,
      }),
    ]);
    expect(facts.get(5)).toMatchObject({ missedDepthLabel: '1', allowedDepthLabel: '3' });
  });

  it('no label for a depth without a visible motif', () => {
    const facts = buildFlawPlyFacts(SERIES, [marker(5, { missed_tactic_motif: null, missed_tactic_depth: 1 })]);
    expect(facts.get(5)?.missedDepthLabel).toBeNull();
  });
});

describe('withAllowedReplyLabel', () => {
  const facts = (overrides: Partial<FlawPlyFacts> = {}): FlawPlyFacts => ({
    shouldHavePlayed: 'g1f3',
    reply: 'g7g6',
    missedDepthLabel: null,
    allowedDepthLabel: '3',
    ...overrides,
  });
  const arrow = (from: string, to: string, layerKey: string): BoardArrow => ({
    startSquare: from,
    endSquare: to,
    color: BEST_MOVE_ARROW,
    width: 0.5,
    layerKey,
  });

  it('returns the same array without an allowed tactic, a reply, or a flaw', () => {
    const arrows = [arrow('g7', 'g6', 'sf-0')];
    expect(withAllowedReplyLabel(arrows, undefined, 'sf-')).toBe(arrows);
    expect(withAllowedReplyLabel(arrows, facts({ allowedDepthLabel: null }), 'sf-')).toBe(arrows);
    expect(withAllowedReplyLabel(arrows, facts({ reply: null }), 'sf-')).toBe(arrows);
  });

  it('labels the Stockfish arrow on the reply and adds nothing', () => {
    const arrows = [arrow('d7', 'd5', 'sf-1'), arrow('g7', 'g6', 'sf-0')];
    expect(withAllowedReplyLabel(arrows, facts(), 'sf-')).toEqual([
      arrows[0],
      { ...arrows[1], label: '3', labelColor: TAC_ALLOWED_LABEL },
    ]);
  });

  it('a secondary Stockfish arrow on the reply takes the label too', () => {
    const arrows = [arrow('g7', 'g6', 'sf-1'), arrow('d7', 'd5', 'sf-0')];
    const out = withAllowedReplyLabel(arrows, facts(), 'sf-');
    expect(out).toHaveLength(2);
    expect(out[0]).toMatchObject({ layerKey: 'sf-1', label: '3' });
    expect(out[1]?.label).toBeUndefined();
  });

  it('a FlawChess arrow on the reply does not count: the reply gets its own blue arrow', () => {
    const arrows = [arrow('g7', 'g6', 'fc-0')];
    expect(withAllowedReplyLabel(arrows, facts(), 'sf-')).toEqual([
      arrows[0],
      {
        startSquare: 'g7',
        endSquare: 'g6',
        color: TAC_ALLOWED_ARROW,
        width: 0.5,
        layerKey: ALLOWED_REPLY_LAYER_KEY,
        label: '3',
        labelColor: TAC_ALLOWED_LABEL,
      },
    ]);
  });

  it('no arrows at all (Stockfish off): the labelled reply arrow alone', () => {
    expect(withAllowedReplyLabel([], facts(), 'sf-')).toEqual([
      expect.objectContaining({ layerKey: ALLOWED_REPLY_LAYER_KEY, startSquare: 'g7', endSquare: 'g6', label: '3' }),
    ]);
  });
});
