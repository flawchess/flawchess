import type { ReactElement, ReactNode, RefObject } from 'react';
import { AnalysisPlayerBar, BoardHeaderRow, BoardFooterRow } from '@/components/analysis/AnalysisPlayerBar';
import type { AnalysisPlayerBarProps } from '@/components/analysis/AnalysisPlayerBar';
import { BOARD_EVAL_BARS_ALLOWANCE_PX } from '@/components/board/boardSize';

/**
 * AnalysisBoardStage — the phone board row and the two-column layout's JS-sized board column.
 */

// Player-bar props shared by every `<AnalysisPlayerBar>` render call in this file — the
// same "resolved once, threaded as a bag" shape `Analysis.tsx` itself uses for
// `flawChessCardProps`.
type SharedPlayerBarProps = Pick<
  AnalysisPlayerBarProps,
  'pastedHeaders' | 'gameData' | 'playerClocks' | 'position'
>;

// ─── BoardRow ───────────────────────────────────────────────────────────────────

export type BoardRowProps = {
  leftEvalBar: ReactNode;
  board: ReactNode;
  rightEvalBar: ReactNode;
  containerRef: RefObject<HTMLDivElement | null>;
};

// Mobile board row — purely width-driven square that fills the takeover width. No
// heightRef: the mobile page scrolls (no viewport height lock), so the board sizes
// to its flex-1 container width alone. The bars (items-stretch) match the board's
// height and the board fills its container, so the bars hug it. Desktop uses the
// JS-sized stage (`DesktopBoardStage`) instead.
export function BoardRow({ leftEvalBar, board, rightEvalBar, containerRef }: BoardRowProps): ReactElement {
  return (
    <div className="flex flex-row items-stretch gap-2">
      {leftEvalBar}
      <div ref={containerRef} data-testid="analysis-board" tabIndex={0} className="min-w-0 flex-1">
        {board}
      </div>
      {rightEvalBar}
    </div>
  );
}

// ─── DesktopBoardStage ──────────────────────────────────────────────────────────

export type DesktopBoardStageProps = {
  boardStageRef: RefObject<HTMLDivElement | null>;
  boardWidth: number | null;
  leftEvalBar: ReactNode;
  rightEvalBar: ReactNode;
  board: ReactNode;
  containerRef: RefObject<HTMLDivElement | null>;
  flawChessEnabled: boolean;
  showPlayerBars: boolean;
  topPlayerColor: 'white' | 'black';
  bottomPlayerColor: 'white' | 'black';
  sharedPlayerBarProps: SharedPlayerBarProps;
};

/** The row above the board is at least 28px (its height with player bars at the phone type
 *  scale), in free play too, so the board doesn't move when a pasted PGN adds the player rows. */
const BOARD_HEADER_ROW_MIN_CLASS = 'flex min-h-7 flex-col justify-center';

// The two-column layout's board column. The outer div is the measured "stage" (see
// `useBoardStageSize`); inside sits ONE tight, centered group: source caps + top player, the
// board flanked by its two eval bars and the bottom player. The board controls are not here: from
// lg they sit at the bottom of the right panel (Phase 267 UAT), below it in the phone footer. The
// board is JS-sized so the eval bars are exactly as tall as the board and sit flush to its
// edges (gap-2), and the group fits the screen height (Phase 267: the eval chart and the tags
// left this column for the Moves and Stats tabs). The group's width follows the board+bars row
// (maxWidth = boardWidth + bars allowance), so the caps and player rows align to the board edges.
export function DesktopBoardStage({
  boardStageRef,
  boardWidth,
  leftEvalBar,
  rightEvalBar,
  board,
  containerRef,
  flawChessEnabled,
  showPlayerBars,
  topPlayerColor,
  bottomPlayerColor,
  sharedPlayerBarProps,
}: DesktopBoardStageProps): ReactElement {
  return (
    <div ref={boardStageRef} className="flex w-full min-w-0 shrink-0 flex-col items-center">
      <div
        className="flex w-full flex-col items-center gap-2"
        style={{ maxWidth: boardWidth ? boardWidth + BOARD_EVAL_BARS_ALLOWANCE_PX : undefined }}
      >
        {/* Source caps (Maia/SF) over the bars + top player (game mode, or an
            ephemeral pasted PGN). */}
        <div className={`w-full ${BOARD_HEADER_ROW_MIN_CLASS}`}>
          <BoardHeaderRow
            flawChessEnabled={flawChessEnabled}
            showPlayerBars={showPlayerBars}
            color={topPlayerColor}
            {...sharedPlayerBarProps}
          />
        </div>

        {/* Board flanked by its two eval bars — all three exactly boardWidth tall. */}
        <div className="flex flex-row items-center gap-2">
          <div className="w-5 shrink-0" style={{ height: boardWidth ?? undefined }}>
            {leftEvalBar}
          </div>
          <div
            ref={containerRef}
            data-testid="analysis-board"
            tabIndex={0}
            style={{ width: boardWidth ?? undefined, height: boardWidth ?? undefined }}
          >
            {board}
          </div>
          <div className="w-5 shrink-0" style={{ height: boardWidth ?? undefined }}>
            {rightEvalBar}
          </div>
        </div>

        {/* Bottom player (game mode, or an ephemeral pasted PGN). */}
        {showPlayerBars && (
          <div className="w-full">
            <BoardFooterRow
              player={<AnalysisPlayerBar color={bottomPlayerColor} {...sharedPlayerBarProps} />}
            />
          </div>
        )}
      </div>
    </div>
  );
}
