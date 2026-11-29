// @vitest-environment jsdom
/**
 * MaiaHumanPanel tests.
 *
 * Thin composition component: a Card whose header carries the title, the info tooltip and
 * (with `onToggleEnabled`) the switch, whose body holds the MovesByRatingChart and whose
 * footer holds the caller's ELO slider.
 * Verifies wiring, not the child components' own behavior (each has its own test
 * suite already).
 */

import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';

import { MaiaHumanPanel } from '../MaiaHumanPanel';

beforeAll(() => {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
  class ResizeObserverStub {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  (globalThis as unknown as { ResizeObserver: typeof ResizeObserverStub }).ResizeObserver =
    ResizeObserverStub;
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('MaiaHumanPanel', () => {
  it('renders the chart (ELO selector now lives outside the card)', () => {
    render(
      <MaiaHumanPanel
        selectedElo={1500}
        perElo={[]}
        playedSan={null}
        bestSan={null}
        shownSans={[]}
        qualityBySan={new Map()}
        mover="white"
        engineTopLines={[]}
        isLadderComplete={false}
      />,
    );
    expect(screen.getByTestId('moves-by-rating-chart')).toBeTruthy();
    // The ELO slider was moved out below the card.
    expect(screen.queryByTestId('analysis-elo-selector')).toBeNull();
  });

  it('without onToggleEnabled: header with title and info tooltip but no switch', () => {
    render(
      <MaiaHumanPanel
        selectedElo={1500}
        perElo={[]}
        playedSan={null}
        bestSan={null}
        shownSans={[]}
        qualityBySan={new Map()}
        mover="white"
        engineTopLines={[]}
        isLadderComplete={false}
      />,
    );
    const header = screen.getByTestId('maia-human-header');
    expect(header.textContent).toMatch(/Human Move Probability/);
    expect(header.querySelector('[data-testid="maia-info-popover"]')).toBeTruthy();
    expect(screen.queryByTestId('btn-analysis-maia-toggle')).toBeNull();
  });

  it('with onToggleEnabled: header with the switch, title and info tooltip; slider in the footer', () => {
    render(
      <MaiaHumanPanel
        selectedElo={1500}
        perElo={[]}
        playedSan={null}
        bestSan={null}
        shownSans={[]}
        qualityBySan={new Map()}
        mover="white"
        engineTopLines={[]}
        isLadderComplete={false}
        onToggleEnabled={vi.fn()}
        footer={<div data-testid="slider-stub" />}
      />,
    );
    const header = screen.getByTestId('maia-human-header');
    expect(header.textContent).toMatch(/Human Move Probability/);
    expect(header.querySelector('[data-testid="btn-analysis-maia-toggle"]')).toBeTruthy();
    expect(header.querySelector('[data-testid="maia-info-popover"]')).toBeTruthy();
    expect(screen.getByTestId('maia-human-footer').querySelector('[data-testid="slider-stub"]')).toBeTruthy();
  });

  it('no longer renders the removed attribution legal box', () => {
    render(
      <MaiaHumanPanel
        selectedElo={1500}
        perElo={[]}
        playedSan={null}
        bestSan={null}
        shownSans={[]}
        qualityBySan={new Map()}
        mover="white"
        engineTopLines={[]}
        isLadderComplete={false}
      />,
    );
    expect(screen.queryByTestId('maia-attribution')).toBeNull();
  });

  it('says Maia is off instead of a skeleton when switched off', () => {
    render(
      <MaiaHumanPanel
        selectedElo={1500}
        perElo={[]}
        playedSan={null}
        bestSan={null}
        shownSans={[]}
        qualityBySan={new Map()}
        mover="white"
        engineTopLines={[]}
        isLadderComplete={false}
        enabled={false}
      />,
    );
    expect(screen.getByTestId('maia-off-notice').textContent).toMatch(/Maia is off/);
    expect(screen.queryByTestId('moves-by-rating-chart')).toBeNull();
    // The info tooltip stays reachable.
    expect(screen.getByTestId('maia-info-popover')).toBeTruthy();
  });
});
