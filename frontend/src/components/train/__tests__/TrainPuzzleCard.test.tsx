// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { cleanup, render as rtlRender, screen, fireEvent, type RenderOptions } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import type { TrainArchiveItem } from '@/types/train';

// Expose the props the card hands to the board, so the contract (the Flaw card's board,
// Phase 279) is asserted on the real call, not on pixels.
const boardProps = vi.fn();
vi.mock('@/components/board/LazyMiniBoard', () => ({
  LazyMiniBoard: (props: Record<string, unknown>) => {
    boardProps(props);
    return <div data-testid="mock-mini-board" />;
  },
}));

// The Library's severity filter, narrowed by one test to prove the card ignores it.
const flawFilter = vi.hoisted(() => ({ severity: [] as ('blunder' | 'mistake')[] }));
vi.mock('@/hooks/useFlawFilterStore', () => ({
  useFlawFilterStore: () => [flawFilter],
}));

const trackFeature = vi.fn();
vi.mock('@/lib/analytics', async () => {
  const actual = await vi.importActual<typeof import('@/lib/analytics')>('@/lib/analytics');
  return {
    ...actual,
    trackFeature: (...args: unknown[]) => trackFeature(...args),
  };
});

import {
  MOVE_HIGHLIGHT_BLUNDER,
  MOVE_HIGHLIGHT_MISTAKE,
  TAC_ALLOWED_ARROW,
  TAC_ALLOWED_LABEL,
  TAC_MISSED_ARROW,
  TAC_MISSED_LABEL,
} from '@/lib/theme';
import { FACEPALM_HIGH_CUTOFF, toFacepalmPct } from '@/lib/facepalm';
import { tacticMotifDefinition } from '@/lib/tacticComparisonMeta';
import { TrainPuzzleCard } from '../TrainPuzzleCard';
import type { ReactElement } from 'react';
import { TooltipProvider } from '@/components/ui/tooltip';

// Radix tooltips need the provider the app mounts once at its root.
const render = (ui: ReactElement, options?: RenderOptions) =>
  rtlRender(ui, { wrapper: TooltipProvider, ...options });

const FEN = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2';

function makeItem(overrides: Partial<TrainArchiveItem> = {}): TrainArchiveItem {
  return {
    game_id: 100,
    ply: 20,
    fen_after: FEN,
    played_move_uci: 'b8c6',
    played_move_san: 'Nc6',
    best_move: 'd7d5',
    reply_move: 'f3e5',
    allowed_tactic_motif: 'fork',
    allowed_tactic_depth: 0,
    missed_tactic_motif: 'pin',
    missed_tactic_depth: 2,
    severity: 'blunder',
    facepalm_score: null,
    facepalm_type: null,
    type_line: null,
    user_color: 'white',
    last_solved_at: '2026-10-03T12:00:00Z',
    fail_count: 4,
    white_username: 'alice',
    black_username: 'bob',
    white_rating: 1500,
    black_rating: 1620,
    played_at: '2026-09-20T12:00:00Z',
    time_control_bucket: 'blitz',
    time_control_str: '600',
    ...overrides,
  };
}

// Globals are off, so testing-library does not auto-clean between tests.
afterEach(cleanup);

function renderCard(item: TrainArchiveItem, list: 'mastered' | 'parked' = 'mastered') {
  return render(
    <MemoryRouter>
      <TrainPuzzleCard item={item} list={list} />
    </MemoryRouter>,
  );
}

describe('TrainPuzzleCard board', () => {
  beforeEach(() => {
    boardProps.mockClear();
    trackFeature.mockClear();
  });

  describe('board size', () => {
    const originalInnerWidth = window.innerWidth;
    afterEach(() => {
      window.innerWidth = originalInnerWidth;
    });

    // 639 is the regression: an uncapped 50vw gave 320px just below the sm breakpoint.
    it.each([
      [320, 160],
      [400, 200],
      [639, 200],
      [640, 200],
    ])('at a %ipx viewport the board is %ipx', (viewport, expected) => {
      window.innerWidth = viewport;
      renderCard(makeItem());
      const props = boardProps.mock.calls[0]![0] as Record<string, unknown>;
      expect(props.size).toBe(expected);
    });
  });

  // The blue reply arrow carries the allowed depth, the green best-move arrow the missed
  // one, both as stored depth + 1 (fork stored 0 reads "1", pin stored 2 reads "3").
  const REPLY_ARROW = {
    from: 'f3',
    to: 'e5',
    color: TAC_ALLOWED_ARROW,
    label: '1',
    labelColor: TAC_ALLOWED_LABEL,
  };
  const BEST_ARROW = {
    from: 'd7',
    to: 'd5',
    color: TAC_MISSED_ARROW,
    label: '3',
    labelColor: TAC_MISSED_LABEL,
  };

  it.each(['mastered', 'parked'] as const)(
    'draws the Flaw card board on the %s list: the position after the move, its tint and badge, two arrows',
    (list) => {
      renderCard(makeItem(), list);
      expect(boardProps).toHaveBeenCalled();
      const props = boardProps.mock.calls[0]![0] as Record<string, unknown>;
      expect(props.fen).toBe(FEN);
      expect(props.flipped).toBe(false);
      expect(props.lastMove).toEqual({ from: 'b8', to: 'c6' });
      expect(props.lastMoveColor).toBe(MOVE_HIGHLIGHT_BLUNDER);
      // "??" only: the Archive has no facepalm score (Phase 279 D-05).
      expect(props.squareMarkers).toEqual([{ square: 'c6', severity: 'blunder' }]);
      // No arrow on the played move: the tint marks it.
      expect(props.arrows).toEqual([REPLY_ARROW, BEST_ARROW]);
    },
  );

  it('tints a mistake in its own color and badges it', () => {
    renderCard(makeItem({ severity: 'mistake' }));
    const props = boardProps.mock.calls[0]![0] as Record<string, unknown>;
    expect(props.lastMoveColor).toBe(MOVE_HIGHLIGHT_MISTAKE);
    expect(props.squareMarkers).toEqual([{ square: 'c6', severity: 'mistake' }]);
  });

  it('draws both arrows without a depth number when no tactic passed the gate', () => {
    renderCard(
      makeItem({
        allowed_tactic_motif: null,
        allowed_tactic_depth: null,
        missed_tactic_motif: null,
        missed_tactic_depth: null,
      }),
    );
    const props = boardProps.mock.calls[0]![0] as Record<string, unknown>;
    expect(props.arrows).toEqual([
      { from: 'f3', to: 'e5', color: TAC_ALLOWED_ARROW, label: undefined, labelColor: TAC_ALLOWED_LABEL },
      { from: 'd7', to: 'd5', color: TAC_MISSED_ARROW, label: undefined, labelColor: TAC_MISSED_LABEL },
    ]);
  });

  it('leaves out the reply arrow without a reply and the green arrow without a best move', () => {
    renderCard(makeItem({ reply_move: null, best_move: null }));
    const props = boardProps.mock.calls[0]![0] as Record<string, unknown>;
    expect(props.arrows).toBeUndefined();
  });

  it('marks nothing as a flaw on an evicted puzzle: plain tint, no badge, no arrows', () => {
    renderCard(makeItem({ severity: null }));
    const props = boardProps.mock.calls[0]![0] as Record<string, unknown>;
    expect(props.fen).toBe(FEN);
    expect(props.lastMove).toEqual({ from: 'b8', to: 'c6' });
    expect(props.lastMoveColor).toBeUndefined();
    expect(props.squareMarkers).toBeUndefined();
    expect(props.arrows).toBeUndefined();
  });

  it('flips the board for a black user', () => {
    renderCard(makeItem({ user_color: 'black' }));
    const props = boardProps.mock.calls[0]![0] as Record<string, unknown>;
    expect(props.flipped).toBe(true);
  });

  it('renders the empty board slot for an unreplayable PGN and keeps Analyze working', () => {
    renderCard(makeItem({ fen_after: null, played_move_uci: null, played_move_san: null }));
    expect(screen.getByTestId('train-puzzle-board-unavailable')).toBeTruthy();
    expect(screen.queryByTestId('mock-mini-board')).toBeNull();
    expect(screen.getByTestId('btn-train-puzzle-analyze').getAttribute('href')).toBe(
      '/analysis?game_id=100&ply=20',
    );
  });
});

describe('TrainPuzzleCard played move', () => {
  it.each([
    [20, 'Nc6', '11. Nc6'],
    [21, 'Nc6', '11... Nc6'],
  ])('at ply %i shows %s as %s', (ply, san, expected) => {
    renderCard(makeItem({ ply, played_move_san: san }));
    expect(screen.getByTestId('train-puzzle-played-move').textContent).toBe(expected);
  });

  it.each(['mistake', 'blunder'] as const)('shows the %s badge on a parked card', (severity) => {
    renderCard(makeItem({ severity }), 'parked');
    expect(screen.getByTestId(`severity-${severity}-100`)).toBeTruthy();
    expect(screen.queryByTestId('train-puzzle-severity-icon')).toBeNull();
  });

  it.each([
    ['mistake', 'Mistake'],
    ['blunder', 'Blunder'],
  ] as const)('shows the %s quality icon instead of the tag on a mastered card', (severity, label) => {
    renderCard(makeItem({ severity }), 'mastered');
    const icon = screen.getByTestId('train-puzzle-severity-icon');
    expect(icon.getAttribute('aria-label')).toBe(label);
    expect(icon.querySelector('svg')).toBeTruthy();
    expect(screen.queryByTestId(`severity-${severity}-100`)).toBeNull();
  });

  it('puts the move first in the details beside the board on a mastered card', () => {
    renderCard(makeItem(), 'mastered');
    const move = screen.getByTestId('train-puzzle-played-move');
    const opponent = screen.getByTestId('train-puzzle-opponent');
    expect(move.compareDocumentPosition(opponent) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const board = screen.getByTestId('mock-mini-board');
    expect(board.compareDocumentPosition(move) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const heading = screen.getByTestId('train-puzzle-flaw-fixed');
    expect(heading.compareDocumentPosition(board) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('shows neither move nor badge for an evicted puzzle with no severity', () => {
    renderCard(makeItem({ severity: null }));
    expect(screen.queryByTestId('train-puzzle-played-move')).toBeNull();
    expect(screen.queryByTestId('severity-blunder-100')).toBeNull();
    expect(screen.queryByTestId('severity-mistake-100')).toBeNull();
  });

  it('omits the move and the badge when the PGN cannot be replayed', () => {
    renderCard(makeItem({ fen_after: null, played_move_uci: null, played_move_san: null }));
    expect(screen.queryByTestId('train-puzzle-played-move')).toBeNull();
    expect(screen.queryByTestId('severity-blunder-100')).toBeNull();
  });
});

describe('TrainPuzzleCard Analyze', () => {
  beforeEach(() => {
    trackFeature.mockClear();
  });

  it('links to the position after the mistake, the one the board shows', () => {
    renderCard(makeItem({ game_id: 100, ply: 20 }));
    expect(screen.getByTestId('btn-train-puzzle-analyze').getAttribute('href')).toBe(
      '/analysis?game_id=100&ply=20',
    );
  });

  it('tracks one analyze action per click', () => {
    renderCard(makeItem());
    fireEvent.click(screen.getByTestId('btn-train-puzzle-analyze'));
    expect(trackFeature).toHaveBeenCalledTimes(1);
    expect(trackFeature).toHaveBeenCalledWith('action', { target: 'analyze' });
  });
});

function text(testId: string): string {
  return screen.getByTestId(testId).textContent ?? '';
}

describe('TrainPuzzleCard game details', () => {
  it('shows the black player as opponent for a white user, with rating', () => {
    renderCard(makeItem({ user_color: 'white' }));
    expect(text('train-puzzle-opponent')).toBe('bob (1620)');
  });

  it('shows the white player as opponent for a black user, with rating', () => {
    renderCard(makeItem({ user_color: 'black' }));
    expect(text('train-puzzle-opponent')).toBe('alice (1500)');
  });

  it('renders ? for a null name and no parentheses for a null rating', () => {
    renderCard(makeItem({ black_username: null, black_rating: null }));
    expect(text('train-puzzle-opponent')).toBe('?');
  });

  it('formats the game date as MMM d, yyyy and omits it when null', () => {
    renderCard(makeItem({ played_at: '2026-10-03T12:00:00Z' }));
    expect(text('train-puzzle-date')).toBe('Oct 3, 2026');
    cleanup();
    renderCard(makeItem({ played_at: null }));
    expect(screen.queryByTestId('train-puzzle-date')).toBeNull();
  });

  it('formats the time control from bucket and string and omits it for a null bucket', () => {
    renderCard(makeItem({ time_control_bucket: 'blitz', time_control_str: '600' }));
    expect(text('train-puzzle-time-control')).toBe('Blitz 10');
    cleanup();
    renderCard(makeItem({ time_control_bucket: null, time_control_str: null }));
    expect(screen.queryByTestId('train-puzzle-time-control')).toBeNull();
  });
});

describe('TrainPuzzleCard status line', () => {
  const SOLVED_AT = '2026-10-03T12:00:00Z';

  it('shows the mastered date alone under the Flaw fixed heading, with no miss count', () => {
    renderCard(makeItem({ last_solved_at: SOLVED_AT, fail_count: 4 }), 'mastered');
    expect(text('train-puzzle-status')).toBe('Oct 3, 2026');
  });

  it('shows Parked with the date and no miss count', () => {
    renderCard(makeItem({ last_solved_at: SOLVED_AT, fail_count: 4 }), 'parked');
    expect(text('train-puzzle-status')).toBe('Parked Oct 3, 2026');
  });

  it('drops the date when last_solved_at is null', () => {
    renderCard(makeItem({ last_solved_at: null, fail_count: 4 }), 'mastered');
    expect(text('train-puzzle-flaw-fixed')).toBe('Flaw fixed');
    expect(screen.queryByTestId('train-puzzle-status')).toBeNull();
    cleanup();
    renderCard(makeItem({ last_solved_at: null, fail_count: 4 }), 'parked');
    expect(text('train-puzzle-status')).toBe('Parked');
  });
});

describe('TrainPuzzleCard mastered look', () => {
  const card = (): HTMLElement => screen.getByTestId('train-puzzle-card-100-20');

  it('gives a mastered card the Flaw fixed heading and glow, with no accent spine', () => {
    renderCard(makeItem(), 'mastered');
    expect(text('train-puzzle-flaw-fixed')).toBe('Flaw fixed');
    expect(card().className).toContain('shadow-');
    expect(card().className).not.toContain('border-l-4');
  });

  it('keeps the bronze look on an evicted mastered puzzle with no severity', () => {
    renderCard(makeItem({ severity: null }), 'mastered');
    expect(text('train-puzzle-flaw-fixed')).toBe('Flaw fixed');
    expect(card().className).toContain('shadow-');
  });

  it('keeps the played mistake and its severity color on a mastered card', () => {
    renderCard(makeItem(), 'mastered');
    expect(text('train-puzzle-played-move')).toBe('11. Nc6');
    expect(screen.getByTestId('train-puzzle-severity-icon')).toBeTruthy();
    const props = boardProps.mock.lastCall![0] as Record<string, unknown>;
    expect(props.lastMoveColor).toBe(MOVE_HIGHLIGHT_BLUNDER);
  });

  it('leaves a parked card with its severity spine and without the heading or glow', () => {
    renderCard(makeItem(), 'parked');
    expect(screen.queryByTestId('train-puzzle-flaw-fixed')).toBeNull();
    expect(card().className).not.toContain('shadow-');
    expect(card().className).toContain('border-l-4');
  });
});

describe('TrainPuzzleCard text column', () => {
  // The text names the played move and the Flaw card's tactic chips; no other move.
  it('names only the played move as a move', () => {
    renderCard(makeItem(), 'parked');
    const content = screen.getByTestId('train-puzzle-card-100-20').textContent ?? '';
    // SAN token: a piece move (Nf3, Qxd5), castling, or a pawn move (e4, exd5).
    const SAN_TOKEN = /\b([KQRBN][a-h]?[1-8]?x?[a-h][1-8]|O-O(-O)?|[a-h]x?[a-h]?[1-8])\b/;
    const playedMove = text('train-puzzle-played-move');
    expect(playedMove).toBe('11. Nc6');
    expect(content.replace(playedMove, '')).not.toMatch(SAN_TOKEN);
  });

  it.each(['mastered', 'parked'] as const)(
    'shows the missed and the allowed tactic chip on a %s card, missed first',
    (list) => {
      renderCard(makeItem(), list);
      const missed = screen.getByTestId('train-puzzle-tactic-missed-100-20');
      const allowed = screen.getByTestId('train-puzzle-tactic-allowed-100-20');
      expect(missed.textContent).toBe('missed: pin');
      expect(allowed.textContent).toBe('allowed: fork');
      expect(missed.compareDocumentPosition(allowed) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    },
  );

  it('explains a tactic chip on tap', () => {
    renderCard(makeItem(), 'parked');
    fireEvent.click(screen.getByTestId('train-puzzle-tactic-allowed-100-20'));
    expect(screen.getByTestId('train-puzzle-tactic-allowed-100-20-popover').textContent).toContain(
      tacticMotifDefinition('fork'),
    );
  });

  it('has no chip row when neither tactic passed the gate', () => {
    renderCard(makeItem({ allowed_tactic_motif: null, missed_tactic_motif: null }), 'parked');
    expect(screen.queryByTestId('train-puzzle-tactics')).toBeNull();
  });

  it('has no chip row when the only motif has no family (no chip, so no empty gap)', () => {
    renderCard(
      makeItem({ allowed_tactic_motif: null, missed_tactic_motif: 'self-interference' }),
      'parked',
    );
    expect(screen.queryByTestId('train-puzzle-tactics')).toBeNull();
  });

  describe('chip row placement', () => {
    const originalInnerWidth = window.innerWidth;
    afterEach(() => {
      window.innerWidth = originalInnerWidth;
    });

    // Below sm the column beside the board has no height to spare, so the chips get their own
    // full-width row after it and Analyze stays level with the board.
    it.each(['mastered', 'parked'] as const)(
      'puts the chips on their own row under the board below sm on a %s card',
      (list) => {
        window.innerWidth = 375;
        renderCard(makeItem(), list);
        const chips = screen.getByTestId('train-puzzle-tactics');
        const analyze = screen.getByTestId('btn-train-puzzle-analyze');
        expect(chips.className).toContain('col-span-2');
        expect(analyze.compareDocumentPosition(chips) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      },
    );

    it('puts the chips in the column above Analyze from sm', () => {
      window.innerWidth = 640;
      renderCard(makeItem(), 'parked');
      const chips = screen.getByTestId('train-puzzle-tactics');
      const analyze = screen.getByTestId('btn-train-puzzle-analyze');
      expect(chips.className).not.toContain('col-span-2');
      expect(chips.compareDocumentPosition(analyze) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });
  });

  it('ignores the Library severity filter, so the badge never rings', () => {
    flawFilter.severity = ['blunder'];
    renderCard(makeItem({ severity: 'blunder' }), 'parked');
    expect(screen.getByTestId('severity-blunder-100').className).not.toContain('ring');
    flawFilter.severity = [];
  });
});

describe('TrainPuzzleCard facepalm', () => {
  // Scores derived from the cut, never a literal (D-21).
  const PCT_SCALE = 100;
  const ABOVE_CUT_SCORE = (FACEPALM_HIGH_CUTOFF + 20) / PCT_SCALE;
  const BELOW_CUT_SCORE = (FACEPALM_HIGH_CUTOFF - 10) / PCT_SCALE;
  const TRIGGER_TESTID = 'train-puzzle-facepalm-badge-100-20';

  function scored(score: number, overrides: Partial<TrainArchiveItem> = {}): TrainArchiveItem {
    return makeItem({
      facepalm_score: score,
      facepalm_type: 'allowed_loss',
      type_line: 'allowed_material',
      ...overrides,
    });
  }

  beforeEach(() => boardProps.mockClear());

  it('badges a facepalm blunder "???" on the board', () => {
    renderCard(scored(ABOVE_CUT_SCORE));
    const props = boardProps.mock.lastCall![0] as Record<string, unknown>;
    expect(props.squareMarkers).toEqual([{ square: 'c6', severity: 'blunder', facepalm: true }]);
  });

  it.each([
    ['a blunder below the cut', scored(BELOW_CUT_SCORE)],
    ['a mistake', scored(ABOVE_CUT_SCORE, { severity: 'mistake' })],
  ])('keeps the plain badge on %s', (_label, item) => {
    renderCard(item);
    const props = boardProps.mock.lastCall![0] as Record<string, unknown>;
    expect(props.squareMarkers).toEqual([{ square: 'c6', severity: item.severity }]);
  });

  it('shows the Facepalm chip on a parked card and opens the facepalm popover', () => {
    renderCard(scored(ABOVE_CUT_SCORE), 'parked');
    const badge = screen.getByTestId('severity-blunder-100');
    expect(badge.textContent).toBe('???Facepalm');
    const trigger = screen.getByTestId(TRIGGER_TESTID);
    expect(trigger.contains(badge)).toBe(true);
    fireEvent.click(trigger);
    const popover = screen.getByTestId(`${TRIGGER_TESTID}-popover`);
    expect(popover.textContent).toContain(`Facepalm score ${toFacepalmPct(ABOVE_CUT_SCORE)}%`);
    expect(screen.getByTestId('facepalm-explanation-type').textContent).toBe('Loses material.');
  });

  it('shows "???" on a mastered card\'s quality icon, which opens the facepalm popover', () => {
    renderCard(scored(ABOVE_CUT_SCORE), 'mastered');
    const trigger = screen.getByTestId(TRIGGER_TESTID);
    const icon = screen.getByTestId('train-puzzle-severity-icon');
    expect(trigger.contains(icon)).toBe(true);
    expect(trigger.getAttribute('aria-label')).toBe(
      `Facepalm blunder, facepalm score ${toFacepalmPct(ABOVE_CUT_SCORE)}%, loses material`,
    );
    expect(icon.textContent).toBe('???');
  });

  it.each([
    ['an unscored blunder', makeItem()],
    ['a scored mistake', scored(ABOVE_CUT_SCORE, { severity: 'mistake' })],
  ])('has no facepalm popover on %s', (_label, item) => {
    renderCard(item, 'parked');
    expect(screen.queryByTestId(TRIGGER_TESTID)).toBeNull();
  });
});
