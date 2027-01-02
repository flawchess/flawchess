/**
 * botDrawGate — the draw and resign decisions of a bot game, as pure
 * functions. The module answers whether the bot accepts a user offer
 * (`wouldBotAcceptDraw`), whether it offers a draw itself
 * (`wouldBotOfferDraw`), and whether the bot resigns (`wouldBotResign`, by the
 * bars `botResignPolicy` picks for the game). Unstyled bots use contempt 0.
 *
 * The user-button throttle (`canOfferDraw`) and the accept gate are separate
 * exported functions, never folded into one boolean/enum — "can the user
 * click Offer draw right now" (a cooldown counter that persists across the
 * whole game) and "would the bot accept THIS offer" (an eval+endgame gate
 * evaluated fresh at each click) have different lifecycles and must stay
 * independently testable.
 *
 * A styled bot's draw-accept target may be shifted off dead-center 0.5 by a
 * signed `contempt` knob. Unstyled bots keep the unshifted behavior by
 * construction — `contempt` defaults to its no-op value 0. Resigning is the
 * player's choice per game (`BotGameSettings.botMayResign`).
 */

import type { Chess } from 'chess.js';

import type { BotStyleParams } from '@/lib/engine/botStyle';

/** User moves required after a declined draw offer before offering again. */
export const DRAW_OFFER_COOLDOWN_MOVES = 5;

/** Near-equal band around a 0.5 expected score for the bot to consider a draw. */
export const DRAW_ACCEPT_SCORE_BAND = 0.05;

/** Fallback endgame-gate fullmove threshold used when queens are still on the board. */
export const DRAW_ACCEPT_MIN_FULLMOVE = 40;

/**
 * Earliest fullmove at which a styled bot is permitted to resign, even
 * if its score and hysteresis counter already qualify. Mirrors
 * DRAW_ACCEPT_MIN_FULLMOVE's role as a fallback "don't judge an unsettled
 * early position" gate — a losing opening shouldn't trigger a resignation
 * before the game has had a chance to develop. [ASSUMED] hand-tuned; retune
 * in place if resignations feel premature.
 */
export const RESIGN_MIN_FULLMOVE = 20;

/**
 * Number of consecutive own turns the bot's score must stay at or below its
 * resign threshold before wouldBotResign returns true. Used as is by custom
 * bots (`CUSTOM_BOT_RESIGN_POLICY`); every style bundle sets its own
 * `hysteresisFloor`, hand-tuned around this value (`botStyleBundles.ts`'s
 * cross-style ordering assertions compare against it). [ASSUMED] hand-tuned to
 * avoid resigning off a single bad move; retune in place.
 */
export const RESIGN_HYSTERESIS_TURNS = 4;

/** When a bot gives a game up: its own expected score at or below `threshold`
 * for `hysteresisFloor` of its turns in a row. */
export interface BotResignPolicy {
  threshold: number;
  hysteresisFloor: number;
}

/** Custom bots have no style, so they get the normal bar, the Attackers' (0.12
 * is about -5). A test pins the two together. */
export const CUSTOM_BOT_RESIGN_POLICY: BotResignPolicy = {
  threshold: 0.12,
  hysteresisFloor: RESIGN_HYSTERESIS_TURNS,
};

/** The switch in the bot dialogs is on until the player turns it off. */
export const DEFAULT_BOT_MAY_RESIGN = true;

/** In a game from a chosen position the switch starts off (Phase 293 D-06): from a won position
 * past move 20 the bot would resign after 3 to 5 of its turns. */
export const POSITION_BOT_MAY_RESIGN = false;

/**
 * The bars this game's bot resigns by, or `null` when it never does: the player
 * turned the switch off. With the switch on a styled bot keeps its style's own
 * bars, so a Grinder still plays (almost) to mate.
 */
export function botResignPolicy(
  style: BotStyleParams | undefined,
  mayResign: boolean = DEFAULT_BOT_MAY_RESIGN,
): BotResignPolicy | null {
  if (!mayResign) return null;
  return style ?? CUSTOM_BOT_RESIGN_POLICY;
}

/**
 * Whether the draw-offer button is currently clickable — true once at
 * least DRAW_OFFER_COOLDOWN_MOVES of the user's own moves have passed since
 * the last decline. This gates the BUTTON, not whether the bot would accept
 * — kept fully independent of wouldBotAcceptDraw's eval+endgame decision.
 */
export function canOfferDraw(movesSinceLastDecline: number): boolean {
  return movesSinceLastDecline >= DRAW_OFFER_COOLDOWN_MOVES;
}

/** True once neither side has a queen left on the board. */
function queensAreOff(chess: Chess): boolean {
  return chess.board().every((row) => row.every((piece) => piece?.type !== 'q'));
}

/**
 * Whether the bot would accept a draw offer RIGHT NOW.
 *
 * `rootPracticalScore` is a SENTINEL-BEARING parameter:
 * - `null` = the bot has not evaluated any position yet this game. It must
 *   NOT accept — a draw is a game-ending decision and the bot may never make
 *   one off a number it never computed. Refused immediately, before the board
 *   is even looked at. There is deliberately no numeric default here: the
 *   opening book runs zero Stockfish evals for the whole book window,
 *   so this sentinel is genuinely reachable — and because the endgame gate
 *   below opens on queens-off ALONE, and the shipped ECO corpus contains
 *   queens-off lines inside the book's ply cap (openings.tsv:1065, the
 *   Caro-Kann Endgame Variation, has queens off by ply 9), a `0.5` default
 *   would sit dead-center in DRAW_ACCEPT_SCORE_BAND and hand out a draw in a
 *   position the bot never looked at.
 * - a number = a real root practicalScore from the bot's own last search
 *   (the same 0-1 expected score it already computed — reuse it, do NOT run a
 *   fresh grade).
 *
 * `contempt` is an optional signed shift, in expected-score
 * units, off the dead-center 0.5 accept target — `drawValue = 0.5 + contempt`.
 * Positive contempt (e.g. Grinder) moves the target ABOVE 0.5, so the bot
 * must be genuinely ahead before a position counts as "near-equal enough to
 * accept" (it wants more than dead-equal before it settles). Negative
 * contempt (e.g. Wall) moves the target BELOW 0.5, so a slightly-worse
 * position can still be accepted. The band WIDTH (`DRAW_ACCEPT_SCORE_BAND`)
 * is unchanged — contempt shifts the center only, never widens or narrows
 * the window. Defaults to `0`, which reduces `drawValue` back to `0.5` —
 * byte-identical to the pre-182 behavior for every existing 2-arg caller.
 *
 * With a real score, BOTH must hold: (1) it is near the (possibly shifted)
 * draw value (within DRAW_ACCEPT_SCORE_BAND), and (2) the position is past an
 * endgame/material gate — queens off the board, OR the fullmove number has
 * reached DRAW_ACCEPT_MIN_FULLMOVE as a fallback for queens-still-on
 * positions. An early, lifeless-but-equal position correctly returns false:
 * the endgame gate hasn't opened yet, so play continues.
 */
export function wouldBotAcceptDraw(
  rootPracticalScore: number | null,
  chess: Chess,
  contempt = 0,
): boolean {
  // Not-yet-evaluated: refuse before anything else (see the sentinel note above).
  if (rootPracticalScore === null) return false;

  // Don't use `0.5 - contempt`: it inverts every style's documented
  // draw-accept behavior (positive contempt would produce a BELOW-0.5
  // target — accepting off a losing score — and negative contempt an
  // ABOVE-0.5 target). `rootPracticalScore` is the
  // bot's own-POV expected score (higher = better for the bot), so a
  // "wants more before settling" style (positive contempt, e.g. Grinder)
  // must raise the target ABOVE 0.5, and a "settles for less" style
  // (negative contempt, e.g. Wall) must lower it BELOW 0.5 — i.e. `+`.
  const drawValue = 0.5 + contempt; // Contempt shifts the accept target, never the band width.
  const isNearEqual = Math.abs(rootPracticalScore - drawValue) <= DRAW_ACCEPT_SCORE_BAND;
  if (!isNearEqual) return false;

  return queensAreOff(chess) || chess.moveNumber() >= DRAW_ACCEPT_MIN_FULLMOVE;
}

/**
 * Near-equal band around the
 * (possibly contempt-shifted) draw target the BOT itself uses when deciding
 * whether to OFFER a draw. Independent of `DRAW_ACCEPT_SCORE_BAND` by
 * construction (no gate here may blindly reuse another gate's
 * value) but currently tuned to the same width — offering and accepting
 * should agree on what counts as a legitimately equal position, and there is
 * no signal yet that the offer trigger needs a tighter/looser window. Retune
 * in place if bots offer draws that feel premature or too rare relative to
 * their own accept behavior. [ASSUMED] hand-tuned; retune in place.
 */
export const BOT_DRAW_OFFER_SCORE_BAND = 0.05;

/**
 * Earliest fullmove at which a bot is permitted
 * to OFFER a draw, even if its score and cooldown already qualify. Picked
 * independently from `DRAW_ACCEPT_MIN_FULLMOVE` (40) and `RESIGN_MIN_FULLMOVE`
 * (20): offering is a bot-INITIATED, declarative action (stronger than merely
 * tolerating a user's offer or an ongoing loss), so it sits between the two —
 * later than a resignation floor (a losing bot shouldn't need to wait as long
 * to give up as an equal bot needs to wait to propose a truce), earlier than
 * the accept fallback (a bot doesn't need to wait for `wouldBotAcceptDraw`'s
 * full endgame-adjacent floor before it's willing to PROPOSE, only before it
 * accepts one). [ASSUMED] hand-tuned; retune in place if offers feel
 * premature or too late relative to how a real opponent would propose one.
 */
export const BOT_DRAW_OFFER_MIN_FULLMOVE = 30;

/**
 * Minimum number of the BOT's OWN moves that must pass
 * between two successive outgoing offers. This is a SEPARATE counter from
 * `DRAW_OFFER_COOLDOWN_MOVES` (which throttles the USER's offer BUTTON) —
 * `movesSinceOwnOffer` is caller-owned (mirrors `wouldBotResign`'s
 * caller-owned hysteresis counter; `useBotGameDrawOffer.ts` owns the ref),
 * incremented each bot turn and reset to 0 whenever the bot itself offers. [ASSUMED]
 * hand-tuned to prevent offer spam every few moves; retune in place.
 */
export const BOT_DRAW_OFFER_COOLDOWN_MOVES = 6;

/**
 * Whether a styled bot would
 * OFFER a draw RIGHT NOW — the outgoing counterpart to `wouldBotAcceptDraw`
 * (which only answers "would the bot accept a USER-initiated offer"). A
 * pure predicate over its four arguments — it holds NO state itself (mirrors
 * `wouldBotResign`): the own-offer cooldown counter
 * (`movesSinceOwnOffer`) is the CALLER's job (`useBotGameDrawOffer.ts`
 * owns the ref, reset by `resetDrawOfferState()`),
 * never read from or written to module-level state here. Calling this
 * function twice with identical arguments always yields the identical
 * result.
 *
 * `rootPracticalScore` is the SAME sentinel-bearing parameter as
 * `wouldBotAcceptDraw`/`wouldBotResign`'s: `null` means the bot has not
 * evaluated any position yet this game (the opening book's
 * zero-Stockfish-eval window). It is refused FIRST and UNCONDITIONALLY,
 * before any other argument is even looked at — a bot must never propose a
 * game-ending offer off a score it never computed.
 *
 * `contempt` is the SAME signed knob `wouldBotAcceptDraw`
 * already reads off `BotStyleParams` — no new field is added. `drawValue =
 * 0.5 + contempt`, exactly mirroring the accept gate's shift direction: a
 * positive-contempt style (e.g. Grinder, "wants more than dead-equal") needs
 * a score genuinely above 0.5 before it will even PROPOSE a draw, so it
 * offers far more rarely; a negative-contempt style (e.g. Wall, "settles for
 * less") will propose off a slightly-worse-than-equal score, so it offers
 * more readily. The band WIDTH (`BOT_DRAW_OFFER_SCORE_BAND`) is unchanged by
 * contempt — it shifts the center only.
 *
 * With a real score, ALL of the following must hold for an offer:
 * 1. `Math.abs(rootPracticalScore - drawValue) <= BOT_DRAW_OFFER_SCORE_BAND`
 *    — the position is near the (possibly shifted) draw target.
 * 2. `chess.moveNumber() >= BOT_DRAW_OFFER_MIN_FULLMOVE` — the game is past
 *    its own early-development floor.
 * 3. `movesSinceOwnOffer >= BOT_DRAW_OFFER_COOLDOWN_MOVES` — enough of the
 *    bot's own moves have passed since it last offered (no spam).
 */
export function wouldBotOfferDraw(
  rootPracticalScore: number | null,
  chess: Chess,
  contempt: number,
  movesSinceOwnOffer: number,
): boolean {
  // Not-yet-evaluated: refuse before anything else (matches wouldBotAcceptDraw/wouldBotResign's sentinel discipline).
  if (rootPracticalScore === null) return false;

  const drawValue = 0.5 + contempt; // Same shift direction as wouldBotAcceptDraw's target.
  const isNearEqual = Math.abs(rootPracticalScore - drawValue) <= BOT_DRAW_OFFER_SCORE_BAND;

  return (
    isNearEqual &&
    chess.moveNumber() >= BOT_DRAW_OFFER_MIN_FULLMOVE &&
    movesSinceOwnOffer >= BOT_DRAW_OFFER_COOLDOWN_MOVES
  );
}

/**
 * Whether the bot would resign RIGHT
 * NOW. A pure predicate over its five arguments — it holds NO state itself.
 * The hysteresis counter (`consecutiveLowTurns`) is the CALLER's job:
 * `useBotGameDrawOffer.ts` owns a per-game ref (`bumpConsecutiveLowScoreTurns`)
 * and resets it in `resetDrawOfferState()` when a new game starts.
 * This function never reads or writes any external or module-level state,
 * so calling it twice with identical arguments always yields the identical
 * result (idempotent).
 *
 * `rootPracticalScore` is the SAME sentinel-bearing parameter as
 * `wouldBotAcceptDraw`'s: `null` means the bot has not evaluated any
 * position yet this game (the opening book window, which runs zero Stockfish
 * evals). It is refused FIRST and UNCONDITIONALLY, before any other argument is
 * even looked at — a bot must never resign off a score it never computed.
 *
 * With a real score, ALL of the following must hold for a resign:
 * 1. `rootPracticalScore <= resignThreshold` — the position is genuinely
 *    losing by the game's own bar (`botResignPolicy`, not a constant here).
 * 2. `consecutiveLowTurns >= hysteresisFloor` — the score has stayed at or
 *    below the threshold for enough of the bot's OWN consecutive turns in a
 *    row (also from the policy); a single bad move never triggers a
 *    resignation.
 * 3. `chess.moveNumber() >= RESIGN_MIN_FULLMOVE` — the game is past the
 *    early-development window (mirrors DRAW_ACCEPT_MIN_FULLMOVE's role).
 */
export function wouldBotResign(
  rootPracticalScore: number | null,
  resignThreshold: number,
  consecutiveLowTurns: number,
  hysteresisFloor: number,
  chess: Chess,
): boolean {
  // Not-yet-evaluated: refuse before anything else (matches wouldBotAcceptDraw's sentinel discipline).
  if (rootPracticalScore === null) return false;

  return (
    rootPracticalScore <= resignThreshold &&
    consecutiveLowTurns >= hysteresisFloor &&
    chess.moveNumber() >= RESIGN_MIN_FULLMOVE
  );
}
