/**
 * TrainTourOverlay — Hilda's reveal tour, drawn ON the board instead of in
 * the page flow. The tour is three parts on consecutive reveals, at most one
 * part per reveal: part 1 is the result bubble and the Next bubble, part 2 the
 * chips and stepping bubbles, part 3 sidelines, "understand" and Analyze. The
 * overlay renders whichever step the active part is on and counts per part
 * ("1 / 2"), never across the tour. On phones and in the landscape band the strip
 * and the chips it talks about fit under the board without scrolling. On desktop (lg
 * and up) the side column has the room, so `TrainTourSideBubble` speaks the same step
 * from the top of the reveal column instead, where Hilda's intro bubble stood.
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
import { ArrowLeft, ArrowRight, EllipsisVertical, Search } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { BOARD_CONTROL_ICONS } from '@/components/board/BoardControls';
import { TrainBotAvatar, TrainBotBubble } from '@/components/train/TrainBotBubble';
import type { Persona } from '@/lib/personas/personaRegistry';
import { useThemedPersona } from '@/lib/personas/themedPersona';
import { TOUR_CONTROL_LABEL, TOUR_CONTROL_TOKEN, TOUR_ICON_TOKEN } from '@/lib/trainBotCopy';
import type { TourControl, TourIcon } from '@/lib/trainBotCopy';
import { TRAIN_BUBBLE_BORDER } from '@/lib/theme';

/** The bar's own icons (BoardControls), so the copy shows exactly what the bar does. */
const TOUR_ICONS: Record<TourIcon, { Icon: LucideIcon; label: string }> = {
  rewind: { Icon: BOARD_CONTROL_ICONS.reset, label: 'Rewind' },
  back: { Icon: BOARD_CONTROL_ICONS.back, label: 'Back' },
  forward: { Icon: BOARD_CONTROL_ICONS.forward, label: 'Forward' },
};

/** The controls' own icons (the reveal bar's Analyze and Next, the analysis page's More
 * menu and its Leave analysis item); the line chips (Move, Best, Game) show only the label. */
const TOUR_CONTROL_ICONS: Record<TourControl, LucideIcon | null> = {
  analyze: Search,
  more: EllipsisVertical,
  leave: ArrowLeft,
  next: ArrowRight,
  move: null,
  best: null,
  game: null,
};

/** A plain inline span, never `inline-flex`: padding and border on an inline box are painted
 * without growing the line box, so a line holding a chip keeps the bubble's 24px phone line
 * height (an `inline-flex` chip is an atomic box whose border would make its line taller).
 * No vertical padding: the painted chip is then 23px on the 24px phone line, while `py-0.5`
 * (measured 27px at 375 px) bled into the lines above and below. */
const CONTROL_CHIP_CLASS = 'whitespace-nowrap rounded border border-border bg-muted px-1 font-medium';

/** `align-text-bottom` sat the icon 3px below the label's capitals (measured at 375 px: 6px
 * of chip above it, 1px below). The labels are capitalized, so the eye centres on the cap
 * height; -0.15em puts the icon's centre on it (0.1px off), in em so it holds at the
 * desktop text size too. */
const CHIP_ICON_CLASS = 'mr-1 inline size-4 align-[-0.15em]';

const TOKEN_TO_ICON = new Map<string, TourIcon>(
  (Object.keys(TOUR_ICON_TOKEN) as TourIcon[]).map((icon) => [TOUR_ICON_TOKEN[icon], icon]),
);

const TOKEN_TO_CONTROL = new Map<string, TourControl>(
  (Object.keys(TOUR_CONTROL_TOKEN) as TourControl[]).map((control) => [TOUR_CONTROL_TOKEN[control], control]),
);

/** Splits on the tokens, keeping them (a capture group keeps the separators). */
const TOKEN_SPLIT = new RegExp(
  `(${[...TOKEN_TO_ICON.keys(), ...TOKEN_TO_CONTROL.keys()]
    .map((token) => token.replace(/[{}]/g, '\\$&'))
    .join('|')})`,
);

/** A named control as an inline chip; the label is real text, so the sentence still reads
 * whole to a screen reader and in `textContent`. */
function ControlChip({ control }: { control: TourControl }): ReactElement {
  const Icon = TOUR_CONTROL_ICONS[control];
  return (
    <span className={CONTROL_CHIP_CLASS} data-testid={`train-tour-control-${control}`}>
      {Icon !== null && <Icon className={CHIP_ICON_CLASS} aria-hidden="true" />}
      {TOUR_CONTROL_LABEL[control]}
    </span>
  );
}

/** A tour step's copy with each icon token drawn as the bar's icon and each control
 * token as its chip. */
function TourCopy({ copy }: { copy: string }): ReactElement {
  return (
    <>
      {copy.split(TOKEN_SPLIT).map((part, index) => {
        const control = TOKEN_TO_CONTROL.get(part);
        if (control !== undefined) return <ControlChip key={index} control={control} />;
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
  const { name } = useThemedPersona(persona);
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
      aria-label={name}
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

export interface TrainTourSideBubbleProps {
  persona: Persona;
  copy: string;
  step: number;
  stepCount: number;
}

/** Desktop (lg and up): the same tour step as Hilda's regular chat bubble at the top of the
 * reveal column, above the verdict card, where the user met her in the intro. It covers
 * nothing, so it never hides on an interaction and needs no badge. */
export function TrainTourSideBubble({ persona, copy, step, stepCount }: TrainTourSideBubbleProps): ReactElement {
  return (
    <div data-testid="train-tour-side-bubble">
      <TrainBotBubble persona={persona} state="verdict">
        <TourStepCount step={step} stepCount={stepCount} />
        <p data-testid="train-bot-walkthrough">
          <TourCopy copy={copy} />
        </p>
      </TrainBotBubble>
    </div>
  );
}
