/**
 * The personalized puzzle's points feedback: the "+N" badge over the board and the session
 * score it flies into, at the right end of the progress row. Adapted from blunder check
 * (Phase 249): there is no pot here, every point is banked at once.
 *
 * The order (owner decision 2026-11-28): the verdict sound (FullScore, PartialScore or
 * Defeat, played by TrainSolveScreen) sounds while the badge sits on the board; then the
 * badge flies into the score, and one coin drops per point as it lands. A 0-point solve is a
 * gray "+0" that pops in place: nothing flies, no coin.
 *
 * The badge is green for 3, yellow for 2 (an inaccuracy still earned the guess point plus
 * one move point) and orange for 1. Yellow needs its own near-black foreground
 * (`TRAIN_POINTS_FG_ON_LIGHT`): `SEV_INACCURACY` is a light amber that near-white text
 * cannot clear.
 */

import { useEffect, useState } from 'react';
import type { CSSProperties, ReactElement } from 'react';
import {
  POINTS_BADGE_CLASS,
  flightStyle,
  playCoins,
  usePointsFlight,
} from '@/components/train/pointsFlight';
import { prefersReducedMotion } from '@/lib/confetti';
import {
  SEV_INACCURACY,
  SEV_MISTAKE,
  TRAIN_POINTS_FG_ON_DARK,
  TRAIN_POINTS_FG_ON_LIGHT,
  TRAIN_POINTS_NEUTRAL_BG,
  ZONE_SUCCESS,
} from '@/lib/theme';

/** The session score in the progress row, where the badge lands. */
export const TRAIN_SESSION_SCORE_TEST_ID = 'train-session-score';

/**
 * The badge's whole flight, set inline on `animate-train-points-fly`. Its keyframes hold the
 * badge on the board until 64% (about 1.2s, past the longest verdict clip, PartialScore at
 * 1.15s), then fly it into the score, reached at the 92% stop: TRAIN_POINTS_LAND_MS, when the
 * score adds the points up and the coins drop.
 */
const TRAIN_POINTS_FLIGHT_MS = 1900;
export const TRAIN_POINTS_LAND_MS = 1750;

/** One live solve's flash; `id` tells two equal scores on consecutive puzzles apart. */
export interface TrainPointsFlashState {
  points: number;
  id: number;
}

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
 * A puzzle total's colors, shared by the board badge and the phone verdict strip's pill
 * (owner 2026-11-28), so both read the same. Falls back to the 0-point pair (never an
 * unreadable bg/fg pair) outside the known 0-3 range. The `!` is safe: key 0 is always
 * present by construction.
 */
export function trainPointsColors(points: number): PointsColors {
  return TRAIN_POINTS_FLASH_COLORS[points] ?? TRAIN_POINTS_FLASH_COLORS[0]!;
}

/**
 * The "+N" badge over the board. Mount it keyed per flash, so every solve measures its own
 * flight. Like blunder check's badge it ends invisible (forwards fill), so it needs no
 * unmount timer.
 */
export function TrainPointsFlash({ points }: { points: number }): ReactElement {
  const flies = points > 0;
  const { badgeRef, flight } = usePointsFlight(flies, TRAIN_SESSION_SCORE_TEST_ID);
  const colors = trainPointsColors(points);
  const style: CSSProperties = { backgroundColor: colors.bg, color: colors.fg };
  const flying = flight !== null && flight !== 'none';
  // A 0 pops in place at once; a gain stays hidden for the measuring frame.
  let animationClass = flies ? 'opacity-0' : 'animate-train-points-pop';
  if (flying) animationClass = 'animate-train-points-fly';
  else if (flight === 'none') animationClass = 'animate-train-points-pop';
  return (
    <div
      ref={badgeRef}
      className={`${animationClass} ${POINTS_BADGE_CLASS}`}
      style={flying ? { ...style, ...flightStyle(flight, TRAIN_POINTS_FLIGHT_MS) } : style}
      data-testid="train-points-flash"
      data-flash-points={points}
    >
      +{points}
    </div>
  );
}

/**
 * The score on screen. A live solve's points are still on the board when the session score
 * already counts them, so the score shows the old sum until the badge lands, then adds them
 * up and drops the coins. The timing is the same without motion (the badge then pops in
 * place), so the coins still follow the verdict sound.
 */
function useLandedScore(
  score: number,
  landing: TrainPointsFlashState | null,
): { shown: number; landed: boolean } {
  const [landedId, setLandedId] = useState<number | null>(null);
  useEffect(() => {
    if (landing === null) return;
    const timer = setTimeout(() => {
      setLandedId(landing.id);
      playCoins(landing.points);
    }, TRAIN_POINTS_LAND_MS);
    // Next before the landing drops the flash: the score shows the full sum, no coins.
    return () => clearTimeout(timer);
  }, [landing]);
  if (landing === null) return { shown: score, landed: false };
  const landed = landedId === landing.id;
  return { shown: landed ? score : score - landing.points, landed };
}

/**
 * The running session score, "x pts", at the right end of the progress row. `landing` is the
 * live solve whose badge is flying in (points > 0), or null.
 */
export function TrainSessionScore({
  score,
  landing,
}: {
  score: number;
  landing: TrainPointsFlashState | null;
}): ReactElement {
  // Read once per mount, like BlunderCheckScore.
  const [animated] = useState(() => !prefersReducedMotion());
  const { shown, landed } = useLandedScore(score, landing);
  return (
    <p
      className="shrink-0 text-sm font-semibold tabular-nums"
      data-testid={TRAIN_SESSION_SCORE_TEST_ID}
    >
      {/* Re-keyed per landing, so every landing replays the pop. */}
      <span
        key={landed ? landing?.id : 'resting'}
        className={animated && landed ? 'animate-train-score-land' : undefined}
        data-testid="train-session-score-amount"
      >
        {shown}
      </span>{' '}
      pts
    </p>
  );
}
