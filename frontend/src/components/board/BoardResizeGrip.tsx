/**
 * The board's corner resize grip (Phase 268, SEED-261201-r7k): two faint diagonal lines in the
 * bottom-right corner, as on lichess. Dragging it sets the board width live; releasing stores
 * it (through the `BoardResizeHandle` from `useBoardResize`); a double-click resets it.
 *
 * Size model (D-11): the board width follows the pointer's projection on the board's diagonal,
 * measured from the board's live top-left corner. On a centred layout that corner moves while
 * the board grows, so each animation frame re-measures and the loop runs until the size
 * settles; the corner then tracks the pointer on left-anchored and centred pages alike.
 *
 * The grip sits above the board as a sibling of the library board, so its pointer events never
 * reach a piece (no drag, no square click). Pointer capture keeps the drag alive when the
 * pointer leaves the board.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import type { CSSProperties } from 'react';
import type { PointerEvent as ReactPointerEvent, ReactElement } from 'react';
import type { BoardResizeHandle } from '@/hooks/useBoardResize';
import { BOARD_RESIZE_GRIP_COLOR, BOARD_RESIZE_GRIP_HOVER_BG } from '../../lib/theme';
import { Tooltip } from '@/components/ui/tooltip';

/** The grip's hit area: a circle centred on the board's bottom-right corner (lichess look), so
 *  only its inner quarter lies over h1 and a click on most of that square still reaches the
 *  piece. The circle shows while hovered or dragged. */
const GRIP_HIT_PX = 32;
/** The lines sit in the circle's quarter over the board (the board corner is the circle centre). */
const GRIP_LINES_BOX_PX = GRIP_HIT_PX / 2;
/** Pointer travel under which a press counts as a click (trackpad jitter in a double-click). */
const CLICK_SLOP_PX = 3;
/** Above the pieces and the arrow overlay. */
const GRIP_Z_INDEX = 5;

interface DragState {
  pointerId: number;
  /** The box of the squares (the grip's parent), re-measured every frame. */
  board: HTMLElement;
  /** Pointer projection minus the board width at pointer down: where on the grip it was taken. */
  grabOffsetPx: number;
  downX: number;
  downY: number;
  pointerX: number;
  pointerY: number;
  /** The last width sent with onResize; null until the pointer has moved the board. */
  lastPx: number | null;
}

function diagonalProjection(board: HTMLElement, x: number, y: number): number {
  const rect = board.getBoundingClientRect();
  return (x - rect.left + (y - rect.top)) / 2;
}

function clamp(px: number, minPx: number, maxPx: number): number {
  return Math.max(minPx, Math.min(maxPx, px));
}

interface BoardResizeGripProps {
  handle: BoardResizeHandle;
  /** The theme's frame around the squares. The handle's sizes include it on both sides. */
  rimPx: number;
}

export function BoardResizeGrip({ handle, rimPx }: BoardResizeGripProps): ReactElement {
  const dragRef = useRef<DragState | null>(null);
  // Keeps the hover circle on while the pointer is outside the grip during a drag.
  const [isDragging, setIsDragging] = useState(false);
  const frameRef = useRef<number | null>(null);
  // The handle changes as the fit is re-measured; the frame loop reads the latest one.
  const handleRef = useRef(handle);
  useEffect(() => {
    handleRef.current = handle;
  }, [handle]);

  // A finished drag stores its size one frame later, once the board has rendered it (D-11).
  const commitRef = useRef<{ frame: number; px: number } | null>(null);

  const cancelFrame = useCallback(() => {
    if (frameRef.current !== null) cancelAnimationFrame(frameRef.current);
    frameRef.current = null;
  }, []);
  useEffect(
    () => () => {
      cancelFrame();
      // Unmounted before the commit frame (the screen changed): store the size unmeasured.
      const commit = commitRef.current;
      if (commit !== null) {
        cancelAnimationFrame(commit.frame);
        handleRef.current.onResizeEnd(commit.px);
      }
    },
    [cancelFrame],
  );

  function targetPxOf(drag: DragState): number {
    const { minPx, maxPx } = handleRef.current;
    const projection = diagonalProjection(drag.board, drag.pointerX, drag.pointerY);
    return Math.round(clamp(projection - drag.grabOffsetPx, minPx, maxPx));
  }

  function tick(): void {
    frameRef.current = null;
    const drag = dragRef.current;
    if (drag === null) return;
    const targetPx = targetPxOf(drag);
    if (targetPx === drag.lastPx) return; // settled
    drag.lastPx = targetPx;
    handleRef.current.onResize(targetPx);
    // The new width moves a centred board's corner: measure again next frame.
    frameRef.current = requestAnimationFrame(tick);
  }

  /** Ends the drag; a non-null size is applied, then stored once rendered: as rendered, since a
   *  drag past what the page width allows shows a smaller board than asked for (D-11). */
  function finishDrag(commitPx: number | null): void {
    cancelFrame();
    const drag = dragRef.current;
    dragRef.current = null;
    setIsDragging(false);
    if (drag === null || commitPx === null) return;
    handleRef.current.onResize(commitPx);
    const frame = requestAnimationFrame(() => {
      commitRef.current = null;
      const squaresPx = drag.board.getBoundingClientRect().width;
      const renderedPx = Math.round(squaresPx + 2 * rimPx);
      handleRef.current.onResizeEnd(squaresPx > 0 ? Math.min(commitPx, renderedPx) : commitPx);
    });
    commitRef.current = { frame, px: commitPx };
  }

  const handlePointerDown = (e: ReactPointerEvent<HTMLButtonElement>): void => {
    // Primary button only: a right-drag here must not start anything either.
    if (e.button !== 0) return;
    const board = e.currentTarget.parentElement;
    if (board === null) return;
    e.preventDefault();
    e.stopPropagation();
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // A synthetic or already-released pointer: the drag still works while over the grip.
    }
    const widthPx = board.getBoundingClientRect().width + 2 * rimPx;
    setIsDragging(true);
    dragRef.current = {
      pointerId: e.pointerId,
      board,
      grabOffsetPx: diagonalProjection(board, e.clientX, e.clientY) - widthPx,
      downX: e.clientX,
      downY: e.clientY,
      pointerX: e.clientX,
      pointerY: e.clientY,
      lastPx: null,
    };
  };

  const handlePointerMove = (e: ReactPointerEvent<HTMLButtonElement>): void => {
    const drag = dragRef.current;
    if (drag === null || drag.pointerId !== e.pointerId) return;
    e.stopPropagation();
    // The button is up but no pointerup reached the grip (capture failed or was lost): a stale
    // drag must not resize the board on a plain hover.
    if ((e.buttons & 1) === 0) {
      finishDrag(drag.lastPx);
      return;
    }
    drag.pointerX = e.clientX;
    drag.pointerY = e.clientY;
    if (frameRef.current === null) frameRef.current = requestAnimationFrame(tick);
  };

  const handlePointerUp = (e: ReactPointerEvent<HTMLButtonElement>): void => {
    const drag = dragRef.current;
    if (drag === null || drag.pointerId !== e.pointerId) return;
    e.stopPropagation();
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
    const travel = Math.max(Math.abs(e.clientX - drag.downX), Math.abs(e.clientY - drag.downY));
    if (drag.lastPx === null && travel < CLICK_SLOP_PX) {
      finishDrag(null); // a click (or half of a double-click)
      return;
    }
    // Bug fix (browser UAT): a quick drag can end before its first frame runs, and the cancelled
    // frame dropped the whole drag. The release position is applied here instead.
    drag.pointerX = e.clientX;
    drag.pointerY = e.clientY;
    finishDrag(targetPxOf(drag));
  };

  /** Pointer cancelled or capture lost mid-drag: keep the size last shown, never the event's
   *  coordinates (a cancel can carry 0,0). After a normal release the drag is already over. */
  const handleDragInterrupted = (e: ReactPointerEvent<HTMLButtonElement>): void => {
    const drag = dragRef.current;
    if (drag === null || drag.pointerId !== e.pointerId) return;
    finishDrag(drag.lastPx);
  };

  return (
    <Tooltip content="Drag to resize the board, double-click to reset">
      <button
        type="button"
        aria-label="Resize board"
        data-testid="board-resize-grip"
        // No keyboard control in the first version (CONTEXT.md): keep it out of the tab order.
        tabIndex={-1}
        className={`group absolute cursor-nwse-resize rounded-full p-0 hover:bg-[var(--grip-hover-bg)] ${
          isDragging ? 'bg-[var(--grip-hover-bg)]' : ''
        }`}
        style={
          {
            right: -GRIP_HIT_PX / 2,
            bottom: -GRIP_HIT_PX / 2,
            width: GRIP_HIT_PX,
            height: GRIP_HIT_PX,
            zIndex: GRIP_Z_INDEX,
            touchAction: 'none',
            '--grip-hover-bg': BOARD_RESIZE_GRIP_HOVER_BG,
          } as CSSProperties
        }
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handleDragInterrupted}
        onLostPointerCapture={handleDragInterrupted}
        // The library listens for mouse and click events on its squares too.
        onMouseDown={(e) => e.stopPropagation()}
        onClick={(e) => e.stopPropagation()}
        onContextMenu={(e) => e.stopPropagation()}
        onDoubleClick={(e) => {
          e.stopPropagation();
          handleRef.current.onReset();
        }}
      >
        <svg
          aria-hidden="true"
          width={GRIP_LINES_BOX_PX}
          height={GRIP_LINES_BOX_PX}
          viewBox={`0 0 ${GRIP_LINES_BOX_PX} ${GRIP_LINES_BOX_PX}`}
          className="absolute top-0 left-0"
          stroke={BOARD_RESIZE_GRIP_COLOR}
          strokeWidth={1.75}
          strokeLinecap="round"
        >
          <line x1="5" y1="14" x2="14" y2="5" />
          <line x1="9.5" y1="14" x2="14" y2="9.5" />
        </svg>
      </button>
    </Tooltip>
  );
}
