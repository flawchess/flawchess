/**
 * Shared SVG overlay primitives for the analysis ChessBoard and the games-card
 * MiniBoard: a top-left depth-number label and a top-right
 * severity glyph badge. Kept in one place so both boards render identical marks.
 */

import { Gem, BookOpen, Check } from 'lucide-react';

import { FACEPALM_GLYPH, SEVERITY_GLYPH } from '../../lib/severityGlyph';
import { GlyphText } from '../icons/GlyphText';
import type { GlyphSpec } from '../../lib/severityGlyph';
import { GEM_GLYPH } from '../../lib/gemGlyph';
import { GREAT_GLYPH } from '../../lib/greatGlyph';
import { BOOK_GLYPH } from '../../lib/bookGlyph';
import { BEST_GLYPH, BEST_STAR_POINTS } from '../../lib/bestGlyph';
import { GOOD_GLYPH } from '../../lib/goodGlyph';
import type { FlawSeverity } from '../../types/library';
import { squareToCoords } from './arrowGeometry';

/**
 * A severity glyph badge (??/?/!?) drawn in a square's top-right corner — replaces
 * the played-move blunder/mistake/inaccuracy arrow. Optional `label` renders the
 * move's depth in the top-left corner, matching the arrow depth-label style.
 *
 * `gem`, `great`, `book`, `best` and `good` are mutually-exclusive alternatives to
 * `severity`: when set, the badge renders the violet gem / blue "great move" /
 * muted book / green star (best) / green thumbs-up (good) icon instead of the
 * severity NAG glyph. No runtime assertion enforces the exclusivity across all
 * six — callers only ever set one by construction (the guard lives in
 * useAnalysisBoardArrows's `boardSquareMarkers` memo).
 */
export interface SquareMarker {
  square: string;
  severity?: FlawSeverity;
  /** Renders the violet gem badge instead of a severity glyph. */
  gem?: boolean;
  /**
   * Renders the blue "great move" badge instead of a severity glyph. Mutually
   * exclusive with `severity`/`gem`/`book` BY CONSTRUCTION at the call site
   * (no runtime assertion — same contract the `gem` field already carries).
   */
  great?: boolean;
  /**
   * Renders the muted book badge instead of a severity glyph. Mutually
   * exclusive with `severity`/`gem`/`great` BY CONSTRUCTION at the call site
   * (no runtime assertion — same contract the `gem` field already carries).
   */
  book?: boolean;
  /**
   * Renders the green star "best move" badge instead of a severity glyph.
   * Mutually exclusive with `severity`/`gem`/`great`/`book`/`good` BY
   * CONSTRUCTION at the call site (no runtime assertion — same contract the
   * `gem` field already carries).
   */
  best?: boolean;
  /**
   * Renders the green thumbs-up "good move" badge instead of a severity
   * glyph. Mutually exclusive with `severity`/`gem`/`great`/`book`/`best` BY
   * CONSTRUCTION at the call site (no runtime assertion — same contract the
   * `gem` field already carries).
   */
  good?: boolean;
  /**
   * Renders the "good move or blunder?" badge: the good badge and the blunder badge
   * side by side, overlapping. The blunder-check drill puts it on the judged move's
   * target square while the question is open. Mutually exclusive with the others.
   */
  goodOrBlunder?: boolean;
  /**
   * With `severity: 'blunder'`, draws the dark red "???" facepalm-blunder badge instead of
   * the "??" one (the blunder's facepalm score reaches the 70% stats cut).
   */
  facepalm?: boolean;
  /** Optional depth label (e.g. allowed-tactic depth) rendered top-left. */
  label?: string;
  /** Fill color for the depth label. Defaults to white. */
  labelColor?: string;
  /**
   * Draws an icon in the depth-label slot instead of `label` text: 'check' ends the
   * tactic countdown (..., 2, 1, ✓) on the resolved position. A stroked SVG check,
   * because the font's U+2713 glyph renders thin next to the bold digits.
   */
  labelIcon?: 'check';
  /**
   * An explicit group opacity. The Train reveal dims badges outside
   * the focused move instead of hiding them. Omitted = fully opaque (no
   * attribute rendered), so every other caller is unchanged.
   */
  opacity?: number;
}

// Depth-label geometry. Anchored to the square's TOP-LEFT corner, and capped at
// DEPTH_LABEL_MAX_PX so the number reads smaller on the large desktop board while
// keeping its size on the smaller mini/mobile boards (where DEPTH_LABEL_FONT ×
// sqSize stays under the cap).
const DEPTH_LABEL_FONT = 0.55; // fraction of a square; the cap below shrinks big boards
const DEPTH_LABEL_MAX_PX = 22; // absolute font ceiling (≈ small-board square × 0.55)
const DEPTH_LABEL_OUTLINE_RATIO = 0.16; // stroke width as a fraction of the font px
const DEPTH_LABEL_DEFAULT_FILL = 'white';
const DEPTH_LABEL_CORNER_INSET = 0.08; // inset from the corner so the badge clears the piece
// The check icon in the label slot, in lucide's 24-unit viewBox: sized a bit above the font
// so the stroke matches the bold digits' visual weight, with a black under-stroke as outline.
const DEPTH_CHECK_SIZE_RATIO = 1.15; // icon box as a fraction of the label font px
const DEPTH_CHECK_STROKE = 4;
const DEPTH_CHECK_OUTLINE_STROKE = 7;

// Severity corner-marker geometry. GLYPH_VIEWBOX_DIAMETER is the SeverityGlyphIcon
// circle diameter (r=11 in a 24-unit viewBox) so font sizing reuses SEVERITY_GLYPH ratios.
// Small (mini) boards get a bigger radius so the glyph stays legible, and the badge
// is pulled onto the square's top-right corner so it straddles (overlaps) it rather
// than sitting fully inside.
const SMALL_BOARD_SQ_PX = 40; // squares narrower than this are mini boards
const MARKER_RADIUS = 0.18; // fraction of a square — large boards (analysis)
const MARKER_RADIUS_SMALL = 0.24; // mini boards (games card) — bumped for legibility, but kept compact
const MARKER_CORNER_OVERLAP = 0.5; // center pulled back from the corner by this × r
const GLYPH_VIEWBOX_DIAMETER = 22;
const MARKER_STROKE = 'rgba(0, 0, 0, 0.5)';
// Gem icon size as a fraction of the badge circle's diameter — sized so the
// icon sits inside the stroke rather than touching the circle's edge.
const GEM_ICON_DIAMETER_RATIO = 0.8;
// The best badge's sharp star (BEST_STAR_POINTS) carries built-in padding
// inside its 24×24 box, so at the shared iconSize it reads smaller than the
// lucide glyphs. Scale it up so it fills the badge like the move-list star.
const BEST_STAR_SCALE = 1.4;

// The "good move or blunder?" pair: the good badge sits this many radii left of the
// blunder badge (which keeps the usual corner spot), so the two overlap by a quarter
// of a badge and the blunder badge still clears the check glyph.
const GOOD_OR_BLUNDER_OFFSET = 1.5;

interface BadgeGeometry {
  cx: number;
  cy: number;
  r: number;
}

/** The green good-move badge (white check), as a circle of radius `r` at (cx, cy). */
function GoodBadge({ cx, cy, r }: BadgeGeometry) {
  // Same ratio/geometry as the gem badge, reused verbatim.
  const iconSize = 2 * r * GEM_ICON_DIAMETER_RATIO;
  return (
    <g>
      <circle cx={cx} cy={cy} r={r} fill={GOOD_GLYPH.color} stroke={MARKER_STROKE} strokeWidth={1} />
      {/* White checkmark — matches the move-list GoodMoveIcon glyph. */}
      <Check
        x={cx - iconSize / 2}
        y={cy - iconSize / 2}
        width={iconSize}
        height={iconSize}
        stroke="#fff"
      />
    </g>
  );
}

/** A severity NAG badge (??/?/?!, or the facepalm ???), as a circle of radius `r` at (cx, cy). */
function SeverityBadge({ cx, cy, r, glyph }: BadgeGeometry & { glyph: GlyphSpec }) {
  // Reuse SeverityGlyphIcon's unit-to-diameter ratio so the on-board glyph matches.
  const scale = (2 * r) / GLYPH_VIEWBOX_DIAMETER;
  return (
    <g>
      <circle cx={cx} cy={cy} r={r} fill={glyph.color} stroke={MARKER_STROKE} strokeWidth={1} />
      <GlyphText glyph={glyph} x={cx} y={cy} scale={scale} />
    </g>
  );
}

/** A depth-badge number anchored to a square's TOP-LEFT corner. */
export function DepthLabel({
  square,
  label,
  color,
  sqSize,
  flipped,
  icon,
}: {
  square: string;
  label: string;
  color?: string;
  sqSize: number;
  flipped: boolean;
  icon?: 'check';
}) {
  const [tx, ty] = squareToCoords(square, flipped);
  const bx = (tx - 0.5 + DEPTH_LABEL_CORNER_INSET) * sqSize;
  const by = (ty - 0.5 + DEPTH_LABEL_CORNER_INSET) * sqSize;
  const fontPx = Math.min(DEPTH_LABEL_FONT * sqSize, DEPTH_LABEL_MAX_PX);
  if (icon === 'check') {
    const size = DEPTH_CHECK_SIZE_RATIO * fontPx;
    return (
      <g>
        <Check x={bx} y={by} width={size} height={size} stroke="black" strokeWidth={DEPTH_CHECK_OUTLINE_STROKE} />
        <Check
          x={bx}
          y={by}
          width={size}
          height={size}
          stroke={color ?? DEPTH_LABEL_DEFAULT_FILL}
          strokeWidth={DEPTH_CHECK_STROKE}
        />
      </g>
    );
  }
  return (
    <text
      x={bx}
      y={by}
      fill={color ?? DEPTH_LABEL_DEFAULT_FILL}
      stroke="black"
      strokeWidth={DEPTH_LABEL_OUTLINE_RATIO * fontPx}
      paintOrder="stroke"
      fontSize={fontPx}
      fontWeight="700"
      textAnchor="start"
      dominantBaseline="hanging"
    >
      {label}
    </text>
  );
}

/** A severity glyph badge (??/?/!?) drawn in a square's top-right corner. */
function SquareMarkerBadge({
  marker,
  sqSize,
  flipped,
}: {
  marker: SquareMarker;
  sqSize: number;
  flipped: boolean;
}) {
  const [tx, ty] = squareToCoords(marker.square, flipped);
  const radiusFraction = sqSize < SMALL_BOARD_SQ_PX ? MARKER_RADIUS_SMALL : MARKER_RADIUS;
  const r = radiusFraction * sqSize;
  // Pull the badge center back from the square's top-right corner by half a radius so
  // it straddles (overlaps) the corner instead of sitting fully inside the square.
  const cornerX = (tx + 0.5) * sqSize;
  const cornerY = (ty - 0.5) * sqSize;
  const cx = cornerX - r * MARKER_CORNER_OVERLAP;
  const cy = cornerY + r * MARKER_CORNER_OVERLAP;

  if (marker.gem) {
    // Icon at ~80% of the circle diameter so it sits inside the stroke.
    const iconSize = 2 * r * GEM_ICON_DIAMETER_RATIO;
    return (
      <g>
        <circle cx={cx} cy={cy} r={r} fill={GEM_GLYPH.color} stroke={MARKER_STROKE} strokeWidth={1} />
        <Gem
          x={cx - iconSize / 2}
          y={cy - iconSize / 2}
          width={iconSize}
          height={iconSize}
          stroke="#fff"
        />
      </g>
    );
  }

  if (marker.great) {
    // Same ratio as the gem badge, reused verbatim.
    const iconSize = 2 * r * GEM_ICON_DIAMETER_RATIO;
    return (
      <g>
        <circle cx={cx} cy={cy} r={r} fill={GREAT_GLYPH.color} stroke={MARKER_STROKE} strokeWidth={1} />
        {/* Same "!" glyph markup as GreatMoveIcon.tsx so the two never drift. */}
        <svg
          x={cx - iconSize / 2}
          y={cy - iconSize / 2}
          width={iconSize}
          height={iconSize}
          viewBox="0 0 24 24"
        >
          <line x1="12" y1="6" x2="12" y2="14" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" />
          <circle cx="12" cy="18" r="1.4" fill="#fff" />
        </svg>
      </g>
    );
  }

  if (marker.book) {
    // Same ratio as the gem badge, reused verbatim.
    const iconSize = 2 * r * GEM_ICON_DIAMETER_RATIO;
    return (
      <g>
        <circle cx={cx} cy={cy} r={r} fill={BOOK_GLYPH.color} stroke={MARKER_STROKE} strokeWidth={1} />
        <BookOpen
          x={cx - iconSize / 2}
          y={cy - iconSize / 2}
          width={iconSize}
          height={iconSize}
          stroke="#fff"
        />
      </g>
    );
  }

  if (marker.best) {
    // Same ratio/geometry as the gem badge, reused verbatim.
    const iconSize = 2 * r * GEM_ICON_DIAMETER_RATIO;
    return (
      <g>
        <circle cx={cx} cy={cy} r={r} fill={BEST_GLYPH.color} stroke={MARKER_STROKE} strokeWidth={1} />
        {/* Same sharp filled star as the move-list BestMoveIcon (shared
            BEST_STAR_POINTS, a 24×24-centered polygon) — NOT lucide's rounded
            Star, so the two surfaces render an identical glyph. Transform maps
            the 24-unit box onto a (scaled) badge centered at (cx,cy). */}
        <g
          transform={`translate(${cx} ${cy}) scale(${(iconSize * BEST_STAR_SCALE) / 24}) translate(-12 -12)`}
        >
          <polygon points={BEST_STAR_POINTS} fill="#fff" stroke="#fff" strokeWidth={0.6} strokeLinejoin="round" />
        </g>
      </g>
    );
  }

  if (marker.goodOrBlunder) {
    return (
      <g>
        <GoodBadge cx={cx - r * GOOD_OR_BLUNDER_OFFSET} cy={cy} r={r} />
        <SeverityBadge cx={cx} cy={cy} r={r} glyph={SEVERITY_GLYPH.blunder} />
      </g>
    );
  }

  if (marker.good) return <GoodBadge cx={cx} cy={cy} r={r} />;

  // Severity-less markers are only possible when one of the flags above is set
  // (handled above, and mutually exclusive by construction) — guard
  // defensively rather than indexing SEVERITY_GLYPH with an undefined key.
  if (!marker.severity) return null;
  const glyph =
    marker.severity === 'blunder' && marker.facepalm === true ? FACEPALM_GLYPH : SEVERITY_GLYPH[marker.severity];
  return <SeverityBadge cx={cx} cy={cy} r={r} glyph={glyph} />;
}

/** Renders the severity glyph (top-right) plus its optional depth label (top-left). */
export function SquareMarkerGroup({
  marker,
  sqSize,
  flipped,
}: {
  marker: SquareMarker;
  sqSize: number;
  flipped: boolean;
}) {
  return (
    <g opacity={marker.opacity}>
      <SquareMarkerBadge marker={marker} sqSize={sqSize} flipped={flipped} />
      {(marker.label || marker.labelIcon) && (
        <DepthLabel
          square={marker.square}
          label={marker.label ?? ''}
          color={marker.labelColor}
          sqSize={sqSize}
          flipped={flipped}
          icon={marker.labelIcon}
        />
      )}
    </g>
  );
}
