// @vitest-environment jsdom
/**
 * TrainTeaserCards.test.tsx: the one "coming soon" teaser left on the Train landing (Phase 282
 * D-27: Threat Check became a live mode card). It shows to everyone and has nothing to tap.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';

import { TrainTeaserCards } from '@/components/train/TrainTeaserCards';

afterEach(cleanup);

describe('TrainTeaserCards', () => {
  it('shows the nameless teaser only, announced by Sly', () => {
    render(<TrainTeaserCards />);
    const routine = screen.getByTestId('train-teaser-routine');
    expect(routine.textContent).toContain('???');
    // The compact bubble names the persona for screen readers only.
    expect(within(routine).getByTestId('train-bot-bubble').getAttribute('aria-label')).toBe('Sly the Coyote');
    expect(routine.textContent).toContain('every drill so far was getting you ready for it.');
    expect(routine.textContent).toContain('Coming soon');
    // Threat Check is a live mode now: its teaser is gone.
    expect(screen.queryByTestId('train-teaser-threat-check')).toBeNull();
    expect(document.body.textContent).not.toContain('Threat Check');
  });

  it('uses the compact bubble: a face inside it, no visible name', () => {
    render(<TrainTeaserCards />);
    const card = screen.getByTestId('train-teaser-routine');
    expect(within(card).getByTestId('train-bot-avatar')).not.toBeNull();
    expect(within(card).queryByTestId('train-bot-name')).toBeNull();
    expect(card.textContent).not.toMatch(/Spike|Sly|Hilda/);
  });

  it('is a single card, an item of the landing grid, top-aligned beside the Threat Check card', () => {
    render(<TrainTeaserCards />);
    const card = screen.getByTestId('train-teaser-routine');
    expect(card.tagName).toBe('SECTION');
    expect(card.className).toContain('lg:self-start');
    expect(screen.queryByTestId('train-teaser-cards')).toBeNull();
  });

  it('has nothing to tap (a pure teaser)', () => {
    render(<TrainTeaserCards />);
    expect(screen.getByTestId('train-teaser-routine').querySelectorAll('button, a, input')).toHaveLength(0);
  });
});
