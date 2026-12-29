// @vitest-environment jsdom
/**
 * useSparringRoutine against a scripted server: a slow, failing or absent one never holds the
 * player for longer than 3 s (AC-6, AC-7), the clock is held exactly while they wait (AC-8), and
 * a played move that did not arrive goes out again.
 */
import { act, renderHook } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import type { AxiosResponse } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as Sentry from '@sentry/react';
import { sparringApi } from '@/api/client';
import { ANSWER_WAIT_LIMIT_MS } from '@/generated/sparring';
import { useSparringRoutine } from '@/hooks/useSparringRoutine';
import type { UseSparringRoutineOptions } from '@/hooks/useSparringRoutine';
import { phaseOf } from '@/lib/sparringRoutine';
import type { SparringConfig } from '@/lib/sparringRoutine';
import type { SparringSnapshot } from '@/lib/sparringSnapshot';
import type { SparringTurnResponse } from '@/types/sparring';

vi.mock('@sentry/react', () => ({ captureException: vi.fn() }));
vi.mock('@/api/client', () => ({
  sparringApi: { openTurn: vi.fn(), answer: vi.fn(), move: vi.fn() },
}));

const api = vi.mocked(sparringApi);
const MOVES = 'e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d3 d7d6 e1g1 e8g8 f1e1 a7a6 c4b3 c5a7'.split(' ');
const PLY = MOVES.length;
const REPLIED = [...MOVES, 'b1d2', 'c8e6'];
/** The parts of a played move that are only for the record (D-67). */
const RECORD = { taken_back: [], answer_ms: null, guess_ms: null, move_ms: 0 };
const CLOCK = 600_000;
const CONFIG: SparringConfig = { threat: true, critical: true, blunder: true, liveFeedback: true };

function response(patch: Partial<SparringTurnResponse> = {}): SparringTurnResponse {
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

function httpError(status: number, detail: string): AxiosError {
  const config = { headers: new AxiosHeaders() };
  const reply: AxiosResponse = { status, statusText: '', headers: {}, config, data: { detail } };
  return new AxiosError('failed', undefined, config, undefined, reply);
}
const OFFLINE = new AxiosError('Network Error', 'ERR_NETWORK');

function never<T>(): Promise<T> {
  return new Promise<T>(() => {});
}

function mount(patch: Partial<UseSparringRoutineOptions> = {}) {
  const props: UseSparringRoutineOptions = {
    gameUuid: 'uuid-1',
    config: CONFIG,
    moves: MOVES,
    isPlayersTurn: true,
    playerClockMs: CLOCK,
    holdClock: vi.fn(),
    releaseClock: vi.fn(),
    resume: null,
    onSave: vi.fn(),
    ...patch,
  };
  const view = renderHook((p: UseSparringRoutineOptions) => useSparringRoutine(p), { initialProps: props });
  return {
    props,
    routine: view.result,
    show: (next: Partial<UseSparringRoutineOptions>): void => view.rerender({ ...props, ...next }),
    phase: () => phaseOf(view.result.current.state, false),
  };
}

const tick = (ms = 0): Promise<void> => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

describe('useSparringRoutine', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    api.openTurn.mockImplementation(never);
    api.answer.mockImplementation(never);
    api.move.mockImplementation(never);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('asks for the grade once, when the bot has chosen its move', async () => {
    const { routine, show } = mount({ moves: MOVES.slice(0, -1), isPlayersTurn: false });
    act(() => routine.current.onBotMoveChosen('c5a7'));
    expect(api.openTurn).toHaveBeenCalledWith('uuid-1', { moves: MOVES }, expect.any(AbortSignal));
    show({ moves: MOVES, isPlayersTurn: true });
    await tick();
    expect(api.openTurn).toHaveBeenCalledTimes(1);
  });

  it('asks for nothing in the opening', async () => {
    mount({ moves: MOVES.slice(0, 4) });
    await tick();
    expect(api.openTurn).not.toHaveBeenCalled();
  });

  it('holds the clock while the verdict is awaited and releases it when it comes', async () => {
    let give: (value: SparringTurnResponse) => void = () => {};
    api.answer.mockImplementation(() => new Promise((resolve) => (give = resolve)));
    const { routine, props, phase } = mount();
    act(() => routine.current.answerThreat({ kind: 'arrow', arrow_uci: 'c8g4' }));
    expect(phase()).toBe('waiting');
    expect(props.holdClock).toHaveBeenCalledTimes(1);
    expect(props.releaseClock).not.toHaveBeenCalled();
    await tick(1_000);
    await act(async () => give(response({ answered: true, threat: CAUGHT })));
    expect(phase()).toBe('move');
    expect(props.releaseClock).toHaveBeenCalledTimes(1);
  });

  it('lets the player go after the limit when the server is silent', async () => {
    const { routine, props, phase } = mount();
    act(() => routine.current.answerThreat({ kind: 'none' }));
    await tick(ANSWER_WAIT_LIMIT_MS - 1);
    expect(phase()).toBe('waiting');
    await tick(1);
    expect(phase()).toBe('move');
    expect(props.releaseClock).toHaveBeenCalledTimes(1);
    expect(routine.current.state.note).toEqual({ kind: 'unscored' });
    act(() => void routine.current.play('b1d2', () => true));
    expect(api.move).toHaveBeenCalledWith('uuid-1', {
      moves: MOVES,
      move: 'b1d2',
      guessed_critical: null,
      gave_up: true,
      answer: { kind: 'none' },
      ...RECORD,
      answer_ms: 0,
    });
  });

  it('times the steps on the clock of the player, from the turn on (D-67)', async () => {
    api.answer.mockResolvedValue(response({ answered: true, ask_critical: true, threat: CAUGHT }));
    const { routine, show } = mount();
    show({ playerClockMs: CLOCK - 5_000 });
    act(() => routine.current.answerThreat({ kind: 'arrow', arrow_uci: 'c8g4' }));
    await tick();
    show({ playerClockMs: CLOCK - 8_000 });
    act(() => routine.current.guessCritical(true));
    act(() => routine.current.noteTakenBack('h2h3'));
    show({ playerClockMs: CLOCK - 20_000 });
    act(() => void routine.current.play('b1d2', () => true));
    expect(api.move.mock.calls[0]?.[1]).toMatchObject({
      move: 'b1d2',
      taken_back: ['h2h3'],
      answer_ms: 5_000,
      guess_ms: 8_000,
      move_ms: 20_000,
    });
  });

  it('lets the player go at once when the server cannot be reached, without a Sentry report', async () => {
    api.openTurn.mockRejectedValue(OFFLINE);
    api.answer.mockRejectedValue(OFFLINE);
    const { routine, phase } = mount();
    await tick();
    expect(phase()).toBe('threat');
    act(() => routine.current.answerThreat({ kind: 'none' }));
    await tick();
    expect(phase()).toBe('move');
    expect(routine.current.isServerReachable).toBe(false);
    expect(Sentry.captureException).not.toHaveBeenCalled();
  });

  it('does not wait at all with live feedback off', async () => {
    const { routine, props, phase } = mount({ config: { ...CONFIG, liveFeedback: false } });
    act(() => routine.current.answerThreat({ kind: 'none' }));
    expect(phase()).toBe('move');
    expect(props.holdClock).not.toHaveBeenCalled();
  });

  it('sends a move that got lost again with the next turn, and keeps it for a reload until then', async () => {
    api.move.mockRejectedValueOnce(OFFLINE);
    const { routine, props, show } = mount();
    act(() => void routine.current.play('b1d2', () => true));
    await tick();
    expect(props.onSave).toHaveBeenLastCalledWith(
      expect.objectContaining({ outbox: [expect.objectContaining({ move: 'b1d2' })] }),
    );
    api.move.mockResolvedValue(response({ moved: true }));
    show({ moves: REPLIED });
    await tick();
    expect(api.move).toHaveBeenCalledTimes(2);
    expect(api.move.mock.calls[1]?.[1].move).toBe('b1d2');
    expect(props.onSave).toHaveBeenLastCalledWith(expect.objectContaining({ outbox: [] }));
  });

  it('sends the moves of a reloaded game that never arrived', async () => {
    api.move.mockResolvedValue(response({ moved: true }));
    const first = mount();
    const lost = { moves: MOVES, move: 'b1d2', guessed_critical: null, gave_up: false, answer: null, ...RECORD };
    const saved: SparringSnapshot = {
      version: 1,
      gameUuid: 'uuid-1',
      config: CONFIG,
      routine: { ...first.routine.current.state, turn: null },
      outbox: [lost],
    };
    api.move.mockClear();
    mount({ resume: saved, moves: REPLIED });
    await tick();
    expect(api.move).toHaveBeenCalledWith('uuid-1', lost);
  });

  it('sends lost moves again one at a time, and only one per turn while the server is away', async () => {
    // Bug: every lost move went out again with every turn, 1,018 requests in one game.
    const first = mount();
    const lost = ['b1d2', 'b1a3', 'h2h3'].map((move) => ({
      moves: MOVES,
      move,
      guessed_critical: null,
      gave_up: false,
      answer: null,
      ...RECORD,
    }));
    const saved: SparringSnapshot = {
      version: 1,
      gameUuid: 'uuid-1',
      config: CONFIG,
      routine: { ...first.routine.current.state, turn: null },
      outbox: lost,
    };
    api.move.mockClear();
    api.move.mockRejectedValue(OFFLINE);
    const { props, show } = mount({ resume: saved, moves: REPLIED });
    await tick();
    expect(api.move.mock.calls.map(([, request]) => request.move)).toEqual(['b1d2']);

    // Back again: one after the other, and never two at a time.
    api.move.mockClear();
    const replies: ((value: SparringTurnResponse) => void)[] = [];
    api.move.mockImplementation(() => new Promise((resolve) => replies.push(resolve)));
    show({ moves: [...REPLIED, 'h2h3', 'h7h6'] });
    for (const sent of [1, 2, 3]) {
      await tick();
      expect(api.move).toHaveBeenCalledTimes(sent);
      await act(async () => replies[sent - 1]?.(response({ moved: true })));
    }
    await tick();
    expect(api.move.mock.calls.map(([, request]) => request.move)).toEqual(['b1d2', 'b1a3', 'h2h3']);
    expect(props.onSave).toHaveBeenLastCalledWith(expect.objectContaining({ outbox: [] }));
  });

  it('plays a refused commit as nothing: no request, the turn stays', () => {
    const { routine, phase } = mount({ config: { ...CONFIG, threat: false } });
    let accepted = true;
    act(() => {
      accepted = routine.current.play('b1d2', () => false);
    });
    expect(accepted).toBe(false);
    expect(api.move).not.toHaveBeenCalled();
    expect(phase()).toBe('move');
  });

  it.each([
    [httpError(409, 'game_over'), 'game_over'],
    [httpError(409, 'moves_differ'), 'moves_differ'],
    [httpError(404, 'not found'), 'game_over'],
  ])('goes on without the server after %s', async (error, reason) => {
    api.openTurn.mockRejectedValue(error);
    const { routine, phase } = mount();
    await tick();
    expect(routine.current.state.detached).toBe(reason);
    expect(phase()).toBe('move');
    expect(Sentry.captureException).not.toHaveBeenCalled();
  });

  it('reports a request the server calls invalid', async () => {
    api.openTurn.mockRejectedValue(httpError(422, 'illegal move'));
    mount();
    await tick();
    expect(Sentry.captureException).toHaveBeenCalledTimes(1);
  });

  it('waits a bounded time for the last move before the game is stored', async () => {
    const { routine } = mount();
    act(() => void routine.current.play('b1d2', () => true));
    let isSettled = false;
    void routine.current.settled(3_000).then(() => (isSettled = true));
    await tick(2_999);
    expect(isSettled).toBe(false);
    await tick(1);
    expect(isSettled).toBe(true);
  });
});
