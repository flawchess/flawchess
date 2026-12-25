/**
 * useSparringRoutine: runs the thinking routine of a Sparring game against the server (Phase 288).
 *
 * The state is `lib/sparringRoutine.ts`; this hook sends the requests that feed it and holds the
 * game's clock while the player waits for a verdict (D2). Nothing here can stop the game: a failed
 * or slow request costs a score at most.
 *
 *  - `/turn` goes out when the bot has chosen its move, up to a reveal delay before the move is on
 *    the board, so the grade is usually there when the player answers.
 *  - `/answer` carries the threat answer. With live feedback on, the player waits for the verdict
 *    for ANSWER_WAIT_LIMIT_MS at most, with the clock held.
 *  - `/move` carries the played move and everything that belongs to it, so it can be sent again on
 *    its own. Moves the server has not confirmed stay in the outbox, which survives a reload, and
 *    go out again with the next request.
 */

import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import type { Dispatch, RefObject } from 'react';
import * as Sentry from '@sentry/react';
import axios from 'axios';
import { sparringApi } from '@/api/client';
import { ANSWER_WAIT_LIMIT_MS } from '@/generated/sparring';
import {
  INITIAL_ROUTINE,
  moveRequestFor,
  planTurn,
  restoredRoutine,
  routineReducer,
} from '@/lib/sparringRoutine';
import type {
  DetachReason,
  ResponseSource,
  RoutineEvent,
  RoutineState,
  SparringConfig,
} from '@/lib/sparringRoutine';
import type { SparringSnapshot } from '@/lib/sparringSnapshot';
import type { SparringAnswer, SparringMoveRequest, SparringTurnResponse } from '@/types/sparring';

const STATUS_NOT_FOUND = 404;
const STATUS_CONFLICT = 409;
const STATUS_SERVER_ERROR = 500;

/** What a failed request means for the game. */
type Failure = 'cancelled' | 'retry' | 'refused' | DetachReason;

function failureOf(error: unknown): Failure {
  if (axios.isCancel(error)) return 'cancelled';
  if (!axios.isAxiosError(error)) return 'refused';
  const status = error.response?.status;
  // No answer at all, or a server in trouble: the request may be sent again.
  if (status === undefined || status >= STATUS_SERVER_ERROR) return 'retry';
  if (status === STATUS_NOT_FOUND) return 'game_over';
  if (status === STATUS_CONFLICT) {
    const detail: unknown = error.response?.data?.detail;
    return detail === 'game_over' ? 'game_over' : 'moves_differ';
  }
  return 'refused';
}

function isDetached(failure: Failure): failure is DetachReason {
  return failure === 'game_over' || failure === 'moves_differ';
}

export interface UseSparringRoutineOptions {
  gameUuid: string;
  config: SparringConfig;
  /** The game's moves on the board, as UCI. */
  moves: string[];
  /** The player is to move in a running game. */
  isPlayersTurn: boolean;
  /** The player's clock as shown. */
  playerClockMs: number;
  holdClock: () => void;
  releaseClock: () => void;
  /** The routine of a resumed game. */
  resume: SparringSnapshot | null;
  /** Called after every change with what a reload needs. Must be stable. */
  onSave: (saved: { routine: RoutineState; outbox: SparringMoveRequest[] }) => void;
}

export interface SparringRoutine {
  state: RoutineState;
  /** False after a request the server did not answer, until one gets through. */
  isServerReachable: boolean;
  answerThreat: (answer: SparringAnswer) => void;
  guessCritical: (oneCritical: boolean) => void;
  /** A previewed move was taken off the board without being played. */
  noteTakenBack: (uci: string) => void;
  /** The bot has chosen its move, which is not on the board yet. Stable. */
  onBotMoveChosen: (uci: string) => void;
  /**
   * Plays a move: `commit` puts it on the board and says whether it was accepted (the clock may
   * have run out). An accepted move goes to the server.
   */
  play: (uci: string, commit: () => boolean) => boolean;
  /** Resolves when the server has every played move, or after `limitMs`. Never rejects. */
  settled: (limitMs: number) => Promise<void>;
}

/** The latest value for callbacks that run outside a render. */
function useLatest<T>(value: T): RefObject<T> {
  const ref = useRef(value);
  useEffect(() => {
    ref.current = value;
  }, [value]);
  return ref;
}

interface Outbox {
  /** The moves not confirmed yet, for the snapshot. */
  pending: () => SparringMoveRequest[];
  /** Sends a move now. */
  add: (request: SparringMoveRequest) => void;
  /** Sends the moves again that failed. */
  retry: () => void;
  settled: (limitMs: number) => Promise<void>;
}

/**
 * The played moves on their way to the server. A new move goes out at once; failed ones go again
 * one at a time, oldest first, and a failure ends the round. All at once would be a request per
 * move and turn while the server is away (1,018 in one game), and a burst of searches when it is
 * back.
 */
function useOutbox(
  gameUuid: string,
  initial: SparringMoveRequest[],
  onResponse: (source: ResponseSource, response: SparringTurnResponse) => void,
  onFailure: (error: unknown) => Failure,
  onChange: () => void,
): Outbox {
  const pendingRef = useRef(initial);
  const inFlightRef = useRef(new Map<SparringMoveRequest, Promise<void>>());
  const isRetryingRef = useRef(false);

  /** `onDone` gets true when the request is done with, also when the server refused it. */
  const send = useCallback(
    (request: SparringMoveRequest, onDone?: (isDone: boolean) => void): void => {
      const done = sparringApi
        .move(gameUuid, request)
        .then(
          (response) => {
            onResponse('move', response);
            return true;
          },
          (error: unknown) => onFailure(error) !== 'retry',
        )
        .then((isDone) => {
          inFlightRef.current.delete(request);
          if (isDone) {
            pendingRef.current = pendingRef.current.filter((other) => other !== request);
            onChange();
          }
          onDone?.(isDone);
        });
      inFlightRef.current.set(request, done);
    },
    [gameUuid, onResponse, onFailure, onChange],
  );

  const retry = useCallback((): void => {
    const next = (): void => {
      const failed = pendingRef.current.find((request) => !inFlightRef.current.has(request));
      isRetryingRef.current = failed !== undefined;
      if (failed === undefined) return;
      send(failed, (isDone) => {
        isRetryingRef.current = false;
        if (isDone) next();
      });
    };
    if (!isRetryingRef.current) next();
  }, [send]);

  const add = useCallback(
    (request: SparringMoveRequest): void => {
      pendingRef.current = [...pendingRef.current, request];
      onChange();
      send(request);
    },
    [send, onChange],
  );

  const settled = useCallback(
    async (limitMs: number): Promise<void> => {
      retry();
      let isOver = false;
      const limit = new Promise<void>((resolve) => setTimeout(resolve, limitMs)).then(() => {
        isOver = true;
      });
      const drained = async (): Promise<void> => {
        while (!isOver && inFlightRef.current.size > 0) {
          await Promise.all(inFlightRef.current.values());
        }
      };
      await Promise.race([drained(), limit]);
    },
    [retry],
  );

  const pending = useCallback((): SparringMoveRequest[] => pendingRef.current, []);
  return useMemo(() => ({ pending, add, retry, settled }), [pending, add, retry, settled]);
}

/** Holds the clock while a verdict is awaited, and lets the player go after the limit (D2). */
function useVerdictWait(
  state: RoutineState,
  dispatch: Dispatch<RoutineEvent>,
  holdClock: () => void,
  releaseClock: () => void,
): void {
  const waitingPly = state.turn?.waiting === true ? state.turn.ply : null;
  useEffect(() => {
    if (waitingPly === null) return;
    holdClock();
    const timer = setTimeout(
      () => dispatch({ type: 'GIVE_UP', ply: waitingPly }),
      ANSWER_WAIT_LIMIT_MS,
    );
    return () => {
      clearTimeout(timer);
      releaseClock();
    };
  }, [waitingPly, dispatch, holdClock, releaseClock]);
}

export function useSparringRoutine({
  gameUuid,
  config,
  moves,
  isPlayersTurn,
  playerClockMs,
  holdClock,
  releaseClock,
  resume,
  onSave,
}: UseSparringRoutineOptions): SparringRoutine {
  const [state, dispatch] = useReducer(routineReducer, resume, (saved) =>
    saved === null ? INITIAL_ROUTINE : restoredRoutine(saved.routine),
  );
  const stateRef = useLatest(state);
  const movesRef = useLatest(moves);
  const clockRef = useLatest(playerClockMs);
  useVerdictWait(state, dispatch, holdClock, releaseClock);

  const [isServerReachable, setIsServerReachable] = useState(true);
  const onResponse = useCallback((source: ResponseSource, response: SparringTurnResponse): void => {
    setIsServerReachable(true);
    dispatch({ type: 'SERVER', source, response });
  }, []);
  const onFailure = useCallback((error: unknown): Failure => {
    const failure = failureOf(error);
    if (failure === 'retry') setIsServerReachable(false);
    if (isDetached(failure)) dispatch({ type: 'DETACH', reason: failure });
    // The other failures are expected (offline, a new game elsewhere); this one is a bug.
    if (failure === 'refused') Sentry.captureException(error, { tags: { source: 'sparring' } });
    return failure;
  }, []);

  const outboxRef = useRef<Outbox | null>(null);
  const save = useCallback((): void => {
    onSave({ routine: stateRef.current, outbox: outboxRef.current?.pending() ?? [] });
  }, [onSave, stateRef]);
  const outbox = useOutbox(gameUuid, resume?.outbox ?? [], onResponse, onFailure, save);
  useEffect(() => {
    outboxRef.current = outbox;
  }, [outbox]);
  // After `useLatest` has taken over the new state (effects run in order).
  useEffect(() => save(), [state, save]);

  // ─── The turn's grade ─────────────────────────────────────────────────────

  const requestedRef = useRef<string | null>(null);
  const turnAbortRef = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      turnAbortRef.current?.abort();
      // StrictMode runs the effects twice: the aborted request has to go out again.
      requestedRef.current = null;
    },
    [],
  );

  const requestTurn = useCallback(
    (at: string[]): void => {
      const { banked, detached } = stateRef.current;
      if (banked !== null || detached !== null) return;
      if (planTurn(at, config).skip !== null) return;
      const key = at.join(' ');
      if (requestedRef.current === key) return;
      requestedRef.current = key;
      turnAbortRef.current?.abort();
      const controller = new AbortController();
      turnAbortRef.current = controller;
      outbox.retry();
      sparringApi.openTurn(gameUuid, { moves: at }, controller.signal).then(
        (response) => onResponse('turn', response),
        (error: unknown) => void onFailure(error),
      );
    },
    [config, gameUuid, onFailure, onResponse, outbox, stateRef],
  );

  const onBotMoveChosen = useCallback(
    (uci: string): void => requestTurn([...movesRef.current, uci]),
    [movesRef, requestTurn],
  );

  // The player's turn is on the board. A resumed game has no chosen bot move to announce it, so
  // the grade is asked for here too; asking twice for the same position is dropped above.
  useEffect(() => {
    if (!isPlayersTurn) return;
    if (stateRef.current.turn?.ply !== moves.length) {
      const clockMs = clockRef.current;
      dispatch({ type: 'OPEN_TURN', plan: planTurn(moves, config), clockMs });
    }
    requestTurn(moves);
  }, [isPlayersTurn, moves, config, requestTurn, stateRef, clockRef]);

  // ─── The player's side ────────────────────────────────────────────────────

  const answerThreat = useCallback(
    (answer: SparringAnswer): void => {
      const { turn } = stateRef.current;
      if (turn === null || turn.answered) return;
      const { ply } = turn;
      const clockMs = clockRef.current;
      dispatch({ type: 'ANSWER', answer, wait: config.liveFeedback, clockMs });
      sparringApi.answer(gameUuid, { moves: movesRef.current, answer }).then(
        (response) => onResponse('answer', response),
        (error: unknown) => {
          onFailure(error);
          dispatch({ type: 'GIVE_UP', ply });
        },
      );
    },
    [clockRef, config.liveFeedback, gameUuid, movesRef, onFailure, onResponse, stateRef],
  );

  const guessCritical = useCallback(
    (oneCritical: boolean): void => {
      dispatch({ type: 'GUESS', oneCritical, clockMs: clockRef.current });
    },
    [clockRef],
  );

  const noteTakenBack = useCallback(
    (uci: string): void => dispatch({ type: 'TAKE_BACK', uci }),
    [],
  );

  const play = useCallback(
    (uci: string, commit: () => boolean): boolean => {
      const request = moveRequestFor(
        stateRef.current,
        movesRef.current,
        uci,
        config,
        clockRef.current,
      );
      if (!commit()) return false;
      turnAbortRef.current?.abort();
      dispatch({ type: 'PLAY' });
      if (request !== null) outbox.add(request);
      return true;
    },
    [clockRef, config, movesRef, outbox, stateRef],
  );

  return {
    state,
    isServerReachable,
    answerThreat,
    guessCritical,
    noteTakenBack,
    onBotMoveChosen,
    play,
    settled: outbox.settled,
  };
}

