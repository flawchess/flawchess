// @vitest-environment jsdom
/**
 * BotGamesPointer.test.tsx (Phase 278 AC-8): the line in the Opponent filter's
 * place reports the setting of its own surface.
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { BotGamesPointer } from '@/components/filters/BotGamesPointer';

const profileState: { data: unknown } = { data: undefined };

vi.mock('@/hooks/useUserProfile', () => ({
  useUserProfile: () => profileState,
}));

afterEach(() => {
  cleanup();
  profileState.data = undefined;
});

describe('BotGamesPointer', () => {
  it.each([
    ['lists', true, false, 'Bot games: shown. Change in Settings.'],
    ['statistics', true, false, 'Bot games: hidden. Change in Settings.'],
    ['lists', false, true, 'Bot games: hidden. Change in Settings.'],
    ['statistics', false, true, 'Bot games: shown. Change in Settings.'],
  ] as const)('surface %s with lists=%s, statistics=%s reads "%s"', (surface, lists, stats, text) => {
    profileState.data = { bot_games_in_lists: lists, bot_games_in_statistics: stats };
    render(<BotGamesPointer surface={surface} />);
    expect(screen.getByTestId('filter-bot-games-pointer').textContent).toBe(text);
  });

  it('renders nothing before the profile has loaded', () => {
    render(<BotGamesPointer surface="lists" />);
    expect(screen.queryByTestId('filter-bot-games-pointer')).toBeNull();
  });
});
