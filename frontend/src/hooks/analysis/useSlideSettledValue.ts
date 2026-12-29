import { startTransition, useEffect, useRef, useState } from 'react';
import { holdMaiaDispatch } from '@/lib/engine/maiaWorkerHost';

/**
 * How long the analysis page and the bot games keep their engines idle after the
 * board position changed: react-chessboard's default 300ms piece slide plus a margin for the
 * render that swaps the sliding piece onto its target square.
 */
const PIECE_SLIDE_MS = 300;
const PIECE_SLIDE_SETTLE_MARGIN_MS = 50;
export const PIECE_SLIDE_QUIET_MS = PIECE_SLIDE_MS + PIECE_SLIDE_SETTLE_MARGIN_MS;

/**
 * Returns `value` as it was `delayMs` after its last change: a new value is
 * held back until it has stayed unchanged for that long, then handed over in a
 * transition. The first value is returned at once.
 *
 * Used with the live board position, so the timer starts in the same commit
 * that starts the piece slide.
 */
export function useSlideSettledValue<T>(value: T, delayMs: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => startTransition(() => setSettled(value)), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return settled;
}

/**
 * Holds Maia inference for the length of a piece slide whenever the live board
 * position changes (not on mount). See `holdMaiaDispatch` for why: the inference
 * runs on the GPU that also draws the slide.
 */
export function useMaiaQuietDuringSlide(boardPosition: string): void {
  const previousPositionRef = useRef(boardPosition);
  useEffect(() => {
    if (previousPositionRef.current === boardPosition) return;
    previousPositionRef.current = boardPosition;
    holdMaiaDispatch(PIECE_SLIDE_QUIET_MS);
  }, [boardPosition]);
}
