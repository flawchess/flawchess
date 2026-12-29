/**
 * The Train points feedback, shared by personalized puzzles and blunder check: the "+N" badge
 * over the board and the session score it flies into, at the right end of the progress row.
 * Every point is final when awarded, so it goes straight into the session score (blunder
 * check's sequence pot was removed by owner decision 2026-11-29).
 *
 * The two drills differ only in pace (`TRAIN_POINTS_PACES`) and badge colours:
 *  - puzzle (owner decision 2026-11-28): the verdict sound (FullScore, PartialScore or Defeat,
 *    played by TrainSolveScreen) sounds while the badge sits on the board; then the badge flies
 *    into the score, and one coin drops per point as it lands. The badge is green for 3, yellow
 *    for 2 (an inaccuracy still earned the guess point plus one move point) and orange for 1.
 *  - blunder check: the answer feedback is short, so the badge flies at once, and every gain is
 *    green (a correct call is not a partial score).
 * A 0 is a gray "+0" that pops in place in both: nothing flies, no coin. So does the red "−N" of a
 * Sparring blunder, the only points below 0.
 */

import { useEffect, useState } from 'react';
import type { CSSProperties, ReactElement } from 'react';
import {
  POINTS_BADGE_CLASS,
  flightStyle,
  playCoins,
  usePointsFlight,
} from '@/components/train/pointsFlight';
import { blunderCheckFlashColors, signedPoints, trainPointsColors } from '@/components/train/trainPointsColors';
import type { PointsColors } from '@/components/train/trainPointsColors';
import { POINTS_FLIGHT_LAND_MS, POINTS_FLIGHT_MS } from '@/lib/blunderCheckDrill';
import { prefersReducedMotion } from '@/lib/confetti';

/** The session score in the progress row, where the badge lands. */
export const TRAIN_SESSION_SCORE_TEST_ID = 'train-session-score';

/**
 * The puzzle badge's whole flight, set inline on `animate-train-points-fly`. Its keyframes hold
 * the badge on the board until 64% (about 1.2s, past the longest verdict clip, PartialScore at
 * 1.15s), then fly it into the score, reached at the 92% stop: TRAIN_POINTS_LAND_MS, when the
 * score adds the points up and the coins drop.
 */
const TRAIN_POINTS_FLIGHT_MS = 1900;
export const TRAIN_POINTS_LAND_MS = 1750;

/** Which drill's points: sets the flight's pace and the badge colours. */
export type TrainPointsPace = 'puzzle' | 'blunder-check';

interface PaceSpec {
  flightMs: number;
  /** When the badge reaches the score: the score adds the points up and the coins drop. */
  landMs: number;
  flyClass: string;
  /** A 0, or a gain without motion or without a score to fly to, pops in place. */
  popClass: string;
  colors: (points: number) => PointsColors;
}

const TRAIN_POINTS_PACES: Record<TrainPointsPace, PaceSpec> = {
  puzzle: {
    flightMs: TRAIN_POINTS_FLIGHT_MS,
    landMs: TRAIN_POINTS_LAND_MS,
    flyClass: 'animate-train-points-fly',
    popClass: 'animate-train-points-pop',
    colors: trainPointsColors,
  },
  'blunder-check': {
    flightMs: POINTS_FLIGHT_MS,
    landMs: POINTS_FLIGHT_LAND_MS,
    flyClass: 'animate-blunder-check-points-fly',
    popClass: 'animate-blunder-check-points-pop',
    colors: blunderCheckFlashColors,
  },
};

/**
 * One live gain's flash; `id` tells two equal scores on consecutive puzzles (or two gains of
 * one blunder-check session) apart.
 */
export interface TrainPointsFlashState {
  points: number;
  id: number | string;
}

/**
 * The "+N" badge over the board. Mount it keyed per flash, so every gain measures its own
 * flight. It ends invisible (forwards fill), so it needs no unmount timer.
 */
export function TrainPointsFlash({
  points,
  pace = 'puzzle',
}: {
  points: number;
  pace?: TrainPointsPace;
}): ReactElement {
  const spec = TRAIN_POINTS_PACES[pace];
  const flies = points > 0;
  const { badgeRef, flight } = usePointsFlight(flies, TRAIN_SESSION_SCORE_TEST_ID);
  const colors = spec.colors(points);
  const style: CSSProperties = { backgroundColor: colors.bg, color: colors.fg };
  const flying = flight !== null && flight !== 'none';
  // A 0 pops in place at once; a gain stays hidden for the measuring frame.
  let animationClass = flies ? 'opacity-0' : spec.popClass;
  if (flying) animationClass = spec.flyClass;
  else if (flight === 'none') animationClass = spec.popClass;
  return (
    <div
      ref={badgeRef}
      className={`${animationClass} ${POINTS_BADGE_CLASS}`}
      style={flying ? { ...style, ...flightStyle(flight, spec.flightMs) } : style}
      data-testid="train-points-flash"
      data-flash-points={points}
    >
      {signedPoints(points)}
    </div>
  );
}

/**
 * The score on screen. A live gain's points are still on the board when the session score
 * already counts them, so the score shows the old sum until the badge lands, then adds them
 * up and drops the coins. The timing is the same without motion (the badge then pops in
 * place), so the coins still follow the verdict sound.
 */
function useLandedScore(
  score: number,
  landing: TrainPointsFlashState | null,
  landMs: number,
): { shown: number; landed: boolean } {
  const [landedId, setLandedId] = useState<number | string | null>(null);
  const landingId = landing?.id ?? null;
  const landingPoints = landing?.points ?? 0;
  // Primitive deps: blunder check rebuilds its landing object on every render.
  useEffect(() => {
    if (landingId === null) return;
    const timer = setTimeout(() => {
      setLandedId(landingId);
      playCoins(landingPoints);
    }, landMs);
    // Next before the landing drops the flash: the score shows the full sum, no coins.
    return () => clearTimeout(timer);
  }, [landingId, landingPoints, landMs]);
  if (landing === null) return { shown: score, landed: false };
  const landed = landedId === landing.id;
  return { shown: landed ? score : score - landing.points, landed };
}

/**
 * The running session score, "x pts", at the right end of the progress row. `landing` is the
 * live gain whose badge is flying in (points > 0), or null.
 */
export function TrainSessionScore({
  score,
  landing,
  pace = 'puzzle',
}: {
  score: number;
  landing: TrainPointsFlashState | null;
  pace?: TrainPointsPace;
}): ReactElement {
  // Read once per mount.
  const [animated] = useState(() => !prefersReducedMotion());
  const { shown, landed } = useLandedScore(score, landing, TRAIN_POINTS_PACES[pace].landMs);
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
