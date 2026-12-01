/**
 * useFitBoardToViewport — the largest square-board width that still leaves a
 * board column (everything the column renders around the board, plus a bottom
 * gutter) fully inside a short viewport.
 *
 * The Train solve screen sizes its board column with this hook rather than a
 * CSS-only `min(MAX, max(MIN, calc(100dvh - RESERVED)))`: RESERVED would be
 * one hard-coded estimate of the vertical chrome around the board, and a single
 * constant cannot know what the page renders ABOVE the column (most visibly
 * the dev-only time-travel strip, but equally a taller mobile button row or an
 * extra prompt line), so on a short window it would under-reserve and the
 * Solution/Analyze/Next row would end up flush against the bottom edge. This
 * hook measures the real chrome instead, so the gutter below the board stays
 * honest at every viewport height and in every build.
 *
 * The measurement converges in one pass rather than feeding back on itself:
 * both inputs — `column.offsetHeight - board.offsetHeight` (everything in the
 * column that is NOT the board, gaps included) and the column's
 * document-relative top — are independent of the width this hook returns.
 *
 * Caller contract: apply the returned number to BOTH the column's `max-width`
 * and the board's own `maxWidth`, so sibling rows (progress bar, button row)
 * keep spanning exactly the board's width.
 */

import { useCallback, useLayoutEffect, useState } from 'react';
import type { RefObject } from 'react';

export interface FitBoardToViewportOptions {
  /** The board column — the flex container holding the board and its siblings. */
  columnRef: RefObject<HTMLElement | null>;
  /** The board's own wrapper inside that column (height = board height). */
  boardRef: RefObject<HTMLElement | null>;
  /** Never wider than this, however tall the viewport is. */
  maxPx: number;
  /** Never narrower than this — below it the page is allowed to scroll rather
   * than shrink the board into unusability. */
  minPx: number;
  /** Space kept free between the column's bottom edge and the viewport bottom.
   * Covers the page container's own bottom padding plus visual breathing room. */
  gutterPx: number;
  /**
   * `false` switches the height fit off and returns `maxPx` — the board is
   * then width-bound by its container alone. On phones the Train column under
   * the board (bot bubble, action row) is tall enough that a height fit would
   * shrink the board to its floor and leave wide empty margins beside it; the
   * page is expected to scroll there instead. Defaults to `true`.
   */
  enabled?: boolean;
  /**
   * Measure while the page is scrolled. Only for a column that is never sticky: its
   * document-relative top is then right at any scroll position. Openings desktop is a long
   * scrolling page and would otherwise keep its first (unmeasured) fit. Defaults to `false`.
   */
  measureWhenScrolled?: boolean;
}

export function useFitBoardToViewport({
  columnRef,
  boardRef,
  maxPx,
  minPx,
  gutterPx,
  enabled = true,
  measureWhenScrolled = false,
}: FitBoardToViewportOptions): number {
  const [fitPx, setFitPx] = useState(maxPx);

  const measure = useCallback(() => {
    if (!enabled) return;
    const column = columnRef.current;
    const board = boardRef.current;
    if (column === null || board === null) return;
    // Bug fix (mobile reveal pinning): a STICKY column reports a scroll-shifted
    // rect once it is pinned — `rect.top` stops falling with the scroll while
    // `window.scrollY` keeps climbing, so the document-relative `columnTop`
    // below inflates by the whole scroll offset and collapses the board to
    // `minPx`. The measurement is only meaningful with the page at the top, so
    // skip it while scrolled and keep the last good fit. (A resize taken while
    // scrolled therefore lands on the next measurement at scroll top; on mobile
    // the board is width-bound anyway, so a briefly stale fit is invisible.)
    if (window.scrollY > 0 && !measureWhenScrolled) return;
    // A hidden column (the Openings desktop board on the Stats tab, `display: none`) measures
    // 0 tall at the top of the page, which reads as a whole screen of room: keep the last good
    // fit until it shows again (its ResizeObserver fires then).
    if (column.offsetHeight === 0) return;
    const nonBoardHeight = column.offsetHeight - board.offsetHeight;
    // Document-relative (not viewport-relative) so a scrolled page measures
    // the same as an unscrolled one.
    const columnTop = column.getBoundingClientRect().top + window.scrollY;
    const available =
      document.documentElement.clientHeight - columnTop - nonBoardHeight - gutterPx;
    setFitPx(Math.round(Math.min(maxPx, Math.max(minPx, available))));
  }, [columnRef, boardRef, maxPx, minPx, gutterPx, enabled, measureWhenScrolled]);

  useLayoutEffect(() => {
    measure();
    const column = columnRef.current;
    // One observer on the column catches every chrome change inside it (the
    // button row appearing with the reveal, a prompt line swapping out) as
    // well as the board's own resize.
    const observer = new ResizeObserver(measure);
    if (column !== null) observer.observe(column);
    // Bug fix (Train landscape band): chrome ABOVE the column can change without resizing the
    // column or the window. The drills hide the nav header from an effect after their first
    // render, so the column moved up but kept the fit measured under the header, leaving the
    // board ~50px too small on a 616px-tall foldable. The body resizes whenever anything above
    // the column appears or goes, so observing it re-measures then (the fit converges, so an
    // extra measurement is a no-op).
    observer.observe(document.body);
    window.addEventListener('resize', measure);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', measure);
    };
  }, [measure, columnRef]);

  return enabled ? fitPx : maxPx;
}
