/**
 * Pure math and vocabulary for the Library Stats you-vs-opponents gap bar
 * No React: the GapBar and GapPopover both read from here so they never disagree.
 *
 * Sign convention: the API's gap is you minus opponents per 100 moves / games, so a
 * NEGATIVE gap means FEWER flaws, which is good. The bar follows the number line: zero
 * is the centre and lower (better) gaps are drawn to the LEFT.
 *
 * Verdicts need significance: a gap outside the band whose 99% CI still covers 0
 * renders neutral like a typical one, and the popover says it could be chance.
 */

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

/** The benchmark band edge sits this far (in %) from the centre (bands are symmetric). */
const GAP_BAND_HALF_POS = 25;
/** The outermost dot position, in % from either edge: the dot never touches the edge. */
export const GAP_EDGE_POS = 3;
export const GAP_CENTRE = 50;
/** Distance from the band edge to the saturated edge position, in % of the track. */
const GAP_OUTER_SPAN = GAP_CENTRE - GAP_BAND_HALF_POS - GAP_EDGE_POS;
/** Below this magnitude the gap reads as "same". */
const GAP_SAME_EPSILON = 0.005;
/** What gapWords returns for a gap below GAP_SAME_EPSILON. */
export const GAP_SAME_WORD = 'same';
/** What a gap bar shows when neither side has a flaw to compare. */
export const GAP_EMPTY_WORDS = 'No flaws yet';
/** The same for a Clock by game phase heatmap cell: shorter to fit the narrow cell. */
export const HEATMAP_EMPTY_WORDS = 'No flaws';
/** The axis caption under the bars: fewer flaws (better) sit left on every gap bar. */
export const GAP_AXIS_LABELS = ['better', 'worse'] as const;
/** Number formatting: at or above this magnitude one decimal, at or above the next none. */
const GAP_WORD_ONE_DP_FROM = 1;
const GAP_WORD_ZERO_DP_FROM = 10;

export type GapVerdict = 'better' | 'typical' | 'worse';

/**
 * View model of one you-vs-opponent cell (camelCase so the components never import
 * API types; the page adapts each payload bullet to it).
 */
export interface GapCell {
  /** you - opponents; null when neither side has a flaw to compare. */
  delta: number | null;
  zoneLo: number;
  zoneHi: number;
  /** False for an unviable family: no band, no verdict. */
  hasZone: boolean;
  /** The 99% CI on the gap excludes 0: only then may an out-of-band gap be coloured. */
  significant: boolean;
  youRate: number | null;
  oppRate: number | null;
  ciLow: number | null;
  ciHigh: number | null;
  pValue: number | null;
  youEvents: number;
  oppEvents: number;
}

/**
 * Position (0-100, % from the left) of a gap on the zero-centred track. Linear inside
 * the band (its half-width maps to GAP_BAND_HALF_POS), then saturating with 1 - e^-x
 * (x in band widths) so large gaps approach the edge without clipping. Bands are
 * symmetric; the max() over both sides only keeps an asymmetric band sane.
 */
export function gapPosition(delta: number, zoneLo: number, zoneHi: number): number {
  const s = Math.max(Math.abs(zoneLo), Math.abs(zoneHi));
  const a = Math.abs(delta);
  // Number line: fewer flaws (negative gap, better) is drawn to the left.
  const sign = delta < 0 ? -1 : 1;
  if (s === 0) {
    // A band collapsed onto zero has no scale: only a zero gap sits at the centre,
    // any other gap goes to the saturated edge on its side.
    return a === 0 ? GAP_CENTRE : GAP_CENTRE + sign * (GAP_BAND_HALF_POS + GAP_OUTER_SPAN);
  }
  let off: number;
  if (a <= s) {
    off = (GAP_BAND_HALF_POS * a) / s;
  } else {
    // A zero-width band (hi === lo) falls back to s for the saturation width.
    const width = zoneHi - zoneLo > 0 ? zoneHi - zoneLo : s;
    off = GAP_BAND_HALF_POS + GAP_OUTER_SPAN * (1 - Math.exp(-(a - s) / width));
  }
  return GAP_CENTRE + sign * off;
}

/** Lower is better for every flaw metric. */
export function gapVerdict(delta: number, zoneLo: number, zoneHi: number): GapVerdict {
  if (delta < zoneLo) return 'better';
  if (delta > zoneHi) return 'worse';
  return 'typical';
}

/** The band verdict before the significance gate; null without a band or a gap. */
function rawVerdict(cell: GapCell): GapVerdict | null {
  if (!cell.hasZone || cell.delta === null) return null;
  return gapVerdict(cell.delta, cell.zoneLo, cell.zoneHi);
}

/**
 * The verdict a cell shows; null when it has none. An out-of-band gap that is not
 * significant reads 'typical': neutral dot and words. A zoneless cell has
 * no band to be outside of, so it is judged on significance alone: better or worse
 * when its 99% CI excludes 0, no verdict otherwise.
 */
export function effectiveVerdict(cell: GapCell): GapVerdict | null {
  // Defensive: all four shown tactic families have bands today, but a §5 refresh could drop one.
  if (!cell.hasZone && cell.delta !== null) {
    if (!cell.significant) return null;
    return cell.delta < 0 ? 'better' : 'worse';
  }
  const raw = rawVerdict(cell);
  if (raw === null || raw === 'typical') return raw;
  return cell.significant ? raw : 'typical';
}

/** True when the gap is outside the band but not significant: it could be chance. */
export function isChanceGap(cell: GapCell): boolean {
  const raw = rawVerdict(cell);
  return raw !== null && raw !== 'typical' && !cell.significant;
}

const VERDICT_SENTENCE: Record<GapVerdict, string> = {
  better: 'You are better than typical.',
  typical: 'You are typical.',
  worse: 'You are worse than typical.',
};

/**
 * The popover range line plus its verdict: the could-be-chance sentence for an out-of-band gap
 * that is not significant, else the better / typical / worse sentence, else the bare range
 * (no verdict). Shared by the generic gap popover and the facepalm range note.
 */
export function withGapVerdict(range: string, cell: GapCell): string {
  if (isChanceGap(cell)) return `${range} ${COPY_CHANCE}`;
  const verdict = effectiveVerdict(cell);
  return verdict === null ? range : `${range} ${VERDICT_SENTENCE[verdict]}`;
}

/**
 * Dot position of a cell. A zoneless cell has no benchmark band, so it is positioned
 * against an undrawn virtual band of half-width max(you, opponents): the dot shows the
 * gap relative to the larger rate.
 */
export function cellPosition(cell: GapCell): number {
  if (cell.delta === null) return GAP_CENTRE;
  if (cell.hasZone) return gapPosition(cell.delta, cell.zoneLo, cell.zoneHi);
  const half = Math.max(cell.youRate ?? 0, cell.oppRate ?? 0);
  return gapPosition(cell.delta, -half, half);
}

/** Left offset and width (in %) of the drawn benchmark band; null for a zoneless cell. */
export function bandRange(cell: GapCell): { leftPct: number; widthPct: number } | null {
  if (!cell.hasZone) return null;
  // zoneLo (fewer flaws, better) is on the left, zoneHi on the right.
  const leftPct = gapPosition(cell.zoneLo, cell.zoneLo, cell.zoneHi);
  const rightPct = gapPosition(cell.zoneHi, cell.zoneLo, cell.zoneHi);
  return { leftPct, widthPct: rightPct - leftPct };
}

/** 12.3 -> "12", 1.74 -> "1.7", 0.419 -> "0.42". */
export function formatGapNumber(value: number): string {
  const magnitude = Math.abs(value);
  if (magnitude >= GAP_WORD_ZERO_DP_FROM) return value.toFixed(0);
  if (magnitude >= GAP_WORD_ONE_DP_FROM) return value.toFixed(1);
  return value.toFixed(2);
}

/** "1.7 fewer", "0.42 more" or "same". */
export function gapWords(delta: number): string {
  if (Math.abs(delta) < GAP_SAME_EPSILON) return GAP_SAME_WORD;
  return `${formatGapNumber(Math.abs(delta))} ${delta < 0 ? 'fewer' : 'more'}`;
}

/**
 * Signed number for the popover footer, with a typographic minus: "−0.66", "+0.25".
 * Two decimals below 10 (so a CI bound of -1.0028 reads "−1.00", not "−1.0"), none above.
 */
export function formatSignedGap(value: number): string {
  const sign = value > 0 ? '+' : value < 0 ? '−' : '';
  const magnitude = Math.abs(value);
  return `${sign}${magnitude >= GAP_WORD_ZERO_DP_FROM ? magnitude.toFixed(0) : magnitude.toFixed(2)}`;
}

/** Dot and word colour: green better, red worse, blue for typical or no verdict. */
export function gapVerdictColor(verdict: GapVerdict | null): string {
  if (verdict === 'better') return ZONE_SUCCESS;
  if (verdict === 'worse') return ZONE_DANGER;
  return GAUGE_NEUTRAL;
}

export type GapHeatmapTint = 'better' | 'worse' | 'neutral';

/** The verdicts that tint a heatmap cell: a significant gap, in either direction. */
function isTintedVerdict(verdict: GapVerdict | null): verdict is 'better' | 'worse' {
  return verdict === 'better' || verdict === 'worse';
}

/** Clamp helper for the heatmap share. */
function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value));
}

/**
 * Tint strength share in [0, 1], read off the same position curve the GapBar dot uses
 * Banded cell: how far beyond the band edge the dot sits along the
 * saturating outer span, so a gap just outside the band is faint and a far one saturates.
 * Zoneless cell: its dot sits inside the virtual max-rate band, so the share is the gap
 * relative to the larger rate.
 */
function heatmapShare(cell: GapCell): number {
  const offset = Math.abs(cellPosition(cell) - GAP_CENTRE);
  if (cell.hasZone) return clamp01((offset - GAP_BAND_HALF_POS) / GAP_OUTER_SPAN);
  return clamp01(offset / GAP_BAND_HALF_POS);
}

/**
 * Background of one heatmap cell, coloured exactly like the gap bars:
 * only a cell with a better/worse effectiveVerdict is tinted, i.e. a banded cell whose gap
 * is outside the band AND significant, or a zoneless cell that is significant
 * Every other cell (inside the band, could-be-chance, null gap) is neutral with
 * percent 0. The tint percent rises from GAP_HEATMAP_TINT_MIN_PERCENT to
 * GAP_HEATMAP_TINT_MAX_PERCENT with the GapBar position beyond the band.
 */
export function gapHeatmapFill(cell: GapCell): {
  tint: GapHeatmapTint;
  background: string;
  percent: number;
} {
  const verdict = effectiveVerdict(cell);
  if (cell.delta === null || !isTintedVerdict(verdict)) {
    return { tint: 'neutral', background: GAP_HEATMAP_NEUTRAL_FILL, percent: 0 };
  }
  const percent = Math.round(
    GAP_HEATMAP_TINT_MIN_PERCENT +
      (GAP_HEATMAP_TINT_MAX_PERCENT - GAP_HEATMAP_TINT_MIN_PERCENT) * heatmapShare(cell),
  );
  return {
    tint: verdict,
    // The WDL tones, not gapVerdictColor: that one is lighter in the Chess Clock theme (it
    // colors text and dots on a card), too light behind this cell's text.
    background: `color-mix(in oklch, ${verdict === 'better' ? WDL_WIN : WDL_LOSS} ${percent}%, transparent)`,
    percent,
  };
}
