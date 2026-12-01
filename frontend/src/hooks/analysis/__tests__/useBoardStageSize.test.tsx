// @vitest-environment jsdom
/**
 * The two-column layout fits its board to the height left on screen (Phase 267): below lg above
 * the pinned phone footer, from lg above the page's bottom padding, with the board column's width
 * share as the other bound. jsdom has no layout, so the boxes are stubbed. The phone-frame sizes
 * were measured on a Galaxy Z Fold8 in landscape (933x617 between the OS status bar and taskbar).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { useRef } from 'react';
import { useBoardStageSize } from '../useBoardStageSize';

const STAGE_TOP = 8;
/** `<main>` without its padding. */
const MAIN_WIDTH = 885;
const STAGE_WIDTH = 521;
const FOOTER_CLEARANCE = 76;
const DESKTOP_BOTTOM_PADDING = 16;
/** Group height minus board height: source caps, player rows, controls, gaps. */
const CHROME = 138;
const BOARD_BOX = 441;
const GAP = 16;
const EVAL_BARS = 56;
const PANEL_MIN = 360;
const PHONE_FRAME_COLUMN_SHARE = 0.6;

let viewportHeight = 617;
let mainWidth = MAIN_WIDTH;
let stageWidth = STAGE_WIDTH;

function Probe({
  isDesktopFrame = false,
  fitsHeight = true,
  bottomPadding = FOOTER_CLEARANCE,
}: {
  isDesktopFrame?: boolean;
  fitsHeight?: boolean;
  bottomPadding?: number;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const { boardStageRef, boardFitWidth, fillHeight } = useBoardStageSize({
    layoutMode: 'twoColumn',
    containerRef,
    isGameMode: true,
    isDesktopFrame,
    fitsHeight,
    gameData: undefined,
  });
  return (
    <main style={{ paddingBottom: bottomPadding }}>
      <div ref={boardStageRef} data-box="stage">
        <div data-box="group">
          <div ref={containerRef} data-box="board" />
        </div>
      </div>
      <output data-testid="board-width">{boardFitWidth}</output>
      <output data-testid="fill-height">{fillHeight}</output>
    </main>
  );
}

beforeEach(() => {
  viewportHeight = 617;
  mainWidth = MAIN_WIDTH;
  stageWidth = STAGE_WIDTH;
  vi.stubGlobal(
    'matchMedia',
    vi.fn(() => ({ matches: false })),
  );
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  );
  const heights: Record<string, number> = { group: BOARD_BOX + CHROME, board: BOARD_BOX };
  vi.spyOn(Element.prototype, 'clientHeight', 'get').mockImplementation(function (this: Element) {
    if (this === document.documentElement) return viewportHeight;
    return heights[(this as HTMLElement).dataset.box ?? ''] ?? 0;
  });
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockImplementation(function (this: Element) {
    return this.tagName === 'MAIN' ? mainWidth : stageWidth;
  });
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({ top: STAGE_TOP } as DOMRect);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function boardWidth(): number {
  return Number(screen.getByTestId('board-width').textContent);
}

describe('useBoardStageSize: below lg (pinned phone footer)', () => {
  it('fits the board and the rows around it above the footer', () => {
    render(<Probe />);
    expect(boardWidth()).toBe(viewportHeight - STAGE_TOP - CHROME - FOOTER_CLEARANCE);
    expect(Number(screen.getByTestId('fill-height').textContent)).toBe(viewportHeight - STAGE_TOP - FOOTER_CLEARANCE);
  });

  it('is width-driven with the footer in flow (a phone held sideways)', () => {
    stageWidth = 300;
    render(<Probe fitsHeight={false} />);
    expect(boardWidth()).toBe(Math.floor((MAIN_WIDTH - GAP) * PHONE_FRAME_COLUMN_SHARE - EVAL_BARS));
  });

  it('takes its width budget from the page, not from its own column', () => {
    // The column is only as wide as the board: a budget read from it would shrink the board
    // a bit more on every measurement.
    stageWidth = 300;
    render(<Probe />);
    expect(boardWidth()).toBe(viewportHeight - STAGE_TOP - CHROME - FOOTER_CLEARANCE);
  });

  it('stops at the 280px floor on a very short screen (the page scrolls)', () => {
    viewportHeight = 400;
    render(<Probe />);
    expect(boardWidth()).toBe(280);
  });
});

describe('useBoardStageSize: from lg (D-08)', () => {
  it('fits the height left above the page bottom padding', () => {
    mainWidth = 2000;
    render(<Probe isDesktopFrame bottomPadding={DESKTOP_BOTTOM_PADDING} />);
    expect(boardWidth()).toBe(viewportHeight - STAGE_TOP - CHROME - DESKTOP_BOTTOM_PADDING);
  });

  it('leaves the right panel its 360px minimum', () => {
    viewportHeight = 2000;
    render(<Probe isDesktopFrame bottomPadding={DESKTOP_BOTTOM_PADDING} />);
    expect(boardWidth()).toBe(MAIN_WIDTH - GAP - PANEL_MIN - EVAL_BARS);
  });

  // Phase 268: the 960px default ceiling and the user's grip size are applied by the page
  // (useBoardResize), so the stage reports the full screen fit.
  it('has no ceiling of its own from lg', () => {
    viewportHeight = 3000;
    mainWidth = 4000;
    render(<Probe isDesktopFrame bottomPadding={DESKTOP_BOTTOM_PADDING} />);
    expect(boardWidth()).toBe(
      Math.min(mainWidth - GAP - PANEL_MIN - EVAL_BARS, viewportHeight - STAGE_TOP - CHROME - DESKTOP_BOTTOM_PADDING),
    );
    expect(boardWidth()).toBeGreaterThan(960);
  });
});
