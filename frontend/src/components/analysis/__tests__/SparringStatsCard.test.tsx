// @vitest-environment jsdom
/** The Sparring statistics on the analysis board (Phase 288 D-78, AC-30). */
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { AnalysisTabs, StatsTab } from '@/components/analysis/AnalysisTabs';
import type { StatsTabProps } from '@/components/analysis/AnalysisTabs';
import { SparringStatsCard } from '@/components/analysis/SparringStatsCard';
import type { SparringScoreSheet } from '@/types/sparring';

const SCORE: SparringScoreSheet = {
  points: { scored: 41, possible: 60 },
  threat: { right: 9, count: 12, points: { scored: 25, possible: 36 } },
  critical_guess: { right: 0, count: 0, points: { scored: 0, possible: 0 } },
  critical_move: null,
  safe_move: { right: 14, count: 15, points: { scored: -3, possible: 0 } },
};

afterEach(cleanup);

describe('SparringStatsCard', () => {
  it('shows the statistics of the result dialog', () => {
    render(<SparringStatsCard score={SCORE} isPending={false} />);
    expect(screen.getByTestId('sparring-result-points').textContent).toBe('41/60 pts');
    // At once, without the count-up of the dialog. Floored, as in the other modes.
    expect(screen.getByTestId('train-score-percentage').textContent).toBe('68%');
    expect(screen.getByTestId('sparring-result-threat').textContent).toBe('Threat check25/3669%');
    expect(screen.getByTestId('sparring-result-safe_move').textContent).toBe('Blunders1−3');
    // A check that asked nothing, and one that was off.
    expect(screen.queryByTestId('sparring-result-critical_guess')).toBeNull();
    expect(screen.queryByTestId('sparring-result-critical_move')).toBeNull();
    expect(screen.queryByText(/still being graded/)).toBeNull();
  });

  it('counts the blunders, which only take points', () => {
    const row = (safe_move: SparringScoreSheet['safe_move'], patch: Partial<SparringScoreSheet> = {}): string | null => {
      cleanup();
      render(<SparringStatsCard score={{ ...SCORE, ...patch, safe_move }} isPending={false} />);
      return screen.getByTestId('sparring-result-safe_move').textContent;
    };
    expect(row({ right: 15, count: 15, points: { scored: 0, possible: 0 } })).toBe('Blunders0');
    // After missed threats there was nothing to take.
    expect(row({ right: 13, count: 15, points: { scored: 0, possible: 0 } })).toBe('Blunders2');
    // Without the threat check safe moves earn points.
    expect(row({ right: 14, count: 15, points: { scored: 14, possible: 17 } }, { threat: null })).toBe('Blunder check14/1782%');
  });

  it('has no ring when nothing was scored', () => {
    render(<SparringStatsCard score={{ ...SCORE, points: { scored: 0, possible: 0 } }} isPending={false} />);
    expect(screen.queryByTestId('train-score-badge')).toBeNull();
    expect(screen.getByTestId('sparring-result-points').textContent).toBe('0/0 pts');
  });

  it('says so while answers are being graded', () => {
    render(<SparringStatsCard score={SCORE} isPending />);
    expect(screen.getByText(/still being graded/)).toBeTruthy();
  });
});

describe('the Stats tab of a Sparring game', () => {
  function openStats(patch: Partial<StatsTabProps>, hasGameStats: boolean) {
    const props: StatsTabProps = {
      evalChartReady: false,
      evalPending: false,
      gameId: 5,
      leased: false,
      tagsPanel: <div data-testid="tags" />,
      sparringCard: <div data-testid="card" />,
      ...patch,
    };
    render(
      <AnalysisTabs
        evalChartReady={props.evalChartReady}
        evalPending={props.evalPending}
        hasGameStats={hasGameStats}
        movesTab={null}
        evalTab={null}
        humanTab={null}
        flawChessTab={null}
        statsTab={<StatsTab {...props} />}
      />,
    );
    const trigger = screen.queryByTestId('analysis-tab-stats');
    if (trigger) fireEvent.mouseDown(trigger, { button: 0, ctrlKey: false });
    return trigger;
  }

  it('has the card on top of the accuracy table', () => {
    openStats({ evalChartReady: true }, true);
    const card = screen.getByTestId('card');
    expect(card.compareDocumentPosition(screen.getByTestId('tags')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('is there without an analysis of the game', () => {
    openStats({}, true);
    expect(screen.getByTestId('card')).toBeTruthy();
    cleanup();
    expect(openStats({ sparringCard: null }, false)).toBeNull();
  });
});
