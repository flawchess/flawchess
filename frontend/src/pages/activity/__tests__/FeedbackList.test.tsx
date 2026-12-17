// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import type { FeedbackRow } from '@/types/activity';
import { FeedbackList } from '../FeedbackList';

function entry(overrides: Partial<FeedbackRow> = {}): FeedbackRow {
  return {
    id: 1,
    day: '2026-12-17',
    user_id: 77,
    username: 'writer_li',
    text: 'Nice board',
    rating: 4,
    page_url: '/analysis?game_id=42&ply=25',
    source: 'floating_button',
    ...overrides,
  };
}

function show(feedback: FeedbackRow[]): void {
  render(
    <MemoryRouter>
      <FeedbackList feedback={feedback} />
    </MemoryRouter>
  );
}

describe('FeedbackList', () => {
  afterEach(cleanup);

  it('shows author, rating and text, and links the page with its query', () => {
    show([entry()]);
    const text = screen.getByTestId('activity-feedback-1').textContent;
    expect(text).toContain('By writer_li · User ID 77');
    expect(text).toContain('4 of 5 stars');
    expect(text).toContain('Nice board');
    const link = screen.getByTestId('activity-feedback-1-page');
    expect(link.getAttribute('href')).toBe('/analysis?game_id=42&ply=25');
  });

  it.each(['javascript:alert(1)', 'https://evil.example/', '//evil.example/', '/\\evil.example/'])(
    'shows %s as text, not as a link',
    (page_url) => {
      show([entry({ page_url })]);
      expect(screen.getByText(page_url)).toBeTruthy();
      expect(screen.queryByRole('link')).toBeNull();
    }
  );

  it('shows markup in the text as text', () => {
    const text = '<img src=x onerror="alert(1)">';
    show([entry({ text, rating: null })]);
    expect(screen.getByText(text)).toBeTruthy();
    expect(document.querySelector('img')).toBeNull();
    expect(screen.getByText('No rating')).toBeTruthy();
  });

  it('shows the newest three and puts the rest behind "More"', () => {
    show([5, 4, 3, 2, 1].map((id) => entry({ id })));
    const more = screen.getByTestId('activity-feedback-more');
    expect(more.textContent).toBe('More (2)');
    const details = more.closest('details');
    expect(details?.open).toBe(false);
    const hidden = [...(details?.querySelectorAll('li') ?? [])].map((li) => li.dataset.testid);
    expect(hidden).toEqual(['activity-feedback-2', 'activity-feedback-1']);
    expect(screen.getAllByRole('listitem', { hidden: true })).toHaveLength(5);
  });

  it('has no "More" for three entries', () => {
    show([3, 2, 1].map((id) => entry({ id })));
    expect(screen.queryByTestId('activity-feedback-more')).toBeNull();
  });

  it('says so when there is none', () => {
    show([]);
    expect(screen.getByText('No feedback in the selected range.')).toBeTruthy();
  });
});
