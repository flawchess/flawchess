/**
 * resolveVisibleTactic unit tests.
 *
 * resolveVisibleTactic is the single source of truth deciding whether a tactic slot's
 * chip AND depth badge render. These tests pin it to two contracts:
 *   1. The family guard (family-less motifs → null) shared with tacticDepthBadge.
 *   2. The live-filter predicate, which must mirror the backend tactic_slot_visible
 *      (app/repositories/library_repository.py) axis-for-axis — orientation scope,
 *      family narrowing, and the depth range on the stored depth (the same for both
 *      orientations, Phase 277 D-04). If the two drift, the FE↔BE parity cases below fail.
 */

import { describe, expect, it } from 'vitest';
import { resolveVisibleTactic, tacticDepthBadge } from '@/lib/tacticComparisonMeta';
import { DEFAULT_FLAW_FILTER } from '@/hooks/useFlawFilterStore';
import type { FlawFilterState } from '@/hooks/useFlawFilterStore';

// A family-having motif (Advanced family 'sacrifice') and a family-less one
// (self-interference maps to no family).
const SACRIFICE = 'sacrifice';
const FAMILYLESS = 'self-interference';

function filterWith(overrides: Partial<FlawFilterState>): FlawFilterState {
  return { ...DEFAULT_FLAW_FILTER, ...overrides };
}

describe('resolveVisibleTactic — family guard (no filter)', () => {
  it('returns the bundled chip + depth for a family-having motif', () => {
    // missed display depth = raw + 1.
    expect(resolveVisibleTactic('missed', SACRIFICE, 2)).toEqual({
      motif: SACRIFICE,
      motifLabel: SACRIFICE,
      depthLabel: '3',
    });
  });

  it('returns null for a family-less motif (chip self-nullifies → no bare depth)', () => {
    expect(resolveVisibleTactic('missed', FAMILYLESS, 2)).toBeNull();
  });

  it('returns null when the motif is absent', () => {
    expect(resolveVisibleTactic('missed', null, 2)).toBeNull();
  });

  it('keeps the chip but emits no depth label when depth is null', () => {
    expect(resolveVisibleTactic('missed', SACRIFICE, null)).toEqual({
      motif: SACRIFICE,
      motifLabel: SACRIFICE,
      depthLabel: null,
    });
  });

  // Phase 277 D-03: one display scale. Until then an allowed depth read one higher
  // (stored + 2) wherever both depths shared the board before the flaw.
  it('allowed reads on the same scale as missed (stored depth + 1)', () => {
    expect(resolveVisibleTactic('allowed', SACRIFICE, 2)?.depthLabel).toBe('3');
    expect(resolveVisibleTactic('missed', SACRIFICE, 2)?.depthLabel).toBe('3');
    expect(resolveVisibleTactic('allowed', SACRIFICE, 0)?.depthLabel).toBe('1');
  });
});

describe('tacticDepthBadge — thin delegate over resolveVisibleTactic', () => {
  it('returns the depth string for a family-having motif', () => {
    expect(tacticDepthBadge(SACRIFICE, 2)).toBe('3');
  });

  it('returns null for a family-less motif', () => {
    expect(tacticDepthBadge(FAMILYLESS, 2)).toBeNull();
  });

  it('returns null when depth is null', () => {
    expect(tacticDepthBadge(SACRIFICE, null)).toBeNull();
  });
});

describe('resolveVisibleTactic — live filter mirrors backend tactic_slot_visible', () => {
  it('hides a slot whose orientation is out of scope', () => {
    const filter = filterWith({ tacticOrientation: 'allowed' });
    expect(resolveVisibleTactic('missed', SACRIFICE, 2, filter)).toBeNull();
    expect(resolveVisibleTactic('allowed', SACRIFICE, 2, filter)).not.toBeNull();
  });

  it('narrows by family — non-matching family is hidden', () => {
    const filter = filterWith({ tacticFamilies: ['sacrifice'] });
    expect(resolveVisibleTactic('missed', SACRIFICE, 2, filter)).not.toBeNull();
    expect(resolveVisibleTactic('missed', 'fork', 2, filter)).toBeNull();
  });

  it('skips the depth-range check entirely on the full range', () => {
    // DEFAULT_FLAW_FILTER is the full range 0..11 → a deep tactic still passes.
    expect(resolveVisibleTactic('allowed', SACRIFICE, 9, DEFAULT_FLAW_FILTER)).not.toBeNull();
  });

  it('applies the depth range to the stored depth of both orientations — FE↔BE parity', () => {
    // Phase 277 D-04: no +1 for allowed, so "Low: 1-2" holds exactly the badges 1 and 2.
    const low = filterWith({ tacticDepthMin: 0, tacticDepthMax: 1 });
    for (const orientation of ['missed', 'allowed'] as const) {
      expect(resolveVisibleTactic(orientation, SACRIFICE, 0, low)?.depthLabel).toBe('1');
      expect(resolveVisibleTactic(orientation, SACRIFICE, 1, low)?.depthLabel).toBe('2');
      expect(resolveVisibleTactic(orientation, SACRIFICE, 2, low)).toBeNull();
    }
    const filter = filterWith({ tacticDepthMin: 0, tacticDepthMax: 5 });
    expect(resolveVisibleTactic('missed', SACRIFICE, 5, filter)).not.toBeNull();
    expect(resolveVisibleTactic('allowed', SACRIFICE, 5, filter)).not.toBeNull();
    expect(resolveVisibleTactic('allowed', SACRIFICE, 6, filter)).toBeNull();
  });

  it('the top of the range is open-ended — FE↔BE parity with _open_ended_max', () => {
    // High preset (6..11) with the mate family: a truncated mate stored at its mating ply
    // (raw 16, a mate in 9) and an allowed mate at raw 11 stay visible.
    const filter = filterWith({ tacticFamilies: ['mate'], tacticDepthMin: 6, tacticDepthMax: 11 });
    expect(resolveVisibleTactic('missed', 'mate', 16, filter)).not.toBeNull();
    expect(resolveVisibleTactic('allowed', 'mate', 11, filter)).not.toBeNull();
    // A max below the top keeps its hard bound.
    const capped = filterWith({ tacticFamilies: ['mate'], tacticDepthMin: 6, tacticDepthMax: 10 });
    expect(resolveVisibleTactic('missed', 'mate', 16, capped)).toBeNull();
  });

  it('hides a slot with no depth once the range is active', () => {
    const filter = filterWith({ tacticDepthMin: 0, tacticDepthMax: 5 });
    expect(resolveVisibleTactic('missed', SACRIFICE, null, filter)).toBeNull();
  });
});
