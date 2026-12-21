/**
 * Facepalm score units, the stats cut and the shared copy.
 *
 * UNIT: the facepalm score is a 0..1 probability; the UI shows it as a whole percent,
 * rounded DOWN (toFacepalmPct), clamped to FACEPALM_PCT_MIN..FACEPALM_PCT_MAX.
 *
 * The facepalm dimension is a cut (FACEPALM_HIGH_CUTOFF), not a range: a blunder at or
 * above it is a facepalm blunder (isFacepalmBlunder). The former range filter, its
 * presets and its summary are gone (Phase 260 D-10).
 */

import type { BlunderTypeLine } from '@/types/blunderCheck';

// ─── Named constants (no magic numbers) ─────────────────────────────────────

/** Lower bound of the whole-percent scale toFacepalmPct clamps to. */
export const FACEPALM_PCT_MIN = 0;

/** Upper bound of the whole-percent scale toFacepalmPct clamps to. */
export const FACEPALM_PCT_MAX = 100;

/**
 * The facepalm cut (whole percent, UI cutoff): a blunder scoring at or above it is a facepalm
 * blunder, the Facepalm tag. It is also the stats cut: the Flaws Timeline facepalm band and the
 * Facepalm rows name it. The backend FACEPALM_STATS_MIN is pinned to the same 70% by test.
 */
export const FACEPALM_HIGH_CUTOFF = 70;

/**
 * Below this whole percent a blunder is "a natural blunder" in the avatar's game-move line (264
 * D-23). The backend HARD_TO_CATCH_SCORE_BELOW (blunder check's "hard to catch" line) is pinned
 * to the same 50% by test, so the two never disagree in one bubble.
 */
export const FACEPALM_HARD_TO_SPOT_BELOW = 50;

/**
 * 257 D-20: the info popovers of the Facepalm blunders card and the Flaws Timeline facepalm
 * band. What a facepalm blunder is, plus the training pointer ("trains you to spot them", not a
 * promise to reduce them: no training effect is measured). No link, since a hover popover cannot
 * be pinned to click it.
 */
const FACEPALM_DEFINITION = `blunders that should have been easy to see for a player at your level`;
const FACEPALM_TRAINING = 'Blunder Check trains you to spot them before you move.';
export const FACEPALM_CARD_INFO = `Facepalm blunders are ${FACEPALM_DEFINITION}: our model gives them a facepalm score of ${FACEPALM_HIGH_CUTOFF}% or more. ${FACEPALM_TRAINING}`;
/** Shown in place of the comparison when too few of either side's blunders are scored. */
export const FACEPALM_LOW_COVERAGE_NOTE =
  'Not enough blunders in these games have a facepalm score yet to compare you with your opponents.';
export const FACEPALM_TIMELINE_INFO = `The darker band shows facepalm blunders: ${FACEPALM_DEFINITION} (facepalm score of ${FACEPALM_HIGH_CUTOFF}% or more). ${FACEPALM_TRAINING}`;

/** Whose blunder the score is explained for; picks the level word. */
export type FacepalmAudience = 'self' | 'opponent';

const FACEPALM_AUDIENCE_LEVEL: Record<FacepalmAudience, string> = {
  self: 'your',
  opponent: 'their',
};

/**
 * What the facepalm score means, in one sentence. Shared by the score popover
 * (FacepalmExplanation) and any other copy that explains the score, so they never drift.
 * `audience` picks the level word: 'self' (your blunder) or 'opponent' (their blunder).
 */
export function facepalmScoreMeaning(audience: FacepalmAudience = 'self'): string {
  const level = FACEPALM_AUDIENCE_LEVEL[audience];
  return `A high facepalm score tells you the blunder should have been easy to see for a player at ${level} level, a low one that it was probably hard to see.`;
}

/** Multiplier turning a 0..1 score into a percent. */
const FACEPALM_PCT_SCALE = 100;

/**
 * Whole percent shown in the facepalm popover, the eval chart tooltip and the Explain bar for a
 * raw 0..1 score. Rounded DOWN so the shown percent never reads above the score (0.697 shows 69%, below
 * the 70% cut). The backend compares the unrounded score to FACEPALM_STATS_MIN, which
 * agrees with this floor at the cut. Clamped to 0..100.
 */
export function toFacepalmPct(score: number): number {
  const pct = Math.floor(score * FACEPALM_PCT_SCALE);
  return Math.max(FACEPALM_PCT_MIN, Math.min(FACEPALM_PCT_MAX, pct));
}

/**
 * True when a blunder's score makes it a facepalm blunder (the "???" badge): the floored chip
 * percent reaches FACEPALM_HIGH_CUTOFF, the same cut the KPI tile, card and timeline band count.
 */
export function isFacepalmBlunder(score: number | null | undefined): boolean {
  return score != null && toFacepalmPct(score) >= FACEPALM_HIGH_CUTOFF;
}

// ─── Type line copy (Phase 264 D-15, shared since Phase 266 D-15) ────────────

/**
 * What a blunder loses or misses, in the avatar's four-way wording. One table for the avatar's
 * game-move line, the analysis move strip, the eval chart tooltip and the facepalm popover, so a
 * blunder reads the same on every surface.
 */
const TYPE_PART_COPY: Record<BlunderTypeLine, string> = {
  allowed_material: 'loses material',
  allowed_mate: 'allows checkmate',
  missed_material: 'missed a material win',
  missed_mate: 'missed checkmate',
};

/** The type line as a part of a longer line ("loses material"). */
export function typeLinePartText(typeLine: BlunderTypeLine): string {
  return TYPE_PART_COPY[typeLine];
}

/** The type line as its own sentence, for the facepalm popover ("Loses material."). */
export function typeLineSentence(typeLine: BlunderTypeLine): string {
  const text = TYPE_PART_COPY[typeLine];
  return `${text.charAt(0).toUpperCase()}${text.slice(1)}.`;
}

/**
 * The accessible name of a facepalm popover trigger: "Facepalm blunder, facepalm score N%" on a
 * facepalm blunder and "Blunder, facepalm score N%" on any other scored blunder, so a screen
 * reader never calls an ordinary blunder a facepalm, followed by the type line when the blunder
 * has one (", loses material"). Shared by the Flaws card chip and the analysis move-list glyph
 * (plan 260-09) so the two never drift.
 */
export function facepalmScoreLabel(score: number, typeLine: BlunderTypeLine | null): string {
  const pct = toFacepalmPct(score);
  const head = isFacepalmBlunder(score) ? 'Facepalm blunder' : 'Blunder';
  const typeName = typeLine === null ? '' : `, ${TYPE_PART_COPY[typeLine]}`;
  return `${head}, facepalm score ${pct}%${typeName}`;
}
