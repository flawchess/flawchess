/**
 * useResultStage: what covers the board after a Sparring game (Phase 291 D-04). First nothing, while the
 * confetti falls and the server decides about the belt; then the belt dialog, if the game earned one; then the
 * result dialog. One at a time: a dialog on top of another hides what it is about.
 *
 * Once the result dialog is open, a belt that comes later is only named there. The next Train page
 * celebrates it (`SparringBeltDialogHost`).
 */

import { useEffect, useState } from 'react';
import type { SparringScore } from '@/hooks/useFinishedSparringGame';
import type { SparringGameBelt } from '@/types/sparring';

/** How long the result dialog waits for the belt at most, from the end of the game. */
export const BELT_WAIT_MS = 4_000;

export interface ResultStage {
  stage: 'board' | 'belt' | 'result';
  /** The belt the game earned, for the belt dialog. */
  belt: SparringGameBelt | null;
  closeBelt: () => void;
}

/** The belt is still open: the game is on its way to the server, or its last grades are. */
function isUndecided(score: SparringScore): boolean {
  return score.status === 'saving' || (score.status === 'ready' && score.summary.pending > 0);
}

export function useResultStage({
  isOver,
  isHeld,
  mayEarnBelt,
  score,
}: {
  isOver: boolean;
  /** The board is still to be seen (`useResultDialogHold`). */
  isHeld: boolean;
  /** A win with all checks on. Every other game shows its result at once. */
  mayEarnBelt: boolean;
  score: SparringScore;
}): ResultStage {
  // The result is open or due: from then on it stays, also when a refetch brings a belt.
  const [isSettled, setIsSettled] = useState(false);
  const [isBeltClosed, setIsBeltClosed] = useState(false);
  const isWaiting = isOver && mayEarnBelt && isUndecided(score);
  useEffect(() => {
    if (!isWaiting) return;
    const timer = setTimeout(() => setIsSettled(true), BELT_WAIT_MS);
    return () => clearTimeout(timer);
  }, [isWaiting]);

  const gameBelt = score.status === 'ready' ? score.summary.belt : null;
  const belt = gameBelt?.outcome === 'earned' ? gameBelt : null;
  let stage: ResultStage['stage'] = 'result';
  if (!isOver || isHeld) stage = 'board';
  else if (!isSettled && belt !== null && !isBeltClosed) stage = 'belt';
  else if (!isSettled && isWaiting) stage = 'board';
  if (stage === 'result' && !isSettled) setIsSettled(true);

  return { stage, belt, closeBelt: () => setIsBeltClosed(true) };
}
