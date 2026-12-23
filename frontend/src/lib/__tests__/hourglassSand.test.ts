import { describe, expect, it } from 'vitest';
import { HourglassSand, SAND_COLS, SAND_ROWS } from '../hourglassSand';

const FRAME = 1 / 30;
const HALF = (SAND_COLS * SAND_ROWS) / 2;

/** Read once: in the test sandbox, every look at a global is slow. */
const { imul } = Math;

/** Mulberry32: the same run every time. */
function seeded(seed: number): () => number {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = imul(a ^ (a >>> 15), 1 | a);
    t = (t + imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function grainsAbove(sand: HourglassSand): number {
  return sand.cells.subarray(0, HALF).filter((cell) => cell !== 0).length;
}

/** Runs until `done`, and returns the seconds it took. */
function runUntil(sand: HourglassSand, done: () => boolean, limit = 120): number {
  let seconds = 0;
  for (; !done() && seconds < limit; seconds += FRAME) sand.advance(FRAME);
  return seconds;
}

/** First row of sand in a column, from the top or from another row down. */
function surface(sand: HourglassSand, col: number, from = 0): number {
  for (let row = from; row < SAND_ROWS; row++) if (sand.cells[row * SAND_COLS + col] !== 0) return row;
  return SAND_ROWS;
}

function grainsOutside(sand: HourglassSand): number {
  return sand.cells.filter((cell, i) => cell !== 0 && sand.inside[i] === 0).length;
}

describe('HourglassSand', () => {
  // One run for everything: it is a hundred seconds of simulated sand.
  it('runs empty into a flat heap, is turned, and runs again, without losing a grain', () => {
    const sand = new HourglassSand(seeded(1));
    expect(sand.countGrains()).toBe(sand.total);
    expect(grainsAbove(sand)).toBeGreaterThan(sand.total / 2);

    // Halfway, the upper bulb has a crater: the sand is lower in the middle than at the sides.
    const halfway = runUntil(sand, () => grainsAbove(sand) < sand.total * 0.3);
    const middle = surface(sand, SAND_COLS / 2);
    expect(surface(sand, SAND_COLS / 2 - 12)).toBeLessThan(middle);
    expect(surface(sand, SAND_COLS / 2 + 12)).toBeLessThan(middle);

    const first = halfway + runUntil(sand, () => sand.phase === 'rest');
    expect(first).toBeGreaterThan(30);
    expect(first).toBeLessThan(50);
    expect(grainsAbove(sand)).toBeLessThan(sand.total * 0.01);
    expect(sand.countGrains()).toBe(sand.total);

    // The heap is higher in the middle, and flatter than 45 degrees.
    const drop = surface(sand, SAND_COLS / 2 - 40, SAND_ROWS / 2) - surface(sand, SAND_COLS / 2, SAND_ROWS / 2);
    expect(drop).toBeGreaterThan(0);
    expect(drop).toBeLessThan(40);

    runUntil(sand, () => sand.phase === 'turn');
    let highest = 0;
    let outside = 0;
    runUntil(sand, () => {
      highest = Math.max(highest, sand.angle);
      outside = Math.max(outside, grainsOutside(sand));
      return sand.phase === 'run';
    });
    expect(outside).toBe(0);
    expect(highest).toBeGreaterThan(3);
    expect(sand.angle).toBe(0);
    // Upside down, nearly all of it is on top again.
    expect(grainsAbove(sand)).toBeGreaterThan(sand.total * 0.9);
    expect(sand.countGrains()).toBe(sand.total);

    const second = runUntil(sand, () => sand.phase === 'rest');
    expect(second).toBeGreaterThan(50);
    expect(second).toBeLessThan(70);
    expect(sand.countGrains()).toBe(sand.total);
    expect(grainsOutside(sand)).toBe(0);
  });
});
