// @vitest-environment jsdom
/**
 * Two taps on the board: a refused move onto a piece selects that piece, unless the meaning of a tap
 * has changed with it (`selectionKey`, Phase 288: an arrow drawn onto the player's own piece).
 */
import { useState } from 'react';
import type { ReactElement } from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ChessBoard } from '../ChessBoard';

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const onPieceDrop = vi.fn();

/** Every drop is refused; with `advances`, it also ends the question it answered. */
function Board({ advances }: { advances: boolean }): ReactElement {
  const [phase, setPhase] = useState('threat');
  return (
    <ChessBoard
      position={START_FEN}
      selectionKey={phase}
      onPieceDrop={(from, to) => {
        onPieceDrop(from, to);
        if (advances) setPhase('move');
        return false;
      }}
    />
  );
}
const tap = (square: string): void => void fireEvent.click(screen.getByTestId(`square-${square}`));

beforeEach(() => {
  // jsdom measures nothing, and a board without a width draws no squares.
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(400);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  onPieceDrop.mockClear();
});

it('a refused move onto a piece selects that piece', () => {
  render(<Board advances={false} />);
  for (const square of ['g8', 'f2', 'f3']) tap(square);
  expect(onPieceDrop.mock.calls).toEqual([['g8', 'f2'], ['f2', 'f3']]);
});

it('after a drop that answered the question, the next tap starts a new move', () => {
  render(<Board advances />);
  for (const square of ['g8', 'f2', 'f2', 'f3']) tap(square);
  expect(onPieceDrop.mock.calls).toEqual([['g8', 'f2'], ['f2', 'f3']]);
});
