/**
 * ThreatCheckDrill: the board loop of one Threat Check window (Phase 273, D-09, D-11).
 *
 * Runs the window reducer (`lib/threatCheckDrill.ts`) and the effects that feed it: the window
 * start, the begin on Ready, the per-move animation ticks, the question clock and the answers.
 * The Ready gate shows the position before the opponent's move, untimed. After Ready the move
 * animates and the clock starts; the server's deadline already allows MOVE_ANIMATION_MS per move.
 * A drawn arrow or "No threat" submits at once; the server grades it, and the answer's feedback
 * stays for FEEDBACK_HOLD_MS (also in the server's deadline, Phase 283 D-19): the grade line, a
 * drawn arrow in its grade's colour, and the points badge over the board, as in Blunder Check. A
 * gain is a green "+N" that flies into the session score, where one coin drops per point; a wrong
 * answer is a gray "+0" that pops in place, with the wrong-answer sound. Then the game's reply and
 * the next opponent move play toward the next question. The window is played through (Phase
 * 283): a wrong answer gets no hint at the right one. After the last question's better move
 * `onEnded` hands over to the solution (D-17).
 *
 * The host bot does the talking, as in Blunder Check (UAT round 2): its bubble on the Ready gate
 * says which side the player has, and during a question it carries the prompt and the answer
 * button, with the countdown ring in the avatar's place.
 *
 * The grade's copy is neutral for own and foreign windows (AC-12).
 */

import { useCallback, useEffect, useReducer, useRef } from 'react';
import type { Dispatch, ReactElement } from 'react';
import type { BoardArrow } from '@/components/board/ChessBoard';
import { BlunderCheckStage, BlunderCheckStageMessage } from '@/components/train/blunder-check/BlunderCheckStage';
import { BlunderCheckTimerRing } from '@/components/train/blunder-check/BlunderCheckTimerRing';
import { ThreatCheckBetterMove } from '@/components/train/threat-check/ThreatCheckBetterMove';
import { ThreatArrowBoard } from '@/components/train/threat-check/ThreatArrowBoard';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { TrainPointsFlash } from '@/components/train/TrainPointsFlash';
import { TRAIN_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { Button } from '@/components/ui/button';
import { FEEDBACK_HOLD_MS, MOVE_ANIMATION_MS, QUESTION_SECONDS } from '@/generated/threatCheck';
import { useMoveTimer } from '@/hooks/useMoveTimer';
import {
  SESSION_CLOSED_DETAIL,
  isThreatCheckConflict,
  isThreatCheckNotFound,
} from '@/hooks/useThreatCheckSession';
import type { ThreatCheckSession } from '@/hooks/useThreatCheckSession';
import type { TrainGradingEngine } from '@/hooks/useTrainGradingEngine';
import type { DrillProgress } from '@/lib/blunderCheckDrill';
import { FEEDBACK_DISPLAY_MS, moveSoundFor, timerZone } from '@/lib/blunderCheckDrill';
import type { Persona } from '@/lib/personas/personaRegistry';
import { uciToSquares } from '@/lib/sanToSquares';
import { playSound, unlockAudio } from '@/lib/sounds';
import type { SoundEvent } from '@/lib/sounds';
import {
  THREAT_CHECK_ARROW_CORRECT,
  THREAT_CHECK_ARROW_PARTIAL,
  THREAT_CHECK_ARROW_PENDING,
  THREAT_CHECK_ARROW_WRONG,
  qualityInk,
} from '@/lib/theme';
import { TRAIN_PLAYED_MOVE_ARROW_WIDTH } from '@/lib/trainArrows';
import { THREAT_CHECK_RESUME_COPY, threatCheckReadyCopy } from '@/lib/trainBotCopy';
import {
  THREAT_CLOSING_MS,
  lastShownUci,
  resultCopy,
  resultTone,
  windowFen,
  windowReducer,
} from '@/lib/threatCheckDrill';
import type { GradeFlash, ResultTone, WindowEvent, WindowState } from '@/lib/threatCheckDrill';
import type { ThreatAnswerKind, ThreatResult } from '@/types/threatCheck';

const MS_PER_SECOND = 1_000;
const QUESTION_MS = QUESTION_SECONDS * MS_PER_SECOND;
/** The timer ring's red third shakes it once. */
const SHAKE_FRACTION = 1 / 3;

type DrillDispatch = Dispatch<WindowEvent>;

export interface ThreatCheckDrillProps {
  sessionId: number;
  position: number;
  session: ThreatCheckSession;
  /** The session's browser engine: grades a better move the server cannot (D-33). */
  engine: TrainGradingEngine;
  /** The bot hosting this window: it asks here and gives the solution. */
  persona: Persona;
  /** The session's progress row (position, count, points). */
  progress: DrillProgress;
  /** Server's session points after each grade. */
  onPoints: (sessionPoints: number) => void;
  /** The window is over on the server; its last grade is still on screen. */
  onOver: () => void;
  /** The window has ended (after the hold of the last grade, or of its better move's). */
  onEnded: () => void;
  /** The session was closed under the drill (a smaller size saved elsewhere, or its day ended,
   * Phase 282 D-16): the host shows its score. */
  onSessionClosed: () => void;
  /** The window is no longer part of the session (a smaller size saved elsewhere took it out):
   * the host reads the session again. */
  onSessionChanged: () => void;
}

type WindowRequestProps = Pick<
  ThreatCheckDrillProps,
  'sessionId' | 'position' | 'session' | 'onSessionClosed' | 'onSessionChanged' | 'onPoints'
>;

/** The host's callbacks, read through a ref: the host passes fresh closures every render, and
 * they must not re-run a window request. */
function useLatest<T>(value: T): { readonly current: T } {
  const ref = useRef(value);
  useEffect(() => {
    ref.current = value;
  }, [value]);
  return ref;
}

/** Loads the window: on mount, and again after a resync. */
function useWindowLoader(
  state: WindowState,
  dispatch: DrillDispatch,
  props: WindowRequestProps,
): void {
  const loading = state.phase === 'loading';
  const { mutateAsync } = props.session.startWindow;
  const { sessionId, position } = props;
  const host = useLatest(props);
  useEffect(() => {
    if (!loading) return;
    let cancelled = false;
    mutateAsync({ sessionId, position }).then(
      (response) => {
        if (cancelled) return;
        // Bug fix (Phase 282 review): a re-read after a refused answer (the clock ran out on the
        // server, the drill is open on a second device) left the header's points as they were
        // before it, until the next grade.
        host.current.onPoints(response.session_points);
        dispatch({ type: 'LOADED', response, now: performance.now() });
      },
      (error: unknown) => {
        if (cancelled) return;
        if (isThreatCheckConflict(error, SESSION_CLOSED_DETAIL)) host.current.onSessionClosed();
        // Bug fix (Phase 282 review): a window a smaller size took out of the session answered
        // 404 here, and "Try again" asked for the same window for ever.
        else if (isThreatCheckNotFound(error)) host.current.onSessionChanged();
        else dispatch({ type: 'FAILED', message: 'Failed to load the sequence' });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [loading, sessionId, position, mutateAsync, dispatch, host]);
}

/** Ready pressed: the server issues the first question. Begin is idempotent server-side. */
function useWindowBeginner(
  state: WindowState,
  dispatch: DrillDispatch,
  props: WindowRequestProps,
): void {
  const beginning = state.phase === 'beginning';
  const { mutateAsync } = props.session.beginWindow;
  const { sessionId, position } = props;
  const host = useLatest(props);
  useEffect(() => {
    if (!beginning) return;
    let cancelled = false;
    mutateAsync({ sessionId, position }).then(
      (response) => {
        if (cancelled) return;
        host.current.onPoints(response.session_points);
        dispatch({ type: 'LOADED', response, now: performance.now() });
      },
      (error: unknown) => {
        if (cancelled) return;
        if (isThreatCheckConflict(error, SESSION_CLOSED_DETAIL)) host.current.onSessionClosed();
        else if (isThreatCheckNotFound(error)) host.current.onSessionChanged();
        else dispatch({ type: 'FAILED', message: 'Failed to start the sequence' });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [beginning, sessionId, position, mutateAsync, dispatch, host]);
}

/** An answer's feedback stays up before the moves toward the next question (Phase 283 D-19). */
function useFeedbackHold(state: WindowState, dispatch: DrillDispatch): void {
  const holding = state.phase === 'holding';
  useEffect(() => {
    if (!holding) return;
    const timer = setTimeout(() => dispatch({ type: 'HOLD_DONE' }), FEEDBACK_HOLD_MS);
    return () => clearTimeout(timer);
  }, [holding, dispatch]);
}

/** One animation tick per move toward the question, with its move sound. */
function useAnimationTicks(state: WindowState, dispatch: DrillDispatch): void {
  const animating = state.phase === 'animating';
  const shownCount = animating ? state.win.shown.length : 0;
  const nextFen = animating ? windowFen(state.win) : null;
  const nextUci = animating ? (state.prompt.path[shownCount] ?? null) : null;
  useEffect(() => {
    if (!animating) return;
    const timer = setTimeout(() => {
      if (nextFen !== null && nextUci !== null) {
        const sound = moveSoundFor(nextFen, nextUci);
        if (sound !== null) playSound(sound);
      }
      dispatch({ type: 'ANIMATE_TICK', now: performance.now() });
    }, MOVE_ANIMATION_MS);
    return () => clearTimeout(timer);
  }, [animating, shownCount, nextFen, nextUci, dispatch]);
}

/**
 * The last grade's hold before the better move (or, without one, the solution), the better move's
 * own hold before the solution, then `onEnded`.
 */
function useClosing(
  state: WindowState,
  dispatch: DrillDispatch,
  { onOver, onEnded }: Pick<ThreatCheckDrillProps, 'onOver' | 'onEnded'>,
): void {
  const closing = state.phase === 'closing';
  const ended = state.phase === 'ended';
  const over = (state.phase === 'closing' && state.task === null) || state.phase === 'better_move_feedback' || ended;
  useEffect(() => {
    if (!closing) return;
    const timer = setTimeout(() => dispatch({ type: 'CLOSING_DONE' }), THREAT_CLOSING_MS);
    return () => clearTimeout(timer);
  }, [closing, dispatch]);
  const moveGraded = state.phase === 'better_move_feedback';
  useEffect(() => {
    if (!moveGraded) return;
    const timer = setTimeout(() => dispatch({ type: 'BETTER_MOVE_DONE' }), FEEDBACK_DISPLAY_MS);
    return () => clearTimeout(timer);
  }, [moveGraded, dispatch]);
  const host = useLatest({ onOver, onEnded });
  useEffect(() => {
    if (over) host.current.onOver();
  }, [over, host]);
  useEffect(() => {
    if (ended) host.current.onEnded();
  }, [ended, host]);
}

// A grade by its tone (D-70: a smaller threat is partial, neither right nor wrong).
const TONE_COLOR: Record<ResultTone, string> = {
  correct: THREAT_CHECK_ARROW_CORRECT,
  partial: THREAT_CHECK_ARROW_PARTIAL,
  wrong: THREAT_CHECK_ARROW_WRONG,
};
/**
 * The grade as a sound, Blunder Check's rule (Phase 283 D-19): a spotted threat gets the
 * full-score sound, a smaller one the partial sound, every answer that earned nothing the
 * 0-points sound. A correct "No threat" (or an accepted answer) is silent here: its sound is the
 * coin, played as its point lands in the session score (TrainSessionScore), like every gain's.
 */
const RESULT_SOUND: Record<ThreatResult, SoundEvent | null> = {
  caught: 'score-full',
  smaller_threat: 'score-partial',
  correct_none: null,
  accepted_unclear: null,
  missed: 'game-loss',
  wrong_arrow: 'game-loss',
  false_alarm: 'game-loss',
  timeout: 'game-loss',
};

/**
 * The header's total adds a gain up as its badge lands, as in Blunder Check. The grade stays in
 * the state while the next question is asked, and so does its landing: dropping it earlier would
 * only show the full total a moment sooner.
 */
function withLanding(progress: DrillProgress, flash: GradeFlash | null): DrillProgress {
  if (flash === null || flash.points === 0) return progress;
  return { ...progress, landing: { points: flash.points, id: `${progress.position}:${flash.id}` } };
}

function arrowOf(uci: string | null, color: string): BoardArrow[] {
  const squares = uciToSquares(uci);
  if (squares === null) return [];
  return [{ startSquare: squares.from, endSquare: squares.to, color, width: TRAIN_PLAYED_MOVE_ARROW_WIDTH }];
}

function boardArrows(state: WindowState): BoardArrow[] {
  if (state.phase === 'grading') return arrowOf(state.arrow, THREAT_CHECK_ARROW_PENDING);
  if (state.phase === 'holding' || state.phase === 'closing') {
    return arrowOf(state.flash.arrow, TONE_COLOR[resultTone(state.flash.result)]);
  }
  return [];
}

function flashOf(state: WindowState): GradeFlash | null {
  switch (state.phase) {
    case 'holding':
    case 'animating':
    case 'question':
    case 'closing':
      return state.flash;
    default:
      return null;
  }
}

function GradeLine({ flash }: { flash: GradeFlash | null }): ReactElement | null {
  if (flash === null) return null;
  return (
    <span
      className="min-w-0 truncate font-semibold"
      style={{ color: qualityInk(TONE_COLOR[resultTone(flash.result)]) }}
      data-testid="threat-check-grade"
      data-result={flash.result}
    >
      {resultCopy(flash.result)} (+{flash.points})
    </span>
  );
}

function promptCopy(state: InWindowState): string {
  if (state.phase === 'ready' || state.phase === 'beginning') {
    // Phase 283: a gate between two questions has answers behind it.
    return state.win.answered > 0 ? THREAT_CHECK_RESUME_COPY : threatCheckReadyCopy(state.win.orientation);
  }
  if (state.phase === 'holding' || state.phase === 'animating') return 'Watch the move…';
  // One line beside the ring on a phone: a longer prompt wrapped to four lines at 375px and
  // pushed the answer button under the bottom bar. The button names the other answer.
  // D-70: the drill asks for the biggest threat (a smaller one scores less), so the prompt says so.
  return 'Draw the biggest threat.';
}

/** The window's questions on screen: everything between the load and the better move. */
type InWindowState = Exclude<
  WindowState,
  {
    phase:
      | 'loading'
      | 'ended'
      | 'error'
      | 'better_move'
      | 'better_move_grading'
      | 'better_move_feedback';
  }
>;

interface DrillBubbleProps {
  state: InWindowState;
  persona: Persona;
  remainingMs: number;
  onReady: () => void;
  onNoThreat: () => void;
}

/**
 * The host's speech bubble under the board (Blunder Check's chat row). Ready gate: the avatar,
 * the side the player has and the Ready button. After Ready: the question and the answer button,
 * with the countdown ring in the avatar's place.
 *
 * Compact on purpose (Phase 273 UAT): at 475x663 and 375x553 a taller panel put the answer button
 * under the bottom bar, so answering meant scrolling against the clock.
 */
function DrillBubble({ state, persona, remainingMs, onReady, onNoThreat }: DrillBubbleProps): ReactElement {
  const { win } = state;
  if (state.phase === 'ready' || state.phase === 'beginning') {
    return (
      <div className="w-full" data-testid="threat-check-prompt-panel">
        <TrainBotBubble
          persona={persona}
          state="prompt"
          actions={
            <Button
              variant="default"
              className={TRAIN_BUTTON_CLASS}
              onClick={onReady}
              disabled={state.phase === 'beginning'}
              data-testid="threat-check-btn-ready"
            >
              Ready
            </Button>
          }
        >
          <p data-testid="threat-check-prompt">{promptCopy(state)}</p>
        </TrainBotBubble>
      </div>
    );
  }
  const inQuestion = state.phase === 'question';
  const running = inQuestion || state.phase === 'grading';
  return (
    <div className="w-full" data-testid="threat-check-prompt-panel">
      <TrainBotBubble
        persona={persona}
        state="prompt"
        leading={
          <BlunderCheckTimerRing
            remainingMs={running ? remainingMs : QUESTION_MS}
            totalMs={QUESTION_MS}
            active={running}
            shake={running && remainingMs <= QUESTION_MS * SHAKE_FRACTION}
          />
        }
        actions={
          <Button
            variant="brand-outline"
            className={`${TRAIN_BUTTON_CLASS} w-full`}
            onClick={onNoThreat}
            disabled={!inQuestion}
            data-testid="threat-check-btn-no-threat"
          >
            No threat
          </Button>
        }
      >
        <p data-testid="threat-check-prompt">{promptCopy(state)}</p>
        <div className="flex min-h-5 items-baseline gap-2 text-sm">
          <span className="shrink-0 text-muted-foreground" data-testid="threat-check-move-counter">
            {/* "Move", not "Question" (UAT round 2): the user-facing units are the sequence and its
                moves. No "of N": the length would hint that the last one is the threat. */}
            {/* The counter stays on the move just graded while its arrow is held, and after the last
                answer, where nothing follows (the window's length is not on the wire, AC-9). */}
            Move {state.phase === 'holding' || state.phase === 'closing' ? win.answered : win.answered + 1}
          </span>
          <GradeLine flash={flashOf(state)} />
        </div>
      </TrainBotBubble>
    </div>
  );
}

export function ThreatCheckDrill(props: ThreatCheckDrillProps): ReactElement {
  const { sessionId, position, session, engine, persona, progress, onPoints } = props;
  const [state, dispatch] = useReducer(windowReducer, { phase: 'loading' });
  useWindowLoader(state, dispatch, props);
  useWindowBeginner(state, dispatch, props);
  useFeedbackHold(state, dispatch);
  useAnimationTicks(state, dispatch);
  useClosing(state, dispatch, props);

  const { mutateAsync: answerAsync } = session.answer;
  // Bug fix (273 close review): `submit` reads the phase from its closure, so the deadline tick
  // and a click landing before the next render both posted an answer. The server graded the
  // first and refused the second, and that refusal reloaded the window over the grade on
  // screen. One answer per question; a failed post frees the question again.
  const submittedFor = useRef<number | null>(null);
  const submit = useCallback(
    (kind: ThreatAnswerKind, arrowUci: string | null): void => {
      if (state.phase !== 'question') return;
      if (submittedFor.current === state.prompt.idx) return;
      submittedFor.current = state.prompt.idx;
      const elapsed = Math.round(performance.now() - state.clock.startedAt);
      dispatch({ type: 'SUBMIT', arrow: arrowUci });
      answerAsync({
        sessionId,
        position,
        body: { question_idx: state.prompt.idx, kind, arrow_uci: arrowUci, client_elapsed_ms: elapsed },
      }).then(
        (response) => {
          onPoints(response.session_points);
          const sound = RESULT_SOUND[response.result];
          if (sound !== null) playSound(sound);
          dispatch({ type: 'GRADED', response, now: performance.now() });
        },
        // A 409 (answered elsewhere, or the clock ran out server-side) or a network error:
        // re-read the window; the server state wins.
        () => {
          submittedFor.current = null;
          dispatch({ type: 'RESYNC' });
        },
      );
    },
    [state, answerAsync, sessionId, position, onPoints],
  );

  const questionKey = state.phase === 'question' ? `${position}-${state.prompt.idx}` : 'idle';
  const { remainingMs } = useMoveTimer({
    durationMs: state.phase === 'question' ? state.clock.durationMs : QUESTION_MS,
    running: state.phase === 'question',
    promptKey: questionKey,
    onTimeout: () => submit('timeout', null),
  });

  // The low-time warning, once per question, as the ring turns red (Phase 273 UAT; Blunder
  // Check's rule). The ring colors by the full question time, so the zone is read against it.
  const lowTime =
    state.phase === 'question' && remainingMs > 0 && timerZone(remainingMs, QUESTION_MS) === 'danger';
  const lowTimeSoundedFor = useRef<string | null>(null);
  useEffect(() => {
    if (!lowTime || lowTimeSoundedFor.current === questionKey) return;
    lowTimeSoundedFor.current = questionKey;
    playSound('low-time');
  }, [lowTime, questionKey]);

  if (state.phase === 'loading' || state.phase === 'ended') {
    return (
      <BlunderCheckStageMessage progress={progress}>
        <p className="text-sm text-muted-foreground" data-testid="threat-check-loading">
          Loading…
        </p>
      </BlunderCheckStageMessage>
    );
  }
  if (state.phase === 'error') {
    return (
      <BlunderCheckStageMessage progress={progress}>
        <p className="text-sm text-muted-foreground" data-testid="threat-check-sequence-error">
          {state.message}. Something went wrong. Please try again in a moment.
        </p>
        <Button
          variant="brand-outline"
          className={TRAIN_BUTTON_CLASS}
          onClick={() => dispatch({ type: 'RESYNC' })}
          data-testid="threat-check-btn-retry-sequence"
        >
          Retry
        </Button>
      </BlunderCheckStageMessage>
    );
  }

  if (
    state.phase === 'better_move' ||
    state.phase === 'better_move_grading' ||
    state.phase === 'better_move_feedback'
  ) {
    return (
      <ThreatCheckBetterMove
        state={state}
        progress={progress}
        persona={persona}
        engine={engine}
        dispatch={dispatch}
        post={(body) => session.betterMove.mutateAsync({ sessionId, position, body })}
        onPoints={onPoints}
      />
    );
  }

  const win = state.win;
  const flash = flashOf(state);
  return (
    <BlunderCheckStage
      progress={withLanding(progress, flash)}
      testId="threat-check-drill"
      renderBoard={(maxWidth, resize) => (
        <>
          <ThreatArrowBoard
            fen={windowFen(win)}
            orientation={win.orientation}
            lastMoveUci={lastShownUci(win)}
            arrows={boardArrows(state)}
            inputEnabled={state.phase === 'question'}
            onArrow={(uci) => submit('arrow', uci)}
            maxWidth={maxWidth}
            resize={resize}
          />
          {/* Keyed per answer: every grade plays its own badge, which ends invisible. */}
          {flash !== null && (
            <TrainPointsFlash key={`${position}:${flash.id}`} points={flash.points} pace="blunder-check" />
          )}
        </>
      )}
    >
      <DrillBubble
        state={state}
        persona={persona}
        remainingMs={remainingMs}
        onReady={() => {
          // Bug fix (Phase 282 UAT): the first move was silent. After a reload nothing had
          // unlocked audio yet, and after a wait at this gate the output device was asleep.
          unlockAudio();
          dispatch({ type: 'READY' });
        }}
        onNoThreat={() => submit('no_threat', null)}
      />
    </BlunderCheckStage>
  );
}
