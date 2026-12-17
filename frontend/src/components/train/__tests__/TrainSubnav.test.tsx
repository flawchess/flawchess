// @vitest-environment jsdom
/**
 * TrainSubnav: three tabs. Threat Check has no tab (Phase 282 D-27 removed the beta-only one).
 */
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { TrainSubnav } from '@/components/train/TrainSubnav';

afterEach(cleanup);

describe('TrainSubnav', () => {
  it('shows Today, Leaderboard and Archive, and no Threat Check tab', () => {
    render(
      <MemoryRouter>
        <TrainSubnav active="today" showTodayRouteDot={false} />
      </MemoryRouter>,
    );
    const tabs = Array.from(screen.getByTestId('train-tabs').querySelectorAll('[data-testid^="tab-train-"]')).map(
      (tab) => tab.getAttribute('data-testid'),
    );
    expect(tabs).toEqual(['tab-train-today', 'tab-train-leaderboard', 'tab-train-archive']);
    expect(screen.queryByTestId('tab-train-threat-check')).toBeNull();
    expect(screen.getByTestId('train-tabs').textContent).not.toContain('Threats');
  });
});
