/**
 * SparringStatsCard: the statistics of the result dialog on top of the Stats tab, when the game on
 * the board is a finished Sparring game of the player (Phase 288 D-78). Without the dialog's notes on
 * the daily goal and the leaderboards, which are about the day the game was played.
 */

import type { ReactElement } from 'react';
import { SparringScoreColumns } from '@/components/train/sparring/SparringScoreSheet';
import { Card, CardBody, CardHeader } from '@/components/ui/card';
import { PENDING_GRADES_COPY } from '@/lib/sparringCopy';
import type { SparringScoreSheet } from '@/types/sparring';

export interface SparringStatsCardProps {
  score: SparringScoreSheet;
  /** Some turns are still being graded, right after the game. */
  isPending: boolean;
}

export function SparringStatsCard({ score, isPending }: SparringStatsCardProps): ReactElement {
  return (
    <Card as="section" data-testid="analysis-sparring-stats">
      <CardHeader size="compact">Sparring</CardHeader>
      <CardBody className="flex flex-col gap-2 px-3 py-2 lg:px-4 lg:py-3">
        {/* Still: it would count up again on every visit to the tab. */}
        <SparringScoreColumns points={score.points} score={score} animate={false} />
        {isPending && <p className="text-sm text-muted-foreground">{PENDING_GRADES_COPY}</p>}
      </CardBody>
    </Card>
  );
}
