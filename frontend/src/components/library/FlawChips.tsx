/**
 * The severity chip and the tactic chips of a flaw card, shared by the Flaw card (Flaws tab) and
 * the Train Archive card, so both explain a flaw the same way. Each chip explains itself on hover
 * or tap (ChipPopover).
 */

import type { ReactNode } from 'react';
import { SeverityBadge } from '@/components/library/SeverityBadge';
import { FacepalmBadgePopover } from '@/components/library/FacepalmBadgePopover';
import { ChipPopover } from '@/components/library/ChipPopover';
import { TacticMotifChip } from '@/components/library/TacticMotifChip';
import { isFacepalmBlunder } from '@/lib/facepalm';
import {
  TACTIC_FAMILY_FOR_MOTIF,
  tacticMotifDefinition,
  tacticMotifLabel,
} from '@/lib/tacticComparisonMeta';
import { cn } from '@/lib/utils';
import type { BlunderTypeLine } from '@/types/blunderCheck';
import type { FacepalmType, FlawSeverity } from '@/types/library';

/** Hover affordance for a chip that is a popover trigger, so it reads as tappable. */
export const FLAW_CHIP_TRIGGER_CLASS = 'transition-all hover:-translate-y-px hover:brightness-(--hover-brightness)';

/** Explanation popover body: "<bold term>: definition". */
export function ChipDefinition({ term, children }: { term: string; children: ReactNode }) {
  return (
    <>
      <span className="font-bold">{term}</span>: {children}
    </>
  );
}

interface FlawSeverityChipProps {
  severity: FlawSeverity;
  gameId: number;
  /** Popover trigger testid; numeric segments only after the prefix (the Umami target). */
  testId: string;
  /** Raw 0..1 facepalm score; null when the blunder is not scored. */
  facepalmScore: number | null;
  facepalmType: FacepalmType | null;
  typeLine: BlunderTypeLine | null;
  /** False where the Library's severity filter does not apply (Train Archive). */
  showActiveFilterRing?: boolean;
}

/**
 * The one severity chip of a flaw (260-G2): "??? Facepalm" for a facepalm blunder, "?? Blunder" for
 * any other blunder, "? Mistake" for a mistake. For a scored blunder (score and type present, 257
 * D-09) it is the trigger of the facepalm popover.
 */
export function FlawSeverityChip({
  severity,
  gameId,
  testId,
  facepalmScore,
  facepalmType,
  typeLine,
  showActiveFilterRing,
}: FlawSeverityChipProps) {
  const scored = severity === 'blunder' && facepalmScore != null && facepalmType != null;
  const badge = (
    <SeverityBadge
      severity={severity}
      count={1}
      gameId={gameId}
      showCount={false}
      showIcon
      showActiveFilterRing={showActiveFilterRing}
      facepalm={isFacepalmBlunder(facepalmScore)}
      className={scored ? FLAW_CHIP_TRIGGER_CLASS : undefined}
    />
  );
  if (!scored) return badge;
  return (
    <FacepalmBadgePopover testId={testId} score={facepalmScore} typeLine={typeLine}>
      {badge}
    </FacepalmBadgePopover>
  );
}

interface FlawTacticChipProps {
  gameId: number;
  /** Popover trigger testid; numeric segments only after the prefix (the Umami target). */
  testId: string;
  motif: string | null;
  orientation: 'missed' | 'allowed';
}

/** A tactic chip, cut off only where the column is too narrow for its label; hover or tap explains the motif. */
export function FlawTacticChip({ gameId, testId, motif, orientation }: FlawTacticChipProps) {
  // A family-less motif has no chip (TacticMotifChip renders nothing), so no empty trigger either.
  if (motif == null || TACTIC_FAMILY_FOR_MOTIF[motif] == null) return null;
  const term = `${orientation}: ${tacticMotifLabel(motif)}`;
  const definition = tacticMotifDefinition(motif);
  return (
    <ChipPopover
      testId={testId}
      ariaLabel={`${term}. ${definition}`}
      content={<ChipDefinition term={term}>{definition}</ChipDefinition>}
    >
      <span className={cn('inline-flex min-w-0 max-w-full rounded-full', FLAW_CHIP_TRIGGER_CLASS)}>
        <TacticMotifChip
          motif={motif}
          gameId={gameId}
          orientation={orientation}
          noTruncate
          fitWidth
        />
      </span>
    </ChipPopover>
  );
}
