/**
 * The sand in the Steampunk Library theme's hourglass, grain by grain, and the works that turn the glass.
 *
 * Resting sand is a grid of cells inside the glass (a falling-sand automaton): a grain moves to a free
 * cell below, else beside that one, so heaps, craters and slides come by themselves. Gravity has a
 * direction in the glass's own frame, so the sand also slides while the glass is turned. Grains that
 * fall through the neck are free particles with real acceleration until they hit the heap.
 *
 * Pure logic, no DOM: `components/theme/Hourglass.tsx` draws it. The glass has the same shape as in
 * `scripts/gen_old_library_theme_art.py` (`_glass`).
 */

/** Cells per unit of the drawing; about two per CSS pixel at the largest size. */
const CELLS_PER_UNIT = 190;
export const SAND_COLS = 118;
export const SAND_ROWS = 242;
const HALF_ROWS = SAND_ROWS / 2;
const CENTER_X = SAND_COLS / 2;
const BULB = 0.3;
const NECK = 0.014;
/** Where the bulb reaches its full width, as a share of its height. */
const SHOULDER = 0.8;
/** How high the sand stands in a full bulb. */
const FULL_LEVEL = 0.6;
/** Share of the sand that has run through when the theme opens. */
const START_RUN = 0.35;

const RUN_SECONDS = 60;
const REST_SECONDS = 1.8;
const TURN_SECONDS = 3.6;
/** The glass counts as empty when no grain came through the neck for this long. */
const DRY_SECONDS = 1;

const TICKS_PER_SECOND = 120;
/** Cells per second squared: a third of a second from the neck to the floor. */
const FALL_ACCELERATION = 2100;
/** Grains of the stream that are only drawn, per real one: a real one alone looks like dripping. */
const LOOSE_GRAINS = 2;
/** How often a grain slides down a slope of one in two: without it, heaps stand at 45 degrees. */
const SHALLOW_SLIDE = 0.35;
/** Below this share of gravity along the axis, the neck is closed: the glass lies on its side. */
const NECK_OPEN = 0.3;
const MAX_STEP_SECONDS = 0.1;
/** Sand is looked at only for this many ticks after something moved near it: most of it lies still. */
const AWAKE_TICKS = 8;

export const SHADES = 7;
export const LIGHT_LEVELS = 8;

const { abs, ceil, floor, max, min } = Math;

/** The eight neighbors, clockwise from the right (y grows downward). */
const DX = [1, 1, 0, -1, -1, -1, 0, 1] as const;
const DY = [0, 1, 1, 1, 0, -1, -1, -1] as const;

/** Half the width of the glass at a row, in cells. */
export function glassHalfWidth(row: number): number {
  const s = min(1, abs(row + 0.5 - HALF_ROWS) / HALF_ROWS / SHOULDER);
  return (NECK + (BULB - NECK) * s * s * (3 - 2 * s)) * CELLS_PER_UNIT;
}

export interface FallingGrain {
  x: number;
  y: number;
  /** Where it was drawn last: it is drawn as a streak from there. */
  fromX: number;
  fromY: number;
  vx: number;
  vy: number;
  shade: number;
  loose: boolean;
}

type Phase = 'run' | 'rest' | 'turn';

export class HourglassSand {
  /** 0 is empty, else the grain's shade (1 to SHADES). */
  readonly cells = new Uint8Array(SAND_COLS * SAND_ROWS);
  readonly inside = new Uint8Array(SAND_COLS * SAND_ROWS);
  /** How much light a cell gets for its place in the round glass, 0 to LIGHT_LEVELS - 1. */
  readonly light = new Uint8Array(SAND_COLS * SAND_ROWS);
  falling: FallingGrain[] = [];
  /** How far the glass is turned, in radians clockwise, 0 to pi. */
  angle = 0;
  phase: Phase = 'run';
  readonly total: number;

  private readonly moved = new Uint8Array(SAND_COLS * SAND_ROWS);
  /** Per row: the ticks its sand stays awake, and the columns between the glass walls. */
  private readonly awake = new Uint8Array(SAND_ROWS).fill(AWAKE_TICKS);
  private readonly firstCol = new Uint8Array(SAND_ROWS);
  private readonly random: () => number;
  private tick = 0;
  private tickDebt = 0;
  private flowDebt = 0;
  private phaseSeconds = 0;
  private drySeconds = 0;

  constructor(random: () => number = Math.random) {
    this.random = random;
    const upper: number[] = [];
    const lower: number[] = [];
    let full = 0;
    for (let row = 0; row < SAND_ROWS; row++) {
      const half = glassHalfWidth(row);
      for (let col = 0; col < SAND_COLS; col++) {
        const u = (col + 0.5 - CENTER_X) / half;
        if (abs(u) >= 1) continue;
        const cell = row * SAND_COLS + col;
        if (this.inside[cell - 1] !== 1 || col === 0) this.firstCol[row] = col;
        this.inside[cell] = 1;
        const lit = 0.3 + 0.7 * Math.sqrt(max(0, 1 - ((u + 0.25) / 1.25) ** 2));
        this.light[cell] = min(LIGHT_LEVELS - 1, floor(lit * LIGHT_LEVELS));
        (row < HALF_ROWS ? upper : lower).push(cell);
        if (row < HALF_ROWS && HALF_ROWS - row <= FULL_LEVEL * HALF_ROWS) full += 1;
      }
    }
    this.total = full;
    // A crater above, a heap below.
    const run = Math.round(full * START_RUN);
    this.fill(upper, full - run, (row, away) => HALF_ROWS - row - 0.4 * away);
    this.fill(lower, run, (row, away) => SAND_ROWS - row + 0.5 * away);
  }

  private fill(cells: number[], count: number, height: (row: number, away: number) => number): void {
    const rank = (cell: number): number =>
      height(floor(cell / SAND_COLS), abs((cell % SAND_COLS) + 0.5 - CENTER_X));
    cells.sort((a, b) => rank(a) - rank(b));
    for (const cell of cells.slice(0, count)) this.cells[cell] = this.anyShade();
  }

  private anyShade(): number {
    return 1 + floor(this.random() * SHADES);
  }

  /** Grains in the grid and in the air; never changes. */
  countGrains(): number {
    let count = this.falling.filter((grain) => !grain.loose).length;
    for (const cell of this.cells) if (cell !== 0) count += 1;
    return count;
  }

  /** Moves everything on by `seconds`. */
  advance(seconds: number): void {
    const dt = min(seconds, MAX_STEP_SECONDS);
    this.phaseSeconds += dt;
    if (this.phase === 'turn') {
      this.turn();
      this.awake.fill(AWAKE_TICKS);
    }
    const gx = Math.sin(this.angle);
    const gy = Math.cos(this.angle);
    this.tickDebt += dt * TICKS_PER_SECOND;
    for (; this.tickDebt >= 1; this.tickDebt -= 1) this.slide(gx, gy);
    this.fall(dt, gx, gy);
    this.pour(dt, gy);
    if (this.phase === 'run' && this.drySeconds > DRY_SECONDS && this.falling.length === 0) this.enter('rest');
    if (this.phase === 'rest' && this.phaseSeconds > REST_SECONDS) this.enter('turn');
  }

  private enter(phase: Phase): void {
    this.phase = phase;
    this.phaseSeconds = 0;
    this.drySeconds = 0;
  }

  private turn(): void {
    const t = min(1, this.phaseSeconds / TURN_SECONDS);
    this.angle = Math.PI * t * t * t * (t * (6 * t - 15) + 10);
    if (t < 1) return;
    // Upside down is upright again: turn the content instead, and start over at 0.
    this.cells.reverse();
    for (const grain of this.falling) {
      grain.x = grain.fromX = SAND_COLS - grain.x;
      grain.y = grain.fromY = SAND_ROWS - grain.y;
      grain.vx = -grain.vx;
      grain.vy = -grain.vy;
    }
    this.angle = 0;
    this.enter('run');
  }

  /** One step of the resting sand. Cells nearest to the ground go first, so that a column falls as one. */
  private slide(gx: number, gy: number): void {
    this.tick = (this.tick % 255) + 1;
    const sector = (Math.atan2(gy, gx) / (Math.PI / 4) + 8) % 8;
    const main = floor(sector);
    const between = sector - main;
    const upward = gy >= 0;
    const leftward = abs(gx) > 0.3 ? gx > 0 : this.tick % 2 === 0;
    for (let i = 0; i < SAND_ROWS; i++) {
      const row = upward ? SAND_ROWS - 1 - i : i;
      if (this.awake[row] === 0) continue;
      this.awake[row]! -= 1;
      for (let j = this.firstCol[row]!; j < SAND_COLS - this.firstCol[row]!; j++) {
        const col = leftward ? SAND_COLS - 1 - j : j;
        const cell = row * SAND_COLS + col;
        if (this.cells[cell] === 0 || this.moved[cell] === this.tick) continue;
        const down = between > 0 && this.random() < between ? main + 1 : main;
        this.slideGrain(cell, row, down);
      }
    }
  }

  private slideGrain(cell: number, row: number, down: number): void {
    const side = this.random() < 0.5 ? 1 : 7;
    if (this.moveTo(cell, this.neighbor(cell, row, down))) return;
    if (this.slideTo(cell, row, down, side) || this.slideTo(cell, row, down, 8 - side)) return;
    if (this.random() >= SHALLOW_SLIDE) return;
    const beside = this.neighbor(cell, row, down + 2 * side);
    if (beside < 0 || this.cells[beside] !== 0) return;
    this.moveTo(cell, this.neighbor(beside, floor(beside / SAND_COLS), down + side));
  }

  /**
   * A grain slides aside only where none can fall in from straight above. So a gap in the sand rises to
   * the surface, and the upper bulb gets its crater; else the sand would sink along the glass first.
   */
  private slideTo(cell: number, row: number, down: number, side: number): boolean {
    const target = this.neighbor(cell, row, down + side);
    if (target < 0) return false;
    const above = this.neighbor(target, floor(target / SAND_COLS), down + 4);
    return (above < 0 || this.cells[above] === 0) && this.moveTo(cell, target);
  }

  /** The cell in a direction, or -1 at the glass. The neck is closed for sliding grains. */
  private neighbor(cell: number, row: number, direction: number): number {
    const dy = DY[direction % 8]!;
    const nextRow = row + dy;
    if (nextRow < 0 || nextRow >= SAND_ROWS || nextRow < HALF_ROWS !== row < HALF_ROWS) return -1;
    const next = cell + dy * SAND_COLS + DX[direction % 8]!;
    return this.inside[next] === 1 ? next : -1;
  }

  private moveTo(from: number, to: number): boolean {
    if (to < 0 || this.cells[to] !== 0) return false;
    this.cells[to] = this.cells[from]!;
    this.cells[from] = 0;
    this.moved[to] = this.tick;
    this.wake(floor(from / SAND_COLS));
    return true;
  }

  /** A cell in this row was freed or filled: the sand around it may move now. */
  private wake(row: number): void {
    this.awake.fill(AWAKE_TICKS, max(0, row - 2), min(SAND_ROWS, row + 3));
  }

  /** Lets grains through the neck, at the rate that empties the glass in RUN_SECONDS. */
  private pour(dt: number, gy: number): void {
    if (abs(gy) < NECK_OPEN) return;
    const down = gy > 0 ? 1 : -1;
    const source = down > 0 ? HALF_ROWS - 1 : HALF_ROWS;
    this.flowDebt += (dt * this.total) / RUN_SECONDS;
    this.drySeconds += dt;
    for (; this.flowDebt >= 1; this.flowDebt -= 1) {
      const cell = this.grainInRow(source);
      if (cell < 0) continue;
      const shade = this.cells[cell]!;
      this.cells[cell] = 0;
      this.wake(source);
      this.drySeconds = 0;
      this.drop(source + down, shade, false);
      for (let i = 0; i < LOOSE_GRAINS; i++) this.drop(source + down, this.anyShade(), true);
    }
  }

  private grainInRow(row: number): number {
    const reach = ceil(glassHalfWidth(row));
    const width = 2 * reach;
    const offset = floor(this.random() * width);
    for (let i = 0; i < width; i++) {
      const cell = row * SAND_COLS + CENTER_X - reach + ((offset + i) % width);
      if (this.cells[cell] !== 0) return cell;
    }
    return -1;
  }

  private drop(row: number, shade: number, loose: boolean): void {
    const x = CENTER_X + (this.random() - 0.5) * 2.4;
    // Loose grains start a little later on their way, so that the stream has no beat.
    const y = row + 0.5;
    const vy = (loose ? this.random() * 60 : 20) * (row >= HALF_ROWS ? 1 : -1);
    this.falling.push({ x, y, fromX: x, fromY: y, vx: (this.random() - 0.5) * 7, vy, shade, loose });
  }

  private fall(dt: number, gx: number, gy: number): void {
    this.falling = this.falling.filter((grain) => {
      grain.vx += gx * FALL_ACCELERATION * dt;
      grain.vy += gy * FALL_ACCELERATION * dt;
      const steps = max(1, ceil(max(abs(grain.vx), abs(grain.vy)) * dt));
      for (let i = 0; i < steps; i++) {
        const x = grain.x + (grain.vx * dt) / steps;
        const y = grain.y + (grain.vy * dt) / steps;
        if (!this.isFree(x, y)) return this.land(grain);
        grain.x = x;
        grain.y = y;
      }
      return true;
    });
  }

  private isFree(x: number, y: number): boolean {
    if (x < 0 || y < 0 || x >= SAND_COLS || y >= SAND_ROWS) return false;
    const cell = floor(y) * SAND_COLS + floor(x);
    return this.inside[cell] === 1 && this.cells[cell] === 0;
  }

  /** A grain has hit something. Returns whether it stays in the air. */
  private land(grain: FallingGrain): boolean {
    if (grain.loose) {
      // Some bounce off the heap once, the others are gone among the rest.
      if (grain.shade === 0 || this.random() > 0.3) return false;
      grain.shade = 0;
      grain.vx = (this.random() - 0.5) * 70;
      grain.vy *= -0.12 - 0.1 * this.random();
      return true;
    }
    this.settle(floor(grain.x), floor(grain.y), grain.shade);
    return false;
  }

  /** Puts a grain into the free cell nearest to a place: no grain is ever lost. */
  private settle(col: number, row: number, shade: number): void {
    for (let reach = 0; reach < SAND_ROWS; reach++) {
      for (let y = row - reach; y <= row + reach; y++) {
        for (let x = col - reach; x <= col + reach; x++) {
          if (max(abs(x - col), abs(y - row)) !== reach || !this.isFree(x, y)) continue;
          this.cells[y * SAND_COLS + x] = shade;
          this.wake(y);
          return;
        }
      }
    }
  }
}
