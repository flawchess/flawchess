/**
 * TrainModeLauncherRow: the top row of a mode card on the Train landing (D-08 / D-09). The mode
 * cards (`TrainModeSettings`) put the pitch and the settings toggle under it.
 *
 * The rows are the streak checklist: name, a badge with the count left (red while the day's streak
 * goal is open, grey once one mode completed it, Phase 282 D-30, like the nav badge), a status
 * line only when there is something to say beyond the badge, and the action, vertically centered
 * on the button. Phase 251 UAT dropped the "N left" line: the red badge already carries the count.
 * Four states:
 *  - pending: badge with the count (hidden at 0), Start; "Nothing waiting" when nothing is left
 *  - in progress: badge with the remaining count, Resume
 *  - done: a checkmark and "Done today, N points" (or that a start failed), no badge and no button
 *  - off: muted, "Off", and a Turn on button only when the card passes `onTurnOn`
 * Sparring (Phase 288) counts games, not the items of one session, so its card passes what the
 * button does and the status line (`sparringRow`): a day can be done and still have a game left.
 *
 * Start / Resume call the page's actions (`useTrainTodayActions`), so audio unlocks inside the
 * tap and the card never receives the session loop through a prop chain. The puzzles Start
 * keeps `btn-train-start` / `btn-train-resume` and the feature-route dot; the Blunder Check
 * Start keeps `btn-train-blunder-check-start` and has no route dot (Phase 251 UAT: the
 * pending-puzzles badge already points at Train). The Threat Check Start
 * (`btn-train-threat-check-start`, Phase 282) carries the route dot of its own step. The mode's
 * pitch sits under the row, on the mode card, not in the row itself.
 */
import type { ReactElement } from 'react';
import { Check, Loader2 } from 'lucide-react';
import { RouteDot } from '@/components/feature-route/RouteDot';
import { Button } from '@/components/ui/button';
import { TRAIN_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { startActionOf, useTrainTodayActions } from '@/components/train/trainTodayActions';
import { TRAIN_NAV_BADGE_DONE_CLASS, TRAIN_NAV_BADGE_DUE_CLASS, TRAIN_NEW_MODE_PILL_CLASS } from '@/lib/theme';
import { playSound } from '@/lib/sounds';
import { cn } from '@/lib/utils';
import type { TrainModeKey, TrainModeProgress } from '@/types/train';

export type TrainLauncherMode = TrainModeKey;

interface ModeCopy {
  /** testid segment (kebab-case). */
  slug: 'puzzles' | 'blunder-check' | 'threat-check' | 'sparring';
  name: string;
}

const MODE_COPY: Record<TrainLauncherMode, ModeCopy> = {
  puzzles: { slug: 'puzzles', name: 'Personalized Puzzles' },
  blunder_check: { slug: 'blunder-check', name: 'Blunder Check' },
  threat_check: { slug: 'threat-check', name: 'Threat Check' },
  sparring: { slug: 'sparring', name: 'Sparring' },
};

/** What the row's button does: null shows none. */
export type LauncherAction = 'start' | 'resume' | null;

export interface LauncherOverride {
  action: LauncherAction;
  /** The line under the name, null for none. The done state keeps its own. */
  status: string | null;
}

export interface TrainModeLauncherRowProps {
  mode: TrainLauncherMode;
  progress: TrainModeProgress;
  /** Points earned today, shown in the done state. */
  pointsToday: number;
  /** Disables Start / Resume (the puzzles session is still loading). */
  disabled?: boolean;
  /** Start / Resume is saving a settings edit or composing the session: a spinner shows inside the
   * button. */
  starting?: boolean;
  /** Start / Resume failed: the status line says so, so the player knows to tap again. */
  startError?: boolean;
  /** Puts the feature-route dot on the Start / Resume button (the puzzles and the Threat Check
   * rows; each has its own route step). */
  showRouteDot?: boolean;
  /** Renders a Turn on button in the off state when passed. */
  onTurnOn?: (mode: TrainLauncherMode) => void;
  /** Today's streak goal is met (any one mode done, D-30): the count badge turns grey. */
  dayComplete?: boolean;
  /** Shows the gold "New" pill beside the name (a mode whose launch notice is still up, D-38). */
  isNew?: boolean;
  /** Replaces the action and the status that follow from `progress` (Sparring). */
  override?: LauncherOverride;
}

const NEW_LABEL = 'New';
/** Shown under the mode name when Start / Resume failed. */
const START_ERROR_COPY = "Couldn't start. Please try again.";

/** The second line, or null when the badge already says it all (a count left). */
function statusLine(progress: TrainModeProgress, startError: boolean): string | null {
  if (progress.state === 'off') return 'Off';
  if (startError) return START_ERROR_COPY;
  if (progress.remaining <= 0) return 'Nothing waiting';
  return null;
}

/** The badge shows the count left while in progress, and while pending only when the server
 * counts it toward the nav badge (`pending` is 0 off a scheduled day). */
function showsBadge(progress: TrainModeProgress): boolean {
  if (progress.remaining <= 0) return false;
  if (progress.state === 'in_progress') return true;
  return progress.state === 'pending' && progress.pending > 0;
}

function startTestId(mode: TrainLauncherMode, action: LauncherAction): string {
  if (mode === 'puzzles') return action === 'resume' ? 'btn-train-resume' : 'btn-train-start';
  return `btn-train-${MODE_COPY[mode].slug}-start`;
}

function defaultAction(progress: TrainModeProgress): LauncherAction {
  if (progress.state === 'in_progress') return 'resume';
  return progress.state === 'pending' ? 'start' : null;
}

export function TrainModeLauncherRow({
  mode,
  progress,
  pointsToday,
  disabled = false,
  starting = false,
  startError = false,
  showRouteDot = false,
  onTurnOn,
  dayComplete = false,
  isNew = false,
  override,
}: TrainModeLauncherRowProps): ReactElement {
  const actions = useTrainTodayActions();
  const copy = MODE_COPY[mode];
  const { state } = progress;
  // A Sparring game in progress can be finished after the mode was switched off.
  const isOff = state === 'off' && override?.action !== 'resume';

  const start = override === undefined ? defaultAction(progress) : override.action;
  let action: ReactElement | null = null;
  const check = state === 'done' && (
    <Check
      className="h-5 w-5 shrink-0 text-win-ink"
      aria-hidden="true"
      data-testid={`train-launcher-check-${copy.slug}`}
    />
  );
  if (isOff) {
    if (onTurnOn !== undefined) {
      action = (
        <Button
          variant="brand-outline"
          className={cn(TRAIN_BUTTON_CLASS, 'min-w-24')}
          onClick={() => onTurnOn(mode)}
          data-testid={`btn-train-launcher-turn-on-${copy.slug}`}
        >
          Turn on
        </Button>
      );
    }
  } else if (start !== null) {
    action = (
      <Button
        // A game on top of a finished day is an offer, not what is due.
        variant={state === 'done' ? 'brand-outline' : 'default'}
        className={cn(TRAIN_BUTTON_CLASS, 'relative min-w-24')}
        disabled={disabled}
        onClick={() => {
          startActionOf(actions, mode)();
          // After the action, which unlocks audio in this tap. Not on Resume, which leads straight into the game.
          if (mode === 'sparring' && start === 'start') playSound('sparring-start');
        }}
        data-testid={startTestId(mode, start)}
      >
        {starting && <Loader2 className="size-4 animate-spin" aria-hidden="true" data-testid="train-start-spinner" />}
        {start === 'resume' ? 'Resume' : 'Start'}
        {showRouteDot && (
          <RouteDot
            testid={mode === 'puzzles' ? 'train-start-notification-dot' : `train-${copy.slug}-start-notification-dot`}
            variant="corner"
          />
        )}
      </Button>
    );
  }

  // A failed start goes before the override's own line.
  const status = override === undefined || isOff || startError ? statusLine(progress, startError) : override.status;
  return (
    <div
      className={cn('flex items-center justify-between gap-3', isOff && 'opacity-60')}
      data-testid={`train-launcher-row-${copy.slug}`}
      data-state={state}
    >
      <div className="flex min-w-0 flex-col justify-center">
        <span className="flex items-center gap-2 text-sm font-semibold">
          {copy.name}
          {isNew && (
            <span
              className={cn(
                'flex h-5 shrink-0 items-center rounded-full px-2 text-sm leading-none font-semibold',
                TRAIN_NEW_MODE_PILL_CLASS,
              )}
              data-testid={`train-launcher-new-${copy.slug}`}
            >
              {NEW_LABEL}
            </span>
          )}
          {showsBadge(progress) && (
            <span
              className={cn(
                'flex h-5 min-w-5 items-center justify-center rounded-full px-1.5 text-sm leading-none font-semibold',
                dayComplete ? TRAIN_NAV_BADGE_DONE_CLASS : TRAIN_NAV_BADGE_DUE_CLASS,
              )}
              data-testid={`train-launcher-badge-${copy.slug}`}
              data-state={dayComplete ? 'done' : 'due'}
            >
              {progress.remaining}
            </span>
          )}
        </span>
        {/* Without a button there is nothing to try again: an older failure does not count then. */}
        {state === 'done' && !(startError && start !== null) ? (
          <span className="text-sm text-muted-foreground" data-testid={`train-launcher-done-${copy.slug}`}>
            {`Done today, ${pointsToday} ${pointsToday === 1 ? 'point' : 'points'}`}
          </span>
        ) : (
          status !== null && (
            <span className="text-sm text-muted-foreground" data-testid={`train-launcher-status-${copy.slug}`}>
              {status}
            </span>
          )
        )}
      </div>
      {check !== false && action !== null ? (
        <div className="flex shrink-0 items-center gap-3">
          {check}
          {action}
        </div>
      ) : (
        check || action
      )}
    </div>
  );
}
