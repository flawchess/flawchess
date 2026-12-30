/**
 * SparringGame: the game screen of Sparring (Phase 288): the bot game's own layout with the coach's
 * panel in place of the bot's bubble, the points in the row above the board, and one board whose meaning
 * follows the routine (draw the threat, then preview and confirm the move).
 *
 * The opponent itself asks the questions (D-57). Its usual chat lines stay out of the game, since
 * the questions need their place: a draw offer shows while no question is open, and the parting
 * line is in the result dialog.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactElement } from 'react';
import { BoardControls } from '@/components/board/BoardControls';
import { ChessBoard } from '@/components/board/ChessBoard';
import type { BoardArrow } from '@/components/board/ChessBoard';
import { BotDrawOfferActions } from '@/components/bots/BotDrawOfferActions';
import { BotGameDesktopLayout } from '@/components/bots/BotGameDesktopLayout';
import { BotGameMobileLayout } from '@/components/bots/BotGameMobileLayout';
import { EngineReadyGate } from '@/components/bots/EngineReadyGate';
import { GameControls } from '@/components/bots/GameControls';
import { MoveListPanel } from '@/components/bots/MoveListPanel';
import { ResumeGate } from '@/components/bots/ResumeGate';
import { TrainPointsFlash, TrainSessionScore } from '@/components/train/TrainPointsFlash';
import { SparringCoach } from '@/components/train/sparring/SparringCoach';
import { BeltDialog } from '@/components/train/sparring/belts/BeltDialog';
import { SparringResultDialog } from '@/components/train/sparring/SparringResultDialog';
import {
  THREAT_RESULT_SOUND,
  THREAT_TONE_COLOR,
  threatArrow,
} from '@/components/train/threat-check/threatResultStyle';
import { Button } from '@/components/ui/button';
import type { BotGameSettings } from '@/hooks/useBotGame';
import { useBotGameBoardSize } from '@/hooks/useBotGameBoardSize';
import { useFinishedSparringGame } from '@/hooks/useFinishedSparringGame';
import { useIsDesktop, useIsTrainSideLayout } from '@/hooks/useIsDesktop';
import { useResultDialogHold } from '@/hooks/useResultDialogHold';
import { useResultStage } from '@/hooks/useResultStage';
import { useCelebrateBelts } from '@/hooks/useSparringBelts';
import { useSparringGame } from '@/hooks/useSparringGame';
import type { SparringGameState } from '@/hooks/useSparringGame';
import { useWakeLock } from '@/hooks/useWakeLock';
import { trackFeature } from '@/lib/analytics';
import { isHumanWin } from '@/lib/botGameEnd';
import { engineGateRequired } from '@/lib/engine/engineAssetProgress';
import { botGameEnd, withGameEndMarkers } from '@/lib/gameEnd';
import { usePublishMobileBoardControls } from '@/lib/mobileBoardControls';
import { personaFor } from '@/lib/personas/personaRegistry';
import type { Persona } from '@/lib/personas/personaRegistry';
import { useThemedPersona } from '@/lib/personas/themedPersona';
import { useMarkPlayActive } from '@/lib/playActive';
import { playSound, unlockAudio } from '@/lib/sounds';
import type { SoundEvent } from '@/lib/sounds';
import { FIRST_QUESTION_NOTE, moveTone, noteCopy, promptCopy } from '@/lib/sparringCopy';
import type { RoutineGain, RoutineNote, RoutineTurn, SparringConfig } from '@/lib/sparringRoutine';
import { SPARRING_CHECKS, activeChecks } from '@/lib/sparringSetupSettings';
import type { ResumableSparringGame } from '@/lib/sparringSnapshot';
import { THREAT_CHECK_ARROW_PENDING } from '@/lib/theme';
import { resultTone } from '@/lib/threatCheckDrill';

/** The coach's buttons: touch height on the phone frame, compact on desktop. */
const COACH_BUTTON_CLASS = 'h-11 flex-1 px-2 lg:h-9';

const DISCARD_NOTE = 'It has used one of your Sparring games today.';
const LEAVE_LABEL = 'Back to Train';

/** The badge's flight into the score (`POINTS_FLIGHT_MS`) and the score's pop when it lands. */
const GAIN_ON_SCREEN_MS = 1_500;

/** The sound of a result. A safe move has none: it comes with almost every move. */
function noteSound(note: RoutineNote): SoundEvent | null {
  switch (note.kind) {
    case 'threat':
      return THREAT_RESULT_SOUND[note.feedback.result];
    case 'unscored':
      return null;
    case 'move': {
      const tone = moveTone(note.critical, note.move);
      if (tone === 'wrong') return 'game-loss';
      if (note.critical === null) return null;
      return tone === 'partial' ? 'score-partial' : 'score-full';
    }
  }
}

/**
 * The gain while its badge is on screen, then null. Bug fix (review): the last gain stayed, and turning
 * the device mounts the badge and the score anew, which played it again, coins included. Turned while the
 * badge is on screen, the score shows the new points at once.
 */
function useLiveGain(gain: RoutineGain | null, isSideLayout: boolean): RoutineGain | null {
  const [endedId, setEndedId] = useState<string | null>(null);
  const [layout, setLayout] = useState(isSideLayout);
  const id = gain?.id ?? null;
  // While rendering, not in an effect: the new layout must never be mounted with the old gain.
  if (layout !== isSideLayout) {
    setLayout(isSideLayout);
    setEndedId(id);
  }
  useEffect(() => {
    if (id === null) return;
    const timer = setTimeout(() => setEndedId(id), GAIN_ON_SCREEN_MS);
    return () => clearTimeout(timer);
  }, [id]);
  return id === endedId ? null : gain;
}

/** Plays each new result once; one restored with a resumed game is old. */
function useNoteSound(note: RoutineNote | null): void {
  const playedRef = useRef(note);
  useEffect(() => {
    if (playedRef.current === note) return;
    playedRef.current = note;
    const sound = note === null ? null : noteSound(note);
    if (sound !== null) playSound(sound);
  }, [note]);
}

/** The arrow the player drew at this turn: in the colour of its grade once there is one. */
function answerArrows(turn: RoutineTurn | null): BoardArrow[] {
  if (turn?.answer?.kind !== 'arrow') return [];
  const color =
    turn.threat === null
      ? THREAT_CHECK_ARROW_PENDING
      : THREAT_TONE_COLOR[resultTone(turn.threat.result)];
  return threatArrow(turn.answer.arrow_uci, color);
}

/** The coach's panel for the current phase. */
function CoachPanel({
  sparring,
  persona,
}: {
  sparring: SparringGameState;
  persona: Persona | null;
}): ReactElement {
  const { game, routine, phase, preview, isAtLive, nudge, isFirstQuestion } = sparring;
  const { state } = routine;
  if (game.outcome !== null) return <SparringCoach persona={persona} prompt="Game over." />;
  if (!isAtLive) {
    return (
      <SparringCoach
        persona={persona}
        prompt="An earlier position."
        actions={
          <Button className={COACH_BUTTON_CLASS} onClick={game.returnToLive} data-testid="sparring-btn-return">
            Back to the game
          </Button>
        }
      />
    );
  }
  const notes = state.note === null ? [] : noteCopy(state.note);
  if (phase === 'move' && game.botDrawOfferPending) {
    return (
      <SparringCoach
        persona={persona}
        prompt="I offer a draw."
        notes={notes}
        actions={
          <BotDrawOfferActions offerLive onAccept={game.acceptBotDraw} onDecline={game.declineBotDraw} />
        }
      />
    );
  }
  return (
    <SparringCoach
      persona={persona}
      prompt={promptCopy(state, phase, preview?.san ?? null)}
      notes={isFirstQuestion ? [FIRST_QUESTION_NOTE] : notes}
      actions={phaseActions(sparring)}
      // A cross in front of "Is Nf3 safe?" reads as the answer to it. The buttons explain themselves.
      shortRow={phase === 'confirm' && state.note?.kind === 'threat' ? 'notes' : 'prompt'}
      nudge={nudge}
    />
  );
}

function phaseActions({ phase, routine, confirmMove, takeBack }: SparringGameState): ReactElement | undefined {
  switch (phase) {
    case 'threat':
      return (
        <Button
          variant="brand-outline"
          className={COACH_BUTTON_CLASS}
          onClick={() => routine.answerThreat({ kind: 'none' })}
          data-testid="sparring-btn-no-threat"
        >
          No threat
        </Button>
      );
    case 'critical':
      return (
        <>
          <Button
            variant="brand-outline"
            className={COACH_BUTTON_CLASS}
            onClick={() => routine.guessCritical(true)}
            data-testid="sparring-btn-one-critical"
          >
            One critical
          </Button>
          <Button
            variant="brand-outline"
            className={COACH_BUTTON_CLASS}
            onClick={() => routine.guessCritical(false)}
            data-testid="sparring-btn-several"
          >
            Several
          </Button>
        </>
      );
    case 'confirm':
      return (
        <>
          <Button
            variant="brand-outline"
            className={COACH_BUTTON_CLASS}
            onClick={() => {
              takeBack();
              trackFeature('action', { target: 'sparring-take-back' });
            }}
            data-testid="sparring-btn-take-back"
          >
            Take back
          </Button>
          <Button className={COACH_BUTTON_CLASS} onClick={confirmMove} data-testid="sparring-btn-confirm">
            Play it
          </Button>
        </>
      );
    case 'idle':
    case 'waiting':
    case 'move':
      return undefined;
  }
}

export interface SparringGameProps {
  gameUuid: string;
  settings: BotGameSettings;
  config: SparringConfig;
  ownerKey: string | null;
  resume: ResumableSparringGame | null;
  playerName: string;
  /** The rating the leaderboards compare the bot with, or null. */
  playerRating: number | null;
  /** The player has imported games. */
  hasGames: boolean;
  /** Leaves the running game; it can be resumed. */
  onLeave: () => void;
  /** Gives up a game found on this device, unfinished. */
  onDiscard: () => void;
  /** From the result dialog: back to Today, or to the next game's setup. */
  onDone: () => void;
  onPlayAgain: () => void;
}

export function SparringGame({
  gameUuid,
  settings,
  config,
  ownerKey,
  resume,
  playerName,
  playerRating,
  hasGames,
  onLeave,
  onDiscard,
  onDone,
  onPlayAgain,
}: SparringGameProps): ReactElement {
  const sparring = useSparringGame({ gameUuid, settings, config, ownerKey, resume });
  const { game, routine, phase, preview, isAtLive, viewPly, handleDrop } = sparring;
  const { state } = routine;
  // A game left during the first download has no engines yet: its clock must not start without them.
  const [needsEngines] = useState(engineGateRequired);
  const persona = useThemedPersona(personaFor(settings) ?? null);
  const finished = useFinishedSparringGame(game, settings, ownerKey, routine.settled);
  const isResultHeld = useResultDialogHold(game.outcome, settings.userColor);
  const { stage, belt, closeBelt } = useResultStage({
    isOver: game.outcome !== null,
    isHeld: isResultHeld,
    mayEarnBelt: isHumanWin(game.outcome, settings.userColor) && activeChecks(config) === SPARRING_CHECKS.length,
    score: finished.score,
  });
  const celebrate = useCelebrateBelts();
  useMarkPlayActive();
  // Bug fix: a long think without a touch let the phone lock its screen in the middle of a question.
  // Only while the game runs: not at the resume gate, and not under the result dialog.
  useWakeLock(game.live && game.outcome === null);
  useNoteSound(state.note);

  const isDesktop = useIsDesktop();
  const isSideLayout = useIsTrainSideLayout();
  const pageRef = useRef<HTMLDivElement>(null);
  const boardRef = useRef<HTMLDivElement>(null);
  const { boardPx, resize } = useBotGameBoardSize(pageRef, boardRef);

  // iOS and mobile Chrome allow sound only after a tap.
  const hasUnlockedAudioRef = useRef(false);
  const handleFirstInteraction = useCallback((): void => {
    if (hasUnlockedAudioRef.current) return;
    hasUnlockedAudioRef.current = true;
    unlockAudio();
  }, []);

  const [flipped, setFlipped] = useState(settings.userColor === 'black');
  const handleFlip = useCallback((): void => setFlipped((f) => !f), []);
  const { viewedPly, liveGamePly } = game;
  const handleBack = useCallback((): void => viewPly(Math.max(0, viewedPly - 1)), [viewPly, viewedPly]);
  const handleForward = useCallback(
    (): void => viewPly(Math.min(liveGamePly, viewedPly + 1)),
    [viewPly, viewedPly, liveGamePly],
  );
  const handleReset = useCallback((): void => viewPly(0), [viewPly]);
  const canGoBack = viewedPly > 0;
  const canGoForward = viewedPly < liveGamePly;
  usePublishMobileBoardControls(
    isDesktop
      ? null
      : {
          onResign: game.resign,
          onBack: handleBack,
          onForward: handleForward,
          onFlip: handleFlip,
          onLeave,
          leaveLabel: LEAVE_LABEL,
          canGoBack,
          canGoForward,
        },
  );

  const position = preview?.fen ?? game.position;
  const arrows = useMemo(
    () => (isAtLive && preview === null ? answerArrows(state.turn) : []),
    [isAtLive, preview, state.turn],
  );
  const gain = useLiveGain(state.gain, isSideLayout);
  const board = (
    <div ref={boardRef} className="relative w-full" data-phase={phase} data-testid="sparring-board">
      <ChessBoard
        position={position}
        onPieceDrop={handleDrop}
        selectionKey={phase}
        flipped={flipped}
        lastMove={preview ?? game.lastMove}
        arrows={arrows}
        squareMarkers={withGameEndMarkers([], game.position, isAtLive ? botGameEnd(game.outcome) : null)}
        maxWidth={boardPx}
        resize={resize}
      />
      {gain !== null && <TrainPointsFlash key={gain.id} points={gain.points} pace="blunder-check" />}
    </div>
  );
  const pointsBadge = config.liveFeedback ? (
    <TrainSessionScore
      score={state.points.scored}
      landing={gain !== null && gain.points > 0 ? gain : null}
      pace="blunder-check"
    />
  ) : undefined;
  const coach = <CoachPanel sparring={sparring} persona={persona} />;
  const rows = {
    persona,
    playerName,
    playerRating,
    userColor: settings.userColor,
    activeColor: game.activeColor,
    whiteClockMs: game.whiteClockMs,
    blackClockMs: game.blackClockMs,
    flipped,
    fen: position,
    board,
    boardPx,
    bubble: coach,
    topBadge: pointsBadge,
  };

  return (
    <div
      ref={pageRef}
      data-testid="sparring-game"
      onPointerDown={handleFirstInteraction}
      // The bots page's own frame, see the comment there.
      className="mx-auto flex max-w-5xl flex-col gap-4 px-2 pt-safe-offset-2 pb-safe-offset-5 lg:max-w-7xl lg:py-4"
    >
      {isSideLayout ? (
        <BotGameDesktopLayout
          {...rows}
          botLine={null}
          drawOfferLive={false}
          onAcceptDraw={game.acceptBotDraw}
          onDeclineDraw={game.declineBotDraw}
          moveList={
            <MoveListPanel
              moveHistory={game.moveHistory}
              liveGamePly={liveGamePly}
              viewedPly={viewedPly}
              onViewPly={viewPly}
              onReturnToLive={game.returnToLive}
              fillHeight
            />
          }
          inPageControls={
            isDesktop
              ? {
                  boardControls: (
                    <BoardControls
                      onBack={handleBack}
                      onForward={handleForward}
                      onReset={handleReset}
                      onFlip={handleFlip}
                      canGoBack={canGoBack}
                      canGoForward={canGoForward}
                      size="tile"
                    />
                  ),
                  resign: <GameControls onResignConfirmed={game.resign} />,
                }
              : null
          }
        />
      ) : (
        <BotGameMobileLayout {...rows} />
      )}

      {!game.live &&
        (resume !== null && !needsEngines ? (
          <ResumeGate
            snapshot={resume.game}
            plyCount={liveGamePly}
            onResume={game.confirmLive}
            onDiscard={onDiscard}
            discardNote={DISCARD_NOTE}
          />
        ) : (
          <EngineReadyGate surface="bots" onStart={game.confirmLive} onRetry={game.retryEngineWarm} />
        ))}

      {belt !== null && (
        <BeltDialog
          open={stage === 'belt'}
          belts={[belt]}
          onClose={() => {
            closeBelt();
            celebrate.mutate([{ rung: belt.rung, belt: belt.belt }]);
          }}
        />
      )}
      {game.outcome !== null && (
        <SparringResultDialog
          open={stage === 'result'}
          outcome={game.outcome}
          userColor={settings.userColor}
          persona={persona}
          botLine={game.botLine}
          score={finished.score}
          livePoints={config.liveFeedback ? state.points : null}
          hasGames={hasGames}
          analyzeBusy={finished.analyzeBusy}
          onAnalyze={finished.analyze}
          onDone={onDone}
          onPlayAgain={onPlayAgain}
        />
      )}
    </div>
  );
}
