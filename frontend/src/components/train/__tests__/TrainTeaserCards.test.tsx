// @vitest-environment jsdom
/**
 * TrainTeaserCards.test.tsx: the two "coming soon" teasers on the Train landing. Both show to
 * everyone, beta users included. Neither card has anything to tap.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';

import { TrainTeaserCards } from '@/components/train/TrainTeaserCards';

afterEach(cleanup);

describe('TrainTeaserCards', () => {
  /** The persona speaking on a card: the compact bubble names it for screen readers only. */
  const speakerOf = (card: HTMLElement): string | null =>
    within(card).getByTestId('train-bot-bubble').getAttribute('aria-label');

  it('shows both teasers, Spike on Threat Check and Sly on the nameless card', () => {
    render(<TrainTeaserCards />);
    const threat = screen.getByTestId('train-teaser-threat-check');
    expect(threat.textContent).toContain('Threat Check');
    expect(speakerOf(threat)).toBe('Spike the Hedgehog');
    expect(threat.textContent).toContain("Soon you'll learn to see it first.");
    expect(threat.textContent).toContain('Coming soon');
    const routine = screen.getByTestId('train-teaser-routine');
    expect(routine.textContent).toContain('???');
    expect(speakerOf(routine)).toBe('Sly the Coyote');
    expect(routine.textContent).toContain('every drill so far was getting you ready for it.');
  });

  it('uses the compact bubble: a face inside it, no visible name', () => {
    render(<TrainTeaserCards />);
    for (const slug of ['threat-check', 'routine']) {
      const card = screen.getByTestId(`train-teaser-${slug}`);
      expect(within(card).getByTestId('train-bot-avatar')).not.toBeNull();
      expect(within(card).queryByTestId('train-bot-name')).toBeNull();
      expect(card.textContent).not.toMatch(/Spike|Sly|Hilda/);
    }
  });

  it('lays the two cards side by side from lg', () => {
    render(<TrainTeaserCards />);
    const row = screen.getByTestId('train-teaser-cards');
    expect(row.className).toContain('grid-cols-1');
    expect(row.className).toContain('lg:grid-cols-2');
  });

  it('has nothing to tap (pure teasers)', () => {
    render(<TrainTeaserCards />);
    expect(screen.getByTestId('train-teaser-cards').querySelectorAll('button, a, input')).toHaveLength(0);
  });
});
