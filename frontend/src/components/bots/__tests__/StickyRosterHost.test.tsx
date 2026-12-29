// @vitest-environment jsdom
import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StickyRosterHost } from '@/components/bots/StickyRosterHost';

let report: (top: number) => void = () => {};
const disconnect = vi.fn();

beforeEach(() => {
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(callback: (entries: { boundingClientRect: { top: number } }[]) => void) {
        report = (top) => act(() => callback([{ boundingClientRect: { top } }]));
      }
      observe(): void {}
      disconnect = disconnect;
    },
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe('StickyRosterHost', () => {
  it('has a backdrop only while it sticks to the top of the screen', () => {
    const { unmount } = render(<StickyRosterHost>Pick a bot</StickyRosterHost>);
    const host = screen.getByTestId('bots-roster-host');
    const hasBackdrop = (): boolean => host.classList.contains('backdrop-blur-sm');
    expect(host.classList.contains('sticky')).toBe(true);
    expect([host.dataset.stuck, hasBackdrop()]).toEqual(['false', false]);
    report(0);
    expect([host.dataset.stuck, hasBackdrop()]).toEqual(['true', true]);
    report(16);
    expect([host.dataset.stuck, hasBackdrop()]).toEqual(['false', false]);
    unmount();
    expect(disconnect).toHaveBeenCalledTimes(1);
  });
});
