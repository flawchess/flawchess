// @vitest-environment jsdom
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { RouterProvider, createBrowserRouter } from 'react-router';

vi.mock('@/components/feature-route/ThemesRouteStop', () => ({ ThemesRouteStop: () => null }));
vi.mock('@/components/settings/LeaderboardPrivacyCard', () => ({ LeaderboardPrivacyCard: () => null }));
vi.mock('@/components/settings/BotGamesCard', () => ({ BotGamesCard: () => null }));
// SettingsPanel reads the admin flag for the threat-arrows row (Phase 282 D-50); no QueryClient here.
vi.mock('@/hooks/useUserProfile', () => ({ useUserProfile: () => ({ data: undefined }) }));
// FeedbackModal's useFeedback mutation needs a QueryClient; the menu tests only open the modal.
vi.mock('@/hooks/useFeedback', () => ({
  useFeedback: () => ({ mutate: vi.fn(), isPending: false, isError: false, isSuccess: false, error: null }),
}));

import { AnalysisMoreMenu, type AnalysisPlatformLink } from '../AnalysisMoreMenu';

beforeAll(() => {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
  class ResizeObserverStub {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  (globalThis as unknown as { ResizeObserver: typeof ResizeObserverStub }).ResizeObserver = ResizeObserverStub;
  Element.prototype.setPointerCapture = vi.fn();
  Element.prototype.releasePointerCapture = vi.fn();
  Element.prototype.hasPointerCapture = vi.fn(() => false);
});

let track: ReturnType<typeof vi.fn>;
const onFlip = vi.fn();
const onOpenPasteModal = vi.fn();
let dispose: (() => void) | null = null;

/** A real browser router: Leave reads the entry index the router keeps in history.state. */
function renderMenu(
  trigger: 'labelled' | 'tile' = 'labelled',
  platformLink: AnalysisPlatformLink | null = null,
  playFromHereUrl: string | null = '/bots?fen=x&color=black',
) {
  const router = createBrowserRouter([
    {
      path: '/analysis',
      element: (
        <AnalysisMoreMenu trigger={trigger} onFlip={onFlip} onOpenPasteModal={onOpenPasteModal} fen="fen" getPgn={() => 'pgn'} getShareUrl={() => '/analysis?game_id=1&ply=2'} platformLink={platformLink} playFromHereUrl={playFromHereUrl} />
      ),
    },
    { path: '/library', element: <div data-testid="library-page" /> },
    { path: '/train', element: <div data-testid="train-page" /> },
    { path: '/bots', element: <div data-testid="bots-page" /> },
  ]);
  dispose = () => router.dispose();
  render(<RouterProvider router={router} />);
  return router;
}

/** Radix DropdownMenu opens on pointerdown or Enter, never on a bare click. */
function openMenu(): void {
  fireEvent.keyDown(screen.getByTestId('analysis-btn-more'), { key: 'Enter' });
}

beforeEach(() => {
  track = vi.fn();
  window.umami = { track, identify: vi.fn() };
  window.history.replaceState(null, '', '/analysis');
});

afterEach(() => {
  cleanup();
  dispose?.();
  dispose = null;
  vi.clearAllMocks();
  delete window.umami;
  window.history.replaceState(null, '', '/');
});

describe('AnalysisMoreMenu', () => {
  it('lists Leave first and Flip last (nearest the thumb)', () => {
    renderMenu();
    expect(track).not.toHaveBeenCalled();
    openMenu();
    expect(screen.getAllByRole('menuitem').map((item) => item.getAttribute('data-testid'))).toEqual([
      'analysis-menu-leave',
      'analysis-menu-play-from-here',
      'analysis-menu-import',
      'analysis-menu-copy-pgn',
      'analysis-menu-copy-fen',
      'analysis-menu-share-link',
      'analysis-menu-settings',
      'analysis-menu-feedback',
      'analysis-menu-flip',
    ]);
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('panel-open', { page: 'analysis', target: 'analysis-more' });
  });

  it('desktop tile trigger: no Settings or Feedback item (the header holds both)', () => {
    renderMenu('tile');
    openMenu();
    expect(screen.getAllByRole('menuitem').map((item) => item.getAttribute('data-testid'))).toEqual([
      'analysis-menu-leave',
      'analysis-menu-play-from-here',
      'analysis-menu-import',
      'analysis-menu-copy-pgn',
      'analysis-menu-copy-fen',
      'analysis-menu-share-link',
      'analysis-menu-flip',
    ]);
  });

  it.each([
    ['lichess', 'https://lichess.org/abcd1234/black#12'],
    ['chess.com', 'https://www.chess.com/analysis/game/live/123?tab=details-tab&move=12'],
  ])('a %s game adds "Open on" after the share link: a new-tab link with the platform icon', (platform, url) => {
    renderMenu('tile', { platform, url });
    openMenu();
    expect(screen.getAllByRole('menuitem').map((item) => item.getAttribute('data-testid'))).toEqual([
      'analysis-menu-leave',
      'analysis-menu-play-from-here',
      'analysis-menu-import',
      'analysis-menu-copy-pgn',
      'analysis-menu-copy-fen',
      'analysis-menu-share-link',
      'analysis-menu-open-on-platform',
      'analysis-menu-flip',
    ]);
    const item = screen.getByTestId('analysis-menu-open-on-platform');
    expect(item.tagName).toBe('A');
    expect(item.getAttribute('href')).toBe(url);
    expect(item.getAttribute('target')).toBe('_blank');
    expect(item.getAttribute('rel')).toBe('noopener noreferrer');
    expect(item.textContent).toBe(`Open on ${platform}`);
    // The platform's own icon, hidden from the accessible name (the label already says it).
    expect(item.querySelector(`[aria-hidden="true"] svg[aria-label="${platform}"]`)).not.toBeNull();
    // Outbound links are invisible to Umami without the attribute pair.
    expect(item.getAttribute('data-umami-event')).toBe('outbound-platform-game');
    expect(item.getAttribute('data-umami-event-platform')).toBe(platform);
  });

  it('Flip flips once and keeps the board-tool flip event', () => {
    renderMenu();
    openMenu();
    track.mockClear();
    fireEvent.click(screen.getByTestId('analysis-menu-flip'));
    expect(onFlip).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('board-tool', { page: 'analysis', target: 'flip' });
  });

  it('Settings opens the sheet in place and keeps the panel-open settings event', async () => {
    const router = renderMenu();
    openMenu();
    track.mockClear();
    fireEvent.click(screen.getByTestId('analysis-menu-settings'));
    expect(await screen.findByTestId('settings-sheet')).toBeTruthy();
    expect(router.state.location.pathname).toBe('/analysis');
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('panel-open', { page: 'analysis', target: 'settings' });
  });

  it('Feedback opens the feedback modal in place and sends one panel-open feedback', async () => {
    const router = renderMenu();
    openMenu();
    track.mockClear();
    fireEvent.click(screen.getByTestId('analysis-menu-feedback'));
    expect(await screen.findByTestId('feedback-modal')).toBeTruthy();
    expect(router.state.location.pathname).toBe('/analysis');
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('panel-open', { page: 'analysis', target: 'feedback' });
  });

  it('Import opens the paste modal', () => {
    renderMenu();
    openMenu();
    fireEvent.click(screen.getByTestId('analysis-menu-import'));
    expect(onOpenPasteModal).toHaveBeenCalledTimes(1);
  });

  it('Leave goes back to the previous in-app page', async () => {
    window.history.replaceState(null, '', '/train');
    const router = renderMenu();
    await act(() => router.navigate('/analysis'));
    openMenu();
    fireEvent.click(screen.getByTestId('analysis-menu-leave'));
    expect(await screen.findByTestId('train-page')).toBeTruthy();
  });

  it('Leave falls back to the library when /analysis is the first entry, even after a replace', async () => {
    const router = renderMenu();
    await act(() => router.navigate('/analysis?game_id=1', { replace: true }));
    openMenu();
    fireEvent.click(screen.getByTestId('analysis-menu-leave'));
    await waitFor(() => expect(screen.getByTestId('library-page')).toBeTruthy());
  });

  it.each(['labelled', 'tile'] as const)('"Play from here" opens the bots page with the position (%s)', async (trigger) => {
    const router = renderMenu(trigger);
    openMenu();
    fireEvent.click(screen.getByTestId('analysis-menu-play-from-here'));
    await waitFor(() => expect(screen.getByTestId('bots-page')).toBeTruthy());
    expect(router.state.location.search).toBe('?fen=x&color=black');
    expect(track).toHaveBeenCalledWith('action', { page: 'analysis', target: 'play-from-here' });
  });

  it('"Play from here" is disabled where the game is over', () => {
    renderMenu('labelled', null, null);
    openMenu();
    const item = screen.getByTestId('analysis-menu-play-from-here');
    expect(item.getAttribute('aria-disabled')).toBe('true');
    fireEvent.click(item);
    expect(track).not.toHaveBeenCalledWith('action', expect.anything());
  });
});
