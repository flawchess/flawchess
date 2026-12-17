/**
 * ThreatCheckReport: "Disagree?" on the solution of one question (Phase 282, D-08, D-13).
 *
 * The grader's key is still being corrected, so a trainer can tell us when they disagree with it:
 * three one-tap reasons and an optional comment, per question. One report per user and question;
 * sending again replaces it. The stored row is the record: no analytics event is sent from here.
 */

import { useState } from 'react';
import type { ReactElement } from 'react';
import { Check, Flag } from 'lucide-react';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { cn } from '@/lib/utils';
import type { ThreatQuestionReport, ThreatReportReason } from '@/types/threatCheck';

/** `threat_check_reports.comment` holds at most this many characters. */
const REPORT_COMMENT_MAX_LENGTH = 500;

const REASONS: readonly { value: ThreatReportReason; label: string }[] = [
  { value: 'not_a_threat', label: 'Not a real threat' },
  // Names the solution: "A threat was missed" is the headline for a threat the trainer missed.
  { value: 'threat_missed', label: 'The solution missed a threat' },
  { value: 'answer_should_count', label: 'My answer should count' },
];

export interface ThreatCheckReportProps {
  /** The question's number as the solution shows it (M1, M2, ...). */
  questionIdx: number;
  /** The trainer's stored report on this question, if any. */
  report: ThreatQuestionReport | null;
  /** Sends the report; rejects when the request failed. */
  onSubmit: (report: ThreatQuestionReport) => Promise<void>;
}

export function ThreatCheckReport({ questionIdx, report, onSubmit }: ThreatCheckReportProps): ReactElement {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<ThreatReportReason | null>(report?.reason ?? null);
  const [comment, setComment] = useState(report?.comment ?? '');
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);

  const handleOpenChange = (next: boolean): void => {
    // Bug fix (Phase 282 review): Escape or a tap outside closed the dialog while the report was
    // on its way, and a failure then went unseen (the error line lives in the dialog). It stays
    // open until the request has answered; Cancel is disabled meanwhile for the same reason.
    if (!next && pending) return;
    if (next) {
      // Opens on what is stored, so a second report starts from the first.
      setReason(report?.reason ?? null);
      setComment(report?.comment ?? '');
      setFailed(false);
    }
    setOpen(next);
  };

  const send = (): void => {
    if (reason === null || pending) return;
    setPending(true);
    setFailed(false);
    const trimmed = comment.trim();
    onSubmit({ reason, comment: trimmed === '' ? null : trimmed })
      .then(() => setOpen(false))
      .catch(() => setFailed(true))
      .finally(() => setPending(false));
  };

  return (
    <>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="h-11 gap-1.5 px-2 text-sm text-muted-foreground lg:h-7"
        onClick={() => handleOpenChange(true)}
        data-testid="threat-check-btn-report"
      >
        {report === null ? <Flag className="size-4" aria-hidden /> : <Check className="size-4" aria-hidden />}
        {report === null ? 'Disagree?' : 'Reported'}
      </Button>
      <Dialog open={open} onOpenChange={handleOpenChange}>
        <DialogContent
          className="w-full max-w-sm"
          data-testid="threat-check-report-dialog"
          onInteractOutside={(e) => {
            // As in the feedback modal: a tap outside that only closes the phone keyboard must
            // not throw a half-written comment away.
            if (comment.trim()) e.preventDefault();
          }}
        >
          <DialogHeader>
            <DialogTitle>Disagree with move {questionIdx}?</DialogTitle>
            <DialogDescription>
              Threat Check is new and its answers are still being tuned. Your feedback helps improve the
              threat rules.
            </DialogDescription>
          </DialogHeader>
          <div role="group" aria-label="Reason" className="flex flex-col gap-2">
            {REASONS.map((entry) => (
              <button
                key={entry.value}
                type="button"
                onClick={() => setReason(entry.value)}
                aria-pressed={reason === entry.value}
                disabled={pending}
                className={cn(
                  'h-11 cursor-pointer rounded-md border px-3 text-left text-sm font-medium transition-colors lg:h-9',
                  reason === entry.value
                    ? 'border-brand-brown bg-brand-brown/25 ring-2 ring-inset ring-brand-brown'
                    : 'border-border bg-card hover:bg-accent',
                )}
                data-testid={`threat-check-report-reason-${entry.value.replaceAll('_', '-')}`}
              >
                {entry.label}
              </button>
            ))}
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="threat-check-report-comment" className="text-sm font-medium">
              Comment (optional)
            </label>
            <textarea
              id="threat-check-report-comment"
              rows={3}
              maxLength={REPORT_COMMENT_MAX_LENGTH}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              disabled={pending}
              placeholder="What did you see?"
              className="w-full resize-none rounded-lg border border-input bg-input/30 px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus:border-ring focus:outline-none focus:ring-2 focus:ring-ring/50 disabled:opacity-50"
              data-testid="threat-check-report-comment"
            />
          </div>
          {failed && (
            <p className="text-sm text-muted-foreground" role="alert" data-testid="threat-check-report-error">
              Failed to send the report. Something went wrong. Please try again in a moment.
            </p>
          )}
          <DialogFooter>
            <Button
              type="button"
              variant="brand-outline"
              onClick={() => setOpen(false)}
              disabled={pending}
              data-testid="threat-check-report-btn-cancel"
            >
              Cancel
            </Button>
            <Button
              type="button"
              onClick={send}
              disabled={reason === null || pending}
              data-testid="threat-check-report-btn-send"
            >
              {report === null ? 'Send' : 'Update'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
