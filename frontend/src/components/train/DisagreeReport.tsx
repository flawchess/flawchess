/**
 * DisagreeReport: the 🤔 button and its form, on the solution of a Threat Check question (Phase 282,
 * D-08, D-13) and on a Sparring turn in the game review (Phase 292).
 *
 * The grading is still being corrected, so a player can tell us when they disagree with it: one-tap
 * reasons and an optional comment, which only "Other" requires. One report per question or turn; sending
 * again replaces it. The stored row is the record: no analytics event is sent from here.
 */

import { useRef, useState } from 'react';
import type { ReactElement, Ref, RefObject } from 'react';
import { Check } from 'lucide-react';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Tooltip } from '@/components/ui/tooltip';
import { DISAGREE_REASON_LABEL } from '@/lib/disagreeReasons';
import { cn } from '@/lib/utils';
import type { DisagreeReason, DisagreeReportData } from '@/types/disagreeReport';

/** `disagree_reports.comment` holds at most this many characters. */
const REPORT_COMMENT_MAX_LENGTH = 500;

/** The emoji, with a check on it once the report is stored. */
function DisagreeIcon({ isReported }: { isReported: boolean }): ReactElement {
  return (
    <span className="relative inline-flex text-lg leading-none!" aria-hidden="true">
      🤔
      {isReported && (
        <span
          className="absolute -right-1.5 -bottom-1 rounded-full bg-brand-brown p-px text-brand-foreground"
          data-testid="disagree-reported-mark"
        >
          <Check className="size-3" strokeWidth={3} />
        </span>
      )}
    </span>
  );
}

interface DisagreeButtonProps {
  isReported: boolean;
  onClick: () => void;
  /** For `DisagreeForm`, which gives the focus back to the button. */
  ref: Ref<HTMLButtonElement>;
  /** Never the label: for the move info strip. Elsewhere it shows from 8rem of the surrounding `@container`. */
  isCompact?: boolean;
}

export function DisagreeButton({ isReported, onClick, ref, isCompact = false }: DisagreeButtonProps): ReactElement {
  const label = isReported ? 'Reported' : 'Disagree?';
  return (
    <Tooltip content={label}>
      <Button
        ref={ref}
        type="button"
        variant="ghost"
        size={isCompact ? 'icon-lg' : 'sm'}
        // before: a tap area of at least 44px, in rows that are not that high themselves.
        className={cn(
          'relative before:absolute lg:before:hidden',
          isCompact ? 'before:-inset-1.5' : 'h-7 gap-2 px-2 text-sm text-muted-foreground before:-inset-x-1 before:-inset-y-2.5',
        )}
        onClick={onClick}
        aria-label={isReported ? 'Reported. Change your report' : 'Disagree with the grading?'}
        data-testid="btn-disagree"
      >
        <DisagreeIcon isReported={isReported} />
        {!isCompact && <span className="hidden @[8rem]:inline">{label}</span>}
      </Button>
    </Tooltip>
  );
}

interface DisagreeContent<R extends DisagreeReason> {
  title: string;
  /** What can be disagreed with, in the order of the form. */
  reasons: readonly R[];
  /** The player's stored report, if any. */
  report: DisagreeReportData<R> | null;
  /** Sends the report; rejects when the request failed. */
  onSubmit: (report: DisagreeReportData<R>) => Promise<void>;
}

interface DisagreeFormProps<R extends DisagreeReason> extends DisagreeContent<R> {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  buttonRef: RefObject<HTMLButtonElement | null>;
}

/** The form alone, for a page whose button can go away while the form is open. */
export function DisagreeForm<R extends DisagreeReason>({
  open,
  onOpenChange,
  buttonRef,
  title,
  reasons,
  report,
  onSubmit,
}: DisagreeFormProps<R>): ReactElement {
  const [reason, setReason] = useState<R | null>(report?.reason ?? null);
  const [comment, setComment] = useState(report?.comment ?? '');
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);

  const [wasOpen, setWasOpen] = useState(open);
  if (wasOpen !== open) {
    setWasOpen(open);
    if (open) {
      // Opens on what is stored, so a second report starts from the first.
      setReason(report?.reason ?? null);
      setComment(report?.comment ?? '');
      setFailed(false);
    }
  }

  const handleOpenChange = (next: boolean): void => {
    // Bug fix (Phase 282 review): Escape or a tap outside closed the dialog while the report was
    // on its way, and a failure then went unseen (the error line lives in the dialog). It stays
    // open until the request has answered; Cancel is disabled meanwhile for the same reason.
    if (!next && pending) return;
    onOpenChange(next);
  };

  const trimmed = comment.trim();
  const needsComment = reason === 'other';
  const canSend = reason !== null && !pending && (!needsComment || trimmed !== '');

  const send = (): void => {
    if (reason === null || !canSend) return;
    setPending(true);
    setFailed(false);
    onSubmit({ reason, comment: trimmed === '' ? null : trimmed })
      .then(() => onOpenChange(false))
      .catch(() => setFailed(true))
      .finally(() => setPending(false));
  };

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent
        // A Sparring turn can offer six reasons: two columns on a short wide window, and a scroll where
        // even that does not fit.
        className="max-h-[calc(100dvh-0.5rem)] w-full max-w-sm overflow-y-auto sm:short:max-w-xl"
        data-testid="disagree-dialog"
        // Bug fix (Phase 292 review): Radix never sets it, and without it the arrow keys stepped the
        // board behind the form, which closed it (useBoardNavigationInput).
        aria-modal="true"
        onCloseAutoFocus={(e) => {
          // No DialogTrigger to return to: the button can be a new element by now.
          e.preventDefault();
          buttonRef.current?.focus();
        }}
        onInteractOutside={(e) => {
          // As in the feedback modal: a tap outside that only closes the phone keyboard must
          // not throw a half-written comment away.
          if (comment.trim()) e.preventDefault();
        }}
      >
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            Tell us what is wrong. It helps us improve the grading. Your points stay as they are.
          </DialogDescription>
        </DialogHeader>
        <div role="group" aria-label="Reason" className="grid gap-1.5 sm:short:grid-cols-2">
          {reasons.map((value) => (
            <button
              key={value}
              type="button"
              onClick={() => setReason(value)}
              aria-pressed={reason === value}
              disabled={pending}
              className={cn(
                'h-11 cursor-pointer rounded-md border px-3 text-left text-sm leading-tight! font-medium transition-colors lg:h-9',
                reason === value
                  ? 'border-brand-brown bg-brand-brown/25 ring-2 ring-inset ring-brand-brown'
                  : 'border-border bg-card hover:bg-accent',
              )}
              data-testid={`disagree-reason-${value.replaceAll('_', '-')}`}
            >
              {DISAGREE_REASON_LABEL[value]}
            </button>
          ))}
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="disagree-comment" className="text-sm font-medium">
            {needsComment ? 'Comment' : 'Comment (optional)'}
          </label>
          <textarea
            id="disagree-comment"
            rows={2}
            maxLength={REPORT_COMMENT_MAX_LENGTH}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            disabled={pending}
            required={needsComment}
            placeholder="What did you see?"
            className="w-full resize-none rounded-lg border border-input bg-input/30 px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus:border-ring focus:outline-none focus:ring-2 focus:ring-ring/50 disabled:opacity-50"
            data-testid="disagree-comment"
          />
        </div>
        {failed && (
          <p className="text-sm text-muted-foreground" role="alert" data-testid="disagree-error">
            Failed to send the report. Something went wrong. Please try again in a moment.
          </p>
        )}
        <DialogFooter>
          <Button
            type="button"
            variant="brand-outline"
            onClick={() => onOpenChange(false)}
            disabled={pending}
            data-testid="disagree-btn-cancel"
          >
            Cancel
          </Button>
          <Button
            type="button"
            onClick={send}
            disabled={!canSend}
            data-testid="disagree-btn-send"
          >
            {report === null ? 'Send' : 'Update'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Button and form together, where the button stays. */
export function DisagreeReport<R extends DisagreeReason>(content: DisagreeContent<R>): ReactElement {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);
  return (
    <>
      <DisagreeButton isReported={content.report !== null} onClick={() => setOpen(true)} ref={buttonRef} />
      <DisagreeForm {...content} open={open} onOpenChange={setOpen} buttonRef={buttonRef} />
    </>
  );
}
