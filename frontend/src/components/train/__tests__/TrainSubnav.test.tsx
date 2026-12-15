// @vitest-environment jsdom
/**
 * TrainSubnav (Phase 273, AC-10): the Threat Check tab shows for beta users only.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { TrainSubnav } from '@/components/train/TrainSubnav';

afterEach(cleanup);

function renderSubnav(showThreatCheck: boolean) {
  return render(
    <MemoryRouter>
      <TrainSubnav active="today" showTodayRouteDot={false} showThreatCheck={showThreatCheck} />
    </MemoryRouter>,
  );
}

describe('TrainSubnav', () => {
  it('hides the Threat Check tab without the beta flag', () => {
    renderSubnav(false);
    expect(screen.getByTestId('tab-train-today')).toBeTruthy();
    expect(screen.queryByTestId('tab-train-threat-check')).toBeNull();
  });

  it('shows the Threat Check tab to beta users', () => {
    renderSubnav(true);
    expect(screen.getByTestId('tab-train-threat-check').textContent).toContain('Threats');
  });
});
