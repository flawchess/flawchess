/**
 * CelebrationDialog: the claim-and-celebrate dialog of the Train page, for weekly medals and for Sparring's
 * belts. Presentational: the owner says what was won and what closing does.
 *
 * Claim and dismiss (close button, Escape, outside click) each call exactly one of onClaim / onDismiss;
 * a settled ref keeps one open cycle to one callback even if Radix reports a close after a Claim.
 *
 * Claim path, in this order inside the tap: unlockAudio() (iOS only allows Web Audio after a gesture),
 * then the `sound` (unless muted), then confetti (unless reduced motion; the canvas outlives the
 * dialog), then the guarded onClaim. Dismiss stays silent.
 *
 * `muted` and `reducedMotion` arrive as props (not read from hooks here) so the admin demo can simulate
 * them; playSound also checks the persisted mute preference itself.
 */
import { useEffect, useRef } from 'react';
import type { ReactElement, ReactNode } from 'react';
import { X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { fireWinConfetti } from '@/lib/confetti';
import { playSound, unlockAudio } from '@/lib/sounds';
import type { SoundEvent } from '@/lib/sounds';
import { CLAIM_BUTTON_LABEL } from '@/lib/trainMedals';

export interface CelebrationDialogProps {
  open: boolean;
  title: string;
  /** `<testId>`, `<testId>-list`, `btn-<testId>-close`; the claim button has its own. */
  testId: string;
  claimTestId: string;
  /** Played on Claim. */
  sound: SoundEvent;
  muted: boolean;
  /** Suppresses the confetti. */
  reducedMotion: boolean;
  onClaim: () => void;
  onDismiss: () => void;
  children: ReactNode;
}

export function CelebrationDialog({
  open,
  title,
  testId,
  claimTestId,
  sound,
  muted,
  reducedMotion,
  onClaim,
  onDismiss,
  children,
}: CelebrationDialogProps): ReactElement {
  // One callback per open cycle; reset whenever the dialog opens again.
  const settledRef = useRef(false);
  useEffect(() => {
    if (open) settledRef.current = false;
  }, [open]);

  function settle(callback: () => void): void {
    if (settledRef.current) return;
    settledRef.current = true;
    callback();
  }

  function handleClaim(): void {
    // A second tap before the container closes the dialog must not replay the sound.
    if (settledRef.current) return;
    // Order matters: unlock inside the tap before anything plays (iOS).
    unlockAudio();
    if (!muted) playSound(sound);
    if (!reducedMotion) fireWinConfetti();
    settle(onClaim);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) settle(onDismiss);
      }}
    >
      <DialogContent showCloseButton={false} aria-describedby={undefined} data-testid={testId}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>
        <Button
          variant="ghost"
          size="icon"
          className="absolute top-2 right-2"
          aria-label="Close"
          data-testid={`btn-${testId}-close`}
          onClick={() => settle(onDismiss)}
        >
          <X />
        </Button>
        <div className="flex flex-col gap-4" data-testid={`${testId}-list`}>
          {children}
        </div>
        {/* Last child: the footer bleeds to the dialog edges. */}
        <DialogFooter>
          <Button variant="default" data-testid={claimTestId} onClick={handleClaim}>
            {CLAIM_BUTTON_LABEL}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
