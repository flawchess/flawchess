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
import { SESSION_CLOSED_DETAIL } from '@/hooks/useThreatCheckSession';
import { pickPuzzleHost } from '@/lib/trainBotCopy';
import type { ThreatAnswerResponse, ThreatWindowStartResponse } from '@/types/threatCheck';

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
  ChessBoard: ({ onPieceDrop }: { onPieceDrop: (from: string, to: string) => boolean }) => {
    boardApi.drop = onPieceDrop;
    return <div data-testid="board-mock" />;
  },
}));
const sounds = vi.hoisted(() => ({ playSound: vi.fn() }));
vi.mock('@/lib/sounds', async (orig) => ({ ...(await orig<object>()), playSound: sounds.playSound, unlockAudio: vi.fn() }));

import { ThreatCheckDrill } from '@/components/train/threat-check/ThreatCheckDrill';

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const QUESTION_MS = 10_000;
const TIMER_REMAINING_MS = 10_400;
const JUST_BEFORE_DEADLINE_MS = 9_850;
const PAST_DEADLINE_MS = 200;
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
};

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
              persona={pickPuzzleHost(true)}
              progress={{ position: 0, windowCount: 3, total: 0, landing: null }}
              onPoints={() => undefined}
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
    await act(async () => {
      await vi.advanceTimersByTimeAsync(JUST_BEFORE_DEADLINE_MS);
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

  describe('a session closed under the drill (Phase 282 D-16)', () => {
    const HTTP_CONFLICT = 409;

    function conflict(detail: string): AxiosError {
      const headers = new AxiosHeaders();
      return new AxiosError('Conflict', 'ERR_BAD_REQUEST', { headers }, null, {
        status: HTTP_CONFLICT,
        statusText: 'Conflict',
        headers,
        config: { headers },
        data: { detail },
      });
    }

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
                persona={pickPuzzleHost(true)}
                progress={{ position: 0, windowCount: 3, total: 0, landing: null }}
                onPoints={onPoints}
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
          throw conflict(SESSION_CLOSED_DETAIL);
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
          throw conflict(SESSION_CLOSED_DETAIL);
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
          throw conflict('Window is not the next one');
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
