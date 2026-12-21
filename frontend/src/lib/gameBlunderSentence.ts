/**
 * gameBlunderSentence — the avatar's line about the game blunder (Phase 264), for the
 * personalized puzzle reveal and the blunder-check solution: "Ne7 ???: allowed fork in 2, loses
 * material." The subject (move and quality icon) is rendered by `GameMoveLine`; this module
 * resolves what follows the colon.
 *
 * One pure resolver from (tag slots, type line) to the line's parts. Both surfaces render the
 * parts with `GameMoveLine`; neither keeps its own copy table for these lines (D-09). The
 * reference for every sentence is the seed's list "Possible Sentences And Their Conditions"
 * (rows T1-T6, P1-P6, C1-C14), which the table-driven test walks.
 *
 * - Tag part: every visible tag as the analysis move strip writes it (`tacticSlotsText`),
 *   missed first (D-12, D-18). The slots arrive already nulled by the server gate; the strip's
 *   family guard runs inside `tacticSlotsText`.
 * - Depth cut, avatar only (D-10): a tag shown as "in 6" or deeper is left out, unless it is a
 *   checkmate. The strip itself is unchanged.
 * - Type part: what the blunder loses or misses (D-15). A checkmate tag suppresses the type
 *   part on the same side (D-17), so checkmate is never said twice; a hanging-piece tag
 *   suppresses the material type part on the same side (D-21, owner 2026-11-28).
 * - Score part (D-23 and D-25, owner 2026-11-28, partly reversing D-11), on every scored blunder:
 *   what kind of blunder it was, in three bands at the app's two existing cuts, with the
 *   score: "a natural blunder (facepalm score 23%)" below 50%, "a fairly obvious blunder (...)"
 *   up to 69%, "a facepalm blunder (...)" from the 70% "???" cut. The bands name the blunder, not
 *   the puzzle (owner, 2026-12-21): "hard to spot" under an easy puzzle read as the puzzle being
 *   hard. After a tag or a type part it is its own sentence ("allowed fork in 1, loses material.
 *   A natural blunder (facepalm score 14%)"), alone it
 *   is the line's only item. When the bubble already says how hard it was (blunder check's
 *   "hard to catch" line, same 50% cut) the band word is dropped: "facepalm score 23%". It is
 *   always last and never changes the tag or type wording.
 * - Nothing known: no parts, and the caller renders no line and no divider (D-05). With the
 *   score part only an unscored blunder ends here.
 */

import {
  NO_SHOWN_TAG,
  shownTagKind,
  tacticSlotsText,
  typePartCovered,
  type ExplainOrientation,
  type ShownTagKind,
  type TacticSlotInput,
} from '@/lib/explainBar';
import { FACEPALM_HARD_TO_SPOT_BELOW, FACEPALM_HIGH_CUTOFF, toFacepalmPct, typeLinePartText } from '@/lib/facepalm';
import { resolveVisibleTactic } from '@/lib/tacticComparisonMeta';
import type { TrainMoveQuality } from '@/lib/trainArrows';
import type { BlunderTypeLine } from '@/types/blunderCheck';
import type { FacepalmType } from '@/types/library';

/**
 * The line's fallback subject when the move's SAN is unknown. Normally the line starts with its
 * label and the move with its quality icon ("In your game: Ne7 ??? ...", see GAME_MOVE_LABEL).
 */
export const GAME_MOVE_FALLBACK_SUBJECT = 'Game move';

/**
 * The label before the move (owner, 2026-12-21): a bare "Ne7 ???: ..." under the verdict did not
 * say it was the game move, and right after the user's own move it read as being about that one.
 * "In your game" only for the user's own game (`GameMoveHead.ownGame`): a red herring or a
 * foreign puzzle is another player's game.
 */
export const GAME_MOVE_LABEL = { own: 'In your game:', other: 'In the game:' } as const;

/** The deepest tag the avatar comments on, as the number the user sees ("in 5"). */
export const MAX_COMMENTED_TACTIC_DEPTH = 5;

const PART_SEPARATOR = ', ';

/** Between the tag and type parts and the score, which starts its own sentence (D-25). */
const SENTENCE_SEPARATOR = '. ';

/** The line's subject: the game move and how it is badged. */
export interface GameMoveHead {
  /** The move's SAN; null (unknown) falls back to "Game move". */
  san: string | null;
  /** The move's quality as the Game chip shows it; null while the engine has not graded it. */
  quality: TrainMoveQuality | null;
  /**
   * The blunder's facepalm score, raw 0..1; null when unscored. Picks "???" over "??"
   * (`isFacepalmBlunder`) and, with the type, makes the badge open the facepalm popover (D-23).
   */
  facepalmScore: number | null;
  /** The blunder's facepalm type; with the score it makes the badge a popover. Null when unknown. */
  facepalmType: FacepalmType | null;
  /** What the blunder loses or misses, named in the popover (266 D-15); null: not named. */
  facepalmTypeLine: BlunderTypeLine | null;
  /** Someone else's blunder (a foreign puzzle or window): the popover says "their level". */
  byOther: boolean;
  /** The move is from the user's own game: the label says "In your game" (GAME_MOVE_LABEL). */
  ownGame: boolean;
}

/** A head with no move and no badge: no line (false alarms, herrings). */
export const NO_GAME_MOVE_HEAD: GameMoveHead = {
  san: null,
  quality: null,
  facepalmScore: null,
  facepalmType: null,
  facepalmTypeLine: null,
  byOther: false,
  ownGame: false,
};

export interface GameBlunderInput {
  /** The two tag slots as the server sent them (already gated; null: not shown). */
  allowedTactic: TacticSlotInput | null;
  missedTactic: TacticSlotInput | null;
  typeLine: BlunderTypeLine | null;
  /** The blunder's facepalm score (raw 0..1); spoken only when nothing else is (D-23). */
  facepalmScore: number | null;
  /**
   * The bubble already says how hard the blunder was to catch (blunder check's hard-to-catch
   * line): the score part then drops its band word. Omitted: false.
   */
  difficultySaid?: boolean;
}

/**
 * One item of the line: a tag in its strip colour, the type part in the text colour, or the
 * facepalm score, always last (its own sentence after a tag or a type part).
 */
export type GameBlunderPart =
  | { kind: 'tactic'; orientation: ExplainOrientation; text: string }
  | { kind: 'type'; text: string }
  | { kind: 'score'; text: string };

/** What kind of blunder it was, by the whole-percent score (D-23); the top band is the app's
 * "facepalm blunder" (the "???" badge). */
function spotBand(pct: number): string {
  if (pct < FACEPALM_HARD_TO_SPOT_BELOW) return 'a natural blunder';
  return pct < FACEPALM_HIGH_CUTOFF ? 'a fairly obvious blunder' : 'a facepalm blunder';
}

/**
 * The score part: its band word and the score, or the score alone when the band is said already.
 * Capitalized when it starts its own sentence after a tag or a type part (D-25).
 */
function facepalmScoreText(score: number, difficultySaid: boolean, ownSentence: boolean): string {
  // Floored like every shown facepalm percent, so the band and the number never disagree.
  const pct = toFacepalmPct(score);
  const scoreText = `facepalm score ${pct}%`;
  const text = difficultySaid ? scoreText : `${spotBand(pct)} (${scoreText})`;
  return ownSentence ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

interface CommentedSlot extends ShownTagKind {
  slot: TacticSlotInput | null;
}

/** A slot after the avatar's cuts: the slot itself, null when left out, and whether it is a checkmate. */
function commentedSlot(
  orientation: ExplainOrientation,
  slot: TacticSlotInput | null,
): CommentedSlot {
  const hidden = { slot: null, ...NO_SHOWN_TAG };
  if (slot === null) return hidden;
  const visible = resolveVisibleTactic(orientation, slot.motif, slot.depth);
  if (visible === null) return hidden;
  const kind = shownTagKind(visible.motifLabel);
  const tooDeep = visible.depthLabel !== null && Number(visible.depthLabel) > MAX_COMMENTED_TACTIC_DEPTH;
  return tooDeep && !kind.isCheckmate ? hidden : { slot, ...kind };
}

/**
 * The line's items in order: tags (missed first), the type part, then the facepalm score on a
 * scored blunder; empty: no line.
 */
export function gameBlunderParts(input: GameBlunderInput): GameBlunderPart[] {
  const parts = tagAndTypeParts(input);
  if (input.facepalmScore === null) return parts;
  const text = facepalmScoreText(input.facepalmScore, input.difficultySaid ?? false, parts.length > 0);
  return [...parts, { kind: 'score', text }];
}

/** The tags and the type part; the score never enters here, so it cannot change their wording. */
function tagAndTypeParts(input: GameBlunderInput): GameBlunderPart[] {
  const missed = commentedSlot('missed', input.missedTactic);
  const allowed = commentedSlot('allowed', input.allowedTactic);
  const parts: GameBlunderPart[] = tacticSlotsText(missed.slot, allowed.slot).map((tactic) => ({
    kind: 'tactic',
    ...tactic,
  }));
  if (input.typeLine === null) return parts;
  if (!typePartCovered(input.typeLine, missed, allowed)) parts.push({ kind: 'type', text: typeLinePartText(input.typeLine) });
  return parts;
}

/**
 * The separator before a part: none before the first, ", " between tags and the type part, and
 * ". " before the score, which starts its own sentence (D-25).
 */
export function gameBlunderSeparator(part: GameBlunderPart, index: number): string {
  if (index === 0) return '';
  return part.kind === 'score' ? SENTENCE_SEPARATOR : PART_SEPARATOR;
}

/**
 * The whole line as plain text, without the quality icon ("Ne7: allowed fork in 2, loses
 * material."); null without parts. `san` null falls back to "Game move".
 */
export function gameBlunderSentence(parts: readonly GameBlunderPart[], san: string | null = null): string | null {
  if (parts.length === 0) return null;
  const body = parts.map((part, index) => gameBlunderSeparator(part, index) + part.text).join('');
  return `${san ?? GAME_MOVE_FALLBACK_SUBJECT}: ${body}.`;
}
