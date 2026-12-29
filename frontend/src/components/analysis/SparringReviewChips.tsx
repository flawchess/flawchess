/**
 * The points of a Sparring game on the analysis board (Phase 288, D-71 to D-73): a turn's chip in the
 * move list, and the turn's breakdown in the move info strip. Presentational; the state is
 * `useSparringReview`'s.
 */

import type { CSSProperties, ReactElement, ReactNode } from 'react';
import { pointsShareColors, signedPoints } from '@/components/train/trainPointsColors';
import type { SparringMoveChip } from '@/hooks/analysis/useSparringReview';
import { isEmptyPart } from '@/lib/sparringRoutine';
import type { ReviewPart, TurnBreakdown } from '@/lib/sparringReview';
import { cn } from '@/lib/utils';
import type { SparringPoints } from '@/types/sparring';

// leading-5!: the phone frame's .text-sm line height would make the pill taller than its row.
const PILL_CLASS = 'rounded-full px-1.5 text-sm leading-5! font-semibold tabular-nums';

function pillStyle(points: SparringPoints): CSSProperties {
  const { bg, fg } = pointsShareColors(points);
  return { backgroundColor: bg, color: fg };
}

/** "2/4" behind the player's move. */
export function SparringTurnChip({
  chip: { ply, points, isSelected },
  onClick,
  onHover,
}: {
  chip: SparringMoveChip;
  onClick: (ply: number) => void;
  onHover: (ply: number | null) => void;
}): ReactElement {
  return (
    <button
      type="button"
      className={cn(
        PILL_CLASS,
        'shrink-0 cursor-pointer transition-opacity hover:opacity-85',
        isSelected && 'ring-2 ring-foreground',
      )}
      style={pillStyle(points)}
      aria-label={`Sparring: ${points.scored} of ${points.possible} points`}
      aria-pressed={isSelected}
      data-testid={`sparring-turn-chip-${ply}`}
      onClick={() => onClick(ply)}
      // Not onPointerEnter: that also fires when the list scrolls a chip under a resting mouse. Not for a
      // tap, which would leave the chip "hovered" for good.
      onPointerMove={(event) => {
        if (event.pointerType === 'mouse') onHover(ply);
      }}
      onPointerLeave={() => onHover(null)}
    >
      {points.scored}/{points.possible}
    </button>
  );
}

function Part({ part: { key, text, points } }: { part: ReviewPart }): ReactElement {
  return (
    <span className="whitespace-nowrap" data-testid={`sparring-turn-${key}`}>
      {text}
      {!isEmptyPart(points) && (
        <>
          {' '}
          <span className={PILL_CLASS} style={pillStyle(points)}>
            {signedPoints(points.scored)}
          </span>
        </>
      )}
    </span>
  );
}

/** The strip's text: what each part of the turn was worth, in the order they were asked. The move stands
 * right before its own part and never first: "Bxf7 False alarm" read as a verdict on Bxf7 (D-73). */
export function SparringBreakdown({
  turn: { moveText, parts },
  isPreview,
  pendingBadge,
}: {
  turn: TurnBreakdown;
  /** Under the mouse: never higher than the strip's two lines, which `ExplainBar` explains. */
  isPreview: boolean;
  /** "Analyzing" on a phone: at the end of the last line, on its own line only when that is full. */
  pendingBadge?: ReactNode;
}): ReactElement {
  const movePart = parts.find((part) => part.key === 'move');
  return (
    <span
      className={cn(
        'flex min-w-0 flex-1 flex-wrap items-center gap-x-2 text-sm leading-5! text-foreground',
        isPreview && 'max-h-10 overflow-hidden',
      )}
      data-testid="sparring-turn-breakdown"
    >
      {parts
        .filter((part) => part !== movePart)
        .map((part) => (
          <Part key={part.key} part={part} />
        ))}
      {/* One item, so that a line break never parts the move from its verdict. */}
      <span className="flex items-center gap-x-2 empty:hidden">
        {moveText !== null && <span className="font-mono font-bold whitespace-nowrap">{moveText}</span>}
        {movePart !== undefined && <Part part={movePart} />}
      </span>
      {!isPreview && pendingBadge != null && <span className="ml-auto flex shrink-0">{pendingBadge}</span>}
    </span>
  );
}
