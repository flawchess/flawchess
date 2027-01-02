import { useEffect } from 'react';
import type { ReactElement } from 'react';
import { HorizontalMoveList } from '@/components/board/HorizontalMoveList';
import type { HorizontalMoveItem } from '@/components/board/HorizontalMoveList';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { trackFeature } from '@/lib/analytics';
import { plyFromFen } from '@/lib/gamePlies';

interface MoveListPanelProps {
  moveHistory: string[];
  /** The position the game started from; missing for the standard start. The moves are numbered
   * from it. */
  startFen?: string;
  /** Ply of the actual live game position (never moves except via new moves). */
  liveGamePly: number;
  /** Ply currently displayed on the board — may differ from liveGamePly during
   * view-only scroll-back. */
  viewedPly: number;
  /** Navigate the displayed (view-only) position without affecting the live game. */
  onViewPly: (ply: number) => void;
  /** Snap the displayed position back to the live game position. */
  onReturnToLive: () => void;
  /** Flex-fill the parent's height instead of the compact fixed-height box.
   * Used by the desktop side column so the move-list box bottom aligns with
   * the board's bottom (the parent must be a flex column with a defined
   * height). */
  fillHeight?: boolean;
}

/**
 * Linear SAN move list for the bot-game board. Reuses
 * MoveList.tsx's item-mapping shape near-verbatim; the active-ply highlight
 * always marks the LIVE game position (brand-brown), while
 * clicking a row or using arrow keys navigates a separate view-only
 * `viewedPly` cursor — the board never disables silently, a "Return to live
 * position" affordance is always shown while scrolled back.
 */
export function MoveListPanel({
  moveHistory,
  startFen,
  liveGamePly,
  viewedPly,
  onViewPly,
  onReturnToLive,
  fillHeight = false,
}: MoveListPanelProps): ReactElement {
  const isScrolledBack = viewedPly !== liveGamePly;

  // Arrow-key view-only scroll-back — guarded against capturing keys while
  // typing in an input/textarea/select, mirroring useChessGame.ts's precedent.
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent): void => {
      const tag = (e.target as HTMLElement).tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;

      if (e.key === 'ArrowLeft') {
        e.preventDefault();
        onViewPly(Math.max(0, viewedPly - 1));
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        onViewPly(Math.min(liveGamePly, viewedPly + 1));
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [viewedPly, liveGamePly, onViewPly]);

  const startPly = plyFromFen(startFen);
  const items: HorizontalMoveItem[] = moveHistory.map((san, idx) => {
    const ply = idx + 1;
    const isWhite = (startPly + idx) % 2 === 0;
    const moveNumber = Math.floor((startPly + idx) / 2) + 1;
    return {
      key: ply,
      ply,
      // Black's moves need a number only when the list begins with one.
      numberLabel: isWhite ? `${moveNumber}.` : idx === 0 ? `${moveNumber}...` : null,
      san,
      // The active highlight always marks the LIVE game position, not the
      // view-only scroll-back cursor.
      isCurrent: liveGamePly === ply,
      testId: `move-${ply}`,
      ariaLabel: `Move ${moveNumber}. ${san} (${isWhite ? 'white' : 'black'})`,
    };
  });

  return (
    <div className={cn('flex flex-col gap-2', fillHeight && 'min-h-0 flex-1')}>
      <HorizontalMoveList
        items={items}
        onMoveClick={onViewPly}
        testId="bot-move-list"
        activeItemClassName="bg-brand-brown/10 text-foreground hover:bg-brand-brown/15"
        // Fill the parent's height in the desktop side column so the box bottom
        // aligns with the board's bottom; compact fixed height otherwise.
        heightClass={fillHeight ? 'min-h-0 flex-1' : 'h-12 sm:h-18'}
      />
      {isScrolledBack && (
        <Button
          variant="link"
          size="sm"
          className="self-start text-sm"
          onClick={() => {
            onReturnToLive();
            trackFeature('action', { target: 'bot-return-live' });
          }}
          data-testid="btn-return-live"
        >
          Return to live position
        </Button>
      )}
    </div>
  );
}
