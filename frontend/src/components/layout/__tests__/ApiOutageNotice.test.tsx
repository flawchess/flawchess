// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { apiClient } from '@/api/client';
import { ApiOutageNotice } from '@/components/layout/ApiOutageNotice';
import { OUTAGE_NOTICE_DELAY_MS, OUTAGE_POLL_INTERVAL_MS } from '@/lib/apiOutage';

function failWith(status: number) {
  return async (config: InternalAxiosRequestConfig) => {
    const response = { status, statusText: '', data: null, headers: {}, config };
    throw new AxiosError('failed', undefined, config, null, { ...response, headers: new AxiosHeaders() });
  };
}

describe('ApiOutageNotice', () => {
  let healthStatus = 502;

  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', vi.fn(async () => new Response(null, { status: healthStatus })));
  });

  afterEach(async () => {
    healthStatus = 200;
    await act(() => vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS));
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it.each([502, 521])('shows after an API request keeps hitting a %i, and goes away by itself', async (status) => {
    healthStatus = status;
    render(<ApiOutageNotice />);
    await expect(apiClient.get('/users/me', { adapter: failWith(status) })).rejects.toThrow();
    expect(screen.queryByTestId('api-outage-notice')).toBeNull();

    await act(() => vi.advanceTimersByTimeAsync(OUTAGE_NOTICE_DELAY_MS + OUTAGE_POLL_INTERVAL_MS));
    expect(screen.getByTestId('api-outage-notice').textContent).toContain('Down for maintenance');

    healthStatus = 200;
    await act(() => vi.advanceTimersByTimeAsync(OUTAGE_POLL_INTERVAL_MS));
    expect(screen.queryByTestId('api-outage-notice')).toBeNull();
  });

  it('can be closed, and a press on it does not reach a dialog that listens for outside presses', async () => {
    healthStatus = 502;
    const outsidePress = vi.fn();
    document.addEventListener('pointerdown', outsidePress);
    render(<ApiOutageNotice />);
    await expect(apiClient.get('/users/me', { adapter: failWith(502) })).rejects.toThrow();
    await act(() => vi.advanceTimersByTimeAsync(OUTAGE_NOTICE_DELAY_MS + OUTAGE_POLL_INTERVAL_MS));
    // A dialog hides the app root and turns off pointer events on `body`.
    const notice = screen.getByTestId('api-outage-notice');
    expect(notice.parentElement).toBe(document.body);
    expect(notice.classList).toContain('pointer-events-auto');
    fireEvent.pointerDown(screen.getByTestId('btn-api-outage-dismiss'));
    expect(outsidePress).not.toHaveBeenCalled();
    document.removeEventListener('pointerdown', outsidePress);
    fireEvent.click(screen.getByTestId('btn-api-outage-dismiss'));
    expect(screen.queryByTestId('api-outage-notice')).toBeNull();
  });

  it.each([400, 401, 404, 500])('does not check the API after a %i', async (status) => {
    render(<ApiOutageNotice />);
    await expect(apiClient.get('/users/me', { adapter: failWith(status) })).rejects.toThrow();
    await vi.advanceTimersByTimeAsync(OUTAGE_NOTICE_DELAY_MS + OUTAGE_POLL_INTERVAL_MS);
    expect(fetch).not.toHaveBeenCalled();
  });
});
