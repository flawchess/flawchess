/**
 * ThreatCheckTab: the session host of the Threat Check drill, on its own route (Phase 273; a
 * Train mode for everyone since Phase 282 D-21, D-27).
 *
 * The Today card's Start opens the route with `startRequested` set. The host then shows the
 * one-time level step when a level is needed (D-21), Spike's rules before a first session (D-26),
 * and starts or resumes the day's session. It plays the windows in order (each ends on its
 * solution, D-17) and finishes the session for the Score %. The server owns every grade and
 * point; this host only tracks which window is on screen. Finishing schedules the next
 * session's preparation server-side (D-13).
 *
 * A visit without `startRequested` (a reload, a deep link, the browser's Back from Analysis)
 * never starts a session: it resumes the open one, or returns to the Today card when there is
 * none. A day holds one session (D-15), so a Start that answers today's finished session goes
 * straight to its score.
 *
 * A window's solution survives a reload (D-23): a resume opens the solution of the last ended
 * window while the window after it was never started (its Next was never pressed), and a reload
 * in the same tab does so without a click (`threatCheckSolutionMarker.ts`).
 *
 * No Umami event for starting or answering: the session and answer rows record both.
 */

import { useEffect, useMemo, useRef, useState } from 'react';
import type { ReactElement } from 'react';
import { BlunderCheckLevelStep } from '@/components/train/blunder-check/BlunderCheckLevelStep';
import { BlunderCheckStageMessage } from '@/components/train/blunder-check/BlunderCheckStage';
import { ThreatCheckDrill } from '@/components/train/threat-check/ThreatCheckDrill';
import { ThreatCheckEndScreen } from '@/components/train/threat-check/ThreatCheckEndScreen';
import { ThreatCheckSolution } from '@/components/train/threat-check/ThreatCheckSolution';
import { TRAIN_CTA_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { TrainRulesStepper } from '@/components/train/TrainRulesStepper';
import { Button } from '@/components/ui/button';
import { LoadError } from '@/components/ui/load-error';
import {
  MODE_OFF_DETAIL,
  NO_SUPPLY_DETAIL,
  OPEN_WINDOWS_DETAIL,
  WINDOW_OPEN_DETAIL,
  isThreatCheckConflict,
  useThreatCheckSession,
} from '@/hooks/useThreatCheckSession';
import { useTrainGradingEngine } from '@/hooks/useTrainGradingEngine';
import { useWakeLock } from '@/hooks/useWakeLock';
import { useLevelGate, useRulesGate } from '@/hooks/useTrainStartGates';
import type { LevelGate, RulesGate } from '@/hooks/useTrainStartGates';
import type { DrillProgress } from '@/lib/blunderCheckDrill';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import type { Persona } from '@/lib/personas/personaRegistry';
import { unlockAudio } from '@/lib/sounds';
import {
  clearThreatSolutionMarker,
  readThreatSolutionMarker,
  saveThreatSolutionMarker,
  unseenSolutionPosition,
} from '@/lib/threatCheckSolutionMarker';
import type { ThreatSolutionView } from '@/lib/threatCheckSolutionMarker';
import { pickPuzzleHost } from '@/lib/trainBotCopy';
import { MODE_RULES } from '@/lib/trainRules';
import type {
  ThreatCheckSessionResponse,
  ThreatQuestionReport,
  ThreatSessionResult,
  ThreatWindowSolution,
} from '@/types/threatCheck';
import type { BlunderCheckLevel } from '@/types/train';

/** The level preselected on the one-time level step (D-21, as in Blunder Check). */
const DEFAULT_LEVEL: BlunderCheckLevel = 'intermediate';

/**
 * Phase 282 D-18: while the sequences are being prepared the host asks again by itself, this
 * often and at most this many times (three minutes; a preparation takes about half a minute).
 * After that the screen offers Try again. The session it starts waits on its Ready gate, so
 * nothing runs against a player who looked away.
 */
export const SUPPLY_RETRY_MS = 10_000;
export const SUPPLY_MAX_RETRIES = 18;
/**
 * How often one visit of the drill reads its session again because it changed on another device
 * (a size saved there). A server that kept answering the same would otherwise turn the re-read
 * into a loop; past this the failure is shown with its Retry.
 */
export const MAX_SESSION_RESYNCS = 3;

/** Where the wait for the sequences stands: not waiting, asking again by itself, or given up. */
type SupplyWait = 'none' | 'waiting' | 'exhausted';

interface Running {
  sessionId: number;
  windowCount: number;
  position: number;
  points: number;
  view: 'drill' | 'solution';
  solution: ThreatWindowSolution | null;
  solutionFailed: boolean;
  /** What the solution had on screen when its Analyze was clicked (D-31), else null. */
  restoredView: ThreatSolutionView | null;
}

type HostState =
  // Before a session is on screen: the level step, the rules, the start or the resume.
  | { phase: 'opening' }
  | { phase: 'running'; run: Running }
  | { phase: 'finishing'; run: Running; failed: boolean }
  | { phase: 'done'; result: ThreatSessionResult };

/** The run of an opened session, at its first window still to play (past the end when none is). */
function runFor(session: ThreatCheckSessionResponse): Running {
  return {
    sessionId: session.session_id,
    windowCount: session.window_count,
    position: session.current_position ?? session.window_count,
    points: session.session_points,
    view: 'drill',
    solution: null,
    solutionFailed: false,
    restoredView: null,
  };
}

/** The window's host: the bot of the solution a reload reopens (D-23), else a random one. */
function hostFor(hostKey: string | null): Persona {
  const marker = readThreatSolutionMarker();
  if (marker !== null && hostKey === `${marker.sessionId}-${marker.position}`) {
    return PERSONA_REGISTRY[marker.personaId];
  }
  return pickPuzzleHost(true);
}

function progressOf(run: Running): DrillProgress {
  return { position: run.position, windowCount: run.windowCount, total: run.points, landing: null };
}

/** A status line of the opening phase with a Back button, and a Retry where one helps. */
function OpeningNotice({
  children,
  onRetry,
  onExit,
}: {
  children: ReactElement;
  onRetry?: () => void;
  onExit: () => void;
}): ReactElement {
  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-4 py-4" data-testid="threat-check-opening-failed">
      {children}
      {onRetry !== undefined && (
        <Button className={TRAIN_CTA_BUTTON_CLASS} onClick={onRetry} data-testid="threat-check-btn-retry-start">
          Try again
        </Button>
      )}
      <Button
        variant="brand-outline"
        className={TRAIN_CTA_BUTTON_CLASS}
        onClick={onExit}
        data-testid="threat-check-btn-back"
      >
        Back
      </Button>
    </div>
  );
}

interface OpeningViewProps {
  startRequested: boolean;
  levelGate: LevelGate;
  rulesGate: RulesGate;
  /** The start request's failure, null while none. */
  startError: unknown;
  /** No sequences were ready at the last start (D-18). */
  supplyWait: SupplyWait;
  /** The open-session read failed (the resume of a reload or a deep link). */
  openFailed: boolean;
  onRetryStart: () => void;
  onExit: () => void;
}

/**
 * What the host shows before a session is on screen: the level step, the rules, a failure with
 * a way back, or the wait.
 */
function OpeningView(props: OpeningViewProps): ReactElement {
  const { startRequested, levelGate, rulesGate, startError, supplyWait, openFailed, onRetryStart, onExit } = props;
  const waiting = (
    <p className="py-4 text-center text-sm text-muted-foreground" data-testid="threat-check-opening">
      Preparing your Threat Check...
    </p>
  );
  if (!startRequested) {
    if (!openFailed) return waiting;
    return (
      <OpeningNotice onExit={onExit}>
        <LoadError resource="Threat Check" data-testid="threat-check-load-error" />
      </OpeningNotice>
    );
  }
  if (levelGate.loadError !== null) {
    return (
      <OpeningNotice onExit={onExit}>
        <LoadError resource="Threat Check" data-testid="threat-check-load-error" />
      </OpeningNotice>
    );
  }
  if (!levelGate.ready) return waiting;
  if (levelGate.awaitingLevel) {
    return (
      <BlunderCheckLevelStep
        mode="threat_check"
        initialLevel={DEFAULT_LEVEL}
        saving={levelGate.saving}
        error={levelGate.saveFailed}
        onConfirm={levelGate.confirm}
        onBack={onExit}
      />
    );
  }
  if (rulesGate.pending) {
    return (
      <TrainRulesStepper
        rules={MODE_RULES.threat_check}
        doneLabel="Start"
        onDone={rulesGate.acknowledge}
        onBack={onExit}
      />
    );
  }
  // Before the start error: the request is repeated while waiting, and each repeat clears it.
  if (supplyWait === 'waiting') {
    return (
      <OpeningNotice onExit={onExit}>
        <p className="text-sm text-muted-foreground" data-testid="threat-check-no-supply">
          Your sequences are being prepared. This takes a minute or two, and your session starts by itself as soon
          as they are ready.
        </p>
      </OpeningNotice>
    );
  }
  if (supplyWait === 'exhausted') {
    return (
      <OpeningNotice onRetry={onRetryStart} onExit={onExit}>
        <p className="text-sm text-muted-foreground" data-testid="threat-check-no-supply-exhausted">
          Your sequences are not ready yet. Please try again in a few minutes.
        </p>
      </OpeningNotice>
    );
  }
  if (startError === null) return waiting;
  return (
    <OpeningNotice onRetry={onRetryStart} onExit={onExit}>
      <p className="text-sm text-muted-foreground" data-testid="threat-check-start-error">
        Failed to start a session. Something went wrong. Please try again in a moment.
      </p>
    </OpeningNotice>
  );
}

export interface ThreatCheckTabProps {
  onImmersiveChange: (immersive: boolean) => void;
  /** Leave the drill and return to the Today card. */
  onExit: () => void;
  /**
   * The Today card's Start (or a score screen's hand-off) opened the drill in this page visit:
   * start or resume the day's session. False on a reload or a deep link, which only resume.
   */
  startRequested: boolean;
  /** A session was started or resumed from a Start tap (the feature-route step, D-27). */
  onStarted?: () => void;
}

export function ThreatCheckTab({
  onImmersiveChange,
  onExit,
  startRequested,
  onStarted,
}: ThreatCheckTabProps): ReactElement {
  const session = useThreatCheckSession();
  const levelGate = useLevelGate();
  const rulesGate = useRulesGate('threat_check');
  const [state, setState] = useState<HostState>({ phase: 'opening' });
  const [supplyWait, setSupplyWait] = useState<SupplyWait>('none');
  // Starts that found no sequences ready: each one arms the next automatic repeat (D-18).
  const [supplyFailures, setSupplyFailures] = useState(0);
  // Automatic repeats of the start since the last tap.
  const supplyRetries = useRef(0);
  // One grading Worker for the whole session (D-33), as in Blunder Check: it grades the better
  // moves the server cannot and searches Reply's lines on the solution (D-34). None is created before a session is on screen or after its score.
  const gradingEngine = useTrainGradingEngine({ enabled: state.phase === 'running' || state.phase === 'finishing' });
  // Everything but the score takes over the page, from the first paint: the tab bar does not
  // flash between the Start tap and the first window (as in Blunder Check).
  const immersive = state.phase !== 'done';
  // The phone stays awake while the player looks for a threat or reads a solution.
  useWakeLock(state.phase === 'running');
  // A random bot hosts each window, as in Blunder Check: it asks the questions and gives the
  // solution. Drawn here so the drill and the solution of one window share it.
  const hostKey = state.phase === 'running' ? `${state.run.sessionId}-${state.run.position}` : null;
  const persona = useMemo(() => hostFor(hostKey), [hostKey]);
  useEffect(() => {
    onImmersiveChange(immersive);
    return () => onImmersiveChange(false);
  }, [immersive, onImmersiveChange]);

  const finish = (run: Running): void => {
    setState({ phase: 'finishing', run, failed: false });
    session.finish.mutate(run.sessionId, {
      onSuccess: (result) => setState({ phase: 'done', result }),
      onError: (error) => {
        // Bug fix (Phase 282 review): the session was made longer on another device after this
        // one read it, so its last window here is not its last. The finish answered 409 and
        // Retry asked the same again for ever. The session is read again and played on.
        if (isThreatCheckConflict(error, OPEN_WINDOWS_DETAIL)) resync(run);
        else setState({ phase: 'finishing', run, failed: true });
      },
    });
  };

  /**
   * The session changed under the drill (a size saved on another device): read it again and go
   * on from what the server holds, at its next window (the solution on screen before was seen).
   * No open session any more means it was closed in the meantime: its result is shown.
   */
  const resyncs = useRef(0);
  const resync = (run: Running): void => {
    if (resyncs.current >= MAX_SESSION_RESYNCS) {
      setState({ phase: 'finishing', run, failed: true });
      return;
    }
    resyncs.current += 1;
    setState({ phase: 'finishing', run, failed: false });
    void session.openSession.refetch().then((read) => {
      if (read.isError) setState({ phase: 'finishing', run, failed: true });
      else if (read.data != null && read.data.session_id === run.sessionId) enter(read.data, false);
      else finish(run);
    });
  };

  /** Enter an opened session: on the solution still to be seen (D-23, only when `resume`), else
   * on its next window. */
  const enter = (opened: ThreatCheckSessionResponse, resume = true): void => {
    const run = runFor(opened);
    // D-15: today's session is already finished (the card was stale, or a second device played
    // it). A day holds one session, so the Start shows its score; no solution is reopened.
    if (opened.completed) {
      finish(run);
      return;
    }
    const unseen = resume ? unseenSolutionPosition(opened) : null;
    // Bug fix (273 close review, D-23): a resume always went on with the next window, so a
    // reload on a solution lost it, and with it the report button and the Analyze link.
    if (unseen !== null) reopenSolution(run, unseen);
    else if (run.position >= run.windowCount) finish(run);
    else setState({ phase: 'running', run });
  };

  // Bug fix (Phase 282 review): Try again had no guard, so two quick taps (or a tap landing on
  // an automatic repeat) sent two starts and entered the session twice.
  const startInFlight = useRef(false);
  /** Start or resume the day's session. Audio was unlocked in the tap that asked for it: the
   * card's Start, the level step's or the rules' own Start, or Try again. */
  const start = (): void => {
    if (startInFlight.current) return;
    startInFlight.current = true;
    session.startSession.mutate(undefined, {
      onSettled: () => {
        startInFlight.current = false;
      },
      onSuccess: (opened) => {
        setSupplyWait('none');
        onStarted?.();
        enter(opened);
      },
      onError: (error) => {
        // The mode was switched off elsewhere (D-16): the card was stale, go back to it.
        if (isThreatCheckConflict(error, MODE_OFF_DETAIL)) onExit();
        else if (isThreatCheckConflict(error, NO_SUPPLY_DETAIL)) {
          // D-18: the start has scheduled the preparation; ask again until it is ready.
          setSupplyWait(supplyRetries.current < SUPPLY_MAX_RETRIES ? 'waiting' : 'exhausted');
          setSupplyFailures((count) => count + 1);
        } else setSupplyWait('none');
      },
    });
  };

  /** A solution entered without its drill: the marker names its host, else one is drawn. */
  const reopenSolution = (run: Running, position: number): void =>
    loadSolution({ ...run, position }, hostFor(`${run.sessionId}-${position}`));

  // Bug fix (Phase 282 review): the host was drawn again here, so the marker named another bot
  // than the one on screen and a reload on the solution changed it. `host` is the drill's own.
  const loadSolution = (entered: Running, host: Persona): void => {
    const { sessionId, position } = entered;
    // Back from Analyze (D-31): the marker of this very solution also says what was on screen.
    const marker = readThreatSolutionMarker();
    const restoredView =
      marker?.sessionId === sessionId && marker.position === position ? (marker.view ?? null) : null;
    const run: Running = { ...entered, restoredView };
    setState({ phase: 'running', run: { ...run, view: 'solution', solution: null, solutionFailed: false } });
    saveThreatSolutionMarker({ sessionId, position, personaId: host.id, view: restoredView ?? undefined });
    session.solution.mutate(
      { sessionId: run.sessionId, position: run.position },
      {
        onSuccess: (solution) =>
          setState({ phase: 'running', run: { ...run, view: 'solution', solution, solutionFailed: false } }),
        onError: (error) => {
          // Bug fix (Phase 282, D-35 review): Threat Check switched off on another device during
          // the better move keeps the solution back (a Start today opens the session again), and
          // Retry asked for it again for ever. The session is read again: closed, it ends on its
          // score; still open, the window is played on.
          if (isThreatCheckConflict(error, WINDOW_OPEN_DETAIL)) {
            clearThreatSolutionMarker();
            resync(run);
          } else {
            setState({ phase: 'running', run: { ...run, view: 'solution', solution: null, solutionFailed: true } });
          }
        },
      },
    );
  };

  // Phase 282 D-08: the report is stored on the server and mirrored into the solution on screen,
  // so the button reads "Reported" without a reload.
  const sendReport = async (run: Running, questionIdx: number, report: ThreatQuestionReport): Promise<void> => {
    await session.report.mutateAsync({
      sessionId: run.sessionId,
      position: run.position,
      body: { question_idx: questionIdx, ...report },
    });
    setState((prev) => {
      if (prev.phase !== 'running' || prev.run.solution === null) return prev;
      if (prev.run.sessionId !== run.sessionId || prev.run.position !== run.position) return prev;
      const questions = prev.run.solution.questions.map((q) =>
        q.question_idx === questionIdx ? { ...q, report } : q,
      );
      return { phase: 'running', run: { ...prev.run, solution: { ...prev.run.solution, questions } } };
    });
  };

  const next = (run: Running): void => {
    clearThreatSolutionMarker();
    // A reopened solution (D-23) was entered without a tap: the next window's sounds need this one.
    unlockAudio();
    const position = run.position + 1;
    if (position >= run.windowCount) finish(run);
    else setState({ phase: 'running', run: { ...run, position, view: 'drill', solution: null } });
  };

  // The opening, once per mount. With a Start request: start or resume as soon as the level
  // step and the rules are out of the way. Without one (a reload, a deep link, Back from
  // Analysis): resume the open session, which also reopens a solution still to be seen (D-23),
  // or return to the Today card. A mere visit never creates a session.
  const opened = useRef(false);
  const openData = session.openSession.data;
  // `isFetching`, not `isPending`: the read is repeated on every mount (see the hook).
  const openSettled = !session.openSession.isFetching && !session.openSession.isError;
  const gatesClear = levelGate.ready && levelGate.loadError === null && !levelGate.awaitingLevel && !rulesGate.pending;
  useEffect(() => {
    if (opened.current) return;
    if (startRequested) {
      if (!gatesClear) return;
      opened.current = true;
      start();
      return;
    }
    if (!openSettled) return;
    opened.current = true;
    const marker = readThreatSolutionMarker();
    // A marker of another session (or of a solution already left) is stale: drop it.
    const markerFits =
      marker !== null &&
      openData != null &&
      openData.session_id === marker.sessionId &&
      unseenSolutionPosition(openData) === marker.position;
    if (!markerFits) clearThreatSolutionMarker();
    if (openData == null) onExit();
    else if (!openData.completed) enter(openData);
    // The last window completes the session, so its solution is told from a finished session by
    // the marker alone (D-23). Without one the score was seen, or the tab was closed.
    else if (markerFits) reopenSolution(runFor(openData), marker.position);
    else onExit();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once, when the gates or the open session have settled; `start`, `enter` and `onExit` are fresh closures every render.
  }, [startRequested, gatesClear, openSettled, openData]);

  // D-18: the session starts by itself when the sequences are ready. One timer per failed start,
  // so a repeat still on its way never has a second one sent after it.
  useEffect(() => {
    if (supplyWait !== 'waiting') return undefined;
    const timer = window.setTimeout(() => {
      supplyRetries.current += 1;
      start();
    }, SUPPLY_RETRY_MS);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one timer per failed start; `start` is a fresh closure every render.
  }, [supplyWait, supplyFailures]);

  if (state.phase === 'opening') {
    return (
      <OpeningView
        startRequested={startRequested}
        levelGate={levelGate}
        rulesGate={rulesGate}
        startError={session.startSession.error}
        supplyWait={supplyWait}
        openFailed={session.openSession.isError}
        onRetryStart={() => {
          // The move sounds play from timers, not from a tap: unlock audio in this one.
          unlockAudio();
          // A tap starts a new round of automatic repeats.
          supplyRetries.current = 0;
          start();
        }}
        onExit={onExit}
      />
    );
  }
  if (state.phase === 'done') return <ThreatCheckEndScreen result={state.result} onDone={onExit} />;
  if (state.phase === 'finishing') {
    const { run } = state;
    return (
      <BlunderCheckStageMessage progress={progressOf(run)}>
        <p className="text-sm text-muted-foreground" data-testid="threat-check-finishing">
          {state.failed ? 'Failed to finish the session. Something went wrong.' : 'Scoring the session…'}
        </p>
        {state.failed && (
          <Button variant="brand-outline" onClick={() => finish(run)} data-testid="threat-check-btn-retry-finish">
            Retry
          </Button>
        )}
      </BlunderCheckStageMessage>
    );
  }

  const { run } = state;
  if (run.view === 'drill') {
    return (
      <ThreatCheckDrill
        key={`${run.sessionId}-${run.position}`}
        sessionId={run.sessionId}
        position={run.position}
        session={session}
        engine={gradingEngine}
        persona={persona}
        progress={progressOf(run)}
        onPoints={(points) =>
          setState((prev) => (prev.phase === 'running' ? { phase: 'running', run: { ...prev.run, points } } : prev))
        }
        // Bug fix (Phase 282 review): written with the last grade, not with the solution a second
        // later. The session is completed by then, so a reload in between lost the solution.
        onOver={() =>
          saveThreatSolutionMarker({ sessionId: run.sessionId, position: run.position, personaId: persona.id })
        }
        onEnded={() => loadSolution(run, persona)}
        onSessionClosed={() => finish(run)}
        onSessionChanged={() => resync(run)}
      />
    );
  }
  if (run.solution === null) {
    return (
      <BlunderCheckStageMessage progress={progressOf(run)}>
        <p className="text-sm text-muted-foreground" data-testid="threat-check-solution-loading">
          {run.solutionFailed ? 'Failed to load the solution. Something went wrong.' : 'Loading the solution…'}
        </p>
        {run.solutionFailed && (
          <Button variant="brand-outline" onClick={() => loadSolution(run, persona)} data-testid="threat-check-btn-retry-solution">
            Retry
          </Button>
        )}
      </BlunderCheckStageMessage>
    );
  }
  return (
    <ThreatCheckSolution
      key={`${run.sessionId}-${run.position}-solution`}
      solution={run.solution}
      persona={persona}
      progress={progressOf(run)}
      engine={gradingEngine}
      onNext={() => next(run)}
      restoredView={run.restoredView}
      onAnalyze={(view) =>
        saveThreatSolutionMarker({
          sessionId: run.sessionId,
          position: run.position,
          personaId: persona.id,
          view,
        })
      }
      onReport={(questionIdx, report) => sendReport(run, questionIdx, report)}
    />
  );
}
