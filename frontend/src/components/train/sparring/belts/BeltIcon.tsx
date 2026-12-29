/**
 * BeltIcon: a tied belt in its colour with the strength of its row of bots on it (Phase 291). While
 * the colour is not known it is an empty outline. The colours live in theme.ts and are the same in every theme; the edge keeps
 * white visible on light surfaces and black on dark ones. Decorative: the name always stands next to it.
 */

import type { ReactElement } from 'react';
import { rowRating } from '@/lib/sparringBelts';
import type { Rung } from '@/lib/personas/personaRegistry';
import { BELT_NONE_PALETTE, BELT_PALETTES } from '@/lib/theme';
import { cn } from '@/lib/utils';
import type { BeltColor } from '@/types/sparring';

// Geometry in a 120x40 viewBox; at its smallest size (w-30) a unit is a pixel.
const BAND = { x: 1.5, y: 4, width: 117, height: 21, rx: 3 };
const LEFT_TAIL = '20,20 30,24 20,38.5 9,34.5';
const RIGHT_TAIL = '30,24 40,20 51,34.5 40,38.5';
const KNOT = { x: 20, y: 2, width: 20, height: 25, rx: 6 };
const RATING_X = 80;
const RATING_Y = 15;
const RATING_FONT_SIZE = 16;
const EDGE_WIDTH = 1.5;
const EMPTY_DASH = '4 3';

export function BeltIcon({
  belt,
  rung,
  className,
}: {
  belt: BeltColor | null;
  rung: Rung;
  className?: string;
}): ReactElement {
  const { face, edge, ink } = belt === null ? BELT_NONE_PALETTE : BELT_PALETTES[belt];
  const shape = {
    fill: face,
    stroke: edge,
    strokeWidth: EDGE_WIDTH,
    strokeDasharray: belt === null ? EMPTY_DASH : undefined,
    strokeLinejoin: 'round' as const,
  };
  return (
    <svg viewBox="0 0 120 40" aria-hidden="true" className={cn('w-30 shrink-0', className)} data-belt={belt ?? 'none'}>
      <rect {...BAND} {...shape} />
      {belt !== null && (
        <>
          <polygon points={LEFT_TAIL} {...shape} />
          <polygon points={RIGHT_TAIL} {...shape} />
          <rect {...KNOT} {...shape} />
        </>
      )}
      <text
        x={belt === null ? BAND.x + BAND.width / 2 : RATING_X}
        y={RATING_Y}
        textAnchor="middle"
        dominantBaseline="central"
        fontSize={RATING_FONT_SIZE}
        fontWeight={700}
        fill={ink}
      >
        {rowRating(rung)}
      </text>
    </svg>
  );
}
