import { describe, expect, it } from 'vitest';
import {
  eligibleExplainMarker,
  resolveExplainBarState,
  usableExplainLines,
  type ExplainBarInputs,
} from '@/lib/explainBar';
import { FACEPALM_HIGH_CUTOFF, toFacepalmPct } from '@/lib/facepalm';
import type { OpenLine } from '@/lib/analysisTactics';
import type { FlawMarker, TacticLinesResponse } from '@/types/library';

// Pure rules for the contextual Explain bar (D-08, D-10, D-11; Best move / Punish UAT rework).

/** Whole-percent to raw 0..1 score scale. */
const PCT_SCALE = 100;

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

function marker(overrides: Partial<FlawMarker>): FlawMarker {
  return {
    ply: 10,
    severity: 'blunder',
    tags: [],
    is_user: true,
    move_san: 'Qh5',
    allowed_tactic_motif: null,
    allowed_tactic_confidence: null,
    allowed_tactic_depth: null,
    missed_tactic_motif: null,
    missed_tactic_confidence: null,
    missed_tactic_depth: null,
    ...overrides,
  };
}

function tacticLines(overrides: Partial<TacticLinesResponse>): TacticLinesResponse {
  return {
    missed_moves: null,
    missed_depth: null,
    missed_tactic_ply_index: null,
    missed_motif: null,
    missed_eval_cp: null,
    missed_eval_mate: null,
    allowed_moves: null,
    allowed_depth: null,
    allowed_tactic_ply_index: null,
    allowed_motif: null,
    allowed_eval_cp: null,
    allowed_eval_mate: null,
    position_fen: START_FEN,
    flaw_move_san: null,
    best_move_uci: null,
    flaw_ply: 10,
    flaw_severity: 'blunder',
    ...overrides,
  };
}

function inputs(overrides: Partial<ExplainBarInputs>): ExplainBarInputs {
  return {
    isGameMode: true,
    fastForwardRunning: false,
    flawMarkers: [marker({ ply: 10 })],
    landingPly: 10,
    pendingFlaw: null,
    focusedFlaw: null,
    openLines: new Map(),
    tacticLines: tacticLines({ missed_moves: ['Nf3', 'Nc6'], allowed_moves: ['Qh5', 'Nc6', 'Bc4'] }),
    tacticLinesPly: 10,
    ...overrides,
  };
}

describe('eligibleExplainMarker', () => {
  it('returns the blunder or mistake marker for both sides', () => {
    const user = marker({ ply: 4, is_user: true, severity: 'blunder' });
    const opp = marker({ ply: 5, is_user: false, severity: 'mistake' });
    expect(eligibleExplainMarker([user, opp], 4)).toBe(user);
    expect(eligibleExplainMarker([user, opp], 5)).toBe(opp);
  });

  it('returns null for an inaccuracy, a missing marker, nullish markers and ply -1', () => {
    const markers = [marker({ ply: 4, severity: 'inaccuracy' })];
    expect(eligibleExplainMarker(markers, 4)).toBeNull();
    expect(eligibleExplainMarker(markers, 6)).toBeNull();
    expect(eligibleExplainMarker(null, 4)).toBeNull();
    expect(eligibleExplainMarker(undefined, 4)).toBeNull();
    expect(eligibleExplainMarker([marker({ ply: -1 })], -1)).toBeNull();
  });
});

describe('usableExplainLines', () => {
  it('rejects a missed line at ply 0 even with moves', () => {
    expect(usableExplainLines(tacticLines({ missed_moves: ['e4'] }), 0).missed).toBe(false);
  });

  it('rejects null or empty missed_moves, accepts a non-empty one', () => {
    expect(usableExplainLines(tacticLines({ missed_moves: null }), 4).missed).toBe(false);
    expect(usableExplainLines(tacticLines({ missed_moves: [] }), 4).missed).toBe(false);
    expect(usableExplainLines(tacticLines({ missed_moves: ['Nf3'] }), 4).missed).toBe(true);
  });

  it('rejects null allowed_moves and a length-1 line (only the flaw move), accepts length 2', () => {
    expect(usableExplainLines(tacticLines({ allowed_moves: null }), 4).allowed).toBe(false);
    expect(usableExplainLines(tacticLines({ allowed_moves: ['Qh5'] }), 4).allowed).toBe(false);
    expect(usableExplainLines(tacticLines({ allowed_moves: ['Qh5', 'Nc6'] }), 4).allowed).toBe(true);
  });
});

describe('resolveExplainBarState', () => {
  it('offers both lines on an eligible ply with usable lines', () => {
    expect(resolveExplainBarState(inputs({}))).toEqual({
      kind: 'explain',
      ply: 10,
      san: 'Qh5',
      severity: 'blunder',
      tactics: [],
      usable: { missed: true, allowed: true },
      pending: null,
    });
  });

  it('names what a stored blunder loses before its score, and hands the popover the same line (266 D-14)', () => {
    const score = FACEPALM_HIGH_CUTOFF / PCT_SCALE;
    const state = resolveExplainBarState(
      inputs({
        flawMarkers: [
          marker({ ply: 10, facepalm_score: score, facepalm_type: 'allowed_loss', type_line: 'allowed_material' }),
        ],
      }),
    );
    expect(state).toMatchObject({
      kind: 'explain',
      typeText: 'loses material',
      facepalmBadge: { score, typeLine: 'allowed_material', byOpponent: false },
    });
  });

  describe('type part next to tags (after Phase 270, owner 2026-12-02)', () => {
    const score = FACEPALM_HIGH_CUTOFF / PCT_SCALE;
    function typeTextFor(overrides: Partial<FlawMarker>): string | undefined {
      const state = resolveExplainBarState(
        inputs({ flawMarkers: [marker({ ply: 10, facepalm_score: score, facepalm_type: 'allowed_loss', ...overrides })] }),
      );
      return state.kind === 'explain' ? state.typeText : 'not explain';
    }

    it('keeps the type part next to a tag that does not say it', () => {
      expect(typeTextFor({ allowed_tactic_motif: 'fork', allowed_tactic_depth: 1, type_line: 'allowed_material' })).toBe(
        'loses material',
      );
    });

    it('drops it when a checkmate tag on the same side says it', () => {
      expect(typeTextFor({ allowed_tactic_motif: 'mate', allowed_tactic_depth: 1, type_line: 'allowed_mate' })).toBeUndefined();
    });

    it('keeps it when the checkmate tag is on the other side', () => {
      expect(typeTextFor({ missed_tactic_motif: 'mate', missed_tactic_depth: 1, type_line: 'allowed_material' })).toBe(
        'loses material',
      );
    });

    it('drops the material part under a hanging-piece tag on the same side, not a mate part', () => {
      const hanging = { allowed_tactic_motif: 'hanging-piece', allowed_tactic_depth: 0 };
      expect(typeTextFor({ ...hanging, type_line: 'allowed_material' })).toBeUndefined();
      expect(typeTextFor({ ...hanging, type_line: 'allowed_mate' })).toBe('allows checkmate');
    });

    it('a deep checkmate tag the strip shows still covers it (the avatar depth cut does not apply)', () => {
      expect(typeTextFor({ missed_tactic_motif: 'mate', missed_tactic_depth: 8, type_line: 'missed_mate' })).toBeUndefined();
    });
  });

  it('names no type for a stored blunder without a type line', () => {
    const score = FACEPALM_HIGH_CUTOFF / PCT_SCALE;
    const state = resolveExplainBarState(
      inputs({ flawMarkers: [marker({ ply: 10, facepalm_score: score, facepalm_type: 'missed_win', type_line: null })] }),
    );
    expect(state).not.toHaveProperty('typeText');
  });

  it('carries the whole-percent score on a facepalm blunder at the cut', () => {
    const score = FACEPALM_HIGH_CUTOFF / PCT_SCALE;
    const state = resolveExplainBarState(
      inputs({ flawMarkers: [marker({ ply: 10, facepalm_score: score, facepalm_type: 'missed_win' })] }),
    );
    expect(state).toMatchObject({
      kind: 'explain',
      facepalmPct: toFacepalmPct(score),
      facepalmBadge: { score, typeLine: null, byOpponent: false },
    });
  });

  it('carries score and popover badge on an ordinary blunder too, and flags the opponent', () => {
    const score = (FACEPALM_HIGH_CUTOFF - 1) / PCT_SCALE;
    const state = resolveExplainBarState(
      inputs({ flawMarkers: [marker({ ply: 10, facepalm_score: score, facepalm_type: 'allowed_loss', is_user: false })] }),
    );
    expect(state).toMatchObject({
      kind: 'explain',
      facepalmPct: toFacepalmPct(score),
      facepalmBadge: { score, typeLine: null, byOpponent: true },
    });
  });

  it('has a score but no popover badge without a facepalm type (move-list parity)', () => {
    const state = resolveExplainBarState(
      inputs({ flawMarkers: [marker({ ply: 10, facepalm_score: 0.5, facepalm_type: null })] }),
    );
    expect(state).toMatchObject({ kind: 'explain', facepalmPct: 50 });
    expect(state).not.toHaveProperty('facepalmBadge');
  });

  it('has no facepalmPct on an unscored blunder', () => {
    const state = resolveExplainBarState(inputs({ flawMarkers: [marker({ ply: 10, facepalm_score: null })] }));
    expect(state).toMatchObject({ kind: 'explain' });
    expect(state).not.toHaveProperty('facepalmPct');
  });

  it('has no facepalmPct on a mistake with a high score', () => {
    const state = resolveExplainBarState(
      inputs({ flawMarkers: [marker({ ply: 10, severity: 'mistake', facepalm_score: 0.99 })] }),
    );
    expect(state).toMatchObject({ kind: 'explain' });
    expect(state).not.toHaveProperty('facepalmPct');
  });

  it('keeps the bar with one usable line and marks the other unusable', () => {
    const onlyAllowed = tacticLines({ missed_moves: null, allowed_moves: ['Qh5', 'Nc6'] });
    expect(resolveExplainBarState(inputs({ tacticLines: onlyAllowed }))).toMatchObject({
      kind: 'explain',
      usable: { missed: false, allowed: true },
    });
  });

  it('is hidden when the lines belong to another ply (stale observer data)', () => {
    expect(resolveExplainBarState(inputs({ tacticLinesPly: 9 })).kind).toBe('hidden');
  });

  it('lists both tactics as text, missed first, with the unanchored 1-based depth', () => {
    const state = resolveExplainBarState(
      inputs({
        flawMarkers: [
          marker({
            ply: 10,
            missed_tactic_motif: 'discovered-attack',
            missed_tactic_depth: 1,
            allowed_tactic_motif: 'back-rank-mate',
            allowed_tactic_depth: 2,
          }),
        ],
      }),
    );
    expect(state).toMatchObject({
      kind: 'explain',
      tactics: [
        { orientation: 'missed', text: 'missed discovered-attack in 2' },
        { orientation: 'allowed', text: 'allowed checkmate in 3' },
      ],
    });
  });

  it('lists an allowed-only tactic and drops the depth when it is unknown', () => {
    const state = resolveExplainBarState(
      inputs({ flawMarkers: [marker({ ply: 10, allowed_tactic_motif: 'fork', allowed_tactic_depth: null })] }),
    );
    expect(state).toMatchObject({ kind: 'explain', tactics: [{ orientation: 'allowed', text: 'allowed fork' }] });
  });

  it('drops family-less motifs (the move list shows no chip for them either)', () => {
    const state = resolveExplainBarState(
      inputs({ flawMarkers: [marker({ ply: 10, missed_tactic_motif: 'clearance', missed_tactic_depth: 1 })] }),
    );
    expect(state).toMatchObject({ kind: 'explain', tactics: [] });
  });

  it('is hidden when not game mode or while a fast-forward Jump runs', () => {
    expect(resolveExplainBarState(inputs({ isGameMode: false })).kind).toBe('hidden');
    expect(resolveExplainBarState(inputs({ fastForwardRunning: true })).kind).toBe('hidden');
  });

  it('is hidden when a pending flaw is for another ply', () => {
    expect(
      resolveExplainBarState(inputs({ pendingFlaw: { ply: 3, orientation: 'missed' } })).kind,
    ).toBe('hidden');
  });

  it('is hidden at landingPly -1 and on an inaccuracy ply', () => {
    expect(resolveExplainBarState(inputs({ landingPly: -1 })).kind).toBe('hidden');
    expect(
      resolveExplainBarState(inputs({ flawMarkers: [marker({ ply: 10, severity: 'inaccuracy' })] })).kind,
    ).toBe('hidden');
  });

  it('is hidden while tactic lines load (undefined) or are absent (null)', () => {
    expect(resolveExplainBarState(inputs({ tacticLines: undefined })).kind).toBe('hidden');
    expect(resolveExplainBarState(inputs({ tacticLines: null })).kind).toBe('hidden');
  });

  it('is hidden when no line is usable', () => {
    expect(resolveExplainBarState(inputs({ tacticLines: tacticLines({}) })).kind).toBe('hidden');
  });

  it('offers both lines for the opponent flaw too, with the marker severity', () => {
    const state = resolveExplainBarState(
      inputs({ flawMarkers: [marker({ ply: 10, is_user: false, severity: 'mistake', move_san: 'Nc6' })] }),
    );
    expect(state).toMatchObject({
      kind: 'explain',
      ply: 10,
      san: 'Nc6',
      severity: 'mistake',
      tactics: [],
      usable: { missed: true, allowed: true },
    });
  });

  it('reports the pending orientation when the pending flaw is for the landing ply', () => {
    const state = resolveExplainBarState(
      inputs({ pendingFlaw: { ply: 10, orientation: 'allowed' } }),
    );
    expect(state).toMatchObject({ kind: 'explain', pending: 'allowed' });
  });
});

describe('resolveExplainBarState got-it rule (D-06)', () => {
  const line: OpenLine = { rootNodeId: 40, ply: 10, orientation: 'missed' };
  const openLines = new Map<string, OpenLine>([['10:missed', line]]);
  const QH5_HEADLINE = { san: 'Qh5', severity: 'blunder', tactics: [] };

  it('returns got-it when the focused flaw maps to an open line', () => {
    const state = resolveExplainBarState(
      inputs({ focusedFlaw: { ply: 10, orientation: 'missed' }, openLines }),
    );
    expect(state).toEqual({ kind: 'got-it', line, headline: QH5_HEADLINE });
  });

  it("keeps the line's flaw headline, tactics included, while stepping inside the line", () => {
    const state = resolveExplainBarState(
      inputs({
        focusedFlaw: { ply: 10, orientation: 'missed' },
        openLines,
        landingPly: -1,
        flawMarkers: [marker({ ply: 10, missed_tactic_motif: 'discovered-attack', missed_tactic_depth: 1 })],
      }),
    );
    expect(state).toEqual({
      kind: 'got-it',
      line,
      headline: {
        san: 'Qh5',
        severity: 'blunder',
        tactics: [{ orientation: 'missed', text: 'missed discovered-attack in 2' }],
      },
    });
  });

  it('got-it has a null headline when no mistake/blunder marker sits at the line ply', () => {
    const state = resolveExplainBarState(
      inputs({ focusedFlaw: { ply: 10, orientation: 'missed' }, openLines, landingPly: -1, flawMarkers: [] }),
    );
    expect(state).toEqual({ kind: 'got-it', line, headline: null });
  });

  it('wins over every later rule, including a pending flaw and an off-flaw landing ply', () => {
    const state = resolveExplainBarState(
      inputs({
        focusedFlaw: { ply: 10, orientation: 'missed' },
        openLines,
        pendingFlaw: { ply: 10, orientation: 'missed' },
        landingPly: -1,
        tacticLines: undefined,
      }),
    );
    expect(state.kind).toBe('got-it');
  });

  it('does not show got-it for a focused flaw that is only pending (not in openLines)', () => {
    const state = resolveExplainBarState(
      inputs({ focusedFlaw: { ply: 10, orientation: 'missed' }, pendingFlaw: { ply: 10, orientation: 'missed' } }),
    );
    expect(state.kind).toBe('explain');
  });

  // WR-01: P=10's missed line forks at mainLine[9]; ply 9 is the opponent's mistake.
  const adjacent = {
    focusedFlaw: { ply: 10, orientation: 'missed' as const },
    openLines,
    landingPly: 9,
    tacticLinesPly: 9,
    flawMarkers: [marker({ ply: 9, is_user: false, severity: 'mistake', move_san: 'f6' }), marker({ ply: 10 })],
  };

  it('WR-01: on the missed-line fork, an explainable flaw at the landing ply wins over got-it', () => {
    const state = resolveExplainBarState(inputs(adjacent));
    expect(state).toEqual({
      kind: 'explain',
      ply: 9,
      san: 'f6',
      severity: 'mistake',
      tactics: [],
      usable: { missed: true, allowed: true },
      pending: null,
    });
  });

  it('WR-01: the fork keeps got-it while the landing flaw has no usable lines yet', () => {
    expect(resolveExplainBarState(inputs({ ...adjacent, tacticLines: undefined }))).toEqual({
      kind: 'got-it',
      line,
      headline: QH5_HEADLINE,
    });
  });

  it('WR-01: the fork keeps got-it when the landing ply is not a mistake or blunder', () => {
    const flawMarkers = [marker({ ply: 9, is_user: false, severity: 'inaccuracy' }), marker({ ply: 10 })];
    expect(resolveExplainBarState(inputs({ ...adjacent, flawMarkers })).kind).toBe('got-it');
  });

  it("WR-01: an allowed line's fork is the flaw node itself and keeps got-it", () => {
    const allowed: OpenLine = { rootNodeId: 41, ply: 10, orientation: 'allowed' };
    const state = resolveExplainBarState(
      inputs({
        focusedFlaw: { ply: 10, orientation: 'allowed' },
        openLines: new Map([['10:allowed', allowed]]),
        landingPly: 10,
      }),
    );
    expect(state).toEqual({ kind: 'got-it', line: allowed, headline: QH5_HEADLINE });
  });

  it('still loses to rule 1 (not game mode, fast-forward running)', () => {
    const base = { focusedFlaw: { ply: 10, orientation: 'missed' as const }, openLines };
    expect(resolveExplainBarState(inputs({ ...base, isGameMode: false })).kind).toBe('hidden');
    expect(resolveExplainBarState(inputs({ ...base, fastForwardRunning: true })).kind).toBe('hidden');
  });
});
