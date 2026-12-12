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
 * nothing on it can be moved.
 *
 * No Umami event here: the first-start stepper opens without a tap of its own, and the dialog's
 * opening is tracked by the card (`panel-open`).
 */

import { useState } from 'react';
import type { ReactElement } from 'react';
import { MiniBoard } from '@/components/board/MiniBoard';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { Button } from '@/components/ui/button';
import { useIsShorterThan } from '@/hooks/useIsDesktop';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import type { ModeRules, RulesBoard } from '@/lib/trainRules';

/** Width of an example board in px: it fits a 375px phone inside the page padding with room to
 * spare. */
const RULES_BOARD_PX = 240;

/**
 * The board on a short screen (a phone in Safari, 375x553, or a fold held sideways, 816x528).
 *
 * Bug fix (Phase 282 UAT): with the 240px board the Next button ended 72px below the bottom bar
 * at 375x553, so every step needed a scroll before it could be left. The smaller board keeps
 * the buttons on screen there.
 */
const RULES_BOARD_SHORT_PX = 152;
/** Viewports lower than this get the short board. Between the two phone heights to verify at:
 * 553 (short) and 647 (tall enough for the full board). */
const RULES_SHORT_VIEWPORT_PX = 600;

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
  /** Disables the last step's button (the session is being started). */
  busy?: boolean;
}

function ExampleBoard({ board, slug }: { board: RulesBoard; slug: string }): ReactElement {
  const isShort = useIsShorterThan(RULES_SHORT_VIEWPORT_PX);
  return (
    <figure className="flex flex-col items-center gap-2" data-testid={`train-rules-board-${slug}`}>
      <MiniBoard
        fen={board.fen}
        size={isShort ? RULES_BOARD_SHORT_PX : RULES_BOARD_PX}
        flipped={board.flipped}
        arrows={board.arrows}
        lastMove={board.lastMove}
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
  busy = false,
}: TrainRulesStepperProps): ReactElement {
  const [index, setIndex] = useState(0);
  const { slug, steps } = rules;
  const lastIndex = steps.length - 1;
  // In bounds: the index only moves between 0 and the last step.
  const step = steps[Math.min(index, lastIndex)]!;
  const isLast = index >= lastIndex;
  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-4" data-testid={`train-rules-${slug}`}>
      <TrainBotBubble persona={PERSONA_REGISTRY[rules.coachId]} state="prompt">
        <p data-testid={`train-rules-text-${slug}`}>{step.text}</p>
      </TrainBotBubble>
      {step.board !== undefined && <ExampleBoard board={step.board} slug={slug} />}
      <p className="text-center text-sm text-muted-foreground" data-testid={`train-rules-count-${slug}`}>
        {`${index + 1} of ${steps.length}`}
      </p>
      <div className="flex gap-2">
        <Button
          variant="brand-outline"
          className={RULES_BUTTON_CLASS}
          onClick={index === 0 ? onBack : () => setIndex(index - 1)}
          data-testid={`btn-train-rules-back-${slug}`}
        >
          Back
        </Button>
        <Button
          variant="default"
          className={RULES_BUTTON_CLASS}
          disabled={isLast && busy}
          onClick={isLast ? onDone : () => setIndex(index + 1)}
          data-testid={isLast ? `btn-train-rules-done-${slug}` : `btn-train-rules-next-${slug}`}
        >
          {isLast ? doneLabel : 'Next'}
        </Button>
      </div>
    </div>
  );
}
