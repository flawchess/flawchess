/**
 * ThreatCheckEndScreen: the session's Score % (Phase 273, D-12). Prop-driven (D-24).
 * Score % = points / possible points, unreached questions included; the server computes it.
 */

import type { ReactElement } from 'react';
import { TRAIN_CTA_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { Button } from '@/components/ui/button';
import type { ThreatSessionResult } from '@/types/threatCheck';

export interface ThreatCheckEndScreenProps {
  result: ThreatSessionResult;
  onAgain: () => void;
  againPending: boolean;
}

export function ThreatCheckEndScreen({ result, onAgain, againPending }: ThreatCheckEndScreenProps): ReactElement {
  const cleared = result.windows.filter((w) => w.outcome === 'cleared').length;
  return (
    <div className="mx-auto flex w-full max-w-md flex-col items-center gap-4 py-6" data-testid="threat-check-end">
      <h2 className="text-lg font-semibold">Session complete</h2>
      <p className="text-4xl font-bold" data-testid="threat-check-score-pct">
        {Math.round(result.score_pct)}%
      </p>
      <p className="text-sm text-muted-foreground" data-testid="threat-check-score-points">
        {result.session_points} of {result.points_possible} points · {cleared} of {result.windows.length}{' '}
        sequences without a mistake
      </p>
      <Button
        className={TRAIN_CTA_BUTTON_CLASS}
        onClick={onAgain}
        disabled={againPending}
        data-testid="threat-check-btn-again"
      >
        Play another session
      </Button>
    </div>
  );
}
