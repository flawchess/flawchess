// @vitest-environment jsdom
/**
 * Phase 268: lichess-layout coordinates (AC-8) and the corner resize grip (AC-3, AC-4, AC-9).
 */
import { act, cleanup, fireEvent, render as rtlRender, screen, type RenderOptions } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ChessBoard } from '../ChessBoard';
import { BoardCoordinates } from '../BoardCoordinates';
import { BoardResizeGrip } from '../BoardResizeGrip';
import type { BoardResizeHandle } from '@/hooks/useBoardResize';
import { BOARD_DARK_SQUARE, BOARD_LIGHT_SQUARE } from '@/lib/theme';
import type { ReactElement } from 'react';
import { TooltipProvider } from '@/components/ui/tooltip';

// Radix tooltips need the provider the app mounts once at its root.
const render = (ui: ReactElement, options?: RenderOptions) =>
  rtlRender(ui, { wrapper: TooltipProvider, ...options });

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const BOARD_PX = 400;
const SQ = BOARD_PX / 8;
const RIM_PX = 9;

beforeEach(() => {
  // jsdom has no pointer capture.
  HTMLElement.prototype.setPointerCapture = vi.fn();
  HTMLElement.prototype.releasePointerCapture = vi.fn();
  HTMLElement.prototype.hasPointerCapture = vi.fn(() => true);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('BoardCoordinates (AC-8)', () => {
  it('puts rank numbers on the right edge and file letters on the bottom edge, white at the bottom', () => {
    render(<BoardCoordinates boardWidth={BOARD_PX} flipped={false} />);
    const rank8 = screen.getByTestId('board-coord-rank-8');
    const rank1 = screen.getByTestId('board-coord-rank-1');
    expect(rank8.style.top).toBe('2px');
    expect(rank1.style.top).toBe(`${7 * SQ + 2}px`);
    expect(rank8.style.right).toBe('3px');
    expect(rank8.style.left).toBe('');
    // h1 is light (dark label), h8 is dark (light label).
    expect(rank1.style.color).toBe(BOARD_DARK_SQUARE);
    expect(rank8.style.color).toBe(BOARD_LIGHT_SQUARE);

    const fileA = screen.getByTestId('board-coord-file-a');
    const fileH = screen.getByTestId('board-coord-file-h');
    expect(fileA.style.left).toBe('3px');
    expect(fileH.style.left).toBe(`${7 * SQ + 3}px`);
    expect(fileA.style.bottom).toBe('1px');
    expect(fileA.style.right).toBe('');
    // a1 is dark (light label), h1 is light (dark label).
    expect(fileA.style.color).toBe(BOARD_LIGHT_SQUARE);
    expect(fileH.style.color).toBe(BOARD_DARK_SQUARE);
  });

  it('mirrors for the viewer when flipped: rank 1 on top, the h-file on the left', () => {
    render(<BoardCoordinates boardWidth={BOARD_PX} flipped />);
    expect(screen.getByTestId('board-coord-rank-1').style.top).toBe('2px');
    expect(screen.getByTestId('board-coord-rank-8').style.top).toBe(`${7 * SQ + 2}px`);
    expect(screen.getByTestId('board-coord-file-h').style.left).toBe('3px');
    expect(screen.getByTestId('board-coord-file-a').style.left).toBe(`${7 * SQ + 3}px`);
    // Right edge is the a-file: a8 light (dark label), a1 dark (light label).
    expect(screen.getByTestId('board-coord-rank-8').style.color).toBe(BOARD_DARK_SQUARE);
    expect(screen.getByTestId('board-coord-rank-1').style.color).toBe(BOARD_LIGHT_SQUARE);
    // Bottom row is rank 8: h8 dark (light label), a8 light (dark label).
    expect(screen.getByTestId('board-coord-file-h').style.color).toBe(BOARD_LIGHT_SQUARE);
    expect(screen.getByTestId('board-coord-file-a').style.color).toBe(BOARD_DARK_SQUARE);
  });
});

function makeHandle(overrides: Partial<BoardResizeHandle> = {}): BoardResizeHandle {
  return { minPx: 240, maxPx: 800, onResize: vi.fn(), onResizeEnd: vi.fn(), onReset: vi.fn(), ...overrides };
}

describe('ChessBoard with the grip (AC-3, AC-8, AC-9)', () => {
  beforeEach(() => {
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(BOARD_PX);
  });

  it('draws its own coordinates, none from the library', () => {
    render(<ChessBoard position={START_FEN} onPieceDrop={() => false} />);
    expect(screen.getByTestId('board-coordinates')).toBeTruthy();
    // One label per rank and per file: the library's own notation is off.
    expect(screen.getAllByText('8')).toHaveLength(1);
    expect(screen.getAllByText('h')).toHaveLength(1);
  });

  it('renders the grip only when given a resize handle', () => {
    const { rerender } = render(<ChessBoard position={START_FEN} onPieceDrop={() => false} />);
    expect(screen.queryByTestId('board-resize-grip')).toBeNull();
    rerender(<ChessBoard position={START_FEN} onPieceDrop={() => false} resize={makeHandle()} />);
    expect(screen.getByTestId('board-resize-grip')).toBeTruthy();
  });

  // Bug fix (UAT, foldable): the frame was drawn outside the board's box, over the buttons beside
  // it. The box holds both now: the squares are what the frame leaves of the width and maxWidth.
  it.each([
    { maxWidth: 800, squaresPx: BOARD_PX - 2 * RIM_PX },
    { maxWidth: 300, squaresPx: 300 - 2 * RIM_PX },
  ])('keeps the theme frame inside the board box (maxWidth $maxWidth)', ({ maxWidth, squaresPx }) => {
    vi.spyOn(window, 'getComputedStyle').mockReturnValue({ paddingLeft: `${RIM_PX}px` } as CSSStyleDeclaration);
    const { container } = render(<ChessBoard position={START_FEN} onPieceDrop={() => false} maxWidth={maxWidth} />);
    expect(screen.getByTestId('chessboard').className).toContain('p-(--board-rim)');
    expect(container.querySelector<HTMLElement>('.board-frame')?.style.width).toBe(`${squaresPx}px`);
  });

  it('a press on the grip never selects a square or moves a piece (AC-9)', () => {
    const onPieceDrop = vi.fn(() => true);
    render(<ChessBoard position={START_FEN} onPieceDrop={onPieceDrop} resize={makeHandle()} />);
    const grip = screen.getByTestId('board-resize-grip');
    // Click the grip, then a target square: had the grip selected h1's rook, this would move it.
    fireEvent.pointerDown(grip, { button: 0, pointerId: 1 });
    fireEvent.pointerUp(grip, { button: 0, pointerId: 1 });
    fireEvent.click(grip);
    fireEvent.click(screen.getByTestId('square-h3'));
    expect(onPieceDrop).not.toHaveBeenCalled();
  });
});

describe('BoardResizeGrip drag (AC-4)', () => {
  let frames: FrameRequestCallback[] = [];
  let boardLeft = 100;
  let boardWidth = 400;

  beforeEach(() => {
    frames = [];
    boardLeft = 100;
    boardWidth = 400;
    vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => {
      frames.push(cb);
      return frames.length;
    });
    vi.spyOn(window, 'cancelAnimationFrame').mockImplementation(() => {});
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(
      () => ({ left: boardLeft, top: 50, width: boardWidth, height: boardWidth }) as DOMRect,
    );
  });

  function flushFrames(): void {
    act(() => {
      while (frames.length > 0) frames.shift()?.(0);
    });
  }

  function renderGrip(handle: BoardResizeHandle, rimPx = 0): HTMLElement {
    render(
      <div>
        <BoardResizeGrip handle={handle} rimPx={rimPx} />
      </div>,
    );
    return screen.getByTestId('board-resize-grip');
  }

  it('follows the pointer along the board diagonal and stores the rendered width on release', () => {
    const onResize = vi.fn((px: number) => {
      boardWidth = px;
    });
    const handle = makeHandle({ onResize });
    const grip = renderGrip(handle);
    // Grab the corner 5px inside the board's bottom-right (500, 450).
    fireEvent.pointerDown(grip, { button: 0, pointerId: 7, clientX: 495, clientY: 445 });
    // Drag 100px right and 60px down: the projection grows the board by 80px.
    fireEvent.pointerMove(grip, { pointerId: 7, clientX: 595, clientY: 505, buttons: 1 });
    flushFrames();
    expect(onResize).toHaveBeenLastCalledWith(480);
    fireEvent.pointerUp(grip, { pointerId: 7, clientX: 595, clientY: 505 });
    // Stored one frame later, once the board has rendered the size.
    expect(handle.onResizeEnd).not.toHaveBeenCalled();
    flushFrames();
    expect(handle.onResizeEnd).toHaveBeenCalledTimes(1);
    expect(handle.onResizeEnd).toHaveBeenCalledWith(480);
  });

  // The pages size the box around the frame: without it, every drag shrank the board by the frame.
  it('counts the theme frame into the sizes it reports', () => {
    const onResize = vi.fn((px: number) => {
      boardWidth = px - 2 * RIM_PX;
    });
    const handle = makeHandle({ onResize });
    const grip = renderGrip(handle, RIM_PX);
    fireEvent.pointerDown(grip, { button: 0, pointerId: 1, clientX: 500, clientY: 450 });
    fireEvent.pointerMove(grip, { pointerId: 1, clientX: 540, clientY: 490, buttons: 1 });
    fireEvent.pointerUp(grip, { pointerId: 1, clientX: 540, clientY: 490 });
    flushFrames();
    const framedPx = 400 + 40 + 2 * RIM_PX;
    expect(onResize).toHaveBeenLastCalledWith(framedPx);
    expect(handle.onResizeEnd).toHaveBeenCalledWith(framedPx);
  });

  it('settles on a centred board, whose left edge moves as it grows', () => {
    const onResize = vi.fn((px: number) => {
      // Centred at x = 300: the left edge moves by half the growth.
      boardLeft = 300 - px / 2;
      boardWidth = px;
    });
    const grip = renderGrip(makeHandle({ onResize }));
    fireEvent.pointerDown(grip, { button: 0, pointerId: 1, clientX: 500, clientY: 450 });
    fireEvent.pointerMove(grip, { pointerId: 1, clientX: 600, clientY: 550, buttons: 1 });
    flushFrames();
    // Settled where the pointer's projection on the board's live diagonal equals the width
    // (the x corner moves at half speed, so it cannot sit exactly under the pointer).
    expect(onResize.mock.calls.length).toBeGreaterThan(2);
    expect(Math.abs((600 - boardLeft + (550 - 50)) / 2 - boardWidth)).toBeLessThanOrEqual(1);
    expect(boardWidth).toBeGreaterThan(520);
  });

  it('clamps to the handle range and stores what renders when the width is short', () => {
    const handle = makeHandle({ maxPx: 600, onResize: vi.fn() });
    const grip = renderGrip(handle);
    fireEvent.pointerDown(grip, { button: 0, pointerId: 1, clientX: 500, clientY: 450 });
    fireEvent.pointerMove(grip, { pointerId: 1, clientX: 1500, clientY: 1450, buttons: 1 });
    flushFrames();
    expect(handle.onResize).toHaveBeenLastCalledWith(600);
    // The page width held the board at 520px.
    boardWidth = 520;
    fireEvent.pointerUp(grip, { pointerId: 1, clientX: 1500, clientY: 1450 });
    flushFrames();
    expect(handle.onResizeEnd).toHaveBeenCalledWith(520);
  });

  // Review finding: a release while the pointer still moves (the drag never settled) stored the
  // size asked for instead of the size shown.
  it('stores what renders even when released mid-motion, before any frame settled', () => {
    const handle = makeHandle({ maxPx: 900, onResize: vi.fn() });
    const grip = renderGrip(handle);
    fireEvent.pointerDown(grip, { button: 0, pointerId: 1, clientX: 500, clientY: 450 });
    fireEvent.pointerMove(grip, { pointerId: 1, clientX: 900, clientY: 850, buttons: 1 });
    boardWidth = 700; // the page width holds the board here
    fireEvent.pointerUp(grip, { pointerId: 1, clientX: 900, clientY: 850 });
    flushFrames();
    expect(handle.onResizeEnd).toHaveBeenCalledWith(700);
  });

  it('a cancelled pointer keeps the size last shown, not the cancel coordinates', () => {
    const onResize = vi.fn((px: number) => {
      boardWidth = px;
    });
    const handle = makeHandle({ onResize });
    const grip = renderGrip(handle);
    fireEvent.pointerDown(grip, { button: 0, pointerId: 1, clientX: 500, clientY: 450 });
    fireEvent.pointerMove(grip, { pointerId: 1, clientX: 560, clientY: 510, buttons: 1 });
    flushFrames();
    fireEvent.pointerCancel(grip, { pointerId: 1, clientX: 0, clientY: 0 });
    flushFrames();
    expect(onResize).toHaveBeenLastCalledWith(460);
    expect(handle.onResizeEnd).toHaveBeenCalledWith(460);
  });

  it('a cancel before the board moved stores nothing', () => {
    const handle = makeHandle();
    const grip = renderGrip(handle);
    fireEvent.pointerDown(grip, { button: 0, pointerId: 1, clientX: 500, clientY: 450 });
    fireEvent.pointerCancel(grip, { pointerId: 1, clientX: 0, clientY: 0 });
    flushFrames();
    expect(handle.onResize).not.toHaveBeenCalled();
    expect(handle.onResizeEnd).not.toHaveBeenCalled();
  });

  it('ends a stale drag when a move arrives with the button up, so hovering never resizes', () => {
    const handle = makeHandle();
    const grip = renderGrip(handle);
    fireEvent.pointerDown(grip, { button: 0, pointerId: 1, clientX: 500, clientY: 450 });
    // The release happened elsewhere and never reached the grip.
    fireEvent.pointerMove(grip, { pointerId: 1, clientX: 600, clientY: 550, buttons: 0 });
    fireEvent.pointerMove(grip, { pointerId: 1, clientX: 650, clientY: 600, buttons: 0 });
    flushFrames();
    expect(handle.onResize).not.toHaveBeenCalled();
    expect(handle.onResizeEnd).not.toHaveBeenCalled();
  });

  it('a click without a move stores nothing; a double-click resets', () => {
    const handle = makeHandle();
    const grip = renderGrip(handle);
    fireEvent.pointerDown(grip, { button: 0, pointerId: 1, clientX: 500, clientY: 450 });
    fireEvent.pointerUp(grip, { pointerId: 1, clientX: 500, clientY: 450 });
    // Half a pixel of trackpad jitter is still a click.
    fireEvent.pointerDown(grip, { button: 0, pointerId: 1, clientX: 500, clientY: 450 });
    fireEvent.pointerUp(grip, { pointerId: 1, clientX: 500.5, clientY: 451 });
    flushFrames();
    expect(handle.onResize).not.toHaveBeenCalled();
    expect(handle.onResizeEnd).not.toHaveBeenCalled();
    fireEvent.doubleClick(grip);
    expect(handle.onReset).toHaveBeenCalledTimes(1);
  });

  // Regression (browser UAT): a quick drag released before its first animation frame was lost.
  it('applies a drag released before any frame ran', () => {
    const handle = makeHandle({
      onResize: vi.fn((px: number) => {
        boardWidth = px;
      }),
    });
    const grip = renderGrip(handle);
    fireEvent.pointerDown(grip, { button: 0, pointerId: 1, clientX: 495, clientY: 445 });
    fireEvent.pointerMove(grip, { pointerId: 1, clientX: 595, clientY: 505, buttons: 1 });
    fireEvent.pointerUp(grip, { pointerId: 1, clientX: 595, clientY: 505 });
    expect(handle.onResize).toHaveBeenLastCalledWith(480);
    flushFrames();
    expect(handle.onResizeEnd).toHaveBeenCalledWith(480);
  });

  it('ignores a right-button press', () => {
    const handle = makeHandle();
    const grip = renderGrip(handle);
    fireEvent.pointerDown(grip, { button: 2, pointerId: 1, clientX: 500, clientY: 450 });
    fireEvent.pointerMove(grip, { pointerId: 1, clientX: 600, clientY: 550 });
    flushFrames();
    expect(handle.onResize).not.toHaveBeenCalled();
  });
});
