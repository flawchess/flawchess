/**
 * CardBelt: the player's best belt at their level (`cardBelt`), tied around the Sparring card on the Train page (Phase 291 D-13). Everyone
 * starts with a white one, which belongs to no row of bots. The band keeps its height while the belts and
 * the rating load or cannot be read, and claims nothing then.
 */

import type { ReactElement } from 'react';
import { useSparringBelts } from '@/hooks/useSparringBelts';
import { useUserProfile } from '@/hooks/useUserProfile';
import { beltName, cardBelt, rowRating } from '@/lib/sparringBelts';
import { sparringRatingOf } from '@/lib/sparringRating';
import { BELT_PALETTES } from '@/lib/theme';

const EDGE_WIDTH = 1.5;
const STITCH_WIDTH = 1;
const STITCH_OPACITY = 0.45;
/** The two seams, in px from the top and the bottom of the 24px band. */
const STITCH_INSET = 4;

// The knot in an 80x58 viewBox, drawn at that size in px.
const LEFT_TAIL = '33,22 44,27 29,54 14,48';
const RIGHT_TAIL = '47,22 36,27 51,54 66,48';
const TAIL_SEAMS = 'M19 45 32 50.5M61 45 48 50.5';
const KNOT = 'M26 5 54 2 57 30 23 33Z';
const KNOT_FOLD = 'M29 9 51 28';

export function CardBelt(): ReactElement {
  const belts = useSparringBelts().data?.belts;
  const { data: profile } = useUserProfile();
  if (belts === undefined || profile === undefined) return <div className="mb-4 h-6 w-full" data-testid="sparring-card-belt" />;
  const { belt, rung } = cardBelt(belts, sparringRatingOf(profile));
  const { face, edge, ink } = BELT_PALETTES[belt];
  const cloth = { fill: face, stroke: edge, strokeWidth: EDGE_WIDTH, strokeLinejoin: 'round' as const };
  const seam = { borderColor: edge, borderTopWidth: STITCH_WIDTH, opacity: STITCH_OPACITY };
  return (
    // The bottom margin keeps the plus button clear of the tails, which hang 27px below the band.
    <div
      className="pointer-events-none relative z-10 mb-4 flex h-6 w-full items-center justify-between px-4 text-sm font-bold"
      style={{ backgroundColor: face, color: ink, borderBlock: `${EDGE_WIDTH}px solid ${edge}` }}
      data-testid="sparring-card-belt"
      data-belt={belt}
    >
      <span aria-hidden="true" className="absolute inset-x-0" style={{ ...seam, top: STITCH_INSET }} />
      <span aria-hidden="true" className="absolute inset-x-0" style={{ ...seam, bottom: STITCH_INSET }} />
      <span className="relative">{beltName(belt)}</span>
      {rung !== null && <span className="relative">{rowRating(rung)} bots</span>}
      <svg
        viewBox="0 0 80 58"
        aria-hidden="true"
        className="absolute -top-1.5 left-1/2 h-[58px] w-20 -translate-x-1/2"
      >
        <polygon points={LEFT_TAIL} {...cloth} />
        <polygon points={RIGHT_TAIL} {...cloth} />
        <path d={TAIL_SEAMS} stroke={edge} strokeWidth={STITCH_WIDTH} opacity={STITCH_OPACITY} />
        <path d={KNOT} {...cloth} />
        <path d={KNOT_FOLD} stroke={edge} strokeWidth={STITCH_WIDTH} opacity={STITCH_OPACITY} />
      </svg>
    </div>
  );
}
