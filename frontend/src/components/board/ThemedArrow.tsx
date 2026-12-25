import type { CSSProperties, ReactElement } from 'react';
import type { ArrowLook } from './arrowLooks';
import { BeamArrow, type BeamArrowProps } from './BeamArrow';

/**
 * The board arrows of the themes. Each look is drawn along the x axis, from the middle of the start
 * square at 0 to the tip at `length`, and turned into place. Whatever the look, the arrow's own color
 * fills most of it, because the color says what the arrow means (engine, best move, blunder), and
 * `shaftHalf` stays half the shaft's width, because the width does too. The shades are the `.arrow-*` rules in
 * index.css. No filters and few paths: the engines redraw arrows many times a second.
 */
export type ThemedArrowProps = BeamArrowProps;

const RAD_TO_DEG = 180 / Math.PI;

type Point = readonly [number, number];

interface LookProps {
  length: number;
  half: number;
  headHalf: number;
  headLen: number;
  isTwoColor: boolean;
  simple: boolean;
}

// ---- Chess Clock: the direction indicator of a digital clock, a row of LCD cells that point the way.
/** Length of a cell and the gap after it, in shaft half-widths, and their smallest size in pixels. */
const CELL_SCALE = 1.7;
const MIN_CELL_PX = 3;
const GAP_SCALE = 0.42;
const MIN_GAP_PX = 1.2;
/** How far a cell's front stands out, in shaft half-widths. */
const CELL_POINT = 0.95;

function LcdArrow({ length, half, headHalf, headLen, isTwoColor }: LookProps): ReactElement {
  const point = half * CELL_POINT;
  const gap = Math.max(half * GAP_SCALE, MIN_GAP_PX);
  const headBase = length - headLen;
  const wanted = Math.max(half * CELL_SCALE, MIN_CELL_PX) + gap;
  const count = Math.max(1, Math.round(headBase / wanted));
  const pitch = headBase / count;
  const cells = Array.from({ length: count }, (_, i) => {
    const from = i * pitch;
    const to = from + pitch - gap;
    return `M${from},${-half}L${to},${-half}L${to + point},0L${to},${half}L${from},${half}L${from + point},0Z`;
  });
  const head = `M${headBase},${-headHalf}L${length},0L${headBase},${headHalf}L${headBase + point},0Z`;
  const lit = isTwoColor ? cells.filter((_, i) => i % 2 === 0) : cells;
  return (
    <>
      <path d={[...cells, head].join('')} className="arrow-casing" />
      <path d={[...lit, head].join('')} className="arrow-fill" />
      {isTwoColor && <path d={cells.filter((_, i) => i % 2 === 1).join('')} className="arrow-fill-second" />}
    </>
  );
}

// ---- Steampunk Library: the hand of a tower clock, enamel in a brass rim, on a toothed hub.
const HUB_SCALE = 2.3;
const HUB_TEETH = 10;
const HUB_TOOTH = 0.2;
const HUB_HOLE = 0.5;

/** A toothed ring around 0. The hole lets the moving piece show through. */
function hubPath(radius: number): string {
  const steps = HUB_TEETH * 4;
  const teeth = Array.from({ length: steps }, (_, i) => {
    const angle = ((i + 0.5) / steps) * 2 * Math.PI;
    const r = radius * (i % 4 < 2 ? 1 : 1 - HUB_TOOTH);
    return `${r * Math.cos(angle)},${r * Math.sin(angle)}`;
  });
  const hole = radius * HUB_HOLE;
  return `M${teeth.join('L')}ZM${hole},0A${hole},${hole} 0 1 0 ${-hole},0A${hole},${hole} 0 1 0 ${hole},0Z`;
}

/** The spade starts this much before a plain arrow's head, or it looks blunt on a diagonal. */
const SPADE_STRETCH = 1.35;

/** The hand: a shaft that widens a little, a collar, and a spade with a pierced heart. */
function handPath(length: number, half: number, headHalf: number, headLen: number, from: number): string {
  const head = headLen * SPADE_STRETCH;
  const base = length - head;
  const slim = half * 0.72;
  const collar = Math.max(from, base - half * 1.4);
  const collarEnd = collar + half * 0.7;
  // Shoulder, then a hollow curve to a long point.
  const shoulder = [base - head * 0.02, base - head * 0.1, base + head * 0.2, base + head * 0.36, base + head * 0.42] as const;
  const eye = headHalf * 0.22;
  const eyeAt = base + head * 0.2;
  return [
    `M${from},${-slim}L${collar},${-half}V${-half * 1.5}H${collarEnd}V${-half}L${shoulder[0]},${-half}`,
    `C${shoulder[1]},${-headHalf * 0.5} ${shoulder[1]},${-headHalf} ${shoulder[2]},${-headHalf}`,
    `C${shoulder[3]},${-headHalf} ${shoulder[4]},${-headHalf * 0.24} ${length},0`,
    `C${shoulder[4]},${headHalf * 0.24} ${shoulder[3]},${headHalf} ${shoulder[2]},${headHalf}`,
    `C${shoulder[1]},${headHalf} ${shoulder[1]},${headHalf * 0.5} ${shoulder[0]},${half}`,
    `L${collarEnd},${half}V${half * 1.5}H${collar}V${half}L${from},${slim}Z`,
    `M${eyeAt + eye * 2.4},0Q${eyeAt},${-eye * 1.5} ${eyeAt - eye * 0.4},0Q${eyeAt},${eye * 1.5} ${eyeAt + eye * 2.4},0Z`,
  ].join('');
}

function ClockHandArrow({ length, half, headHalf, headLen, isTwoColor, simple }: LookProps): ReactElement {
  const hub = half * HUB_SCALE;
  const outline = hubPath(hub) + handPath(length, half, headHalf, headLen, hub * (1 - HUB_TOOTH));
  return (
    <>
      <path d={outline} className="arrow-casing" />
      <path d={outline} className="arrow-rim" />
      <path d={outline} fillRule="evenodd" className="arrow-fill" />
      {isTwoColor && <SecondColor from={hub} to={length - headLen} half={half} />}
      {!simple && <path d={`M${hub},${-half * 0.3}H${length - headLen * SPADE_STRETCH - half * 1.4}`} className="arrow-shine" />}
    </>
  );
}

// ---- Frozen Lake: a splinter of ice, cut in facets: light from above, shade below.
function IceArrow({ length, half, headHalf, headLen, isTwoColor, simple }: LookProps): ReactElement {
  const base = length - headLen;
  const tail = -half * 1.1;
  const barb = base - headLen * 0.1;
  // A little uneven, like something that broke off.
  const upper = [[tail, 0], [half * 0.9, -half * 1.12], [base * 0.42, -half * 0.86], [base, -half], [barb, -headHalf], [length, 0]] as const;
  const lower = [[tail, 0], [half * 1.7, half * 1.04], [base * 0.6, half * 0.88], [base, half], [barb, headHalf], [length, 0]] as const;
  const line = (points: ReadonlyArray<Point>): string => points.map(([x, y]) => `${x},${y}`).join('L');
  const outline = `M${line(upper)}L${line([...lower].reverse())}Z`;
  const ridge = base + headLen * 0.22;
  const cuts = [0.2, 0.5, 0.78].map((at, i) => {
    const x = base * at;
    const lean = half * (i % 2 === 0 ? 1.6 : -1.6);
    return `M${x},0L${x + lean},${i === 1 ? half * 0.88 : -half * 0.88}`;
  });
  return (
    <>
      <path d={outline} className="arrow-casing" />
      <path d={outline} className="arrow-rim" />
      <path d={outline} className="arrow-fill" />
      {isTwoColor && <SecondColor from={half} to={base} half={half} />}
      <path d={`M${line(upper)}Z`} className="arrow-lit" />
      <path d={`M${barb},${-headHalf}L${length},0L${ridge},0Z`} className="arrow-lit" />
      <path d={`M${barb},${headHalf}L${length},0L${ridge},0Z`} className="arrow-shade" />
      {!simple && <path d={`M${half * 0.6},0H${ridge}${cuts.join('')}`} className="arrow-shine" />}
    </>
  );
}

// ---- Zen Garden: one stroke of a wide brush, pressed down at the start, lifted into the tip.
/** The stroke's edges, in shaft half-widths at even steps along the shaft. */
const STROKE_UPPER = [1.5, 1.2, 0.9, 0.82, 0.98, 0.84, 1.04];
const STROKE_LOWER = [1.2, 1.34, 1.06, 0.8, 0.86, 1.02, 0.9];

/** A smooth line through points at equal distances. */
function smoothThrough(points: ReadonlyArray<Point>): string {
  return points.slice(1).map(([x, y], i) => {
    const [px, py] = points[i] ?? [x, y];
    const mid = (px + x) / 2;
    return `C${mid},${py} ${mid},${y} ${x},${y}`;
  }).join('');
}

function BrushArrow({ length, half, headHalf, headLen, isTwoColor, simple }: LookProps): ReactElement {
  const base = length - headLen;
  const from = half * 0.4;
  const edge = (widths: number[], side: 1 | -1): Point[] =>
    widths.map((w, i) => [from + ((base - from) * i) / (widths.length - 1), side * w * half]);
  const upper = edge(STROKE_UPPER, -1);
  const lower = edge(STROKE_LOWER, 1).reverse();
  const first: Point = upper[0] ?? [from, -half];
  const last: Point = lower[lower.length - 1] ?? [from, half];
  const outline = [
    `M${first[0]},${first[1]}${smoothThrough(upper)}`,
    // The barbs are two short flicks of the brush, the upper one a little longer.
    `Q${base - headLen * 0.02},${-headHalf * 0.7} ${base - headLen * 0.3},${-headHalf * 1.04}`,
    `Q${base + headLen * 0.34},${-headHalf * 0.78} ${length},0`,
    `Q${base + headLen * 0.3},${headHalf * 0.7} ${base - headLen * 0.18},${headHalf * 0.96}`,
    `Q${base + headLen * 0.04},${headHalf * 0.62} ${base},${lower[0]?.[1] ?? half}`,
    smoothThrough(lower),
    `C${last[0] - half * 1.1},${last[1] * 1.1} ${-half * 1.5},${half * 0.5} ${-half * 1.2},${-half * 0.35}`,
    `C${-half},${-half * 1.2} ${first[0] - half * 0.7},${first[1] * 1.12} ${first[0]},${first[1]}Z`,
  ].join('');
  const span = base - from;
  // Where the bristles ran dry, the paper shows through.
  const dry = [[0.3, 0.9, -0.58], [0.5, 1.02, -0.18], [0.38, 0.8, 0.22], [0.2, 0.62, 0.6], [0.7, 1, 0.6]]
    .map(([a = 0, b = 0, y = 0]) => `M${from + span * a},${y * half}L${from + span * b},${y * half * 0.9}`)
    .join('');
  return (
    <>
      <path d={outline} className="arrow-casing" />
      <path d={outline} className="arrow-fill" />
      {isTwoColor && <SecondColor from={half} to={base} half={half} />}
      {!simple && <path d={dry} strokeWidth={Math.max(half * 0.16, 0.7)} className="arrow-dry" />}
    </>
  );
}

// ---- FlawChess Valley: a fat arrow out of a comic, inked, with one hard shade below and a glint above.
function ComicArrow({ length, half, headHalf, headLen, isTwoColor, simple }: LookProps): ReactElement {
  const base = length - headLen;
  // Swept back, so that the head reads as one on a short diagonal too.
  const barb = base - headLen * 0.22;
  const tail = half * 0.78;
  const outline = `M0,${-tail}L${base},${-half}L${barb},${-headHalf}L${length},0L${barb},${headHalf}L${base},${half}L0,${tail}L${half * 0.7},0Z`;
  const shade = `M${half * 0.35},${tail * 0.5}L${base + headLen * 0.12},${half * 0.42}L${length},0L${barb},${headHalf}L${base},${half}L0,${tail}Z`;
  const glint = `M${half * 1.3},${-half * 0.42}H${base * 0.62}M${base * 0.62 + half * 1.3},${-half * 0.44}h0.01`;
  return (
    <>
      <path d={outline} className="arrow-casing" />
      <path d={outline} className="arrow-paper" />
      <path d={outline} className="arrow-fill" />
      {isTwoColor && <SecondColor from={half} to={base} half={half} />}
      <path d={shade} className="arrow-shade" />
      {!simple && <path d={glint} strokeWidth={Math.max(half * 0.3, 0.8)} className="arrow-shine" />}
    </>
  );
}

/** The second color of a two-source arrow: broad dashes along the shaft. */
const SECOND_DASH_SCALE = 1.8;
const SECOND_WIDTH_SCALE = 1.5;
function SecondColor({ from, to, half }: { from: number; to: number; half: number }): ReactElement {
  return (
    <path
      d={`M${from},0H${to}`}
      strokeWidth={half * SECOND_WIDTH_SCALE}
      strokeDasharray={half * SECOND_DASH_SCALE}
      className="arrow-second"
    />
  );
}

const LOOKS: Record<Exclude<ArrowLook, 'beam'>, (props: LookProps) => ReactElement> = {
  lcd: LcdArrow,
  'clock-hand': ClockHandArrow,
  ice: IceArrow,
  brush: BrushArrow,
  comic: ComicArrow,
};

export function ThemedArrow({ look, ...arrow }: ThemedArrowProps & { look: ArrowLook }): ReactElement {
  if (look === 'beam') return <BeamArrow {...arrow} />;
  const { x1, y1, x2, y2, shaftHalf, headHalf, headLen, color, hatchColor, opacity, simple = false, className, style } = arrow;
  const angle = Math.atan2(y2 - y1, x2 - x1) * RAD_TO_DEG;
  const Look = LOOKS[look];
  return (
    <g
      data-arrow={look}
      transform={`translate(${x1} ${y1}) rotate(${angle})`}
      opacity={opacity}
      className={className}
      style={{ '--arrow': color, '--arrow-second': hatchColor ?? color, '--arrow-line': simple ? 0.6 : 1, ...style } as CSSProperties}
    >
      <Look
        length={Math.hypot(x2 - x1, y2 - y1)}
        half={shaftHalf}
        headHalf={headHalf}
        headLen={headLen}
        isTwoColor={hatchColor !== undefined}
        simple={simple}
      />
    </g>
  );
}
