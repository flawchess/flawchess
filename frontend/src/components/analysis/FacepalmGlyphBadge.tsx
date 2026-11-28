/**
 * FacepalmGlyphBadge: the move-list glyph of a scored blunder, "??" or "???", opening the shared
 * Facepalm explanation (260-G2: the icon carries the score, there is no chip next to it). A
 * facepalm (score at or above the cut) shows "???" and any other scored blunder "??". 266 D-15:
 * the popover names the type line in the strip's words.
 *
 * Mirrors GemMoveBadge: the shared InfoPopover shell (a span trigger, so no nested
 * <button> inside the mobile move chip) and a wrapper that stops click/pointer
 * propagation so a tap opens the popover instead of navigating to the move.
 */

import { InfoPopover } from '@/components/ui/info-popover';
import { cn } from '@/lib/utils';
import { FacepalmExplanation } from '@/components/library/FacepalmExplanation';
import { BlunderIcon, FacepalmBlunderIcon } from '@/components/icons/SeverityGlyphIcon';
import { facepalmScoreLabel, isFacepalmBlunder } from '@/lib/facepalm';
import type { BlunderTypeLine } from '@/types/blunderCheck';

interface FacepalmGlyphBadgeProps {
  /** Raw 0..1 facepalm score. */
  score: number;
  /** What the blunder loses or misses, named in the popover (266 D-15); null: not named. */
  typeLine: BlunderTypeLine | null;
  /** True when the opponent played the blunder: switches the explanation wording. */
  byOpponent?: boolean;
  /** Size class of the move list's marker glyph. */
  className: string;
  /** Popover testId, also its Umami popover-open target; the Explain bar passes its own. */
  testId?: string;
  /** Vertical alignment of the wrapper in its line; the Explain bar matches its plain glyphs. */
  alignClassName?: string;
}

/** The "??" / "???" glyph of a scored blunder as the trigger of the facepalm score popover. */
export function FacepalmGlyphBadge({
  score,
  typeLine,
  byOpponent = false,
  className,
  testId = 'facepalm-glyph-popover',
  alignClassName = 'align-middle',
}: FacepalmGlyphBadgeProps) {
  // Same predicate as the move list's plain-glyph choice (severityIcon), so the two never disagree.
  const Icon = isFacepalmBlunder(score) ? FacepalmBlunderIcon : BlunderIcon;
  return (
    <span className={cn('inline-flex', alignClassName)} onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}>
      <InfoPopover
        ariaLabel={`${facepalmScoreLabel(score, typeLine)}, what the score means`}
        testId={testId}
        triggerContent={<Icon className={className} />}
        closeOnScroll
      >
        <div className="space-y-1">
          <FacepalmExplanation score={score} typeLine={typeLine} audience={byOpponent ? 'opponent' : 'self'} />
        </div>
      </InfoPopover>
    </span>
  );
}
