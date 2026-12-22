/**
 * Board coordinates in the lichess layout (Phase 268 D-04, D-12): rank numbers at the top-right
 * of the right-hand file, file letters at the bottom-left of the bottom rank, both relative to
 * the viewer. The bottom-right corner of the board stays free for the resize grip.
 *
 * react-chessboard only draws rank numbers inside the first file's squares, so its notation is
 * off and this pointer-transparent layer draws the labels over the board instead: weight 600 in
 * the opposite square's color for contrast, at the project's 14px minimum (the library's were 13px).
 */

import type { CSSProperties, ReactElement } from 'react';
import { BOARD_DARK_SQUARE, BOARD_LIGHT_SQUARE } from '../../lib/theme';

const FILES = 'abcdefgh';
const BOARD_SQUARES = 8;
const COORD_FONT_PX = 14;
const COORD_FONT_WEIGHT = 600;
/** Inset of a rank number from its square's top and right edges. */
const RANK_INSET_TOP_PX = 2;
const RANK_INSET_RIGHT_PX = 3;
/** Inset of a file letter from its square's left and bottom edges. */
const FILE_INSET_LEFT_PX = 3;
const FILE_INSET_BOTTOM_PX = 1;

/** a1 is dark: a square is dark when its file index plus rank index (both from 0) is even. */
function isDarkSquare(fileIndex: number, rank: number): boolean {
  return (fileIndex + rank - 1) % 2 === 0;
}

function labelColor(fileIndex: number, rank: number): string {
  return isDarkSquare(fileIndex, rank) ? BOARD_LIGHT_SQUARE : BOARD_DARK_SQUARE;
}

const LABEL_BASE_STYLE: CSSProperties = {
  position: 'absolute',
  fontSize: COORD_FONT_PX,
  fontWeight: COORD_FONT_WEIGHT,
  lineHeight: 'normal',
  userSelect: 'none',
};

export function BoardCoordinates({ boardWidth, flipped }: { boardWidth: number; flipped: boolean }): ReactElement {
  const sq = boardWidth / BOARD_SQUARES;
  const rightFileIndex = flipped ? 0 : BOARD_SQUARES - 1;
  const bottomRank = flipped ? BOARD_SQUARES : 1;
  const rows = Array.from({ length: BOARD_SQUARES }, (_, i) => i);
  return (
    <div
      aria-hidden="true"
      className="board-coordinates"
      data-testid="board-coordinates"
      style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}
    >
      {rows.map((row) => {
        // Visual row 0 is the top of the board.
        const rank = flipped ? row + 1 : BOARD_SQUARES - row;
        return (
          <span
            key={`rank-${rank}`}
            data-testid={`board-coord-rank-${rank}`}
            style={{
              ...LABEL_BASE_STYLE,
              top: row * sq + RANK_INSET_TOP_PX,
              right: RANK_INSET_RIGHT_PX,
              color: labelColor(rightFileIndex, rank),
            }}
          >
            {rank}
          </span>
        );
      })}
      {rows.map((col) => {
        // Visual column 0 is the left edge of the board.
        const fileIndex = flipped ? BOARD_SQUARES - 1 - col : col;
        const file = FILES.charAt(fileIndex);
        return (
          <span
            key={`file-${file}`}
            data-testid={`board-coord-file-${file}`}
            style={{
              ...LABEL_BASE_STYLE,
              left: col * sq + FILE_INSET_LEFT_PX,
              bottom: FILE_INSET_BOTTOM_PX,
              color: labelColor(fileIndex, bottomRank),
            }}
          >
            {file}
          </span>
        );
      })}
    </div>
  );
}
