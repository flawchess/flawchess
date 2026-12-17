/**
 * TrainRulesActions: Back and Next of a mode's rules stepper (Phase 282 D-35).
 *
 * The buttons sit where the Train solutions have theirs: in the app's fixed bottom bar below
 * `lg` (`TrainRulesActionBar`, rendered by `MobileBottomBar` from the published payload), and in
 * the side column on a desktop and on a phone held sideways (`TrainRulesActionRow`). Both carry
 * the same test ids: only one of them is ever mounted.
 */

import type { ReactElement } from 'react';
import { ArrowLeft, ArrowRight, Check } from 'lucide-react';
import { LABELLED_BUTTON_CLASS } from '@/components/board/BoardControls';
import { TRAIN_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { Button } from '@/components/ui/button';
import type { RulesBarStep } from '@/lib/mobileBoardControls';

interface TrainRulesActionsProps {
  step: RulesBarStep;
  onBack: () => void;
  onNext: () => void;
}

function nextTestId({ slug, isLast }: RulesBarStep): string {
  return isLast ? `btn-train-rules-done-${slug}` : `btn-train-rules-next-${slug}`;
}

/** The fixed bottom bar's two columns, in the shape of the reveal bar's Back and Next. */
export function TrainRulesActionBar({ step, onBack, onNext }: TrainRulesActionsProps): ReactElement {
  const NextIcon = step.isLast ? Check : ArrowRight;
  return (
    <div className="flex flex-1 items-center gap-2" data-testid="train-rules-action-bar">
      <Button
        variant="ghost"
        className={LABELLED_BUTTON_CLASS}
        onClick={onBack}
        data-testid={`btn-train-rules-back-${step.slug}`}
      >
        <ArrowLeft className="h-5 w-5" aria-hidden="true" />
        <span className="text-sm">Back</span>
      </Button>
      <Button
        variant="default"
        className={LABELLED_BUTTON_CLASS}
        onClick={onNext}
        data-testid={nextTestId(step)}
      >
        <NextIcon className="h-5 w-5" aria-hidden="true" />
        <span className="text-sm">{step.nextLabel}</span>
      </Button>
    </div>
  );
}

/** The side column's row: the two buttons share it, half each. */
export function TrainRulesActionRow({ step, onBack, onNext }: TrainRulesActionsProps): ReactElement {
  return (
    <div className="flex w-full items-center gap-2" data-testid="train-rules-action-row">
      <Button
        variant="brand-outline"
        className={`${TRAIN_BUTTON_CLASS} flex-1`}
        onClick={onBack}
        data-testid={`btn-train-rules-back-${step.slug}`}
      >
        Back
      </Button>
      <Button
        variant="default"
        className={`${TRAIN_BUTTON_CLASS} flex-1`}
        onClick={onNext}
        data-testid={nextTestId(step)}
      >
        {step.nextLabel}
      </Button>
    </div>
  );
}
