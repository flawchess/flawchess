// @vitest-environment jsdom
/** The bot game's move list is numbered from the position the game started from (Phase 293). */
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';

import { MoveListPanel } from '../MoveListPanel';

Element.prototype.scrollIntoView = vi.fn();
afterEach(cleanup);

function renderMoves(moveHistory: string[], startFen?: string): string {
  render(
    <MoveListPanel
      moveHistory={moveHistory}
      startFen={startFen}
      liveGamePly={moveHistory.length}
      viewedPly={moveHistory.length}
      onViewPly={vi.fn()}
      onReturnToLive={vi.fn()}
    />,
  );
  return (screen.getByTestId('bot-move-list').textContent ?? '').replace(/\s+/g, '');
}

it('starts at move 1 from the standard start', () => {
  expect(renderMoves(['e4', 'e5', 'Nf3'])).toBe('1.e4e52.Nf3');
  expect(screen.getByTestId('move-2').getAttribute('aria-label')).toBe('Move 1. e5 (black)');
});

it('starts at the move of a White-to-move position', () => {
  expect(renderMoves(['O-O', 'Bc5'], 'r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4')).toBe(
    '4.O-OBc5',
  );
});

it('starts with a Black move from a Black-to-move position', () => {
  expect(
    renderMoves(['Nf6', 'O-O', 'Bc5'], 'r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3'),
  ).toBe('3...Nf64.O-OBc5');
  expect(screen.getByTestId('move-1').getAttribute('aria-label')).toBe('Move 3. Nf6 (black)');
});
