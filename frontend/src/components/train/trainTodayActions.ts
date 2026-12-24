/**
 * The Today card's start actions, provided by the Train page.
 *
 * The page owns the session loop and the drill hosts, so the card (and the launcher rows built
 * on it) only call these actions instead of receiving a prop chain through `TrainStartScreen`.
 * `useTrainTodayActions()` throws outside a provider so a card rendered without the page fails
 * loudly in tests rather than doing nothing.
 */

import { createContext, useContext } from 'react';
import { useTrainProgress } from '@/hooks/useTrainProgress';
import type { RulesMode } from '@/lib/trainRules';
import type { TrainModeKey, TrainModeState } from '@/types/train';

export interface TrainTodayActions {
  /** Enter the puzzle solve loop (Start or Resume). */
  startPuzzles: () => void;
  /** Start or resume a blunder-check drill under Today. */
  startBlunderCheck: () => void;
  /** Start or resume a Threat Check drill on its own route (Phase 282). */
  startThreatCheck: () => void;
  /** Open Sparring on its own route: the game in progress on this device, or the setup (Phase 288). */
  startSparring: () => void;
  /** Open a mode's rules on their own page (Phase 282 D-35). */
  openRules: (mode: RulesMode) => void;
}

export const TrainTodayActionsContext = createContext<TrainTodayActions | null>(null);

export function useTrainTodayActions(): TrainTodayActions {
  const actions = useContext(TrainTodayActionsContext);
  if (actions === null) {
    throw new Error('useTrainTodayActions must be used inside a TrainTodayActionsContext provider');
  }
  return actions;
}

/** The mode's start action. */
export function startActionOf(actions: TrainTodayActions, mode: TrainModeKey): () => void {
  switch (mode) {
    case 'puzzles':
      return actions.startPuzzles;
    case 'blunder_check':
      return actions.startBlunderCheck;
    case 'threat_check':
      return actions.startThreatCheck;
    case 'sparring':
      return actions.startSparring;
  }
}

/** The primary button on a score screen that hands off to another mode (251 D-12, 282 D-27). */
export interface ContinueAction {
  label: string;
  testId: string;
  onClick: () => void;
}

/** The modes in page order: the order of the cards and of the hand-off (282 D-27). */
export const TRAIN_MODE_ORDER: readonly TrainModeKey[] = [
  'puzzles',
  'blunder_check',
  'threat_check',
  'sparring',
];

/** A mode is still owed today when it is pending or in progress (D-12). */
const OWED_STATES: readonly TrainModeState[] = ['pending', 'in_progress'];

const CONTINUE_COPY: Record<TrainModeKey, { label: string; testId: string }> = {
  puzzles: { label: 'Continue with Puzzles', testId: 'btn-train-continue-puzzles' },
  blunder_check: { label: 'Continue with Blunder Check', testId: 'btn-train-continue-blunder-check' },
  threat_check: { label: 'Continue with Threat Check', testId: 'btn-train-continue-threat-check' },
  sparring: { label: 'Continue with Sparring', testId: 'btn-train-continue-sparring' },
};

/**
 * The "Continue with <mode>" action on the score screen of the mode just `finished`: the first
 * mode in page order that is still owed today. Undefined when there is nothing to hand off to
 * (every other mode is done or off), the progress has not loaded, or the screen is rendered
 * outside the Train page (no actions provider). Read fresh from the progress cache, which every
 * mode invalidates when a session finishes.
 */
export function useContinueAction(finished: TrainModeKey): ContinueAction | undefined {
  const actions = useContext(TrainTodayActionsContext);
  const { data: progress } = useTrainProgress();
  if (actions === null || progress === undefined) return undefined;
  const next = TRAIN_MODE_ORDER.find(
    (mode) =>
      mode !== finished &&
      OWED_STATES.includes(progress.modes[mode].state) &&
      // A Sparring day whose games are used up can still be short of its goal: nothing to start.
      (mode !== 'sparring' || progress.modes[mode].remaining > 0),
  );
  if (next === undefined) return undefined;
  return { ...CONTINUE_COPY[next], onClick: startActionOf(actions, next) };
}
