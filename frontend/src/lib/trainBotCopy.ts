/**
 * trainBotCopy — all bot-narrated Train copy and
 * the pure casting/resolver functions that select it. No React import
 * (mirrors `lib/trainGuessLabels.ts` / `lib/trainScore.ts`'s pure-module
 * convention) — every function here is a total function of values already
 * present on `SolveResponse` / `TrainSessionResponse` / `PERSONA_REGISTRY`.
 *
 * LOCKED: copy is authored PER OUTCOME BUCKET with a few variants,
 * never per persona/bot. Bot identity carries only the face and name —
 * `pickBot` selects WHO speaks; the copy tables below say WHAT is said,
 * completely independent of the picked persona. That holds for the solve loop
 * and the score bubble. The /train LANDING has no rotating host any more: its
 * top bubble is Tank's (the intro welcome and the asks), and the mode and
 * teaser cards each have a fixed coach whose one line sits next to the card
 * (`TrainModeSettings`, `TrainTeaserCards`). Per-persona copy is the rule for
 * the `/bots` game and roster surfaces, which `lib/botGameCopy.ts` owns.
 *
 * Casting: `BY_TEMPERAMENT` groups all 24 `PERSONA_REGISTRY`
 * entries by their `temperament` field — never a hand-maintained id list, so
 * adding/removing a persona can never silently starve a pool as long as the
 * registry itself stays exhaustive (`Record<PersonaId, Persona>`).
 */

import { differenceInCalendarDays, parseISO } from 'date-fns';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import type { Persona, PersonaId, Temperament } from '@/lib/personas/personaRegistry';
import { GUESS_CALL_LABELS } from '@/lib/trainGuessLabels';
import type { Guess } from '@/lib/trainGuessLabels';
import { GUESS_POINTS, MOVE_TIER_POINTS } from '@/lib/trainScore';
import type { TrainMoveTier, TrainRatingBand } from '@/lib/trainScore';
import type { RevealTourStage } from '@/types/train';

/**
 * The fixed teacher for the intro stepper and the reveal tour parts.
 * Always Hilda — never randomly cast.
 */
export const HILDA_ID: PersonaId = 'wall-1800';

/**
 * The fixed host for intro step 1 only. Always Tank — never randomly
 * cast.
 */
export const TANK_ID: PersonaId = 'grinder-1600';

/**
 * Tank's first-visit welcome on the /train landing, shown until the intro stepper has been
 * completed. No app name yet (intro step 1 names it). It ends on the handoff to Hilda, who
 * hosts every onboarding step.
 *
 * It is the only landing greeting left: the daily rotation through all 24 personas was
 * dropped when the mode cards got their own coaches (owner, 2026-12-06), because a fifth
 * speaking face above four speaking cards was one too many. After the intro the top bubble
 * shows only when it has something to ask or to say, and Tank speaks it.
 */
export const LANDING_INTRO_GREETING =
  "Welcome to boot camp, recruit! You'll learn from the mistakes in your own games and " +
  'train your instinct for when a position hides a tactic. Start with personalized puzzles, ' +
  'Hilda will show you the ropes.';

/**
 * All 24 `PERSONA_REGISTRY` entries partitioned by `temperament`.
 * Built once at module load by reducing `Object.values(PERSONA_REGISTRY)` —
 * NOT a hand-maintained id list — so the three pools always reflect the
 * registry's current `temperament` assignments.
 */
export const BY_TEMPERAMENT: Record<Temperament, Persona[]> = (() => {
  const pools: Record<Temperament, Persona[]> = { stern: [], friendly: [], smart: [] };
  for (const persona of Object.values(PERSONA_REGISTRY)) {
    pools[persona.temperament].push(persona);
  }
  return pools;
})();

/**
 * Picks a random persona from `temperament`'s pool. `rng` defaults to
 * `Math.random` but is injectable so unit tests are deterministic without
 * patching the global (component tests may still prefer `vi.spyOn(Math,
 * 'random')` for the rendered cast).
 *
 * `noUncheckedIndexedAccess` is on: the computed index is narrowed via a
 * local before being trusted, never asserted with `!`.
 */
export function pickBot(temperament: Temperament, rng: () => number = Math.random): Persona {
  const pool = BY_TEMPERAMENT[temperament];
  const index = Math.floor(rng() * pool.length);
  const picked = pool[index];
  if (picked !== undefined) return picked;
  // Every pool is proven non-empty by personaRegistry.test.ts, and rng() is
  // contracted to [0, 1), so this branch is unreachable in practice — a
  // guard-clause fallback rather than a `!` assertion.
  const fallback = pool[0];
  if (fallback !== undefined) return fallback;
  throw new Error(`pickBot: temperament pool "${temperament}" is unexpectedly empty`);
}

/**
 * The puzzle host is drawn from EVERY persona (not one
 * temperament pool) and speaks both the prompt and the verdict. Hilda is left
 * out while the first-reveal tour is pending (`excludeHilda`), because she
 * narrates that tour from the board overlay and must not also be the host.
 */
export function pickPuzzleHost(excludeHilda: boolean, rng: () => number = Math.random): Persona {
  const pool = Object.values(PERSONA_REGISTRY).filter((p) => !excludeHilda || p.id !== HILDA_ID);
  const picked = pool[Math.floor(rng() * pool.length)] ?? pool[0];
  if (picked !== undefined) return picked;
  throw new Error('pickPuzzleHost: persona registry is unexpectedly empty');
}

/**
 * The guess question, shown in the solve screen's prompt bubble and reused by
 * dropNudgeCopy. `sideToMove` is always the puzzle's own `side_to_move`.
 */
export function promptCopy(sideToMove: 'white' | 'black'): string {
  return `You play ${sideToMove}. Is there only one good move, or several?`;
}

/**
 * Move prompt, spoken by the SAME host bubble once the guess is
 * committed (one persisting chat-row slot, copy swaps in place).
 * The prompt echoes the call just made (`guess`) so the answer stays on
 * screen while the move is chosen. `null` (no call recorded) drops the echo.
 */
export function movePromptCopy(sideToMove: 'white' | 'black', guess: Guess | null = null): string {
  const movePrompt = `Now play a move for ${sideToMove}.`;
  if (guess === null) return movePrompt;
  return `Your call: ${GUESS_CALL_LABELS[guess]}. ${movePrompt}`;
}

/** Grading copy — shown while the move is being checked. */
export const GRADING_COPY = 'Checking your move…';

/** Shown instead of GRADING_COPY while the disagreement
 * re-check runs (a few extra seconds on the rare sharp off-key good move). */
export const RECHECK_COPY = 'Taking a closer look…';

/**
 * Phone copy budget for every stepper bubble (intro + first-reveal
 * tour), in characters. Calibrated in the browser at 375x667:
 * the board column sits at its 240px floor there, the bubble copy is
 * 204px wide, and the phone base font renders `text-sm` at 16px/24px, so a
 * line holds ~24 characters. With the progress row, the 240px board, the
 * compact avatar header and a 48px button row, seven 24px lines is the most
 * that keeps the Next/guess row above the fixed bottom bar without any
 * scrolling; 143 characters measured at six lines. The budget is a guard on
 * that calibration, not a substitute for it — a new step near the limit
 * should be re-measured. The user's call: no internal scrolling in bubbles,
 * shorten or split into more steps instead.
 */
export const STEPPER_COPY_MAX_CHARS = 145;

/**
 * The two orthogonal flags every games-less Train string
 * branches on. `hasGames` (from `useUserProfile().data` game counts, via the
 * shared `hasImportedGames` helper) selects "import your games" wording for
 * ANY zero-game account; `isGuest` (also from `useUserProfile().data`, NEVER
 * `useAuth().user` — FLAWCHESS-64) appends the sign-up ask on top of that.
 * A guest WITH games gets its own bucket (`has_games_guest`):
 * guest games are never analyzed automatically, so the
 * registered-account "we're analyzing your games" copy would be a promise
 * that never comes true.
 */
export interface TrainCopyAudience {
  hasGames: boolean;
  isGuest: boolean;
}

/**
 * The four audience buckets every audience-keyed copy record uses. Module-private:
 * callers pass a `TrainCopyAudience`, never this key, so `audienceKey` stays
 * the single place the two flags collapse into one lookup key.
 */
type CopyAudienceKey = 'has_games' | 'has_games_guest' | 'no_games' | 'no_games_guest';

function audienceKey(audience: TrainCopyAudience): CopyAudienceKey {
  // `hasGames` must not win over `isGuest` outright: a guest who imported
  // games would be told three times per session that their games were being
  // analyzed. The eval queue skips guest games (only a manual per-game
  // Analyze click runs), so their own mistakes never arrive.
  if (audience.hasGames) return audience.isGuest ? 'has_games_guest' : 'has_games';
  if (audience.isGuest) return 'no_games_guest';
  return 'no_games';
}

/**
 * Intro stepper step index: two steps (welcome, then the
 * closing prompt with the guess buttons) for every audience and for sessions
 * with or without own puzzles alike.
 */
export type IntroStep = 0 | 1;

/**
 * The intro always has exactly two bubbles. The count never
 * varies with the audience or the session's own-puzzle count (only the welcome
 * copy does).
 */
export const INTRO_STEP_COUNT = 2;

/** The first-session intro stepper's speaking persona + copy per step. */
export interface IntroStepCopy {
  personaId: PersonaId;
  copy: string;
}

/**
 * The intro welcome. It opens with a plain "Hi there!" (Tanks
 * already welcomes the user to Train on the start screen) and carries no
 * import or sign-up ask, so a new user is not sent away before the first
 * puzzle; the score screen makes that ask instead. A session with no own
 * puzzles says so up front: its puzzles come from similarly rated players
 * until the user's own games are imported and analyzed.
 *
 * Neither variant calls the first puzzles easy (owner, 2026-12-21). While the
 * reveal tour runs the server draws only puzzles whose best move most players
 * at that level find (Phase 284), but that does not make every one easy for
 * this user.
 */
const INTRO_WELCOME_COPY =
  'Hi there! You will improve by solving puzzles created from your own games.';
const INTRO_NO_OWN_PUZZLES_WELCOME_COPY =
  'Hi there! We start with puzzles from games of players at your level. Once some of your games ' +
  'are imported and analyzed, puzzles will come from your own games.';

/**
 * The start-screen sentence for an established user whose open session holds no
 * puzzle from their own games (none of their own mistakes are due, the
 * exhausted day). One plain sentence, no session name.
 */
export const NO_OWN_DUE_TODAY_COPY =
  "None of your own mistakes are due today. Today's puzzles come from similarly rated players.";

/** The guess vocabulary, phrased as a legend for the "Only one"
 * and "Several" buttons it sits above (see `introSteps`). */
const INTRO_GUESS_LEGEND =
  'Only one: a single move works, the others are mistakes. Several: there are at least two good moves.';

/**
 * Intro stepper, all Hilda, two steps: the
 * welcome, then the closing prompt that carries the guess buttons (so it
 * takes `sideToMove` like `promptCopy`). The guiding rule is to act within one
 * or two taps and read later; the practice rationale waits for the first
 * score screen. `noOwnPuzzles` (`TrainSessionResponse.own_puzzle_count === 0`)
 * selects the welcome variant.
 *
 * The closing prompt defines the two calls next to their buttons
 * (`INTRO_GUESS_LEGEND`). The tour does not teach them after the first move
 * (its verdict-box step was cut as repeating the verdict box, which on phones
 * only opens on a tap), so this prompt is the only place that defines the
 * game's central question for a new user. The legend replaces the bare
 * question, so no step is added.
 */
export function introSteps(sideToMove: 'white' | 'black', noOwnPuzzles: boolean): IntroStepCopy[] {
  return [
    { personaId: HILDA_ID, copy: noOwnPuzzles ? INTRO_NO_OWN_PUZZLES_WELCOME_COPY : INTRO_WELCOME_COPY },
    { personaId: HILDA_ID, copy: `Decide first, then play. You play ${sideToMove}. ${INTRO_GUESS_LEGEND}` },
  ];
}

/**
 * The intro step's copy for `step`. A step index past the end (a stale
 * state value after the step list shrank) resolves to the closing step
 * rather than throwing — the closing step is the one that carries the guess
 * buttons, so the user is never stranded without a control.
 */
export function introCopy(
  step: IntroStep,
  sideToMove: 'white' | 'black',
  noOwnPuzzles: boolean,
): IntroStepCopy {
  const steps = introSteps(sideToMove, noOwnPuzzles);
  const closing = steps[steps.length - 1];
  if (closing === undefined) throw new Error('introSteps: unexpectedly empty');
  return steps[step] ?? closing;
}

/**
 * The "decide first" nudge shown when a piece is dropped before
 * the guess. Reuses `promptCopy` for the question half so the two never
 * drift apart.
 */
export function dropNudgeCopy(sideToMove: 'white' | 'black'): string {
  return `Decide first, then move. ${promptCopy(sideToMove)}`;
}

/** The verdict's per-reveal random pieces: an opener and (for the 0-1 point
 * buckets only) the look-closer line. The scored sentence comes from
 * `verdictClauseParts` and the return tail from `returnPhrase`; neither is
 * random, so neither is cached here. */
export interface VerdictCopy {
  opener: string;
  lookCloser: string | null;
}

/** Openers, two variants per point bucket. */
const VERDICT_OPENERS: Record<0 | 1 | 2 | 3, readonly [string, string]> = {
  0: ['Not this time.', 'Not quite.'],
  1: ['Close.', 'Halfway there.'],
  2: ['Nice.', 'Solid.'],
  3: ['Good job!', 'Clean.'],
};

/** Shown only for the 0 and 1 point buckets. */
const LOOK_CLOSER_LINE = 'Step through the lines to see why.';

/** What the scored sentence needs to know about the solve. Every field comes
 * from the server's `SolveResponse` except `isBest` (the phone's own engine,
 * wording only) and `keySan` (the server key rendered as SAN). */
export interface VerdictClauseInput {
  puzzleType: 'sharp' | 'soft' | 'herring';
  correctGuess: boolean;
  moveTier: TrainMoveTier;
  isBest: boolean;
  /** `source === 'sr_item'`: the position is one of the user's own blunders. */
  fromOwnBlunder: boolean;
  /** `source === 'foreign_blunder'`: the position is a similarly rated player's blunder, so the
   * game move is not the solver's and must not be claimed as theirs (D-20). */
  fromForeignGame: boolean;
  /** The server accepted a confirmed phone disagreement (both guesses credited). */
  disagreement: boolean;
  keySan: string | null;
}

/**
 * The verdict sentence in pieces: the position fact, then the guess and move
 * clauses, each followed by its point pill ("Only one move works here. You
 * called it [+1] and found it [+2]."). One table drives the desktop card, the
 * phone strip's expansion and (via `verdictStripLine`) the strip line.
 *
 * It replaces an older three-block layout ("Right call +1, best move +2." +
 * "Your call: only one good move" + "Right, and you found it: only one move
 * works here.") that said the same thing three times and buried the one new
 * fact, what the position actually was, in the last block.
 */
export interface VerdictClauseParts {
  fact: string;
  guessLabel: string;
  guessPoints: 0 | 1;
  /** ', ' before a contrasting "but", ' ' before "and". */
  joiner: ', ' | ' ';
  moveLabel: string;
  movePoints: 0 | 1 | 2;
}

/** The move clause's core: `text` is the long form, `short` the strip form.
 * `withSubject` marks a verb phrase that needs "you" when the guess clause
 * before it ("Wrong call") has no subject to share. */
interface MovePhrase {
  text: string;
  short: string;
  good: boolean;
  withSubject: boolean;
}

/** Guard-clause returns, no nesting. A sharp puzzle's only good move is its
 * key by construction (the runner-up is a mistake, `SHARP_GAP_ES`), so a sharp
 * `good` is always "found it" whatever the phone's `isBest` says. */
function movePhrase(input: VerdictClauseInput): MovePhrase {
  const sharp = input.puzzleType === 'sharp';
  if (input.moveTier === 'good' && sharp) return { text: 'found it', short: 'found it', good: true, withSubject: true };
  if (input.moveTier === 'good' && input.isBest)
    return { text: 'played the best one', short: 'best move', good: true, withSubject: true };
  if (input.moveTier === 'good') return { text: 'played a good one', short: 'good move', good: true, withSubject: true };
  if (input.moveTier === 'inaccuracy')
    return { text: 'played an inaccurate move', short: 'inaccurate move', good: false, withSubject: true };
  if (sharp) return { text: 'missed it', short: 'missed it', good: false, withSubject: true };
  return { text: "yours isn't one of them", short: 'wrong move', good: false, withSubject: false };
}

/** The position fact. The soft/herring split only matters for the user's own
 * blunders and a foreign game's (neutral "the game move"): "Several moves work here" alone read as "nothing happened here"
 * at a position where they blundered in the game. */
function positionFact(input: VerdictClauseInput): string {
  if (input.puzzleType === 'sharp') return 'Only one move works here.';
  if (input.fromOwnBlunder) return 'Several moves work here, just not your game move.';
  if (input.fromForeignGame) return 'Several moves work here, just not the game move.';
  return 'Several moves work here.';
}

/** An accepted disagreement: the user's off-key move held up on the deeper
 * re-check, so the sharp position turned out to have two good moves and the
 * server credits either guess. "Only one move works here" would be false. */
function isCreditedDisagreement(input: VerdictClauseInput): boolean {
  return input.disagreement && input.correctGuess && input.moveTier === 'good';
}

/**
 * Builds the verdict sentence parts. Points come from `GUESS_POINTS` /
 * `MOVE_TIER_POINTS`, the same source `scorePuzzle` sums, so the pills can
 * never disagree with the total; `isBest` only selects wording.
 */
export function verdictClauseParts(input: VerdictClauseInput): VerdictClauseParts {
  const guessPoints: 0 | 1 = input.correctGuess ? GUESS_POINTS : 0;
  const movePoints = MOVE_TIER_POINTS[input.moveTier] as 0 | 1 | 2;
  if (isCreditedDisagreement(input)) {
    const fact =
      input.keySan !== null
        ? `${input.keySan} is the engine's pick, but not the only good move.`
        : 'Two moves work here.';
    return {
      fact,
      guessLabel: 'Either call counts',
      guessPoints,
      joiner: ', ',
      moveLabel: 'and your move holds up',
      movePoints,
    };
  }
  const move = movePhrase(input);
  // "and" when the two clauses agree (both earned or both missed), "but" when
  // they contrast.
  const contrast = input.correctGuess !== move.good;
  const subject = !input.correctGuess && move.withSubject ? 'you ' : '';
  return {
    fact: positionFact(input),
    guessLabel: input.correctGuess ? 'You called it' : 'Wrong call',
    guessPoints,
    joiner: contrast ? ', ' : ' ',
    moveLabel: `${contrast ? 'but' : 'and'} ${subject}${move.text}`,
    movePoints,
  };
}

/** The phone strip's one line next to the total pill ("Called it, found it").
 * "but" survives only for a wrong call with an earned move, the case where
 * the bare pair reads as a contradiction. */
export function verdictStripLine(input: VerdictClauseInput): string {
  if (isCreditedDisagreement(input)) return 'Two good moves, yours holds up';
  const move = movePhrase(input);
  if (input.correctGuess) return `Called it, ${move.short}`;
  return move.good ? `Wrong call, but ${move.short}` : `Wrong call, ${move.short}`;
}

/**
 * Resolves the verdict's opener + optional look-closer line. `points` comes
 * from `scorePuzzle(correctGuess, moveTier)` at the call site, never
 * re-derived here. `rng` is injectable per the `pickBot` convention above.
 */
export function verdictCopy(points: 0 | 1 | 2 | 3, rng: () => number = Math.random): VerdictCopy {
  const openers = VERDICT_OPENERS[points];
  const opener = rng() < 0.5 ? openers[0] : openers[1];
  return { opener, lookCloser: points <= 1 ? LOOK_CLOSER_LINE : null };
}

/** The look-closer line, exported so callers can render it identically
 * to `verdictCopy`'s own `lookCloser` field without re-typing the string. */
export function lookCloserCopy(points: 0 | 1 | 2 | 3): string | null {
  return points <= 1 ? LOOK_CLOSER_LINE : null;
}

/** Return tails. */
const NEXT_SESSION_TAIL = 'Back next session.';
const MASTERED_TAIL = 'Two in a row, so this one is retired.';
const PARKED_TAIL = 'This one keeps slipping, so it is parked for now.';
/** The non-return lines. A herring shows its own tail in every session. A foreign
 * blunder (a similarly rated player's game) shows one neutral line, on every
 * foreign puzzle and in an all-foreign session too; nothing marks it before it
 * is solved. A legacy `sharp_filler` verdict (a cached reveal or an old solved
 * result from before lichess fillers were retired) shows no tail. */
const HERRING_TAIL = "A red herring, so it won't come back.";
const FOREIGN_TAIL = "From a similarly rated player's game, so it won't come back.";

/** Inputs for `returnPhrase` — every field optional so a pre-206 cached
 * reveal or an incomplete fixture degrades to an empty
 * string rather than a throw or a TypeScript error at the call site. */
export interface ReturnPhraseInput {
  source?: 'sr_item' | 'red_herring' | 'sharp_filler' | 'foreign_blunder';
  item_status?: 'active' | 'mastered' | 'parked' | null;
  due_date?: string | null;
  /** `TrainSessionResponse.session_date` — the session's own calendar date. */
  session_date?: string;
  /** `TrainSessionResponse.expires_on` — the first scheduled day strictly
   * after `session_date` (`app/services/train_scheduler.py`). */
  expires_on?: string;
}

/**
 * The return-date phrase for a single solved item. Herrings and foreign
 * blunders never return and get a neutral non-return line per puzzle, whatever
 * the session holds; a legacy `sharp_filler` verdict gets none. Status is
 * checked strictly BEFORE any date comparison — `due_date` is a STALE value
 * for mastered/parked items (`apply_result` leaves it
 * untouched on both branches), so phrasing it as a return date would lie.
 * Guard-clause returns, no nesting, no `new Date()`/`Date.now()` anywhere in
 * this module — day arithmetic uses `differenceInCalendarDays` +
 * `parseISO`, which are DST-exact.
 */
export function returnPhrase(input: ReturnPhraseInput): string {
  if (input.source === 'red_herring') return HERRING_TAIL;
  if (input.source === 'foreign_blunder') return FOREIGN_TAIL;
  if (input.source === 'sharp_filler') return '';
  if (input.item_status === 'mastered') return MASTERED_TAIL;
  if (input.item_status === 'parked') return PARKED_TAIL;
  if (input.due_date == null) return '';
  if (input.expires_on == null) return '';
  // ISO "YYYY-MM-DD" strings compare lexicographically exactly like dates.
  if (input.due_date <= input.expires_on) return NEXT_SESSION_TAIL;
  if (input.session_date == null) return '';
  const days = differenceInCalendarDays(parseISO(input.due_date), parseISO(input.session_date));
  return `Back in ${days} days.`;
}

/**
 * The first-reveal tour ids. The six-step tour is
 * split into three parts that run on consecutive reveals (at most one per
 * reveal): part 0 is the result, part 1 the chips + stepping, part 2
 * sidelines, "understand, don't memorize" and Analyze. Part N finishing stamps
 * the server's `reveal_tour_stage` to N + 1. Part 0 has no
 * "Next takes you to the next puzzle." step: the user had to press Next to
 * reach it, so it taught nothing.
 */
export type TourStepId = 'result' | 'chips' | 'stepping' | 'sidelines' | 'understand' | 'analyze';
export type TourPart = 0 | 1 | 2;

/** Mirrors the backend `REVEAL_TOUR_STAGE_MAX`: a `reveal_tour_stage` equal to it
 * means the whole tour is done. */
const TOUR_PART_COUNT = 3;

const TOUR_PARTS: Record<TourPart, readonly TourStepId[]> = {
  0: ['result'],
  1: ['chips', 'stepping'],
  2: ['sidelines', 'understand', 'analyze'],
};

/** The ordered steps of one tour part. */
export function tourPartSteps(part: TourPart): readonly TourStepId[] {
  return TOUR_PARTS[part];
}

/** The part due on the next reveal for a `reveal_tour_stage`, or null once the
 * whole tour is done (stage 3). */
export function tourPartForStage(stage: RevealTourStage): TourPart | null {
  return stage >= TOUR_PART_COUNT ? null : (stage as TourPart);
}

/** True once all three parts are done (it also gates the landing reminder ask). */
export function isRevealTourDone(stage: RevealTourStage): boolean {
  return stage >= TOUR_PART_COUNT;
}

/**
 * What a tour step spotlights.
 *  - `verdict`: the one-line strip on phones, the verdict bubble on desktop.
 *  - `chips`: the chips row (the active chip keeps its
 *    own selection ring). `tree`: the move list, plus Back and Forward in the
 *    controls row or the phone bar (`spotlightStepping`). `lines`: the chips-plus-list
 *    region (the understand step).
 *  - `board`: the board row (free play / sidelines).
 *  - `analyze`: the Analyze button alone (not the whole action
 *    bar), in flow on sm+ and in the fixed phone bar on phones (carried there
 *    by the published payload's `spotlightAnalyze` flag).
 */
export type TourTarget = 'verdict' | 'chips' | 'tree' | 'board' | 'lines' | 'analyze';

/** One tour step's copy + the element it spotlights. */
export interface TourStepCopy {
  copy: string;
  spotlightTarget: TourTarget;
}

/**
 * The puzzle facts the copy may branch on.
 * `analyzeOpens`: Analyze opens the whole game for a puzzle from one of the
 * user's own games, otherwise just the puzzle position. `isDesktop`: only the
 * result step reads it, to tell phone users the collapsed verdict strip opens
 * on tap (the desktop card is always open). Never the chip set:
 * every string must hold for every combination of chips.
 */
export interface TourContext {
  analyzeOpens: 'game' | 'position';
  isDesktop: boolean;
}

/** The reveal action bar's icon-only buttons the tour copy names. */
export type TourIcon = 'rewind' | 'back' | 'forward';

/** In-copy placeholders for `TourIcon`s; `TourCopy` swaps each for the icon. */
export const TOUR_ICON_TOKEN: Record<TourIcon, string> = {
  rewind: '{rewind}',
  back: '{back}',
  forward: '{forward}',
};

/** The reveal's and the analysis page's controls the tour copy names by their
 * label. `TourCopy` draws each as an inline chip (icon plus label), so a named
 * control reads as something on screen and not as a word in the sentence. */
export type TourControl = 'analyze' | 'more' | 'leave' | 'next' | 'move' | 'best' | 'game';

/** In-copy placeholders for `TourControl`s; `TourCopy` swaps each for its chip. */
export const TOUR_CONTROL_TOKEN: Record<TourControl, string> = {
  analyze: '{analyze}',
  more: '{more}',
  leave: '{leave}',
  next: '{next}',
  move: '{move}',
  best: '{best}',
  game: '{game}',
};

/** Each control chip's visible label (the control's own label on screen). */
export const TOUR_CONTROL_LABEL: Record<TourControl, string> = {
  analyze: 'Analyze',
  more: 'More',
  leave: 'Leave analysis',
  next: 'Next',
  move: 'Move',
  best: 'Best',
  game: 'Game',
};

/** The copy as the user reads it, control tokens swapped for their labels: what the
 * phone budget (`STEPPER_COPY_MAX_CHARS`) measures. Icon tokens stay as they are, over-
 * counting a 16px icon, and a chip's padding and icon are not counted, so a step near
 * the budget still needs a measurement in the browser. */
export function tourCopyReadLength(copy: string): number {
  let text = copy;
  for (const control of Object.keys(TOUR_CONTROL_TOKEN) as TourControl[]) {
    text = text.replaceAll(TOUR_CONTROL_TOKEN[control], TOUR_CONTROL_LABEL[control]);
  }
  return text.length;
}

// The result bubble only points at the verdict box. It does not teach what
// "only one" vs "several" meant for the position just solved, which would
// repeat the box's own guess feedback. No points sentence: the strip and the
// verdict already show the points. On phones the verdict is a collapsed
// strip, so the bubble says it opens on tap.
//
// Every other tour string is true on phone AND desktop and for every chip set
// the reveal can show, so no other step branches on the device. Don't name
// the bar's location ("in the bar", "under the board"), keys a phone lacks,
// or "tap" alone; don't assume three chips and a second one to tap, since the
// Game chip is often missing and a merged chip can be the only one.
//
// Controls are named by `TOUR_CONTROL_TOKEN`s, drawn as chips: as plain words
// ("The Analyze button ...") they merged with the sentence.
const CTRL = TOUR_CONTROL_TOKEN;
const TOUR_RESULT_DESKTOP = `Your result is in the highlighted box. Proceed with ${CTRL.next} when ready.`;
const TOUR_RESULT_PHONE =
  `Your result is in the highlighted box. Tap it for details. Proceed with ${CTRL.next} when ready.`;
// "Leave analysis" (the analysis page's More menu) is named instead of a back button: an
// installed iPhone app has no back button, and the analysis page's own Back steps moves.
// The menu is named too ("its menu" pointed at nothing the user could see).
const TOUR_ANALYZE_RETURN = `In the ${CTRL.more} menu, ${CTRL.leave} brings you back here.`;
const TOUR_ANALYZE_GAME =
  `${CTRL.analyze} opens the whole game one move before the mistake. ${TOUR_ANALYZE_RETURN}`;
const TOUR_ANALYZE_POSITION = `${CTRL.analyze} opens this position on the analysis board. ${TOUR_ANALYZE_RETURN}`;
const TOUR_CHIPS =
  `Each chip is a line: your ${CTRL.move}, the engine's ${CTRL.best}, and the ${CTRL.game} move if known. ` +
  'Same moves share a chip. Tap or click a chip to show its line.';
// The bar's buttons are named by icon tokens, which the tour renders as the
// bar's real lucide icons (`TourCopy`). Don't use glyphs: they drift from the
// bar (glyph sets render differently per platform). The icons are the
// pointer, so the copy names no location (the phone bar sits at the bottom of
// the screen, not under the board).
const TOUR_STEP =
  `Step through the line with ${TOUR_ICON_TOKEN.back} ${TOUR_ICON_TOKEN.forward}, or tap or click a move in the list.`;
const TOUR_BOARD =
  `Move a piece to try your own idea: it branches off as a sideline. ${TOUR_ICON_TOKEN.rewind} takes you back to the puzzle position.`;
const TOUR_UNDERSTAND =
  'Understanding why a move works or fails by analyzing the lines is what makes ' +
  "the pattern stick. Don't just memorize the answer.";


/**
 * The Hilda tour of the reveal, three parts on
 * consecutive reveals, at most one per reveal. Each step stays within the phone
 * copy budget (`STEPPER_COPY_MAX_CHARS`) and only describes what is on screen
 * for this context: no cards, no Solution button, and the same
 * words on phone and desktop.
 */
export function tourStepCopy(step: TourStepId, ctx: TourContext): TourStepCopy {
  switch (step) {
    case 'result':
      return {
        spotlightTarget: 'verdict',
        copy: ctx.isDesktop ? TOUR_RESULT_DESKTOP : TOUR_RESULT_PHONE,
      };
    case 'chips':
      return { spotlightTarget: 'chips', copy: TOUR_CHIPS };
    case 'stepping':
      return { spotlightTarget: 'tree', copy: TOUR_STEP };
    case 'sidelines':
      return { spotlightTarget: 'board', copy: TOUR_BOARD };
    case 'understand':
      return { spotlightTarget: 'lines', copy: TOUR_UNDERSTAND };
    case 'analyze':
      return {
        spotlightTarget: 'analyze',
        copy: ctx.analyzeOpens === 'game' ? TOUR_ANALYZE_GAME : TOUR_ANALYZE_POSITION,
      };
  }
}

/**
 * Three messages must survive the first completed session:
 * origin ("these come from your own mistakes"), goal ("understanding, not
 * memorizing") and habit. The score bubble carries only the habit one (five
 * lines pushed the session score below the fold on a phone; the origin/goal
 * messages are told by the intro and the reveal tour). The practice rationale
 * is in LINE 1 as one short sentence (`PRACTICE_RATIONALE`), so the bubble
 * stays at two lines. The habit sentence is the lead-in to the reminder ask in
 * line 2.
 */
const MUST_SURVIVE_HABIT = 'Reminders build the habit that makes Train work.';

/** Why Train practices at all, said once in line 1 of
 * the first completed session (every branch). */
const PRACTICE_RATIONALE =
  'Practice teaches you when to calculate and when a quick good move is enough.';

/** The reminder ask, per `ReminderAsk`. `scan_qr` names the QR block the
 * desktop score screen renders below the button row (`useTrainReminderSlot`),
 * so "the code below" is a real on-screen element, never a dangling
 * reference. */
const REMINDER_ASK_COPY: Record<ReminderAsk, string> = {
  remind_me: 'Turn on Remind me and let the next session find you.',
  scan_qr:
    'Train works best on your phone: scan the code below to install FlawChess there ' +
    'and turn on reminders.',
  none: 'Yours are already on, so the next session will find you.',
};

const NO_OWN_PUZZLES_REMINDER_ASK_COPY: Record<ReminderAsk, string> = {
  remind_me: 'Turn on Remind me so the habit is there when they arrive.',
  scan_qr:
    'Scan the code below to install FlawChess on your phone and turn on reminders, so ' +
    'the habit is ready when they arrive.',
  none: 'Your reminders are on, so the habit will be there when they arrive.',
};

/**
 * The second half of the no-own-puzzles score bubble's opening
 * line, keyed by audience. `has_games` is today's clause verbatim; the
 * zero-game variants name import instead of a running analysis, and the
 * guest variant adds sign-up after import.
 */
const NO_OWN_PUZZLES_SCORE_CLAUSE: Record<CopyAudienceKey, string> = {
  has_games: 'Once your games are analyzed, your own mistakes take over.',
  // The guest sign-up ask (`GUEST_SIGNUP_ASK_SCORE`) follows as the second
  // line, so this clause only states why there are no own mistakes yet.
  has_games_guest: 'Guest games are not analyzed automatically, so your own mistakes are not here yet.',
  no_games: 'Import your games and your own mistakes take over.',
  // Empty on purpose. The sign-up line below already says the guest's
  // own blunders become their puzzles; repeating it here read as a double ask.
  no_games_guest: '',
};

/**
 * Replaces the no-own-puzzles reminder ask on the score screen
 * for a guest — a guest gets no reminder slot, so the ask is sign-up
 * instead. Persona-neutral: one tunable sentence, not a per-persona
 * table. Truthful because promotion is an in-place `UPDATE users`
 * (`promote_guest_with_password` / `promote_guest_with_google`)
 * — the same row, so the streak and every solved item
 * genuinely stay exactly where they are.
 */
export const GUEST_SIGNUP_ASK_SCORE =
  'Sign up free and your own blunders become your puzzles. Your streak and ' +
  'everything you have solved stay exactly where they are.';

/** The note after the opener when a session held no own puzzles: where the puzzles
 * came from. First session, then later sessions (which also say nothing comes back). */
const NO_OWN_PUZZLES_NOTE_FIRST = 'Those puzzles came from games of players at your level.';
const NO_OWN_PUZZLES_NOTE_LATER =
  'Those came from games of players at your level, so nothing comes back yet.';

/** The landing bubble's import ask for a registered
 * account with zero imported games, paired with `ImportAskActions`. Guests keep
 * the sign-up ask instead. */
export const IMPORT_ASK_LANDING =
  'Import your games from chess.com or lichess, and your own mistakes become your puzzles.';

/** Every session's opener comments on the result (first, later and no-own-puzzles
 * sessions alike; the nothing-missed variant is its
 * own comment), in the bot's voice: about the session, never about the user,
 * and always forward-looking. A `null` band (nothing scored) falls back to
 * the neutral opener. */
const SESSION_OPENER: Record<TrainRatingBand, string> = {
  green: 'Strong session.',
  yellow: 'Solid session, with a few that got away.',
  red: 'Tough session. That is exactly what Train is for.',
};
const SESSION_OPENER_NEUTRAL = 'Session done.';

function sessionOpener(band: TrainRatingBand | null): string {
  return band === null ? SESSION_OPENER_NEUTRAL : SESSION_OPENER[band];
}

/** One-sentence rationales for the blunder-check drill. The end screen has no
 * call to action yet (no schedule or reminders until Phase 251), so the band
 * opener alone read as empty; one of these is drawn at random to follow it. */
export const BLUNDER_CHECK_RATIONALES: readonly string[] = [
  'Most games are decided by blunders, not brilliancies, so checking a move before you play it is the cheapest rating you can gain.',
  'Puzzles tell you a tactic is there. Your games never do, and this drill trains you to ask the question yourself.',
  'The goal is a habit: one quick "is this safe?" before every move, until it runs on autopilot.',
  'A blunder check takes seconds at the board and saves the whole game, which is why it is worth drilling.',
  'Strong players are not blunder-free because they calculate more, but because they check every move before playing it.',
  'Knowing a good move from a blunder matters more than finding the best move, since avoiding the bad one is usually enough.',
  'Asking what your opponent does next catches many blunders, and this drill makes you ask it on every move.',
  'Trusting a good move is a skill too: this drill also trains you not to see ghosts.',
  'Spotting a blunder is easier with time to think, and the reps are what make it fast enough for a real game.',
];

// The blunder-check point values, mirroring SAFE_POINTS / BLUNDER_POINTS / BETTER_MOVE_POINTS in
// app/services/blunder_check_rules.py (the server is the only grader). A backend test
// (tests/services/test_blunder_check_rules.py) pins these to the backend constants.
const BLUNDER_CHECK_SAFE_POINTS = 1;
const BLUNDER_CHECK_CATCH_POINTS = 2;
const BLUNDER_CHECK_BETTER_MOVE_POINTS = 1;
/** Seconds per judged move, mirroring MOVE_TIMER_SECONDS in app/services/blunder_check_grading.py
 * (pinned by the same backend test). The rules stepper names it before a session exists; the
 * drill's own countdown still comes from the server. */
export const BLUNDER_CHECK_MOVE_TIMER_SECONDS = 12;

/** The blunder-check scoring rules, shown under "Why and how it works" in the mode's settings row. */
export const BLUNDER_CHECK_RULES: readonly string[] = [
  'Once you have imported games, about half the sequences come from them. The rest come from players at your level.',
  'Some sequences have no blunder at all, so you can never tell when one is coming.',
  `Every correct Good call earns ${BLUNDER_CHECK_SAFE_POINTS} point.`,
  `Catch the blunder for ${BLUNDER_CHECK_CATCH_POINTS} points. Caught or missed, you then get to find a better move for ${BLUNDER_CHECK_BETTER_MOVE_POINTS} more.`,
  'A false alarm ends the sequence, and running out of time scores nothing.',
];

/** What happens in a blunder-check sequence, one step each in Bruno's rules stepper before a
 * user's very first sequence (Phase 282 D-26; they sat on the Ready gate before): the drill is
 * timed, so a first-time user must not find out how it runs while the clock is ticking. It
 * opens with what the mode trains (D-36), then describes the flow, not the scoring (that is
 * `BLUNDER_CHECK_RULES`). */
export function blunderCheckIntroSteps(moveTimerSeconds: number): readonly string[] {
  return [
    'Strong players avoid blunders by checking every move before they play it, and this drill makes that a habit.',
    'Sequences of moves are replayed on the board. Once you have imported games, about half come from them, often with a blunder you made. The rest come from players at your level.',
    `Before each of your side's moves is played, an arrow shows it. Call it: Good or Blunder? You have ${moveTimerSeconds} seconds.`,
    'After a blunder, caught or missed, you get to find a better move. Then the solution shows what was going on.',
    'Not every sequence has a blunder, so stay alert on every move.',
  ];
}

/**
 * The blunder-check Ready gate bubble (L-02): which side the user plays and whose turn it is.
 * The turn sentence follows the gate's position: the start FEN on a fresh window (so a window
 * with no lead-in ply, where the first judged move is also the first ply, does not claim the
 * opponent moves first), or the position after the answered moves on a mid-sequence gate.
 */
export function blunderCheckReadyCopy(
  side: 'white' | 'black',
  sideToMove: 'white' | 'black',
): string {
  // "It's your turn" read as a request to move, but the user only judges a move the arrow shows.
  const mover = sideToMove === side ? 'your side' : 'your opponent';
  return `Check out the position: you play ${side}, and ${mover} moves next.`;
}

/**
 * The Threat Check Ready gate bubble (Phase 273 UAT): which side the user plays, since the
 * board's orientation alone does not say it in an endgame. The opponent always moves next: a
 * question follows an opponent move. Shorter than Blunder Check's line on purpose: at 375x553
 * the longer one pushed the Ready button under the bottom bar.
 */
export function threatCheckReadyCopy(side: 'white' | 'black'): string {
  return `You play ${side}. Your opponent moves next.`;
}

/**
 * The Ready gate between two questions (Phase 283): the last question ran out while the trainer
 * was away, so the next one waits for them. As short as the line above, for the same reason.
 */
export const THREAT_CHECK_RESUME_COPY = 'The sequence goes on with the next move.';

/** The blunder-check end screen's bubble: the band opener and a random training
 * rationale, as one line. Blunder check has no schedule or reminders yet (Phase 251), so there is
 * no "See you ..." or reminder ask. `rng` is injectable per the `pickBot` convention. */
export function blunderCheckScoreBubbleCopy(
  band: TrainRatingBand,
  rng: () => number = Math.random,
): ScoreBubbleCopy {
  const index = Math.min(
    Math.floor(rng() * BLUNDER_CHECK_RATIONALES.length),
    BLUNDER_CHECK_RATIONALES.length - 1,
  );
  const rationale = BLUNDER_CHECK_RATIONALES[index];
  const opener = sessionOpener(band);
  // One line on purpose: the rationale runs on from the opener, with no line break.
  return { lines: [rationale === undefined ? opener : `${opener} ${rationale}`] };
}

/** One-sentence rationales for the Threat Check drill, drawn at random after the band opener
 * on its end screen (Phase 282), as the blunder-check ones are. */
export const THREAT_CHECK_RATIONALES: readonly string[] = [
  'Every move your opponent plays changes what is attacked, and asking what it is for is the cheapest way to stop losing pieces.',
  'Many blunders are a threat that was never seen, so the question "what do they want?" is worth asking after every move.',
  'The goal is a habit: one quick look at what the last move attacks, before you think about your own plan.',
  'Seeing a threat takes seconds at the board. Missing it usually costs the game, which is why it is worth drilling.',
  'Strong players do not spot more of their own ideas first. They check what the opponent just threatened, then they think.',
  'A threat you see is half answered already, and this drill trains you to look for it on every move.',
  'Knowing when nothing is threatened matters too: it is what lets you play your own plan with a clear head.',
];

/** The Threat Check end screen's bubble: the band opener and a random training rationale, as
 * one line (the blunder-check end screen's shape). `rng` is injectable per the `pickBot`
 * convention. */
export function threatCheckScoreBubbleCopy(
  band: TrainRatingBand,
  rng: () => number = Math.random,
): ScoreBubbleCopy {
  const index = Math.min(
    Math.floor(rng() * THREAT_CHECK_RATIONALES.length),
    THREAT_CHECK_RATIONALES.length - 1,
  );
  const rationale = THREAT_CHECK_RATIONALES[index];
  const opener = sessionOpener(band);
  return { lines: [rationale === undefined ? opener : `${opener} ${rationale}`] };
}

export type ReminderAsk = 'remind_me' | 'scan_qr' | 'none';

export interface ScoreBubbleInput {
  /** Count of items NOT fully correct this session (guess or move wrong) —
   * drives the "nothing missed" variant. */
  missedCount: number;
  isFirstCompletedSession: boolean;
  /** The session held no puzzle from the user's own games — mirrors
   * `TrainSessionResponse.own_puzzle_count === 0`. */
  noOwnPuzzles: boolean;
  /** Which reminder ask closes the first-session and
   * no-own-puzzles variants. `remind_me` names the row button (mobile, standalone);
   * `scan_qr` points at the phone QR block the desktop score screen renders
   * below the row (desktop push only fires while the browser is running);
   * `none` is desktop with reminders already on a phone, where there is
   * nothing left to ask for. */
  reminderAsk: ReminderAsk;
  /** The session's rating band, for the result comment that opens every
   * variant except nothing-missed — `null` when nothing was scored
   * (`max === 0`). */
  band: TrainRatingBand | null;
  /** Selects the no-own-puzzles variant's copy AND, when
   * `isGuest` is true, replaces its reminder ask with
   * `GUEST_SIGNUP_ASK_SCORE` (a guest gets no reminder slot). */
  audience: TrainCopyAudience;
  /** Follows "See you ": `NextSessionWhen.seeYou` from `lib/trainNextSession.ts`. */
  nextSessionSeeYou: string;
}

export interface ScoreBubbleCopy {
  lines: string[];
}

/** Closes a perfect later session when there is no reminder ask
 * left to make (`none`). A clean sheet invites memorizing the answer, so the
 * slot restates the tour's "understand, don't memorize" goal. */
const NOTHING_MISSED_UNDERSTANDING_TIP =
  'Remember to analyze why the moves work or fail, not just memorize the best move.';

/**
 * Don't end a perfect session on the return counts alone: a desktop user who
 * missed nothing would never get the "scan the code below" install ask (or the
 * "Remind me" ask on a phone), the one variant that skipped it. The ask closes
 * this variant too: a first
 * completed session keeps the habit sentence in front of it (the user has
 * never heard about reminders yet); later sessions get the ask on its own,
 * and skip it entirely when there is nothing left to ask for (`none`).
 */
function nothingMissedReminderAsk(input: ScoreBubbleInput): string[] {
  if (input.isFirstCompletedSession) {
    return [`${MUST_SURVIVE_HABIT} ${REMINDER_ASK_COPY[input.reminderAsk]}`];
  }
  if (input.reminderAsk === 'none') return [NOTHING_MISSED_UNDERSTANDING_TIP];
  return [REMINDER_ASK_COPY[input.reminderAsk]];
}

/**
 * The score screen's bubble copy — four mutually exclusive
 * variants, evaluated in this precedence order: no own puzzles, nothing
 * missed, first completed session (result + the practice rationale, then the
 * habit sentence and reminder ask), later session (one-liner). The
 * rationale sits in line 1 of the first completed session in
 * the no-own-puzzles, perfect and regular branches alike. No variant says how
 * many puzzles come back or when (the per-puzzle verdict tails still do). The
 * bubble never exceeds two lines.
 */
export function scoreBubbleCopy(input: ScoreBubbleInput): ScoreBubbleCopy {
  const first = input.isFirstCompletedSession;
  if (input.noOwnPuzzles) {
    const key = audienceKey(input.audience);
    const opener = sessionOpener(input.band);
    // The note says where the puzzles came from; the guest sign-up line no longer
    // does, so every audience (guests included) gets it.
    const note = first ? NO_OWN_PUZZLES_NOTE_FIRST : NO_OWN_PUZZLES_NOTE_LATER;
    const opening = [opener, first ? PRACTICE_RATIONALE : '', note, NO_OWN_PUZZLES_SCORE_CLAUSE[key]]
      .filter((part) => part !== '')
      .join(' ');
    // A registered zero-game account gets the
    // "Import games" button in the bubble instead of a second line. The
    // reminder ask ("so the habit is there when they arrive") promised
    // mistakes that cannot arrive before an import exists.
    if (key === 'no_games') return { lines: [opening] };
    return {
      lines: [
        opening,
        input.audience.isGuest
          ? GUEST_SIGNUP_ASK_SCORE
          : NO_OWN_PUZZLES_REMINDER_ASK_COPY[input.reminderAsk],
      ],
    };
  }
  if (input.missedCount === 0) {
    const lead = first ? `Nothing got away today. ${PRACTICE_RATIONALE}` : 'Nothing got away today.';
    return { lines: [lead, ...nothingMissedReminderAsk(input)] };
  }
  if (first) {
    return {
      lines: [
        `${sessionOpener(input.band)} ${PRACTICE_RATIONALE}`,
        `${MUST_SURVIVE_HABIT} ${REMINDER_ASK_COPY[input.reminderAsk]}`,
      ],
    };
  }
  // BUG FIX: this said "See you tomorrow." unconditionally, which was wrong on
  // any sparse schedule (Tue/Fri) and contradicted the date under the bubble.
  return { lines: [`${sessionOpener(input.band)} See you ${input.nextSessionSeeYou}.`] };
}
