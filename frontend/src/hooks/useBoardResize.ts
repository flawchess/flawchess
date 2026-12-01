/**
 * useBoardResize — the stored board size of one page combined with its screen fit (Phase 268,
 * SEED-261201-r7k).
 *
 * The caller measures the largest board the screen fits (`fitPx`, in the caller's own column
 * units, eval-bar chrome included) and gets back the width to render plus, on a desktop with a
 * mouse, the handle `ChessBoard` needs to draw its corner resize grip. Below the desktop frame
 * (`enabled` false) the hook is a pass-through: the phone and foldable layouts keep their own
 * sizing (D-09).
 *
 * Sizes are stored in board px (D-02); `chromePx` converts between the board and the caller's
 * column (Train and Blunder check size a row holding the board and an eval bar).
 */

import { useCallback, useMemo, useState } from 'react';
import { trackFeature } from '@/lib/analytics';
import {
  boardSizeBucket,
  readBoardSizePreference,
  resolveBoardPx,
  writeBoardSizePreference,
  type BoardSizePage,
} from '@/lib/boardSizePreference';
import { useHasFinePointer } from '@/hooks/useHasFinePointer';

/** What `ChessBoard` needs to draw the grip; sizes are board widths in px. */
export interface BoardResizeHandle {
  minPx: number;
  maxPx: number;
  /** Live, once per animation frame while dragging. */
  onResize: (boardPx: number) => void;
  /** The drag ended; `boardPx` is the board's rendered width (D-11). */
  onResizeEnd: (boardPx: number) => void;
  /** Double-click: back to the page default. */
  onReset: () => void;
}

export interface UseBoardResizeOptions {
  page: BoardSizePage;
  /** The largest column the screen fits without page scroll (chrome included). */
  fitPx: number;
  /** The page's default column ceiling. */
  defaultMaxPx: number;
  /** The page's column floor. */
  minPx: number;
  /** Width the column adds beside the board (an eval bar and its gap). */
  chromePx?: number;
  /** The desktop frame. False: `columnPx` is `fitPx` and there is no grip. */
  enabled: boolean;
}

export interface UseBoardResizeResult {
  /** The column width to render (board plus chrome). */
  columnPx: number;
  /** The default column width (no stored size): Analysis widens its panel by the difference. */
  defaultColumnPx: number;
  /** Present on a desktop with a mouse: pass it to `ChessBoard`'s `resize` prop. */
  resize: BoardResizeHandle | undefined;
}

export function useBoardResize({
  page,
  fitPx,
  defaultMaxPx,
  minPx,
  chromePx = 0,
  enabled,
}: UseBoardResizeOptions): UseBoardResizeResult {
  const hasFinePointer = useHasFinePointer();
  // Board px; null = the page default. Read once per mount (another tab's change shows on the
  // next visit, which is fine for a layout preference).
  const [preferredBoardPx, setPreferredBoardPx] = useState<number | null>(() =>
    readBoardSizePreference(page),
  );

  const defaultColumnPx = Math.min(fitPx, defaultMaxPx);
  const columnPx = enabled
    ? resolveBoardPx({
        preferredPx: preferredBoardPx === null ? null : preferredBoardPx + chromePx,
        fitPx,
        defaultMaxPx,
        minPx,
      })
    : fitPx;

  const onResize = useCallback((boardPx: number) => setPreferredBoardPx(boardPx), []);
  const onResizeEnd = useCallback(
    (boardPx: number) => {
      const rounded = Math.round(boardPx);
      setPreferredBoardPx(rounded);
      writeBoardSizePreference(page, rounded);
      trackFeature('option-change', { target: 'board-size', value: boardSizeBucket(rounded), board: page });
    },
    [page],
  );
  const onReset = useCallback(() => {
    setPreferredBoardPx(null);
    writeBoardSizePreference(page, null);
    trackFeature('option-change', { target: 'board-size', value: 'reset', board: page });
  }, [page]);

  const showGrip = enabled && hasFinePointer;
  // The grip range in board px: the floor to the screen fit (never a floor above the fit).
  const gripMaxPx = fitPx - chromePx;
  const gripMinPx = Math.min(minPx - chromePx, gripMaxPx);
  const resize = useMemo<BoardResizeHandle | undefined>(
    () =>
      showGrip && gripMaxPx > 0
        ? { minPx: gripMinPx, maxPx: gripMaxPx, onResize, onResizeEnd, onReset }
        : undefined,
    [showGrip, gripMinPx, gripMaxPx, onResize, onResizeEnd, onReset],
  );

  return { columnPx, defaultColumnPx: enabled ? defaultColumnPx : fitPx, resize };
}
