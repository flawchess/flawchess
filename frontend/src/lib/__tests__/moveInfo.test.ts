import { describe, expect, it } from 'vitest';
import { resolveMoveInfo, type MoveInfoInputs } from '@/lib/moveInfo';
import type { FlawMarker } from '@/types/library';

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

function inputs(overrides: Partial<MoveInfoInputs> = {}): MoveInfoInputs {
  return {
    isGameMode: true,
    san: 'Nf3',
    landingPly: 10,
    flawMarkers: [],
    lastMoveMarker: undefined,
    ...overrides,
  };
}

describe('resolveMoveInfo', () => {
  it('is null outside game mode', () => {
    expect(resolveMoveInfo(inputs({ isGameMode: false }))).toBeNull();
    expect(resolveMoveInfo(inputs({ isGameMode: false, san: null }))).toBeNull();
  });

  it('labels the root, so the strip keeps its height from ply 0 to ply 1', () => {
    expect(resolveMoveInfo(inputs({ san: null, landingPly: 0 }))).toEqual({ kind: 'start' });
  });

  it('names the board badge on the move target square', () => {
    const cases = [
      [{ square: 'f3', best: true }, 'best'],
      [{ square: 'f3', good: true }, 'good'],
      [{ square: 'f3', gem: true }, 'gem'],
      [{ square: 'f3', great: true }, 'great'],
      [{ square: 'f3', book: true }, 'book'],
      [{ square: 'f3', severity: 'inaccuracy' as const }, 'inaccuracy'],
    ] as const;
    for (const [lastMoveMarker, quality] of cases) {
      expect(resolveMoveInfo(inputs({ lastMoveMarker }))).toEqual({
        kind: 'quality',
        san: 'Nf3',
        quality,
        facepalm: false,
      });
    }
  });

  it('carries the move-list detection data for a gem and a great move', () => {
    const gem = resolveMoveInfo(
      inputs({
        lastMoveMarker: { square: 'f3', gem: true },
        moveListMarker: {
          missedMotif: null,
          allowedMotif: null,
          missedDepth: null,
          allowedDepth: null,
          ply: 10,
          gem: true,
          gemMaiaProbability: 0.04,
          gemElo: 1614,
          gemByOpponent: true,
        },
      }),
    );
    expect(gem).toMatchObject({ quality: 'gem', rarity: { tier: 'gem', maiaProbability: 0.04, elo: 1614, byOpponent: true } });
    const great = resolveMoveInfo(
      inputs({
        lastMoveMarker: { square: 'f3', great: true },
        moveListMarker: {
          missedMotif: null,
          allowedMotif: null,
          missedDepth: null,
          allowedDepth: null,
          ply: 10,
          great: true,
          greatMaiaProbability: 0.5,
          greatElo: 1500,
        },
      }),
    );
    expect(great).toMatchObject({ quality: 'great', rarity: { tier: 'great', maiaProbability: 0.5, elo: 1500, byOpponent: false } });
  });

  it('has no rarity when the move-list entry disagrees with the board badge', () => {
    const info = resolveMoveInfo(
      inputs({
        lastMoveMarker: { square: 'f3', gem: true },
        moveListMarker: { missedMotif: null, allowedMotif: null, missedDepth: null, allowedDepth: null, ply: 10 },
      }),
    );
    expect(info).not.toHaveProperty('rarity');
  });

  it('has no quality when the board shows no badge', () => {
    expect(resolveMoveInfo(inputs())).toEqual({ kind: 'quality', san: 'Nf3', quality: null, facepalm: false });
  });

  it('uses the flaw headline for a main-line mistake or blunder with tactics', () => {
    const info = resolveMoveInfo(
      inputs({
        san: 'Qh5',
        flawMarkers: [marker({ ply: 10, allowed_tactic_motif: 'fork', allowed_tactic_depth: null })],
        lastMoveMarker: { square: 'h5', severity: 'blunder' },
      }),
    );
    expect(info).toMatchObject({
      kind: 'flaw',
      headline: { san: 'Qh5', severity: 'blunder', tactics: [{ orientation: 'allowed', text: 'allowed fork' }] },
    });
  });

  it('uses the worded badge for a bare flaw headline (no tactics, no facepalm score)', () => {
    const info = resolveMoveInfo(
      inputs({
        san: 'Qh5',
        flawMarkers: [marker({ ply: 10, severity: 'mistake' })],
        lastMoveMarker: { square: 'h5', severity: 'mistake' },
      }),
    );
    expect(info).toEqual({ kind: 'quality', san: 'Qh5', quality: 'mistake', facepalm: false });
  });

  it('uses the flaw headline for an ordinary blunder that carries a facepalm score', () => {
    const info = resolveMoveInfo(
      inputs({
        san: 'Qh5',
        flawMarkers: [marker({ ply: 10, severity: 'blunder', facepalm_score: 0.4 })],
        lastMoveMarker: { square: 'h5', severity: 'blunder' },
      }),
    );
    expect(info).toMatchObject({ kind: 'flaw', headline: { san: 'Qh5', facepalmPct: 40 } });
  });

  it('reads a sideline move from its board badge (no main-line ply)', () => {
    const info = resolveMoveInfo(
      inputs({
        landingPly: -1,
        flawMarkers: [marker({ ply: 10, allowed_tactic_motif: 'fork' })],
        lastMoveMarker: { square: 'f3', severity: 'blunder', facepalm: true },
      }),
    );
    expect(info).toEqual({ kind: 'quality', san: 'Nf3', quality: 'blunder', facepalm: true });
  });
  it('gives a live-scored sideline blunder the flaw headline (Phase 266)', () => {
    const entry = {
      missedMotif: null,
      allowedMotif: null,
      missedDepth: null,
      allowedDepth: null,
      ply: -1,
      severity: 'blunder' as const,
      facepalmScore: 0.769,
      facepalmType: 'allowed_loss' as const,
      facepalmByOpponent: true,
      facepalmTypeLine: 'allowed_material' as const,
    };
    const info = resolveMoveInfo(inputs({ san: 'Qf6', landingPly: -1, moveListMarker: entry }));
    expect(info).toEqual({
      kind: 'flaw',
      headline: {
        san: 'Qf6',
        severity: 'blunder',
        tactics: [],
        facepalmPct: 76,
        facepalmBadge: { score: 0.769, typeLine: 'allowed_material', byOpponent: true },
        // The avatar's wording for the type line (gameBlunderSentence).
        typeText: 'loses material',
      },
    });
    // A type line too small to name leaves the score alone.
    const unnamed = resolveMoveInfo(
      inputs({ san: 'Qf6', landingPly: -1, moveListMarker: { ...entry, facepalmTypeLine: null } }),
    );
    expect(unnamed?.kind === 'flaw' ? unnamed.headline.typeText : 'x').toBeUndefined();
    // An unscored sideline blunder keeps the worded badge.
    const unscored = { ...entry, facepalmScore: undefined, facepalmType: undefined };
    const plain = resolveMoveInfo(
      inputs({ san: 'Qf6', landingPly: -1, moveListMarker: unscored, lastMoveMarker: { square: 'f6', severity: 'blunder' } }),
    );
    expect(plain).toMatchObject({ kind: 'quality', quality: 'blunder' });
    // On the main line the stored markers stay the source, never the live entry.
    expect(resolveMoveInfo(inputs({ san: 'Qf6', landingPly: 10, moveListMarker: entry }))).toMatchObject({ kind: 'quality' });
  });
});
