/**
 * TrainRulesStepper: a mode's rules, one step at a time, spoken by the mode's coach (Phase 282
 * D-26, D-35). Shared by Blunder Check (Bruno) and Threat Check (Spike).
 *
 * It shows in two places: on the drill host before the first sequence of a user who never
 * finished a session in that mode (the last step's button starts the session), and on a page of
 * its own opened from the "Rules" entry on the mode card (the last step's button closes it). The
 * caller decides what the last button says and does; this component owns only the step index.
 *
 * The layout is the drills' own (`BlunderCheckStage`), so the board has the place and, beside
 * the side column, the size it has in the first sequence. It was a board of a few fixed sizes
 * under or beside the bubble, small enough for a dialog (owner, 2026-12-16).
 * - Side layout: the board fitted to the screen on the left, the coach's bubble on the right.
 * - Stacked: the board on top, the bubble under it. The text has to be read before Next, so here
 *   the board gives way to it (`stackedFit`): all of the step is on screen without a scroll.
 *
 * Every step takes the height of the tallest one (`StepStack`), so neither the board nor the
 * buttons move between steps.
 *
 * A step's board is a picture: a piece dropped on it goes back.
 *
 * No Umami event here: the first-start stepper opens without a tap of its own, and the page has
 * its own URL, so its pageview says it was opened.
 */

import { useCallback, useMemo, useState } from 'react';
import type { ReactElement, ReactNode } from 'react';
import { ChessBoard } from '@/components/board/ChessBoard';
import type { BoardArrow, SquareMarker } from '@/components/board/ChessBoard';
import { BlunderCheckStage } from '@/components/train/blunder-check/BlunderCheckStage';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { TrainRulesActionRow } from '@/components/train/TrainRulesActions';
import { useIsTrainBandBar, useIsTrainShortSide, useIsTrainSideLayout } from '@/hooks/useIsDesktop';
import { usePublishMobileBoardControls } from '@/lib/mobileBoardControls';
import type { RulesBarStep } from '@/lib/mobileBoardControls';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import { useMarkPlayActive } from '@/lib/playActive';
import { SMALLER_THREAT_ARROW_WIDTH, TRAIN_PLAYED_MOVE_ARROW_WIDTH } from '@/lib/trainArrows';
import type { ModeRules, RulesBoard, RulesStep } from '@/lib/trainRules';
import { SHORT_SIDE_STICKY_FOOTER_CLASS } from '@/lib/trainSideLayout';
import { cn } from '@/lib/utils';

export interface TrainRulesStepperProps {
  rules: ModeRules;
  /** The last step's button: "Start" before a first session, "Got it" on the rules page. */
  doneLabel: string;
  /** Keep both callbacks referentially stable: the bottom bar's payload carries them. */
  onDone: () => void;
  /** Leaves the stepper from its first step (back to the Today card). */
  onBack: () => void;
}

/**
 * Shows one step and holds the height of the tallest: all of them share one grid cell, and the
 * others are invisible (hidden from assistive technology too). The text decides the height, and
 * it wraps differently on every screen, so no fixed reserve would fit.
 */
function StepStack({
  steps,
  index,
  render,
}: {
  steps: readonly RulesStep[];
  index: number;
  render: (step: RulesStep, isCurrent: boolean) => ReactNode;
}): ReactElement {
  return (
    <div className="grid w-full">
      {steps.map((step, i) => (
        <div
          key={step.text}
          className={cn('col-start-1 row-start-1 min-w-0', i !== index && 'invisible')}
          aria-hidden={i !== index || undefined}
        >
          {render(step, i === index)}
        </div>
      ))}
    </div>
  );
}

function boardArrows(board: RulesBoard): BoardArrow[] {
  return board.arrows.map((arrow) => ({
    startSquare: arrow.from,
    endSquare: arrow.to,
    color: arrow.color,
    width: arrow.thin === true ? SMALLER_THREAT_ARROW_WIDTH : TRAIN_PLAYED_MOVE_ARROW_WIDTH,
  }));
}

const NO_MARKERS: SquareMarker[] = [];

export function TrainRulesStepper({
  rules,
  doneLabel,
  onDone,
  onBack,
}: TrainRulesStepperProps): ReactElement {
  // The drills' frame: no tab bar on a phone held sideways, where the board needs the height.
  useMarkPlayActive();
  const [index, setIndex] = useState(0);
  const { slug, steps } = rules;
  const isFirst = index === 0;
  const isLast = index >= steps.length - 1;
  // In bounds: the index only moves between 0 and the last step.
  const { board } = steps[index]!;
  const isSide = useIsTrainSideLayout();
  const isBandBar = useIsTrainBandBar();
  const isShortSide = useIsTrainShortSide();
  // Where the solutions put their actions: the bottom bar below lg, except on a phone held
  // sideways, which is too short for it.
  const actionsInBar = !isSide || isBandBar;
  // The caption is the board's. It goes under it, or in the side column where the stage keeps
  // no line under the board (as the solution's game info does).
  const captionInSide = isBandBar || isShortSide;

  const handleBack = useCallback((): void => {
    if (isFirst) onBack();
    else setIndex((i) => i - 1);
  }, [isFirst, onBack]);
  const handleNext = useCallback((): void => {
    if (isLast) onDone();
    else setIndex((i) => i + 1);
  }, [isLast, onDone]);
  const barStep = useMemo<RulesBarStep>(
    () => ({ slug, isLast, nextLabel: isLast ? doneLabel : 'Next' }),
    [slug, isLast, doneLabel],
  );
  usePublishMobileBoardControls(
    actionsInBar
      ? { onBack: handleBack, onForward: handleNext, canGoBack: true, canGoForward: true, rulesStep: barStep }
      : null,
  );

  const arrows = useMemo(() => boardArrows(board), [board]);
  const markers = useMemo(
    () => (board.squareMarkers === undefined ? NO_MARKERS : [...board.squareMarkers]),
    [board],
  );
  const captionLine = (step: RulesStep, isCurrent: boolean): ReactElement => (
    <p
      className="text-center text-sm text-muted-foreground"
      data-testid={isCurrent ? `train-rules-caption-${slug}` : undefined}
    >
      {step.board.caption}
    </p>
  );
  const boardCaption = captionInSide ? undefined : (
    <StepStack steps={steps} index={index} render={captionLine} />
  );

  return (
    <div data-testid={`train-rules-${slug}`}>
      <BlunderCheckStage
        progress={{ position: index, windowCount: steps.length }}
        testId={`train-rules-stage-${slug}`}
        stackedFit
        actionBar={isSide ? undefined : boardCaption}
        underBoard={boardCaption}
        renderBoard={(maxWidth, resize) => (
          <div data-testid={`train-rules-board-${slug}`}>
            <ChessBoard
              id="chessboard"
              position={board.fen}
              flipped={board.flipped}
              lastMove={board.lastMove ?? null}
              arrows={arrows}
              squareMarkers={markers}
              onPieceDrop={() => false}
              maxWidth={maxWidth}
              resize={resize}
            />
          </div>
        )}
      >
        <StepStack
          steps={steps}
          index={index}
          render={(step, isCurrent) => (
            <div className="flex flex-col gap-3">
              <TrainBotBubble persona={PERSONA_REGISTRY[rules.coachId]} state="prompt">
                <p data-testid={isCurrent ? `train-rules-text-${slug}` : undefined}>{step.text}</p>
              </TrainBotBubble>
              {captionInSide && captionLine(step, isCurrent)}
            </div>
          )}
        />
        {!actionsInBar && (
          <div className={SHORT_SIDE_STICKY_FOOTER_CLASS}>
            <TrainRulesActionRow step={barStep} onBack={handleBack} onNext={handleNext} />
          </div>
        )}
      </BlunderCheckStage>
    </div>
  );
}
