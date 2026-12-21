/**
 * The two one-time steps a Train mode may show before its first session, shared by the
 * Blunder Check and the Threat Check hosts (Phase 251 D-20, Phase 282 D-21, D-26); the level
 * step also runs before a first Personalized Puzzles session (`Train.tsx`):
 *
 * - `useLevelGate`: the level step. The server says in `modes.blunder_check.needs_level` whether
 *   this user must pick a level first (no rated games and no stored level, guests included).
 *   Threat Check and the puzzles have no level of their own (282 D-06): they read the same flag
 *   and write the same `blunder_check_level`, so whichever mode is started first asks, once.
 * - `useRulesGate`: the rules stepper, for a user who never finished a session in that mode and
 *   is not resuming one.
 *
 * A host waits for the progress response before it starts anything, shows the level step, then
 * the rules, and starts only once both are out of the way.
 */

import { useCallback, useState } from 'react';
import { useTrainProgress } from '@/hooks/useTrainProgress';
import { useTrainSettings } from '@/hooks/useTrainSettings';
import { trackFeature } from '@/lib/analytics';
import { unlockAudio } from '@/lib/sounds';
import type { RulesMode } from '@/lib/trainRules';
import type { BlunderCheckLevel } from '@/types/train';

export interface LevelGate {
  /** The progress response is in: it is safe to choose between the level step and starting. */
  ready: boolean;
  /** The progress could not be loaded: starting blind could skip a needed level step. */
  loadError: unknown;
  awaitingLevel: boolean;
  /** The level save, or the settings fetch it needs, is in flight. */
  saving: boolean;
  saveFailed: boolean;
  /** Saves the level. `onSaved` runs once the save succeeded (the puzzles Start composes from
   * it; the drill hosts start from an effect on `awaitingLevel` instead). */
  confirm: (level: BlunderCheckLevel, onSaved?: () => void) => void;
}

/**
 * The one-time level step's gate. The host waits for the progress response before starting,
 * shows the step while a level is needed, and starts only once the level save succeeded, so the
 * first session is built from the stored level (251 RESEARCH Pattern 8).
 */
export function useLevelGate(): LevelGate {
  const progress = useTrainProgress();
  const {
    data: settings,
    isPending,
    isError,
    isSaving,
    isSaveError,
    save,
    refetch,
  } = useTrainSettings();
  const [levelSaved, setLevelSaved] = useState(false);
  const needsLevel = progress.data?.modes.blunder_check.needs_level ?? false;
  const confirm = useCallback(
    (level: BlunderCheckLevel, onSaved?: () => void): void => {
      // Inside the tap, before the async save: the drill's move sounds play from timers.
      unlockAudio();
      // The PUT is a full replace of the schedule fields, so it needs the stored values.
      if (settings === undefined) {
        void refetch();
        return;
      }
      save(
        {
          weekdayMask: settings.weekday_mask,
          puzzlesPerSession: settings.puzzles_per_session,
          reminderEnabled: settings.reminder_enabled,
          reminderHour: settings.reminder_hour,
          reminderIntentAt: settings.reminder_intent_at,
          blunderCheckLevel: level,
        },
        {
          onSuccess: () => {
            // A settings row overwritten in place: the event is the only record of the change.
            trackFeature('option-change', { target: 'train-blunder-check-level', value: level });
            setLevelSaved(true);
            onSaved?.();
          },
        },
      );
    },
    [settings, save, refetch],
  );
  return {
    ready: progress.data !== undefined,
    loadError: progress.data === undefined && progress.isError ? progress.error : null,
    awaitingLevel: needsLevel && !levelSaved,
    // The settings fetch counts as saving: Start stays off until the values to send are known.
    saving: isSaving || isPending,
    saveFailed: isSaveError || isError,
    confirm,
  };
}

export interface RulesGate {
  /** The rules stepper is owed before the session starts. False while the progress loads. */
  pending: boolean;
  /** The stepper's last button was pressed. */
  acknowledge: () => void;
}

/**
 * The rules stepper's gate (282 D-26, AC-13): owed to a user who never finished a session in
 * `mode`, once per visit of the host, and not on a resume (a session already under way was
 * started past the rules). `first_session_done` flips when the first session is finished, so a
 * user who leaves before that sees the rules again on the next fresh start.
 */
export function useRulesGate(mode: RulesMode): RulesGate {
  const progress = useTrainProgress();
  const [acknowledged, setAcknowledged] = useState(false);
  const row = progress.data?.modes[mode];
  const owed = row !== undefined && !row.first_session_done && row.state !== 'in_progress';
  const acknowledge = useCallback((): void => {
    // Inside the tap: the drill's move sounds play from timers.
    unlockAudio();
    setAcknowledged(true);
  }, []);
  return { pending: owed && !acknowledged, acknowledge };
}
