/**
 * StickyRosterHost: keeps the host and its bubble in view while the bot roster scrolls under them, on
 * the bots page and in Sparring's setup. It has to be a direct child of the element that holds the
 * roster, because a sticky element leaves with its parent.
 */

import { useEffect, useRef, useState } from 'react';
import type { ReactElement, ReactNode, RefObject } from 'react';
import { cn } from '@/lib/utils';

/** The host's own top edge leaves this box as soon as it sticks to the top of the screen. */
const STUCK_ROOT_MARGIN = '-1px 0px 0px 0px';

/** Whether a `sticky top-0` element sticks right now. */
function useIsStuck(ref: RefObject<HTMLElement | null>): boolean {
  const [isStuck, setIsStuck] = useState(false);
  useEffect(() => {
    const element = ref.current;
    if (element === null || typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry) setIsStuck(entry.boundingClientRect.top < 1);
      },
      { rootMargin: STUCK_ROOT_MARGIN, threshold: 1 },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return isStuck;
}

export function StickyRosterHost({ children }: { children: ReactNode }): ReactElement {
  const ref = useRef<HTMLDivElement>(null);
  const isStuck = useIsStuck(ref);
  return (
    <div
      ref={ref}
      // The margins take the padding back, so the page looks the same until the host sticks.
      className={cn(
        'sticky top-0 z-20 -mx-4 -my-2 px-4 py-2 sm:rounded-b-2xl',
        // Only while it covers cards: over Classic's picture it would be a dark box.
        isStuck && 'bg-background/80 backdrop-blur-sm',
      )}
      data-stuck={isStuck}
      data-testid="bots-roster-host"
    >
      {children}
    </div>
  );
}
