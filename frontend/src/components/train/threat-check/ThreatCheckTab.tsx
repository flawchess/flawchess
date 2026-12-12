/**
 * ThreatCheckTab: the session host of the beta-only Threat Check tab (Phase 273, D-15).
 *
 * Start (or resume) a session, play its windows in order (each ends on its solution, D-17), then
 * finish it for the Score %. The server owns every grade and point; this host only tracks which
 * window is on screen. Finishing schedules the next session's preparation server-side (D-13).
 *
 * A window's solution survives a reload (Phase 282 D-23): a resume opens the solution of the last
 * ended window while the window after it was never started (its Next was never pressed), and a
 * reload in the same tab does so without a click (`threatCheckSolutionMarker.ts`).
 *
 * No Umami event for starting or answering: the session and answer rows record both.
 */

import { useEffect, useMemo, useRef, useState } from 'react';
import type { ReactElement } from 'react';
import axios from 'axios';
import { BlunderCheckStageMessage } from '@/components/train/blunder-check/BlunderCheckStage';
import { ThreatCheckDrill } from '@/components/train/threat-check/ThreatCheckDrill';
import { ThreatCheckEndScreen } from '@/components/train/threat-check/ThreatCheckEndScreen';
import { ThreatCheckSolution } from '@/components/train/threat-check/ThreatCheckSolution';
import { TRAIN_CTA_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { Button } from '@/components/ui/button';
import {
  NO_THREAT_POINTS,
  QUESTION_SECONDS,
  SMALLER_THREAT_POINTS,
  THREAT_POINTS,
} from '@/generated/threatCheck';
import { NO_SUPPLY_DETAIL, useThreatCheckSession } from '@/hooks/useThreatCheckSession';
import type { ThreatCheckSession } from '@/hooks/useThreatCheckSession';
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
import { pickPuzzleHost } from '@/lib/trainBotCopy';
import type {
  ThreatCheckSessionResponse,
  ThreatQuestionReport,
  ThreatSessionResult,
  ThreatWindowSolution,
} from '@/types/threatCheck';

const HTTP_CONFLICT = 409;

interface Running {
  sessionId: number;
  windowCount: number;
  position: number;
  points: number;
  view: 'drill' | 'solution';
  solution: ThreatWindowSolution | null;
  solutionFailed: boolean;
}

type HostState =
  | { phase: 'start' }
  | { phase: 'running'; run: Running }
  | { phase: 'finishing'; run: Running; failed: boolean }
  | { phase: 'done'; result: ThreatSessionResult };

function isNoSupply(error: unknown): boolean {
  if (!axios.isAxiosError(error) || error.response?.status !== HTTP_CONFLICT) return false;
  const data = error.response.data as { detail?: unknown } | undefined;
  return data?.detail === NO_SUPPLY_DETAIL;
}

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

function StartCard({
  session,
  onStart,
}: {
  session: ThreatCheckSession;
  onStart: () => void;
}): ReactElement {
  const { openSession, startSession } = session;
  const resumable = openSession.data != null;
  const noSupply = startSession.isError && isNoSupply(startSession.error);
  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-4 py-4" data-testid="threat-check-start">
      <h2 className="text-lg font-semibold">Threat Check</h2>
      <p className="text-sm">
        Spot what your opponent threatens. After each opponent move you have {QUESTION_SECONDS} seconds: draw
        their biggest threat as an arrow, or press No threat. The biggest threat scores {THREAT_POINTS} points,
        a smaller one {SMALLER_THREAT_POINTS}, a correct No threat {NO_THREAT_POINTS}. A wrong answer ends the
        sequence and shows the solution.
      </p>
      <p className="text-sm text-muted-foreground">Beta: positions come from your games and from similar players.</p>
      {openSession.isError && (
        <p className="text-sm text-muted-foreground" data-testid="threat-check-load-error">
          Failed to load Threat Check. Something went wrong. Please try again in a moment.
        </p>
      )}
      {noSupply && (
        <p className="text-sm text-muted-foreground" data-testid="threat-check-no-supply">
          No positions are ready yet. They are being prepared, please try again in a few minutes.
        </p>
      )}
      {startSession.isError && !noSupply && (
        <p className="text-sm text-muted-foreground" data-testid="threat-check-start-error">
          Failed to start a session. Something went wrong. Please try again in a moment.
        </p>
      )}
      <Button
        className={TRAIN_CTA_BUTTON_CLASS}
        onClick={onStart}
        disabled={openSession.isPending || startSession.isPending}
        data-testid="threat-check-btn-start"
      >
        {resumable ? 'Resume' : 'Start'}
      </Button>
    </div>
  );
}

export function ThreatCheckTab({
  onImmersiveChange,
}: {
  onImmersiveChange: (immersive: boolean) => void;
}): ReactElement {
  const session = useThreatCheckSession();
  const [state, setState] = useState<HostState>({ phase: 'start' });
  const immersive = state.phase === 'running' || state.phase === 'finishing';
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
      onError: () => setState({ phase: 'finishing', run, failed: true }),
    });
  };

  /** Enter an opened session: on the solution still to be seen (D-23), else on its next window. */
  const enter = (opened: ThreatCheckSessionResponse): void => {
    const run = runFor(opened);
    const unseen = unseenSolutionPosition(opened);
    // Bug fix (273 close review, D-23): a resume always went on with the next window, so a
    // reload on a solution lost it, and with it the report button and the Analyze link.
    if (unseen !== null) loadSolution({ ...run, position: unseen });
    else if (run.position >= run.windowCount) finish(run);
    else setState({ phase: 'running', run });
  };

  const start = (): void => {
    // The move sounds play from timers, not from a tap: unlock audio in this one.
    unlockAudio();
    session.startSession.mutate(undefined, {
      onSuccess: enter,
      // Bug fix (273 close UAT): "Play another session" right after a finish answers 409 while
      // the next session is still being prepared (about a minute, D-13). The end screen shows no
      // start error, so the button looked dead. The start card does: it has the "being prepared"
      // and the failure lines.
      onError: () => setState({ phase: 'start' }),
    });
  };

  const loadSolution = (run: Running): void => {
    setState({ phase: 'running', run: { ...run, view: 'solution', solution: null, solutionFailed: false } });
    // The host is drawn per window, and this window's is the one in the marker after a reload.
    const host = hostFor(`${run.sessionId}-${run.position}`);
    saveThreatSolutionMarker({ sessionId: run.sessionId, position: run.position, personaId: host.id });
    session.solution.mutate(
      { sessionId: run.sessionId, position: run.position },
      {
        onSuccess: (solution) =>
          setState({ phase: 'running', run: { ...run, view: 'solution', solution, solutionFailed: false } }),
        onError: () =>
          setState({ phase: 'running', run: { ...run, view: 'solution', solution: null, solutionFailed: true } }),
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

  // D-23: a reload on a solution reopens it without a click, when the marker still names the
  // solution the open session would resume onto. Anything else drops the marker.
  const [marker] = useState(readThreatSolutionMarker);
  const reopened = useRef(false);
  const openData = session.openSession.data;
  const openSettled = !session.openSession.isPending;
  useEffect(() => {
    if (marker === null || reopened.current || !openSettled) return;
    reopened.current = true;
    const matches =
      openData != null &&
      openData.session_id === marker.sessionId &&
      unseenSolutionPosition(openData) === marker.position;
    if (matches) enter(openData);
    else clearThreatSolutionMarker();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once, when the open session has loaded; `enter` is a fresh closure every render.
  }, [marker, openData, openSettled]);

  if (state.phase === 'start') return <StartCard session={session} onStart={start} />;
  if (state.phase === 'done') {
    return <ThreatCheckEndScreen result={state.result} onAgain={start} againPending={session.startSession.isPending} />;
  }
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
        persona={persona}
        progress={progressOf(run)}
        onPoints={(points) =>
          setState((prev) => (prev.phase === 'running' ? { phase: 'running', run: { ...prev.run, points } } : prev))
        }
        onEnded={() => loadSolution(run)}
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
          <Button variant="brand-outline" onClick={() => loadSolution(run)} data-testid="threat-check-btn-retry-solution">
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
      onNext={() => next(run)}
      onReport={(questionIdx, report) => sendReport(run, questionIdx, report)}
    />
  );
}
