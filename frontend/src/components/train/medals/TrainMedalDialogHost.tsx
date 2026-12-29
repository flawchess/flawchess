/**
 * TrainMedalDialogHost — fetches the user's unclaimed weekly medals and shows
 * the claim dialog.
 *
 * Mounted by the Train page layout (Train.tsx) outside the immersive views
 * (the solve loop, the score screen and a restored reveal), so it opens on any
 * tab and never over a session, and never fetches for guests. It
 * opens once per mount, when the list fetched AFTER this mount is non-empty:
 * `isFetchedAfterMount` rules out a stale cache entry showing medals that were
 * already claimed. Claim and dismiss both close it for the visit and POST the
 * shown keys once; a failed POST leaves the medals unclaimed, so they come back
 * next visit.
 *
 * Impersonation guard: under an admin impersonation session the host neither
 * fetches nor opens, so an admin cannot consume the user's celebration.
 *
 * leaderboard_hidden is deliberately not consulted; a viewer hidden now
 * still gets their own dialog.
 *
 * No isError UI: a failed read must not put an error on the landing, and the
 * global QueryCache/MutationCache onError already reports it to Sentry. No
 * analytics call either: the celebrated_at row is the record.
 */
import { useState } from 'react';
import type { ReactElement, ReactNode } from 'react';
import { MedalClaimDialog } from '@/components/train/medals/MedalClaimDialog';
import { useClaimMedals, useUnclaimedMedals } from '@/hooks/useTrainMedals';
import { useUserProfile } from '@/hooks/useUserProfile';
import { prefersReducedMotion } from '@/lib/confetti';
import { useMuted } from '@/lib/sounds';
import type { MedalKey, UnclaimedMedal } from '@/types/train';

export interface TrainMedalDialogHostProps {
  isGuest: boolean;
  /** Mounted once no medal is left to show, so that its own dialog never opens on top of this one. */
  next?: ReactNode;
}

export function TrainMedalDialogHost({ isGuest, next }: TrainMedalDialogHostProps): ReactElement {
  const { data: profile } = useUserProfile();
  const impersonating = (profile?.impersonation ?? null) !== null;
  const enabled = !isGuest && profile !== undefined && !impersonating;
  const unclaimed = useUnclaimedMedals({ enabled });
  const claim = useClaimMedals();
  const muted = useMuted();
  const [closed, setClosed] = useState(false);

  const medals = unclaimed.data?.medals ?? [];
  const open = !closed && unclaimed.isFetchedAfterMount && medals.length > 0;
  const isKnown = profile !== undefined && (!enabled || unclaimed.isFetchedAfterMount);

  // Bug fix: a successful claim prunes the claimed keys from the cached list
  // (useClaimMedals.onSuccess), so the live `medals` turns [] while the dialog is
  // still fading out. Radix keeps the content mounted for the exit animation,
  // which flashed "You won 0 medals!" and an empty list. Keep the medals shown
  // while open and render those frozen ones once closed. Adjusting state during
  // render (not an effect) so there is never a frame with stale content.
  const [shown, setShown] = useState<readonly UnclaimedMedal[]>([]);
  if (open && shown !== medals) setShown(medals);

  function finish(keys: MedalKey[]): void {
    setClosed(true);
    claim.mutate(keys);
  }

  return (
    <>
      <MedalClaimDialog
        open={open}
        medals={open ? medals : shown}
        muted={muted}
        reducedMotion={prefersReducedMotion()}
        onClaim={finish}
        onDismiss={finish}
      />
      {isKnown && !open && next}
    </>
  );
}
