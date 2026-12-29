/**
 * useSavedStartActions: the page's start actions, held back until an unsaved settings edit is
 * stored.
 *
 * The size steppers sit on the same cards as Start, and the settings draft waits a second before
 * it saves. A Start inside that second composed a session of the old size, so the press first
 * saves the draft and the mode starts once the server has it. With nothing to save the action
 * runs in the tap itself, as before.
 */
import { useEffect, useMemo, useState } from 'react';
import { startActionOf } from '@/components/train/trainTodayActions';
import type { TrainTodayActions } from '@/components/train/trainTodayActions';
import type { TrainSettingsDraftApi } from '@/hooks/useTrainSettingsDraft';
import { unlockAudio } from '@/lib/sounds';
import type { TrainModeKey } from '@/types/train';

export interface SavedStartActions {
  actions: TrainTodayActions;
  /** The mode whose Start waits for the save. */
  waitingMode: TrainModeKey | null;
  /** The mode whose Start was given up because the save failed. Cleared by the next press. */
  failedMode: TrainModeKey | null;
}

export function useSavedStartActions(
  pageActions: TrainTodayActions,
  { isDirty, saveNow, indicator }: Pick<TrainSettingsDraftApi, 'isDirty' | 'saveNow' | 'indicator'>,
  /** The landing is on screen. Leaving it calls a waiting start off. */
  isVisible: boolean,
): SavedStartActions {
  const [waitingMode, setWaitingMode] = useState<TrainModeKey | null>(null);
  const [failedMode, setFailedMode] = useState<TrainModeKey | null>(null);
  if (!isVisible && waitingMode !== null) setWaitingMode(null);

  // An effect, not the save's callback: the page's actions are fresh closures every render, and
  // the ones to call are those that have seen the saved settings.
  useEffect(() => {
    if (waitingMode === null || !isVisible) return;
    if (!isDirty) {
      setWaitingMode(null);
      startActionOf(pageActions, waitingMode)();
    } else if (indicator === 'error') {
      setWaitingMode(null);
      setFailedMode(waitingMode);
    }
  }, [waitingMode, isVisible, isDirty, indicator, pageActions]);

  const actions = useMemo((): TrainTodayActions => {
    const start = (mode: TrainModeKey) => (): void => {
      setFailedMode(null);
      if (!isDirty) {
        startActionOf(pageActions, mode)();
        return;
      }
      // Inside the tap: the start itself runs from an effect, where audio could not be unlocked.
      unlockAudio();
      setWaitingMode(mode);
      saveNow();
    };
    return {
      startPuzzles: start('puzzles'),
      startBlunderCheck: start('blunder_check'),
      startThreatCheck: start('threat_check'),
      startSparring: start('sparring'),
      openRules: pageActions.openRules,
    };
  }, [pageActions, isDirty, saveNow]);

  return { actions, waitingMode, failedMode };
}
