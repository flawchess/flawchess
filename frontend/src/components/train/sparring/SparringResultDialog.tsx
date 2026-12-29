/**
 * SparringResultDialog: the end of a Sparring game, with the chess result as its title, then the
 * Sparring score and a line per check (seed: "The game result is shown but gives no points").
 */

import type { ReactElement } from 'react';
import { Loader2 } from 'lucide-react';
import { BotGameBubble } from '@/components/bots/BotGameBubble';
import { SparringScoreColumns } from '@/components/train/sparring/SparringScoreSheet';
import { TRAIN_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { useContinueAction } from '@/components/train/trainTodayActions';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { SparringScore } from '@/hooks/useFinishedSparringGame';
import { trackFeature } from '@/lib/analytics';
import { prefersReducedMotion } from '@/lib/confetti';
import { resultCopy } from '@/lib/botGameEnd';
import type { BotGameOutcome } from '@/lib/botGameEnd';
import type { BotLineKey } from '@/lib/botGameCopy';
import type { MoverColor } from '@/lib/liveFlaw';
import type { Persona } from '@/lib/personas/personaRegistry';
import { gameBeltCopy } from '@/lib/sparringBelts';
import { PENDING_GRADES_COPY, notRankedCopy, scoreRating } from '@/lib/sparringCopy';
import { WDL_DRAW, WDL_LOSS, WDL_WIN } from '@/lib/theme';
import type { SparringDay, SparringPoints, SparringSummaryResponse } from '@/types/sparring';

const SCORE_STATUS_COPY: Record<Exclude<SparringScore['status'], 'ready'>, string> = {
  saving: 'Saving your game...',
  unsent:
    "The server can't be reached. The game is saved on this device and counts as soon as it gets through. Moves it could not grade score nothing.",
  refused: 'Failed to save the game. Something went wrong, and it cannot be counted.',
  none: 'This game was too short to be saved.',
  failed: 'Failed to load your score. Something went wrong. Please try again in a moment.',
};

export interface SparringResultDialogProps {
  open: boolean;
  outcome: BotGameOutcome;
  userColor: MoverColor;
  persona: Persona | null;
  botLine: BotLineKey | null;
  score: SparringScore;
  /** The points counted on screen during the game, shown until the server's score is there. */
  livePoints: SparringPoints | null;
  /** The player has imported games. */
  hasGames: boolean;
  analyzeBusy: boolean;
  onAnalyze: () => void;
  onDone: () => void;
  onPlayAgain: () => void;
}

function titleColor(outcome: BotGameOutcome, userColor: MoverColor): string {
  if (outcome.reason === 'draw') return WDL_DRAW;
  return outcome.winner === userColor ? WDL_WIN : WDL_LOSS;
}

function dayText({ counts_to_goal: counts, day }: SparringSummaryResponse): string {
  if (!counts) return 'Resigned before move 10, so it does not count towards your daily goal.';
  if (day.completed) return 'Daily goal reached.';
  return `${day.counted} of ${day.goal} games today.`;
}

function canPlayAgain(day: SparringDay): boolean {
  return day.slots_used < day.goal;
}

export function SparringResultDialog({
  open,
  outcome,
  userColor,
  persona,
  botLine,
  score,
  livePoints,
  hasGames,
  analyzeBusy,
  onAnalyze,
  onDone,
  onPlayAgain,
}: SparringResultDialogProps): ReactElement {
  const summary = score.status === 'ready' ? score.summary : null;
  const points = summary?.points ?? livePoints;
  const continueAction = useContinueAction('sparring');
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onDone();
      }}
    >
      {/* Tighter below 640px too: at 933x617 a note about the belt or pending grades made the dialog scroll. */}
      <DialogContent
        className="max-h-[calc(100dvh-1rem)] overflow-x-hidden overflow-y-auto short:gap-2 short:p-3 [@media(max-height:640px)]:gap-2"
        data-testid="sparring-result-dialog"
      >
        <DialogHeader>
          {/* The padding keeps a long title clear of the close button. */}
          <DialogTitle className="pr-6" style={{ color: titleColor(outcome, userColor) }}>
            {resultCopy(outcome, userColor, persona?.name ?? null)}
          </DialogTitle>
        </DialogHeader>
        {persona !== null && botLine !== null && (
          <div className="short:hidden" data-testid="sparring-result-bubble">
            <BotGameBubble persona={persona} line={botLine} />
          </div>
        )}
        {points !== null && <SparringScoreColumns points={points} score={summary} animate={!prefersReducedMotion()} />}
        {score.status === 'ready' ? (
          <div className="flex flex-col gap-1 text-sm text-muted-foreground" data-testid="sparring-result-notes">
            {score.summary.pending > 0 && <p>{PENDING_GRADES_COPY}</p>}
            {score.summary.belt !== null && (
              <p data-testid="sparring-result-belt">
                {gameBeltCopy(score.summary.belt, {
                  percentage: scoreRating(score.summary.points)?.percentage ?? null,
                  possible: score.summary.points.possible,
                })}
              </p>
            )}
            <p>{dayText(score.summary)}</p>
            {score.summary.not_ranked !== null && <p>{notRankedCopy(score.summary.not_ranked, hasGames)}</p>}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground" data-testid="sparring-result-status" data-status={score.status}>
            {SCORE_STATUS_COPY[score.status]}
          </p>
        )}
        {/* Stacked at every width, as in GameResultDialog: the labels vary in length. */}
        {/* The margins follow the dialog's smaller padding on low screens: wider ones made it scroll by 4px. */}
        <DialogFooter className="short:-mx-3 short:-mb-3 sm:flex-col-reverse sm:justify-start">
          <Button
            variant="brand-outline"
            className={TRAIN_BUTTON_CLASS}
            disabled={analyzeBusy}
            onClick={() => {
              // Before onAnalyze, which may leave the page at once (see GameResultDialog).
              trackFeature('action', { target: 'analyze' });
              onAnalyze();
            }}
            data-testid="btn-sparring-analyze"
          >
            {analyzeBusy && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
            Review game
          </Button>
          {summary !== null && canPlayAgain(summary.day) && (
            <Button
              variant="brand-outline"
              className={TRAIN_BUTTON_CLASS}
              onClick={onPlayAgain}
              data-testid="btn-sparring-play-again"
            >
              Next Sparring game
            </Button>
          )}
          {continueAction === undefined ? (
            <Button className={TRAIN_BUTTON_CLASS} onClick={onDone} data-testid="btn-sparring-done">
              Done
            </Button>
          ) : (
            <Button className={TRAIN_BUTTON_CLASS} onClick={continueAction.onClick} data-testid={continueAction.testId}>
              {continueAction.label}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
