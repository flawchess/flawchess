/**
 * BlunderCheckPointsFlash: the "+N" gain, "-N" forfeit and neutral "+0" badge over the
 * drill board (Phase 249, D-12, D-13).
 *
 * A gain pops in over the board, then flies and shrinks into the pot badge of the progress
 * row, which adds it up as it lands (BlunderCheckScore). The flight is measured at mount
 * (`usePointsFlight`, shared with the personalized-puzzle badge). Without a pot badge to fly
 * to, or under prefers-reduced-motion, the gain falls back to Train's points pop in place.
 * A forfeit (the pot taken away by a timeout on the blunder, or the point a timeout on a
 * good move costs) is a red badge that drops and fades. A gray "+0" pops in place and fades
 * for every answer that earned nothing and lost nothing (a missed blunder or a false alarm
 * keeps the pot; a timeout on a good move with an empty pot). All of them end invisible, so
 * no unmount timer is needed. The amount is always the server's number.
 */

import type { CSSProperties, ReactElement } from 'react';
import { POINTS_BADGE_CLASS, flightStyle, usePointsFlight } from '@/components/train/pointsFlight';
import { POINTS_FLIGHT_MS } from '@/lib/blunderCheckDrill';
import type { FeedbackFlash } from '@/lib/blunderCheckDrill';
import {
  TRAIN_POINTS_FG_ON_DARK,
  TRAIN_POINTS_NEUTRAL_BG,
  ZONE_DANGER,
  ZONE_SUCCESS,
} from '@/lib/theme';

/** The pot badge in the progress row, where a gain lands. */
export const POT_BADGE_TEST_ID = 'blunder-check-pot';

export function BlunderCheckPointsFlash({ amount, variant }: FeedbackFlash): ReactElement {
  const flies = variant === 'gain';
  const { badgeRef, flight } = usePointsFlight(flies, POT_BADGE_TEST_ID);

  if (variant === 'neutral') {
    return (
      <div
        className={`animate-blunder-check-neutral ${POINTS_BADGE_CLASS}`}
        style={{ backgroundColor: TRAIN_POINTS_NEUTRAL_BG, color: TRAIN_POINTS_FG_ON_DARK }}
        data-testid="blunder-check-points-flash"
        data-flash-variant="neutral"
      >
        +{amount}
      </div>
    );
  }
  if (!flies) {
    return (
      <div
        className={`animate-blunder-check-forfeit ${POINTS_BADGE_CLASS}`}
        style={{ backgroundColor: ZONE_DANGER, color: TRAIN_POINTS_FG_ON_DARK }}
        data-testid="blunder-check-points-flash"
        data-flash-variant="forfeit"
      >
        -{amount}
      </div>
    );
  }
  const flying = flight !== null && flight !== 'none';
  let animationClass = 'opacity-0';
  if (flying) animationClass = 'animate-blunder-check-points-fly';
  else if (flight === 'none') animationClass = 'animate-train-points-pop';
  const style: CSSProperties = { backgroundColor: ZONE_SUCCESS, color: TRAIN_POINTS_FG_ON_DARK };
  return (
    <div
      ref={badgeRef}
      className={`${animationClass} ${POINTS_BADGE_CLASS}`}
      style={flying ? { ...style, ...flightStyle(flight, POINTS_FLIGHT_MS) } : style}
      data-testid="blunder-check-points-flash"
      data-flash-variant="gain"
    >
      +{amount}
    </div>
  );
}
