/**
 * useSparringGame: a bot game with the thinking routine on top (Phase 288). Composes `useBotGame`
 * (moves, clocks, bot, snapshot, end of the game) with `useSparringRoutine` (questions, grades,
 * points) and adds the move preview of D5.
 *
 * The board has one drop handler whose meaning depends on the phase: during the threat question
 * it draws the bot's move as an arrow, otherwise it plays or previews the player's own move. An own
 * move while a question is open only shakes the question: both need a real answer (D-61, D-87).
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useBotGame } from '@/hooks/useBotGame';
import type { BotGameSettings, UseBotGameState } from '@/hooks/useBotGame';
import { useSparringRoutine } from '@/hooks/useSparringRoutine';
import type { SparringRoutine } from '@/hooks/useSparringRoutine';
import { INITIAL_ROUTINE, confirmsMove, phaseOf, previewAfterDrop, uciMoves } from '@/lib/sparringRoutine';
import type { MovePreview, RoutinePhase, RoutineState, SparringConfig } from '@/lib/sparringRoutine';
import {
  clearSparringSnapshot,
  sparringSnapshotOwner,
  updateSparringSnapshot,
  writeSparringSnapshot,
} from '@/lib/sparringSnapshot';
import type { ResumableSparringGame } from '@/lib/sparringSnapshot';
import { opponentArrowUci } from '@/lib/threatCheckDrill';
import type { SparringMoveRequest } from '@/types/sparring';

export interface UseSparringGameOptions {
  gameUuid: string;
  settings: BotGameSettings;
  config: SparringConfig;
  ownerKey: string | null;
  resume: ResumableSparringGame | null;
}

/** Draws the eye to the open question: the player tried to move past it (D-61), or it is the first
 * threat question of the game (D-84). */
export interface QuestionNudge {
  isActive: boolean;
  /** Counts up with every such try, so that a repeated one shows again. */
  nonce: number;
}

const NO_NUDGE = { question: '', nonce: 0 };

export interface SparringGameState {
  game: UseBotGameState;
  routine: SparringRoutine;
  phase: RoutinePhase;
  /** The live position is on the board (not scrolled back). */
  isAtLive: boolean;
  /** The move on the board that waits for its confirmation, or null. */
  preview: MovePreview | null;
  confirmMove: () => void;
  takeBack: () => void;
  nudge: QuestionNudge;
  /** The first threat question of the game is open. */
  isFirstQuestion: boolean;
  /** The board's drop and tap-tap handler. */
  handleDrop: (from: string, to: string) => boolean;
  /** Board navigation; a previewed move is taken back first. */
  viewPly: (ply: number) => void;
}

export function useSparringGame({
  gameUuid,
  settings,
  config,
  ownerKey,
  resume,
}: UseSparringGameOptions): SparringGameState {
  // The bot game announces the bot's move to the routine, which is wired after it.
  const announceRef = useRef<((uci: string) => void) | null>(null);
  const onBotMoveChosen = useCallback((uci: string): void => announceRef.current?.(uci), []);
  const game = useBotGame(settings, resume?.game, ownerKey, {
    gameUuid,
    snapshotOwnerKey: sparringSnapshotOwner(ownerKey),
    onBotMoveChosen,
    savesFromStart: true,
  });
  const { moveHistory, outcome, live, activeColor, liveGamePly, viewedPly, attemptMove } = game;

  const moves = useMemo(() => uciMoves(moveHistory), [moveHistory]);
  const isPlayersTurn = live && outcome === null && activeColor === settings.userColor;
  const isOver = outcome !== null;
  const isResumed = resume !== null;
  // Before the routine's own effects, which only update what is there.
  useEffect(() => {
    if (isResumed) return;
    writeSparringSnapshot(ownerKey, { gameUuid, config, routine: INITIAL_ROUTINE, outbox: [] });
  }, [isResumed, ownerKey, gameUuid, config]);
  const onSave = useCallback(
    (saved: { routine: RoutineState; outbox: SparringMoveRequest[] }): void =>
      updateSparringSnapshot(ownerKey, { gameUuid, config, ...saved }),
    [ownerKey, gameUuid, config],
  );
  useEffect(() => {
    if (isOver) clearSparringSnapshot(ownerKey);
  }, [isOver, ownerKey]);

  const routine = useSparringRoutine({
    gameUuid,
    config,
    moves,
    isPlayersTurn,
    playerClockMs: settings.userColor === 'white' ? game.whiteClockMs : game.blackClockMs,
    holdClock: game.holdClock,
    releaseClock: game.releaseClock,
    resume: resume?.sparring ?? null,
    onSave,
  });
  const { onBotMoveChosen: announce, play, answerThreat, noteTakenBack } = routine;
  useEffect(() => {
    announceRef.current = announce;
  }, [announce]);

  // ─── The previewed move (D5) ──────────────────────────────────────────────

  const [preview, setPreview] = useState<MovePreview | null>(null);
  // Dropped with its turn: the clock can end the game under a preview.
  if (preview !== null && !isPlayersTurn) setPreview(null);
  const isAtLive = viewedPly === liveGamePly;
  const phase = isPlayersTurn ? phaseOf(routine.state, preview !== null) : 'idle';
  const confirms = confirmsMove(routine.state, config);

  const commit = useCallback(
    (move: { from: string; to: string; uci: string }): boolean => {
      setPreview(null);
      return play(move.uci, () => attemptMove(move.from, move.to));
    },
    [play, attemptMove],
  );
  const confirmMove = useCallback((): void => {
    if (preview !== null) commit(preview);
  }, [preview, commit]);
  /** Another move on the board under confirmation, or none: the one before it was taken back. */
  const replacePreview = useCallback(
    (next: MovePreview | null): void => {
      if (preview !== null && preview !== next) noteTakenBack(preview.uci);
      setPreview(next);
    },
    [preview, noteTakenBack],
  );
  const takeBack = useCallback((): void => replacePreview(null), [replacePreview]);

  // ─── A move instead of an answer (D-61, D-87) ─────────────────────────────

  const [passedOver, setPassedOver] = useState(NO_NUDGE);
  const question = `${liveGamePly}:${phase}`;
  // Five moves were played without a question, so the next one comes just as fast (D-84).
  const isFirstQuestion = phase === 'threat' && routine.state.hasAnsweredThreat !== true;

  // Scrolled back, `game.position` is an earlier position, and nothing is played from there.
  const { position } = game;
  const handleDrop = useCallback(
    (from: string, to: string): boolean => {
      if (!isAtLive) return false;
      if (phase === 'threat' || phase === 'critical') {
        const arrow = phase === 'threat' ? opponentArrowUci(position, from, to) : null;
        if (arrow !== null) answerThreat({ kind: 'arrow', arrow_uci: arrow });
        else if (previewAfterDrop(position, null, from, to) !== null) {
          setPassedOver(({ nonce }) => ({ question, nonce: nonce + 1 }));
        }
        // Refused either way: the piece stays where it is.
        return false;
      }
      if (phase !== 'move' && phase !== 'confirm') return false;
      const next = previewAfterDrop(position, preview, from, to);
      if (preview !== null || confirms) {
        replacePreview(next);
        return next !== null && next !== preview;
      }
      return next !== null && commit(next);
    },
    [isAtLive, phase, question, position, preview, confirms, answerThreat, commit, replacePreview],
  );

  const { viewPly: gameViewPly } = game;
  const viewPly = useCallback(
    (ply: number): void => {
      replacePreview(null);
      // Or the question would shake again on the way back to the game.
      setPassedOver(NO_NUDGE);
      gameViewPly(ply);
    },
    [gameViewPly, replacePreview],
  );

  return {
    game,
    routine,
    phase,
    isAtLive,
    preview,
    confirmMove,
    takeBack,
    nudge: { isActive: isFirstQuestion || passedOver.question === question, nonce: passedOver.nonce },
    isFirstQuestion,
    handleDrop,
    viewPly,
  };
}
