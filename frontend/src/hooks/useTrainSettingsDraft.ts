/**
 * useTrainSettingsDraft: the ONE local draft of the Train settings row, with the
 * debounced auto-save and the saved / error indicator.
 *
 * Every writer of `PUT /train/settings` on the Train landing edits this draft: the
 * weekday chips and reminder controls (`TrainScheduleSettings`), the per-mode session-size
 * steppers and the blunder-check level picker (`TrainModeSettings`), and a launcher row's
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
 * - A save fires TRAIN_SETTINGS_SAVE_DEBOUNCE_MS after the last edit, only when the settled
 *   draft differs from what the server last confirmed. `saveNow` skips the wait (a mode's
 *   Start, `useSavedStartActions`), and leaving the page saves what is still waiting.
 * - `onSaved` is called after a save actually persists (see `TrainStartScreen`'s
 *   `onSettingsSaved`); it is held in a ref so a parent re-render with a new callback
 *   identity can never re-fire an in-flight save.
 * - One save at a time: an edit made while one is in flight stays an edit, also when it goes back
 *   to the old value, and is saved after it.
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

/** One second (600 ms until the sizes got minus / plus buttons, 2026-12-29): slow taps must stay
 * one edit. A saved size acts at once on an open session, and one that is shrunk to what has been
 * played is complete for good, so a value on the way to the wanted one must not be saved. */
export const TRAIN_SETTINGS_SAVE_DEBOUNCE_MS = 1000;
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
  /** The draft holds an edit that the server has not confirmed yet. */
  isDirty: boolean;
  /** Saves an unsaved edit now instead of after the debounce. `isDirty` turns false once it is
   * stored, `indicator` turns 'error' when that failed. */
  saveNow: () => void;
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

function isSameSettings(a: EditableTrainSettings, b: EditableTrainSettings): boolean {
  return (
    a.weekdayMask === b.weekdayMask &&
    a.puzzlesPerSession === b.puzzlesPerSession &&
    a.blunderCheckPerSession === b.blunderCheckPerSession &&
    a.blunderCheckLevel === b.blunderCheckLevel &&
    a.threatCheckPerSession === b.threatCheckPerSession &&
    a.sparringGamesPerDay === b.sparringGamesPerDay &&
    a.reminderEnabled === b.reminderEnabled &&
    a.reminderHour === b.reminderHour
  );
}

function matchesServer(draft: EditableTrainSettings, data: TrainSettingsResponse): boolean {
  return isSameSettings(draft, fromServer(data));
}

/** The field of `draft` if this page edited it away from `base`, or from the value that is being
 * saved (`sent`), else the server's field. */
function rebaseField<K extends keyof EditableTrainSettings>(
  key: K,
  draft: EditableTrainSettings,
  base: EditableTrainSettings,
  server: EditableTrainSettings,
  sent: EditableTrainSettings | null,
): EditableTrainSettings[K] {
  const isEdited = draft[key] !== base[key] || (sent !== null && draft[key] !== sent[key]);
  return isEdited ? draft[key] : server[key];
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
  sent: EditableTrainSettings | null,
): EditableTrainSettings {
  const next: EditableTrainSettings = {
    weekdayMask: rebaseField('weekdayMask', draft, base, server, sent),
    puzzlesPerSession: rebaseField('puzzlesPerSession', draft, base, server, sent),
    blunderCheckPerSession: rebaseField('blunderCheckPerSession', draft, base, server, sent),
    blunderCheckLevel: rebaseField('blunderCheckLevel', draft, base, server, sent),
    threatCheckPerSession: rebaseField('threatCheckPerSession', draft, base, server, sent),
    sparringGamesPerDay: rebaseField('sparringGamesPerDay', draft, base, server, sent),
    reminderEnabled: rebaseField('reminderEnabled', draft, base, server, sent),
    reminderHour: rebaseField('reminderHour', draft, base, server, sent),
  };
  // Modes switched off from two pages would add up to all off, which the server rejects.
  if (allModesOff(next)) return server;
  return isSameSettings(next, draft) ? draft : next;
}

export function useTrainSettingsDraft({ onSaved }: { onSaved?: () => void } = {}): TrainSettingsDraftApi {
  const { data, isPending, isError, save } = useTrainSettings();

  const [draft, setDraft] = useState<EditableTrainSettings | null>(null);
  // The settings response the draft was last synced to (the base of its unsaved edits).
  const [syncedData, setSyncedData] = useState<TrainSettingsResponse | undefined>(undefined);
  const [indicator, setIndicator] = useState<SettingsSaveIndicator>('idle');
  // The save in flight. It outlives the answer by one render, so that the row the answer brings is
  // merged in with it below.
  const [saving, setSaving] = useState<{ draft: EditableTrainSettings; isSettled: boolean } | null>(null);
  // The draft whose save failed, until the next save. It is not sent again by itself. The server may
  // have stored it all the same (only the answer was lost), so any other draft counts as unsaved.
  const [failedDraft, setFailedDraft] = useState<EditableTrainSettings | null>(null);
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
  //
  // Bug fix (Phase 288 review): an amount set back while its save was in flight (plus, then minus)
  // equals the old row, so it counted as unedited, and the answer of that save replaced it.
  if (data !== undefined && data !== syncedData) {
    setSyncedData(data);
    setDraft(
      draft === null || syncedData === undefined
        ? fromServer(data)
        : rebaseDraft(draft, fromServer(syncedData), fromServer(data), saving?.draft ?? failedDraft),
    );
  }

  if (saving?.isSettled) setSaving(null);

  const debouncedDraft = useDebounce(draft, TRAIN_SETTINGS_SAVE_DEBOUNCE_MS);

  // `saving` as of now, not of the last render: one save at a time.
  const savingDraftRef = useRef<EditableTrainSettings | null>(null);
  const saveDraft = useCallback(
    (toSave: EditableTrainSettings, server: TrainSettingsResponse): void => {
      savingDraftRef.current = toSave;
      setSaving({ draft: toSave, isSettled: false });
      setFailedDraft(null);
      const settle = (): void => {
        savingDraftRef.current = null;
        setSaving({ draft: toSave, isSettled: true });
      };
      save(
        {
          weekdayMask: toSave.weekdayMask,
          puzzlesPerSession: toSave.puzzlesPerSession,
          blunderCheckPerSession: toSave.blunderCheckPerSession,
          blunderCheckLevel: toSave.blunderCheckLevel ?? undefined,
          threatCheckPerSession: toSave.threatCheckPerSession,
          sparringGamesPerDay: toSave.sparringGamesPerDay,
          reminderEnabled: toSave.reminderEnabled,
          reminderHour: toSave.reminderHour,
          // Echo the current server value: this save never writes a new intent;
          // only the iOS install-affordance tap does.
          reminderIntentAt: server.reminder_intent_at,
        },
        {
          onSuccess: () => {
            settle();
            setIndicator('saved');
            if (savedTimeoutRef.current) clearTimeout(savedTimeoutRef.current);
            savedTimeoutRef.current = setTimeout(() => setIndicator('idle'), TRAIN_SETTINGS_SAVED_INDICATOR_MS);
            onSavedRef.current?.();
          },
          onError: () => {
            settle();
            setFailedDraft(toSave);
            // The timer of the save before this one would clear the error.
            if (savedTimeoutRef.current) clearTimeout(savedTimeoutRef.current);
            setIndicator('error');
          },
        },
      );
    },
    [save],
  );

  const isDirty =
    draft !== null &&
    data !== undefined &&
    (saving !== null || failedDraft !== null || !matchesServer(draft, data));

  // Fire the save only for a settled draft (no edit, and no server change just merged in,
  // still inside its debounce window) that differs from what the server last confirmed.
  // Only `update` can make it differ, so mounting and seeding never save. An edit made during a
  // save waits for its answer.
  useEffect(() => {
    if (debouncedDraft === null || data === undefined) return;
    if (saving !== null || savingDraftRef.current !== null) return;
    if (debouncedDraft !== draft || debouncedDraft === failedDraft) return;
    if (!isDirty) return;
    saveDraft(debouncedDraft, data);
  }, [debouncedDraft, draft, data, saving, failedDraft, isDirty, saveDraft]);

  const saveNow = useCallback((): void => {
    if (draft === null || data === undefined || !isDirty) return;
    // An older failure must not read as this save's.
    setIndicator('idle');
    // The effect above sends the draft once the save in flight is answered.
    if (savingDraftRef.current !== null) return;
    saveDraft(draft, data);
  }, [draft, data, isDirty, saveDraft]);

  // Leaving the page inside the debounce window used to drop the edit. The ref holds what the last
  // render had; nothing is sent when the draft is saved or on its way. After a save in flight, this
  // one runs second (`useTrainSettings`' mutation scope).
  const saveOnLeaveRef = useRef<() => void>(() => {});
  useEffect(() => {
    saveOnLeaveRef.current = () => {
      if (draft === null || data === undefined) return;
      const sent = savingDraftRef.current;
      if (sent !== null ? isSameSettings(draft, sent) : !isDirty) return;
      saveDraft(draft, data);
    };
  }, [draft, data, isDirty, saveDraft]);
  useEffect(() => () => saveOnLeaveRef.current(), []);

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

  return { draft, update, indicator, setIndicator, isDirty, saveNow, isPending, isError };
}
