import { useId, type CSSProperties, type ReactElement } from 'react';

/** Where an arrow goes and how thick it is, in pixels. */
interface ArrowShape {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  shaftHalf: number;
  headHalf: number;
  headLen: number;
}

export interface BeamArrowProps extends ArrowShape {
  color: string;
  /** Second color of a two-source arrow: the rim alternates between both. */
  hatchColor?: string;
  opacity: number;
  /** Mini boards: a narrower glow. */
  simple?: boolean;
  className?: string;
  style?: CSSProperties;
}

const RAD_TO_DEG = 180 / Math.PI;
/** The round source of the beam, in shaft half-widths. */
const BULB_SCALE = 2;
/** Where the bulb has narrowed to the shaft: in bulb radii, and at most this share of the shaft. */
const NECK_SCALE = 1.9;
const MAX_NECK_SHARE = 0.6;
/** A beam is see-through already, so it takes less fading than a filled arrow. */
const OPACITY_BOOST = 1.25;
/** The rim's dash length on a two-color beam, in shaft half-widths. */
const RIM_DASH_SCALE = 1.6;

/** The outline along the x axis, from the bulb at 0 to the tip at `length`. */
function beamOutline(length: number, half: number, headHalf: number, headLen: number): string {
  const bulb = half * BULB_SCALE;
  const head = length - headLen;
  const neck = Math.min(bulb * NECK_SCALE, head * MAX_NECK_SHARE);
  const barb = head - headLen * 0.12;
  const waist = length - headLen * 0.5;
  return [
    `M${neck},${-half}L${head - headLen * 0.1},${-half}`,
    `Q${head},${-half} ${barb},${-headHalf}Q${waist},${-headHalf * 0.42} ${length},0`,
    `Q${waist},${headHalf * 0.42} ${barb},${headHalf}Q${head},${half} ${head - headLen * 0.1},${half}`,
    `L${neck},${half}C${neck * 0.65},${half} ${bulb * 0.95},${bulb} 0,${bulb}`,
    `A${bulb},${bulb} 0 0 1 0,${-bulb}C${bulb * 0.95},${-bulb} ${neck * 0.65},${-half} ${neck},${-half}Z`,
  ].join('');
}

/**
 * A board arrow in the Exile theme: a beam of void with a burning rim. The arrow's color is the
 * rim's color, so it keeps its meaning. The looks are the `.beam-*` rules in index.css. The glow
 * is stacked strokes, not a blur filter, because the engines redraw arrows many times a second.
 */
export function BeamArrow({
  x1, y1, x2, y2, shaftHalf, headHalf, headLen,
  color, hatchColor, opacity, simple = false, className, style,
}: BeamArrowProps): ReactElement {
  const length = Math.hypot(x2 - x1, y2 - y1);
  const angle = Math.atan2(y2 - y1, x2 - x1) * RAD_TO_DEG;
  const outline = beamOutline(length, shaftHalf, headHalf, headLen);
  const dash = shaftHalf * RIM_DASH_SCALE;
  // The void is thin in the bulb, which sits on the moving piece, and deep in the shaft.
  const voidId = `beam-void-${useId().replace(/[^a-zA-Z0-9]/g, '')}`;
  return (
    <g
      data-beam
      transform={`translate(${x1} ${y1}) rotate(${angle})`}
      opacity={Math.min(1, opacity * OPACITY_BOOST)}
      className={className}
      style={{ '--beam': color, '--beam-second': hatchColor ?? color, ...style } as CSSProperties}
    >
      <linearGradient id={voidId} gradientUnits="userSpaceOnUse" x1={shaftHalf} x2={shaftHalf * BULB_SCALE * NECK_SCALE}>
        <stop offset="0" className="beam-void-thin" />
        <stop offset="1" className="beam-void-deep" />
      </linearGradient>
      {!simple && <path d={outline} className="beam-aura" />}
      <path d={outline} fill={`url(#${voidId})`} />
      <path d={outline} className="beam-glow" />
      <path d={outline} className="beam-rim" />
      {hatchColor !== undefined && (
        <path d={outline} className="beam-rim beam-rim-second" strokeDasharray={dash} />
      )}
      <path d={outline} className="beam-core" />
    </g>
  );
}
