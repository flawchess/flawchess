import { Chessboard } from 'react-chessboard';
import { darkSquareStyle, lightSquareStyle } from '../../lib/theme';
import { BoardBackdrop } from '../board/BoardBackdrop';
import { useBoardPieces } from '../board/useBoardPieces';

interface BookmarkMiniBoardProps {
  fen: string;
  flipped?: boolean;
  size?: number;
}

/**
 * Reusable read-only mini chess board thumbnail for opening bookmark suggestions.
 */
export function BookmarkMiniBoard({ fen, flipped = false, size = 100 }: BookmarkMiniBoardProps) {
  const pieceOptions = useBoardPieces();
  return (
    <div
      data-testid="mini-board"
      style={{ width: size, height: size, flexShrink: 0 }}
      className="pointer-events-none relative"
    >
      <BoardBackdrop mini />
      <Chessboard
        options={{
          ...pieceOptions,
          position: fen,
          boardOrientation: flipped ? 'black' : 'white',
          boardStyle: { width: size, height: size },
          darkSquareStyle,
          lightSquareStyle,
          showNotation: false,
          allowDragging: false,
          showAnimations: false,
        }}
      />
    </div>
  );
}
