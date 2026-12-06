// @vitest-environment jsdom
/**
 * TrainTeaserCards.test.tsx: the two "coming soon" teasers on the Train landing. Threat Check
 * shows to everyone but beta users (they have its tab) and stays hidden while the profile loads;
 * the nameless routine-game card always shows. Neither card has anything to tap.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';

let profileMock: { data: { beta_enabled: boolean } | undefined };
vi.mock('@/hooks/useUserProfile', () => ({
  useUserProfile: () => profileMock,
}));

import { TrainTeaserCards } from '@/components/train/TrainTeaserCards';

afterEach(cleanup);

describe('TrainTeaserCards', () => {
  it('shows both teasers to a non-beta user, Hilda on Threat Check and Sly on the nameless card', () => {
    profileMock = { data: { beta_enabled: false } };
    render(<TrainTeaserCards />);
    const threat = screen.getByTestId('train-teaser-threat-check');
    expect(threat.textContent).toContain('Threat Check');
    expect(screen.getByTestId('train-teaser-name-threat-check').textContent).toBe('Hilda the Hippo');
    expect(threat.textContent).toContain('Coming soon');
    const routine = screen.getByTestId('train-teaser-routine');
    expect(routine.textContent).toContain('???');
    expect(screen.getByTestId('train-teaser-name-routine').textContent).toBe('Sly the Coyote');
    expect(routine.textContent).toContain('every drill so far was getting you ready for it.');
  });

  it('hides the Threat Check teaser from a beta user, who already has the tab', () => {
    profileMock = { data: { beta_enabled: true } };
    render(<TrainTeaserCards />);
    expect(screen.queryByTestId('train-teaser-threat-check')).toBeNull();
    expect(screen.getByTestId('train-teaser-routine')).toBeTruthy();
  });

  it('keeps the Threat Check teaser hidden while the profile loads, so it never flashes for a beta user', () => {
    profileMock = { data: undefined };
    render(<TrainTeaserCards />);
    expect(screen.queryByTestId('train-teaser-threat-check')).toBeNull();
    expect(screen.getByTestId('train-teaser-routine')).toBeTruthy();
  });

  it('has nothing to tap (pure teasers)', () => {
    profileMock = { data: { beta_enabled: false } };
    render(<TrainTeaserCards />);
    expect(screen.getByTestId('train-teaser-cards').querySelectorAll('button, a, input')).toHaveLength(0);
  });
});
