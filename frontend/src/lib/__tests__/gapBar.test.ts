/** The gap-bar math, words and the significance gate. */

import { describe, expect, it } from 'vitest';
import { COPY_CHANCE } from '@/components/endgames/stats/rankedMetrics';
import {
  GAP_HEATMAP_NEUTRAL_FILL,
  GAP_HEATMAP_TINT_MAX_PERCENT,
  GAP_HEATMAP_TINT_MIN_PERCENT,
  GAUGE_NEUTRAL,
  WDL_LOSS,
  WDL_WIN,
  ZONE_DANGER,
  ZONE_SUCCESS,
} from '@/lib/theme';
import {
  GAP_CENTRE,
  GAP_EDGE_POS,
  bandRange,
  cellPosition,
  effectiveVerdict,
  formatGapNumber,
  formatSignedGap,
  gapPosition,
  gapVerdict,
  gapHeatmapFill,
  gapVerdictColor,
  gapWords,
  isChanceGap,
  withGapVerdict,
  type GapCell,
} from '../gapBar';
import { FACEPALM_HIGH_CUTOFF } from '../facepalm';
import {
  FACEPALM_GAP_META,
  FACEPALM_METRICS,
  facepalmMetricCell,
  metricTestIdSegment,
} from '../flawComparisonMeta';
import { makeFacepalmBullet, makeFacepalmRows } from '@/components/library/stats/__tests__/flawStatsFixtures';

// Symmetric, like every benchmark band.
const LO = -0.3;
const HI = 0.3;

function cell(overrides: Partial<GapCell> = {}): GapCell {
  return {
    delta: -0.66,
    zoneLo: LO,
    zoneHi: HI,
    hasZone: true,
    significant: true,
    youRate: 5.46,
    oppRate: 6.12,
    ciLow: -1.0,
    ciHigh: -0.32,
    pValue: 0.0002,
    youEvents: 1916,
    oppEvents: 1982,
    ...overrides,
  };
}

describe('gapPosition', () => {
  it('puts a zero gap at the centre', () => {
    expect(gapPosition(0, LO, HI)).toBe(GAP_CENTRE);
  });

  it('draws the better (lower) edge of the band to the left (25% from the centre)', () => {
    expect(gapPosition(LO, LO, HI)).toBeCloseTo(25, 10);
  });

  it('draws the worse (higher) edge of the band to the right (25% from the centre)', () => {
    expect(gapPosition(HI, LO, HI)).toBeCloseTo(75, 10);
  });

  it('scales an asymmetric band by its wider side (defensive: bands are symmetric)', () => {
    expect(gapPosition(-0.31, -0.31, 0.25)).toBeCloseTo(25, 10);
    expect(gapPosition(0.25, -0.31, 0.25)).toBeCloseTo(50 + (25 * 0.25) / 0.31, 10);
  });

  it('is monotonic outside the band and never reaches the edge', () => {
    const gaps = [-0.4, -0.7, -1, -3, -10, -100];
    const positions = gaps.map((g) => gapPosition(g, LO, HI));
    for (let i = 1; i < positions.length; i++) {
      expect(positions[i]!).toBeLessThan(positions[i - 1]!);
    }
    expect(gapPosition(-100, LO, HI)).toBeLessThan(gapPosition(-1, LO, HI));
    expect(gapPosition(-100, LO, HI)).toBeGreaterThanOrEqual(GAP_EDGE_POS);
    expect(gapPosition(100, LO, HI)).toBeLessThanOrEqual(100 - GAP_EDGE_POS);
  });

  it('saturates on the matching side for worse gaps', () => {
    expect(gapPosition(1, LO, HI)).toBeGreaterThan(75);
  });

  describe('guards', () => {
    it('centres a zero gap on a zero-width zero band', () => {
      expect(gapPosition(0, 0, 0)).toBe(GAP_CENTRE);
    });

    it('sends a non-zero gap on a zero band to the saturated edge of its side', () => {
      const worse = gapPosition(1, 0, 0);
      expect(Number.isFinite(worse)).toBe(true);
      expect(worse).toBeGreaterThan(GAP_CENTRE);
      expect(worse).toBe(100 - GAP_EDGE_POS);
      expect(gapPosition(-1, 0, 0)).toBe(GAP_EDGE_POS);
    });

    it('stays finite when the band has zero width but a non-zero scale', () => {
      const position = gapPosition(0.2, 0.05, 0.05);
      expect(Number.isFinite(position)).toBe(true);
      expect(position).toBeGreaterThan(GAP_CENTRE);
    });
  });
});

describe('gapVerdict', () => {
  it.each([
    [-0.66, 'better'],
    [0.5, 'worse'],
    [0, 'typical'],
    [LO, 'typical'],
    [HI, 'typical'],
  ] as const)('classifies %f as %s', (delta, expected) => {
    expect(gapVerdict(delta, LO, HI)).toBe(expected);
  });
});

describe('gap words', () => {
  it.each([
    [-1.7, '1.7 fewer'],
    [0.42, '0.42 more'],
    [0.004, 'same'],
    [-0.004, 'same'],
    [12.3, '12 more'],
    [-0.66, '0.66 fewer'],
  ])('writes %f as "%s"', (delta, expected) => {
    expect(gapWords(delta)).toBe(expected);
  });

  it('formats numbers by magnitude', () => {
    expect(formatGapNumber(12.3)).toBe('12');
    expect(formatGapNumber(1.74)).toBe('1.7');
    expect(formatGapNumber(0.419)).toBe('0.42');
  });

  it('signs footer numbers with a typographic minus', () => {
    expect(formatSignedGap(-0.66)).toBe('−0.66');
    expect(formatSignedGap(0.25)).toBe('+0.25');
    expect(formatSignedGap(0)).toBe('0.00');
    expect(formatSignedGap(-1.0028)).toBe('\u22121.00');
    expect(formatSignedGap(12.3)).toBe('+12');
  });
});

describe('effectiveVerdict', () => {
  it('returns the verdict for a zoned, significant cell', () => {
    expect(effectiveVerdict(cell())).toBe('better');
    expect(effectiveVerdict(cell({ delta: 0.5 }))).toBe('worse');
    expect(effectiveVerdict(cell({ delta: 0 }))).toBe('typical');
  });

  it('reads an out-of-band gap that is not significant as typical', () => {
    expect(effectiveVerdict(cell({ significant: false }))).toBe('typical');
    expect(effectiveVerdict(cell({ delta: 0.5, significant: false }))).toBe('typical');
  });

  it.each([
    ['zoneless not-significant', { hasZone: false, significant: false }],
    ['gap-less', { delta: null }],
  ])('returns null for a %s cell', (_name, overrides) => {
    expect(effectiveVerdict(cell(overrides))).toBeNull();
  });

  it('judges a zoneless cell on significance alone', () => {
    expect(effectiveVerdict(cell({ hasZone: false, delta: -0.66 }))).toBe('better');
    expect(effectiveVerdict(cell({ hasZone: false, delta: 0.5 }))).toBe('worse');
  });
});

describe('facepalm gap metadata', () => {
  it('lists the three rows, total first', () => {
    expect(FACEPALM_METRICS).toEqual(['facepalm', 'facepalm_missed_win', 'facepalm_allowed_loss']);
  });

  it('carries the locked labels and hints, the 70 coming from the High preset', () => {
    expect(FACEPALM_HIGH_CUTOFF).toBe(70);
    expect(FACEPALM_GAP_META.facepalm.label).toBe('Facepalm blunders');
    expect(FACEPALM_GAP_META.facepalm.hint).toBe('Blunders with a facepalm score of 70% or more');
    expect(FACEPALM_GAP_META.facepalm_missed_win.label).toBe('Missed wins');
    expect(FACEPALM_GAP_META.facepalm_missed_win.hint).toBe(
      'Facepalm blunders that passed up winning material or checkmate',
    );
    expect(FACEPALM_GAP_META.facepalm_allowed_loss.label).toBe('Allowed losses');
    expect(FACEPALM_GAP_META.facepalm_allowed_loss.hint).toBe(
      'Facepalm blunders that gave away material or allowed checkmate',
    );
  });

  it('turns a facepalm bullet into a banded cell with the standard verdict, and a missing bullet into null', () => {
    const rows = makeFacepalmRows({ facepalm_missed_win: { significant: true, delta: -0.5 } });
    const got = facepalmMetricCell(rows, 'facepalm_missed_win');
    expect(got).not.toBeNull();
    expect(got?.delta).toBe(-0.5);
    expect(got?.hasZone).toBe(true);
    expect(got ? effectiveVerdict(got) : 'x').toBe('better');
    const chance = facepalmMetricCell(makeFacepalmRows({ facepalm: { delta: 0.5 } }), 'facepalm');
    expect(chance ? effectiveVerdict(chance) : 'x').toBe('typical');
    expect(chance ? isChanceGap(chance) : false).toBe(true);
    expect(facepalmMetricCell([makeFacepalmBullet('facepalm')], 'facepalm_allowed_loss')).toBeNull();
  });

  it('maps facepalm metrics to kebab testid segments', () => {
    expect(metricTestIdSegment('facepalm')).toBe('facepalm');
    expect(metricTestIdSegment('facepalm_missed_win')).toBe('facepalm-missed-win');
    expect(metricTestIdSegment('facepalm_allowed_loss')).toBe('facepalm-allowed-loss');
  });
});

describe('withGapVerdict', () => {
  const RANGE = 'Typical gap among FlawChess players: 0.30 fewer to 0.30 more.';

  it('appends the chance sentence for an out-of-band gap that is not significant', () => {
    expect(withGapVerdict(RANGE, cell({ significant: false }))).toBe(`${RANGE} ${COPY_CHANCE}`);
  });

  it.each([
    ['better', { delta: -0.66 }, 'You are better than typical.'],
    ['worse', { delta: 0.5 }, 'You are worse than typical.'],
    ['typical', { delta: 0.1 }, 'You are typical.'],
  ] as const)('appends the %s sentence for a verdict', (_name, overrides, sentence) => {
    expect(withGapVerdict(RANGE, cell(overrides))).toBe(`${RANGE} ${sentence}`);
  });

  it('returns the bare range when the cell has no verdict', () => {
    expect(withGapVerdict(RANGE, cell({ delta: null }))).toBe(RANGE);
  });
});

describe('isChanceGap', () => {
  it('is true only for an out-of-band gap that is not significant', () => {
    expect(isChanceGap(cell({ significant: false }))).toBe(true);
    expect(isChanceGap(cell())).toBe(false);
    expect(isChanceGap(cell({ delta: 0, significant: false }))).toBe(false);
    expect(isChanceGap(cell({ hasZone: false, significant: false }))).toBe(false);
    expect(isChanceGap(cell({ delta: null, significant: false }))).toBe(false);
  });
});

describe('cellPosition and bandRange', () => {
  it('positions a zoned cell on its band scale', () => {
    expect(cellPosition(cell({ delta: LO }))).toBeCloseTo(25, 10);
  });

  it('positions a zoneless cell against a virtual band of max(you, opponents)', () => {
    const zoneless = cell({ hasZone: false, delta: -2, youRate: 3, oppRate: 5 });
    expect(cellPosition(zoneless)).toBeCloseTo(gapPosition(-2, -5, 5), 10);
  });

  it('centres a gap-less cell', () => {
    expect(cellPosition(cell({ delta: null }))).toBe(GAP_CENTRE);
  });

  it('draws the band from the better (lower) edge to the worse edge', () => {
    const band = bandRange(cell());
    expect(band).not.toBeNull();
    expect(band!.leftPct).toBeCloseTo(25, 10);
    expect(band!.leftPct + band!.widthPct).toBeCloseTo(75, 10);
  });

  it('draws no band for a zoneless cell', () => {
    expect(bandRange(cell({ hasZone: false }))).toBeNull();
  });
});

describe('gapVerdictColor', () => {
  it('maps verdicts to the theme colours', () => {
    expect(gapVerdictColor('better')).toBe(ZONE_SUCCESS);
    expect(gapVerdictColor('worse')).toBe(ZONE_DANGER);
    expect(gapVerdictColor('typical')).toBe(GAUGE_NEUTRAL);
    expect(gapVerdictColor(null)).toBe(GAUGE_NEUTRAL);
  });
});

// ─── Heatmap tint ──────────────────────────────────────────

function zonelessCell(delta: number | null, significant: boolean): GapCell {
  return cell({ delta, significant, hasZone: false, zoneLo: 0, zoneHi: 0 });
}

function tintBackground(color: string, percent: number): string {
  return `color-mix(in oklch, ${color} ${percent}%, transparent)`;
}

describe('gapHeatmapFill', () => {
  const significantAt = (delta: number): GapCell =>
    cell({ delta, significant: true, zoneLo: LO, zoneHi: HI });

  it('tints a significant gap just outside the band faintly, in WDL_LOSS', () => {
    const fill = gapHeatmapFill(significantAt(0.31));
    expect(fill.tint).toBe('worse');
    expect(fill.percent).toBeGreaterThanOrEqual(GAP_HEATMAP_TINT_MIN_PERCENT);
    const midpoint = (GAP_HEATMAP_TINT_MIN_PERCENT + GAP_HEATMAP_TINT_MAX_PERCENT) / 2;
    expect(fill.percent).toBeLessThan(midpoint);
    expect(fill.background).toBe(tintBackground(WDL_LOSS, fill.percent));
  });

  it('saturates ten band widths beyond the band at the max, WDL_WIN for a negative gap', () => {
    const fill = gapHeatmapFill(significantAt(-(HI + 10 * (HI - LO))));
    expect(fill.tint).toBe('better');
    expect(fill.percent).toBe(GAP_HEATMAP_TINT_MAX_PERCENT);
    expect(fill.background).toBe(tintBackground(WDL_WIN, GAP_HEATMAP_TINT_MAX_PERCENT));
  });

  it('never weakens as the gap grows beyond the band', () => {
    const gaps = [0.31, 0.4, 0.6, 1.0, 2.0, 5.0];
    const percents = gaps.map((g) => gapHeatmapFill(significantAt(g)).percent);
    for (let i = 1; i < percents.length; i += 1) {
      expect(percents[i] ?? 0).toBeGreaterThanOrEqual(percents[i - 1] ?? 0);
    }
    expect(percents[percents.length - 1] ?? 0).toBeGreaterThan(percents[0] ?? 0);
  });

  it('renders a significant gap INSIDE the band neutral', () => {
    const fill = gapHeatmapFill(significantAt(0.2));
    expect(fill.tint).toBe('neutral');
    expect(fill.percent).toBe(0);
    expect(fill.background).toBe(GAP_HEATMAP_NEUTRAL_FILL);
  });

  it('renders an out-of-band gap that is not significant neutral', () => {
    const fill = gapHeatmapFill(cell({ delta: 1.0, significant: false, zoneLo: LO, zoneHi: HI }));
    expect(fill.tint).toBe('neutral');
    expect(fill.percent).toBe(0);
    expect(fill.background).toBe(GAP_HEATMAP_NEUTRAL_FILL);
  });

  it('tints a significant one-sided zoneless cell at the max', () => {
    const fill = gapHeatmapFill({ ...zonelessCell(1.0, true), youRate: 1.0, oppRate: 0 });
    expect(fill.tint).toBe('worse');
    expect(fill.percent).toBe(GAP_HEATMAP_TINT_MAX_PERCENT);
  });

  it('gives a non-significant zoneless cell the neutral fill', () => {
    const fill = gapHeatmapFill(zonelessCell(5.0, false));
    expect(fill.tint).toBe('neutral');
    expect(fill.percent).toBe(0);
    expect(fill.background).toBe(GAP_HEATMAP_NEUTRAL_FILL);
  });

  it('gives a null-delta cell the neutral fill', () => {
    const fill = gapHeatmapFill(zonelessCell(null, false));
    expect(fill.tint).toBe('neutral');
    expect(fill.percent).toBe(0);
    expect(fill.background).toBe(GAP_HEATMAP_NEUTRAL_FILL);
  });
});
