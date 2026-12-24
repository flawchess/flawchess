/**
 * TrainLaunchNotice: the tinted, dismissible line that announces a new Train mode above the mode
 * cards (Blunder Check in Phase 251, Threat Check in Phase 282, Sparring in Phase 288).
 * Presentational: the notice components decide when it shows and what the dismiss does.
 */
import type { ReactElement, ReactNode } from 'react';
import { X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { LAUNCH_NOTICE_TINT_CLASS } from '@/lib/theme';
import { cn } from '@/lib/utils';

export function TrainLaunchNotice({
  slug,
  children,
  onDismiss,
}: {
  /** testid segment: `train-<slug>-notice`, `btn-train-<slug>-notice-dismiss`. */
  slug: 'blunder-check' | 'threat-check' | 'sparring';
  children: ReactNode;
  onDismiss: () => void;
}): ReactElement {
  return (
    <div
      // Spans both columns of the landing grid on desktop (the mode cards sit two to a row).
      className={cn('flex w-full items-start gap-2 rounded-md py-2 pl-3 pr-1 lg:col-span-2', LAUNCH_NOTICE_TINT_CLASS)}
      data-testid={`train-${slug}-notice`}
    >
      <p className="flex-1 self-center text-sm">{children}</p>
      <Button
        variant="ghost"
        size="icon"
        className="flex-shrink-0"
        aria-label="Dismiss"
        data-testid={`btn-train-${slug}-notice-dismiss`}
        onClick={onDismiss}
      >
        <X className="h-4 w-4" aria-hidden="true" />
      </Button>
    </div>
  );
}
