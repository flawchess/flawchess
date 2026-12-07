// @vitest-environment jsdom
/**
 * The named empty state shown on Openings/Endgames/GlobalStats
 * when the Human+Rated analytics defaults are the ONLY
 * thing that emptied the population.
 */
import { describe, it, expect, afterEach, vi } from 'vitest';
import { render, screen, cleanup } from '@testing-library/react';
import {
  shouldShowNoHumanRatedGames,
  NoHumanRatedGamesState,
} from '../no-human-rated-games-state';
import { DEFAULT_FILTERS } from '@/components/filters/FilterPanel';
import type { FilterState } from '@/components/filters/FilterPanel';

const profileState: { data: unknown } = { data: undefined };
vi.mock('@/hooks/useUserProfile', () => ({
  useUserProfile: () => profileState,
}));

afterEach(() => {
  cleanup();
  profileState.data = undefined;
});

describe('shouldShowNoHumanRatedGames', () => {
  it('is true at the defaults with a positive game count', () => {
    expect(shouldShowNoHumanRatedGames(DEFAULT_FILTERS, 5)).toBe(true);
  });

  it('is false when totalGames is 0', () => {
    expect(shouldShowNoHumanRatedGames(DEFAULT_FILTERS, 0)).toBe(false);
  });

  it('is false when totalGames is null', () => {
    expect(shouldShowNoHumanRatedGames(DEFAULT_FILTERS, null)).toBe(false);
  });

  it('is false when any FILTER_DOT_FIELDS field diverges from the default (time control)', () => {
    const withTimeControl: FilterState = { ...DEFAULT_FILTERS, timeControls: ['blitz'] };
    expect(shouldShowNoHumanRatedGames(withTimeControl, 5)).toBe(false);
  });
});

describe('NoHumanRatedGamesState', () => {
  it('renders the testid and reports the supplied count', () => {
    render(<NoHumanRatedGamesState totalGames={42} />);
    const node = screen.getByTestId('empty-no-human-rated-games');
    expect(node).toBeTruthy();
    expect(node.textContent).toContain('42');
    expect(node.textContent).toContain('No rated games against humans');
  });

  it('points to the Rated filter and the bot games setting, not the removed Opponent filter', () => {
    render(<NoHumanRatedGamesState totalGames={3} />);
    const text = screen.getByTestId('empty-no-human-rated-games').textContent ?? '';
    expect(text).toContain('Rated filter');
    expect(text).toContain('Include bot games in statistics');
    expect(text).not.toContain('Opponent');
  });

  it('leaves out the Settings sentence when bot games are already in the statistics', () => {
    profileState.data = { bot_games_in_statistics: true };
    render(<NoHumanRatedGamesState totalGames={3} />);
    const text = screen.getByTestId('empty-no-human-rated-games').textContent ?? '';
    expect(text).toContain('Rated filter');
    expect(text).not.toContain('Include bot games in statistics');
  });

  it('falls back to 0 when totalGames is null', () => {
    render(<NoHumanRatedGamesState totalGames={null} />);
    const node = screen.getByTestId('empty-no-human-rated-games');
    expect(node.textContent).toContain('You have 0 games');
  });
});
