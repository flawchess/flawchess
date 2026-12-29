/**
 * useScrollToRosterRow: opens a bot roster at the top and then scrolls down to one of its rows, slowly
 * enough to see that there are bots above it (Phase 288 D-95).
 */

import { useEffect, useLayoutEffect, useRef } from 'react';
import type { RefObject } from 'react';
import { animateScrollTop } from '@/lib/animatedScroll';
import { prefersReducedMotion } from '@/lib/confetti';

/** The top of the page is seen first. */
const SCROLL_DELAY_MS = 350;
const SCROLL_DURATION_MS = 900;
/** Between the sticky host and the row. */
const ROW_GAP_PX = 8;
/** The player takes over: scrolling, a tap or a key. */
const TAKEOVER_EVENTS = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const;

/** How far to scroll until the row stands right below the host, which sticks to the top and covers the rows. */
function distanceTo(scroller: Element, host: HTMLElement, row: HTMLElement): number {
  const wanted = row.getBoundingClientRect().top - host.offsetHeight - ROW_GAP_PX;
  const left = scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop;
  return Math.max(0, Math.min(wanted, left));
}

/** Once per visit. `isOn` false: there is no row to go to. */
export function useScrollToRosterRow(isOn: boolean): {
  hostRef: RefObject<HTMLDivElement | null>;
  rowRef: RefObject<HTMLDivElement | null>;
} {
  const hostRef = useRef<HTMLDivElement>(null);
  const rowRef = useRef<HTMLDivElement>(null);
  const isDoneRef = useRef(false);

  // The Train page before it can be scrolled down to the Sparring card.
  useLayoutEffect(() => {
    // In braces: newer browsers return a promise, which React would take for the clean-up.
    window.scrollTo({ top: 0 });
  }, []);

  useEffect(() => {
    if (!isOn || isDoneRef.current) return;
    let stopScroll = (): void => {};
    const timer = setTimeout(() => {
      isDoneRef.current = true;
      const scroller = document.scrollingElement;
      if (hostRef.current === null || rowRef.current === null || scroller === null) return;
      stopScroll = animateScrollTop(
        scroller as HTMLElement,
        distanceTo(scroller, hostRef.current, rowRef.current),
        prefersReducedMotion() ? 0 : SCROLL_DURATION_MS,
      );
    }, SCROLL_DELAY_MS);
    const stop = (): void => {
      clearTimeout(timer);
      stopScroll();
    };
    const takeOver = (): void => {
      isDoneRef.current = true;
      stop();
    };
    TAKEOVER_EVENTS.forEach((event) => window.addEventListener(event, takeOver, { passive: true }));
    return () => {
      stop();
      TAKEOVER_EVENTS.forEach((event) => window.removeEventListener(event, takeOver));
    };
  }, [isOn]);

  return { hostRef, rowRef };
}
