/**
 * TrainRulesStepper: a mode's rules, one step at a time, spoken by the mode's coach (Phase 282
 * D-26). Shared by Blunder Check (Bruno) and Threat Check (Spike).
 *
 * It shows in two places: on the drill host before the first sequence of a user who never
 * finished a session in that mode (the last step's button starts the session), and in a dialog
 * opened from the "Rules" entry on the mode card (the last step's button closes it). The caller
 * decides what the last button says and does; this component owns only the step index.
 *
 * A step may carry a static example board with arrows (`RulesBoard`). The board is a picture:
 * nothing on it can be moved. In the Train side layout (`trainside`, see lib/trainSideLayout.ts)
 * the board sits in a column on the left and the coach's bubble with Back / Next on the right,
 * as on the puzzle reveal; below it they stack, board under the bubble.
 *
 * No Umami event here: the first-start stepper opens without a tap of its own, and the dialog's
 * opening is tracked by the card (`panel-open`).
 */

import { useState } from 'react';
import type { ReactElement } from 'react';
import { MiniBoard } from '@/components/board/MiniBoard';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { Button } from '@/components/ui/button';
import { useIsShorterThan, useIsTrainSideLayout } from '@/hooks/useIsDesktop';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import type { ModeRules, RulesBoard } from '@/lib/trainRules';
import { TRAIN_SIDE_COLUMN_WIDTH_CLASS, TRAIN_SIDE_ROW_GAP_CLASS } from '@/lib/trainSideLayout';

/** Width of an example board in px: it fits a 375px phone inside the page padding with room to
 * spare. */
const RULES_BOARD_PX = 240;

/**
 * The board on a screen that is not tall enough for the full one. The stepper shows on the page
 * and in the card's dialog, and the dialog needs the most room (its title and padding come on
 * top), so the bands are set by the dialog: it has to fit the screen without a scroll.
 *
 * Bug fix (Phase 282 UAT): with the 240px board the Next button ended 72px below the bottom bar
 * at 375x553 on the page, so every step needed a scroll before it could be left, and the dialog
 * was taller than the screen at 375x647 and 933x617.
 */
const RULES_BOARD_MEDIUM_PX = 200;
const RULES_BOARD_SHORT_PX = 128;
/** Below this viewport height the board is the medium one (375x647, 475x663, 933x617). */
const RULES_MEDIUM_VIEWPORT_PX = 680;
/** Below this viewport height the board is the short one (a phone in Safari, 375x553, or a fold
 * held sideways, 816x528). */
const RULES_SHORT_VIEWPORT_PX = 600;

/**
 * The board in the side layout, where the text is beside it and the height is the board's alone.
 * The bands leave room for the caption and the dialog's title and padding (about 120px), and in
 * the landscape band the side column's 336px floor bounds the width.
 */
const RULES_SIDE_BOARD_PX = 400;
const RULES_SIDE_BOARD_MEDIUM_PX = 320;
const RULES_SIDE_BOARD_SHORT_PX = 240;
const RULES_SIDE_BOARD_TINY_PX = 200;
/** At this viewport height and above the side board is the full one (desktop 1920x1080). */
const RULES_SIDE_TALL_VIEWPORT_PX = 760;
/** Below this viewport height the side board is the tiny one (a phone held sideways, 852x393). */
const RULES_SIDE_TINY_VIEWPORT_PX = 450;

/**
 * Back and Next share one row, half each, on a phone; from `sm` they take their own width.
 *
 * Bug fix (Phase 282 UAT): both buttons carried the page's full-width CTA class inside one row.
 * A button does not shrink, so the row was twice the screen wide below `sm`: Next sat off-screen
 * to the right and the page scrolled sideways. `flex-1` splits the row instead.
 */
const RULES_BUTTON_CLASS = 'h-12 flex-1 sm:flex-none lg:h-8';

export interface TrainRulesStepperProps {
  rules: ModeRules;
  /** The last step's button: "Start" before a first session, "Got it" in the card's dialog. */
  doneLabel: string;
  onDone: () => void;
  /** Leaves the stepper from its first step (back to the Today card, or closes the dialog). */
  onBack: () => void;
}

/** The example board's width: by viewport height, in bands per layout. */
function useRulesBoardPx(): number {
  const isSide = useIsTrainSideLayout();
  const isTiny = useIsShorterThan(RULES_SIDE_TINY_VIEWPORT_PX);
  const isShort = useIsShorterThan(RULES_SHORT_VIEWPORT_PX);
  const isMedium = useIsShorterThan(RULES_MEDIUM_VIEWPORT_PX);
  const isBelowTall = useIsShorterThan(RULES_SIDE_TALL_VIEWPORT_PX);
  if (isSide) {
    if (isTiny) return RULES_SIDE_BOARD_TINY_PX;
    if (isShort) return RULES_SIDE_BOARD_SHORT_PX;
    return isBelowTall ? RULES_SIDE_BOARD_MEDIUM_PX : RULES_SIDE_BOARD_PX;
  }
  if (isShort) return RULES_BOARD_SHORT_PX;
  return isMedium ? RULES_BOARD_MEDIUM_PX : RULES_BOARD_PX;
}

function ExampleBoard({ board, slug }: { board: RulesBoard; slug: string }): ReactElement {
  const size = useRulesBoardPx();
  // Side layout: the caption wraps at the board's width, so it cannot widen the board column.
  // Stacked: it keeps the full width, or at the 128px board it wraps to three lines and the
  // dialog outgrows a 375x553 screen.
  const isSide = useIsTrainSideLayout();
  return (
    <figure
      className="flex shrink-0 flex-col items-center gap-2"
      style={isSide ? { maxWidth: size } : undefined}
      data-testid={`train-rules-board-${slug}`}
    >
      <MiniBoard
        fen={board.fen}
        size={size}
        flipped={board.flipped}
        arrows={board.arrows}
        lastMove={board.lastMove}
        squareMarkers={board.squareMarkers}
      />
      <figcaption className="text-center text-sm text-muted-foreground" data-testid={`train-rules-caption-${slug}`}>
        {board.caption}
      </figcaption>
    </figure>
  );
}

export function TrainRulesStepper({
  rules,
  doneLabel,
  onDone,
  onBack,
}: TrainRulesStepperProps): ReactElement {
  const [index, setIndex] = useState(0);
  const { slug, steps } = rules;
  const lastIndex = steps.length - 1;
  // In bounds: the index only moves between 0 and the last step.
  const step = steps[Math.min(index, lastIndex)]!;
  const isLast = index >= lastIndex;
  const isSide = useIsTrainSideLayout();
  const bubble = (
    <TrainBotBubble persona={PERSONA_REGISTRY[rules.coachId]} state="prompt">
      <p data-testid={`train-rules-text-${slug}`}>{step.text}</p>
    </TrainBotBubble>
  );
  const board = step.board !== undefined ? <ExampleBoard board={step.board} slug={slug} /> : null;
  // The step count sits between the buttons, not on a line of its own: that line cost the
  // height that pushed the dialog past a short phone screen (Phase 282 UAT).
  const buttons = (
    <div className="flex items-center gap-2">
      <Button
        variant="brand-outline"
        className={RULES_BUTTON_CLASS}
        onClick={index === 0 ? onBack : () => setIndex(index - 1)}
        data-testid={`btn-train-rules-back-${slug}`}
      >
        Back
      </Button>
      <p className="shrink-0 px-1 text-sm text-muted-foreground" data-testid={`train-rules-count-${slug}`}>
        {`${index + 1} of ${steps.length}`}
      </p>
      <Button
        variant="default"
        className={RULES_BUTTON_CLASS}
        onClick={isLast ? onDone : () => setIndex(index + 1)}
        data-testid={isLast ? `btn-train-rules-done-${slug}` : `btn-train-rules-next-${slug}`}
      >
        {isLast ? doneLabel : 'Next'}
      </Button>
    </div>
  );
  // Side layout: the board column on the left, the bubble and the buttons in the side column on
  // the right, top-aligned, as on the puzzle reveal (TrainSolveScreen).
  if (isSide) {
    return (
      <div
        className={`flex w-full flex-row items-start justify-center ${TRAIN_SIDE_ROW_GAP_CLASS}`}
        data-testid={`train-rules-${slug}`}
      >
        {board}
        <div
          className={`flex w-full flex-col gap-4 ${TRAIN_SIDE_COLUMN_WIDTH_CLASS}`}
          data-testid={`train-rules-side-${slug}`}
        >
          {bubble}
          {buttons}
        </div>
      </div>
    );
  }
  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-4" data-testid={`train-rules-${slug}`}>
      {bubble}
      {board}
      {buttons}
    </div>
  );
}
