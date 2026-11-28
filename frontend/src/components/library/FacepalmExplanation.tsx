/**
 * The Facepalm score explanation, shared by every surface that shows the score:
 * the Flaws card severity chip popover (FacepalmBadgePopover) and the analysis move-list
 * "??" / "???" glyph (FacepalmGlyphBadge). One copy, so the wording never drifts.
 * 266 D-15: one line names what the blunder loses or misses, in the same words as the analysis
 * move strip and the avatar; a blunder the strip names no type for has no such line.
 */

import { Gauge } from 'lucide-react';
import { FacepalmBlunderIcon } from '@/components/icons/SeverityGlyphIcon';
import {
  FACEPALM_HIGH_CUTOFF,
  type FacepalmAudience,
  facepalmScoreMeaning,
  isFacepalmBlunder,
  toFacepalmPct,
  typeLineSentence,
} from '@/lib/facepalm';
import type { BlunderTypeLine } from '@/types/blunderCheck';

interface FacepalmExplanationProps {
  /** Raw 0..1 facepalm score. */
  score: number;
  /**
   * What the blunder loses or misses, in the strip's and the avatar's four-way wording (266
   * D-15); null (too small a swing to name) leaves the line out.
   */
  typeLine: BlunderTypeLine | null;
  /** Whose blunder it is: switches "your" to "their". Default 'self'. */
  audience?: FacepalmAudience;
}

export function FacepalmExplanation({ score, typeLine, audience = 'self' }: FacepalmExplanationProps) {
  return (
    <>
      <p className="flex items-center gap-1 font-bold">
        <Gauge className="h-3 w-3 shrink-0" aria-hidden="true" />
        Facepalm score {toFacepalmPct(score)}%
      </p>
      {/* 257 D-22: ties the non-standard "???" badge to the 70% cut, on every surface showing the score. */}
      <p className="flex items-center gap-1" data-testid="facepalm-explanation-blunder">
        <FacepalmBlunderIcon className="h-3 w-3 shrink-0" />
        {isFacepalmBlunder(score)
          ? `Facepalm blunder: a facepalm score of ${FACEPALM_HIGH_CUTOFF}% or more.`
          : `${FACEPALM_HIGH_CUTOFF}% or more counts as a facepalm blunder.`}
      </p>
      {typeLine !== null && <p data-testid="facepalm-explanation-type">{typeLineSentence(typeLine)}</p>}
      <p>{facepalmScoreMeaning(audience)}</p>
    </>
  );
}
