/**
 * useBetterMoveGrading: the grading flow of a "now play a good move" step, shared by Blunder Check
 * (Phase 249 D-12, D-17) and Threat Check (Phase 282 D-33).
 *
 * The move is graded like a personalized puzzle: the key move and the moves the server graded
 * itself are posted at once (the server decides those); any other move is graded by the session's
 * browser engine against the server key, and the phone's tier rides along as `client_tier`. The
 * points shown are always the server's response, with the Train point sounds.
 *
 * A grading failure never leaves a silent spinner: the step says so and offers a retry of the same
 * move (TrainSolveScreen precedent: restart a dead engine first and re-issue the anchor search only
 * once it is back). What a failed post means is the drill's decision (`onPostFailed`).
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { Chess } from 'chess.js';
import type { TrainGradingEngine } from '@/hooks/useTrainGradingEngine';
import { moveSoundFor, serverDecidedTier } from '@/lib/blunderCheckDrill';
import { playSound } from '@/lib/sounds';
import type { SoundEvent } from '@/lib/sounds';
import type {
  BetterMoveRequest,
  BetterMoveResponse,
  BetterMoveTask,
  BetterMoveTier,
} from '@/types/blunderCheck';

/** Where the step stands: waiting for a move, checking it, or showing its grade. */
export type BetterMoveStepState =
  | { phase: 'move' }
  | { phase: 'grading'; playedUci: string }
  | { phase: 'feedback'; response: BetterMoveResponse };

/** What the step tells the drill that hosts it. */
export interface BetterMoveHandlers {
  post: (body: BetterMoveRequest) => Promise<BetterMoveResponse>;
  onSubmitted: (playedUci: string) => void;
  onGraded: (response: BetterMoveResponse) => void;
  /** 'retry' keeps the move on the board and offers the retry; 'handled' means the drill moved on. */
  onPostFailed: (error: unknown) => 'retry' | 'handled';
}

/** The better move's tier as a sound: the Train point sounds, the 0-points sound for a miss (D-12). */
const SOUND_BY_TIER: Record<BetterMoveTier, SoundEvent> = {
  good: 'score-full',
  inaccuracy: 'score-partial',
  wrong: 'game-loss',
};

/** The move on the board while it is graded: the position after it and its two squares. */
export interface PlayedMove {
  from: string;
  to: string;
  fen: string;
}

/** The move on `fen` from `from` to `to` (auto-queen), or null when it is illegal. */
function legalMove(fen: string, from: string, to: string): { uci: string; played: PlayedMove } | null {
  const chess = new Chess(fen);
  try {
    const move = chess.move({ from, to, promotion: 'q' });
    const uci = `${move.from}${move.to}${move.promotion ?? ''}`;
    return { uci, played: { from: move.from, to: move.to, fen: chess.fen() } };
  } catch {
    return null;
  }
}

/** The server's tier when it decides this move, else the browser engine's reading; throws on a grading failure. */
async function tierFor(
  task: BetterMoveTask,
  playedUci: string,
  gradeMove: TrainGradingEngine['gradeMove'],
): Promise<BetterMoveTier> {
  const decided = serverDecidedTier(task, playedUci);
  if (decided !== null) return decided;
  const result = await gradeMove(task.fen, playedUci);
  return result.moveTier;
}

/** Grades one better move and posts it. True when the move must be offered for a retry. */
async function gradeAndPost(
  task: BetterMoveTask,
  playedUci: string,
  gradeMove: TrainGradingEngine['gradeMove'],
  handlers: BetterMoveHandlers,
): Promise<boolean> {
  let tier: BetterMoveTier;
  try {
    tier = await tierFor(task, playedUci, gradeMove);
  } catch {
    return true;
  }
  let response: BetterMoveResponse;
  try {
    response = await handlers.post({ played_uci: playedUci, client_tier: tier });
  } catch (error) {
    return handlers.onPostFailed(error) === 'retry';
  }
  playSound(SOUND_BY_TIER[response.tier]);
  handlers.onGraded(response);
  return false;
}

/**
 * The flow itself: the anchor search on entry, the grade-and-post run for a move, and the retry.
 */
export function useBetterMoveGrading(
  task: BetterMoveTask,
  step: BetterMoveStepState,
  engine: TrainGradingEngine,
  handlers: BetterMoveHandlers,
): {
  played: PlayedMove | null;
  handleDrop: (from: string, to: string) => boolean;
  gradeFailed: boolean;
  retry: () => void;
} {
  const { startGrading, gradeMove, restartEngine, hasError } = engine;
  const [played, setPlayed] = useState<PlayedMove | null>(null);
  const [gradeFailed, setGradeFailed] = useState(false);
  const [retryNonce, setRetryNonce] = useState(0);
  const lastRetryRef = useRef(0);
  // A synchronous guard: the phase flips a render after the drop, and a retry must not race a run.
  const inFlight = useRef(false);
  const playedUci = step.phase === 'grading' ? step.playedUci : null;
  // The drill passes fresh closures every render; a run reads the ones of its own end.
  const latestHandlers = useRef(handlers);
  useEffect(() => {
    latestHandlers.current = handlers;
  });

  // The think-time anchor search of the key move, once per window. Never aborted on unmount:
  // the solution screen's line searches queue behind it through the engine's stop/queue.
  useEffect(() => {
    startGrading(task.fen, task.key_uci);
  }, [startGrading, task.fen, task.key_uci]);

  const run = useCallback(
    (uci: string): void => {
      if (inFlight.current) return;
      inFlight.current = true;
      const current: BetterMoveHandlers = {
        post: (body) => latestHandlers.current.post(body),
        onSubmitted: (moved) => latestHandlers.current.onSubmitted(moved),
        onGraded: (response) => latestHandlers.current.onGraded(response),
        onPostFailed: (error) => latestHandlers.current.onPostFailed(error),
      };
      void gradeAndPost(task, uci, gradeMove, current)
        .then((failed) => {
          if (failed) setGradeFailed(true);
        })
        .finally(() => {
          inFlight.current = false;
        });
    },
    [task, gradeMove],
  );

  const handleDrop = (from: string, to: string): boolean => {
    if (step.phase !== 'move' || inFlight.current) return false;
    const move = legalMove(task.fen, from, to);
    if (move === null) return false;
    const sound = moveSoundFor(task.fen, move.uci);
    if (sound !== null) playSound(sound);
    setPlayed(move.played);
    handlers.onSubmitted(move.uci);
    run(move.uci);
    return true;
  };

  // A retry re-issues the anchor search and the grading of the same move. After an engine
  // failure the Worker is restarted first and `hasError` clears only once the new one is up,
  // so the re-issue waits for that (an inline call raced the stale Worker, see TrainSolveScreen).
  useEffect(() => {
    if (retryNonce === 0 || lastRetryRef.current === retryNonce) return;
    if (hasError || playedUci === null) return;
    lastRetryRef.current = retryNonce;
    startGrading(task.fen, task.key_uci);
    run(playedUci);
  }, [retryNonce, hasError, playedUci, startGrading, task.fen, task.key_uci, run]);

  const retry = (): void => {
    setGradeFailed(false);
    if (hasError) restartEngine();
    setRetryNonce((nonce) => nonce + 1);
  };

  return { played, handleDrop, gradeFailed, retry };
}
