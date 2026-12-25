// @vitest-environment jsdom
import { act, cleanup, render } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { setTheme } from '@/lib/appTheme';
import { ChessBoard } from '../ChessBoard';
import { MiniBoard } from '../MiniBoard';

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  act(() => setTheme('classic'));
  localStorage.clear();
});

describe('board pieces by theme', () => {
  it.each(['chess-clock', 'exile', 'old-library', 'frozen-lake', 'zen-garden', 'flawchess-valley'] as const)('swaps in the %s set for all 12 pieces and back, on a mounted board', (theme) => {
    const { container } = render(<MiniBoard fen={START} />);
    expect(container.querySelectorAll('[data-piece] svg')).toHaveLength(32);

    act(() => setTheme(theme));
    const pictures = [...container.querySelectorAll<HTMLImageElement>('[data-piece] img')];
    expect(pictures).toHaveLength(32);
    expect(new Set(pictures.map((img) => img.src)).size).toBe(12);
    expect(pictures.every((img) => img.src.includes(`/themes/${theme}/`))).toBe(true);
    // The browser's own image drag would take the gesture away from dnd-kit.
    expect(pictures.every((img) => img.getAttribute('draggable') === 'false')).toBe(true);

    act(() => setTheme('classic'));
    expect(container.querySelectorAll('[data-piece] svg')).toHaveLength(32);
  });

  it('draws arrows as beams in the arrow\'s own color, and as plain arrows in Classic', () => {
    const arrows = [{ from: 'e2', to: 'e4', color: 'rgb(1, 2, 3)' }];
    const { container } = render(<MiniBoard fen={START} arrows={arrows} />);
    const overlay = container.querySelector('[data-testid="mini-board-arrow-overlay"]')!;
    expect(overlay.querySelectorAll(':scope > path[fill="rgb(1, 2, 3)"]')).toHaveLength(1);
    expect(overlay.querySelector('[data-beam]')).toBeNull();

    act(() => setTheme('exile'));
    const beams = [...overlay.querySelectorAll<SVGGElement>('[data-beam]')];
    expect(beams.map((beam) => beam.style.getPropertyValue('--beam'))).toEqual(['rgb(1, 2, 3)']);
    expect(overlay.querySelectorAll(':scope > path')).toHaveLength(0);
  });

  // The color says what an arrow means, so every look has to be filled with it.
  it.each([
    ['chess-clock', 'lcd'],
    ['old-library', 'clock-hand'],
    ['frozen-lake', 'ice'],
    ['zen-garden', 'brush'],
    ['flawchess-valley', 'comic'],
  ] as const)('draws the %s arrows in their own look and color, one color or two', (theme, look) => {
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(400);
    act(() => setTheme(theme));
    const { container } = render(
      <>
        <MiniBoard fen={START} arrows={[{ from: 'e2', to: 'e4', color: 'red' }]} />
        <ChessBoard
          position={START}
          onPieceDrop={() => false}
          arrows={[
            { startSquare: 'g1', endSquare: 'f3', color: 'green', width: 0 },
            { startSquare: 'e2', endSquare: 'e4', color: 'red', hatchColor: 'blue', width: 1 },
          ]}
        />
      </>,
    );
    const drawn = [...container.querySelectorAll<SVGGElement>('[data-arrow]')];
    expect(drawn.map((arrow) => arrow.dataset.arrow)).toEqual([look, look, look]);
    expect(drawn.map((arrow) => arrow.style.getPropertyValue('--arrow')).sort()).toEqual(['green', 'red', 'red']);
    expect(drawn.every((arrow) => arrow.querySelectorAll('.arrow-fill').length === 1)).toBe(true);
    expect(drawn.map((arrow) => arrow.querySelectorAll('.arrow-second, .arrow-fill-second').length).sort()).toEqual([0, 0, 1]);
    expect(drawn.some((arrow) => arrow.innerHTML.includes('NaN'))).toBe(false);
  });

  it('gives a two-color beam both colors', () => {
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(400);
    act(() => setTheme('exile'));
    const { container } = render(
      <ChessBoard
        position={START}
        onPieceDrop={() => false}
        arrows={[{ startSquare: 'e2', endSquare: 'e4', color: 'red', hatchColor: 'blue', width: 0.5 }]}
      />,
    );
    const beam = container.querySelector<SVGGElement>('[data-beam]')!;
    expect(beam.style.getPropertyValue('--beam-second')).toBe('blue');
    expect(beam.querySelectorAll('.beam-rim-second')).toHaveLength(1);
  });

  it('hands the highlight color to the theme CSS on both kinds of board', () => {
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(400);
    const move = { lastMove: { from: 'e2', to: 'e4' }, lastMoveColor: 'rgb(1, 2, 3)' };
    const { container } = render(
      <>
        <MiniBoard fen={START} {...move} />
        <ChessBoard position={START} onPieceDrop={() => false} {...move} />
      </>,
    );
    // The selector Exile's glow uses in index.css.
    const tinted = [...container.querySelectorAll<HTMLElement>("[data-square] > [style*='--square-highlight']")];
    expect(tinted.map((el) => el.parentElement!.dataset.square).sort()).toEqual(['e2', 'e2', 'e4', 'e4']);
    expect(tinted.every((el) => el.style.getPropertyValue('--square-highlight') === 'rgb(1, 2, 3)')).toBe(true);
    expect(tinted.every((el) => el.style.backgroundColor === 'rgb(1, 2, 3)')).toBe(true);
  });

  it('puts the backdrop behind the board', () => {
    const { container } = render(<MiniBoard fen={START} />);
    const backdrop = container.querySelector('.board-backdrop-mini');
    const square = container.querySelector('[data-square]');
    expect(backdrop!.compareDocumentPosition(square!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});
