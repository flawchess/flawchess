/**
 * The points badge's flight from the board to a score in the progress row, shared by the
 * blunder-check drill (into the pot badge) and personalized puzzles (into the session score).
 *
 * The badge pops in at the centre of its positioned parent (the board), then flies and
 * shrinks into the target. The flight's end point is measured at mount, from the badge's
 * resting place to the target element. Without a target, or under prefers-reduced-motion,
 * the badge pops in place instead (`flight === 'none'`).
 */

import { useLayoutEffect, useRef, useState } from 'react';
import type { CSSProperties, RefObject } from 'react';
import { prefersReducedMotion } from '@/lib/confetti';
import { playSound } from '@/lib/sounds';

/**
 * The badge over the board. Centring lives in the keyframes' translate(-50%,-50%), not in
 * Tailwind translate utilities, which the animation would overwrite mid-flight.
 */
export const POINTS_BADGE_CLASS =
  'pointer-events-none absolute left-1/2 top-1/2 z-10 select-none whitespace-nowrap rounded-full px-6 py-1.5 text-2xl font-bold shadow-lg';

export interface FlightOffset {
  x: number;
  y: number;
}

/**
 * null until measured (the badge stays hidden for that one frame, so it never pops in place
 * first and then restarts as a flight); 'none' when it pops in place.
 */
export type PointsFlight = FlightOffset | 'none' | null;

function centerOf(rect: DOMRect): FlightOffset {
  return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
}

/** From the badge's resting place (the centre of its positioned parent) to the target. */
function measureFlight(badge: HTMLElement, targetTestId: string): FlightOffset | null {
  const origin = badge.offsetParent;
  const target = document.querySelector(`[data-testid="${targetTestId}"]`);
  if (origin === null || target === null) return null;
  const from = centerOf(origin.getBoundingClientRect());
  const to = centerOf(target.getBoundingClientRect());
  return { x: to.x - from.x, y: to.y - from.y };
}

/** Measures the flight once, at mount, for a badge that flies (`flies`). */
export function usePointsFlight(
  flies: boolean,
  targetTestId: string,
): { badgeRef: RefObject<HTMLDivElement | null>; flight: PointsFlight } {
  const badgeRef = useRef<HTMLDivElement>(null);
  const [flight, setFlight] = useState<PointsFlight>(null);
  useLayoutEffect(() => {
    if (!flies) return;
    const badge = badgeRef.current;
    const offset =
      badge === null || prefersReducedMotion() ? null : measureFlight(badge, targetTestId);
    setFlight(offset ?? 'none');
  }, [flies, targetTestId]);
  return { badgeRef, flight };
}

/** The inline style a flying badge adds: the measured offset and the animation's length. */
export function flightStyle(offset: FlightOffset, durationMs: number): CSSProperties {
  return {
    '--fly-x': `${offset.x}px`,
    '--fly-y': `${offset.y}px`,
    animationDuration: `${durationMs}ms`,
  } as CSSProperties;
}

/** Coins dropping one after another, this far apart, so they overlap. */
export const COIN_INTERVAL_MS = 150;

/**
 * One coin (`pot-gain`) per point, COIN_INTERVAL_MS apart: points landing in a score. Here,
 * not in lib/sounds, so a test that mocks `playSound` hears the coins too.
 */
export function playCoins(count: number): void {
  for (let coin = 0; coin < count; coin += 1) {
    setTimeout(() => playSound('pot-gain'), coin * COIN_INTERVAL_MS);
  }
}
