/**
 * Popover around the severity chip of a scored blunder on the Flaws card (D-16, D-18, 260-G2).
 * The trigger wraps the chip (the "Facepalm" or "Blunder" severity badge); the body explains the
 * facepalm score. Opening behavior and tracking live in ChipPopover.
 */

import type { ReactNode } from 'react';
import { ChipPopover } from '@/components/library/ChipPopover';
import { facepalmScoreLabel } from '@/lib/facepalm';
import type { BlunderTypeLine } from '@/types/blunderCheck';
import { FacepalmExplanation } from './FacepalmExplanation';

interface FacepalmBadgePopoverProps {
  /** Trigger testid; the content gets `${testId}-popover`. Numeric segments only after the prefix. */
  testId: string;
  /** Raw 0..1 facepalm score. */
  score: number;
  /** The blunder's type line; named in the aria-label and the popover body (266 D-15). */
  typeLine: BlunderTypeLine | null;
  /** The severity chip. */
  children: ReactNode;
}

export function FacepalmBadgePopover({ testId, score, typeLine, children }: FacepalmBadgePopoverProps) {
  return (
    <ChipPopover
      testId={testId}
      ariaLabel={facepalmScoreLabel(score, typeLine)}
      content={<FacepalmExplanation score={score} typeLine={typeLine} />}
    >
      {children}
    </ChipPopover>
  );
}
