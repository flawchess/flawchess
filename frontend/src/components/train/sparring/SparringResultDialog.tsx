/**
 * SparringResultDialog: the end of a Sparring game, with the chess result and the Sparring score
 * side by side and a line per check (seed: "The game result is shown but gives no points").
 */

import type { ReactElement, ReactNode } from 'react';
import { Loader2 } from 'lucide-react';
import { BotGameBubble } from '@/components/bots/BotGameBubble';
import { TRAIN_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { useContinueAction } from '@/components/train/trainTodayActions';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { SparringScore } from '@/hooks/useFinishedSparringGame';
import { trackFeature } from '@/lib/analytics';
import { resultCopy } from '@/lib/botGameEnd';
import type { BotGameOutcome } from '@/lib/botGameEnd';
import type { BotLineKey } from '@/lib/botGameCopy';
import type { MoverColor } from '@/lib/liveFlaw';
import type { Persona } from '@/lib/personas/personaRegistry';
import { notRankedCopy, resultTileCopy, scorePercent, summaryLines } from '@/lib/sparringCopy';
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
  isStored: boolean;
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

function Tile({ label, children, testId }: { label: string; children: ReactNode; testId: string }): ReactElement {
  return (
    <div className="flex flex-col items-center gap-0.5 rounded-lg border border-border px-2 py-2 text-center">
      <span className="text-sm text-muted-foreground">{label}</span>
      <span className="text-xl font-bold tabular-nums" data-testid={testId}>
        {children}
      </span>
    </div>
  );
}

function pointsText(points: SparringPoints | null): string {
  return points === null || points.possible === 0 ? '-' : `${points.scored} / ${points.possible}`;
}

/** One line per check: how many were right, and their points. */
function CheckTable({ summary }: { summary: SparringSummaryResponse }): ReactElement {
  return (
    <table className="w-full text-sm" data-testid="sparring-result-checks">
      <tbody>
        {summaryLines(summary).map(({ key, label, right, count, points }) => (
          <tr key={key} data-testid={`sparring-result-${key}`}>
            <th scope="row" className="py-0.5 text-left font-normal text-muted-foreground">
              {label}
            </th>
            <td className="py-0.5 pl-2 text-right whitespace-nowrap tabular-nums">
              {right} of {count}
            </td>
            <td className="py-0.5 pl-3 text-right font-medium whitespace-nowrap tabular-nums">
              {points.scored} pts
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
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
  isStored,
  hasGames,
  analyzeBusy,
  onAnalyze,
  onDone,
  onPlayAgain,
}: SparringResultDialogProps): ReactElement {
  const summary = score.status === 'ready' ? score.summary : null;
  const points = summary?.points ?? livePoints;
  const percent = points === null ? null : scorePercent(points);
  // The analysis board shows the threats of every graded turn, so only a game that had some.
  const hasThreats = (summary?.threat?.count ?? 0) > 0;
  const continueAction = useContinueAction('sparring');
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onDone();
      }}
    >
      <DialogContent
        className="max-h-[calc(100dvh-1rem)] overflow-x-hidden overflow-y-auto short:gap-2 short:p-3"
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
        <div className="grid grid-cols-2 gap-2">
          <Tile label="Game" testId="sparring-result-game">
            {resultTileCopy(outcome, userColor)}
          </Tile>
          <Tile label={percent === null ? 'Sparring' : `Sparring, ${percent}%`} testId="sparring-result-points">
            {pointsText(points)}
          </Tile>
        </div>
        {score.status === 'ready' ? (
          <>
            <CheckTable summary={score.summary} />
            <div className="flex flex-col gap-1 text-sm text-muted-foreground" data-testid="sparring-result-notes">
              {score.summary.pending > 0 && <p>The last answers are still being graded.</p>}
              <p>{dayText(score.summary)}</p>
              {score.summary.not_ranked !== null && <p>{notRankedCopy(score.summary.not_ranked, hasGames)}</p>}
            </div>
          </>
        ) : (
          <p className="text-sm text-muted-foreground" data-testid="sparring-result-status" data-status={score.status}>
            {SCORE_STATUS_COPY[score.status]}
          </p>
        )}
        {/* Stacked at every width, as in GameResultDialog: the labels vary in length. */}
        <DialogFooter className="sm:flex-col-reverse sm:justify-start">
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
            {isStored && hasThreats ? 'Review the threats' : 'Analyze this game'}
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
