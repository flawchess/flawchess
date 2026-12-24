/**
 * useSparringGame: a bot game with the thinking routine on top (Phase 288). Composes `useBotGame`
 * (moves, clocks, bot, snapshot, end of the game) with `useSparringRoutine` (questions, grades,
 * points) and adds the move preview of D5.
 *
 * The board has one drop handler whose meaning depends on the phase: during the threat question
 * it draws the bot's move as an arrow, otherwise it plays or previews the player's own move.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useBotGame } from '@/hooks/useBotGame';
import type { BotGameSettings, UseBotGameState } from '@/hooks/useBotGame';
import { useSparringRoutine } from '@/hooks/useSparringRoutine';
import type { SparringRoutine } from '@/hooks/useSparringRoutine';
import { INITIAL_ROUTINE, hasRoutine, phaseOf, previewAfterDrop, uciMoves } from '@/lib/sparringRoutine';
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
    holdClock: game.holdClock,
    releaseClock: game.releaseClock,
    resume: resume?.sparring ?? null,
    onSave,
  });
  const { onBotMoveChosen: announce, play, answerThreat } = routine;
  useEffect(() => {
    announceRef.current = announce;
  }, [announce]);

  // ─── The previewed move (D5) ──────────────────────────────────────────────

  const [preview, setPreview] = useState<MovePreview | null>(null);
  // Dropped with its turn: the clock can end the game under a preview.
  if (preview !== null && !isPlayersTurn) setPreview(null);
  const isAtLive = viewedPly === liveGamePly;
  const phase = isPlayersTurn ? phaseOf(routine.state, preview !== null) : 'idle';
  const confirms = config.blunder && hasRoutine(routine.state);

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
  const takeBack = useCallback((): void => setPreview(null), []);

  // Scrolled back, `game.position` is an earlier position, and nothing is played from there.
  const { position } = game;
  const handleDrop = useCallback(
    (from: string, to: string): boolean => {
      if (!isAtLive) return false;
      if (phase === 'threat') {
        const arrow = opponentArrowUci(position, from, to);
        if (arrow !== null) answerThreat({ kind: 'arrow', arrow_uci: arrow });
        // Refused either way: the piece stays where it is.
        return false;
      }
      if (phase !== 'move' && phase !== 'confirm') return false;
      const next = previewAfterDrop(position, preview, from, to);
      if (preview !== null || confirms) {
        setPreview(next);
        return next !== null && next !== preview;
      }
      return next !== null && commit(next);
    },
    [isAtLive, phase, position, preview, confirms, answerThreat, commit],
  );

  const { viewPly: gameViewPly } = game;
  const viewPly = useCallback(
    (ply: number): void => {
      setPreview(null);
      gameViewPly(ply);
    },
    [gameViewPly],
  );

  return {
    game,
    routine,
    phase,
    isAtLive,
    preview,
    confirmMove,
    takeBack,
    handleDrop,
    viewPly,
  };
}
