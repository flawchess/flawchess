/**
 * ModeBand: the picture across a drill's card on the Train landing, in the place where the Sparring card
 * wears its belt (`CardBelt`), so that the four cards are told apart at a glance (288 D-98). A strip of jigsaw
 * pieces with one that falls out for the puzzles, an evaluation that drops at a "??" for Blunder Check, a rook
 * that attacks a queen along a row of squares for Threat Check. Decoration only: unlike the belt it says
 * nothing about the player, and it is faded so that the card's buttons stay the most visible.
 *
 * The strip is drawn wider than any card and centred; the card clips its ends.
 */
import type { ReactElement } from 'react';
import { GlyphText } from '@/components/icons/GlyphText';
import {
  EVAL_BAR_BLACK,
  EVAL_BAR_WHITE,
  EVAL_CHART_LINE,
  JIGSAW_BAND,
  MODE_BAND_TONE_CLASS,
  THREAT_BAND,
  THREAT_CHECK_ARROW_KEY,
} from '@/lib/theme';
import { SEVERITY_GLYPH } from '@/lib/severityGlyph';
import { cn } from '@/lib/utils';

export type ModeBandKind = 'puzzles' | 'blunder-check' | 'threat-check';

/** The same height as the belt. */
const HEIGHT = 24;
/** Half the drawn width: more than half the widest card, 672px in one column. x runs from -HALF to HALF. */
const HALF = 360;
const OUTLINE = 1.25;

/** `count` numbers around 0, one apart: -2, -1, 0, 1, 2. */
function around(count: number): number[] {
  return Array.from({ length: 2 * count + 1 }, (_, i) => i - count);
}

const PIECE_WIDTH = 32;
const PIECES = around(Math.ceil(HALF / PIECE_WIDTH));
/** How far the gold piece has slipped out of its gap, and its tilt. */
const SLIPPED = 'translate(3 11) rotate(14 0 12)';

/** A piece with its left edge at x: a hollow on the left, a tab on the right. */
function piecePath(x: number): string {
  const right = x + PIECE_WIDTH;
  return (
    `M${x} 0V9C${x} 10.8 ${x + 1.8} 10.2 ${x + 3} 9.3C${x + 7.2} 6.6 ${x + 7.2} 17.4 ${x + 3} 14.7` +
    `C${x + 1.8} 13.8 ${x} 13.2 ${x} 15V${HEIGHT}H${right}V15C${right} 13.2 ${right + 1.8} 13.8 ${right + 3} 14.7` +
    `C${right + 7.2} 17.4 ${right + 7.2} 6.6 ${right + 3} 9.3C${right + 1.8} 10.2 ${right} 10.8 ${right} 9V0Z`
  );
}

function JigsawBand(): ReactElement {
  const middle = -PIECE_WIDTH / 2;
  return (
    <>
      {PIECES.filter((i) => i !== 0).map((i) => (
        <path
          key={i}
          d={piecePath(middle + i * PIECE_WIDTH)}
          fill={i % 2 === 0 ? JIGSAW_BAND.face : JIGSAW_BAND.faceAlt}
          stroke={JIGSAW_BAND.edge}
          strokeWidth={OUTLINE}
        />
      ))}
      <path
        d={piecePath(middle)}
        transform={SLIPPED}
        fill={JIGSAW_BAND.loose}
        stroke={JIGSAW_BAND.looseEdge}
        strokeWidth={OUTLINE}
        strokeLinejoin="round"
      />
    </>
  );
}

/** The evaluation line from the middle outwards, a point every EVAL_STEP: level before the blunder, low after it. */
const EVAL_STEP = 45;
const EVAL_BEFORE = [6, 8, 6, 9, 7, 10, 8, 9, 7];
const EVAL_AFTER = [18, 20, 18, 19, 17, 20, 19, 21, 19];
/** Half the width of the drop, hidden behind the badge. */
const DROP = 6;
const EVAL_LINE = [
  ...EVAL_BEFORE.map((y, i) => `${-DROP - i * EVAL_STEP} ${y}`).reverse(),
  ...EVAL_AFTER.map((y, i) => `${DROP + i * EVAL_STEP} ${y}`),
].join(' ');
const BADGE_RADIUS = 14;

function EvalDropBand(): ReactElement {
  const glyph = SEVERITY_GLYPH.blunder;
  return (
    <>
      <rect x={-HALF} width={2 * HALF} height={HEIGHT} fill={EVAL_BAR_BLACK} />
      <polygon points={`${-HALF} ${HEIGHT} ${EVAL_LINE} ${HALF} ${HEIGHT}`} fill={EVAL_BAR_WHITE} />
      <polyline points={EVAL_LINE} fill="none" stroke={EVAL_CHART_LINE} strokeWidth={OUTLINE} />
      {/* White's side is as light as the card in the light themes: the line closes the band. */}
      <line x1={-HALF} x2={HALF} y1={HEIGHT} y2={HEIGHT} stroke={EVAL_CHART_LINE} strokeWidth={OUTLINE} />
      <circle cy={HEIGHT / 2} r={BADGE_RADIUS} fill={glyph.color} stroke="white" strokeWidth={OUTLINE} />
      <GlyphText glyph={glyph} x={0} y={HEIGHT / 2 + 0.5} />
    </>
  );
}

const SQUARES = around(Math.ceil(HALF / HEIGHT));
/** The squares of the two pieces, counted from the middle. */
const QUEEN_SQUARE = -3;
const ROOK_SQUARE = 3;
/** The arrow from the rook to the edge of the queen's square. */
const ARROW = 'M58 10.5H-44V5L-59 12-44 19V13.5H58Z';
// Pieces drawn for this size, in a 24px square: board pieces have too much detail for it.
const ROOK = 'M6.5 4.5H9.5V6.5H10.8V4.5H13.2V6.5H14.5V4.5H17.5V9L15.5 10.5V16L17.5 17.5V20.5H6.5V17.5L8.5 16V10.5L6.5 9Z';
const QUEEN = 'M4 7 8.6 10.8 12 4 15.4 10.8 20 7 17.6 16V20.5H6.4V16Z';

function RankBand(): ReactElement {
  const piece = { strokeWidth: OUTLINE, strokeLinejoin: 'round' as const };
  const at = (square: number): number => square * HEIGHT - HEIGHT / 2;
  return (
    <>
      {SQUARES.map((i) => (
        <rect
          key={i}
          x={at(i)}
          width={HEIGHT}
          height={HEIGHT}
          fill={i % 2 === 0 ? THREAT_BAND.light : THREAT_BAND.dark}
          shapeRendering="crispEdges"
        />
      ))}
      <path d={ARROW} fill={THREAT_CHECK_ARROW_KEY} />
      <path
        d={QUEEN}
        transform={`translate(${at(QUEEN_SQUARE)} 0)`}
        fill={THREAT_BAND.blackPiece}
        stroke={THREAT_BAND.whitePiece}
        {...piece}
      />
      <path
        d={ROOK}
        transform={`translate(${at(ROOK_SQUARE)} 0)`}
        fill={THREAT_BAND.whitePiece}
        stroke={THREAT_BAND.blackPiece}
        {...piece}
      />
    </>
  );
}

const BANDS: Record<ModeBandKind, () => ReactElement> = {
  puzzles: JigsawBand,
  'blunder-check': EvalDropBand,
  'threat-check': RankBand,
};

export function ModeBand({ kind }: { kind: ModeBandKind }): ReactElement {
  const Picture = BANDS[kind];
  return (
    <div
      className="pointer-events-none relative mb-2 h-6 w-full overflow-x-clip"
      aria-hidden="true"
      data-testid={`train-mode-band-${kind}`}
    >
      <svg
        viewBox={`${-HALF} 0 ${2 * HALF} ${HEIGHT}`}
        width={2 * HALF}
        height={HEIGHT}
        className={cn('absolute top-0 left-1/2 max-w-none -translate-x-1/2 overflow-visible', MODE_BAND_TONE_CLASS)}
      >
        <Picture />
      </svg>
    </div>
  );
}
