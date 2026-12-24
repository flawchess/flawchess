/**
 * sparringRow: what the Sparring card's button does and says (Phase 288 D7, D-18). The mode
 * counts games, not the items of one session, so neither follows from the state alone: a game may
 * be in progress on this device, a finished day may have a game left (the goal was raised), and a
 * day may be out of games without having reached its goal.
 */

import type { LauncherOverride } from '@/components/train/TrainModeLauncherRow';
import type { TrainSparringModeProgress } from '@/types/train';

export function sparringRow(progress: TrainSparringModeProgress, hasOpenGame: boolean): LauncherOverride {
  if (hasOpenGame) return { action: 'resume', status: 'Game in progress' };
  if (progress.games_started < progress.size) return { action: 'start', status: null };
  return { action: null, status: 'No games left today' };
}
