/** BeltDialog: celebrates new Sparring belts, each with its colour, its row and what comes next (Phase 291). */

import type { ReactElement } from 'react';
import { CelebrationDialog } from '@/components/train/CelebrationDialog';
import { BeltIcon } from '@/components/train/sparring/belts/BeltIcon';
import { prefersReducedMotion } from '@/lib/confetti';
import { beltDialogTitle, beltName, celebrationAimCopy, isRowsHighest, rowRating } from '@/lib/sparringBelts';
import { useMuted } from '@/lib/sounds';
import { MEDAL_POP_STAGGER_MS } from '@/lib/trainMedals';
import type { SparringBeltKey } from '@/types/sparring';

export interface BeltDialogProps {
  open: boolean;
  belts: readonly SparringBeltKey[];
  /** Claimed or dismissed: either way the belts were seen. */
  onClose: () => void;
}

export function BeltDialog({ open, belts, onClose }: BeltDialogProps): ReactElement {
  const muted = useMuted();
  const reducedMotion = prefersReducedMotion();
  return (
    <CelebrationDialog
      open={open}
      title={beltDialogTitle(belts.length)}
      testId="sparring-belt-dialog"
      claimTestId="btn-sparring-belt-claim"
      sound="belt"
      muted={muted}
      reducedMotion={reducedMotion}
      onClaim={onClose}
      onDismiss={onClose}
    >
      <ul className="flex max-h-[60dvh] flex-col gap-4 overflow-y-auto">
        {belts.map((entry, index) => (
          <li
            key={`${entry.rung}-${entry.belt}`}
            className="flex flex-col items-center gap-1 text-center"
            data-testid={`sparring-belt-entry-${entry.rung}-${entry.belt}`}
          >
            <span
              className={reducedMotion ? 'inline-flex' : 'inline-flex animate-medal-pop'}
              style={reducedMotion ? undefined : { animationDelay: `${index * MEDAL_POP_STAGGER_MS}ms` }}
            >
              <BeltIcon belt={entry.belt} rung={entry.rung} className="w-48" />
            </span>
            <span className="font-medium">{`${beltName(entry.belt)}, ${rowRating(entry.rung)} bots`}</span>
            {isRowsHighest(entry, belts) && (
              <span className="text-sm text-muted-foreground">{celebrationAimCopy(entry.belt, entry.rung)}</span>
            )}
          </li>
        ))}
      </ul>
    </CelebrationDialog>
  );
}
