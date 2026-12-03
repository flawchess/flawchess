// @vitest-environment jsdom
/**
 * useTrainSettingsDraft.test.ts: the shared settings draft against a settings row that
 * changes outside this page (another tab, the installed PWA, another device).
 *
 * Regression coverage for the prod bug of 2026-12-03: a blunder-check session shrunk from 12
 * to 6 on the phone grew back to 12 because a second open Train page still held 12 in its
 * draft and saved it back. Real timers, like the other draft tests (the debounce is 600 ms).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement } from 'react';
import type { ReactNode } from 'react';

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return {
    ...actual,
    trainApi: {
      ...actual.trainApi,
      getSettings: vi.fn(),
      updateSettings: vi.fn(),
    },
  };
});

import { trainApi } from '@/api/client';
import { TRAIN_SETTINGS_QUERY_KEY } from '@/hooks/useTrainSettings';
import { TRAIN_SETTINGS_SAVE_DEBOUNCE_MS, useTrainSettingsDraft } from '@/hooks/useTrainSettingsDraft';
import type { TrainSettingsResponse, TrainSettingsUpdate } from '@/types/train';

const SIZE_BEFORE = 12;
const SIZE_ELSEWHERE = 6;
const SIZE_LOCAL_EDIT = 9;
const MASK_BEFORE = 5;
const MASK_AFTER = 3;
/** Long enough for a debounced save that should NOT happen to have fired. */
const PAST_DEBOUNCE_MS = TRAIN_SETTINGS_SAVE_DEBOUNCE_MS + 300;
const WAIT_OPTIONS = { timeout: TRAIN_SETTINGS_SAVE_DEBOUNCE_MS + 2000 };

const BASE_SETTINGS: TrainSettingsResponse = {
  timezone: 'UTC',
  weekday_mask: MASK_BEFORE,
  puzzles_per_session: 6,
  reminder_enabled: false,
  reminder_hour: 18,
  reminder_intent_at: null,
  blunder_check_per_session: SIZE_BEFORE,
  blunder_check_level: null,
};

/** The settings row as the server holds it; the mocked GET and PUT read and write it. */
let serverRow: TrainSettingsResponse;

function pause(ms: number): Promise<void> {
  return act(() => new Promise<void>((resolve) => setTimeout(resolve, ms)));
}

function renderDraft() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const wrapper = ({ children }: { children: ReactNode }): ReactNode =>
    createElement(QueryClientProvider, { client }, children);
  const rendered = renderHook(() => useTrainSettingsDraft(), { wrapper });
  return { ...rendered, client };
}

/** Another page changes the row, and this page's settings query refetches (as on window focus). */
async function changeElsewhere(client: QueryClient, patch: Partial<TrainSettingsResponse>): Promise<void> {
  serverRow = { ...serverRow, ...patch };
  await act(() => client.refetchQueries({ queryKey: TRAIN_SETTINGS_QUERY_KEY }));
}

function savedBodies(): TrainSettingsUpdate[] {
  return vi.mocked(trainApi.updateSettings).mock.calls.map(([body]) => body);
}

beforeEach(() => {
  serverRow = { ...BASE_SETTINGS };
  vi.mocked(trainApi.getSettings).mockImplementation(async () => serverRow);
  vi.mocked(trainApi.updateSettings).mockImplementation(async (body: TrainSettingsUpdate) => {
    serverRow = { ...serverRow, ...body };
    return serverRow;
  });
});

afterEach(() => {
  cleanup();
  vi.mocked(trainApi.getSettings).mockReset();
  vi.mocked(trainApi.updateSettings).mockReset();
});

describe('useTrainSettingsDraft: a settings change made on another page', () => {
  it('is adopted by a page that has saved an edit before, and is never saved back', async () => {
    const { result, client } = renderDraft();
    await waitFor(() => expect(result.current.draft).not.toBeNull());

    // This page edits and saves something, so it is no longer a pristine draft.
    act(() => result.current.update({ weekdayMask: MASK_AFTER }));
    await waitFor(() => expect(trainApi.updateSettings).toHaveBeenCalledTimes(1), WAIT_OPTIONS);
    await waitFor(() => expect(serverRow.weekday_mask).toBe(MASK_AFTER));

    await changeElsewhere(client, { blunder_check_per_session: SIZE_ELSEWHERE });
    await pause(PAST_DEBOUNCE_MS);

    expect(trainApi.updateSettings).toHaveBeenCalledTimes(1);
    expect(serverRow.blunder_check_per_session).toBe(SIZE_ELSEWHERE);
    expect(result.current.draft?.blunderCheckPerSession).toBe(SIZE_ELSEWHERE);
  });

  it('is what the next save of an unrelated field sends', async () => {
    const { result, client } = renderDraft();
    await waitFor(() => expect(result.current.draft).not.toBeNull());

    await changeElsewhere(client, { blunder_check_per_session: SIZE_ELSEWHERE });
    act(() => result.current.update({ weekdayMask: MASK_AFTER }));
    await waitFor(() => expect(trainApi.updateSettings).toHaveBeenCalledTimes(1), WAIT_OPTIONS);

    expect(savedBodies()[0]).toMatchObject({
      weekday_mask: MASK_AFTER,
      blunder_check_per_session: SIZE_ELSEWHERE,
    });
  });

  it('never overwrites an edit this page has not saved yet', async () => {
    const { result, client } = renderDraft();
    await waitFor(() => expect(result.current.draft).not.toBeNull());

    act(() => result.current.update({ blunderCheckPerSession: SIZE_LOCAL_EDIT }));
    // The other page's change lands inside this page's debounce window.
    await changeElsewhere(client, { weekday_mask: MASK_AFTER });

    await waitFor(() =>
      expect(result.current.draft).toMatchObject({
        blunderCheckPerSession: SIZE_LOCAL_EDIT,
        weekdayMask: MASK_AFTER,
      }),
    );
    await waitFor(() => expect(trainApi.updateSettings).toHaveBeenCalled(), WAIT_OPTIONS);
    await pause(PAST_DEBOUNCE_MS);

    expect(trainApi.updateSettings).toHaveBeenCalledTimes(1);
    expect(savedBodies()[0]).toMatchObject({
      weekday_mask: MASK_AFTER,
      blunder_check_per_session: SIZE_LOCAL_EDIT,
    });
  });

  it('mounting and a refetch alone never save', async () => {
    const { result, client } = renderDraft();
    await waitFor(() => expect(result.current.draft).not.toBeNull());

    await changeElsewhere(client, { blunder_check_per_session: SIZE_ELSEWHERE });
    await pause(PAST_DEBOUNCE_MS);

    expect(trainApi.updateSettings).not.toHaveBeenCalled();
  });
});
