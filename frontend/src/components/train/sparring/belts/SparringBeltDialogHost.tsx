/**
 * SparringBeltDialogHost: celebrates the belts nobody has celebrated yet, on any Train tab (Phase 291 D-04):
 * the game's last grades came late, the player left early, or was offline. Built like
 * `TrainMedalDialogHost`, which mounts it once no medal is left to show (D-05); see there for the frozen list,
 * the impersonation guard and why a failed read shows nothing. Guests earn belts too.
 */

import { useState } from 'react';
import type { ReactElement } from 'react';
import { BeltDialog } from '@/components/train/sparring/belts/BeltDialog';
import { useCelebrateBelts, useSparringBelts } from '@/hooks/useSparringBelts';
import { useUserProfile } from '@/hooks/useUserProfile';
import type { SparringBelt } from '@/types/sparring';

/** The player opened something before the belts arrived, such as a bot's setup. */
function isAnotherDialogOpen(): boolean {
  return document.querySelector('[role="dialog"][data-state="open"]') !== null;
}

export function SparringBeltDialogHost(): ReactElement {
  const { data: profile } = useUserProfile();
  const isImpersonating = (profile?.impersonation ?? null) !== null;
  const belts = useSparringBelts({ enabled: profile !== undefined && !isImpersonating });
  const celebrate = useCelebrateBelts();
  const [closed, setClosed] = useState(false);
  const [shown, setShown] = useState<readonly SparringBelt[]>([]);

  const fresh = belts.data?.belts.filter((entry) => !entry.celebrated) ?? [];
  const isDue = !closed && !isImpersonating && belts.isFetchedAfterMount && fresh.length > 0;
  const isFirst = isDue && shown.length === 0;
  // Never on top of another dialog: these belts stay new and wait for the next visit.
  const isBlocked = isFirst && isAnotherDialogOpen();
  const open = isDue && !isBlocked;
  if (isBlocked) setClosed(true);
  // The list as it was when the dialog opened, also while it fades out.
  else if (isFirst) setShown(fresh);

  return (
    <BeltDialog
      open={open}
      belts={shown.length === 0 ? fresh : shown}
      onClose={() => {
        setClosed(true);
        celebrate.mutate(shown.map(({ rung, belt }) => ({ rung, belt })));
      }}
    />
  );
}
