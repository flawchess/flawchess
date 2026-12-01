/**
 * useHasFinePointer — a mouse or trackpad: a primary pointer that hovers and is precise. The
 * board resize grip shows only then (Phase 268 D-05): touch screens, tablets and foldables
 * never see it. Its own module (not `useIsDesktop.ts`) so the many test mocks of that module
 * need not list it.
 */
import { useEffect, useState } from 'react';

const FINE_POINTER_QUERY = '(hover: hover) and (pointer: fine)';

function matchesFinePointer(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
  return window.matchMedia(FINE_POINTER_QUERY).matches;
}

export function useHasFinePointer(): boolean {
  const [matches, setMatches] = useState(matchesFinePointer);
  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia(FINE_POINTER_QUERY);
    const update = (): void => setMatches(mq.matches);
    mq.addEventListener('change', update);
    return () => mq.removeEventListener('change', update);
  }, []);
  return matches;
}
