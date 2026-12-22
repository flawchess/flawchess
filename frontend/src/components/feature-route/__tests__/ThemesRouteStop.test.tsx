// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ThemesRouteStop } from '@/components/feature-route/ThemesRouteStop';

const mocks = vi.hoisted(() => ({
  dot: false,
  profile: undefined as { feature_route: object | null } | undefined,
  record: vi.fn(),
}));
vi.mock('@/hooks/useFeatureRoute', () => ({ useRouteDot: () => mocks.dot }));
vi.mock('@/hooks/useUserProfile', () => ({ useUserProfile: () => ({ data: mocks.profile }) }));
// A new callback per render, like the real hook after every change of the stored state.
vi.mock('@/hooks/useRecordFeatureRoute', () => ({
  useRecordFeatureRoute: () => (request: unknown) => mocks.record(request),
}));

const DOT = 'settings-theme-notification-dot';
const ROUTE = { steps: {}, current: null };

beforeEach(() => {
  mocks.dot = false;
  mocks.profile = { feature_route: ROUTE };
  mocks.record.mockClear();
});
afterEach(cleanup);

describe('ThemesRouteStop', () => {
  it('completes the step once, and keeps the dot on the heading while the panel is open', () => {
    mocks.dot = true;
    const { rerender } = render(<ThemesRouteStop />);
    expect(mocks.record.mock.calls).toEqual([[{ action: 'done', step: 'themes' }]]);

    mocks.dot = false; // the step is done, the route has moved on
    rerender(<ThemesRouteStop />);
    expect(screen.queryByTestId(DOT)).not.toBeNull();
    expect(mocks.record).toHaveBeenCalledTimes(1);
  });

  it('shows no dot when the route did not lead here, but still completes the step', () => {
    render(<ThemesRouteStop />);
    expect(screen.queryByTestId(DOT)).toBeNull();
    expect(mocks.record).toHaveBeenCalledTimes(1);
  });

  it('waits for the route state to load', () => {
    mocks.profile = undefined;
    const { rerender } = render(<ThemesRouteStop />);
    expect(mocks.record).not.toHaveBeenCalled();
    mocks.profile = { feature_route: ROUTE };
    rerender(<ThemesRouteStop />);
    expect(mocks.record).toHaveBeenCalledTimes(1);
  });
});
