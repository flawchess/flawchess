/**
 * useBotGameBoardSize: the board width of a game against a bot, shared by the bots page and
 * Sparring, so both boards are the same size.
 */

import type { RefObject } from 'react';
import { useBoardResize } from '@/hooks/useBoardResize';
import type { BoardResizeHandle } from '@/hooks/useBoardResize';
import { useFitBoardToViewport } from '@/hooks/useFitBoardToViewport';
import { useIsDesktop } from '@/hooks/useIsDesktop';
import { DESKTOP_BOARD_DEFAULT_MAX_PX, DESKTOP_BOARD_FIT_MAX_PX } from '@/lib/boardSizePreference';

/* Desktop: the board fits the screen height (`useFitBoardToViewport`, same measured-chrome
 * approach as the Train solve screen) up to DESKTOP_BOARD_DEFAULT_MAX_PX, or to the size the
 * user picked with the corner grip (`useBoardResize`, Phase 268). It was capped at 600px. */

/** The cap below `lg`, high enough that only the screen binds the board there (the
 * stacked layout on an unfolded foldable or a tablet in portrait). */
const BOT_BOARD_PHONE_FRAME_MAX_PX = 1000;

/** Floor for the viewport-height shrink — below it the page scrolls instead of
 * shrinking the board into unusability (mirrors TRAIN_BOARD_MIN_WIDTH_PX). */
const BOT_BOARD_MIN_WIDTH_PX = 240;

/** Space kept free between the page container's bottom edge and the viewport
 * bottom on desktop. The container's own bottom padding is already
 * measured as chrome, so this is only visual breathing room. */
const BOT_BOARD_BOTTOM_GUTTER_PX = 12;

/** The same gutter below `lg`: `main`'s `pb-16` (App.tsx), which sits outside the measured
 * container and, with the container's own bottom padding, clears the fixed action bar, plus
 * 8px. Bug fix: that padding was not counted, so the page scrolled 28-52px on every phone. */
const BOT_BOARD_PHONE_FRAME_GUTTER_PX = 64 + 8;

/** `pageRef` is the page container, whose height minus the board's is the chrome around it. */
export function useBotGameBoardSize(
  pageRef: RefObject<HTMLElement | null>,
  boardRef: RefObject<HTMLElement | null>,
): { boardPx: number; resize: BoardResizeHandle | undefined } {
  const isDesktop = useIsDesktop();
  const fitPx = useFitBoardToViewport({
    columnRef: pageRef,
    boardRef,
    maxPx: isDesktop ? DESKTOP_BOARD_FIT_MAX_PX : BOT_BOARD_PHONE_FRAME_MAX_PX,
    minPx: BOT_BOARD_MIN_WIDTH_PX,
    gutterPx: isDesktop ? BOT_BOARD_BOTTOM_GUTTER_PX : BOT_BOARD_PHONE_FRAME_GUTTER_PX,
  });
  const { columnPx, resize } = useBoardResize({
    page: 'bots',
    fitPx,
    defaultMaxPx: DESKTOP_BOARD_DEFAULT_MAX_PX,
    minPx: BOT_BOARD_MIN_WIDTH_PX,
    enabled: isDesktop,
  });
  return { boardPx: columnPx, resize };
}
