/**
 * ThreatArrowBoard: the arrow-input board of Threat Check (Phase 273, D-11, D-24).
 *
 * Prop-driven, no window or session state, so the routine game (SEED-261204-eji) can reuse it.
 * The question position has the player to move; the answer is the OPPONENT move the player
 * fears. Dragging or tap-tapping an opponent piece to a square it could move to once the player
 * passes calls `onArrow` with that move. The piece never moves: every drop is refused.
 */

import { useCallback } from 'react';
import type { ReactElement } from 'react';
import { ChessBoard } from '@/components/board/ChessBoard';
import type { BoardArrow } from '@/components/board/ChessBoard';
import type { BoardResizeHandle } from '@/hooks/useBoardResize';
import { uciToSquares } from '@/lib/sanToSquares';
import { opponentArrowUci } from '@/lib/threatCheckDrill';

/** The board's own piece animation, a little under the drill's per-move pace. */
const PIECE_ANIMATION_MS = 300;

export interface ThreatArrowBoardProps {
  fen: string;
  orientation: 'white' | 'black';
  /** The move that led to the position, highlighted. */
  lastMoveUci: string | null;
  arrows: BoardArrow[];
  /** False outside a question: drops and taps do nothing. */
  inputEnabled: boolean;
  onArrow: (uci: string) => void;
  maxWidth: number;
  resize?: BoardResizeHandle;
}

export function ThreatArrowBoard({
  fen,
  orientation,
  lastMoveUci,
  arrows,
  inputEnabled,
  onArrow,
  maxWidth,
  resize,
}: ThreatArrowBoardProps): ReactElement {
  const handleDrop = useCallback(
    (from: string, to: string): boolean => {
      if (!inputEnabled) return false;
      const uci = opponentArrowUci(fen, from, to);
      if (uci !== null) onArrow(uci);
      // Refused either way: the piece stays where it is (D-11).
      return false;
    },
    [fen, inputEnabled, onArrow],
  );
  return (
    <div className="w-full" data-testid="threat-check-board">
      <ChessBoard
        id="chessboard"
        position={fen}
        onPieceDrop={handleDrop}
        flipped={orientation === 'black'}
        lastMove={uciToSquares(lastMoveUci)}
        arrows={arrows}
        maxWidth={maxWidth}
        animationDurationInMs={PIECE_ANIMATION_MS}
        resize={resize}
      />
    </div>
  );
}
