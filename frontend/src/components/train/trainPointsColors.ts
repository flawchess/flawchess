/**
 * The Train points' colors, shared by the board badge (TrainPointsFlash) and the phone verdict
 * strip's pill (owner 2026-11-28), so both read the same. Kept out of
 * TrainPointsFlash.tsx so that file exports only components (react-refresh).
 *
 * Green for 3, yellow for 2, orange for 1, gray for 0. Yellow needs its own near-black
 * foreground (`TRAIN_POINTS_FG_ON_LIGHT`): `SEV_INACCURACY` is a light amber that near-white
 * text cannot clear.
 */

import {
  SEV_INACCURACY,
  SEV_MISTAKE,
  TRAIN_POINTS_FG_ON_DARK,
  TRAIN_POINTS_FG_ON_LIGHT,
  TRAIN_POINTS_NEUTRAL_BG,
  TRAIN_VERDICT_CORRECT,
  WDL_WIN,
} from '@/lib/theme';

export interface PointsColors {
  bg: string;
  fg: string;
}

const TRAIN_POINTS_FLASH_COLORS: Record<number, PointsColors> = {
  0: { bg: TRAIN_POINTS_NEUTRAL_BG, fg: TRAIN_POINTS_FG_ON_DARK },
  1: { bg: SEV_MISTAKE, fg: TRAIN_POINTS_FG_ON_DARK },
  2: { bg: SEV_INACCURACY, fg: TRAIN_POINTS_FG_ON_LIGHT },
  3: { bg: WDL_WIN, fg: TRAIN_POINTS_FG_ON_DARK },
};

/**
 * A puzzle total's colors. Falls back to the 0-point pair (never an unreadable bg/fg pair)
 * outside the known 0-3 range. The `!` is safe: key 0 is always present by construction.
 */
export function trainPointsColors(points: number): PointsColors {
  return TRAIN_POINTS_FLASH_COLORS[points] ?? TRAIN_POINTS_FLASH_COLORS[0]!;
}

/**
 * Colors of points out of a maximum that varies, as on a Sparring turn (Phase 288 D-71): gray for
 * none, yellow for a part, green for all, so 1 of 1 is green.
 */
export function pointsShareColors({ scored, possible }: { scored: number; possible: number }): PointsColors {
  if (scored === 0) return trainPointsColors(0);
  return trainPointsColors(scored < possible ? PUZZLE_PARTIAL_POINTS : PUZZLE_FULL_POINTS);
}

/** The puzzle score whose yellow stands for a partial score. */
const PUZZLE_PARTIAL_POINTS = 2;
/** The full puzzle score, whose green a blunder-check gain badge takes. */
const PUZZLE_FULL_POINTS = 3;

/**
 * A blunder-check board badge's colors: every gain (a Good call, a catch, a better move) in the
 * full-score green, since a correct call is not a partial score; gray at 0.
 */
export function blunderCheckFlashColors(points: number): PointsColors {
  return trainPointsColors(points > 0 ? PUZZLE_FULL_POINTS : 0);
}

/**
 * A blunder-check window total's colors: green when the window earned anything, gray at 0.
 * Bug fix: the phone strip used `trainPointsColors` here too, whose 0-3 puzzle scale has no
 * entry for a window total above 3 (calls, better move and earlier calls add up), so a +5
 * window fell back to the 0-point gray. The green is the verdict's inline "+N" pills' green.
 */
export function blunderCheckPointsColors(points: number): PointsColors {
  return points > 0
    ? { bg: TRAIN_VERDICT_CORRECT, fg: TRAIN_POINTS_FG_ON_DARK }
    : TRAIN_POINTS_FLASH_COLORS[0]!;
}
