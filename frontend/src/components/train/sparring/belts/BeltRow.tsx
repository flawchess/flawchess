/** BeltRow: the line above a row of bots in Sparring's setup, with its belt and the next one (Phase 291 D-06).
 * The height is the same in every state, so nothing moves when the belts arrive. */

import type { ReactElement } from 'react';
import { BeltIcon } from '@/components/train/sparring/belts/BeltIcon';
import { beltName, currentBelt, rowAimCopy } from '@/lib/sparringBelts';
import type { Rung } from '@/lib/personas/personaRegistry';
import type { SparringBelt } from '@/types/sparring';

/** `belts` undefined: still loading, or they could not be read. Then the row claims nothing. */
export function BeltRow({ rung, belts }: { rung: Rung; belts: readonly SparringBelt[] | undefined }): ReactElement {
  const belt = belts === undefined ? null : currentBelt(belts, rung);
  return (
    <div className="flex h-11 items-center gap-3" data-testid={`sparring-belt-row-${rung}`}>
      <BeltIcon belt={belt} rung={rung} />
      {belt !== null && (
        <p className="min-w-0 text-sm leading-tight text-muted-foreground">
          <span className="block font-medium text-foreground">{beltName(belt)}</span>
          {rowAimCopy(belt)}
        </p>
      )}
    </div>
  );
}
