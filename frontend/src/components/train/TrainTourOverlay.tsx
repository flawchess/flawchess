/**
 * TrainTourOverlay — Hilda's reveal tour, drawn ON the board instead of in
 * the page flow. The tour is three parts on consecutive reveals, at most one
 * part per reveal: part 1 is the result bubble and the Next bubble, part 2 the
 * chips and stepping bubbles, part 3 sidelines, "understand" and Analyze. The
 * overlay renders whichever step the active part is on and counts per part
 * ("1 / 2"), never across the tour. On phones the strip and the chips it
 * talks about fit under the board without scrolling; on desktop it keeps Hilda
 * from stacking a second avatar on top of the verdict bubble.
 *
 * The panel is `pointer-events-none`: a touch on it reaches the board, and the
 * board owner hides the panel on that touch (and on every other reveal
 * interaction), so the arrows and moves it covers become readable. While
 * hidden, Hilda's badge in the board corner brings the current step back. The
 * tour itself only advances through the reveal bar's Next.
 *
 * Compact panel: Hilda's avatar floats top-left INSIDE the panel with the copy wrapping
 * around it, and the step counter floats in the top-right corner. The old panel held the
 * avatar and the counter in a column beside the copy (there was no name label), so this
 * one covers less of the board.
 */
import { Fragment } from 'react';
import type { ReactElement } from 'react';
import type { LucideIcon } from 'lucide-react';
import { BOARD_CONTROL_ICONS } from '@/components/board/BoardControls';
import { TrainBotAvatar } from '@/components/train/TrainBotBubble';
import type { Persona } from '@/lib/personas/personaRegistry';
import { TOUR_ICON_TOKEN } from '@/lib/trainBotCopy';
import type { TourIcon } from '@/lib/trainBotCopy';
import { TRAIN_BUBBLE_BORDER } from '@/lib/theme';

/** The bar's own icons (BoardControls), so the copy shows exactly what the bar does. */
const TOUR_ICONS: Record<TourIcon, { Icon: LucideIcon; label: string }> = {
  rewind: { Icon: BOARD_CONTROL_ICONS.reset, label: 'Rewind' },
  back: { Icon: BOARD_CONTROL_ICONS.back, label: 'Back' },
  forward: { Icon: BOARD_CONTROL_ICONS.forward, label: 'Forward' },
};

const TOKEN_TO_ICON = new Map<string, TourIcon>(
  (Object.keys(TOUR_ICON_TOKEN) as TourIcon[]).map((icon) => [TOUR_ICON_TOKEN[icon], icon]),
);

/** Splits on the tokens, keeping them (a capture group keeps the separators). */
const TOKEN_SPLIT = new RegExp(
  `(${[...TOKEN_TO_ICON.keys()].map((token) => token.replace(/[{}]/g, '\\$&')).join('|')})`,
);

/** A tour step's copy with each icon token drawn as the bar's icon. */
function TourCopy({ copy }: { copy: string }): ReactElement {
  return (
    <>
      {copy.split(TOKEN_SPLIT).map((part, index) => {
        const icon = TOKEN_TO_ICON.get(part);
        if (icon === undefined) return <Fragment key={index}>{part}</Fragment>;
        const { Icon, label } = TOUR_ICONS[icon];
        return (
          <Icon
            key={index}
            role="img"
            aria-label={label}
            className="inline size-4 align-text-bottom"
            data-testid={`train-tour-icon-${icon}`}
          />
        );
      })}
    </>
  );
}

/** "1 / 2": where the user is in the part on screen (the counter is per
 * part, so 2 / 2, 1 / 3 and so on), since the tour's Next lives in the bar.
 * A one-step part (part 1) shows no "1 / 1". */
function TourStepCount({ step, stepCount }: { step: number; stepCount: number }): ReactElement | null {
  if (stepCount <= 1) return null;
  return (
    <span className="float-right ml-2 text-sm text-muted-foreground" data-testid="train-tour-step-count">
      {step + 1} / {stepCount}
    </span>
  );
}

export interface TrainTourOverlayProps {
  persona: Persona;
  copy: string;
  step: number;
  stepCount: number;
  /** After an interaction: only Hilda's badge shows, until Next or a badge tap. */
  hidden: boolean;
  onReopen: () => void;
}

export function TrainTourOverlay({
  persona,
  copy,
  step,
  stepCount,
  hidden,
  onReopen,
}: TrainTourOverlayProps): ReactElement {
  if (hidden) {
    // The avatar's style tint is only 14% opaque, so on its own the board
    // showed through the badge; the solid backing keeps it readable.
    return (
      <button
        type="button"
        className="absolute bottom-2 left-2 z-10 cursor-pointer rounded-full bg-background shadow-lg ring-2 ring-brand-brown"
        aria-label="Show Hilda's tip"
        data-testid="btn-train-tour-reopen"
        onClick={onReopen}
      >
        <TrainBotAvatar persona={persona} className="size-10 text-xl" />
      </button>
    );
  }
  return (
    <div
      className="pointer-events-none absolute inset-x-2 bottom-2 z-10 flow-root rounded-xl border-2 bg-background/85 px-3 py-2 backdrop-blur-sm"
      style={{ borderColor: TRAIN_BUBBLE_BORDER }}
      role="group"
      aria-label={persona.name}
      data-testid="train-tour-overlay"
    >
      <TrainBotAvatar persona={persona} className="float-left mr-3 size-10 text-xl" />
      <TourStepCount step={step} stepCount={stepCount} />
      <p className="text-sm" data-testid="train-bot-walkthrough">
        <TourCopy copy={copy} />
      </p>
    </div>
  );
}
