/**
 * sparringBelts: the belts of Sparring as text (Phase 291, SEED-261228-b3t). Each of the nine rows of bots
 * has a ladder of eight colours above the white belt everyone starts with; the server decides what a game earns (`app/services/sparring_belts.py`).
 */

import { BELT_LADDER, SCORE_FULL_GAME_POINTS } from '@/generated/sparring';
import {
  RUNGS,
  personaCalibratedElo,
  personaRatingIsLowerLimit,
  personasForRung,
} from '@/lib/personas/personaRegistry';
import type { Rung } from '@/lib/personas/personaRegistry';
import { notRankedReason } from '@/lib/sparringCopy';
import type { PlayerRating } from '@/lib/sparringRating';
import type { BeltColor, EarnedBelt, SparringBelt, SparringBeltKey, SparringGameBelt } from '@/types/sparring';

/** The rating on a belt is rounded to this: the four bots of a row differ by up to 200. */
const ROW_RATING_STEP = 200;

/** A colour to aim for, with the Score % a win needs. */
export interface BeltAim {
  belt: EarnedBelt;
  score: number;
}

const LADDER: readonly BeltAim[] = BELT_LADDER.map(([belt, score]) => ({ belt, score }));

/** The place on the ladder; -1 for white, which is below it. */
function rankOf(belt: BeltColor): number {
  return LADDER.findIndex((step) => step.belt === belt);
}

/** The colour after this one; null after black. */
export function nextAim(belt: BeltColor): BeltAim | null {
  return LADDER[rankOf(belt) + 1] ?? null;
}

/** The highest colour of a row, white without an earned one. */
export function currentBelt(belts: readonly SparringBelt[], rung: Rung): BeltColor {
  return bestBelt(belts.filter((entry) => entry.rung === rung)).belt;
}

/** The highest colour of the list, the stronger row if two have it. White belongs to no row. */
function bestBelt(belts: readonly SparringBeltKey[]): { belt: BeltColor; rung: Rung | null } {
  return belts.reduce<{ belt: BeltColor; rung: Rung | null }>(
    (best, { belt, rung }) => {
      const lead = rankOf(belt) - rankOf(best.belt);
      return lead > 0 || (lead === 0 && rung > (best.rung ?? 0)) ? { belt, rung } : best;
    },
    { belt: 'white', rung: null },
  );
}

/** A row at the player's level: at least one of its bots counts for the leaderboards, or there is no rating. */
function isRowAtLevel(rung: Rung, playerRating: PlayerRating | null): boolean {
  return personasForRung(rung).some((bot) => notRankedReason(bot, playerRating) !== 'bot_too_weak');
}

/** The weakest row at the player's level; null without a rating, when no row counts. */
export function firstRankedRow(playerRating: PlayerRating | null): Rung | null {
  if (playerRating === null) return null;
  return RUNGS.find((rung) => isRowAtLevel(rung, playerRating)) ?? null;
}

/** The belt on the Sparring card: the best one of the rows at the player's level, those with a bot that counts
 * for the leaderboards. Otherwise the card would reward hunting colours against weak bots. Without a rating
 * the level is unknown and there is no leaderboard to neglect, so every row counts. */
export function cardBelt(
  belts: readonly SparringBeltKey[],
  playerRating: PlayerRating | null,
): { belt: BeltColor; rung: Rung | null } {
  return bestBelt(belts.filter(({ rung }) => isRowAtLevel(rung, playerRating)));
}

/** The belts of the list with no higher one of their row in it: only those have a next one to name. */
export function isRowsHighest(entry: SparringBeltKey, all: readonly SparringBeltKey[]): boolean {
  return !all.some((other) => other.rung === entry.rung && rankOf(other.belt) > rankOf(entry.belt));
}

/** The strength on the belt: the average of the row's labels, "2400+" for the top row. */
export function rowRating(rung: Rung): string {
  const bots = personasForRung(rung);
  const average = bots.reduce((sum, bot) => sum + personaCalibratedElo(bot), 0) / bots.length;
  const rounded = Math.round(average / ROW_RATING_STEP) * ROW_RATING_STEP;
  return bots.some(personaRatingIsLowerLimit) ? `${rounded}+` : `${rounded}`;
}

/** 'Green belt'. */
export function beltName(belt: BeltColor): string {
  return `${belt.charAt(0).toUpperCase()}${belt.slice(1)} belt`;
}

/** 'Next: blue from 75%'; null with black earned. */
export function rowAimCopy(current: BeltColor): string | null {
  const aim = nextAim(current);
  return aim === null ? null : `Next: ${aim.belt} from ${aim.score}%`;
}

/** The setup dialog's line: 'Next belt: green, from 70%'. */
export function setupBeltCopy(current: BeltColor): string {
  const aim = nextAim(current);
  return aim === null ? 'Black belt, the top of this row' : `Next belt: ${aim.belt}, from ${aim.score}%`;
}

/** What comes after this belt, in the dialog that celebrates it. */
export function celebrationAimCopy(belt: EarnedBelt, rung: Rung): string {
  const aim = nextAim(belt);
  if (aim !== null) return `Next: ${aim.belt} belt, with a Score % of ${aim.score} or more.`;
  const nextRung = RUNGS[RUNGS.indexOf(rung) + 1];
  return nextRung === undefined
    ? 'The top belt of the strongest bots.'
    : `The top belt of this row. Next row: ${rowRating(nextRung)}.`;
}

/** 'You earned a belt!' / 'You earned 2 belts!'. */
export function beltDialogTitle(count: number): string {
  return count === 1 ? 'You earned a belt!' : `You earned ${count} belts!`;
}

/** The result dialog's line about the belt of a won game. */
export function gameBeltCopy(
  { outcome, belt }: SparringGameBelt,
  score: { percentage: number | null; possible: number },
): string {
  switch (outcome) {
    case 'earned':
      return `You earned the ${belt} belt.`;
    case 'checks_off':
      return 'No belt: that takes all three checks.';
    case 'too_short':
      return `No belt: ${score.possible} possible points, it needs ${SCORE_FULL_GAME_POINTS}.`;
    case 'too_low': {
      const needed = LADDER[rankOf(belt)]?.score ?? 0;
      return `No belt: ${belt} needs ${needed}%, you had ${score.percentage ?? 0}%.`;
    }
  }
}
