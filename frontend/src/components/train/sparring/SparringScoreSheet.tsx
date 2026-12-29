/**
 * SparringScoreSheet: the statistics of a finished Sparring game: the Score % ring of the other Train
 * modes with the points below it on the left, a line per check on the right. Shared by the result dialog and the Stats
 * tab of the analysis board (Phase 288 D-78, D-79).
 */

import type { ReactElement } from 'react';
import { TrainScoreBadge } from '@/components/train/TrainScoreBadge';
import { signedPoints } from '@/components/train/trainPointsColors';
import { scoreRating, summaryLines } from '@/lib/sparringCopy';
import type { ScoreRating } from '@/lib/sparringCopy';
import { TRAIN_RATING_BAND_INK } from '@/lib/theme';
import { cn } from '@/lib/utils';
import type { SparringPoints, SparringScoreSheet } from '@/types/sparring';

/** Closer lines in narrow boxes: on a phone the Stats tab has little height. */
const CELL_CLASS = 'py-0.5 @min-[350px]:py-1';
const NUMBER_CLASS = 'pl-2 text-right whitespace-nowrap tabular-nums';

function shareText(rating: ScoreRating | null): string {
  return rating === null ? '-' : `${rating.percentage}%`;
}

/** The points the blunders took back, so that the lines add up to the total. */
function lostText({ scored }: SparringPoints): string {
  return scored < 0 ? signedPoints(scored) : '';
}

/** One line per check: its points and Score %, or the number of blunders and what they cost (D-90). */
function CheckTable({ score }: { score: SparringScoreSheet }): ReactElement {
  return (
    <table className="w-full text-sm" data-testid="sparring-result-checks">
      <thead className="sr-only">
        <tr>
          <th scope="col">Check</th>
          <th scope="col">Points</th>
          <th scope="col">Score %</th>
        </tr>
      </thead>
      <tbody>
        {summaryLines(score).map(({ key, label, points, blunders }) => {
          const rating = blunders === null ? scoreRating(points) : null;
          return (
            <tr key={key} className="border-b border-border/50 last:border-b-0" data-testid={`sparring-result-${key}`}>
              <th scope="row" className={cn(CELL_CLASS, 'text-left font-normal text-muted-foreground')}>
                {label}
              </th>
              <td className={cn(CELL_CLASS, NUMBER_CLASS)}>{blunders ?? `${points.scored}/${points.possible}`}</td>
              <td
                className={cn(CELL_CLASS, NUMBER_CLASS, 'font-bold @min-[300px]:w-14')}
                style={rating === null ? undefined : { color: TRAIN_RATING_BAND_INK[rating.band] }}
              >
                {blunders === null ? shareText(rating) : lostText(points)}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export interface SparringScoreColumnsProps {
  points: SparringPoints;
  /** The lines per check; null while the server's score is on its way. */
  score: SparringScoreSheet | null;
  /** The ring fills and the number counts up, as on the score screens. */
  animate: boolean;
}

/** Two columns at every width (owner, D-79): the ring with the points below it, and beside it as high as
 * them the checks. Beside large numbers in a narrow box a label wraps. */
export function SparringScoreColumns({ points, score, animate }: SparringScoreColumnsProps): ReactElement {
  const rating = scoreRating(points);
  return (
    <div className="@container">
      <div className="flex items-center justify-center gap-3 @min-[300px]:gap-4 @min-[400px]:gap-6">
        <div className="flex shrink-0 flex-col items-center gap-1">
          {rating !== null && <TrainScoreBadge {...rating} size="compact" reducedMotion={!animate} />}
          <p className="text-sm font-semibold whitespace-nowrap tabular-nums" data-testid="sparring-result-points">
            {points.scored}/{points.possible} pts
          </p>
        </div>
        {score !== null && <CheckTable score={score} />}
      </div>
    </div>
  );
}
