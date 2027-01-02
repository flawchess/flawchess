/**
 * The position a bot game will start from ("Play from here"), shown above the roster and above
 * the custom bot setup while the player picks an opponent.
 */
import type { ReactElement } from 'react';

import { MiniBoard } from '@/components/board/MiniBoard';
import { Button } from '@/components/ui/button';
import { sideToMoveLabel, type StartPosition } from '@/lib/playFromHere';

const BOARD_PX = 136;

export interface StartPositionCardProps {
  position: StartPosition;
  /** Drops the position: back to games from the standard start. */
  onClear: () => void;
}

export function StartPositionCard({ position, onClear }: StartPositionCardProps): ReactElement {
  return (
    <section data-testid="bots-start-position" className="flex items-center gap-4">
      <div className="shrink-0" data-testid="bots-start-position-board">
        <MiniBoard fen={position.fen} size={BOARD_PX} flipped={position.userColor === 'black'} />
      </div>
      <div className="flex min-w-0 flex-col items-start gap-2 text-sm">
        <h2 className="text-base font-semibold text-foreground">Play from this position</h2>
        <p className="text-muted-foreground">
          {sideToMoveLabel(position.fen)}. Pick a bot to play on against. The game is saved to your
          Library and counts in no statistics.
        </p>
        <Button variant="brand-outline" size="sm" data-testid="btn-clear-start-position" onClick={onClear}>
          Remove position
        </Button>
      </div>
    </section>
  );
}
