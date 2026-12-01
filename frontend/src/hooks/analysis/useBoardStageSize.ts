/**
 * useBoardStageSize — the board-stage sizing cluster of `Analysis()` for the two-column
 * layout (768px and up; see `useAnalysisBoardArrows.ts` and `useAnalysisGemMarkers.ts` for
 * the sibling hooks).
 *
 * Owns `boardStageRef`, `boardWidth`, `boardStageHeight`, `fillHeight` and the
 * `ResizeObserver`-driven measurement effect. Phase 267 made the two-column layout the
 * desktop layout too (the 3-column grid with its 1200px lock is gone), so one rule sizes the
 * board everywhere from 768px: it fits the height left on screen below the stage (less
 * `<main>`'s bottom padding) and the board column's share of the width. The one exception is a
 * phone held sideways below lg, whose footer stays in flow: the page scrolls there and the
 * board is width-driven.
 *
 * Neither `useFitBoardToViewport.ts` nor `useMiniBoardSize.ts` does this job: they size a
 * board column from its own chrome, not a two-column grid whose board column is only as wide
 * as the board.
 *
 * `BOARD_EVAL_BARS_ALLOWANCE_PX` is shared with `Analysis.tsx` and `AnalysisBoardStage.tsx`:
 * this hook subtracts it from the width budget to compute `boardWidth`, and they add it back
 * for the board column's width, so it lives in `boardSize.ts`.
 */

import { useEffect, useRef, useState } from 'react';
import type { RefObject } from 'react';
import { BOARD_MAX_WIDTH, BOARD_EVAL_BARS_ALLOWANCE_PX } from '@/components/board/boardSize';
import type { GameFlawCard } from '@/types/library';

/** Private duplicate of `Analysis.tsx`'s `AnalysisLayoutMode`: only an effect-rerun trigger. */
type AnalysisLayoutMode = 'mobile' | 'twoColumn';

/** The board's floor under height pressure; under it the page scrolls. Below BOARD_MIN_WIDTH
 *  on purpose: an unfolded foldable has about 617px of height once the OS bars are gone, and a
 *  short desktop window is better served by a smaller board than by a scrolling page. Also the
 *  floor of the resize grip's range (Phase 268). */
export const HEIGHT_FIT_BOARD_MIN_PX = 280;

/** The default board ceiling from lg, where the board is limited by the height (D-08). Well
 *  above BOARD_MAX_WIDTH: a 1080p screen leaves about 750px for the board. The resize grip can
 *  take the board past it, up to the screen fit (Phase 268). */
export const DESKTOP_BOARD_MAX_PX = 960;

/** Gap between the two columns (Analysis.tsx's `gap-4`). */
const TWO_COLUMN_GAP_PX = 16;
/** The right panel's width range from lg (D-08). Below lg the panel takes what the board leaves. */
export const PANEL_MIN_WIDTH_PX = 360;
export const PANEL_MAX_WIDTH_PX = 560;

/** The board column's largest share of the row below lg. A share of the page, not of the
 *  column, since the column itself is only as wide as the board (no feedback loop). */
const PHONE_FRAME_BOARD_COLUMN_MAX_SHARE = 0.6;

/** `<main>`'s content width (its padding removed) less the gap between the columns. */
function rowWidth(main: HTMLElement): number {
  const { paddingLeft, paddingRight } = window.getComputedStyle(main);
  const padding = (parseFloat(paddingLeft) || 0) + (parseFloat(paddingRight) || 0);
  return main.clientWidth - padding - TWO_COLUMN_GAP_PX;
}

/** Width the board itself may take: from lg the row less the panel's minimum (D-08), below lg
 *  the column's share of the row. Either way less the eval bars beside the board. */
function boardWidthBudget(main: HTMLElement, isDesktopFrame: boolean): number {
  const row = rowWidth(main);
  const column = isDesktopFrame ? row - PANEL_MIN_WIDTH_PX : row * PHONE_FRAME_BOARD_COLUMN_MAX_SHARE;
  return column - BOARD_EVAL_BARS_ALLOWANCE_PX;
}

/** Screen height from the stage's top down to `<main>`'s bottom padding (the pinned footer's
 *  clearance below lg, the page's bottom padding from lg). */
function heightBelowStage(stage: HTMLElement, main: HTMLElement): number {
  const clearance = parseFloat(window.getComputedStyle(main).paddingBottom) || 0;
  const stageTop = stage.getBoundingClientRect().top + window.scrollY;
  return Math.max(0, document.documentElement.clientHeight - stageTop - clearance);
}

export interface UseBoardStageSizeOptions {
  layoutMode: AnalysisLayoutMode;
  /** The board's own board-box wrapper (from useAnalysisBoard) — its clientHeight is the
   *  chrome-free board box height the effect subtracts to derive non-board "chrome". */
  containerRef: RefObject<HTMLDivElement | null>;
  isGameMode: boolean;
  /** lg and up: the D-08 width rule and the larger board ceiling. */
  isDesktopFrame: boolean;
  /** Fit the board to the screen height. False on a phone held sideways below lg, whose
   *  footer stays in flow: the page scrolls there, so the board is width-driven. */
  fitsHeight: boolean;
  /** Whole game object, read only as an effect-rerun trigger (see the effect's own
   *  comment) — the board-group chrome mounts asynchronously once the game loads, so a
   *  transition needs a re-measure even though the ResizeObserver watches the stage box. */
  gameData: GameFlawCard | undefined;
}

export interface UseBoardStageSizeResult {
  boardStageRef: RefObject<HTMLDivElement | null>;
  /** The largest board the stage fits: from lg the screen fit without a ceiling (the page
   *  applies DESKTOP_BOARD_MAX_PX or the user's grip size, Phase 268), below lg capped at
   *  BOARD_MAX_WIDTH. */
  boardFitWidth: number;
  /** Full rendered height of the board group (caps + board + player rows + controls). */
  boardStageHeight: number;
  /** Screen height from the stage's top to `<main>`'s bottom padding: the right panel fills it. */
  fillHeight: number;
}

/** Fits the board into the two-column layout. See the file header. */
export function useBoardStageSize(options: UseBoardStageSizeOptions): UseBoardStageSizeResult {
  const { layoutMode, containerRef, isGameMode, isDesktopFrame, fitsHeight, gameData } = options;

  const boardStageRef = useRef<HTMLDivElement>(null);
  const [boardFitWidth, setBoardFitWidth] = useState(0);
  const [boardStageHeight, setBoardStageHeight] = useState(0);
  const [fillHeight, setFillHeight] = useState(0);
  useEffect(() => {
    const stage = boardStageRef.current;
    if (!stage) return; // phone tree: the stage is not mounted; boardWidth is unused there.
    const main = stage.closest('main');
    if (!main) return;
    const measure = (): void => {
      const el = boardStageRef.current;
      if (!el) return;
      // Non-board "chrome" (source caps + player rows + controls + gaps) shares the board's
      // vertical budget. Derived from the DOM as (group height − board box height) rather than
      // the boardWidth STATE, so it carries no stale closure and settles in one pass.
      const group = el.firstElementChild;
      const boardBoxHeight = containerRef.current?.clientHeight ?? 0;
      const chrome = group ? Math.max(0, group.clientHeight - boardBoxHeight) : 0;
      setBoardStageHeight(group ? group.clientHeight : 0);
      const fill = heightBelowStage(el, main);
      setFillHeight(Math.round(fill));
      const widthBudget = boardWidthBudget(main, isDesktopFrame);
      const ceiling = isDesktopFrame ? Infinity : BOARD_MAX_WIDTH;
      const heightBudget = fitsHeight ? Math.max(HEIGHT_FIT_BOARD_MIN_PX, fill - chrome) : Infinity;
      setBoardFitWidth(Math.max(0, Math.floor(Math.min(widthBudget, ceiling, heightBudget))));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(stage);
    // The stage is as wide as the board, so only `<main>` follows the page's width.
    observer.observe(main);
    // A viewport height change does not resize the stage or `<main>`, so listen to it too.
    window.addEventListener('resize', measure);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', measure);
    };
    // containerRef is a stable ref object; listed to satisfy exhaustive-deps without churn.
    // isGameMode/gameData: the board-group chrome (player bars) mounts ASYNChronously once the
    // game loads, so re-run on those transitions to re-subtract the real chrome and refit.
    // layoutMode: crossing 768px swaps the layout tree and remounts the stage.
    // isDesktopFrame/fitsHeight: crossing lg, or the footer's minimum screen height, switches
    // the budgets.
  }, [layoutMode, containerRef, isGameMode, isDesktopFrame, fitsHeight, gameData]);

  return { boardStageRef, boardFitWidth, boardStageHeight, fillHeight };
}
