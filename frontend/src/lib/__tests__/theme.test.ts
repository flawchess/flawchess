/**
 * theme.ts — the two orientation colors (Phase 276 AC-3).
 *
 * Missed is the best-move green and allowed the Stockfish blue: exact on the arrows, a lighter
 * step for text and chips so they read on the dark cards. The arrow twins are rgba: oklch() does not reliably paint in the SVG
 * `fill` attribute.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  BEST_MOVE_ARROW,
  MOVE_QUALITY_BEST,
  STOCKFISH_ARROW_RGB,
  STOCKFISH_PRIMARY_ALPHA,
  TAC_ALLOWED,
  TAC_ALLOWED_ARROW,
  TAC_ALLOWED_BG,
  TAC_ALLOWED_BORDER,
  TAC_ALLOWED_LABEL,
  TAC_MISSED,
  TAC_MISSED_ARROW,
  TAC_MISSED_BG,
  TAC_MISSED_BORDER,
  TAC_MISSED_LABEL,
  TAC_MISSED_PAYOFF_ARROW,
} from '@/lib/theme';

const css = readFileSync(resolve(process.cwd(), 'src/index.css'), 'utf8');

/** `color` with its variables as the dark themes set them (the first declaration in index.css). */
function resolved(color: string): string {
  return color.replace(/var\((--[\w-]+)\)/g, (_, name: string) => new RegExp(`${name}: ([^;]+);`).exec(css)?.[1] ?? '');
}

/** Hue of an `oklch(L C H ...)` string. */
function oklchHue(color: string): number {
  const match = /^oklch\(\s*[\d.]+\s+[\d.]+\s+([\d.]+)/.exec(resolved(color));
  if (!match?.[1]) throw new Error('not an oklch color');
  return Number(match[1]);
}

/** r, g, b of an `rgb()` / `rgba()` string. */
function rgbChannels(color: string): [number, number, number] {
  const match = /^rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)/.exec(resolved(color));
  if (!match) throw new Error('not an rgb color');
  return [Number(match[1]), Number(match[2]), Number(match[3])];
}

describe('orientation colors', () => {
  it('the allowed arrow IS the Stockfish best-move arrow', () => {
    const stockfish = STOCKFISH_ARROW_RGB.split(',').map(Number);
    expect(rgbChannels(TAC_ALLOWED_ARROW)).toEqual(stockfish);
    // Not a look-alike: the same token.
    expect(TAC_ALLOWED_ARROW).toBe(BEST_MOVE_ARROW);
  });

  // Owner, 2026-12-06: the Stockfish blue is dim as text on the dark cards, so the chip
  // tier is a lighter blue; the arrow keeps the exact Stockfish blue.
  it('allowed text is a lighter blue than the Stockfish arrow, chip tokens on one color', () => {
    const [r, g, b] = rgbChannels(TAC_ALLOWED);
    const [sr, sg, sb] = STOCKFISH_ARROW_RGB.split(',').map(Number) as [number, number, number];
    expect(b).toBeGreaterThan(r);
    expect(b).toBeGreaterThan(g);
    expect(r).toBeGreaterThan(sr);
    expect(g).toBeGreaterThan(sg);
    expect(b).toBeGreaterThanOrEqual(sb);
    expect(rgbChannels(TAC_ALLOWED_BG)).toEqual([r, g, b]);
    expect(rgbChannels(TAC_ALLOWED_BORDER)).toEqual([r, g, b]);
  });

  it('missed is the best-move green: chip tokens and depth label on its hue', () => {
    const hue = oklchHue(MOVE_QUALITY_BEST);
    for (const token of [TAC_MISSED, TAC_MISSED_BG, TAC_MISSED_BORDER, TAC_MISSED_LABEL]) {
      expect(oklchHue(token)).toBe(hue);
    }
  });

  it('the Best-line arrow is a translucent MOVE_QUALITY_BEST at the Stockfish arrow alpha', () => {
    // oklch(0.40 0.17 145) renders as rgb(0, 92, 0) in sRGB (read off a canvas in Chrome).
    expect(MOVE_QUALITY_BEST).toBe('oklch(0.40 0.17 145)');
    expect(TAC_MISSED_ARROW).toBe(`rgba(0, 92, 0, ${STOCKFISH_PRIMARY_ALPHA})`);
    expect(BEST_MOVE_ARROW).toBe(`rgba(${STOCKFISH_ARROW_RGB}, ${STOCKFISH_PRIMARY_ALPHA})`);
  });

  it('the allowed depth label is a blue', () => {
    const hue = oklchHue(TAC_ALLOWED_LABEL);
    expect(hue).toBeGreaterThanOrEqual(250);
    expect(hue).toBeLessThanOrEqual(270);
  });

  it('the chip backgrounds end in "/ 0.15)" so the hover helper can raise the alpha', () => {
    expect(TAC_MISSED_BG.endsWith('/ 0.15)')).toBe(true);
    expect(TAC_ALLOWED_BG.endsWith('/ 0.15)')).toBe(true);
  });

  it('arrow tokens are rgba and green-dominant for missed', () => {
    for (const arrow of [TAC_MISSED_ARROW, TAC_MISSED_PAYOFF_ARROW, TAC_ALLOWED_ARROW]) {
      expect(arrow.startsWith('rgba(')).toBe(true);
    }
    const [r, g, b] = rgbChannels(TAC_MISSED_ARROW);
    expect(g).toBeGreaterThan(r);
    expect(g).toBeGreaterThan(b);
    expect(rgbChannels(TAC_MISSED_PAYOFF_ARROW)).toEqual([r, g, b]);
  });
});
