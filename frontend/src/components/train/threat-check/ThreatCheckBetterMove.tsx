/**
 * ThreatCheckBetterMove: the good move to find after the last question of a Threat Check sequence
 * (Phase 282 D-33, SEED-261215-p10), whatever the answer there was.
 *
 * The position stays the question's, with every threat on it in red (the smaller ones thin), also
 * after a miss: the trainer knows the threat and now answers it. The game's own move is not shown
 * before the solution. "Find a good move", not "defend": the best reply can be a counterattack.
 *
 * The board, the grading and its retry are `TrainBetterMoveStep`, shared with Blunder Check. A
 * refused submit (the move was played on another device, the session closed) reads the window again
 * instead of failing the drill: the server's state wins. One that did not get through keeps the move
 * on the board and offers Retry; when the server had counted it after all, the retry is refused.
 */

import { useMemo } from 'react';
import type { Dispatch, ReactElement, ReactNode } from 'react';
import { TrainBetterMoveStep } from '@/components/train/TrainBetterMoveStep';
import { TrainScoreChip } from '@/components/train/TrainVerdictDetails';
import { THREAT_POINTS } from '@/generated/threatCheck';
import type { BetterMoveHandlers, BetterMoveStepState } from '@/hooks/useBetterMoveGrading';
import { isThreatCheckRefusal } from '@/hooks/useThreatCheckSession';
import type { TrainGradingEngine } from '@/hooks/useTrainGradingEngine';
import type { DrillProgress } from '@/lib/blunderCheckDrill';
import type { Persona } from '@/lib/personas/personaRegistry';
import { betterMovePrompt, lastShownUci } from '@/lib/threatCheckDrill';
import type { BetterMoveStepView, WindowEvent, WindowState } from '@/lib/threatCheckDrill';
import { betterMoveArrows } from '@/lib/threatCheckSolution';

/** No "either" here: unlike in Blunder Check, no bad move was played or named before. */
const WRONG_MOVE_COPY = "That's not a good move.";

type BetterMoveState = Extract<
  WindowState,
  { phase: 'better_move' | 'better_move_grading' | 'better_move_feedback' }
>;

function stepOf(state: BetterMoveState): BetterMoveStepState {
  if (state.phase === 'better_move_grading') return { phase: 'grading', playedUci: state.playedUci };
  if (state.phase === 'better_move_feedback') return { phase: 'feedback', response: state.response };
  return { phase: 'move' };
}

/** The last answer's grade (with its points when it earned any), then the new task. */
function promptOf(step: BetterMoveStepView): ReactNode {
  return (
    <>
      {betterMovePrompt(step.result, step.task.threat_ucis.length > 0)}{' '}
      {step.points > 0 && (
        <>
          <TrainScoreChip
            points={step.points}
            max={step.result === 'smaller_threat' ? THREAT_POINTS : undefined}
            testid="threat-check-pill-answer"
          />{' '}
        </>
      )}
      Now find a good move.
    </>
  );
}

/** The header's total adds the points up as their badge lands, as in Blunder Check. */
function withLanding(progress: DrillProgress, state: BetterMoveState): DrillProgress {
  if (state.phase !== 'better_move_feedback' || state.response.points_awarded === 0) return progress;
  return {
    ...progress,
    landing: { points: state.response.points_awarded, id: `${progress.position}:better` },
  };
}

export interface ThreatCheckBetterMoveProps {
  state: BetterMoveState;
  progress: DrillProgress;
  /** The window's host, speaking the bubble under the board. */
  persona: Persona;
  engine: TrainGradingEngine;
  dispatch: Dispatch<WindowEvent>;
  post: BetterMoveHandlers['post'];
  /** The server's session points after the grade. */
  onPoints: (sessionPoints: number) => void;
}

export function ThreatCheckBetterMove({
  state,
  progress,
  persona,
  engine,
  dispatch,
  post,
  onPoints,
}: ThreatCheckBetterMoveProps): ReactElement {
  const { win, step } = state;
  const arrows = useMemo(() => betterMoveArrows(step.task), [step.task]);
  return (
    <TrainBetterMoveStep
      drill="threat-check"
      task={step.task}
      step={stepOf(state)}
      progress={withLanding(progress, state)}
      persona={persona}
      orientation={win.orientation}
      previousUci={lastShownUci(win)}
      prompt={promptOf(step)}
      arrows={arrows}
      engine={engine}
      wrongCopy={WRONG_MOVE_COPY}
      handlers={{
        post,
        onSubmitted: (playedUci) => dispatch({ type: 'BETTER_MOVE_SUBMITTED', playedUci }),
        onGraded: (response) => {
          onPoints(response.session_points);
          dispatch({ type: 'BETTER_MOVE_GRADED', response });
        },
        onPostFailed: (error) => {
          // Review fix (Phase 282): a lost connection re-read the window too, so the board jumped
          // back to the question without a word and the move was gone.
          if (!isThreatCheckRefusal(error)) return 'retry';
          dispatch({ type: 'RESYNC' });
          return 'handled';
        },
      }}
    />
  );
}
