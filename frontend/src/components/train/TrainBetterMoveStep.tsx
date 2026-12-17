/**
 * TrainBetterMoveStep: the board on which the trainer plays a good move after a sequence's blunder
 * (Blunder Check, Phase 249 D-12) or its last threat (Threat Check, Phase 282 D-33).
 *
 * The two drills share the board, the grading flow (`useBetterMoveGrading`), the retry and the
 * points badge. What differs is theirs to pass: the host's prompt, the arrows on the position (the
 * game's blunder in Blunder Check, the threats in Threat Check) and what happens with the result.
 * The arrows belong to the position before the move, so they go once it is played.
 */

import type { ReactElement, ReactNode } from 'react';
import { ChessBoard } from '@/components/board/ChessBoard';
import type { BoardArrow, SquareMarker } from '@/components/board/ChessBoard';
import { TrainPointsFlash } from '@/components/train/TrainPointsFlash';
import { BlunderCheckStage } from '@/components/train/blunder-check/BlunderCheckStage';
import { TRAIN_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { Button } from '@/components/ui/button';
import { useBetterMoveGrading } from '@/hooks/useBetterMoveGrading';
import type { BetterMoveHandlers, BetterMoveStepState } from '@/hooks/useBetterMoveGrading';
import type { TrainGradingEngine } from '@/hooks/useTrainGradingEngine';
import type { DrillProgress } from '@/lib/blunderCheckDrill';
import type { Persona } from '@/lib/personas/personaRegistry';
import { uciToSquares } from '@/lib/sanToSquares';
import type { BetterMoveTask, BetterMoveTier } from '@/types/blunderCheck';

/** What the user is told about the graded move (neutral: own and foreign windows alike). */
const TIER_FEEDBACK_COPY: Record<BetterMoveTier, string> = {
  good: 'Well played.',
  inaccuracy: 'Decent move.',
  wrong: "That one doesn't work either.",
};

const NO_ARROWS: BoardArrow[] = [];
const NO_MARKERS: SquareMarker[] = [];

export interface TrainBetterMoveStepProps {
  /** The drill's testid prefix. */
  drill: 'blunder-check' | 'threat-check';
  task: BetterMoveTask;
  step: BetterMoveStepState;
  progress: DrillProgress;
  /** The window's host, speaking the bubble under the board. */
  persona: Persona;
  orientation: 'white' | 'black';
  /** The move that led to the position, lit as on any board until the user moves. */
  previousUci: string | null;
  /** What the host says before a move is played. */
  prompt: ReactNode;
  /** Drawn on the position until the user moves. */
  arrows: BoardArrow[];
  markers?: SquareMarker[];
  engine: TrainGradingEngine;
  handlers: BetterMoveHandlers;
  /** What the host says about a move that scored nothing; "doesn't work either" by default. */
  wrongCopy?: string;
}

/** The bubble's copy and, after a grading failure, its Retry action. */
function stepBubble(
  { drill, step, prompt, wrongCopy }: TrainBetterMoveStepProps,
  gradeFailed: boolean,
  onRetry: () => void,
): { copy: ReactElement; actions?: ReactElement } {
  if (step.phase === 'feedback') {
    const { tier } = step.response;
    return {
      copy: (
        <p data-testid={`${drill}-better-move-feedback`}>
          {tier === 'wrong' && wrongCopy !== undefined ? wrongCopy : TIER_FEEDBACK_COPY[tier]}
        </p>
      ),
    };
  }
  if (step.phase === 'grading' && gradeFailed) {
    return {
      copy: <p data-testid={`${drill}-grade-error`}>Couldn&apos;t check your move.</p>,
      actions: (
        <Button
          variant="brand-outline"
          className={TRAIN_BUTTON_CLASS}
          onClick={onRetry}
          data-testid={`${drill}-btn-retry-grade`}
        >
          Retry
        </Button>
      ),
    };
  }
  if (step.phase === 'grading') {
    return { copy: <p data-testid={`${drill}-better-move-checking`}>Checking your move...</p> };
  }
  return { copy: <p data-testid={`${drill}-better-move-prompt`}>{prompt}</p> };
}

export function TrainBetterMoveStep(props: TrainBetterMoveStepProps): ReactElement {
  const { drill, task, step, progress, persona, orientation, previousUci, engine, handlers } = props;
  const { played, handleDrop, gradeFailed, retry } = useBetterMoveGrading(task, step, engine, handlers);
  const flashAmount = step.phase === 'feedback' ? step.response.points_awarded : null;
  const bubble = stepBubble(props, gradeFailed, retry);
  return (
    <BlunderCheckStage
      progress={progress}
      testId={`${drill}-better-move`}
      renderBoard={(boardMaxWidthPx, boardResize) => (
        <>
          <ChessBoard
            position={played?.fen ?? task.fen}
            flipped={orientation === 'black'}
            lastMove={played === null ? uciToSquares(previousUci) : { from: played.from, to: played.to }}
            arrows={played === null ? props.arrows : NO_ARROWS}
            squareMarkers={played === null ? (props.markers ?? NO_MARKERS) : NO_MARKERS}
            onPieceDrop={handleDrop}
            maxWidth={boardMaxWidthPx}
            resize={boardResize}
            id="chessboard"
          />
          {flashAmount !== null && (
            // A +0 shows too: the better-move step always tells the user what it was worth.
            // Bug fix: a +0 used to be passed as a gain, a green badge flying into the score;
            // nothing earned is the gray neutral badge, as after a graded answer.
            <TrainPointsFlash points={flashAmount} pace="blunder-check" />
          )}
        </>
      )}
    >
      <TrainBotBubble persona={persona} state="move" actions={bubble.actions}>
        {bubble.copy}
      </TrainBotBubble>
    </BlunderCheckStage>
  );
}
