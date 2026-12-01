/**
 * The Openings desktop board's size (Phase 268, SEED-261201-r7k D-07): the board column (board,
 * controls, opening name, move list) fits the screen height, up to DESKTOP_BOARD_DEFAULT_MAX_PX
 * or the size the user picked with the corner grip. The column's CSS width also leaves the tab
 * content its minimum width, so a larger board never pushes the content off screen. It was a
 * fixed 400px board.
 */

import { useRef } from 'react';
import type { CSSProperties, RefObject } from 'react';
import { useFitBoardToViewport } from '@/hooks/useFitBoardToViewport';
import { useBoardResize, type BoardResizeHandle } from '@/hooks/useBoardResize';
import { useIsDesktop } from '@/hooks/useIsDesktop';
import { DESKTOP_BOARD_DEFAULT_MAX_PX, DESKTOP_BOARD_FIT_MAX_PX } from '@/lib/boardSizePreference';
import { OPENINGS_STACKED_BOARD_MAX_PX } from '@/lib/openingsBoardLayout';

/** The board's floor under height pressure; under it the page scrolls. */
const OPENINGS_DESKTOP_BOARD_MIN_PX = 320;
/** Space below the board column: `<main>`'s bottom padding (md:py-6) plus breathing room. */
const OPENINGS_DESKTOP_BOARD_GUTTER_PX = 32;
/** The tab content's minimum width beside the board (the move table and the game cards). */
const OPENINGS_DESKTOP_CONTENT_MIN_PX = 480;
/** The gap between the board column and the tab content (the row's `gap-6`). */
const OPENINGS_DESKTOP_ROW_GAP_PX = 24;

export interface OpeningsDesktopBoardSize {
  columnRef: RefObject<HTMLDivElement | null>;
  boardRef: RefObject<HTMLDivElement | null>;
  boardPx: number;
  resize: BoardResizeHandle | undefined;
  /** The board column's width: the board, unless the tab content needs the room. */
  columnStyle: CSSProperties;
}

export function useOpeningsDesktopBoardSize(): OpeningsDesktopBoardSize {
  const isDesktop = useIsDesktop();
  const columnRef = useRef<HTMLDivElement>(null);
  const boardRef = useRef<HTMLDivElement>(null);
  const fitPx = useFitBoardToViewport({
    columnRef,
    boardRef,
    maxPx: DESKTOP_BOARD_FIT_MAX_PX,
    minPx: OPENINGS_DESKTOP_BOARD_MIN_PX,
    gutterPx: OPENINGS_DESKTOP_BOARD_GUTTER_PX,
    enabled: isDesktop,
    // A long scrolling page whose board column is not sticky (review finding: arriving
    // scrolled kept the unmeasured 2400px fit).
    measureWhenScrolled: true,
  });
  const { columnPx, resize } = useBoardResize({
    page: 'openings',
    fitPx,
    defaultMaxPx: DESKTOP_BOARD_DEFAULT_MAX_PX,
    minPx: OPENINGS_DESKTOP_BOARD_MIN_PX,
    enabled: isDesktop,
  });
  // Below lg the desktop tree is hidden; keep the old 400px there so nothing measures oddly.
  const boardPx = isDesktop ? columnPx : OPENINGS_STACKED_BOARD_MAX_PX;
  const columnStyle: CSSProperties = {
    width: `min(${boardPx}px, 100% - ${OPENINGS_DESKTOP_CONTENT_MIN_PX + OPENINGS_DESKTOP_ROW_GAP_PX}px)`,
  };
  return { columnRef, boardRef, boardPx, resize, columnStyle };
}
