// @vitest-environment jsdom
/**
 * TrainTeaserCards.test.tsx: the two "coming soon" teasers on the Train landing. Both show to
 * everyone, beta users included. Neither card has anything to tap.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';

import { TrainTeaserCards } from '@/components/train/TrainTeaserCards';

afterEach(cleanup);

describe('TrainTeaserCards', () => {
  it('shows both teasers, Hilda on Threat Check and Sly on the nameless card', () => {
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

  it('has nothing to tap (pure teasers)', () => {
    render(<TrainTeaserCards />);
    expect(screen.getByTestId('train-teaser-cards').querySelectorAll('button, a, input')).toHaveLength(0);
  });
});
