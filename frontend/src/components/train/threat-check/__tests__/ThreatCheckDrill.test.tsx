// @vitest-environment jsdom
/**
 * ThreatCheckDrill (Phase 273): the window on screen. One answer per question, also when the
 * clock and a click meet. The board is mocked.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router';
import { TooltipProvider } from '@/components/ui/tooltip';
import type { TrainGradingEngine } from '@/hooks/useTrainGradingEngine';
import { FEEDBACK_DISPLAY_MS, POINTS_FLIGHT_LAND_MS } from '@/lib/blunderCheckDrill';
import { COIN_INTERVAL_MS } from '@/components/train/pointsFlight';
import { SESSION_CLOSED_DETAIL } from '@/hooks/useThreatCheckSession';
import { FEEDBACK_HOLD_MS, MOVE_ANIMATION_MS, QUESTION_SECONDS } from '@/generated/threatCheck';
import { THREAT_CHECK_ARROW_CORRECT, THREAT_CHECK_ARROW_KEY, THREAT_CHECK_ARROW_WRONG } from '@/lib/theme';
import { THREAT_CLOSING_MS } from '@/lib/threatCheckDrill';
import { SMALLER_THREAT_ARROW_WIDTH, TRAIN_PLAYED_MOVE_ARROW_WIDTH } from '@/lib/trainArrows';
import { THREAT_CHECK_RESUME_COPY, pickPuzzleHost } from '@/lib/trainBotCopy';
import type { BetterMoveResponse } from '@/types/blunderCheck';
import type { ThreatAnswerResponse, ThreatBetterMoveTask, ThreatWindowStartResponse } from '@/types/threatCheck';

vi.mock('@/hooks/useIsDesktop', () => ({
  useIsDesktop: () => false,
  useIsSmUp: () => true,
  useIsTrainSideLayout: () => true,
  useIsTrainSideBand: () => false,
  useIsPortraitSmBand: () => false,
  useIsTrainShortSide: () => false,
  useIsTrainBandBar: () => false,
  useTrainBoardGutter: (defaultPx: number) => defaultPx,
}));
const boardApi = vi.hoisted(() => ({ drop: (() => false) as (from: string, to: string) => boolean }));
vi.mock('@/components/board/ChessBoard', () => ({
  ChessBoard: ({
    position,
    arrows,
    squareMarkers,
    onPieceDrop,
  }: {
    position: string;
    arrows?: { startSquare: string; endSquare: string; color: string; width?: number }[];
    squareMarkers?: unknown[];
    onPieceDrop: (from: string, to: string) => boolean;
  }) => {
    boardApi.drop = onPieceDrop;
    return (
      <div
        data-testid="board-mock"
        data-position={position}
        data-arrows={JSON.stringify((arrows ?? []).map((a) => [`${a.startSquare}${a.endSquare}`, a.color, a.width]))}
        data-markers={(squareMarkers ?? []).length}
      />
    );
  },
}));
const sounds = vi.hoisted(() => ({ playSound: vi.fn(), unlockAudio: vi.fn() }));
vi.mock('@/lib/sounds', async (orig) => ({ ...(await orig<object>()), playSound: sounds.playSound, unlockAudio: sounds.unlockAudio }));

import { ThreatCheckDrill } from '@/components/train/threat-check/ThreatCheckDrill';

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const QUESTION_MS = QUESTION_SECONDS * 1000;
const TIMER_REMAINING_MS = QUESTION_MS + 400;
const JUST_BEFORE_DEADLINE_MS = QUESTION_MS - 150;
const PAST_DEADLINE_MS = 200;
/** Elapsed time at which 4 s are left. */
const RED_ZONE_STARTS_MS = 8_000;
const RED_ZONE_MARGIN_MS = 200;
const READY_POLL_MS = 10;
const READY_POLL_LIMIT = 100;

function windowResponse(over: Partial<ThreatWindowStartResponse>): ThreatWindowStartResponse {
  return {
    position: 0,
    start_fen: START_FEN,
    orientation: 'black',
    prior_uci: null,
    is_own: true,
    awaiting_ready: true,
    shown_ucis: [],
    answered: [],
    prompt: null,
    question_seconds: QUESTION_MS / 1000,
    window_points: 0,
    session_points: 0,
    outcome: null,
    better_move: null,
    ...over,
  };
}

const TIMEOUT_GRADE: ThreatAnswerResponse = {
  question_idx: 1,
  result: 'timeout',
  points_awarded: 0,
  window_points: 0,
  session_points: 0,
  window_ended: true,
  outcome: 'timeout',
  next_prompt: null,
  better_move: null,
};

const HTTP_CONFLICT = 409;

/** The 409 the API answers with `detail`. */
function conflictError(detail: string): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError('Conflict', 'ERR_BAD_REQUEST', { headers }, null, {
    status: HTTP_CONFLICT,
    statusText: 'Conflict',
    headers,
    config: { headers },
    data: { detail },
  });
}

/** The session's grading engine, for the tests whose window never needs it. */
const idleEngine = {
  startGrading: vi.fn(),
  gradeMove: vi.fn(),
  restartEngine: vi.fn(),
  hasError: false,
} as unknown as TrainGradingEngine;

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('ThreatCheckDrill', () => {
  it('posts one answer when the clock runs out and a click lands before the next render', async () => {
    vi.useFakeTimers();
    const pending: ((response: ThreatAnswerResponse) => void)[] = [];
    const answer = vi.fn(() => new Promise<ThreatAnswerResponse>((resolve) => pending.push(resolve)));
    const startWindow = vi.fn(async () => windowResponse({}));
    const beginWindow = vi.fn(async () =>
      windowResponse({
        awaiting_ready: false,
        prompt: { question_idx: 1, path_ucis: ['e2e4'], timer_remaining_ms: TIMER_REMAINING_MS },
      }),
    );
    const session = {
      startWindow: { mutateAsync: startWindow },
      beginWindow: { mutateAsync: beginWindow },
      answer: { mutateAsync: answer },
    } as unknown as Parameters<typeof ThreatCheckDrill>[0]['session'];
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <TooltipProvider>
            <ThreatCheckDrill
              sessionId={1}
              position={0}
              session={session}
              engine={idleEngine}
              persona={pickPuzzleHost(true)}
              progress={{ position: 0, windowCount: 3, total: 0, landing: null }}
              onPoints={() => undefined}
              onOver={() => undefined}
              onEnded={() => undefined}
              onSessionClosed={() => undefined}
              onSessionChanged={() => undefined}
            />
          </TooltipProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    fireEvent.click(screen.getByTestId('threat-check-btn-ready'));
    const noThreatDisabled = (): boolean =>
      screen.queryByTestId('threat-check-btn-no-threat')?.hasAttribute('disabled') !== false;
    for (let i = 0; i < READY_POLL_LIMIT && noThreatDisabled(); i++) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(READY_POLL_MS);
      });
    }
    expect(noThreatDisabled()).toBe(false);
    // The ring turns red, with its sound, in the last third: 4 s of the 12 (282 D-41).
    await act(async () => {
      await vi.advanceTimersByTimeAsync(RED_ZONE_STARTS_MS - RED_ZONE_MARGIN_MS);
    });
    expect(sounds.playSound).not.toHaveBeenCalledWith('low-time');
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2 * RED_ZONE_MARGIN_MS);
    });
    expect(sounds.playSound).toHaveBeenCalledWith('low-time');
    await act(async () => {
      await vi.advanceTimersByTimeAsync(JUST_BEFORE_DEADLINE_MS - RED_ZONE_STARTS_MS - RED_ZONE_MARGIN_MS);
    });
    expect(answer).not.toHaveBeenCalled();

    // The deadline tick fires outside act, so React has not rendered the new phase yet: the
    // button is still live for the click that follows.
    vi.advanceTimersByTime(PAST_DEADLINE_MS);
    fireEvent.click(screen.getByTestId('threat-check-btn-no-threat'));

    expect(answer).toHaveBeenCalledTimes(1);
    await act(async () => {
      pending[0]?.(TIMEOUT_GRADE);
      await vi.advanceTimersByTimeAsync(1);
    });
    // The grade stays on screen: nothing reloaded the window over it.
    expect(screen.getByTestId('threat-check-grade').textContent).toContain('Time is up');
    expect(startWindow).toHaveBeenCalledTimes(1);
  });

  it('unlocks audio in the Ready tap, plays the first move, and holds a graded arrow (D-39)', async () => {
    vi.useFakeTimers();
    sounds.playSound.mockClear();
    sounds.unlockAudio.mockClear();
    const NEXT_PATH = ['e2e4', 'e7e5', 'd1h5'];
    const session = {
      startWindow: { mutateAsync: vi.fn(async () => windowResponse({})) },
      beginWindow: {
        mutateAsync: vi.fn(async () =>
          windowResponse({
            awaiting_ready: false,
            prompt: { question_idx: 1, path_ucis: ['e2e4'], timer_remaining_ms: TIMER_REMAINING_MS },
          }),
        ),
      },
      answer: {
        mutateAsync: vi.fn(async () => ({
          ...TIMEOUT_GRADE,
          result: 'caught',
          points_awarded: 3,
          window_ended: false,
          outcome: null,
          next_prompt: {
            question_idx: 2,
            path_ucis: NEXT_PATH,
            timer_remaining_ms: QUESTION_MS + FEEDBACK_HOLD_MS + 2 * MOVE_ANIMATION_MS,
          },
        })),
      },
    } as unknown as Parameters<typeof ThreatCheckDrill>[0]['session'];
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <TooltipProvider>
            <ThreatCheckDrill
              sessionId={1}
              position={0}
              session={session}
              engine={idleEngine}
              persona={pickPuzzleHost(true)}
              progress={{ position: 0, windowCount: 3, total: 0, landing: null }}
              onPoints={() => undefined}
              onOver={() => undefined}
              onEnded={() => undefined}
              onSessionClosed={() => undefined}
              onSessionChanged={() => undefined}
            />
          </TooltipProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
    const boardAttr = (name: string) => screen.getByTestId('board-mock').getAttribute(name) ?? '';
    await wait(1);
    fireEvent.click(screen.getByTestId('threat-check-btn-ready'));
    expect(sounds.unlockAudio).toHaveBeenCalledTimes(1);
    await wait(1);
    expect(sounds.playSound).not.toHaveBeenCalled();
    await wait(MOVE_ANIMATION_MS);
    expect(sounds.playSound.mock.calls).toEqual([['move']]);

    const questionFen = boardAttr('data-position');
    act(() => void boardApi.drop('e4', 'e5'));
    await wait(1);
    // The graded arrow stands on its own position until the hold is over.
    await wait(FEEDBACK_HOLD_MS - 10);
    expect(boardAttr('data-position')).toBe(questionFen);
    expect(JSON.parse(boardAttr('data-arrows'))).toEqual([
      ['e4e5', THREAT_CHECK_ARROW_CORRECT, TRAIN_PLAYED_MOVE_ARROW_WIDTH],
    ]);
    expect(screen.getByTestId('threat-check-move-counter').textContent).toBe('Move 1');
    await wait(10);
    expect(boardAttr('data-arrows')).toBe('[]');
    await wait(MOVE_ANIMATION_MS);
    expect(boardAttr('data-position')).not.toBe(questionFen);
    await wait(MOVE_ANIMATION_MS);
    expect(screen.getByTestId('threat-check-btn-no-threat').hasAttribute('disabled')).toBe(false);
  });

  describe('a sequence played through (Phase 283)', () => {
    const NEXT_PATH = ['e2e4', 'e7e5', 'd1h5'];
    /** Slack around the badge's landing: its timer starts with the render after the grade. */
    const LANDING_MARGIN_MS = 30;
    const FIRST_PROMPT = { question_idx: 1, path_ucis: ['e2e4'], timer_remaining_ms: TIMER_REMAINING_MS };
    const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
    const boardAttr = (name: string) => screen.getByTestId('board-mock').getAttribute(name) ?? '';

    function renderWith(session: unknown, onEnded = vi.fn()): void {
      render(
        <QueryClientProvider client={new QueryClient()}>
          <MemoryRouter>
            <TooltipProvider>
              <ThreatCheckDrill
                sessionId={1}
                position={0}
                session={session as Parameters<typeof ThreatCheckDrill>[0]['session']}
                engine={idleEngine}
                persona={pickPuzzleHost(true)}
                progress={{ position: 0, windowCount: 3, total: 0, landing: null }}
                onPoints={() => undefined}
                onOver={() => undefined}
                onEnded={onEnded}
                onSessionClosed={() => undefined}
                onSessionChanged={() => undefined}
              />
            </TooltipProvider>
          </MemoryRouter>
        </QueryClientProvider>,
      );
    }

    /** The first question on its clock, graded as `wrong`; the server sends the second one. */
    function sessionAnswering(wrong: Partial<ThreatAnswerResponse>): { answer: { mutateAsync: ReturnType<typeof vi.fn> } } {
      return {
        startWindow: { mutateAsync: vi.fn(async () => windowResponse({ awaiting_ready: false, prompt: FIRST_PROMPT })) },
        beginWindow: { mutateAsync: vi.fn() },
        answer: {
          mutateAsync: vi.fn(async () => ({
            ...TIMEOUT_GRADE,
            window_ended: false,
            outcome: null,
            next_prompt: {
              question_idx: 2,
              path_ucis: NEXT_PATH,
              timer_remaining_ms: QUESTION_MS + FEEDBACK_HOLD_MS + 2 * MOVE_ANIMATION_MS,
            },
            ...wrong,
          })),
        },
      } as unknown as { answer: { mutateAsync: ReturnType<typeof vi.fn> } };
    }

    it('holds a wrong arrow in red with "+0" and the wrong-answer sound, shows no answer, and asks on', async () => {
      vi.useFakeTimers();
      const onEnded = vi.fn();
      renderWith(sessionAnswering({ result: 'wrong_arrow' }), onEnded);
      await wait(1);
      await wait(MOVE_ANIMATION_MS);
      sounds.playSound.mockClear();
      const questionFen = boardAttr('data-position');
      act(() => void boardApi.drop('e4', 'e5'));
      await wait(1);
      expect(sounds.playSound.mock.calls).toEqual([['game-loss']]);
      const grade = screen.getByTestId('threat-check-grade');
      expect(grade.textContent).toBe('Not the threat (+0)');
      expect(grade.getAttribute('data-result')).toBe('wrong_arrow');
      expect(grade.style.color).not.toBe('');
      // The gray "+0" badge pops over the board (D-19); nothing flies and no coin drops.
      expect(screen.getByTestId('train-points-flash').getAttribute('data-flash-points')).toBe('0');
      // The drawn arrow only, in the wrong colour: nothing of the answer is on the board.
      await wait(FEEDBACK_HOLD_MS - 10);
      expect(boardAttr('data-position')).toBe(questionFen);
      expect(JSON.parse(boardAttr('data-arrows'))).toEqual([
        ['e4e5', THREAT_CHECK_ARROW_WRONG, TRAIN_PLAYED_MOVE_ARROW_WIDTH],
      ]);
      expect(boardAttr('data-markers')).toBe('0');
      await wait(10);
      expect(boardAttr('data-arrows')).toBe('[]');
      // One wait per move: each move's timer starts with the render of the one before.
      await wait(MOVE_ANIMATION_MS);
      await wait(MOVE_ANIMATION_MS);
      // The next question is on its clock, with the last grade still beside it.
      expect(screen.getByTestId('threat-check-btn-no-threat').hasAttribute('disabled')).toBe(false);
      expect(screen.getByTestId('threat-check-move-counter').textContent).toBe('Move 2');
      expect(screen.getByTestId('threat-check-grade').textContent).toBe('Not the threat (+0)');
      expect(boardAttr('data-arrows')).toBe('[]');
      expect(onEnded).not.toHaveBeenCalled();
    });

    it('says "Missed threat (+0)" after No threat on a threat, with the sound and the badge, and holds it', async () => {
      vi.useFakeTimers();
      renderWith(sessionAnswering({ result: 'missed' }));
      await wait(1);
      await wait(MOVE_ANIMATION_MS);
      sounds.playSound.mockClear();
      fireEvent.click(screen.getByTestId('threat-check-btn-no-threat'));
      await wait(1);
      expect(sounds.playSound.mock.calls).toEqual([['game-loss']]);
      expect(screen.getByTestId('threat-check-grade').textContent).toBe('Missed threat (+0)');
      expect(screen.getByTestId('train-points-flash').textContent).toBe('+0');
      expect(boardAttr('data-arrows')).toBe('[]');
      // The feedback stays on the question's own board for the hold (until Phase 283 "No threat"
      // played on at once, which was too fast to follow).
      const questionFen = boardAttr('data-position');
      await wait(FEEDBACK_HOLD_MS - 10);
      expect(boardAttr('data-position')).toBe(questionFen);
      expect(screen.getByTestId('threat-check-move-counter').textContent).toBe('Move 1');
      await wait(10);
      // One wait per move: each move's timer starts with the render of the one before.
      await wait(MOVE_ANIMATION_MS);
      await wait(MOVE_ANIMATION_MS);
      expect(screen.getByTestId('threat-check-move-counter').textContent).toBe('Move 2');
      expect(screen.getByTestId('threat-check-btn-no-threat').hasAttribute('disabled')).toBe(false);
    });

    it('gives a correct "No threat" a green +1 badge and its coin as the point lands, and no other sound', async () => {
      vi.useFakeTimers();
      renderWith(sessionAnswering({ result: 'correct_none', points_awarded: 1, window_points: 1, session_points: 1 }));
      await wait(1);
      await wait(MOVE_ANIMATION_MS);
      sounds.playSound.mockClear();
      fireEvent.click(screen.getByTestId('threat-check-btn-no-threat'));
      await wait(1);
      expect(screen.getByTestId('threat-check-grade').textContent).toBe('Correct, no threat (+1)');
      // Text, so the ink of the green, not the arrow's own pale one.
      expect(screen.getByTestId('threat-check-grade').style.color).toBe('var(--quality-good-ink)');
      const badge = screen.getByTestId('train-points-flash');
      expect(badge.textContent).toBe('+1');
      expect(badge.style.backgroundColor).not.toBe('');
      // Silent at the grade: the coin is the sound of a point, as in Blunder Check.
      expect(sounds.playSound).not.toHaveBeenCalled();
      await wait(POINTS_FLIGHT_LAND_MS - LANDING_MARGIN_MS);
      expect(sounds.playSound).not.toHaveBeenCalled();
      await wait(2 * LANDING_MARGIN_MS);
      expect(sounds.playSound.mock.calls).toEqual([['coin']]);
      // The landing is over before the hold is: the feedback outlasts its badge.
      expect(POINTS_FLIGHT_LAND_MS).toBeLessThan(FEEDBACK_HOLD_MS);
    });

    it('gives a spotted threat its sound at once and three coins as the badge lands', async () => {
      vi.useFakeTimers();
      renderWith(sessionAnswering({ result: 'caught', points_awarded: 3, window_points: 3, session_points: 3 }));
      await wait(1);
      await wait(MOVE_ANIMATION_MS);
      sounds.playSound.mockClear();
      act(() => void boardApi.drop('e4', 'e5'));
      await wait(1);
      expect(sounds.playSound.mock.calls).toEqual([['score-full']]);
      expect(screen.getByTestId('train-points-flash').textContent).toBe('+3');
      await wait(POINTS_FLIGHT_LAND_MS + 2 * COIN_INTERVAL_MS + LANDING_MARGIN_MS);
      expect(sounds.playSound.mock.calls).toEqual([['score-full'], ['coin'], ['coin'], ['coin']]);
    });

    it('waits for Ready between two questions after one ran out away from the drill', async () => {
      const answered = [{ question_idx: 1, result: 'timeout' as const, points_awarded: 0, arrow_uci: null }];
      const beginWindow = vi.fn(async () =>
        windowResponse({
          awaiting_ready: false,
          answered,
          prompt: { question_idx: 2, path_ucis: NEXT_PATH, timer_remaining_ms: QUESTION_MS + 2 * MOVE_ANIMATION_MS },
        }),
      );
      renderWith({
        startWindow: { mutateAsync: vi.fn(async () => windowResponse({ shown_ucis: ['e2e4'], answered })) },
        beginWindow: { mutateAsync: beginWindow },
        answer: { mutateAsync: vi.fn() },
      });
      const ready = await screen.findByTestId('threat-check-btn-ready');
      expect(screen.getByTestId('threat-check-prompt').textContent).toBe(THREAT_CHECK_RESUME_COPY);
      const gateFen = boardAttr('data-position');
      expect(gateFen).not.toBe(START_FEN);
      fireEvent.click(ready);
      await waitFor(() => expect(beginWindow).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(screen.getByTestId('threat-check-move-counter').textContent).toBe('Move 2'));
    });
  });

  describe('a session closed under the drill (Phase 282 D-16)', () => {
    function renderDrill(
      startWindow: () => Promise<ThreatWindowStartResponse>,
      beginWindow: () => Promise<ThreatWindowStartResponse>,
      onSessionClosed: () => void,
      onSessionChanged: () => void = () => undefined,
      onPoints: (points: number) => void = () => undefined,
    ): void {
      const session = {
        startWindow: { mutateAsync: startWindow },
        beginWindow: { mutateAsync: beginWindow },
        answer: { mutateAsync: vi.fn() },
      } as unknown as Parameters<typeof ThreatCheckDrill>[0]['session'];
      render(
        <QueryClientProvider client={new QueryClient()}>
          <MemoryRouter>
            <TooltipProvider>
              <ThreatCheckDrill
                sessionId={1}
                position={0}
                session={session}
              engine={idleEngine}
                persona={pickPuzzleHost(true)}
                progress={{ position: 0, windowCount: 3, total: 0, landing: null }}
                onPoints={onPoints}
                onOver={() => undefined}
                onEnded={() => undefined}
                onSessionClosed={onSessionClosed}
                onSessionChanged={onSessionChanged}
              />
            </TooltipProvider>
          </MemoryRouter>
        </QueryClientProvider>,
      );
    }

    it('hands over to the host when the window cannot be loaded because the session is closed', async () => {
      const onSessionClosed = vi.fn();
      renderDrill(
        async () => {
          throw conflictError(SESSION_CLOSED_DETAIL);
        },
        async () => windowResponse({}),
        onSessionClosed,
      );

      await waitFor(() => expect(onSessionClosed).toHaveBeenCalledTimes(1));
      // Not a failure to retry: the session is over.
      expect(screen.queryByTestId('threat-check-sequence-error')).toBeNull();
    });

    it('hands over to the host when Ready finds the session closed', async () => {
      const onSessionClosed = vi.fn();
      renderDrill(
        async () => windowResponse({}),
        async () => {
          throw conflictError(SESSION_CLOSED_DETAIL);
        },
        onSessionClosed,
      );

      fireEvent.click(await screen.findByTestId('threat-check-btn-ready'));
      await waitFor(() => expect(onSessionClosed).toHaveBeenCalledTimes(1));
      expect(screen.queryByTestId('threat-check-sequence-error')).toBeNull();
    });

    function notFound(): AxiosError {
      const headers = new AxiosHeaders();
      return new AxiosError('Not found', 'ERR_BAD_REQUEST', { headers }, null, {
        status: 404,
        statusText: 'Not Found',
        headers,
        config: { headers },
        data: { detail: 'Not found' },
      });
    }

    it('hands over to the host when the window is no longer part of the session (review finding)', async () => {
      // A smaller size saved on another device took the window out: 404, and Retry would ask
      // for the same window for ever.
      const onSessionClosed = vi.fn();
      const onSessionChanged = vi.fn();
      renderDrill(
        async () => {
          throw notFound();
        },
        async () => windowResponse({}),
        onSessionClosed,
        onSessionChanged,
      );

      await waitFor(() => expect(onSessionChanged).toHaveBeenCalledTimes(1));
      expect(onSessionClosed).not.toHaveBeenCalled();
      expect(screen.queryByTestId('threat-check-sequence-error')).toBeNull();
    });

    it('hands over to the host when Ready finds the window gone', async () => {
      const onSessionChanged = vi.fn();
      renderDrill(
        async () => windowResponse({}),
        async () => {
          throw notFound();
        },
        () => undefined,
        onSessionChanged,
      );

      fireEvent.click(await screen.findByTestId('threat-check-btn-ready'));
      await waitFor(() => expect(onSessionChanged).toHaveBeenCalledTimes(1));
      expect(screen.queryByTestId('threat-check-sequence-error')).toBeNull();
    });

    it('a loaded window reports the session points it carries (review finding)', async () => {
      // After a refused answer the window is read again; the header showed the points from
      // before it until the next grade.
      const onPoints = vi.fn();
      const SESSION_POINTS = 7;
      renderDrill(
        async () => windowResponse({ session_points: SESSION_POINTS }),
        async () => windowResponse({ session_points: SESSION_POINTS + 1 }),
        () => undefined,
        () => undefined,
        onPoints,
      );

      fireEvent.click(await screen.findByTestId('threat-check-btn-ready'));
      await waitFor(() => expect(onPoints).toHaveBeenCalledTimes(2));
      expect(onPoints.mock.calls.map((call) => call[0])).toEqual([SESSION_POINTS, SESSION_POINTS + 1]);
    });

    it('any other failure to load the window still shows the error with Retry', async () => {
      const onSessionClosed = vi.fn();
      renderDrill(
        async () => {
          throw conflictError('Window is not the next one');
        },
        async () => windowResponse({}),
        onSessionClosed,
      );

      expect(await screen.findByTestId('threat-check-sequence-error')).toBeTruthy();
      expect(screen.getByTestId('threat-check-btn-retry-sequence')).toBeTruthy();
      expect(onSessionClosed).not.toHaveBeenCalled();
    });
  });
});

// Phase 282 D-33, AC-19: the good move after the last question.
describe('the better-move step', () => {
  /** After 1. e4 e5 2. Bc4 Nc6 3. Qh5: black to move, white threatens Qxf7#. */
  const FEN = 'r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3';
  const BEFORE_FEN = 'r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/8/PPPP1PPP/RNBQK1NR w KQkq - 2 3';
  const TASK: ThreatBetterMoveTask = {
    fen: FEN,
    key_uci: 'g7g6',
    server_graded_moves: [{ uci: 'g8f6', tier: 'wrong' }],
    threat_ucis: ['h5f7', 'c4f7'],
    smaller_ucis: ['h5e5'],
  };
  const GOOD: BetterMoveResponse = { tier: 'good', points_awarded: 1, window_points: 4, session_points: 9 };

  /** The window as a reload during the step finds it. */
  const DUE = windowResponse({
    start_fen: BEFORE_FEN,
    awaiting_ready: false,
    shown_ucis: ['d1h5'],
    answered: [{ question_idx: 1, result: 'caught', points_awarded: 3, arrow_uci: 'h5f7' }],
    outcome: 'cleared',
    better_move: TASK,
    window_points: 3,
    session_points: 8,
  });

  interface Setup {
    startWindow?: () => Promise<ThreatWindowStartResponse>;
    post?: (variables: unknown) => Promise<BetterMoveResponse>;
    engine?: Partial<TrainGradingEngine>;
    answer?: () => Promise<ThreatAnswerResponse>;
  }

  function renderStep({ startWindow = async () => DUE, post = async () => GOOD, engine = {}, answer }: Setup = {}) {
    const calls = {
      startWindow: vi.fn(startWindow),
      post: vi.fn(post),
      onPoints: vi.fn(),
      onOver: vi.fn(),
      onEnded: vi.fn(),
    };
    const session = {
      startWindow: { mutateAsync: calls.startWindow },
      beginWindow: { mutateAsync: vi.fn() },
      answer: { mutateAsync: vi.fn(answer) },
      betterMove: { mutateAsync: calls.post },
    } as unknown as Parameters<typeof ThreatCheckDrill>[0]['session'];
    const drill = (grading: Partial<TrainGradingEngine>) => (
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <TooltipProvider>
            <ThreatCheckDrill
              sessionId={5}
              position={2}
              session={session}
              engine={{ ...idleEngine, ...grading }}
              persona={pickPuzzleHost(true)}
              progress={{ position: 2, windowCount: 3, total: 8, landing: null }}
              onPoints={calls.onPoints}
              onOver={calls.onOver}
              onEnded={calls.onEnded}
              onSessionClosed={() => undefined}
              onSessionChanged={() => undefined}
            />
          </TooltipProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );
    const { rerender } = render(drill(engine));
    return { ...calls, withEngine: (next: Partial<TrainGradingEngine>) => rerender(drill({ ...engine, ...next })) };
  }

  async function settle(ms = 1): Promise<void> {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  }

  function play(from: string, to: string): boolean {
    let accepted = false;
    act(() => {
      accepted = boardApi.drop(from, to);
    });
    return accepted;
  }

  const board = (): HTMLElement => screen.getByTestId('board-mock');

  it('asks for a good move with every threat in red, the smaller one thin, and no game move', async () => {
    vi.useFakeTimers();
    const { onEnded, onOver } = renderStep();
    await settle();
    expect(screen.getByTestId('threat-check-better-move-prompt').textContent).toBe(
      'Threat spotted! +3 Now find a good move.',
    );
    expect(board().getAttribute('data-position')).toBe(FEN);
    expect(JSON.parse(board().getAttribute('data-arrows') ?? '')).toEqual([
      ['h5f7', THREAT_CHECK_ARROW_KEY, TRAIN_PLAYED_MOVE_ARROW_WIDTH],
      ['c4f7', THREAT_CHECK_ARROW_KEY, TRAIN_PLAYED_MOVE_ARROW_WIDTH],
      ['h5e5', THREAT_CHECK_ARROW_KEY, SMALLER_THREAT_ARROW_WIDTH],
    ]);
    // The host opens the solution on `onEnded`: not while the move is still to be played.
    await settle(THREAT_CLOSING_MS + FEEDBACK_DISPLAY_MS);
    expect(onOver).not.toHaveBeenCalled();
    expect(onEnded).not.toHaveBeenCalled();
    expect(document.body.textContent).not.toContain('Nf6');
  });

  it('posts the one move, shows its grade, then ends the window', async () => {
    vi.useFakeTimers();
    const gradeMove = vi.fn();
    const { post, onPoints, onOver, onEnded } = renderStep({ engine: { gradeMove } });
    await settle();
    // The opponent's piece does not move here.
    expect(play('h5', 'f7')).toBe(false);
    expect(play('g7', 'g6')).toBe(true);
    // Posting: the board is locked and the threats are gone with the position they belonged to.
    expect(play('g8', 'f6')).toBe(false);
    expect(board().getAttribute('data-arrows')).toBe('[]');
    await settle();
    expect(post).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledWith({
      sessionId: 5,
      position: 2,
      body: { played_uci: 'g7g6', client_tier: 'good' },
    });
    // The best move needs no browser search.
    expect(gradeMove).not.toHaveBeenCalled();
    expect(onPoints).toHaveBeenLastCalledWith(GOOD.session_points);
    expect(screen.getByTestId('threat-check-better-move-feedback').textContent).toBe('Well played.');
    // The move is graded, so the window is over while its grade is still on screen.
    expect(onOver).toHaveBeenCalledTimes(1);
    expect(onEnded).not.toHaveBeenCalled();
    await settle(FEEDBACK_DISPLAY_MS);
    expect(onEnded).toHaveBeenCalledTimes(1);
  });

  it("sends the server's own grade, and the browser's only for a move the server does not know", async () => {
    vi.useFakeTimers();
    const gradeMove = vi.fn(async () => ({ moveTier: 'inaccuracy' }));
    const { post } = renderStep({ engine: { gradeMove } as unknown as Partial<TrainGradingEngine> });
    await settle();
    play('d8', 'e7');
    await settle();
    expect(gradeMove).toHaveBeenCalledWith(FEN, 'd8e7');
    expect(post).toHaveBeenLastCalledWith(
      expect.objectContaining({ body: { played_uci: 'd8e7', client_tier: 'inaccuracy' } }),
    );
  });

  it('offers the same move again when the browser engine failed', async () => {
    vi.useFakeTimers();
    const gradeMove = vi
      .fn()
      .mockRejectedValueOnce(new Error('engine died'))
      .mockResolvedValueOnce({ moveTier: 'good' });
    const { post } = renderStep({ engine: { gradeMove } as unknown as Partial<TrainGradingEngine> });
    await settle();
    play('d8', 'e7');
    await settle();
    expect(screen.getByTestId('threat-check-grade-error')).toBeTruthy();
    expect(post).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId('threat-check-btn-retry-grade'));
    await settle();
    expect(post).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId('threat-check-better-move-feedback')).toBeTruthy();
  });

  it('reads the window again when the submit is refused: a move played elsewhere ends it', async () => {
    vi.useFakeTimers();
    let reads = 0;
    const { post, startWindow, onEnded, onPoints } = renderStep({
      startWindow: async () => {
        reads += 1;
        return reads === 1 ? DUE : { ...DUE, better_move: null, session_points: 9 };
      },
      post: async () => {
        throw conflictError('Better move already played');
      },
    });
    await settle();
    play('g7', 'g6');
    await settle();
    expect(post).toHaveBeenCalledTimes(1);
    expect(startWindow).toHaveBeenCalledTimes(2);
    expect(onPoints).toHaveBeenLastCalledWith(9);
    expect(onEnded).toHaveBeenCalledTimes(1);
  });

  it('keeps the move and offers Retry when the submit did not get through', async () => {
    vi.useFakeTimers();
    let posts = 0;
    const { post, startWindow } = renderStep({
      post: async () => {
        posts += 1;
        if (posts === 1) throw new Error('Network Error');
        return GOOD;
      },
    });
    await settle();
    play('g7', 'g6');
    await settle();
    expect(screen.getByTestId('threat-check-grade-error')).toBeTruthy();
    expect(board().getAttribute('data-position')).not.toBe(FEN);
    expect(startWindow).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByTestId('threat-check-btn-retry-grade'));
    await settle();
    expect(post.mock.calls.map(([variables]) => variables)).toEqual([
      { sessionId: 5, position: 2, body: { played_uci: 'g7g6', client_tier: 'good' } },
      { sessionId: 5, position: 2, body: { played_uci: 'g7g6', client_tier: 'good' } },
    ]);
    expect(screen.getByTestId('threat-check-better-move-feedback')).toBeTruthy();
  });

  it('follows the last answer once its grade was on screen', async () => {
    vi.useFakeTimers();
    const { onEnded } = renderStep({
      startWindow: async () =>
        windowResponse({
          start_fen: BEFORE_FEN,
          awaiting_ready: false,
          answered: [{ question_idx: 1, result: 'correct_none', points_awarded: 1, arrow_uci: null }],
          prompt: { question_idx: 2, path_ucis: ['d1h5'], timer_remaining_ms: QUESTION_MS },
        }),
      answer: async () => ({
        ...TIMEOUT_GRADE,
        question_idx: 2,
        result: 'missed',
        outcome: 'missed',
        better_move: TASK,
      }),
    });
    await settle();
    fireEvent.click(screen.getByTestId('threat-check-btn-no-threat'));
    await settle();
    expect(screen.getByTestId('threat-check-grade').textContent).toContain('Missed threat');
    expect(screen.queryByTestId('threat-check-better-move')).toBeNull();
    await settle(THREAT_CLOSING_MS);
    expect(screen.getByTestId('threat-check-better-move-prompt').textContent).toBe(
      'You missed the threat in red. Now find a good move.',
    );
    expect(onEnded).not.toHaveBeenCalled();
  });
});
