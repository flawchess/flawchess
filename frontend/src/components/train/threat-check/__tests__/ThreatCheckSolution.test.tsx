// @vitest-environment jsdom
/**
 * ThreatCheckSolution (Phase 273, D-10, D-40 to D-43, AC-12): the missed-threat and false-alarm
 * variants, the single threat line and arrow, the game link and the own / foreign copy. The board
 * is mocked.
 */
import { StrictMode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { TooltipProvider } from '@/components/ui/tooltip';
import type { TrainEngineLine } from '@/hooks/useTrainGradingEngine';
import type { DrillProgress } from '@/lib/blunderCheckDrill';
import {
  THREAT_CHECK_ARROW_DRAWN_WRONG,
  THREAT_CHECK_ARROW_KEY,
  TRAIN_FOCUS_ARROW_DIM_OPACITY,
  TRAIN_FOCUS_ARROW_LIT_OPACITY,
} from '@/lib/theme';
import type { ThreatSolutionView } from '@/lib/threatCheckSolutionMarker';
import { formatDateWithYear } from '@/lib/utils';
import type { GameInfo } from '@/types/blunderCheck';
import { pickPuzzleHost } from '@/lib/trainBotCopy';
import type {
  ThreatBetterMoveSolution,
  ThreatQuestionReport,
  ThreatSolutionQuestion,
  ThreatWindowSolution,
} from '@/types/threatCheck';

const viewport = vi.hoisted(() => ({ side: true, bandBar: false }));
vi.mock('@/hooks/useIsDesktop', () => ({
  useIsDesktop: () => false,
  useIsSmUp: () => true,
  useIsTrainSideLayout: () => viewport.side,
  useIsTrainSideBand: () => false,
  useIsPortraitSmBand: () => false,
  useIsTrainShortSide: () => false,
  useIsTrainBandBar: () => viewport.bandBar,
  useTrainBoardGutter: (defaultPx: number) => defaultPx,
}));

const libraryGame = vi.hoisted(() => ({
  useLibraryGame: vi.fn<(gameId: number | null) => { data: unknown; isError: boolean }>(() => ({
    data: undefined,
    isError: false,
  })),
}));
vi.mock('@/hooks/useLibrary', () => ({ useLibraryGame: libraryGame.useLibraryGame }));

// The mocked board hands its drop handler to the tests (a move played on the board).
const boardApi = vi.hoisted(() => ({ drop: (() => false) as (from: string, to: string) => boolean }));
vi.mock('@/components/board/ChessBoard', () => ({
  ChessBoard: ({
    position,
    arrows,
    squareMarkers,
    onPieceDrop,
  }: {
    position: string;
    arrows?: { startSquare: string; endSquare: string; color: string; opacity?: number; width?: number }[];
    squareMarkers?: { square: string }[];
    onPieceDrop: (from: string, to: string) => boolean;
  }) => {
    boardApi.drop = onPieceDrop;
    return (
      <div
        data-testid="board-mock"
        data-position={position}
        data-arrows={(arrows ?? []).map((a) => `${a.startSquare}${a.endSquare}`).join(',')}
        data-colors={(arrows ?? []).map((a) => a.color).join('|')}
        data-opacities={(arrows ?? []).map((a) => a.opacity).join('|')}
        data-widths={(arrows ?? []).map((a) => a.width).join('|')}
        data-lit={(arrows ?? [])
          .filter((a) => a.opacity === TRAIN_FOCUS_ARROW_LIT_OPACITY)
          .map((a) => `${a.startSquare}${a.endSquare}`)
          .join(',')}
        data-markers={(squareMarkers ?? []).map((m) => m.square).join(',')}
      />
    );
  },
}));

// The Stockfish row's engine: static and ready (jsdom has no Worker).
const enginePv = vi.hoisted(() => ({
  lines: [] as { multipv: number; depth: number; moves: string[]; evalCp: number; evalMate: null }[],
}));
/** The positions the board's engine was last asked for, one entry per tree that has it switched on. */
const liveEngine = vi.hoisted(() => ({ enabledFens: new Set<string>() }));
vi.mock('@/hooks/useStockfishEngine', () => ({
  useStockfishEngine: (options: { fen: string | null; enabled: boolean }) => {
    if (options.enabled && options.fen !== null) liveEngine.enabledFens.add(options.fen);
    return {
    evalCp: null,
    evalMate: null,
    pvLines: enginePv.lines,
    depth: 0,
    isAnalyzing: false,
    isReady: true,
    currentFen: options.enabled ? options.fen : null,
  };
  },
}));

const FORWARD = 'board-btn-forward';
const MOVE_TREE = 'train-move-tree';
const SF_ROW = 'train-sf-row';

/** Plays a move on the mocked board and reports whether it was accepted. */
function drop(from: string, to: string): boolean {
  let accepted = false;
  act(() => {
    accepted = boardApi.drop(from, to);
  });
  return accepted;
}

function boardSideToMove(): string | undefined {
  return screen.getByTestId('board-mock').getAttribute('data-position')?.split(' ')[1];
}
const BACK = 'board-btn-back';

/** 1. e4 e5 2. Bc4 Nc6 3. Qh5: black to move, white threatens Qxf7#. */
const FEN = 'r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3';
const PERSONA = pickPuzzleHost(true);
const PROGRESS: DrillProgress = { position: 0, windowCount: 6, total: 0, landing: null };
const MATE_LINE = {
  move: 'h5f7',
  pv: ['h5f7'],
  es_after: 0,
  gain: 0.5,
  material: null,
  mate_ply: 1,
  win_depth: null,
  kind: 'threat' as const,
  forced: true,
  parry: false,
  delay: false,
  pays: 0,
  smaller: false,
  refuted: false,
  close: false,
};

function question(over: Partial<ThreatSolutionQuestion> = {}): ThreatSolutionQuestion {
  return {
    question_idx: 1,
    ply: 24,
    fen: FEN,
    last_move_uci: 'd1h5',
    verdict: 'threat',
    key_ucis: ['h5f7'],
    lines: [MATE_LINE],
    answer: 'no_threat',
    arrow_uci: null,
    result: 'missed',
    points_awarded: 0,
    points_possible: 3,
    arrow_line: null,
    best_uci: null,
    report: null,
    ...over,
  };
}

function solution(over: Partial<ThreatWindowSolution> = {}): ThreatWindowSolution {
  return {
    is_own: false,
    game_id: null,
    kind: 'anchored',
    outcome: 'missed',
    orientation: 'black',
    window_points: 0,
    points_possible: 3,
    questions: [question()],
    played_uci: null,
    played_cost: null,
    refutation_uci: null,
    game_flaw: null,
    better_move: null,
    game_info: null,
    ...over,
  };
}

/** The session's engine: Reply's line searches end at once, each with its own eval. */
const engine = { startGameMoveSearch: vi.fn(async (_fen: string, uci: string) => lineOf(uci)) };
function lineOf(uci: string): TrainEngineLine {
  return { moves: [uci], evalCp: 30, evalMate: null };
}

type OnReport = (questionIdx: number, report: ThreatQuestionReport) => Promise<void>;

interface AnalyzeProps {
  onAnalyze?: (view: ThreatSolutionView) => void;
  restoredView?: ThreatSolutionView | null;
  strict?: boolean;
}

async function renderSolution(
  value: ThreatWindowSolution,
  onReport?: OnReport,
  { onAnalyze = vi.fn(), restoredView = null, strict = false }: AnalyzeProps = {},
) {
  const { ThreatCheckSolution } = await import('@/components/train/threat-check/ThreatCheckSolution');
  const client = new QueryClient();
  const tree = (shown: ThreatWindowSolution) => (
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <TooltipProvider>
          <ThreatCheckSolution
            solution={shown}
            persona={PERSONA}
            progress={PROGRESS}
            engine={engine}
            onNext={vi.fn()}
            onAnalyze={onAnalyze}
            restoredView={restoredView}
            onReport={onReport}
          />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
  const element = (shown: ThreatWindowSolution) => (strict ? <StrictMode>{tree(shown)}</StrictMode> : tree(shown));
  const { rerender } = render(element(value));
  return { show: (next: ThreatWindowSolution) => rerender(element(next)) };
}

// jsdom has no scrollIntoView; the move list scrolls its current move into view.
Element.prototype.scrollIntoView = vi.fn();
vi.mock('@/lib/sounds', () => ({ playSound: vi.fn(), unlockAudio: vi.fn() }));

afterEach(cleanup);

describe('ThreatCheckSolution', () => {
  it('shows a missed threat on the question position with one threat arrow', async () => {
    await renderSolution(solution());
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'The opponent threatened Qxf7#.',
    );
    const board = screen.getByTestId('board-mock');
    // Step 0 is the question as it was asked: the player (black) to move.
    expect(board.getAttribute('data-position')).toBe(FEN);
    expect(board.getAttribute('data-arrows')).toBe('h5f7');
    // The threat is a chip of the shared chips row, its line in the move list.
    expect(screen.getByTestId('train-chip-threat-label').textContent).toBe('Threat');
    expect(screen.getByTestId('train-chip-threat-san').textContent).toBe('Qxf7#');
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('Qxf7#');
    // Stepping through the line plays the threat.
    fireEvent.click(screen.getByTestId(FORWARD));
    expect(screen.getByTestId('board-mock').getAttribute('data-arrows')).toBe('');
    expect(screen.getByTestId('board-mock').getAttribute('data-position')).not.toBe(FEN);
    fireEvent.click(screen.getByTestId(BACK));
    expect(screen.getByTestId('board-mock').getAttribute('data-position')).toBe(FEN);
  });

  it('follows the live engine below the question position and plays a clicked line (D-59)', async () => {
    enginePv.lines = [{ multipv: 1, depth: 12, moves: ['e8e7', 'f7g8'], evalCp: 150, evalMate: null }];
    const check = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7'], mate_ply: null, material: 1 };
    await renderSolution(solution({ questions: [question({ key_ucis: ['c4f7'], lines: [check] })] }));
    // The question position shows the server's key only: no live ranking beside it.
    expect(screen.queryByTestId(SF_ROW)).toBeNull();
    expect(screen.getByTestId(MOVE_TREE).textContent).not.toContain('Ke7');
    fireEvent.click(screen.getByTestId(FORWARD));
    // The engine's line for the position on screen: the Stockfish row, and the dimmed preview
    // that continues the move list.
    const row = screen.getByTestId(SF_ROW);
    expect(row.textContent).toContain('Ke7');
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('Ke7');
    // A clicked engine move is played into the tree.
    fireEvent.click(within(row).getByText('Bxg8'));
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('Bxg8');
    // The moves stay in the tree: back at the question, forward walks them again.
    fireEvent.click(screen.getByTestId('board-btn-reset'));
    expect(screen.getByTestId('board-mock').getAttribute('data-position')).toBe(FEN);
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('Bxg8');
    enginePv.lines = [];
  });

  it('seeds the move list with the server line until the engine reaches the position (D-59)', async () => {
    const line = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7', 'e8e7', 'f7g8'], mate_ply: null, material: 3 };
    await renderSolution(solution({ questions: [question({ key_ucis: ['c4f7'], lines: [line] })] }));
    const list = screen.getByTestId(MOVE_TREE).textContent ?? '';
    expect(list).toContain('Bxf7+');
    expect(list).toContain('Ke7');
    expect(list).toContain('Bxg8');
    // Forward commits the previewed moves one by one.
    fireEvent.click(screen.getByTestId(FORWARD));
    fireEvent.click(screen.getByTestId(FORWARD));
    expect(boardSideToMove()).toBe('w');
  });

  it('has no Stockfish row on a finished game', async () => {
    await renderSolution(solution());
    fireEvent.click(screen.getByTestId(FORWARD));
    expect(screen.queryByTestId(SF_ROW)).toBeNull();
    // The eval bar reads the mate from the rules, without the engine.
    expect(screen.getByTestId('threat-check-eval-bar').getAttribute('aria-label')).toMatch(/M\d/);
  });

  it('plays an opponent move on the board as a sideline after the pass (D-59)', async () => {
    await renderSolution(solution());
    expect(drop('c4', 'd5')).toBe(true);
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('Bd5');
    // The opponent moved twice in a row (the pass), so the player is to move.
    expect(boardSideToMove()).toBe('b');
    // The player answers, and the sideline goes on.
    expect(drop('g8', 'f6')).toBe(true);
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('Nf6');
    // An illegal move is refused.
    expect(drop('a8', 'a1')).toBe(false);
  });

  it("plays the player's own move from the question itself (D-59)", async () => {
    await renderSolution(solution());
    // The Threat chip is lit (the tree after the pass), yet the player's piece moves.
    expect(drop('g8', 'h6')).toBe(true);
    expect(boardSideToMove()).toBe('w');
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('Nh6');
    // No chip owns that move.
    expect(screen.getByTestId('train-chip-threat').getAttribute('data-active')).toBe('false');
    // The Threat chip brings back the question with its line.
    fireEvent.click(screen.getByTestId('train-chip-threat'));
    expect(screen.getByTestId('board-mock').getAttribute('data-position')).toBe(FEN);
    expect(screen.getByTestId('train-chip-threat').getAttribute('data-active')).toBe('true');
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('Qxf7#');
    expect(screen.getByTestId(MOVE_TREE).textContent).not.toContain('Nh6');
  });

  it('shows a false alarm on the drawn move and its own line (D-35)', async () => {
    await renderSolution(
      solution({
        outcome: 'false_alarm',
        questions: [
          question({
            verdict: 'none',
            key_ucis: [],
            lines: [],
            answer: 'arrow',
            arrow_uci: 'c4d5',
            result: 'false_alarm',
            points_possible: 1,
            arrow_line: { ...MATE_LINE, move: 'c4d5', pv: ['c4d5'], gain: 0, mate_ply: null, kind: 'quiet' },
          }),
        ],
      }),
    );
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toContain('Bd5 wins nothing');
    expect(screen.getByTestId('train-chip-your-label').textContent).toBe('Arrow');
    expect(screen.getByTestId('train-chip-your-san').textContent).toBe('Bd5');
    expect(screen.getByTestId('board-mock').getAttribute('data-arrows')).toBe('c4d5');
  });

  it('never says "wins nothing" for a false alarm whose line wins material (D-45)', async () => {
    const pawn = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7'], gain: -0.02, mate_ply: null, material: 1, kind: 'quiet' as const };
    await renderSolution(
      solution({
        outcome: 'false_alarm',
        questions: [
          question({
            verdict: 'none',
            key_ucis: [],
            lines: [pawn],
            answer: 'arrow',
            arrow_uci: 'c4f7',
            result: 'false_alarm',
            points_possible: 1,
          }),
        ],
      }),
    );
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'Bxf7+ wins material, but the engine does not rate it a threat.',
    );
  });

  it('calls a false alarm on a parry a parry (D-65)', async () => {
    // The drawn move only takes an attacked piece out of danger: costly for the player, no threat.
    const parry = { ...MATE_LINE, move: 'c4d5', pv: ['c4d5'], gain: 0.4, mate_ply: null, kind: 'quiet' as const, forced: false, parry: true };
    await renderSolution(
      solution({
        outcome: 'false_alarm',
        questions: [
          question({
            verdict: 'none',
            key_ucis: [],
            lines: [parry],
            answer: 'arrow',
            arrow_uci: 'c4d5',
            result: 'false_alarm',
            points_possible: 1,
          }),
        ],
      }),
    );
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'Bd5 only saves a piece you could have taken. That is no threat.',
    );
  });

  it('calls a false alarm on a borderline position borderline (D-45)', async () => {
    const near = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7'], gain: 0.05, mate_ply: null, material: 1, kind: 'near' as const };
    await renderSolution(
      solution({
        outcome: 'false_alarm',
        questions: [
          question({
            verdict: 'unclear',
            key_ucis: ['c4f7'],
            lines: [near],
            answer: 'arrow',
            arrow_uci: 'c4d5',
            result: 'false_alarm',
            points_possible: 1,
            arrow_line: { ...MATE_LINE, move: 'c4d5', pv: ['c4d5'], gain: 0, mate_ply: null, kind: 'quiet' },
          }),
        ],
      }),
    );
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'Bd5 wins nothing. The position was borderline, without a clear threat.',
    );
  });

  it('shows the heaviest threat and counts the accepted moves past three (D-55)', async () => {
    // The key is stored alphabetically and can hold a dozen forced wins: the mate is shown, the
    // others follow by material, and only three are named.
    const pawn = (move: string) => ({ ...MATE_LINE, move, pv: [move], mate_ply: null, material: 1, gain: null, es_after: null });
    const piece = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7'], mate_ply: null, material: 3 };
    const lines = [pawn('a2a3'), pawn('a2a4'), pawn('b2b3'), pawn('g2g3'), piece, MATE_LINE];
    await renderSolution(
      solution({ questions: [question({ key_ucis: lines.map((line) => line.move).sort(), lines })], refutation_uci: null }),
    );
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'The opponent threatened Qxf7#. Also a threat: Bxf7+, a3, a4 and 2 more.',
    );
    // D-66: the three named moves get an arrow beneath the threat's, the counted two get none.
    expect(screen.getByTestId('board-mock').getAttribute('data-arrows')).toBe('c4f7,a2a3,a2a4,h5f7');
  });

  it('draws the other accepted moves as translucent red arrows without a chip (D-66)', async () => {
    const other = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7'], mate_ply: null, material: 1 };
    await renderSolution(
      solution({
        outcome: 'wrong_arrow',
        questions: [
          question({
            key_ucis: ['c4f7', 'h5f7'],
            lines: [other, MATE_LINE],
            answer: 'arrow',
            arrow_uci: 'c4d5',
            result: 'wrong_arrow',
          }),
        ],
      }),
    );
    const arrowsOnBoard = (): { colors: string[]; opacities: number[] } => {
      const board = screen.getByTestId('board-mock');
      return {
        colors: (board.getAttribute('data-colors') ?? '').split('|'),
        opacities: (board.getAttribute('data-opacities') ?? '').split('|').map(Number),
      };
    };
    expect(screen.getByTestId('board-mock').getAttribute('data-arrows')).toBe('c4f7,c4d5,h5f7');
    const { colors, opacities } = arrowsOnBoard();
    // The threat's red, at the opacity of an unlit arrow: below the lit threat.
    expect(colors[0]).toBe(THREAT_CHECK_ARROW_KEY);
    expect(colors[2]).toBe(THREAT_CHECK_ARROW_KEY);
    expect(opacities).toEqual([
      TRAIN_FOCUS_ARROW_DIM_OPACITY,
      TRAIN_FOCUS_ARROW_DIM_OPACITY,
      TRAIN_FOCUS_ARROW_LIT_OPACITY,
    ]);
    // It is no chip, so no chip tap lights it.
    expect(screen.getByTestId('train-line-chips').children).toHaveLength(2);
    fireEvent.click(screen.getByTestId('train-chip-your'));
    expect(arrowsOnBoard().opacities).toEqual([
      TRAIN_FOCUS_ARROW_DIM_OPACITY,
      TRAIN_FOCUS_ARROW_LIT_OPACITY,
      TRAIN_FOCUS_ARROW_DIM_OPACITY,
    ]);
    // Below the question position the arrows are the engine's.
    fireEvent.click(screen.getByTestId(FORWARD));
    expect(screen.getByTestId('board-mock').getAttribute('data-arrows')).not.toContain('c4f7');
  });

  it('draws no other-threat arrow where there is no threat', async () => {
    const near = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7'], mate_ply: null, material: 1, kind: 'near' as const };
    await renderSolution(
      solution({
        outcome: 'false_alarm',
        questions: [
          question({
            verdict: 'unclear',
            key_ucis: [],
            lines: [near],
            answer: 'arrow',
            arrow_uci: 'c4d5',
            result: 'false_alarm',
          }),
        ],
      }),
    );
    expect(screen.getByTestId('board-mock').getAttribute('data-arrows')).toBe('c4d5');
  });

  it('grants a wrong arrow its material when a bigger threat is in the key (D-62)', async () => {
    // Bxf7+ forces a pawn, far below the mate: outside the key, but it does win material.
    const rider = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7'], mate_ply: null, material: 1, kind: 'near' as const };
    await renderSolution(
      solution({
        outcome: 'wrong_arrow',
        questions: [question({ lines: [MATE_LINE, rider], answer: 'arrow', arrow_uci: 'c4f7', result: 'wrong_arrow' })],
      }),
    );
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'Bxf7+ wins material, but there was a bigger threat: Qxf7#.',
    );
  });

  it('calls an arrow on a smaller threat a threat, and names the bigger one (D-70)', async () => {
    // Bxf7+ takes a pawn that pays on its own square, next to the mate: real, not the answer.
    const smaller = {
      ...MATE_LINE,
      move: 'c4f7',
      pv: ['c4f7'],
      mate_ply: null,
      material: 0,
      forced: false,
      kind: 'quiet' as const,
      pays: 1,
      smaller: true,
    };
    // One point, and the window went on to its end: cleared, but not a clean clear.
    await renderSolution(
      solution({
        outcome: 'cleared',
        questions: [
          question({
            lines: [MATE_LINE, smaller],
            answer: 'arrow',
            arrow_uci: 'c4f7',
            result: 'smaller_threat',
            points_awarded: 1,
          }),
        ],
      }),
    );
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'Bxf7+ is a threat, but there was a bigger one: Qxf7#.',
    );
    expect(screen.getByTestId('threat-check-solution-headline').textContent).toBe(
      'Every move answered, but a bigger threat was missed',
    );
  });

  it('says a capture without a forced win takes material, not that it wins it (D-70)', async () => {
    // In the key by what it takes on its own square; the search forces nothing behind it.
    const capture = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7'], mate_ply: null, material: 0, forced: false, gain: null, es_after: null, pays: 1 };
    await renderSolution(solution({ questions: [question({ key_ucis: ['c4f7'], lines: [capture] })] }));
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'The opponent threatened Bxf7+, taking material.',
    );
  });

  it('tells a wrong arrow on a delay that the win comes later (D-67)', async () => {
    // Bb3 wins what Bxf7+ wins, a move later: outside the key, and not a smaller win.
    const capture = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7'], mate_ply: null, material: 1 };
    const waiting = { ...capture, move: 'c4b3', pv: ['c4b3', 'a7a6', 'b3f7'], kind: 'quiet' as const, delay: true };
    await renderSolution(
      solution({
        outcome: 'wrong_arrow',
        questions: [
          question({ key_ucis: ['c4f7'], lines: [capture, waiting], answer: 'arrow', arrow_uci: 'c4b3', result: 'wrong_arrow' }),
        ],
      }),
    );
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'Bb3 wins material, but later. The direct threat was Bxf7+, winning material.',
    );
  });

  it('shows one threat line only: other accepted moves get no chip, quiet lines are hidden (D-41)', async () => {
    const other = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7'], mate_ply: null, material: 1 };
    const quiet = { ...MATE_LINE, move: 'c4d5', pv: ['c4d5'], mate_ply: null, gain: 0.2, kind: 'near' as const };
    await renderSolution(
      solution({ questions: [question({ key_ucis: ['c4f7', 'h5f7'], lines: [other, quiet, MATE_LINE] })], refutation_uci: 'h5f7' }),
    );
    // The move the game punished with is the shown threat (D-33), not the first key move.
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'The opponent threatened Qxf7#. Also a threat: Bxf7+.',
    );
    // The other accepted move is a translucent arrow (D-66); the quiet line draws nothing.
    expect(screen.getByTestId('board-mock').getAttribute('data-arrows')).toBe('c4f7,h5f7');
    expect(screen.getByTestId('train-line-chips').children).toHaveLength(1);
    expect(document.body.textContent).not.toContain('%');
  });

  it('draws a wrong arrow in a colour of its own beside the red threat (D-43)', async () => {
    await renderSolution(
      solution({
        outcome: 'wrong_arrow',
        questions: [question({ answer: 'arrow', arrow_uci: 'c4d5', result: 'wrong_arrow' })],
      }),
    );
    const board = screen.getByTestId('board-mock');
    expect(board.getAttribute('data-arrows')).toBe('c4d5,h5f7');
    const [drawnColor, threatColor] = (board.getAttribute('data-colors') ?? '').split('|');
    expect(threatColor).not.toBe(drawnColor);
    // D-46: the lit chip's arrow is opaque, the other translucent; a chip tap moves the light.
    const [drawnOpacity, threatOpacity] = (board.getAttribute('data-opacities') ?? '').split('|').map(Number);
    expect(threatOpacity).toBeGreaterThan(drawnOpacity ?? 1);
    fireEvent.click(screen.getByTestId('train-chip-your'));
    const [litDrawn, dimThreat] = (screen.getByTestId('board-mock').getAttribute('data-opacities') ?? '')
      .split('|')
      .map(Number);
    expect(litDrawn).toBeGreaterThan(dimThreat ?? 1);
  });

  it('shows a catch as a red arrow, also when it is not the first key move (D-29)', async () => {
    // The arrow says what the move is, not its grade: a caught threat is red like any threat,
    // and the other accepted move is drawn too, red and translucent (D-66).
    const other = { ...MATE_LINE, move: 'c4f7', pv: ['c4f7'], mate_ply: null, material: 1 };
    await renderSolution(
      solution({
        outcome: 'cleared',
        window_points: 3,
        questions: [
          question({
            key_ucis: ['c4f7', 'h5f7'],
            lines: [other, MATE_LINE],
            answer: 'arrow',
            arrow_uci: 'h5f7',
            result: 'caught',
            points_awarded: 3,
          }),
        ],
      }),
    );
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'Threat spotted: Qxf7#. Also a threat: Bxf7+.',
    );
    const board = screen.getByTestId('board-mock');
    expect(board.getAttribute('data-arrows')).toBe('c4f7,h5f7');
    expect(board.getAttribute('data-colors')).toBe(`${THREAT_CHECK_ARROW_KEY}|${THREAT_CHECK_ARROW_KEY}`);
    // A catch is one chip for the arrow and the threat, as the reveal merges roles.
    expect(screen.getByTestId('train-chip-your-label').textContent).toBe('Arrow = Threat');
    expect(screen.queryByTestId('train-chip-threat')).toBeNull();
  });

  it('draws the smaller threats thin and red, lit with the threat, and names them (D-29)', async () => {
    const smaller = { ...MATE_LINE, move: 'h5e5', pv: ['h5e5'], mate_ply: null, pays: 1, forced: false, smaller: true };
    await renderSolution(
      solution({
        outcome: 'wrong_arrow',
        questions: [
          question({ lines: [MATE_LINE, smaller], answer: 'arrow', arrow_uci: 'c4d5', result: 'wrong_arrow' }),
        ],
      }),
    );
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'Bd5 is not the threat. The threat was Qxf7#. Smaller threat: Qxe5+.',
    );
    const board = (): { arrows: string; colors: string[]; widths: number[]; opacities: number[] } => {
      const el = screen.getByTestId('board-mock');
      return {
        arrows: el.getAttribute('data-arrows') ?? '',
        colors: (el.getAttribute('data-colors') ?? '').split('|'),
        widths: (el.getAttribute('data-widths') ?? '').split('|').map(Number),
        opacities: (el.getAttribute('data-opacities') ?? '').split('|').map(Number),
      };
    };
    // The smaller threat first (beneath the chips' arrows), then the drawn arrow and the threat.
    const opened = board();
    expect(opened.arrows).toBe('h5e5,c4d5,h5f7');
    expect(opened.colors).toEqual([THREAT_CHECK_ARROW_KEY, THREAT_CHECK_ARROW_DRAWN_WRONG, THREAT_CHECK_ARROW_KEY]);
    expect(opened.widths[0]).toBeLessThan(opened.widths[2] ?? 0);
    // As opaque as the threat while the threat chip is lit, and dimmed with it otherwise.
    expect(opened.opacities[0]).toBe(TRAIN_FOCUS_ARROW_LIT_OPACITY);
    expect(opened.opacities[2]).toBe(TRAIN_FOCUS_ARROW_LIT_OPACITY);
    fireEvent.click(screen.getByTestId('train-chip-your'));
    const yours = board();
    expect(yours.opacities[0]).toBe(TRAIN_FOCUS_ARROW_DIM_OPACITY);
    expect(yours.opacities[2]).toBe(TRAIN_FOCUS_ARROW_DIM_OPACITY);
  });

  it('draws an arrow on a smaller threat thin and red, its +1 partial (D-29)', async () => {
    const smaller = { ...MATE_LINE, move: 'h5e5', pv: ['h5e5'], mate_ply: null, pays: 1, forced: false, smaller: true };
    await renderSolution(
      solution({
        outcome: 'cleared',
        window_points: 1,
        questions: [
          question({
            lines: [MATE_LINE, smaller],
            answer: 'arrow',
            arrow_uci: 'h5e5',
            result: 'smaller_threat',
            points_awarded: 1,
          }),
        ],
      }),
    );
    // The drawn smaller threat has its own sentence, so it is not named again.
    expect(screen.getByTestId('threat-check-solution-explanation').textContent).toBe(
      'Qxe5+ is a threat, but there was a bigger one: Qxf7#.',
    );
    const el = screen.getByTestId('board-mock');
    expect(el.getAttribute('data-arrows')).toBe('h5e5,h5f7');
    expect(el.getAttribute('data-colors')).toBe(`${THREAT_CHECK_ARROW_KEY}|${THREAT_CHECK_ARROW_KEY}`);
    const [drawnWidth, threatWidth] = (el.getAttribute('data-widths') ?? '').split('|').map(Number);
    expect(drawnWidth).toBeLessThan(threatWidth ?? 0);
    expect(screen.getByTestId('threat-check-solution-move-points').getAttribute('data-score-tone')).toBe('partial');
  });

  it('opens the game at the question on screen (D-40), for a foreign game too', async () => {
    await renderSolution(
      solution({
        game_id: 7,
        questions: [
          question({ question_idx: 1, ply: 20, result: 'correct_none', verdict: 'none', key_ucis: [], lines: [] }),
          question({ question_idx: 2, ply: 24 }),
        ],
      }),
    );
    // Opens on the last reached question: the position before the blunder.
    const analyze = screen.getByTestId('btn-train-analyze');
    const href = analyze.getAttribute('href') ?? '';
    // The same tab, as in the other Train modes (Phase 282 D-31).
    expect(analyze.getAttribute('target')).toBeNull();
    expect(href).toContain('game_id=7');
    expect(href).toContain('ply=23');
    expect(href).not.toContain('fen=');
    // UAT round 2: another question selected, Analyze follows it.
    fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-1'));
    expect(screen.getByTestId('btn-train-analyze').getAttribute('href')).toContain('ply=19');
  });

  it.each([false, true])(
    'opens again on the question, line and position Analyze was clicked on (282 D-31), StrictMode %s',
    async (strict) => {
      const twoQuestions = solution({
        game_id: 7,
        // Two positions, as in a game: the same one twice would keep its tree across questions.
        questions: [
          question({ question_idx: 1, ply: 20 }),
          question({ question_idx: 2, ply: 24, fen: FEN.replace('3 3', '5 4') }),
        ],
      });
      const onAnalyze = vi.fn<(view: ThreatSolutionView) => void>();
      await renderSolution(twoQuestions, undefined, { onAnalyze });
      // The first question, a sideline of the player's own (the question's tree), one move deep.
      fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-1'));
      expect(drop('g7', 'g6')).toBe(true);
      const left = screen.getByTestId('board-mock').getAttribute('data-position');
      expect(left).not.toBe(FEN);
      fireEvent.click(screen.getByTestId('btn-train-analyze'));
      expect(onAnalyze).toHaveBeenCalledTimes(1);
      const view = onAnalyze.mock.calls[0]?.[0];
      expect(view).toMatchObject({ step: 'question', questionIdx: 1, side: 'game' });
      cleanup();

      // The view went through sessionStorage, so it is replayed from its JSON.
      const restoredView = JSON.parse(JSON.stringify(view)) as ThreatSolutionView;
      await renderSolution(twoQuestions, undefined, { restoredView, strict });
      expect(screen.getByTestId('btn-train-analyze').getAttribute('href')).toContain('ply=19');
      expect(screen.getByTestId('board-mock').getAttribute('data-position')).toBe(left);
      expect(screen.getByTestId(MOVE_TREE).textContent).toContain('g6');
      // Another question drops it: coming back starts afresh, as without a restore.
      fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-2'));
      expect(screen.getByTestId(MOVE_TREE).textContent).not.toContain('g6');
      fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-1'));
      expect(screen.getByTestId('board-mock').getAttribute('data-position')).toBe(FEN);
      expect(screen.getByTestId(MOVE_TREE).textContent).not.toContain('g6');
    },
  );

  it('opens on the last question when the restored one is not in the solution (282 D-31)', async () => {
    const tree = { rootFocus: null, currentPath: [], sidelinePaths: [] };
    await renderSolution(
      solution({
        game_id: 7,
        questions: [
          question({ question_idx: 1, ply: 20, result: 'caught', answer: 'arrow', arrow_uci: 'h5f7' }),
          question({ question_idx: 2, ply: 24 }),
        ],
      }),
      undefined,
      { restoredView: { step: 'question', questionIdx: 9, side: 'game', trees: { pass: tree, game: tree } } },
    );
    expect(screen.getByTestId('btn-train-analyze').getAttribute('href')).toContain('ply=23');
    expect(screen.getByTestId('train-chip-threat-label').textContent).toBe('Threat');
  });

  it('opens on the last question also when an earlier one was answered wrong (Phase 283 D-18)', async () => {
    // A sequence is played through, so a mistake no longer is its last question. The solution
    // still opens on the last position; the chips mark the mistakes to step back to.
    await renderSolution(
      solution({
        game_id: 7,
        questions: [
          question({ question_idx: 1, ply: 16, result: 'caught', answer: 'arrow', arrow_uci: 'h5f7' }),
          question({ question_idx: 2, ply: 20 }),
          question({ question_idx: 3, ply: 24 }),
        ],
      }),
    );
    expect(screen.getByTestId('threat-check-solution-move-chip-3').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('btn-train-analyze').getAttribute('href')).toContain('ply=23');
    expect(screen.getByTestId('threat-check-solution-move-chip-2').textContent).toBe('✗ M2');
  });

  it('has no Analyze without a game (deleted since)', async () => {
    await renderSolution(solution());
    expect(screen.queryByTestId('btn-train-analyze')).toBeNull();
  });

  it('never says "your game" for another user\'s game (AC-12) and names the side instead (D-42)', async () => {
    await renderSolution(solution({ is_own: false, played_uci: 'g8f6', refutation_uci: 'h5f7', played_cost: 0.5 }));
    expect(document.body.textContent?.toLowerCase()).not.toContain('your game');
    expect(document.body.textContent).not.toContain('You played');
    expect(screen.getByTestId('train-chip-game-san').textContent).toBe('Nf6');
    // Nothing is known about the blunder (no flaw block): who played what, and the reply.
    expect(screen.getByTestId('threat-check-solution-game-move').textContent).toBe(
      'Black played Nf6 in the game, punished by Qxf7#.',
    );
  });

  it('says what the game blunder allowed, as Blunder Check does (D-46), and draws it thin and white', async () => {
    await renderSolution(
      solution({
        is_own: true,
        game_id: 7,
        played_uci: 'g8f6',
        refutation_uci: 'h5f7',
        game_flaw: {
          facepalm_score: 0.8,
          facepalm_type: 'allowed_loss',
          type_line: 'allowed_mate',
          allowed_tactic: { motif: 'fork', depth: 0 },
          missed_tactic: null,
        },
      }),
    );
    const line = screen.getByTestId('game-move-line').textContent ?? '';
    expect(line).toContain('Nf6');
    expect(line.toLowerCase()).toContain('fork');
    expect(screen.queryByTestId('threat-check-solution-game-move')).toBeNull();
    // The game move is the last arrow, with the blunder badge on its target square.
    const board = screen.getByTestId('board-mock');
    expect(board.getAttribute('data-arrows')).toBe('h5f7,g8f6');
    expect(board.getAttribute('data-markers')).toBe('f6');
    // The game line plays from the question position itself, not from the null-move board.
    fireEvent.click(screen.getByTestId('train-chip-game'));
    fireEvent.click(screen.getByTestId(FORWARD));
    expect(boardSideToMove()).toBe('w');
  });

  it('shows the game line on the anchor question only', async () => {
    await renderSolution(
      solution({
        questions: [question({ question_idx: 1, result: 'caught', answer: 'arrow', arrow_uci: 'h5f7' }), question({ question_idx: 2 })],
        played_uci: 'g8f6',
        refutation_uci: 'h5f7',
      }),
    );
    expect(screen.getByTestId('train-chip-game')).toBeTruthy();
    fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-1'));
    expect(screen.queryByTestId('train-chip-game')).toBeNull();
    expect(screen.queryByTestId('threat-check-solution-extras')).toBeNull();
  });
});

// Phase 282 D-34, AC-20: the better move as a step of its own.
describe('the Reply step', () => {
  const REPLY_CHIP = 'threat-check-solution-move-chip-reply';
  const CHIP_KEYS = ['your', 'threat', 'best', 'game'];
  const chipKeys = (): string[] => CHIP_KEYS.filter((key) => screen.queryByTestId(`train-chip-${key}`) !== null);

  /**
   * Two questions and the move played after them. The first answer scored a smaller threat with an
   * arrow of its own, the last one missed: no wrong answer before the last question, so the solution
   * opens on Reply.
   */
  function withReply(
    better: Partial<ThreatBetterMoveSolution> = {},
    over: Partial<ThreatWindowSolution> = {},
  ): ThreatWindowSolution {
    return solution({
      game_id: 7,
      played_uci: 'g8f6',
      refutation_uci: 'h5f7',
      questions: [
        question({ question_idx: 1, ply: 20, best_uci: 'g7g6', answer: 'arrow', arrow_uci: 'c4d5', result: 'smaller_threat' }),
        question({ question_idx: 2, ply: 24 }),
      ],
      better_move: {
        best_uci: 'g7g6',
        played_uci: 'd8e7',
        tier: 'inaccuracy',
        points_awarded: 1,
        points_possible: 1,
        ...better,
      },
      ...over,
    });
  }

  /** Renders and lets Reply's line searches land. */
  async function renderReply(...args: Parameters<typeof renderSolution>): Promise<void> {
    await renderSolution(...args);
    await act(async () => {});
  }

  it('shares its line with the report button, and keeps the room for it while it is selected', async () => {
    await renderReply(withReply(), vi.fn());
    const line = screen.getByTestId(REPLY_CHIP).parentElement;
    expect(screen.queryByTestId('btn-disagree')).toBeNull();
    expect(line?.children).toHaveLength(2);
    fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-1'));
    expect(screen.getByTestId(REPLY_CHIP).parentElement).toBe(line);
    expect(line?.contains(screen.getByTestId('btn-disagree'))).toBe(true);
    expect(line?.children).toHaveLength(2);
  });

  it('opens the solution, with the move, the best one and the game blunder, and no threats', async () => {
    await renderReply(withReply(), vi.fn());
    const reply = screen.getByTestId(REPLY_CHIP);
    expect(reply.getAttribute('aria-pressed')).toBe('true');
    expect(reply.textContent).toBe('~ Reply');
    expect(chipKeys()).toEqual(['your', 'best', 'game']);
    expect(screen.getByTestId('train-chip-your-label').textContent).toBe('Move');
    expect(screen.getByTestId('train-chip-your-san').textContent).toBe('Qe7');
    expect(screen.getByTestId('train-chip-best-san').textContent).toBe('g6');
    expect(screen.getByTestId('train-chip-game-san').textContent).toBe('Nf6');
    // Browser-engine lines, as on Blunder Check's solution.
    expect(screen.getByTestId('train-chip-best-eval')).toBeTruthy();
    // The trainer's own move is lit, and no threat is drawn.
    const board = screen.getByTestId('board-mock');
    expect(board.getAttribute('data-position')).toBe(FEN);
    expect(board.getAttribute('data-lit')).toBe('d8e7');
    expect(board.getAttribute('data-arrows')?.split(',').sort()).toEqual(['d8e7', 'g7g6', 'g8f6']);
    expect(screen.getByTestId('threat-check-solution-better-move').textContent).toBe(
      'You played an inaccuracy, Qe7 +1. Best was g6.',
    );
    expect(screen.getByTestId('threat-check-solution-game-move').textContent).toContain('Nf6');
    // A report is about a question's threat, so Reply has none, and neither has it the question's grade.
    expect(screen.queryByTestId('btn-disagree')).toBeNull();
    expect(screen.queryByTestId('threat-check-solution-explanation')).toBeNull();
  });

  it('merges the chips of one move', async () => {
    await renderReply(withReply({ played_uci: 'g7g6', tier: 'good' }));
    expect(screen.getByTestId(REPLY_CHIP).textContent).toBe('✓ Reply');
    expect(chipKeys()).toEqual(['your', 'game']);
    expect(screen.getByTestId('train-chip-your-label').textContent).toBe('Move = Best');
    cleanup();
    await renderReply(withReply({ played_uci: 'g8f6', tier: 'wrong', points_awarded: 0 }));
    expect(screen.getByTestId(REPLY_CHIP).textContent).toBe('✗ Reply');
    expect(screen.getByTestId('train-chip-your-label').textContent).toBe('Move = Game');
  });

  it('has no mark and opens on the game move when no move was played', async () => {
    await renderReply(withReply({ played_uci: null, tier: null, points_awarded: 0 }));
    expect(screen.getByTestId(REPLY_CHIP).textContent).toBe('Reply');
    expect(chipKeys()).toEqual(['best', 'game']);
    expect(screen.getByTestId('train-chip-game').getAttribute('data-active')).toBe('true');
  });

  it('leaves the last question its threat only, and gives an earlier one the best move', async () => {
    await renderReply(withReply(), vi.fn());
    fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-2'));
    expect(chipKeys()).toEqual(['threat']);
    expect(screen.queryByTestId('threat-check-solution-extras')).toBeNull();
    expect(screen.queryByTestId('threat-check-solution-better-move')).toBeNull();
    expect(screen.getByTestId('btn-disagree')).toBeTruthy();

    fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-1'));
    expect(chipKeys()).toEqual(['your', 'threat', 'best']);
    expect(screen.getByTestId('train-chip-threat').getAttribute('data-active')).toBe('true');
    // Best is the player's own move: it plays from the question, not after the pass.
    fireEvent.click(screen.getByTestId('train-chip-best'));
    expect(screen.getByTestId('board-mock').getAttribute('data-lit')).toBe('g7g6');
    fireEvent.click(screen.getByTestId(FORWARD));
    expect(boardSideToMove()).toBe('w');
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('g6');
  });

  it('opens the solution also after a wrong answer before the last question (Phase 283 D-18)', async () => {
    const questions = [
      question({ question_idx: 1, ply: 20, best_uci: 'g7g6', answer: 'arrow', arrow_uci: 'c4d5', result: 'wrong_arrow' }),
      question({ question_idx: 2, ply: 24, result: 'caught', answer: 'arrow', arrow_uci: 'h5f7' }),
    ];
    await renderReply(withReply({}, { questions }));
    expect(screen.getByTestId(REPLY_CHIP).getAttribute('aria-pressed')).toBe('true');
    // The mistake is marked on its chip, one tap away.
    const mistake = screen.getByTestId('threat-check-solution-move-chip-1');
    expect(mistake.textContent).toBe('✗ M1');
    fireEvent.click(mistake);
    expect(chipKeys()).toEqual(['your', 'threat', 'best']);
  });

  it('is absent from a sequence that ended early, which opens on its last reached question', async () => {
    const early = solution({ questions: [question({ question_idx: 1, best_uci: 'g7g6' })] });
    await renderReply(early);
    expect(screen.queryByTestId(REPLY_CHIP)).toBeNull();
    expect(screen.getByTestId('threat-check-solution-move-chip-1').getAttribute('aria-pressed')).toBe('true');
    expect(chipKeys()).toEqual(['threat', 'best']);
  });

  it('plays only the player side, and starts afresh after another step', async () => {
    await renderReply(withReply());
    expect(drop('h5', 'f7')).toBe(false);
    expect(drop('g8', 'h6')).toBe(true);
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('Nh6');
    // The last question has the same position, with a tree of its own.
    fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-2'));
    expect(screen.getByTestId('board-mock').getAttribute('data-position')).toBe(FEN);
    expect(screen.getByTestId(MOVE_TREE).textContent).not.toContain('Nh6');
    fireEvent.click(screen.getByTestId(REPLY_CHIP));
    expect(screen.getByTestId('board-mock').getAttribute('data-position')).toBe(FEN);
    expect(screen.getByTestId(MOVE_TREE).textContent).not.toContain('Nh6');
    expect(screen.getByTestId('train-chip-your').getAttribute('data-active')).toBe('true');
  });

  it('opens on the own move again after another chip was lit there', async () => {
    await renderReply(withReply());
    fireEvent.click(screen.getByTestId('train-chip-game'));
    fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-2'));
    fireEvent.click(screen.getByTestId(REPLY_CHIP));
    expect(screen.getByTestId('train-chip-your').getAttribute('data-active')).toBe('true');
    expect(screen.getByTestId('board-mock').getAttribute('data-lit')).toBe('d8e7');
  });

  it('lights the threat again when an own move on the last question is taken back', async () => {
    await renderReply(withReply());
    fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-2'));
    expect(screen.getByTestId('board-mock').getAttribute('data-lit')).toBe('h5f7');
    expect(drop('g8', 'h6')).toBe(true);
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('Nh6');
    fireEvent.click(screen.getByTestId(BACK));
    expect(screen.getByTestId('train-chip-threat').getAttribute('data-active')).toBe('true');
    expect(screen.getByTestId('board-mock').getAttribute('data-lit')).toBe('h5f7');
  });

  it('keeps the board engine off until its line searches ended, also on another step', async () => {
    const finish: ((line: TrainEngineLine) => void)[] = [];
    engine.startGameMoveSearch.mockImplementation(() => new Promise((resolve) => finish.push(resolve)));
    liveEngine.enabledFens.clear();
    await renderReply(withReply());
    fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-2'));
    expect(liveEngine.enabledFens.size).toBe(0);
    for (const uci of ['d8e7', 'g7g6', 'g8f6']) {
      await act(async () => finish.shift()?.(lineOf(uci)));
    }
    expect(liveEngine.enabledFens.size).toBeGreaterThan(0);
    engine.startGameMoveSearch.mockImplementation(async (_fen: string, uci: string) => lineOf(uci));
  });

  it('searches its lines once: a report sent from a question does not repeat them', async () => {
    engine.startGameMoveSearch.mockClear();
    const { show } = await renderSolution(withReply());
    await act(async () => {});
    expect(engine.startGameMoveSearch).toHaveBeenCalledTimes(3);
    const reported = withReply();
    show({ ...reported, questions: reported.questions.map((q) => ({ ...q })) });
    await act(async () => {});
    expect(engine.startGameMoveSearch).toHaveBeenCalledTimes(3);
  });

  it.each([false, true])('comes back from Analyze with its moves, StrictMode %s', async (strict) => {
    const onAnalyze = vi.fn<(view: ThreatSolutionView) => void>();
    await renderReply(withReply(), undefined, { onAnalyze });
    expect(drop('g8', 'h6')).toBe(true);
    const left = screen.getByTestId('board-mock').getAttribute('data-position');
    expect(screen.getByTestId('btn-train-analyze').getAttribute('href')).toContain('ply=23');
    fireEvent.click(screen.getByTestId('btn-train-analyze'));
    const view = onAnalyze.mock.calls[0]?.[0];
    expect(view).toMatchObject({ step: 'reply' });
    cleanup();

    const restoredView = JSON.parse(JSON.stringify(view)) as ThreatSolutionView;
    await renderReply(withReply(), undefined, { restoredView, strict });
    expect(screen.getByTestId(REPLY_CHIP).getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('board-mock').getAttribute('data-position')).toBe(left);
    expect(screen.getByTestId(MOVE_TREE).textContent).toContain('Nh6');
  });

  it('a restored Reply of a solution without one falls back to the last question', async () => {
    const tree = { rootFocus: null, currentPath: [], sidelinePaths: [] };
    await renderReply(solution(), undefined, { restoredView: { step: 'reply', tree } });
    expect(screen.getByTestId('train-chip-threat')).toBeTruthy();
  });
});

// Phase 282 D-37, AC-21: the game line, Blunder Check's footer.
describe('ThreatCheckSolution game line', () => {
  const FOOTER = 'threat-check-game-footer';
  const SLOT = 'blunder-check-game-info-slot';
  const PANEL = 'threat-check-solution-panel';
  const FOREIGN_INFO: GameInfo = {
    time_control_str: '600+0',
    time_control_bucket: 'rapid',
    played_at: '2026-02-10T00:00:00Z',
    mover_rating: 1650,
  };
  const foreign = () => solution({ game_id: 55, game_info: FOREIGN_INFO });

  afterEach(() => {
    viewport.side = true;
    viewport.bandBar = false;
    libraryGame.useLibraryGame.mockReset();
    libraryGame.useLibraryGame.mockReturnValue({ data: undefined, isError: false });
  });

  it('names the opponent, their rating and the date of an own game', async () => {
    libraryGame.useLibraryGame.mockReturnValue({
      data: {
        user_color: 'white',
        white_username: 'me',
        black_username: 'rival',
        white_rating: 1500,
        black_rating: 1620,
        time_control_bucket: 'blitz',
        time_control_str: '180+2',
        played_at: '2026-03-04T12:00:00Z',
      },
      isError: false,
    });
    await renderSolution(solution({ is_own: true, game_id: 55 }));
    expect(libraryGame.useLibraryGame).toHaveBeenCalledWith(55);
    expect(screen.getByTestId(FOOTER).textContent).toBe(
      `Game: Blitz 3+2 · vs rival (1620) · ${formatDateWithYear('2026-03-04T12:00:00Z')}`,
    );
  });

  it("shows a stranger's game in neutral facts and never loads its library card", async () => {
    libraryGame.useLibraryGame.mockClear();
    await renderSolution(foreign());
    expect(screen.getByTestId(FOOTER).textContent).toBe(
      `Game: Rapid 10+0 · player rated 1650 · ${formatDateWithYear('2026-02-10T00:00:00Z')}`,
    );
    expect(libraryGame.useLibraryGame).not.toHaveBeenCalled();
  });

  it('has no line for a deleted game and the load error for a failed card', async () => {
    await renderSolution(solution({ is_own: true, game_id: null }));
    expect(screen.queryByTestId(FOOTER)).toBeNull();
    cleanup();
    libraryGame.useLibraryGame.mockReturnValue({ data: undefined, isError: true });
    await renderSolution(solution({ is_own: true, game_id: 55 }));
    expect(screen.getByTestId('threat-check-game-error')).toBeTruthy();
  });

  // Once per layout: under the board, or in the panel where the stage has no slot for it.
  it.each([
    { name: 'side layout', side: true, bandBar: false, inSlot: true },
    { name: 'landscape band', side: true, bandBar: true, inSlot: false },
    { name: 'stacked layout', side: false, bandBar: false, inSlot: false },
  ])('shows the line once in the $name', async ({ side, bandBar, inSlot }) => {
    viewport.side = side;
    viewport.bandBar = bandBar;
    await renderSolution(foreign());
    const line = screen.getByTestId(FOOTER); // throws on two
    expect(screen.queryByTestId(SLOT)?.contains(line) ?? false).toBe(inSlot);
    expect(screen.getByTestId(PANEL).contains(line)).toBe(!inSlot);
  });
});

// Phase 282 D-08, AC-2: the report button on the solution.
describe('ThreatCheckSolution report', () => {
  const REPORT_BTN = 'btn-disagree';
  const SEND = 'disagree-btn-send';

  it('shows no report button without a report handler', async () => {
    await renderSolution(solution());
    expect(screen.queryByTestId(REPORT_BTN)).toBeNull();
  });

  it('sends the selected question with a one-tap reason and a trimmed comment', async () => {
    const onReport = vi.fn<OnReport>().mockResolvedValue(undefined);
    const two = solution({
      questions: [
        question({ question_idx: 1, verdict: 'none', key_ucis: [], lines: [], result: 'correct_none' }),
        question({ question_idx: 2 }),
      ],
    });
    await renderSolution(two, onReport);
    // Opens on the question that ended the window: move 2.
    fireEvent.click(screen.getByTestId(REPORT_BTN));
    const dialog = screen.getByTestId('disagree-dialog');
    expect(within(dialog).getByText('Disagree with move 2?')).toBeTruthy();
    // No reason picked yet: nothing can be sent.
    expect((screen.getByTestId(SEND) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByTestId('disagree-reason-not-a-threat'));
    fireEvent.change(screen.getByTestId('disagree-comment'), {
      target: { value: '  The queen is pinned.  ' },
    });
    await act(async () => {
      fireEvent.click(screen.getByTestId(SEND));
    });
    expect(onReport).toHaveBeenCalledTimes(1);
    expect(onReport).toHaveBeenCalledWith(2, { reason: 'not_a_threat', comment: 'The queen is pinned.' });
    expect(screen.queryByTestId('disagree-dialog')).toBeNull();
  });

  it('reports the question whose chip is selected', async () => {
    const onReport = vi.fn<OnReport>().mockResolvedValue(undefined);
    const two = solution({
      questions: [
        question({ question_idx: 1, verdict: 'none', key_ucis: [], lines: [], result: 'correct_none' }),
        question({ question_idx: 2 }),
      ],
    });
    await renderSolution(two, onReport);
    fireEvent.click(screen.getByTestId('threat-check-solution-move-chip-1'));
    fireEvent.click(screen.getByTestId(REPORT_BTN));
    fireEvent.click(screen.getByTestId('disagree-reason-threat-missed'));
    await act(async () => {
      fireEvent.click(screen.getByTestId(SEND));
    });
    expect(onReport).toHaveBeenCalledWith(1, { reason: 'threat_missed', comment: null });
  });

  it('offers the reasons about a threat and "Other"', async () => {
    await renderSolution(solution(), vi.fn<OnReport>());
    fireEvent.click(screen.getByTestId(REPORT_BTN));
    const group = screen.getByRole('group', { name: 'Reason' });
    expect([...group.querySelectorAll('button')].map((button) => button.textContent)).toEqual([
      'Not a real threat',
      'The solution missed a threat',
      'My answer should count',
      'Other',
    ]);
  });

  it('opens a stored report for editing and marks the button as reported', async () => {
    const onReport = vi.fn<OnReport>().mockResolvedValue(undefined);
    const reported = solution({
      questions: [question({ report: { reason: 'answer_should_count', comment: 'I drew Qxf7.' } })],
    });
    await renderSolution(reported, onReport);
    expect(screen.getByTestId(REPORT_BTN).textContent).toBe('🤔Reported');
    fireEvent.click(screen.getByTestId(REPORT_BTN));
    expect(
      screen.getByTestId('disagree-reason-answer-should-count').getAttribute('aria-pressed'),
    ).toBe('true');
    expect((screen.getByTestId('disagree-comment') as HTMLTextAreaElement).value).toBe('I drew Qxf7.');
    expect(screen.getByTestId(SEND).textContent).toBe('Update');
  });

  it('stays open while the report is on its way, so a failure is seen (review finding)', async () => {
    let fail: (reason: Error) => void = () => undefined;
    const onReport = vi.fn<OnReport>().mockReturnValue(
      new Promise<void>((_resolve, reject) => {
        fail = reject;
      }),
    );
    await renderSolution(solution(), onReport);
    fireEvent.click(screen.getByTestId(REPORT_BTN));
    fireEvent.click(screen.getByTestId('disagree-reason-not-a-threat'));
    fireEvent.click(screen.getByTestId(SEND));

    // Escape used to close the dialog here, and the error line with it.
    fireEvent.keyDown(screen.getByTestId('disagree-dialog'), { key: 'Escape' });
    expect(screen.getByTestId('disagree-dialog')).toBeTruthy();
    await act(async () => {
      fail(new Error('network'));
    });
    expect(screen.getByTestId('disagree-error')).toBeTruthy();
    // Once it has answered, Escape closes the dialog again.
    fireEvent.keyDown(screen.getByTestId('disagree-dialog'), { key: 'Escape' });
    expect(screen.queryByTestId('disagree-dialog')).toBeNull();
  });

  it('keeps the dialog open with an error line when sending fails', async () => {
    const onReport = vi.fn<OnReport>().mockRejectedValue(new Error('network'));
    await renderSolution(solution(), onReport);
    fireEvent.click(screen.getByTestId(REPORT_BTN));
    fireEvent.click(screen.getByTestId('disagree-reason-not-a-threat'));
    await act(async () => {
      fireEvent.click(screen.getByTestId(SEND));
    });
    expect(screen.getByTestId('disagree-error')).toBeTruthy();
    expect(screen.getByTestId('disagree-dialog')).toBeTruthy();
  });
});
