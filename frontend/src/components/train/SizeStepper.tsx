/**
 * SizeStepper: minus and plus buttons around a mode card's session size (2026-12-29).
 *
 * It replaced a slider inside the card's collapsed part, which most new users never opened. On
 * the card itself a slider would be in the way of the scrolling thumb on phones: it blocks the
 * page scroll and a touch on its track changes the value.
 */
import type { ReactElement } from 'react';
import { Minus, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

/** 36px drawn with a 44px tap area on phones (the inset is measured inside the 1px border). */
const STEP_BUTTON_CLASS = 'relative size-9 before:absolute before:-inset-[5px] lg:size-8 lg:before:hidden';

/** The next value of the step grid below / above `value`, which may lie off the grid (an older
 * setting), kept inside `min`..`max`. */
function stepDown(value: number, step: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, (Math.ceil(value / step) - 1) * step));
}
function stepUp(value: number, step: number, max: number): number {
  return Math.min(max, (Math.floor(value / step) + 1) * step);
}

export interface SizeStepperProps {
  /** Null while the settings load. */
  value: number | null;
  /** The value as text ("6 per session", "Off"). */
  valueText: string | null;
  /** Names the group and its buttons for screen readers ("Puzzles per session"). */
  label: string;
  min: number;
  max: number;
  step: number;
  disabled: boolean;
  onChange: (value: number) => void;
  testId: string;
  valueTestId: string;
}

export function SizeStepper({
  value,
  valueText,
  label,
  min,
  max,
  step,
  disabled,
  onChange,
  testId,
  valueTestId,
}: SizeStepperProps): ReactElement {
  return (
    <div role="group" aria-label={label} className="flex items-center gap-0.5" data-testid={testId}>
      <Button
        variant="brand-outline"
        size="icon"
        className={STEP_BUTTON_CLASS}
        aria-label={`${label}: fewer`}
        disabled={disabled || value === null || value <= min}
        onClick={() => value !== null && onChange(stepDown(value, step, min, max))}
        data-testid={`${testId}-minus`}
      >
        <Minus aria-hidden="true" />
      </Button>
      {/* A fixed width, so the plus button stays under the finger while the text changes. */}
      <span
        className={cn('w-27 text-center text-sm tabular-nums', value === 0 && 'text-muted-foreground')}
        aria-live="polite"
        data-testid={valueTestId}
      >
        {valueText}
      </span>
      <Button
        variant="brand-outline"
        size="icon"
        className={STEP_BUTTON_CLASS}
        aria-label={`${label}: more`}
        disabled={disabled || value === null || value >= max}
        onClick={() => value !== null && onChange(stepUp(value, step, max))}
        data-testid={`${testId}-plus`}
      >
        <Plus aria-hidden="true" />
      </Button>
    </div>
  );
}
