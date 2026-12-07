// @vitest-environment jsdom
/**
 * BotGamesCard.test.tsx (Phase 278 AC-9): the card shows the two bot-games
 * settings from the profile, guests included, writes one setting per switch
 * through PUT /users/me/profile, adopts the response and invalidates every
 * other query so the open page refetches with the new population.
 */
import type { ReactNode } from 'react';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { apiClient } from '@/api/client';
import { BotGamesCard } from '@/components/settings/BotGamesCard';
import { USER_PROFILE_QUERY_KEY } from '@/hooks/useUserProfile';
import * as analytics from '@/lib/analytics';
import type { UserProfile } from '@/types/users';

const PROFILE = {
  email: 'player@example.com',
  is_superuser: false,
  is_guest: false,
  chess_com_username: null,
  lichess_username: 'player',
  created_at: '2026-01-01T00:00:00Z',
  last_login: null,
  chess_com_game_count: 0,
  lichess_game_count: 10,
  chess_com_last_sync_at: null,
  lichess_last_sync_at: null,
  impersonation: null,
  beta_enabled: false,
  leaderboard_hidden: false,
  bot_games_in_lists: true,
  bot_games_in_statistics: false,
  current_strength: null,
  feature_route: { steps: {}, current: null },
} as unknown as UserProfile;

const LISTS_SWITCH = 'settings-bot-games-lists-switch';
const STATS_SWITCH = 'settings-bot-games-statistics-switch';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function makeClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
}

function renderCard(client: QueryClient = makeClient()): QueryClient {
  function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  render(<BotGamesCard />, { wrapper: Wrapper });
  return client;
}

describe('BotGamesCard', () => {
  it('shows both settings from the profile: lists on, statistics off', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({ data: PROFILE });
    renderCard();

    const lists = await screen.findByTestId(LISTS_SWITCH);
    expect(lists.getAttribute('aria-checked')).toBe('true');
    expect(screen.getByTestId(STATS_SWITCH).getAttribute('aria-checked')).toBe('false');
  });

  it('renders for guests too (D-07)', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({ data: { ...PROFILE, is_guest: true } });
    renderCard();

    expect(await screen.findByTestId('settings-section-bot-games')).toBeTruthy();
  });

  it('saves one setting through the profile PUT, adopts the response and refreshes other queries', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({ data: PROFILE });
    const put = vi
      .spyOn(apiClient, 'put')
      .mockResolvedValue({ data: { ...PROFILE, bot_games_in_statistics: true } });
    const track = vi.spyOn(analytics, 'trackEvent').mockImplementation(() => {});

    const client = makeClient();
    client.setQueryData(['globalStats'], { by_time_control: [], by_color: [] });
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    renderCard(client);

    fireEvent.click(await screen.findByTestId(STATS_SWITCH));

    await waitFor(() => {
      expect(put).toHaveBeenCalledWith('/users/me/profile', { bot_games_in_statistics: true });
    });
    await waitFor(() => {
      expect(screen.getByTestId(STATS_SWITCH).getAttribute('aria-checked')).toBe('true');
    });
    expect(client.getQueryData<UserProfile>(USER_PROFILE_QUERY_KEY)?.bot_games_in_statistics).toBe(true);
    // The server applies the setting per endpoint and no query key carries it, so
    // every cached query except the profile is invalidated.
    expect(invalidate).toHaveBeenCalledTimes(1);
    expect(client.getQueryState(['globalStats'])?.isInvalidated).toBe(true);
    expect(client.getQueryState(USER_PROFILE_QUERY_KEY)?.isInvalidated).toBe(false);
    expect(track).toHaveBeenCalledWith('settings-change', {
      setting: 'bot-games-statistics',
      value: 'on',
    });
  });

  it('toggles a switch when its label text is clicked', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({ data: PROFILE });
    const put = vi.spyOn(apiClient, 'put').mockResolvedValue({ data: PROFILE });
    vi.spyOn(analytics, 'trackEvent').mockImplementation(() => {});
    renderCard();

    fireEvent.click(await screen.findByText('Include bot games in statistics'));

    await waitFor(() => {
      expect(put).toHaveBeenCalledWith('/users/me/profile', { bot_games_in_statistics: true });
    });
  });

  it('shows the save error and falls back to the stored state when the PUT fails', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({ data: PROFILE });
    vi.spyOn(apiClient, 'put').mockRejectedValue(new Error('boom'));
    vi.spyOn(analytics, 'trackEvent').mockImplementation(() => {});
    renderCard();

    fireEvent.click(await screen.findByTestId(LISTS_SWITCH));

    expect(await screen.findByTestId('settings-bot-games-error')).toBeTruthy();
    expect(screen.getByTestId(LISTS_SWITCH).getAttribute('aria-checked')).toBe('true');
  });
});
