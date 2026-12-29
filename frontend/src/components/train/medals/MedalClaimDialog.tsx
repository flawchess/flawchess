/**
 * MedalClaimDialog — the claim-and-celebrate dialog listing every unclaimed
 * weekly medal. Presentational: the host owns fetching and the claim POST,
 * the admin demo renders it from fixtures.
 *
 * Medals of every mode and board sit in one dialog, grouped under a heading per week
 * (newest first), each entry labelled with its mode and board (D-15).
 *
 * Claim, dismiss, chime and confetti are the shared `CelebrationDialog`'s. Both callbacks get the shown keys.
 * Names never appear here, only the viewer's own medals. No analytics event fires for Claim or dismiss: the
 * celebrated_at row is the record.
 */
import type { ReactElement } from 'react';
import { CelebrationDialog } from '@/components/train/CelebrationDialog';
import { MedalIcon } from '@/components/train/medals/MedalIcon';
import { boardValueLabel } from '@/lib/trainLeaderboard';
import {
  MEDAL_POP_STAGGER_MS,
  medalDialogTitle,
  medalEntryLabel,
  groupMedalsByWeek,
  medalKeys,
  weekOfLabel,
} from '@/lib/trainMedals';
import type { MedalWeekGroup } from '@/lib/trainMedals';
import type { MedalKey, UnclaimedMedal } from '@/types/train';

export interface MedalClaimDialogProps {
  open: boolean;
  /**
   * Server order: newest week first, then points, accuracy, blunder-check points, blunder-check
   * score. The dialog groups them by week; the claim posts every key as given.
   */
  medals: readonly UnclaimedMedal[];
  /** Simulated or real mute state; a muted Claim stays silent. */
  muted: boolean;
  /** Simulated or real reduced-motion preference; suppresses confetti and the pop. */
  reducedMotion: boolean;
  onClaim: (keys: MedalKey[]) => void;
  onDismiss: (keys: MedalKey[]) => void;
}

/**
 * Number of entries shown before a week's section: newer weeks come first, so
 * entry indices (and the pop-in stagger) run across the whole dialog.
 */
function entriesBefore(medals: readonly UnclaimedMedal[], weekStart: string): number {
  return medals.filter((entry) => entry.week_start > weekStart).length;
}

interface MedalWeekSectionProps {
  group: MedalWeekGroup;
  weekIndex: number;
  firstEntryIndex: number;
  reducedMotion: boolean;
}

/** One week's heading and its medals; the week is named once instead of on every entry. */
function MedalWeekSection({
  group,
  weekIndex,
  firstEntryIndex,
  reducedMotion,
}: MedalWeekSectionProps): ReactElement {
  return (
    <section className="flex flex-col gap-2" data-testid={`train-medal-dialog-week-${weekIndex}`}>
      <h3 className="text-sm font-medium text-muted-foreground">{weekOfLabel(group.weekStart)}</h3>
      <ul className="flex flex-col gap-3">
        {group.medals.map((entry, offset) => {
          const index = firstEntryIndex + offset;
          return (
            <li
              key={`${entry.week_start}-${entry.board}`}
              className="flex items-center gap-3"
              data-testid={`train-medal-dialog-entry-${index}`}
            >
              <span
                className={reducedMotion ? 'inline-flex' : 'inline-flex animate-medal-pop'}
                style={reducedMotion ? undefined : { animationDelay: `${index * MEDAL_POP_STAGGER_MS}ms` }}
              >
                <MedalIcon kind={entry.medal} className="size-10" />
              </span>
              <div className="flex min-w-0 flex-col">
                <span className="font-medium">{medalEntryLabel(entry.medal, entry.board, entry.shared)}</span>
                <span className="text-sm text-muted-foreground">{boardValueLabel(entry.board, entry.value)}</span>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function MedalClaimDialog({
  open,
  medals,
  muted,
  reducedMotion,
  onClaim,
  onDismiss,
}: MedalClaimDialogProps): ReactElement {
  return (
    <CelebrationDialog
      open={open}
      title={medalDialogTitle(medals.length)}
      testId="train-medal-dialog"
      claimTestId="btn-train-medal-claim"
      sound="game-win"
      muted={muted}
      reducedMotion={reducedMotion}
      onClaim={() => onClaim(medalKeys(medals))}
      onDismiss={() => onDismiss(medalKeys(medals))}
    >
      {groupMedalsByWeek(medals).map((group, weekIndex) => (
        <MedalWeekSection
          key={group.weekStart}
          group={group}
          weekIndex={weekIndex}
          firstEntryIndex={entriesBefore(medals, group.weekStart)}
          reducedMotion={reducedMotion}
        />
      ))}
    </CelebrationDialog>
  );
}
