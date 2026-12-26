// @vitest-environment jsdom
/**
 * Empty ranked sample, filter-free ranked hook and one synced TC across every
 * section, plus the per-TC
 * timelines. The ranked hook is mocked.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import type { EndgameRankedStatsResponse } from '@/types/endgames';
import type { EndgameInsightsResponse } from '@/types/insights';
import type { ThinRankedSample } from '@/components/insights/thinRankedSample';
import { buildRankedResponse, buildRankedTc, buildWdl } from './stats/rankedFixtures';

const { insightsState, rankedHook, rankedState } = vi.hoisted(() => {
  const state: { data: EndgameRankedStatsResponse | null } = { data: null };
  return {
    // cacheIsEmpty: the server has no report yet, the state that auto-generates one.
    insightsState: {
      cacheIsEmpty: false,
      report: null as EndgameInsightsResponse | null,
      generate: vi.fn(async () => undefined),
    },
    rankedState: state,
    rankedHook: vi.fn<
      (options?: { enabled?: boolean }) => {
        data: EndgameRankedStatsResponse | null;
        isLoading: boolean;
        isError: boolean;
      }
    >(() => ({
      data: state.data,
      isLoading: false,
      isError: false,
    })),
  };
});

vi.mock('@/hooks/useEndgames', () => ({
  useEndgameRankedStats: rankedHook,
}));

vi.mock('@/hooks/useEndgameInsights', () => ({
  useEndgameInsightsGenerating: () => false,
  useCachedEndgameInsights: () => ({
    data: insightsState.report,
    isLoading: false,
    isError: false,
    isSuccess: insightsState.cacheIsEmpty,
    dataUpdatedAt: 1,
  }),
  useEndgameInsights: () => ({
    mutateAsync: insightsState.generate,
    isPending: false,
    isError: false,
    error: null,
  }),
}));

vi.mock('@/hooks/useImport', () => ({
  useActiveJobs: () => ({ data: [], isLoading: false, isError: false }),
}));

vi.mock('@/components/insights/EndgameInsightsBlock', () => ({
  EndgameInsightsBlock: ({
    insights,
    thinSample,
  }: {
    insights: EndgameInsightsResponse | null;
    thinSample: ThinRankedSample | null;
  }) => (
    <div
      data-testid="mock-endgame-insights-block"
      data-has-report={insights !== null}
      data-thin={thinSample === null ? 'no' : `${thinSample.rankedGames} ${thinSample.tc}`}
    />
  ),
}));

// The charts keep their own tests; here they only expose the series they were given.
vi.mock('@/components/charts/EndgameScoreOverTimeChart', () => ({
  EndgameScoreOverTimeChart: ({ timeline, windowSize }: { timeline: unknown[]; windowSize: number }) => (
    <div
      data-testid="mock-score-chart"
      data-points={timeline.length}
      data-window={windowSize}
    />
  ),
}));
vi.mock('@/components/charts/EndgameClockDiffOverTimeChart', () => ({
  EndgameClockDiffOverTimeChart: () => <div data-testid="mock-clock-timeline" />,
}));
vi.mock('@/components/charts/ScoreGapByTimePressureChart', () => ({
  ScoreGapByTimePressureChart: () => <div data-testid="mock-pressure-curve" />,
}));
vi.mock('@/components/charts/EndgameEloTimelineSection', () => ({
  EndgameEloTimelineSection: ({
    data,
  }: {
    data: { combos: unknown[]; timeline_window: number };
  }) => (
    <div
      data-testid="mock-elo-timeline"
      data-combos={data.combos.length}
      data-window={data.timeline_window}
    />
  ),
}));

type TabModule = typeof import('./EndgameStatsTab');
let EndgameStatsTab: TabModule['EndgameStatsTab'];

beforeEach(async () => {
  // The TC selection is module-level state: load a fresh copy per test.
  vi.resetModules();
  localStorage.clear();
  rankedHook.mockClear();
  insightsState.cacheIsEmpty = false;
  insightsState.report = null;
  insightsState.generate.mockClear();
  ({ EndgameStatsTab } = await import('./EndgameStatsTab'));
});

afterEach(cleanup);

function renderTab() {
  return render(
    <MemoryRouter>
      <EndgameStatsTab tier2 onCategorySelect={vi.fn()} />
    </MemoryRouter>,
  );
}

function byId(testId: string): HTMLElement {
  const element = screen.queryByTestId(testId);
  expect(element, `element ${testId} present`).not.toBeNull();
  return element as HTMLElement;
}

const BLITZ_POINT = {
  date: '2026-01-05',
  score_difference: 0.05,
  endgame_game_count: 25,
  non_endgame_game_count: 25,
  per_week_total_games: 50,
  per_week_endgame_games: 25,
  endgame_score: 0.55,
  non_endgame_score: 0.5,
  endgame_opp_rating_avg: 1500,
  non_endgame_opp_rating_avg: 1500,
};

describe('EndgameStatsTab empty ranked sample', () => {
  it('shows exactly one empty state that names what qualifies and links to the Games tab', () => {
    rankedState.data = buildRankedResponse([]);
    const { container } = renderTab();
    expect(container.querySelectorAll('[data-testid="endgame-stats-empty-state"]')).toHaveLength(1);
    const text = byId('endgame-stats-empty-state').textContent ?? '';
    expect(text).toContain('rated');
    expect(text).toContain('human');
    expect(text).toContain('±100 Elo');
    expect(text).toContain('36 months');
    const link = byId('btn-empty-see-endgame-games');
    expect(link.getAttribute('href')).toBe('/endgames/games');
    expect(screen.queryByTestId('endgame-overall-section')).toBeNull();
  });
});

describe('EndgameStatsTab with a ranked payload', () => {
  beforeEach(() => {
    rankedState.data = buildRankedResponse([
      buildRankedTc('blitz', {
        ranked_games: 180,
        overall: {
          endgame_wdl: buildWdl(50, 0, 50),
          non_endgame_wdl: buildWdl(60, 0, 40),
          entry_flow: {
            entry_eval_mean_pawns: 0.2,
            entry_eval_n: 10,
            expected_score: 0.5,
            actual_score: 0.5,
            n: 10,
          },
        },
        score_gap_timeline: [BLITZ_POINT],
        score_gap_timeline_window: 100,
        elo_timeline: [],
        elo_timeline_window: 80,
      }),
      buildRankedTc('rapid', { ranked_games: 871, score_gap_timeline: [], elo_timeline_window: 100 }),
    ]);
  });

  it('renders the Overall section for the default TC', () => {
    renderTab();
    byId('endgame-overall-section');
    expect(byId('tc-switch-endgame-stats-rapid').getAttribute('aria-pressed')).toBe('true');
  });

  it('calls the ranked hook without any filter argument', () => {
    renderTab();
    expect(rankedHook).toHaveBeenCalled();
    for (const call of rankedHook.mock.calls) {
      expect(call).toHaveLength(1);
      expect(Object.keys(call[0] ?? {})).toEqual(['enabled']);
    }
  });

  it('switches every section from the one sticky switch', () => {
    renderTab();
    for (const section of [
      'endgame-overall-section',
      'endgame-metrics-tc-section',
      'endgame-time-pressure-section',
      'endgame-type-breakdown-section',
    ]) {
      byId(section);
    }
    // One switch for the tab, inside the sticky bar; no section carries its own.
    expect(screen.getAllByRole('group', { name: 'Time control' })).toHaveLength(1);
    expect(byId('endgame-stats-tc-bar').contains(byId('tc-switch-endgame-stats'))).toBe(true);
    expect(byId('endgame-overall-no-endgame-score').textContent).toBe('59.0%');

    fireEvent.click(byId('tc-switch-endgame-stats-blitz'));

    expect(byId('tc-switch-endgame-stats-blitz').getAttribute('aria-pressed')).toBe('true');
    // Blitz fixture: no-endgame 60W/40L -> 60.0%, endgame 50W/50L -> 50.0%.
    expect(byId('endgame-overall-no-endgame-score').textContent).toBe('60.0%');
    expect(byId('endgame-overall-endgame-score').textContent).toBe('50.0%');
    expect(byId('endgame-time-pressure-section').getAttribute('aria-label')).toBe(
      'Time Pressure, Blitz',
    );
    expect(byId('endgame-metrics-tc-section').getAttribute('aria-label')).toBe(
      'Endgame Metrics, Blitz',
    );
  });

  it('feeds the timelines from the selected TC', () => {
    renderTab();
    // Rapid is the default TC and has no score-gap series: the chart hides.
    expect(screen.queryByTestId('mock-score-chart')).toBeNull();
    expect(byId('mock-elo-timeline').getAttribute('data-window')).toBe('100');

    fireEvent.click(byId('tc-switch-endgame-stats-blitz'));

    expect(byId('mock-score-chart').getAttribute('data-points')).toBe('1');
    expect(byId('mock-score-chart').getAttribute('data-window')).toBe('100');
    expect(byId('mock-elo-timeline').getAttribute('data-window')).toBe('80');
  });
});

describe('EndgameStatsTab with bot games included', () => {
  it('names the bot games next to the numbers they are part of', () => {
    rankedState.data = buildRankedResponse([
      buildRankedTc('classical', { ranked_games: 1, bot_games: 176, anchor_games: 1 }),
    ]);
    renderTab();
    const line = 'Your classical games from the last 36 months vs. opponents within ±100 Elo, plus 176 bot games.';
    expect(byId('endgame-overall-score-card').textContent).toContain(line);
    expect(byId('endgame-overall-entry-card').textContent).toContain(line);
  });

  it('does not mention bot games without any', () => {
    rankedState.data = buildRankedResponse([buildRankedTc('rapid')]);
    renderTab();
    expect(byId('endgame-overall-score-card').textContent).not.toContain('bot game');
  });

  it('auto-generates insights for enough ranked games, never for bot games', async () => {
    insightsState.cacheIsEmpty = true;
    rankedState.data = buildRankedResponse([
      buildRankedTc('blitz', { ranked_games: 29, bot_games: 176 }),
    ]);
    const { unmount } = renderTab();
    expect(insightsState.generate).not.toHaveBeenCalled();
    unmount();

    rankedState.data = buildRankedResponse([
      buildRankedTc('blitz', { ranked_games: 30, bot_games: 5 }),
    ]);
    renderTab();
    await waitFor(() => expect(insightsState.generate).toHaveBeenCalledTimes(1));
  });
});

describe('EndgameStatsTab with too few ranked games for insights', () => {
  const REPORT = {
    report: { sections: [{ section_id: 'overall', headline: 'Too small to tell', bullets: [] }] },
    status: 'cache_hit',
  } as unknown as EndgameInsightsResponse;

  it('hides an old report and its section notes, and names the largest sample', () => {
    insightsState.report = REPORT;
    rankedState.data = buildRankedResponse([
      buildRankedTc('rapid', { ranked_games: 3 }),
      buildRankedTc('classical', { ranked_games: 1, bot_games: 176 }),
    ]);
    renderTab();
    const block = byId('mock-endgame-insights-block');
    expect(block.getAttribute('data-thin')).toBe('3 rapid');
    expect(block.getAttribute('data-has-report')).toBe('false');
    expect(screen.queryByTestId('insights-section-overall')).toBeNull();
  });

  it('keeps the report when one time control has enough', () => {
    insightsState.report = REPORT;
    rankedState.data = buildRankedResponse([
      buildRankedTc('rapid', { ranked_games: 3 }),
      buildRankedTc('blitz', { ranked_games: 30 }),
    ]);
    renderTab();
    const block = byId('mock-endgame-insights-block');
    expect(block.getAttribute('data-thin')).toBe('no');
    expect(block.getAttribute('data-has-report')).toBe('true');
    byId('insights-section-overall');
  });

  it('claims nothing about the sample before it has loaded', () => {
    insightsState.cacheIsEmpty = true;
    rankedState.data = null;
    renderTab();
    expect(byId('mock-endgame-insights-block').getAttribute('data-thin')).toBe('no');
    expect(insightsState.generate).not.toHaveBeenCalled();
  });
});
