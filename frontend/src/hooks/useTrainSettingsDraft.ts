/**
 * useTrainSettingsDraft: the ONE local draft of the Train settings row, with the
 * debounced auto-save and the saved / error indicator.
 *
 * Every writer of `PUT /train/settings` on the Train landing edits this draft: the
 * weekday chips and reminder controls (`TrainScheduleSettings`), the per-mode session-size
 * sliders and the blunder-check level picker (`TrainModeSettings`), and a launcher row's
 * "Turn on". The PUT is a full replace of the schedule fields, so two components with
 * their own drafts would overwrite each other's edit; one draft instance (owned by
 * `TrainStartScreen`) means an edit made in the same burst as another rides the same PUT.
 *
 * - The draft is seeded from the first resolved settings response and then follows the
 *   server: on every later response, a field this page has no unsaved edit for takes the
 *   server's value, and a field with an unsaved edit keeps the edit (`rebaseDraft`). So our
 *   own cache write after a save never resets a newer edit, and a change made on another
 *   page (a second tab, the installed PWA, another device) is adopted instead of fought.
 * - Mounting, seeding and following the server never save: only `update(patch)` can make
 *   the draft differ from the server.
 * - A save fires 600 ms after the last edit, only when the settled draft differs from
 *   what the server last confirmed.
 * - `onSaved` is called after a save actually persists (see `TrainStartScreen`'s
 *   `onSettingsSaved`); it is held in a ref so a parent re-render with a new callback
 *   identity can never re-fire an in-flight save.
 * - The UI can never produce a draft with every mode's size at 0 (251 D-05, four modes since
 *   Phase 288); `update` drops such a patch, and the server and the DB CHECK back it up.
 *
 * The reminder toggle's "write the draft only after a successful subscribe" exception
 * lives in `TrainScheduleSettings`; it still goes through `update`.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import type { Dispatch, SetStateAction } from 'react';
import { useDebounce } from '@/hooks/useDebounce';
import { useTrainSettings } from '@/hooks/useTrainSettings';
import type { BlunderCheckLevel, TrainSettingsResponse } from '@/types/train';

export const TRAIN_SETTINGS_SAVE_DEBOUNCE_MS = 600;
export const TRAIN_SETTINGS_SAVED_INDICATOR_MS = 2000;

/** The editable subset of the settings row, local to the Train landing. */
export interface EditableTrainSettings {
  weekdayMask: number;
  puzzlesPerSession: number;
  /** 0 turns the mode off. */
  blunderCheckPerSession: number;
  /** The self-declared level, or null until chosen. */
  blunderCheckLevel: BlunderCheckLevel | null;
  /** 0 turns the mode off. */
  threatCheckPerSession: number;
  /** 0 turns the mode off. */
  sparringGamesPerDay: number;
  /** Edited by ReminderControls; toggle-ON is written only after a successful subscribe. */
  reminderEnabled: boolean;
  reminderHour: number;
}

export type TrainSettingsPatch =
  | Partial<EditableTrainSettings>
  | ((prev: EditableTrainSettings) => Partial<EditableTrainSettings>);

export type SettingsSaveIndicator =
  | 'idle'
  | 'saved'
  | 'error'
  | 'reminder-error'
  | 'reminder-unavailable';

export interface TrainSettingsDraftApi {
  /** Null until the settings response has been seeded. */
  draft: EditableTrainSettings | null;
  /** Merges a patch into the draft; pass a function to derive it from the latest draft (toggles). */
  update: (patch: TrainSettingsPatch) => void;
  indicator: SettingsSaveIndicator;
  setIndicator: Dispatch<SetStateAction<SettingsSaveIndicator>>;
  isPending: boolean;
  isError: boolean;
}

/** Every mode off is rejected server-side (422), so the UI never builds that draft. */
function allModesOff(next: EditableTrainSettings): boolean {
  return (
    next.puzzlesPerSession === 0 &&
    next.blunderCheckPerSession === 0 &&
    next.threatCheckPerSession === 0 &&
    next.sparringGamesPerDay === 0
  );
}

function matchesServer(draft: EditableTrainSettings, data: TrainSettingsResponse): boolean {
  return (
    draft.weekdayMask === data.weekday_mask &&
    draft.puzzlesPerSession === data.puzzles_per_session &&
    draft.blunderCheckPerSession === data.blunder_check_per_session &&
    draft.blunderCheckLevel === (data.blunder_check_level ?? null) &&
    draft.threatCheckPerSession === data.threat_check_per_session &&
    draft.sparringGamesPerDay === data.sparring_games_per_day &&
    draft.reminderEnabled === data.reminder_enabled &&
    draft.reminderHour === data.reminder_hour
  );
}

function fromServer(data: TrainSettingsResponse): EditableTrainSettings {
  return {
    weekdayMask: data.weekday_mask,
    puzzlesPerSession: data.puzzles_per_session,
    blunderCheckPerSession: data.blunder_check_per_session,
    blunderCheckLevel: data.blunder_check_level ?? null,
    threatCheckPerSession: data.threat_check_per_session,
    sparringGamesPerDay: data.sparring_games_per_day,
    reminderEnabled: data.reminder_enabled,
    reminderHour: data.reminder_hour,
  };
}

/** The field of `draft` if this page edited it away from `base`, else the server's field. */
function rebaseField<K extends keyof EditableTrainSettings>(
  key: K,
  draft: EditableTrainSettings,
  base: EditableTrainSettings,
  server: EditableTrainSettings,
): EditableTrainSettings[K] {
  return draft[key] === base[key] ? server[key] : draft[key];
}

/**
 * Moves the draft from the server row it was last synced to (`base`) onto a newer one
 * (`server`): unsaved edits stay, everything else follows the server. Returns the same
 * object when nothing changes, so an unchanged draft does not restart the save debounce.
 */
function rebaseDraft(
  draft: EditableTrainSettings,
  base: EditableTrainSettings,
  server: EditableTrainSettings,
): EditableTrainSettings {
  const next: EditableTrainSettings = {
    weekdayMask: rebaseField('weekdayMask', draft, base, server),
    puzzlesPerSession: rebaseField('puzzlesPerSession', draft, base, server),
    blunderCheckPerSession: rebaseField('blunderCheckPerSession', draft, base, server),
    blunderCheckLevel: rebaseField('blunderCheckLevel', draft, base, server),
    threatCheckPerSession: rebaseField('threatCheckPerSession', draft, base, server),
    sparringGamesPerDay: rebaseField('sparringGamesPerDay', draft, base, server),
    reminderEnabled: rebaseField('reminderEnabled', draft, base, server),
    reminderHour: rebaseField('reminderHour', draft, base, server),
  };
  // Modes switched off from two pages would add up to all off, which the server rejects.
  if (allModesOff(next)) return server;
  const unchanged =
    next.weekdayMask === draft.weekdayMask &&
    next.puzzlesPerSession === draft.puzzlesPerSession &&
    next.blunderCheckPerSession === draft.blunderCheckPerSession &&
    next.blunderCheckLevel === draft.blunderCheckLevel &&
    next.threatCheckPerSession === draft.threatCheckPerSession &&
    next.sparringGamesPerDay === draft.sparringGamesPerDay &&
    next.reminderEnabled === draft.reminderEnabled &&
    next.reminderHour === draft.reminderHour;
  return unchanged ? draft : next;
}

export function useTrainSettingsDraft({ onSaved }: { onSaved?: () => void } = {}): TrainSettingsDraftApi {
  const { data, isPending, isError, save } = useTrainSettings();

  const [draft, setDraft] = useState<EditableTrainSettings | null>(null);
  // The settings response the draft was last synced to (the base of its unsaved edits).
  const [syncedData, setSyncedData] = useState<TrainSettingsResponse | undefined>(undefined);
  const [indicator, setIndicator] = useState<SettingsSaveIndicator>('idle');
  const savedTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const onSavedRef = useRef(onSaved);
  useEffect(() => {
    onSavedRef.current = onSaved;
  }, [onSaved]);

  // Seed the draft from the first settings response, then follow every later one (a refetch,
  // or our own cache write after a save). State is adjusted during render, not in an effect,
  // so the save effect below never sees a draft that is behind the server.
  //
  // Bug fix (prod, 2026-12-03): the draft used to be seeded once and never followed the
  // server, while the save effect re-ran whenever `data` changed. A second open Train page
  // (another tab, the installed PWA, another device) therefore saved its old draft back as
  // soon as it refetched a change made elsewhere: a blunder-check session shrunk from 12 to 6
  // on the phone grew back to 12, and the phone's drill could not finish it.
  if (data !== undefined && data !== syncedData) {
    setSyncedData(data);
    setDraft(
      draft === null || syncedData === undefined
        ? fromServer(data)
        : rebaseDraft(draft, fromServer(syncedData), fromServer(data)),
    );
  }

  const debouncedDraft = useDebounce(draft, TRAIN_SETTINGS_SAVE_DEBOUNCE_MS);

  // Fire the save only for a settled draft (no edit, and no server change just merged in,
  // still inside its debounce window) that differs from what the server last confirmed.
  // Only `update` can make it differ, so mounting and seeding never save.
  useEffect(() => {
    if (debouncedDraft === null || data === undefined) return;
    if (debouncedDraft !== draft) return;
    if (matchesServer(debouncedDraft, data)) return;
    save(
      {
        weekdayMask: debouncedDraft.weekdayMask,
        puzzlesPerSession: debouncedDraft.puzzlesPerSession,
        blunderCheckPerSession: debouncedDraft.blunderCheckPerSession,
        blunderCheckLevel: debouncedDraft.blunderCheckLevel ?? undefined,
        threatCheckPerSession: debouncedDraft.threatCheckPerSession,
        sparringGamesPerDay: debouncedDraft.sparringGamesPerDay,
        reminderEnabled: debouncedDraft.reminderEnabled,
        reminderHour: debouncedDraft.reminderHour,
        // Echo the current server value: this debounced save never writes a new intent;
        // only the iOS install-affordance tap does.
        reminderIntentAt: data.reminder_intent_at,
      },
      {
        onSuccess: () => {
          setIndicator('saved');
          if (savedTimeoutRef.current) clearTimeout(savedTimeoutRef.current);
          savedTimeoutRef.current = setTimeout(() => setIndicator('idle'), TRAIN_SETTINGS_SAVED_INDICATOR_MS);
          onSavedRef.current?.();
        },
        onError: () => {
          setIndicator('error');
        },
      },
    );
  }, [debouncedDraft, draft, data, save]);

  useEffect(() => {
    return () => {
      if (savedTimeoutRef.current) clearTimeout(savedTimeoutRef.current);
    };
  }, []);

  const update = useCallback((patch: TrainSettingsPatch): void => {
    setDraft((prev) => {
      if (prev === null) return prev;
      const next = { ...prev, ...(typeof patch === 'function' ? patch(prev) : patch) };
      return allModesOff(next) ? prev : next;
    });
  }, []);

  return { draft, update, indicator, setIndicator, isPending, isError };
}
