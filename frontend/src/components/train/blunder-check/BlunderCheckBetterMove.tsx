/**
 * BlunderCheckBetterMove: the "Find a better move" step after a caught or missed blunder (Phase 249,
 * D-12, D-17; the missed case is quick 261123-lb8).
 *
 * The board returns to the pre-blunder position and the user plays a better move (drag-drop or
 * click-click). The board, the grading and its retry are `TrainBetterMoveStep`, shared with Threat
 * Check; this file maps the drill's state onto it and says what Blunder Check says.
 *
 * No Umami event is added for blunder check (D-19).
 */

import { useMemo } from 'react';
import type { Dispatch, ReactElement, ReactNode } from 'react';
import { TrainBetterMoveStep } from '@/components/train/TrainBetterMoveStep';
import { TrainScoreChip } from '@/components/train/TrainVerdictDetails';
import type { BetterMoveStepState } from '@/hooks/useBetterMoveGrading';
import type { useBlunderCheckSession } from '@/hooks/useBlunderCheckSession';
import type { TrainGradingEngine } from '@/hooks/useTrainGradingEngine';
import type { DrillEvent, DrillProgress, DrillState } from '@/lib/blunderCheckDrill';
import type { Persona } from '@/lib/personas/personaRegistry';
import { buildTrainRevealOverlay } from '@/lib/trainArrows';

type DrillDispatch = Dispatch<DrillEvent>;
type BetterMoveAsync = ReturnType<typeof useBlunderCheckSession>['betterMove']['mutateAsync'];
type BetterMoveState = Extract<
  DrillState,
  { phase: 'better_move' | 'better_move_grading' | 'better_move_feedback' }
>;

function stepOf(state: BetterMoveState): BetterMoveStepState {
  if (state.phase === 'better_move_grading') return { phase: 'grading', playedUci: state.playedUci };
  if (state.phase === 'better_move_feedback') return { phase: 'feedback', response: state.betterMove };
  return { phase: 'move' };
}

function promptOf(state: BetterMoveState): ReactNode {
  if (state.outcome === 'missed') {
    // A blunder let through (a "safe" call or a timeout) is named a blunder before the user is
    // asked for more; the board already marks it with the white arrow and badge.
    return state.graded.result === 'timeout_blunder'
      ? "Time's up, and that was a blunder. Now find a better move."
      : 'That was a blunder. Now find a better move.';
  }
  // The catch is acknowledged with the server's points for it, the same "+N" pill as the
  // solution verdict, before the user is asked for more (Phase 249 UAT).
  return (
    <>
      Good call!{' '}
      <TrainScoreChip points={state.graded.points_awarded} testid="blunder-check-pill-catch" /> Now
      find a better move.
    </>
  );
}

export function BlunderCheckBetterMove({
  state,
  progress,
  persona,
  dispatch,
  betterMove,
  engine,
}: {
  state: BetterMoveState;
  progress: DrillProgress;
  /** The window's host, speaking the bubble under the board. */
  persona: Persona;
  dispatch: DrillDispatch;
  betterMove: BetterMoveAsync;
  engine: TrainGradingEngine;
}): ReactElement {
  // The blunder stays marked while the user looks for a better move, drawn exactly as
  // the solution screen draws the game move: the thin white arrow with the blunder badge.
  const blunderUci = state.prompt.move_uci;
  const blunderOverlay = useMemo(
    () =>
      buildTrainRevealOverlay('herring', [], null, null, { uci: blunderUci, quality: 'blunder' }, true),
    [blunderUci],
  );
  return (
    <TrainBetterMoveStep
      drill="blunder-check"
      task={state.task}
      step={stepOf(state)}
      progress={progress}
      persona={persona}
      orientation={state.window.orientation}
      // The blunder was never played, so this is the last move the window showed.
      previousUci={state.window.shownUcis[state.window.shownUcis.length - 1] ?? null}
      prompt={promptOf(state)}
      arrows={blunderOverlay.arrows}
      markers={blunderOverlay.markers}
      engine={engine}
      handlers={{
        post: (body) =>
          betterMove({ sessionId: state.session.sessionId, position: state.window.position, body }),
        onSubmitted: (playedUci) => dispatch({ type: 'BETTER_MOVE_SUBMITTED', playedUci }),
        onGraded: (response) => dispatch({ type: 'BETTER_MOVE_GRADED', response }),
        onPostFailed: () => {
          dispatch({ type: 'FAILED', message: 'Failed to submit the better move' });
          return 'handled';
        },
      }}
    />
  );
}
