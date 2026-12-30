// @vitest-environment jsdom
/**
 * SparringGame: one turn from the bot's move to the player's, on the real routine and preview
 * logic, with the bot game and the server scripted (AC-12, AC-14, AC-15).
 */
import { useEffect, useState } from 'react';
import type { ReactElement } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AxiosError, AxiosHeaders } from 'axios';
import { Chess } from 'chess.js';
import { MemoryRouter, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { botsApi, sparringApi, trainApi } from '@/api/client';
import type { ChessBoardProps } from '@/components/board/ChessBoard';
import { PHASE_251_PROGRESS_FIELDS } from '@/components/train/__tests__/trainProgressFixtures';
import { BELT_WAIT_MS } from '@/hooks/useResultStage';
import { SparringGame } from '@/components/train/sparring/SparringGame';
import type { SparringGameProps } from '@/components/train/sparring/SparringGame';
import { TooltipProvider } from '@/components/ui/tooltip';
import type { BotGameSettings, UseBotGameState } from '@/hooks/useBotGame';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';
import { REVIEW_WAIT_MS } from '@/hooks/useFinishedSparringGame';
import type { BotGameOutcome } from '@/lib/botGameEnd';
import { enqueuePendingStore, listPendingStore } from '@/lib/botPendingStore';
import { resolveAvatarSrc } from '@/lib/personas/personaAvatars';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import { hasOpenSparringGame } from '@/lib/sparringSnapshot';
import { INITIAL_ROUTINE } from '@/lib/sparringRoutine';
import type { SparringConfig } from '@/lib/sparringRoutine';
import type { ResumableSparringGame } from '@/lib/sparringSnapshot';
import type { SparringSummaryResponse, SparringTurnResponse } from '@/types/sparring';

vi.mock('@sentry/react', () => ({ captureException: vi.fn() }));
const trackFeature = vi.hoisted(() => vi.fn());
vi.mock('@/lib/analytics', async (original) => ({
  ...(await original<typeof import('@/lib/analytics')>()),
  trackFeature,
}));
vi.mock('@/lib/sounds', () => ({ playSound: vi.fn(), unlockAudio: vi.fn(), useSoundSettings: vi.fn(), useMuted: () => true }));
vi.mock('@/api/client', () => ({
  sparringApi: { openTurn: vi.fn(), answer: vi.fn(), move: vi.fn(), getSummary: vi.fn(), celebrateBelts: vi.fn() },
  trainApi: { getProgress: vi.fn() },
  botsApi: { storeGame: vi.fn() },
  apiClient: { post: vi.fn() },
}));
const boardProps = vi.hoisted(() => ({ current: null as unknown }));
vi.mock('@/components/board/ChessBoard', () => ({
  ChessBoard: (props: ChessBoardProps): ReactElement => {
    boardProps.current = props;
    return <div data-testid="board-stub">{props.position}</div>;
  },
}));

// 8 moves each, White to move: 1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.c3 Nf6 5.d3 d6 6.O-O O-O 7.Re1 a6 8.Bb3 Ba7.
const OPENING = 'e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6 O-O O-O Re1 a6 Bb3 Ba7'.split(' ');
const PLY = OPENING.length;

interface FakeGame {
  end: (outcome: BotGameOutcome) => void;
  offerDraw: () => void;
  calls: Record<'resign' | 'holdClock' | 'releaseClock' | 'declineBotDraw', ReturnType<typeof vi.fn>>;
}
const fake: { current: FakeGame } = { current: null as unknown as FakeGame };

/** The bot game: the player's moves are played, the bot never answers. */
function useFakeBotGame(settings: BotGameSettings): Partial<UseBotGameState> {
  const [moves, setMoves] = useState<string[]>(OPENING);
  const [viewedPly, setViewedPly] = useState(PLY);
  const [outcome, setOutcome] = useState<BotGameOutcome | null>(null);
  const [drawOffer, setDrawOffer] = useState(false);
  const [calls] = useState(() => ({
    resign: vi.fn(),
    holdClock: vi.fn(),
    releaseClock: vi.fn(),
    declineBotDraw: vi.fn(),
  }));
  useEffect(() => {
    fake.current = { end: setOutcome, offerDraw: () => setDrawOffer(true), calls };
  }, [calls]);
  const live = new Chess();
  for (const san of moves) live.move(san);
  const viewed = new Chess();
  for (const san of moves.slice(0, viewedPly)) viewed.move(san);
  return {
    ...calls,
    settings,
    position: viewed.fen(),
    moveHistory: moves,
    liveGamePly: moves.length,
    viewedPly,
    viewPly: setViewedPly,
    returnToLive: () => setViewedPly(moves.length),
    lastMove: null,
    activeColor: live.turn() === 'w' ? 'white' : 'black',
    whiteClockMs: 600_000,
    blackClockMs: 600_000,
    live: true,
    outcome,
    pgn: outcome === null ? null : live.pgn(),
    gameUuid: 'uuid-1',
    botLine: null,
    botDrawOfferPending: drawOffer,
    acceptBotDraw: vi.fn(),
    attemptMove: (from: string, to: string) => {
      const move = live.move({ from, to, promotion: 'q' });
      setMoves([...moves, move.san]);
      setViewedPly(moves.length + 1);
      return true;
    },
  } as Partial<UseBotGameState>;
}
vi.mock('@/hooks/useBotGame', () => ({
  useBotGame: (settings: BotGameSettings) => useFakeBotGame(settings),
}));

const OWNER = 'trainer@example.com';
const ALL: SparringConfig = { threat: true, critical: true, blunder: true, liveFeedback: true };
const SETTINGS = {
  botElo: 1200,
  blend: 0,
  baseSeconds: 600,
  incrementSeconds: 0,
  userColor: 'white',
  personaId: 'wall-1200',
} as BotGameSettings;

function turn(patch: Partial<SparringTurnResponse> = {}): SparringTurnResponse {
  return {
    ply: PLY,
    routine: true,
    asks_threat: true,
    graded: true,
    ask_critical: false,
    banked: null,
    answered: false,
    late: false,
    moved: false,
    threat: null,
    critical: null,
    move: null,
    points: null,
    ...patch,
  };
}
const CAUGHT = { result: 'caught', correct: true, points: { scored: 3, possible: 3 } } as const;
const MISSED = { result: 'wrong_arrow', correct: false, points: { scored: 0, possible: 3 } } as const;
// "No threat": wrong, right, and accepted although there is a threat too hard to ask for.
const MISSED_NONE = { ...MISSED, result: 'missed' } as const;
const RIGHT_NONE = { result: 'correct_none', correct: true, points: { scored: 1, possible: 1 } } as const;
const HIDDEN_NONE = { ...RIGHT_NONE, result: 'accepted_unclear', hidden: 'missed' } as const;

const SUMMARY: SparringSummaryResponse = {
  points: { scored: 41, possible: 60 },
  threat: { right: 9, count: 12, points: { scored: 25, possible: 36 } },
  critical_guess: { right: 0, count: 0, points: { scored: 0, possible: 0 } },
  critical_move: null,
  safe_move: { right: 14, count: 15, points: { scored: -3, possible: 0 } },
  pending: 0,
  first_lost_ply: null,
  counts_to_goal: true,
  counts_points: false,
  counts_score: false,
  not_ranked: 'bot_too_weak',
  day: { goal: 2, counted: 1, slots_used: 1, completed: false },
  belt: null,
} as unknown as SparringSummaryResponse;

const LOST: BotGameOutcome = { reason: 'resignation', winner: 'black' };

const LATER = {
  sparring: { gameUuid: 'uuid-1', config: ALL, routine: { ...INITIAL_ROUTINE, hasAnsweredThreat: true }, outbox: [] },
} as unknown as ResumableSparringGame;

function LocationProbe(): ReactElement {
  const { pathname, search } = useLocation();
  return <span data-testid="location">{pathname + search}</span>;
}

async function mount(config: Partial<SparringConfig> = {}, { hasGames = true, isLater = false }: { hasGames?: boolean; isLater?: boolean } = {}) {
  const spies = { onLeave: vi.fn(), onDiscard: vi.fn(), onDone: vi.fn(), onPlayAgain: vi.fn() };
  const props: SparringGameProps = {
    gameUuid: 'uuid-1',
    settings: SETTINGS,
    config: { ...ALL, ...config },
    ownerKey: OWNER,
    // `isLater`: the first threat question of the game is behind the player (D-84).
    resume: isLater ? LATER : null,
    playerName: 'trainer',
    playerRating: null,
    hasGames,
    ...spies,
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const { unmount } = render(
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <MemoryRouter>
          <SparringGame {...props} />
          <LocationProbe />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  await act(async () => {});
  return { ...spies, client, unmount };
}

function board(): ChessBoardProps {
  return boardProps.current as ChessBoardProps;
}
async function drop(from: string, to: string): Promise<boolean> {
  let accepted = false;
  await act(async () => {
    accepted = board().onPieceDrop?.(from, to) ?? false;
  });
  return accepted;
}
async function click(testId: string): Promise<void> {
  await act(async () => {
    fireEvent.click(screen.getByTestId(testId));
  });
}
const shown = (): string | null => screen.getByTestId('board-stub').textContent;
const phase = (): string | null => screen.getByTestId('sparring-board').getAttribute('data-phase');
const coach = (): string => screen.getByTestId('sparring-coach').textContent ?? '';

beforeEach(() => {
  // jsdom has neither.
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  );
  vi.mocked(sparringApi.openTurn).mockResolvedValue(turn());
  vi.mocked(sparringApi.answer).mockResolvedValue(turn({ answered: true, threat: CAUGHT, points: CAUGHT.points }));
  vi.mocked(sparringApi.move).mockResolvedValue(turn({ answered: true, moved: true }));
  vi.mocked(sparringApi.getSummary).mockResolvedValue(SUMMARY);
  vi.mocked(botsApi.storeGame).mockResolvedValue({ game_id: 7 } as never);
  vi.mocked(trainApi.getProgress).mockResolvedValue(PHASE_251_PROGRESS_FIELDS as never);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe('SparringGame: the phone screen', () => {
  it('stays on while the game runs, and may lock again once it is over', async () => {
    const release = vi.fn(() => Promise.resolve());
    const request = vi.fn(() => Promise.resolve({ release, addEventListener: vi.fn() }));
    Object.defineProperty(navigator, 'wakeLock', { value: { request }, configurable: true });
    try {
      await mount();
      expect(request).toHaveBeenCalledTimes(1);
      expect(release).not.toHaveBeenCalled();
      await act(async () => fake.current.end(LOST));
      expect(release).toHaveBeenCalledTimes(1);
    } finally {
      Reflect.deleteProperty(navigator, 'wakeLock');
    }
  });
});

describe('SparringGame: a turn', () => {
  it('the chosen bot asks the questions, not the presenter of the mode (D-57)', async () => {
    await mount();
    const face = within(screen.getByTestId('sparring-coach')).getByTestId('train-bot-avatar');
    expect(face.querySelector('img')?.getAttribute('src')).toBe(resolveAvatarSrc(PERSONA_REGISTRY['wall-1200']));
    expect(coach()).toContain("What's my biggest threat?");
  });

  it('threat as an arrow, then a previewed move that can be taken back, then the move', async () => {
    await mount();
    expect(phase()).toBe('threat');
    // The bot's piece is drawn, not moved.
    expect(await drop('c6', 'd4')).toBe(false);
    expect(vi.mocked(sparringApi.answer).mock.calls[0]?.[1].answer).toEqual({ kind: 'arrow', arrow_uci: 'c6d4' });
    expect(board().arrows).toHaveLength(1);
    expect(phase()).toBe('move');

    const before = screen.getByTestId('board-stub').textContent;
    expect(await drop('b1', 'd2')).toBe(true);
    expect(phase()).toBe('confirm');
    expect(coach()).toContain('Nbd2');
    expect(screen.getByTestId('board-stub').textContent).not.toBe(before);
    expect(sparringApi.move).not.toHaveBeenCalled();

    expect(trackFeature).not.toHaveBeenCalled();
    await click('sparring-btn-take-back');
    expect(trackFeature.mock.calls).toEqual([['action', { target: 'sparring-take-back' }]]);
    expect(screen.getByTestId('board-stub').textContent).toBe(before);
    expect(phase()).toBe('move');
    expect(sparringApi.move).not.toHaveBeenCalled();

    await drop('h2', 'h3');
    await click('sparring-btn-confirm');
    expect(vi.mocked(sparringApi.move).mock.calls[0]?.[1]).toMatchObject({
      move: 'h2h3',
      guessed_critical: null,
      gave_up: false,
      taken_back: ['b1d2'],
    });
    expect(phase()).toBe('idle');
  });

  it('keeps every move that was tried and not played: replaced, taken back, scrolled away (D-67)', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    await mount();
    await click('sparring-btn-no-threat');
    await drop('b1', 'd2');
    // The previewed piece moves on, then another one is tried.
    await drop('d2', 'a3');
    await drop('h2', 'h3');
    await click('board-btn-back');
    await click('sparring-btn-return');
    await drop('b1', 'd2');
    await click('sparring-btn-confirm');
    expect(vi.mocked(sparringApi.move).mock.calls[0]?.[1]).toMatchObject({
      move: 'b1d2',
      taken_back: ['b1d2', 'b1a3', 'h2h3'],
    });
  });

  it('No threat, and the critical question before the move', async () => {
    vi.mocked(sparringApi.answer).mockResolvedValue(turn({ answered: true, ask_critical: true, threat: CAUGHT }));
    await mount();
    await click('sparring-btn-no-threat');
    expect(vi.mocked(sparringApi.answer).mock.calls[0]?.[1].answer).toEqual({ kind: 'none' });
    expect(phase()).toBe('critical');
    expect(await drop('b1', 'd2')).toBe(false);
    await click('sparring-btn-several');
    expect(phase()).toBe('move');
    await drop('b1', 'd2');
    await click('sparring-btn-confirm');
    expect(vi.mocked(sparringApi.move).mock.calls[0]?.[1]).toMatchObject({ guessed_critical: false });
  });

  it('a move does not answer the threat question, it shakes it again on every try (D-61, D-87)', async () => {
    await mount({}, { isLater: true });
    const box = (): HTMLElement => screen.getByTestId('sparring-coach-box');
    const [before, calm] = [shown(), box()];
    // Not a legal move, so nothing was passed over.
    await drop('b1', 'b4');
    expect(box().dataset.nudge).toBeUndefined();

    expect(await drop('b1', 'd2')).toBe(false);
    const first = box();
    expect([phase(), shown(), first.dataset.nudge, first === calm]).toEqual(['threat', before, 'true', false]);
    expect(await drop('h2', 'h3')).toBe(false);
    expect([box().dataset.nudge, box() === first]).toEqual(['true', false]);
    expect(sparringApi.answer).not.toHaveBeenCalled();

    await click('sparring-btn-no-threat');
    expect([phase(), box().dataset.nudge]).toEqual(['move', undefined]);
  });

  it('on a quiet turn the move is played at once (D-89)', async () => {
    vi.mocked(sparringApi.answer).mockResolvedValue(turn({ answered: true, threat: RIGHT_NONE }));
    await mount();
    await click('sparring-btn-no-threat');
    expect(coach()).toContain('Correct, no threat.');
    expect(await drop('b1', 'd2')).toBe(true);
    expect(phase()).toBe('idle');
    // It is graded like any other move.
    expect(vi.mocked(sparringApi.move).mock.calls[0]?.[1]).toMatchObject({ move: 'b1d2', taken_back: [] });
  });

  it.each([
    { name: 'there was a threat', reply: { threat: MISSED_NONE } },
    { name: 'the threat is hidden', reply: { threat: HIDDEN_NONE } },
    { name: 'the grade came too late', reply: { late: true } },
  ])('the move is confirmed when $name (D-89)', async ({ reply }) => {
    vi.mocked(sparringApi.answer).mockResolvedValue(turn({ answered: true, ...reply }));
    await mount();
    await click('sparring-btn-no-threat');
    await drop('b1', 'd2');
    expect(phase()).toBe('confirm');
    expect(sparringApi.move).not.toHaveBeenCalled();
  });

  it('the move is confirmed after the critical question, also without a threat (D-89)', async () => {
    vi.mocked(sparringApi.answer).mockResolvedValue(turn({ answered: true, ask_critical: true, threat: RIGHT_NONE }));
    await mount();
    await click('sparring-btn-no-threat');
    await click('sparring-btn-several');
    await drop('b1', 'd2');
    expect(phase()).toBe('confirm');
  });

  it('a short screen shows the verdict during the confirmation, not its cross alone', async () => {
    vi.mocked(sparringApi.answer).mockResolvedValue(turn({ answered: true, threat: MISSED_NONE }));
    await mount();
    await click('sparring-btn-no-threat');
    await drop('b1', 'd2');
    // One row there: a cross in front of "Is Nbd2 safe?" read as its answer.
    expect(screen.getByTestId('sparring-coach-note').classList.contains('short:hidden')).toBe(false);
    expect(screen.getByTestId('sparring-coach-prompt').classList.contains('short:hidden')).toBe(true);
  });

  it('the first threat question of a game draws the eye and needs a real answer (D-84)', async () => {
    await mount();
    const box = (): HTMLElement => screen.getByTestId('sparring-coach-box');
    expect([phase(), box().dataset.nudge]).toEqual(['threat', 'true']);
    expect(coach()).toContain('My questions start now.');
    const [before, first] = [shown(), box()];
    expect(await drop('b1', 'd2')).toBe(false);
    expect([phase(), shown(), box() === first]).toEqual(['threat', before, false]);
    expect(sparringApi.answer).not.toHaveBeenCalled();
    await click('sparring-btn-no-threat');
    expect([phase(), box().dataset.nudge]).toEqual(['move', undefined]);
    expect(coach()).not.toContain('My questions start now.');
  });

  it('a later threat question comes without a shake', async () => {
    await mount({}, { isLater: true });
    expect([phase(), screen.getByTestId('sparring-coach-box').dataset.nudge]).toEqual(['threat', undefined]);
    expect(coach()).not.toContain('My questions start now.');
  });

  it('a move instead of the critical answer shakes the question, again on every try (D-61)', async () => {
    vi.mocked(sparringApi.answer).mockResolvedValue(turn({ answered: true, ask_critical: true, threat: CAUGHT }));
    await mount();
    const box = (): HTMLElement => screen.getByTestId('sparring-coach-box');
    const isNudged = (): boolean =>
      box().dataset.nudge === 'true' && box().classList.contains('animate-train-bubble-nudge');
    await drop('c6', 'd4');
    expect([phase(), isNudged()]).toEqual(['critical', false]);
    // Not a legal move, so nothing was passed over.
    await drop('b1', 'b4');
    expect(isNudged()).toBe(false);
    expect(await drop('b1', 'd2')).toBe(false);
    expect([phase(), isNudged()]).toEqual(['critical', true]);
    const first = box();
    await drop('h2', 'h3');
    // A new element, which plays the animation again.
    expect([box() === first, isNudged()]).toEqual([false, true]);
    await click('sparring-btn-several');
    expect([phase(), isNudged()]).toEqual(['move', false]);
    expect(sparringApi.answer).toHaveBeenCalledTimes(1);
    expect(sparringApi.move).not.toHaveBeenCalled();
  });

  it('a wrong answer is called wrong without naming the threat, and the player goes on', async () => {
    vi.mocked(sparringApi.answer).mockResolvedValue(turn({ answered: true, threat: MISSED }));
    await mount();
    await drop('c6', 'd4');
    expect(coach()).toMatch(/look again/i);
    expect(phase()).toBe('move');
  });

  it('with the blunder check off the move is played without a confirmation (AC-12)', async () => {
    await mount({ blunder: false });
    await click('sparring-btn-no-threat');
    expect(await drop('b1', 'd2')).toBe(true);
    expect(screen.queryByTestId('sparring-btn-confirm')).toBeNull();
    expect(sparringApi.move).toHaveBeenCalledTimes(1);
  });

  it('shows the points in the row above the board', async () => {
    await mount();
    expect(within(screen.getByTestId('clock-bot')).getByTestId('train-session-score')).toBeDefined();
    expect(within(screen.getByTestId('clock-user')).queryByTestId('train-session-score')).toBeNull();
  });

  it('with live feedback off nothing of a grade shows, points included', async () => {
    vi.mocked(sparringApi.answer).mockResolvedValue(turn({ answered: true }));
    await mount({ liveFeedback: false });
    await drop('c6', 'd4');
    expect(phase()).toBe('move');
    expect(screen.queryByTestId('train-session-score')).toBeNull();
    expect(coach()).not.toMatch(/look again|right|wrong/i);
    // Played at once, a move would give away that there was no threat (D-89).
    await drop('b1', 'd2');
    expect(phase()).toBe('confirm');
  });

  it('scrolling back takes a preview back and offers the way to the game', async () => {
    // The desktop layout, which has the board controls in the page.
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    await mount();
    await click('sparring-btn-no-threat');
    await drop('b1', 'd2');
    await click('board-btn-back');
    expect(phase()).toBe('move');
    await click('sparring-btn-return');
    expect(screen.queryByTestId('sparring-btn-confirm')).toBeNull();
  });

  it('a draw offer waits until no question is open', async () => {
    await mount();
    act(() => fake.current.offerDraw());
    expect(coach()).not.toContain('offer a draw');
    await click('sparring-btn-no-threat');
    expect(coach()).toContain('offer a draw');
  });
});

describe('SparringGame: the end', () => {
  // Players below 500 on chess.com have games but no rating; they were told to import their games.
  it.each([
    { hasGames: true, says: "can't work out your rating from your imported games" },
    { hasGames: false, says: 'import your games first' },
  ])('tells a player without a rating why (imported games: $hasGames)', async ({ hasGames, says }) => {
    vi.mocked(sparringApi.getSummary).mockResolvedValue({ ...SUMMARY, not_ranked: 'no_rating' });
    await mount({}, { hasGames });
    await act(async () => fake.current.end(LOST));
    expect((await screen.findByTestId('sparring-result-notes')).textContent).toContain(says);
  });

  it('stores the game after the last move, then shows result, score and a line per check', async () => {
    const { onDone, onPlayAgain } = await mount();
    let arrived: (value: SparringTurnResponse) => void = () => {};
    vi.mocked(sparringApi.move).mockReturnValue(new Promise((resolve) => (arrived = resolve)));
    await click('sparring-btn-no-threat');
    await drop('b1', 'd2');
    await click('sparring-btn-confirm');
    await act(async () => fake.current.end(LOST));
    // The store request closes the game on the server, so the last move goes first (D-17).
    expect(botsApi.storeGame).not.toHaveBeenCalled();
    await act(async () => arrived(turn({ moved: true })));
    await waitFor(() => expect(botsApi.storeGame).toHaveBeenCalledTimes(1));

    await screen.findByTestId('sparring-result-checks');
    expect(screen.getByTestId('train-score-badge').getAttribute('aria-label')).toBe('68%');
    expect(screen.getByTestId('btn-sparring-analyze').textContent).toBe('Review game');
    expect(screen.getByTestId('sparring-result-points').textContent).toBe('41/60 pts');
    expect(screen.getByTestId('sparring-result-threat').textContent).toBe('Threat check25/3669%');
    // A check that was off, or asked nothing, has no line.
    expect(screen.queryByTestId('sparring-result-critical_guess')).toBeNull();
    expect(screen.queryByTestId('sparring-result-critical_move')).toBeNull();
    expect(screen.getByTestId('sparring-result-notes').textContent).toContain('1 of 2 games today');
    await click('btn-sparring-analyze');
    // Position after 10 half-moves, where the questions start: main-line index 9.
    await waitFor(() =>
      expect(screen.getByTestId('location').textContent).toBe('/analysis?game_id=7&ply=9'),
    );
    await click('btn-sparring-play-again');
    await click('btn-sparring-done');
    expect(onPlayAgain).toHaveBeenCalledTimes(1);
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it('the review opens at the first turn that lost points (D-75)', async () => {
    vi.mocked(sparringApi.getSummary).mockResolvedValue({ ...SUMMARY, first_lost_ply: 18 });
    await mount();
    await act(async () => fake.current.end(LOST));
    await screen.findByTestId('sparring-result-checks');
    await click('btn-sparring-analyze');
    await waitFor(() =>
      expect(screen.getByTestId('location').textContent).toBe('/analysis?game_id=7&ply=17&sparring_turn=1'),
    );
  });

  it('"Review game" does not wait long for a slow score', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.mocked(sparringApi.getSummary).mockReturnValue(new Promise(() => {}));
      await mount();
      await act(async () => fake.current.end(LOST));
      const button = await screen.findByTestId<HTMLButtonElement>('btn-sparring-analyze');
      await waitFor(() => expect(sparringApi.getSummary).toHaveBeenCalled());
      expect(button.disabled).toBe(true);
      await act(() => vi.advanceTimersByTimeAsync(REVIEW_WAIT_MS));
      expect(button.disabled).toBe(false);
    } finally {
      vi.useRealTimers();
    }
  });

  it('a grade that arrives after the end does not bring the game back', async () => {
    await mount();
    let arrived: (value: SparringTurnResponse) => void = () => {};
    vi.mocked(sparringApi.move).mockReturnValue(new Promise((resolve) => (arrived = resolve)));
    await click('sparring-btn-no-threat');
    await drop('b1', 'd2');
    await click('sparring-btn-confirm');
    expect(hasOpenSparringGame(OWNER)).toBe(true);
    await act(async () => fake.current.end(LOST));
    expect(hasOpenSparringGame(OWNER)).toBe(false);
    await act(async () => arrived(turn({ moved: true })));
    expect(hasOpenSparringGame(OWNER)).toBe(false);
  });

  it('closed before the game is stored, the day still gets its new state', async () => {
    let stored: (value: unknown) => void = () => {};
    vi.mocked(botsApi.storeGame).mockReturnValue(new Promise((resolve) => (stored = resolve)) as never);
    const { client, unmount } = await mount();
    enqueuePendingStore(OWNER, { gameUuid: 'uuid-1', pgn: '*', settings: SETTINGS, enqueuedAt: 1 });
    await act(async () => fake.current.end(LOST));
    await waitFor(() => expect(botsApi.storeGame).toHaveBeenCalledTimes(1));
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    unmount();
    await act(async () => stored({ game_id: 7 }));
    expect(listPendingStore(OWNER)).toEqual([]);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: TRAIN_PROGRESS_QUERY_KEY });
  });

  it('a game the server refuses is not promised to count later', async () => {
    const config = { headers: new AxiosHeaders() };
    vi.mocked(botsApi.storeGame).mockRejectedValue(
      new AxiosError('refused', undefined, config, undefined, {
        status: 422,
        statusText: '',
        headers: {},
        config,
        data: {},
      }),
    );
    await mount();
    await act(async () => fake.current.end(LOST));
    await waitFor(() =>
      expect(screen.getByTestId('sparring-result-status').getAttribute('data-status')).toBe('refused'),
    );
    expect(screen.getByTestId('sparring-result-status').textContent).not.toContain('counts');
  });

  it('says that the game is kept on the device when it cannot be stored', async () => {
    vi.mocked(botsApi.storeGame).mockRejectedValue(new Error('offline'));
    await mount();
    await act(async () => fake.current.end(LOST));
    await waitFor(
      () => expect(screen.getByTestId('sparring-result-status').getAttribute('data-status')).toBe('unsent'),
      { timeout: 10_000 },
    );
    expect(screen.queryByTestId('btn-sparring-play-again')).toBeNull();
  });
});

describe('SparringGame: the device is turned', () => {
  /** The media queries match (side layout, reduced motion) or not (stacked), and can change. */
  function turnable() {
    let matches = true;
    const listeners = new Set<() => void>();
    vi.stubGlobal('matchMedia', () => ({
      get matches() {
        return matches;
      },
      addEventListener: (_type: string, listener: () => void) => listeners.add(listener),
      removeEventListener: (_type: string, listener: () => void) => listeners.delete(listener),
    }));
    return () =>
      act(async () => {
        matches = !matches;
        listeners.forEach((listener) => listener());
      });
  }

  it('while the badge is on screen the score is right at once', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const turnDevice = turnable();
    await mount();
    await click('sparring-btn-no-threat');
    expect(screen.getByTestId('train-points-flash').textContent).toBe('+3');
    await act(async () => vi.advanceTimersByTimeAsync(900));
    await turnDevice();
    expect(screen.queryByTestId('train-points-flash')).toBeNull();
    expect(screen.getByTestId('train-session-score').textContent).toBe('3 pts');
    vi.useRealTimers();
  });

  it('the last gain is not played again', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const turnDevice = turnable();
    await mount();
    await click('sparring-btn-no-threat');
    expect(screen.getByTestId('train-points-flash').textContent).toBe('+3');
    await act(async () => vi.advanceTimersByTimeAsync(2_000));
    const score = (): string | null => screen.getByTestId('train-session-score').textContent;
    expect(score()).toBe('3 pts');

    await turnDevice();
    expect(screen.queryByTestId('train-points-flash')).toBeNull();
    expect(score()).toBe('3 pts');
    vi.useRealTimers();
  });
});

describe('SparringGame: the belt of a won game', () => {
  const WON: BotGameOutcome = { reason: 'resignation', winner: 'white' };
  const GREEN = { rung: 1400, belt: 'green', outcome: 'earned' } as const;
  const isOpen = (testId: string): boolean => screen.queryByTestId(testId) !== null;

  beforeEach(() => {
    // Reduced motion: no confetti to wait for.
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: query.includes('reduced-motion'),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    vi.mocked(sparringApi.celebrateBelts).mockResolvedValue(undefined);
  });

  it('comes first, then the result, never both', async () => {
    vi.mocked(sparringApi.getSummary).mockResolvedValue({ ...SUMMARY, belt: GREEN });
    await mount();
    await act(async () => fake.current.end(WON));
    expect((await screen.findByTestId('sparring-belt-dialog')).textContent).toContain('Green belt, 1600 bots');
    expect(screen.getByTestId('sparring-belt-dialog').textContent).toContain('Next: blue belt, with a Score % of 75 or more.');
    expect(isOpen('sparring-result-dialog')).toBe(false);

    await click('btn-sparring-belt-claim');
    expect(vi.mocked(sparringApi.celebrateBelts).mock.calls[0]?.[0]).toEqual([{ rung: 1400, belt: 'green' }]);
    await waitFor(() => expect(isOpen('sparring-belt-dialog')).toBe(false));
    expect(screen.getByTestId('sparring-result-belt').textContent).toBe('You earned the green belt.');
  });

  it.each([
    [{ outcome: 'too_low' }, 'No belt: green needs 70%, you had 68%.'],
    [{ outcome: 'too_short' }, 'No belt: 60 possible points, it needs 11.'],
    [{ outcome: 'checks_off' }, 'No belt: that takes all three checks.'],
  ] as const)('says in the result why there is none: %o', async (missed, says) => {
    vi.mocked(sparringApi.getSummary).mockResolvedValue({ ...SUMMARY, belt: { ...GREEN, ...missed } });
    await mount();
    await act(async () => fake.current.end(WON));
    expect((await screen.findByTestId('sparring-result-belt')).textContent).toBe(says);
    expect(isOpen('sparring-belt-dialog')).toBe(false);
  });

  it('waits for a slow server, but not for long, and a late belt opens nothing on top of the result', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let answer: (value: SparringSummaryResponse) => void = () => {};
    vi.mocked(sparringApi.getSummary).mockReturnValue(new Promise((resolve) => (answer = resolve)));
    await mount();
    await act(async () => fake.current.end(WON));
    await act(async () => vi.advanceTimersByTimeAsync(BELT_WAIT_MS - 500));
    expect(isOpen('sparring-result-dialog')).toBe(false);
    await act(async () => vi.advanceTimersByTimeAsync(600));
    expect(isOpen('sparring-result-dialog')).toBe(true);
    await act(async () => answer({ ...SUMMARY, belt: GREEN }));
    expect((await screen.findByTestId('sparring-result-belt')).textContent).toBe('You earned the green belt.');
    expect(isOpen('sparring-belt-dialog')).toBe(false);
    // Left for the next Train page.
    expect(sparringApi.celebrateBelts).not.toHaveBeenCalled();
    vi.useRealTimers();
  });

  it('comes after the confetti, and also when the last grade arrives within the wait', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    vi.mocked(sparringApi.getSummary)
      .mockResolvedValueOnce({ ...SUMMARY, pending: 1, belt: null })
      .mockResolvedValue({ ...SUMMARY, belt: GREEN });
    await mount();
    await act(async () => fake.current.end(WON));
    expect([isOpen('sparring-belt-dialog'), isOpen('sparring-result-dialog')]).toEqual([false, false]);
    await waitFor(() => expect(isOpen('sparring-belt-dialog')).toBe(true), { timeout: BELT_WAIT_MS });
    expect(isOpen('sparring-result-dialog')).toBe(false);
  }, 10_000);

  it.each([
    ['a loss', { reason: 'resignation', winner: 'black' } as BotGameOutcome, {}],
    ['a win with a check off', WON, { critical: false }],
  ])('shows the result of %s at once', async (_name, outcome, config) => {
    vi.mocked(sparringApi.getSummary).mockReturnValue(new Promise(() => {}));
    await mount(config);
    await act(async () => fake.current.end(outcome));
    expect(isOpen('sparring-result-dialog')).toBe(true);
  });
});
