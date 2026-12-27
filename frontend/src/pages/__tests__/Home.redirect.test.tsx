// @vitest-environment jsdom
/**
 * Regression coverage for the Home redirect rule.
 *
 * Guests leave the home CTA for /train (the hero feature, no import needed).
 * Registered accounts with games go to the section they used last
 * (/library/games when none is stored), zero-game ones to /library/import.
 * There is no /welcome destination anymore.
 */

import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route, useLocation } from 'react-router';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { vi } from 'vitest';
import { apiClient } from '@/api/client';
import { HomePage } from '@/pages/Home';
import { RETURN_TO_STORAGE_KEY, stashReturnTo } from '@/lib/returnTo';
import { LAST_SECTION_STORAGE_KEY, rememberLastSection } from '@/lib/lastSection';

// ── Auth mock — fixed token so HomePage takes the authenticated branch ────────

const mockLogout = vi.fn();
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ token: 'test-token', logout: mockLogout }),
}));

// ── Location spy ──────────────────────────────────────────────────────────────

function LocationDisplay() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname}</div>;
}

// ── Render helper ─────────────────────────────────────────────────────────────

interface ProfileFixture {
  is_guest: boolean;
  chess_com_game_count: number;
  lichess_game_count: number;
}

function renderHome(profile: ProfileFixture) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  qc.setQueryData(['userProfile'], profile);
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="*" element={<LocationDisplay />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  localStorage.clear();
  sessionStorage.clear();
});

// ── Tests ─────────────────────────────────────────────────────────────────────

describe('HomePage redirect', () => {
  it('zero-game guest resolves to /train', () => {
    renderHome({ is_guest: true, chess_com_game_count: 0, lichess_game_count: 0 });
    expect(screen.getByTestId('location').textContent).toBe('/train');
  });

  it('zero-game registered account resolves to /library/import', () => {
    renderHome({ is_guest: false, chess_com_game_count: 0, lichess_game_count: 0 });
    expect(screen.getByTestId('location').textContent).toBe('/library/import');
  });

  it('stays on / when the profile cannot be loaded, instead of sending everybody to the import page', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    vi.spyOn(apiClient, 'get').mockRejectedValue(new Error('502'));
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="*" element={<LocationDisplay />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect((await screen.findByTestId('home-profile-error')).textContent).toContain('Failed to load your profile');
    expect(screen.queryByTestId('location')).toBeNull();

    // The page has no navigation, so it needs its own ways out.
    fireEvent.click(screen.getByTestId('btn-home-profile-logout'));
    expect(mockLogout).toHaveBeenCalledTimes(1);
    vi.mocked(apiClient.get).mockResolvedValue({
      data: { is_guest: false, chess_com_game_count: 10, lichess_game_count: 0 },
    });
    fireEvent.click(screen.getByTestId('btn-home-profile-retry'));
    await waitFor(() => expect(screen.getByTestId('location').textContent).toBe('/library/games'));
    vi.restoreAllMocks();
  });

  it('guest with games resolves to /train', () => {
    renderHome({ is_guest: true, chess_com_game_count: 10, lichess_game_count: 0 });
    expect(screen.getByTestId('location').textContent).toBe('/train');
  });

  it('registered account with games resolves to /library/games', () => {
    renderHome({ is_guest: false, chess_com_game_count: 10, lichess_game_count: 0 });
    expect(screen.getByTestId('location').textContent).toBe('/library/games');
  });

  it('never produces a /welcome destination for any profile fixture', () => {
    const fixtures: ProfileFixture[] = [
      { is_guest: true, chess_com_game_count: 0, lichess_game_count: 0 },
      { is_guest: false, chess_com_game_count: 0, lichess_game_count: 0 },
      { is_guest: true, chess_com_game_count: 10, lichess_game_count: 0 },
    ];
    for (const profile of fixtures) {
      const { unmount } = renderHome(profile);
      expect(screen.getByTestId('location').textContent).not.toBe('/welcome');
      unmount();
    }
  });
});

describe('HomePage last-used section', () => {
  const withGames: ProfileFixture = { is_guest: false, chess_com_game_count: 10, lichess_game_count: 0 };

  it('registered account with games returns to the section it used last', () => {
    rememberLastSection('/train/blunder-check');
    renderHome(withGames);
    expect(screen.getByTestId('location').textContent).toBe('/train');
  });

  it('a later section replaces the earlier one', () => {
    rememberLastSection('/train');
    rememberLastSection('/endgames/stats');
    renderHome(withGames);
    expect(screen.getByTestId('location').textContent).toBe('/endgames');
  });

  it('an unknown stored value falls back to /library/games', () => {
    localStorage.setItem(LAST_SECTION_STORAGE_KEY, '//evil.com');
    renderHome(withGames);
    expect(screen.getByTestId('location').textContent).toBe('/library/games');
  });

  it('zero-game registered account ignores the stored section', () => {
    rememberLastSection('/train');
    renderHome({ is_guest: false, chess_com_game_count: 0, lichess_game_count: 0 });
    expect(screen.getByTestId('location').textContent).toBe('/library/import');
  });

  it('guest ignores the stored section and lands on /train', () => {
    rememberLastSection('/bots');
    renderHome({ is_guest: true, chess_com_game_count: 10, lichess_game_count: 0 });
    expect(screen.getByTestId('location').textContent).toBe('/train');
  });

  it('a stashed return path wins over the stored section', () => {
    rememberLastSection('/train');
    stashReturnTo('/bots');
    renderHome(withGames);
    expect(screen.getByTestId('location').textContent).toBe('/bots');
  });
});

describe('HomePage post-auth return path', () => {
  it('stashed /train wins over /library/import for a zero-game signup', () => {
    stashReturnTo('/train');
    renderHome({ is_guest: false, chess_com_game_count: 0, lichess_game_count: 0 });
    expect(screen.getByTestId('location').textContent).toBe('/train');
  });

  it('stashed /bots wins over /library/games for an account with games', () => {
    stashReturnTo('/bots');
    renderHome({ is_guest: true, chess_com_game_count: 10, lichess_game_count: 0 });
    expect(screen.getByTestId('location').textContent).toBe('/bots');
  });

  it('an unsafe stashed value falls back to the default landing', () => {
    sessionStorage.setItem(RETURN_TO_STORAGE_KEY, '//evil.com');
    renderHome({ is_guest: false, chess_com_game_count: 0, lichess_game_count: 0 });
    expect(screen.getByTestId('location').textContent).toBe('/library/import');
  });
});
