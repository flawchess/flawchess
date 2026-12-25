/**
 * personaRegistry — the 36-slot exhaustive persona registry: 4 styles (`Attacker`/`Trickster`/`Grinder`/`Wall`, imported from
 * `styleOpeningLines.ts`) x 9 rungs (600/800/1000/1200/1400/1500/1600/1700/1800), each
 * slot a complete pinned `BotGameSettings` fragment: `botElo`, `blend`,
 * `style` (a plain `Style` key, resolved by the caller via
 * `BOT_STYLE_BUNDLES[persona.style]` — NEVER embedded/cloned here),
 * plus authored identity (`name`/`species`/`bio`/`avatarEmoji`).
 * `PERSONA_REGISTRY` is typed `Record<PersonaId, Persona>` over the
 * template-literal `PersonaId` union, so TypeScript enforces exhaustiveness
 * at compile time — omitting any of the 36 slots is a type error, mirroring
 * `botStyleBundles.ts`'s `Record<Style, BotStyleParams>` convention.
 *
 * Calibration provenance: `botElo` and `calibratedLabel` are sourced per-persona from the generated
 * `frontend/src/generated/personaCalibration.ts` (`PERSONA_CALIBRATION`,
 * keyed by `PersonaId`), produced by `scripts/calibration_persona_fit.py` +
 * `scripts/gen_persona_calibration.py` from the operator-run overnight
 * sweep (`bin/run_persona_calibration_sweep.sh`). `botElo` is the
 * RETARGETED engine-facing ELO input (bot-strength lookup) — it is not
 * `=== rung`. `calibratedLabel` is the rating a user sees, on the Lichess
 * scale: the bot's engine rating plus one shift fitted on the stored games
 * against humans (`reports/bots/bot-strength-2026-12-24.md`), rounded to 50
 * (`~1250`). The top rung carries a lower limit (`2400+`), because humans
 * score almost nothing against it.
 * `rung` is UNCHANGED in meaning: it stays the structural grid-position key
 * this registry is organized by, never a strength value.
 *
 * STALENESS: changing `botStyleBundles.ts`'s style params or the
 * anchor ladder invalidates this calibration — re-run the persona sweep
 * (`bin/run_persona_calibration_sweep.sh`) and regenerate
 * `personaCalibration.ts` before trusting these values again. No hash-guard
 * automation enforces this; it is a documented operator policy only.
 *
 * The rungs are ids, not ratings: they are stored with every bot game, so they stay as they are while the
 * labels move. The rows of about 800, 1800 and 2200 joined in Phase 289 under the free numbers 600, 1500
 * and 1700.
 *
 * Rung -> preset mapping (`RUNG_BLEND`, per `reports/data/bot-strength-lookup.json`'s
 * measured ranges — Human 900-1400, Light 1500-1600, Deep 1600-1800):
 *   600                 -> HUMAN_BLEND with `BEGINNER_SAMPLING_TEMPERATURE`, the only row that has one
 *   800/1000/1200/1400 -> HUMAN_BLEND (no search, raw Maia policy sample)
 *   1500                -> LIGHT_BLEND
 *   1600                -> the measured Light/Deep bands overlap exactly at
 *                          this boundary rung, so RUNG_BLEND[1600] holds one
 *                          canonical default (LIGHT_BLEND) for shape
 *                          completeness, but each of the 4 personas AT rung
 *                          1600 picks its own preset explicitly below
 *                          (justified per-style in the
 *                          persona's own doc comment) — RUNG_BLEND[1600]
 *                          alone is not read by every 1600-rung entry.
 *   1700                -> UPPER_DEEP_BLEND, but GRINDER_UPPER_DEEP_BLEND for the Grinder and
 *                          DEEP_BLEND for the Wall
 *   1800                -> DEEP_BLEND
 */

import type { Style } from '@/lib/engine/styleOpeningLines';
import { HUMAN_BLEND, LIGHT_BLEND, DEEP_BLEND } from '@/lib/playStyle';
import { PERSONA_CALIBRATION } from '@/generated/personaCalibration';
// Matches the integer in PERSONA_CALIBRATION's `label` ("~1250", "2400+").
// Named so the parse intent
// reads clearly at the call site rather than a bare regex literal.
const CALIBRATED_LABEL_INTEGER_PATTERN = /\d+/;
// Type-only import: `verbatimModuleSyntax` (tsconfig.app.json) erases this at
// compile time, so it introduces no runtime circular dependency even though
// `useBotGame.ts` also imports `PersonaId` from this module.
import type { BotGameSettings } from '@/hooks/useBotGame';

/** The 9 rungs every style ships. Row ids in ascending strength, not ratings (see the header). */
export type Rung = 600 | 800 | 1000 | 1200 | 1400 | 1500 | 1600 | 1700 | 1800;

/** All 9 rungs, ascending — the single source of truth `personasForSection`
 * and the registry-construction helpers below iterate over. Exported
 * so `PersonaGrid` can iterate rung-rows without duplicating
 * this ordering. */
export const RUNGS: readonly Rung[] = [600, 800, 1000, 1200, 1400, 1500, 1600, 1700, 1800];

/** Derived persona id: `${lowercase style}-${rung}`, e.g. `'attacker-800'`,
 * `'trickster-1600'`. A template-literal type over `Style`/`Rung` so every
 * valid id is enumerable and a typo is a compile error. */
export type PersonaId = `${Lowercase<Style>}-${Rung}`;

/**
 * The Train bot-casting axis. Deliberately orthogonal to
 * `style`/`rung` — a persona's playstyle identity (Attacker/Trickster/etc.)
 * says nothing about the VOICE it should speak with when narrating a Train
 * puzzle. `trainBotCopy.ts`'s `BY_TEMPERAMENT` pools are derived from this
 * field alone; there is no separate hand-maintained id list to keep in sync.
 */
export type Temperament = 'stern' | 'friendly' | 'smart';

/** A single persona slot: a complete, named, pinned opponent identity. */
/** Item rarity in the Exile theme, from common to best. Its colors are in index.css. */
export type PersonaRarity = 'normal' | 'magic' | 'rare' | 'unique';

export interface Persona {
  id: PersonaId;
  style: Style;
  rung: Rung;
  /** Engine-facing ELO input — RETARGETED per the persona's own preset via
   * the bot-strength lookup (see the calibration-provenance note above), read
   * from `PERSONA_CALIBRATION[id].botElo`. Not `=== rung`. */
  botElo: number;
  /** The displayed rating (`~1250`, or `2400+` for a lower limit),
   * read from `PERSONA_CALIBRATION[id].label`. This is
   * what `PersonaCard`/`PersonaDetailSurface` render — never `~${rung}`. */
  calibratedLabel: string;
  /** The search-preset blend (`HUMAN_BLEND` / `LIGHT_BLEND` / `DEEP_BLEND`,
   * see `playStyle.ts`, or one of the two `UPPER_DEEP_BLEND`s below). Always one of those named constants, never a raw
   * literal, so a persona's preset is traceable back to its named regime. */
  blend: number;
  /** Set for the bottom row only, see `BEGINNER_SAMPLING_TEMPERATURE`. */
  samplingTemperature?: number;
  name: string;
  species: string;
  bio: string;
  /** Placeholder-avatar glyph — species-appropriate emoji rendered on
   * the persona's per-style tint (`personaAvatars.ts`). */
  avatarEmoji: string;
  /** Optional per-persona override for the avatar image URL. No registry entry
   * sets it, an app theme may (`themedPersona.ts`); `resolveAvatarSrc`
   * (personaAvatars.ts) prefers it when present and otherwise falls back to
   * the glob-backed lookup keyed by persona id. */
  avatarSrc?: string;
  /** One line of flavor text for the detail dialog, set by an app theme only. */
  flavor?: string;
  /** How the Exile theme ranks this bot as loot; it colors the name. */
  rarity?: PersonaRarity;
  /**
   * The Train bot-casting voice. Required on every entry —
   * `Record<PersonaId, Persona>` makes a missed slot a compile error, which
   * is the guarantee that keeps the three casting pools (stern/friendly/
   * smart) always non-empty and exhaustive without a hand-maintained id
   * list. Set per a reviewed table (11 stern, 11 smart, 14 friendly).
   */
  temperament: Temperament;
}

/**
 * The Deep search, but the bot picks the best of its candidate moves more often. It lifts the row below the
 * top from about 2100 to 2200 and more; more engine Elo hardly helps there, and at 2300 they would be the top
 * row's bots. No button on the custom bot screen, so it is not in `playStyle.ts`. The labels were measured with
 * it (`.planning/phases/289-new-bots/CALIBRATION.md`).
 */
export const UPPER_DEEP_BLEND = 0.7;

/** At 0.7 the Grinder of this row measured stronger than the one of the top row. */
export const GRINDER_UPPER_DEEP_BLEND = 0.6;

/**
 * Rung -> preset blend lookup. `Record<Rung, number>` enforces every rung
 * resolves to SOME defined blend even though, per the header note,
 * `RUNG_BLEND[1600]` is a canonical default rather than a value every
 * 1600-rung persona actually reads (those pick explicitly, justified inline
 * per persona below).
 */
export const RUNG_BLEND: Record<Rung, number> = {
  600: HUMAN_BLEND,
  800: HUMAN_BLEND,
  1000: HUMAN_BLEND,
  1200: HUMAN_BLEND,
  1400: HUMAN_BLEND,
  1500: LIGHT_BLEND,
  1600: LIGHT_BLEND,
  1700: UPPER_DEEP_BLEND,
  1800: DEEP_BLEND,
};

/**
 * How much the bottom row flattens Maia's move probabilities (`BotSettings.samplingTemperature`). Maia at its
 * lowest useful rating plays at about 1050 on the players' scale; this makes it about 250 points weaker, by
 * playing the less likely human moves more often (Phase 289 D-2). The row's labels were measured with it.
 */
const BEGINNER_SAMPLING_TEMPERATURE = 1.5;

/** Builds a persona's derived id from its style + rung — the single place
 * the `${lowercase}-${rung}` shape is constructed, so every entry below and
 * every test stay in lockstep. */
function personaId(style: Style, rung: Rung): PersonaId {
  return `${style.toLowerCase() as Lowercase<Style>}-${rung}`;
}

// ─── Attacker — Gosling -> Wasp -> Terrier -> Falcon -> Wolverine -> Rooster -> Ram -> Shark -> Bull ──────
// Small, fast, biting animals at the low rungs growing into larger,
// full-force chargers at the top — matches the style's aggressive,
// complicating identity (size-ladder convention).

const ATTACKER_PERSONAS: Record<`attacker-${Rung}`, Persona> = {
  'attacker-600': {
    id: personaId('Attacker', 600),
    style: 'Attacker',
    rung: 600,
    botElo: PERSONA_CALIBRATION['attacker-600'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['attacker-600'].label,
    blend: RUNG_BLEND[600],
    samplingTemperature: BEGINNER_SAMPLING_TEMPERATURE,
    name: 'Gwen the Gosling',
    species: 'Gosling',
    bio: 'Gwen chases everyone off the pond and forgets her own king while she does it. She gives check because she can and leaves pieces behind on the way, so stay calm and pick them up.',
    avatarEmoji: '🐣',
    temperament: 'friendly',
  },
  'attacker-800': {
    id: personaId('Attacker', 800),
    style: 'Attacker',
    rung: 800,
    botElo: PERSONA_CALIBRATION['attacker-800'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['attacker-800'].label,
    blend: RUNG_BLEND[800],
    name: 'Ziggy the Wasp',
    species: 'Wasp',
    bio: 'Ziggy buzzes toward your king the moment the position opens, sting first, plan later. At this level the checks and captures come fast and reckless — watch for a hanging piece mid-swarm.',
    avatarEmoji: '🐝',
    temperament: 'friendly',
  },
  'attacker-1000': {
    id: personaId('Attacker', 1000),
    style: 'Attacker',
    rung: 1000,
    botElo: PERSONA_CALIBRATION['attacker-1000'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['attacker-1000'].label,
    blend: RUNG_BLEND[1000],
    name: 'Duke the Terrier',
    species: 'Terrier',
    bio: 'Duke barks first and calculates second, snapping up any pawn within reach. He is getting better at picking his fights, but a loose piece still tempts him more than it should.',
    avatarEmoji: '🐕',
    temperament: 'friendly',
  },
  'attacker-1200': {
    id: personaId('Attacker', 1200),
    style: 'Attacker',
    rung: 1200,
    botElo: PERSONA_CALIBRATION['attacker-1200'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['attacker-1200'].label,
    blend: RUNG_BLEND[1200],
    name: 'Talon the Falcon',
    species: 'Falcon',
    bio: 'Talon circles quietly before diving — checks and captures are chosen, not just thrown. Watch for a sudden pawn storm the moment your king looks exposed.',
    avatarEmoji: '🦅',
    temperament: 'stern',
  },
  'attacker-1400': {
    id: personaId('Attacker', 1400),
    style: 'Attacker',
    rung: 1400,
    botElo: PERSONA_CALIBRATION['attacker-1400'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['attacker-1400'].label,
    blend: RUNG_BLEND[1400],
    name: 'Fury the Wolverine',
    species: 'Wolverine',
    bio: 'Fury does not wait for a clean opening; she tears into any weakness she can find. Her attacks carry real teeth now, but she can still overextend chasing one more sacrifice.',
    avatarEmoji: '🐺',
    temperament: 'stern',
  },
  'attacker-1500': {
    id: personaId('Attacker', 1500),
    style: 'Attacker',
    rung: 1500,
    botElo: PERSONA_CALIBRATION['attacker-1500'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['attacker-1500'].label,
    blend: RUNG_BLEND[1500],
    name: 'Knox the Rooster',
    species: 'Rooster',
    bio: 'Knox knocks twice, and the second time your king is standing in the open. He looks a little ahead before he swings, so keep your guard up, above all when nothing seems to be happening.',
    avatarEmoji: '🐓',
    temperament: 'stern',
  },
  // 1600 -> Light: an attacker's identity is carried
  // mostly by the feature multipliers + gambit book, not by heavy search —
  // Light keeps the pace sharp without slowing into a calculating Deep bot.
  'attacker-1600': {
    id: personaId('Attacker', 1600),
    style: 'Attacker',
    rung: 1600,
    botElo: PERSONA_CALIBRATION['attacker-1600'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['attacker-1600'].label,
    blend: LIGHT_BLEND,
    name: 'Butch the Ram',
    species: 'Ram',
    bio: 'Butch charges with real calculation behind the horns, softmax-picking the sharpest line on the board. He is comfortable trading material for initiative — and usually right to.',
    avatarEmoji: '🐏',
    temperament: 'stern',
  },
  'attacker-1700': {
    id: personaId('Attacker', 1700),
    style: 'Attacker',
    rung: 1700,
    botElo: PERSONA_CALIBRATION['attacker-1700'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['attacker-1700'].label,
    blend: RUNG_BLEND[1700],
    name: 'Finn the Shark',
    species: 'Shark',
    bio: 'Finn smells a loose king across the whole board. He calculates before he bites, and he happily pays a piece for open water around your king.',
    avatarEmoji: '🦈',
    temperament: 'stern',
  },
  'attacker-1800': {
    id: personaId('Attacker', 1800),
    style: 'Attacker',
    rung: 1800,
    botElo: PERSONA_CALIBRATION['attacker-1800'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['attacker-1800'].label,
    blend: RUNG_BLEND[1800],
    name: 'Diesel the Bull',
    species: 'Bull',
    bio: 'Diesel calculates deep before he charges, and by the time you feel the pressure it is already too late to retreat cleanly. He accepts the odd wild sacrifice as the price of a relentless attack.',
    avatarEmoji: '🐂',
    temperament: 'stern',
  },
};

// ─── Trickster — Monkey -> Magpie -> Ferret -> Fox -> Raccoon -> Cat -> Coyote -> Bat -> Hyena ─────
// Cheap trap lines at the low rungs, full swindle mode + high variance from
// 1600 up.

const TRICKSTER_PERSONAS: Record<`trickster-${Rung}`, Persona> = {
  'trickster-600': {
    id: personaId('Trickster', 600),
    style: 'Trickster',
    rung: 600,
    botElo: PERSONA_CALIBRATION['trickster-600'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['trickster-600'].label,
    blend: RUNG_BLEND[600],
    samplingTemperature: BEGINNER_SAMPLING_TEMPERATURE,
    name: 'Coco the Monkey',
    species: 'Monkey',
    bio: 'Coco leaves a banana peel on the board and cannot stop giggling about it. Expect strange first moves and a surprise or two, and when a piece looks free, it usually is: she forgot it while she was swinging around.',
    avatarEmoji: '🐒',
    temperament: 'friendly',
  },
  'trickster-800': {
    id: personaId('Trickster', 800),
    style: 'Trickster',
    rung: 800,
    botElo: PERSONA_CALIBRATION['trickster-800'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['trickster-800'].label,
    blend: RUNG_BLEND[800],
    name: 'Miko the Magpie',
    species: 'Magpie',
    bio: 'Miko loves a shiny trap — Bongclouds, Grobs, anything that looks silly but bites back. At this level the traps are simple, but they catch more players than you would expect.',
    avatarEmoji: '🐦',
    temperament: 'friendly',
  },
  'trickster-1000': {
    id: personaId('Trickster', 1000),
    style: 'Trickster',
    rung: 1000,
    botElo: PERSONA_CALIBRATION['trickster-1000'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['trickster-1000'].label,
    blend: RUNG_BLEND[1000],
    name: 'Slinky the Ferret',
    species: 'Ferret',
    bio: 'Slinky slips into an odd opening and waits to see if you notice. His traps are still fairly easy to spot if you are paying attention, but plenty of players are not.',
    avatarEmoji: '🐿️',
    temperament: 'friendly',
  },
  'trickster-1200': {
    id: personaId('Trickster', 1200),
    style: 'Trickster',
    rung: 1200,
    botElo: PERSONA_CALIBRATION['trickster-1200'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['trickster-1200'].label,
    blend: RUNG_BLEND[1200],
    name: 'Vix the Fox',
    species: 'Fox',
    bio: 'Vix mixes real openings with the occasional trick line, keeping you guessing about which game you are actually in. She is patient enough to wait for the swindle to ripen.',
    avatarEmoji: '🦊',
    temperament: 'smart',
  },
  'trickster-1400': {
    id: personaId('Trickster', 1400),
    style: 'Trickster',
    rung: 1400,
    botElo: PERSONA_CALIBRATION['trickster-1400'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['trickster-1400'].label,
    blend: RUNG_BLEND[1400],
    name: 'Riko the Raccoon',
    species: 'Raccoon',
    bio: 'Riko digs through the position looking for something to steal — a fork, a pin, a moment of confusion. He plays a real game, but never quite gives up on the trap underneath it.',
    avatarEmoji: '🦝',
    temperament: 'smart',
  },
  'trickster-1500': {
    id: personaId('Trickster', 1500),
    style: 'Trickster',
    rung: 1500,
    botElo: PERSONA_CALIBRATION['trickster-1500'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['trickster-1500'].label,
    blend: RUNG_BLEND[1500],
    name: 'Onyx the Cat',
    species: 'Cat',
    bio: 'Onyx looked into her crystal ball and put a piece there last week. She likes messy positions with several threats at once, so when you have found one threat, look for the second.',
    avatarEmoji: '🐈',
    temperament: 'smart',
  },
  // 1600 -> Deep: "swindle mode + high
  // variance at 1600+" reads as needing real search to conjure a genuine
  // swindle chance, not just book knowledge — Deep pairs the highest
  // varianceBonus of the 4 styles with the calculation to exploit it.
  'trickster-1600': {
    id: personaId('Trickster', 1600),
    style: 'Trickster',
    rung: 1600,
    botElo: PERSONA_CALIBRATION['trickster-1600'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['trickster-1600'].label,
    blend: DEEP_BLEND,
    name: 'Sly the Coyote',
    species: 'Coyote',
    bio: 'Sly enters swindle mode here, favoring sharp, high-variance lines that are easy to misplay under pressure. She is not always objectively best, but she is very good at making you second-guess yourself.',
    avatarEmoji: '🐺',
    temperament: 'smart',
  },
  'trickster-1700': {
    id: personaId('Trickster', 1700),
    style: 'Trickster',
    rung: 1700,
    botElo: PERSONA_CALIBRATION['trickster-1700'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['trickster-1700'].label,
    blend: RUNG_BLEND[1700],
    name: 'Vlad the Bat',
    species: 'Bat',
    bio: 'Vlad invites you in, offers you a piece, and quietly locks the door behind you. The trap is usually one move deeper than it seems, and he has checked it before he sets it.',
    avatarEmoji: '🦇',
    temperament: 'smart',
  },
  'trickster-1800': {
    id: personaId('Trickster', 1800),
    style: 'Trickster',
    rung: 1800,
    botElo: PERSONA_CALIBRATION['trickster-1800'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['trickster-1800'].label,
    blend: RUNG_BLEND[1800],
    name: 'Cackle the Hyena',
    species: 'Hyena',
    bio: 'Cackle hunts for chaos, steering into the sharpest, most unbalanced positions the book allows. By this level the swindles are backed by real calculation — underestimate her at your own risk.',
    avatarEmoji: '🐆',
    temperament: 'stern',
  },
};

// ─── Grinder — Hamster -> Ant -> Mole -> Otter -> Penguin -> Beaver -> Ox -> Moose -> Gorilla ───────────
// Trade-happy, steers toward simplified endgames, never resigns early
// (playing it trains exactly what FlawChess measures).

const GRINDER_PERSONAS: Record<`grinder-${Rung}`, Persona> = {
  'grinder-600': {
    id: personaId('Grinder', 600),
    style: 'Grinder',
    rung: 600,
    botElo: PERSONA_CALIBRATION['grinder-600'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['grinder-600'].label,
    blend: RUNG_BLEND[600],
    samplingTemperature: BEGINNER_SAMPLING_TEMPERATURE,
    name: 'Bean the Hamster',
    species: 'Hamster',
    bio: 'Bean runs and runs, and the wheel has not moved yet. He swaps off whatever he can and never resigns, even when there is nothing left to run with.',
    avatarEmoji: '🐹',
    temperament: 'friendly',
  },
  'grinder-800': {
    id: personaId('Grinder', 800),
    style: 'Grinder',
    rung: 800,
    botElo: PERSONA_CALIBRATION['grinder-800'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['grinder-800'].label,
    blend: RUNG_BLEND[800],
    name: 'Pip the Ant',
    species: 'Ant',
    bio: 'Pip trades pieces the moment she gets the chance, happiest when the board is empty and simple. She is not fighting for the initiative — she is fighting for the endgame.',
    avatarEmoji: '🐜',
    temperament: 'friendly',
  },
  'grinder-1000': {
    id: personaId('Grinder', 1000),
    style: 'Grinder',
    rung: 1000,
    botElo: PERSONA_CALIBRATION['grinder-1000'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['grinder-1000'].label,
    blend: RUNG_BLEND[1000],
    name: 'Dig the Mole',
    species: 'Mole',
    bio: 'Dig burrows toward a simplified position, offering trades whenever the exchange is even. He rarely storms forward — he would rather grind you down one pawn at a time.',
    avatarEmoji: '🐹',
    temperament: 'smart',
  },
  'grinder-1200': {
    id: personaId('Grinder', 1200),
    style: 'Grinder',
    rung: 1200,
    botElo: PERSONA_CALIBRATION['grinder-1200'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['grinder-1200'].label,
    blend: RUNG_BLEND[1200],
    name: 'Otto the Otter',
    species: 'Otter',
    bio: 'Otto swims calmly toward the endgame, trading down whenever the position allows it. He never resigns early, choosing to paddle on even in a difficult position.',
    avatarEmoji: '🦦',
    temperament: 'smart',
  },
  'grinder-1400': {
    id: personaId('Grinder', 1400),
    style: 'Grinder',
    rung: 1400,
    botElo: PERSONA_CALIBRATION['grinder-1400'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['grinder-1400'].label,
    blend: RUNG_BLEND[1400],
    name: 'Nell the Penguin',
    species: 'Penguin',
    bio: 'Nell simply outlasts people. She trades down without fuss and settles into the endgame like it is the part she was waiting for, unbothered by how long it takes.',
    avatarEmoji: '🐧',
    temperament: 'stern',
  },
  'grinder-1500': {
    id: personaId('Grinder', 1500),
    style: 'Grinder',
    rung: 1500,
    botElo: PERSONA_CALIBRATION['grinder-1500'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['grinder-1500'].label,
    blend: RUNG_BLEND[1500],
    name: 'Timber the Beaver',
    species: 'Beaver',
    bio: 'Timber gnaws at one pawn until the whole position falls. He looks for the trade that leaves you with the weaker pawns, and then he keeps chewing.',
    avatarEmoji: '🦫',
    temperament: 'smart',
  },
  // 1600 -> Deep: Grinder's identity is fundamentally
  // calculation-driven (steering toward favorable trades and endgames), so
  // pairing it with heavier search fits better than the lighter Light preset.
  'grinder-1600': {
    id: personaId('Grinder', 1600),
    style: 'Grinder',
    rung: 1600,
    botElo: PERSONA_CALIBRATION['grinder-1600'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['grinder-1600'].label,
    blend: DEEP_BLEND,
    name: 'Tank the Ox',
    species: 'Ox',
    bio: 'Tank plows through complications by simplifying them away, trading pieces until only the essentials remain. He is stubborn in a lost position, playing on long past the point most bots would resign.',
    avatarEmoji: '🐂',
    temperament: 'stern',
  },
  'grinder-1700': {
    id: personaId('Grinder', 1700),
    style: 'Grinder',
    rung: 1700,
    botElo: PERSONA_CALIBRATION['grinder-1700'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['grinder-1700'].label,
    blend: GRINDER_UPPER_DEEP_BLEND,
    name: 'Gunnar the Moose',
    species: 'Moose',
    bio: 'Gunnar walks through a sixty-move endgame as if it were fresh snow, slowly and without a break. He works out which endgames are good for him, trades into one of them, and his lantern burns longer than your patience.',
    avatarEmoji: '🦌',
    temperament: 'smart',
  },
  'grinder-1800': {
    id: personaId('Grinder', 1800),
    style: 'Grinder',
    rung: 1800,
    botElo: PERSONA_CALIBRATION['grinder-1800'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['grinder-1800'].label,
    blend: RUNG_BLEND[1800],
    name: 'Gus the Gorilla',
    species: 'Gorilla',
    bio: 'Gus calculates his way into favorable trades, steering the game toward the flat, grounded endgames he measures best in. He genuinely enjoys a long fight and will not give up a difficult position without one.',
    avatarEmoji: '🦍',
    temperament: 'stern',
  },
};

// ─── Wall — Hermit Crab -> Snail -> Hedgehog -> Turtle -> Badger -> Meerkat -> Armadillo -> Bear -> Hippo ───
// Fixed system openings, simplifying trades, welcomes an early draw a bit
// more readily than dead-equal.

const WALL_PERSONAS: Record<`wall-${Rung}`, Persona> = {
  'wall-600': {
    id: personaId('Wall', 600),
    style: 'Wall',
    rung: 600,
    botElo: PERSONA_CALIBRATION['wall-600'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['wall-600'].label,
    blend: RUNG_BLEND[600],
    samplingTemperature: BEGINNER_SAMPLING_TEMPERATURE,
    name: 'Tuck the Hermit Crab',
    species: 'Hermit Crab',
    bio: 'Tuck moved into an old tin can for one night and has not come out since. He wants a quiet game and would be glad about a draw, so look for what he left lying outside.',
    avatarEmoji: '🦀',
    temperament: 'friendly',
  },
  'wall-800': {
    id: personaId('Wall', 800),
    style: 'Wall',
    rung: 800,
    botElo: PERSONA_CALIBRATION['wall-800'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['wall-800'].label,
    blend: RUNG_BLEND[800],
    name: 'Sheldon the Snail',
    species: 'Snail',
    bio: 'Sheldon retreats into his shell at the first sign of trouble, preferring a slow, solid setup over any early adventure. He is happy to trade down toward a draw well before things get complicated.',
    avatarEmoji: '🐌',
    temperament: 'friendly',
  },
  'wall-1000': {
    id: personaId('Wall', 1000),
    style: 'Wall',
    rung: 1000,
    botElo: PERSONA_CALIBRATION['wall-1000'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['wall-1000'].label,
    blend: RUNG_BLEND[1000],
    name: 'Spike the Hedgehog',
    species: 'Hedgehog',
    bio: 'Spike curls into a tight, prickly system and dares you to break through it. He welcomes an early draw more readily than most, content to hold rather than fight.',
    avatarEmoji: '🦔',
    temperament: 'friendly',
  },
  'wall-1200': {
    id: personaId('Wall', 1200),
    style: 'Wall',
    rung: 1200,
    botElo: PERSONA_CALIBRATION['wall-1200'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['wall-1200'].label,
    blend: RUNG_BLEND[1200],
    name: 'Shelly the Turtle',
    species: 'Turtle',
    bio: 'Shelly plays the same fixed system regardless of what you throw at her, trading pieces whenever the position allows it. She never storms forward — patience is the whole plan.',
    avatarEmoji: '🐢',
    temperament: 'friendly',
  },
  'wall-1400': {
    id: personaId('Wall', 1400),
    style: 'Wall',
    rung: 1400,
    botElo: PERSONA_CALIBRATION['wall-1400'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['wall-1400'].label,
    blend: RUNG_BLEND[1400],
    name: 'Bruno the Badger',
    species: 'Badger',
    bio: 'Bruno digs into his favorite system openings and holds his ground, trading down at every opportunity. He is a touch too eager to offer a draw, even from a perfectly fine position.',
    avatarEmoji: '🦡',
    temperament: 'friendly',
  },
  'wall-1500': {
    id: personaId('Wall', 1500),
    style: 'Wall',
    rung: 1500,
    botElo: PERSONA_CALIBRATION['wall-1500'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['wall-1500'].label,
    blend: RUNG_BLEND[1500],
    name: 'Mira the Meerkat',
    species: 'Meerkat',
    bio: 'Mira stands guard and has seen your attack coming since breakfast. She closes the position first, checks that nothing is hanging, and then waits for you to lose patience.',
    avatarEmoji: '🐿️',
    temperament: 'stern',
  },
  // 1600 -> Light: Wall's identity is carried mainly by
  // its system book + simplifying trades rather than deep calculation, so
  // the lighter preset is the better fit — Deep is reserved for the 1800
  // ceiling where "genuinely difficult wall to crack" needs real depth.
  'wall-1600': {
    id: personaId('Wall', 1600),
    style: 'Wall',
    rung: 1600,
    botElo: PERSONA_CALIBRATION['wall-1600'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['wall-1600'].label,
    blend: LIGHT_BLEND,
    name: 'Rocco the Armadillo',
    species: 'Armadillo',
    bio: 'Rocco calculates deep to keep everything under control, curling into the least chaotic line available whenever the position allows it. By this level his system openings and simplifying trades add up to a genuinely difficult wall to crack.',
    avatarEmoji: '🐢',
    temperament: 'smart',
  },
  // Not `RUNG_BLEND[1700]`: with the plain Deep search he is already close to the Wall of the top row.
  'wall-1700': {
    id: personaId('Wall', 1700),
    style: 'Wall',
    rung: 1700,
    botElo: PERSONA_CALIBRATION['wall-1700'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['wall-1700'].label,
    blend: DEEP_BLEND,
    name: 'Boris the Bear',
    species: 'Bear',
    bio: 'Boris sits down on the best square and opens the honey. He calculates just enough to be sure that nobody can move him, and he does not mind sharing the point at all.',
    avatarEmoji: '🐻',
    temperament: 'friendly',
  },
  'wall-1800': {
    id: personaId('Wall', 1800),
    style: 'Wall',
    rung: 1800,
    botElo: PERSONA_CALIBRATION['wall-1800'].botElo,
    calibratedLabel: PERSONA_CALIBRATION['wall-1800'].label,
    blend: RUNG_BLEND[1800],
    name: 'Hilda the Hippo',
    species: 'Hippo',
    bio: 'Hilda calculates carefully to keep the position as flat and quiet as possible, smothering complications before they start. She is genuinely comfortable steering toward a solid, simplified draw, and by this level she is very hard to talk out of one.',
    avatarEmoji: '🦛',
    temperament: 'smart',
  },
};

/**
 * The exhaustive 36-slot registry. `Record<PersonaId, Persona>` — TypeScript
 * enforces every one of the 36 template-literal ids is present; omitting a
 * slot is a compile error, mirroring `BOT_STYLE_BUNDLES`'s exhaustiveness
 * guarantee.
 */
export const PERSONA_REGISTRY: Record<PersonaId, Persona> = {
  ...ATTACKER_PERSONAS,
  ...TRICKSTER_PERSONAS,
  ...GRINDER_PERSONAS,
  ...WALL_PERSONAS,
};

/** Section display order for the Bots page grid: "Wall", never
 * "Solid Wall"/"Great Wall". */
export const STYLE_SECTION_ORDER: readonly Style[] = ['Attacker', 'Trickster', 'Grinder', 'Wall'];

/** Returns `style`'s 9 personas ascending by rung (600 -> 1800). */
export function personasForSection(style: Style): Persona[] {
  return RUNGS.map((rung) => PERSONA_REGISTRY[personaId(style, rung)]);
}

/**
 * Rung-major accessor (transposed grid): returns the 4 personas
 * AT `rung`, one per style, in `STYLE_SECTION_ORDER` order. Mirrors
 * `personasForSection`'s abstraction level so `PersonaGrid` can iterate
 * `RUNGS` (rows) outer x this (columns) inner without ever touching
 * `PERSONA_REGISTRY` directly.
 */
export function personasForRung(rung: Rung): Persona[] {
  return STYLE_SECTION_ORDER.map((style) => PERSONA_REGISTRY[personaId(style, rung)]);
}

/**
 * Plain guarded object-index lookup: never throws,
 * never uses a dynamic `require`/`eval`. An unrecognized or `undefined` id
 * resolves to `undefined` — every downstream consumer (clock strip, result
 * surfaces) null-coalesces to an unstyled fallback.
 */
export function personaForId(id: PersonaId | string | undefined): Persona | undefined {
  if (id === undefined) return undefined;
  return (PERSONA_REGISTRY as Record<string, Persona>)[id];
}

/**
 * Extracts the persona's CALIBRATED ELO (the value a user sees, e.g.
 * `~1050` -> `1050`, `2400+` -> `2400`) from `calibratedLabel` — NOT
 * `botElo`, which is the retargeted internal engine dial (e.g. `attacker-800`
 * has `botElo: 700`). Every label in `personaCalibration.ts` holds one
 * integer, so a single digit-run match is sufficient; falls back to
 * `botElo` on the (currently unreachable) no-match case rather than NaN.
 */
export function personaCalibratedElo(persona: Persona): number {
  const match = persona.calibratedLabel.match(CALIBRATED_LABEL_INTEGER_PATTERN);
  if (match === null) return persona.botElo;
  return Number(match[0]);
}

/** True when the displayed rating is a lower limit (`2400+`), not an estimate. */
export function personaRatingIsLowerLimit(persona: Persona): boolean {
  return persona.calibratedLabel.endsWith('+');
}

/**
 * The ONE shared `settings.personaId -> Persona` lookup — every
 * in-game/result-surface consumer (clock strip, result copy) calls this
 * instead of re-implementing the
 * `settings.personaId ? PERSONA_REGISTRY[...] : undefined` ternary inline.
 * Returns `undefined` for a Custom-mode game (`personaId` unset) or an
 * unrecognized/removed id (`personaForId`'s existing guarded-lookup
 * contract) — every caller null-coalesces to the generic fallback.
 */
export function personaFor(settings: BotGameSettings): Persona | undefined {
  return settings.personaId ? personaForId(settings.personaId) : undefined;
}
