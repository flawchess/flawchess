// @vitest-environment jsdom
/**
 * SettingsDialogButton.test.tsx: the desktop settings modal opens the full panel,
 * closes on Escape, and hands keyboard focus back to the cogwheel (a plain onClick button left focus on <body>).
 */
import { cleanup, fireEvent, render as rtlRender, screen, waitFor, type RenderOptions } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { SettingsDialogButton } from '@/components/settings/SettingsDialogButton';
import type { ReactElement } from 'react';
import { TooltipProvider } from '@/components/ui/tooltip';

// Radix tooltips need the provider the app mounts once at its root.
const render = (ui: ReactElement, options?: RenderOptions) =>
  rtlRender(ui, { wrapper: TooltipProvider, ...options });

// The real card needs a QueryClientProvider; this suite renders the panel bare.
vi.mock('@/components/feature-route/ThemesRouteStop', () => ({ ThemesRouteStop: () => null }));
vi.mock('@/components/settings/LeaderboardPrivacyCard', () => ({
  LeaderboardPrivacyCard: () => null,
}));
vi.mock('@/components/settings/BotGamesCard', () => ({
  BotGamesCard: () => null,
}));
// SettingsPanel reads the beta flag for the threat-arrows row (Phase 273 D-68); no QueryClient here.
vi.mock('@/hooks/useUserProfile', () => ({ useUserProfile: () => ({ data: undefined }) }));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe('SettingsDialogButton', () => {
  it('opens the full panel in a modal dialog', async () => {
    render(<SettingsDialogButton testId="btn-test-settings" />);
    fireEvent.click(screen.getByTestId('btn-test-settings'));

    const dialog = await screen.findByTestId('settings-dialog');
    expect(dialog.getAttribute('aria-modal')).toBe('true');
    expect(dialog.querySelector('[data-testid="settings-panel"]')).not.toBeNull();
  });

  it('closes on Escape and returns keyboard focus to the cogwheel', async () => {
    render(<SettingsDialogButton testId="btn-test-settings" />);
    const trigger = screen.getByTestId('btn-test-settings');
    trigger.focus();
    fireEvent.click(trigger);
    const dialog = await screen.findByTestId('settings-dialog');

    fireEvent.keyDown(dialog, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByTestId('settings-dialog')).toBeNull());
    expect(document.activeElement).toBe(trigger);
  });

  describe('panel-open tracking', () => {
    const track = vi.fn();

    beforeEach(() => {
      track.mockClear();
      window.umami = { track, identify: vi.fn() };
      window.history.pushState({}, '', '/openings');
    });

    afterEach(() => {
      delete window.umami;
      window.history.pushState({}, '', '/');
    });

    it('sends one panel-open settings per open, none on mount', async () => {
      render(<SettingsDialogButton testId="btn-test-settings" />);
      expect(track).not.toHaveBeenCalled();

      fireEvent.click(screen.getByTestId('btn-test-settings'));
      const dialog = await screen.findByTestId('settings-dialog');
      expect(track).toHaveBeenCalledTimes(1);
      expect(track).toHaveBeenCalledWith('panel-open', { page: 'openings', target: 'settings' });

      fireEvent.keyDown(dialog, { key: 'Escape' });
      await waitFor(() => expect(screen.queryByTestId('settings-dialog')).toBeNull());
      expect(track).toHaveBeenCalledTimes(1);

      fireEvent.click(screen.getByTestId('btn-test-settings'));
      await screen.findByTestId('settings-dialog');
      expect(track).toHaveBeenCalledTimes(2);
    });
  });
});
