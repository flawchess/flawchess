/**
 * ThreatCheckEndScreen: the session end screen (Phase 273 D-12, rebuilt in Phase 282 D-27).
 *
 * The score screen's own view (`TrainScoreScreenView`), as on the Blunder Check end screen: a bot
 * bubble, the Score % ring with "Points: x/y" beside it, a short summary of the sequences by
 * outcome, a "See the leaderboard" link that remembers the Threat Check mode and opens the
 * leaderboard tab on its boards, and Done. While another mode is still owed today the primary
 * button hands off to it (D-27). There is no "Play another session": a day holds one session
 * (D-15).
 *
 * Every number is the finish endpoint's: Score % = points / possible points, the questions a
 * closing session never asked included (Phase 283: a sequence is otherwise played through). "Done" returns to the Today card. The link sends one nav-click through trackFeature
 * (an internal router navigation, so an event call and no Umami data attribute); Done sends no
 * event.
 */

import { useEffect, useMemo } from 'react';
import type { ReactElement } from 'react';
import { useNavigate } from 'react-router';
import { TRAIN_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { TrainScoreScreenView } from '@/components/train/TrainScoreScreen';
import { useContinueAction } from '@/components/train/trainTodayActions';
import { Button } from '@/components/ui/button';
import { trackFeature } from '@/lib/analytics';
import { prefersReducedMotion } from '@/lib/confetti';
import { pickBot, threatCheckScoreBubbleCopy } from '@/lib/trainBotCopy';
import { writeLeaderboardMode } from '@/lib/trainLeaderboard';
import { TRAIN_TAB_PATHS } from '@/lib/trainRoute';
import { resolveRatingBand } from '@/lib/trainScore';
import { celebrateScore } from '@/lib/trainScoreCelebration';
import type { ThreatOutcome, ThreatSessionResult, ThreatWindowProgress } from '@/types/threatCheck';

/** Score % is a whole number 0 to 100; the rating band takes a 0 to 1 ratio. */
const PERCENT_PER_RATIO = 100;

/** How a sequence reads in the summary: without a mistake, or by its first wrong answer. */
const OUTCOME_LABELS: Record<ThreatOutcome, string> = {
  cleared: 'No mistake',
  missed: 'Missed threat',
  wrong_arrow: 'Wrong arrow',
  false_alarm: 'False alarm',
  timeout: 'Out of time',
};

/** The summary's two lines: the sequences without a mistake, then the others by their first one. */
const OUTCOME_SUMMARY_ROWS: ReadonlyArray<{ id: string; outcomes: readonly ThreatOutcome[] }> = [
  { id: 'cleared', outcomes: ['cleared'] },
  { id: 'ended', outcomes: ['missed', 'wrong_arrow', 'false_alarm', 'timeout'] },
];

/** The sequences summed up by outcome; outcomes with no sequence are left out. */
function SequenceSummary({ windows }: { windows: ThreatWindowProgress[] }): ReactElement {
  const countOf = (outcome: ThreatOutcome): number =>
    windows.filter((window) => window.outcome === outcome).length;
  return (
    <div
      className="flex flex-col items-start gap-0.5 text-sm text-muted-foreground"
      data-testid="threat-check-end-summary"
    >
      <p data-testid="threat-check-end-sequences">Sequences: {windows.length}</p>
      {OUTCOME_SUMMARY_ROWS.map((row) => {
        const parts = row.outcomes
          .filter((outcome) => countOf(outcome) > 0)
          .map((outcome) => `${OUTCOME_LABELS[outcome]}: ${countOf(outcome)}`);
        if (parts.length === 0) return null;
        return (
          <p key={row.id} data-testid={`threat-check-end-${row.id}`}>
            {parts.join(' · ')}
          </p>
        );
      })}
    </div>
  );
}

/** Opens the leaderboard tab straight on the Threat Check boards (D-27). */
function LeaderboardLink(): ReactElement {
  const navigate = useNavigate();
  function handleClick(): void {
    // Browser-only memory, read by the leaderboard card on mount.
    writeLeaderboardMode('threat_check');
    trackFeature('nav-click', { target: 'train', value: 'threat-check-score-screen' });
    navigate(TRAIN_TAB_PATHS.leaderboard);
  }
  return (
    <Button
      variant="brand-outline"
      className={TRAIN_BUTTON_CLASS}
      onClick={handleClick}
      data-testid="btn-threat-check-leaderboard"
    >
      See the leaderboard
    </Button>
  );
}

export interface ThreatCheckEndScreenProps {
  result: ThreatSessionResult;
  /** Back to the Today card. */
  onDone: () => void;
}

export function ThreatCheckEndScreen({ result, onDone }: ThreatCheckEndScreenProps): ReactElement {
  const band = resolveRatingBand(result.score_pct / PERCENT_PER_RATIO);
  // A random smart bot hosts the bubble, picked once per mount like the other score screens.
  const bot = useMemo(() => pickBot('smart'), []);
  // Drawn once per mount: the rationale is random, so a re-render must not swap it.
  const bubbleLines = useMemo(() => threatCheckScoreBubbleCopy(band).lines, [band]);
  // Read once per render so the badge animation and the confetti decision agree.
  const reducedMotion = prefersReducedMotion();
  // D-27: the next mode that is still owed today, the puzzle session before Blunder Check.
  const continueAction = useContinueAction('threat_check');
  useEffect(() => {
    // The Train score screen's result sound and confetti, once per mount.
    celebrateScore(band, reducedMotion);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <div data-testid="threat-check-end">
      <TrainScoreScreenView
        score={{ total: result.session_points, max: result.points_possible }}
        percentage={result.score_pct}
        nextSessionLine={null}
        persona={bot}
        bubbleLines={bubbleLines}
        bubbleActions={undefined}
        rankLines={
          <div className="flex flex-col items-start gap-3">
            <SequenceSummary windows={result.windows} />
            <LeaderboardLink />
          </div>
        }
        reminderControl={null}
        reminderBelowRow={null}
        reducedMotion={reducedMotion}
        onDone={onDone}
        continueAction={continueAction}
      />
    </div>
  );
}
