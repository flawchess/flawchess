// @vitest-environment jsdom
/**
 * Tests for ScoreConfidenceTooltip — the move-explorer Score popover body.
 *
 * Optional "Last played: <relative>" line.
 */
import { describe, it, expect, afterEach } from 'vitest';
import { render as rtlRender, cleanup, type RenderOptions } from '@testing-library/react';
import { ScoreConfidenceTooltip } from '../ScoreConfidenceTooltip';
import type { ReactElement } from 'react';
import { TooltipProvider } from '@/components/ui/tooltip';

// Radix tooltips need the provider the app mounts once at its root.
const render = (ui: ReactElement, options?: RenderOptions) =>
  rtlRender(ui, { wrapper: TooltipProvider, ...options });

afterEach(() => {
  cleanup();
});

describe('ScoreConfidenceTooltip — last played', () => {
  it('renders a "Last played" line when lastPlayedAt is provided', () => {
    const recentIso = new Date(Date.now() - 60 * 1000).toISOString(); // ~1 minute ago
    const { container } = render(
      <ScoreConfidenceTooltip
        level="high"
        pValue={0.02}
        score={0.7}
        gameCount={20}
        lastPlayedAt={recentIso}
      />,
    );
    expect(container.textContent).toContain('Last played:');
  });

  it('omits the "Last played" line when lastPlayedAt is null', () => {
    const { container } = render(
      <ScoreConfidenceTooltip
        level="low"
        pValue={0.3}
        score={0.5}
        gameCount={5}
        lastPlayedAt={null}
      />,
    );
    expect(container.textContent).not.toContain('Last played:');
  });

  it('omits the "Last played" line when lastPlayedAt is undefined (prop absent)', () => {
    const { container } = render(
      <ScoreConfidenceTooltip level="low" pValue={0.3} score={0.5} gameCount={5} />,
    );
    expect(container.textContent).not.toContain('Last played:');
  });

  it('still renders the methodology block when lastPlayedAt is provided', () => {
    const { container } = render(
      <ScoreConfidenceTooltip
        level="high"
        pValue={0.02}
        score={0.7}
        gameCount={20}
        lastPlayedAt={new Date().toISOString()}
      />,
    );
    expect(container.textContent).toContain('Wilson');
  });
});
