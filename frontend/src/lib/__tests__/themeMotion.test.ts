/** The motion beside the page (ThemeMotion.tsx) is all CSS, so its rules are checked in index.css. */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(resolve(process.cwd(), 'src/index.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const COMPOSITED = ['opacity', 'transform', 'translate', 'rotate', 'animation-timing-function'];

function keyframes(name: string): string {
  const start = css.indexOf(`@keyframes ${name} {`);
  expect(start, name).toBeGreaterThan(-1);
  const end = css.indexOf('\n}', start);
  const oneLine = css.slice(start, css.indexOf('\n', start));
  return oneLine.endsWith('}') ? oneLine : css.slice(start, end);
}

describe('theme motion', () => {
  it.each(['motion-drift', 'motion-sway', 'candle-flicker', 'candle-glow', 'candle-flame', 'candle-core', 'leaf-fall', 'leaf-turn', 'crane-flight', 'crane-flight-back', 'crane-wings', 'turn-white', 'turn-black', 'clock-hand', 'globe-swirl', 'scroll-sway', 'lantern-glow', 'lantern-flame', 'balloon-drift', 'balloon-bob', 'ziggy-flight', 'ziggy-buzz', 'coco-swing', 'blink'])(
    '%s runs without repainting the page',
    (name) => {
      const properties = [...keyframes(name).matchAll(/[{;]\s*([a-z-]+):/g)].map((match) => match[1]);
      expect(properties.length).toBeGreaterThan(0);
      expect(properties.filter((property) => !COMPOSITED.includes(property!))).toEqual([]);
    },
  );

  // The clock's hand stood still: :is() cannot hold pseudo-elements, and the browser drops the whole rule.
  it('has no pseudo-element inside :is() or :where()', () => {
    expect(css.match(/:(?:is|where)\([^)]*::[^)]*\)/g)).toBeNull();
  });

  // Leaves stopped in mid-air: their landing was measured in the window, which shows more or less of the picture.
  it('lands the leaves at a place in the garden picture, on its gravel', () => {
    expect(keyframes('leaf-fall')).not.toContain('cqh');
    const grounds = [...css.matchAll(/--ground: ([^;]+);/g)].map(([, value]) => value!);
    expect(grounds).toHaveLength(3);
    for (const ground of grounds) {
      expect(ground).toMatch(/^0\.\d+$/);
      expect(Number(ground)).toBeGreaterThanOrEqual(0.8);
    }
  });

  // On a short window the scroll hung over the writing table: its size followed the window's width only.
  it('sizes the scroll and the table of the Zen Garden alike, and by the height of the window too', () => {
    expect(css).toMatch(/--room: calc\(\(100vh/);
    expect(css).toMatch(/--still-life: clamp\(min\(165px, var\(--room\)\), [^;]+, min\(300px, var\(--room\)\)\);/);
    expect(css).toContain('.theme-corner { --corner: var(--still-life); }');
  });

  // The numbers in index.css repeat a box of the art script. If one of them moves, the closed eyes sit beside the open ones.
  it('lays the closed eyes of Vix and Hilda exactly over the open ones', () => {
    const script = readFileSync(resolve(process.cwd(), '../scripts/gen_flawchess_valley_theme_art.py'), 'utf8');
    const pad = Number(/BLINK_PAD_PX = (\d+)/.exec(script)?.[1]);
    const master = 1024;
    for (const [name, side] of [['vix', 'left'], ['hilda', 'right']] as const) {
      const box = new RegExp(`"${name}": \\((\\d+), (\\d+), (\\d+), (\\d+)\\)`).exec(script)?.slice(1).map(Number) ?? [];
      const [x0, y0, x1, y1] = [box[0]! - pad, box[1]! - pad, box[2]! + pad, box[3]! + pad];
      const end = css.indexOf(`flawchess-valley/${name}-blink.webp`);
      const rule = css.slice(css.lastIndexOf('{', end), end);
      const share = (property: string): number => Number(new RegExp(`\\b${property}: calc\\(var\\(--corner\\) \\* ([\\d.]+)\\)`).exec(rule)?.[1]);
      expect(share(side), name).toBeCloseTo((side === 'left' ? x0 : master - x1) / master, 3);
      expect(share('bottom'), name).toBeCloseTo((master - y1) / master, 3);
      expect(share('width'), name).toBeCloseTo((x1 - x0) / master, 3);
      expect(share('height'), name).toBeCloseTo((y1 - y0) / master, 3);
    }
  });

  it('only the flame and its light flicker: candle and hourglass stand in a layer that does not', () => {
    const still = [...css.matchAll(/([^{}]+)\{[^{}]*old-library\/(?:candle|hourglass)\.svg[^{}]*\}/g)];
    expect(still.map(([, selector]) => selector!.trim())).toEqual(['body::after']);
    const flickering = [...css.matchAll(/([^{}]+)\{[^{}]*animation: candle-[^{}]*\}/g)].map(([, selector]) => selector!.trim());
    expect(flickering.length).toBeGreaterThan(0);
    expect(flickering.filter((selector) => !/^\.theme-(corner|motion)/.test(selector))).toEqual([]);
  });
});
