/**
 * The personalized puzzle points' colors, shared by the board badge (TrainPointsFlash) and
 * the phone verdict strip's pill (owner 2026-11-28), so both read the same. Kept out of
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
  ZONE_SUCCESS,
} from '@/lib/theme';

interface PointsColors {
  bg: string;
  fg: string;
}

const TRAIN_POINTS_FLASH_COLORS: Record<number, PointsColors> = {
  0: { bg: TRAIN_POINTS_NEUTRAL_BG, fg: TRAIN_POINTS_FG_ON_DARK },
  1: { bg: SEV_MISTAKE, fg: TRAIN_POINTS_FG_ON_DARK },
  2: { bg: SEV_INACCURACY, fg: TRAIN_POINTS_FG_ON_LIGHT },
  3: { bg: ZONE_SUCCESS, fg: TRAIN_POINTS_FG_ON_DARK },
};

/**
 * A puzzle total's colors. Falls back to the 0-point pair (never an unreadable bg/fg pair)
 * outside the known 0-3 range. The `!` is safe: key 0 is always present by construction.
 */
export function trainPointsColors(points: number): PointsColors {
  return TRAIN_POINTS_FLASH_COLORS[points] ?? TRAIN_POINTS_FLASH_COLORS[0]!;
}
