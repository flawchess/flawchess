// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import { parseAnalysisFenParam } from '@/lib/analysisUrl';
import type { ThreatCheckReportRow } from '@/types/activity';
import { ThreatCheckReportList } from '../ThreatCheckReportList';

const FEN = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2';
const PASS_FEN = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 1 2';

function report(overrides: Partial<ThreatCheckReportRow> = {}): ThreatCheckReportRow {
  return {
    id: 1,
    day: '2026-12-17',
    user_id: 77,
    username: 'solver_li',
    reason: 'not_a_threat',
    comment: null,
    rules_version: 5,
    rules_current: true,
    game_id: 42,
    ply: 26,
    player: 'white',
    fen: FEN,
    pass_fen: PASS_FEN,
    verdict: 'threat',
    key: ['Bb7'],
    arrow: null,
    result: 'missed',
    ...overrides,
  };
}

function show(reports: ThreatCheckReportRow[]): void {
  render(
    <MemoryRouter>
      <ThreatCheckReportList reports={reports} />
    </MemoryRouter>
  );
}

function link(testId: string): URL {
  return new URL(screen.getByTestId(testId).getAttribute('href') ?? '', 'https://flawchess.com');
}

describe('ThreatCheckReportList', () => {
  afterEach(cleanup);

  it('links the game one ply before the solver moves, and the board after a pass', () => {
    show([report()]);
    const position = link('activity-tc-report-1-position');
    expect(position.pathname + position.search).toBe('/analysis?game_id=42&ply=25');
    const pass = link('activity-tc-report-1-pass');
    expect(parseAnalysisFenParam(pass.searchParams.get('fen'))).toBe(PASS_FEN);
    expect(pass.searchParams.get('orientation')).toBe('white');
  });

  it('links the bare position once the game is deleted', () => {
    show([report({ game_id: null, player: 'black' })]);
    const position = link('activity-tc-report-1-position');
    expect(parseAnalysisFenParam(position.searchParams.get('fen'))).toBe(FEN);
    expect(position.searchParams.get('orientation')).toBe('black');
  });

  it('shows markup in a comment as text', () => {
    const comment = '<img src=x onerror="alert(1)">';
    show([report({ comment })]);
    expect(screen.getByText(comment)).toBeTruthy();
    expect(document.querySelector('img')).toBeNull();
  });

  it('names the key and the answer', () => {
    show([report({ verdict: 'none', key: [], arrow: 'exf3', result: 'false_alarm', rules_version: 2, rules_current: false })]);
    const text = screen.getByTestId('activity-tc-report-1').textContent;
    expect(text).toContain('Key: No threat');
    expect(text).toContain('Answer: exf3 (false alarm)');
    expect(text).toContain('Rules v2 (older)');
  });

  it('shows the report number', () => {
    show([report({ id: 22 })]);
    expect(screen.getByTestId('activity-tc-report-22').textContent).toContain('#22 · Not a real threat');
  });

  it('names who made the report', () => {
    show([report()]);
    const text = screen.getByTestId('activity-tc-report-1').textContent;
    expect(text).toContain('By solver_li · User ID 77');
  });

  it('says so when there are none', () => {
    show([]);
    expect(screen.getByText('No reports in the selected range.')).toBeTruthy();
  });
});
