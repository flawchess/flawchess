import { useEffect, useState } from 'react';
import type { RefObject } from 'react';

/** The element's own top edge leaves this box as soon as it sticks to the top of the screen. */
const STUCK_ROOT_MARGIN = '-1px 0px 0px 0px';

/** Whether a `sticky top-0` element sticks right now. */
export function useIsStuck(ref: RefObject<HTMLElement | null>): boolean {
  const [isStuck, setIsStuck] = useState(false);
  useEffect(() => {
    const element = ref.current;
    if (element === null || typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry) setIsStuck(entry.boundingClientRect.top < 1);
      },
      // The document as root, not the default: inside an iframe that would be the outermost page.
      { root: element.ownerDocument, rootMargin: STUCK_ROOT_MARGIN, threshold: 1 },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return isStuck;
}
