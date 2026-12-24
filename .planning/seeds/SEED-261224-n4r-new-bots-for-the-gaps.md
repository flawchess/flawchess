---
id: SEED-261224-n4r
status: promoted
planted: 2026-12-24
planted_during: relabelling the bots from games against humans (SEED-261224-b7s)
refined: 2026-12-24 (explore session: cast, weakening for the bottom row, decisions)
trigger_when: the owner promotes it, after Phase 288 (Sparring, which carries the new labels) is merged
scope: medium. 12 new bots in 3 rows, a sampling temperature for the bottom row, a calibration run, portraits and lines
---

# SEED-261224-n4r: 12 new bots, for beginners and for the gaps

Promoted: 2026-12-24 to Phase 289 (`phases/289-new-bots/`, branch `phase/289-new-bots`, stacked on Phase 288).

With honest labels the bots stand at about 1050, 1250, 1450, 1600, 2000 and 2400+ (Lichess scale). Nobody is
below 1000, between 1700 and 1900, or between 2050 and 2400. Idea (owner, 2026-12-24): a row of four bots (one per
style) for each gap, 24 to 36 bots.

## Who would use them (prod, 2026-12-24)

| New row | Players at that level, active in the last 30 days |
|---|---|
| about 800 | **79** of 279 chess.com players are below 500 there (about 1030 on Lichess), and 2 of 66 Lichess players below 1000 |
| about 1800 | 35 rated 1700 to 1899 |
| about 2200 | 11 rated 2050 to 2400, 4 above |

**The beginners' row matters most** (Claude's recommendation, first if they are not built together):

- 16 players at that level tried today's weakest bots, 40 games in all. They scored 51% on average, 6 of them below 35%, 4 never
  scored. Stronger players score 85% there.
- They are easy to miss: the stored rating (`user_rating_anchors`) has no value for chess.com games below 500. By that
  table only one active player is below 1000.

## What is known about the strength settings

Engine rating plus 225 is the label (`HUMAN_GAMES_SHIFT`). Values of the July sweep, bots without a style:

- **About 1800:** light search at engine Elo 1300 to 1700 gives 1740 to 1835. Likely easy.
- **About 2200:** deep search at 1500 gives 2190 and at 1900 2215 without a style, but the two deep-1500 bots with a style
  came out at 1950 and 2050. And deep 2300 is 2400+ against humans, above what its engine rating says. So probe deep 1700 and 1900
  with styles, and expect to correct them after human games.
- **About 800:** a higher sampling temperature on Maia's move probabilities, see "The bottom row, simulated".
- **Measuring 800:** the weakest engines on the calibration ladder (`sf0`, `maia700`) are at about 1300 and 1350 on the label's
  scale. A bot of 800 would lose nearly every game against them. Let it play the bots of the first row instead, whose
  strength against humans is known from 383 games.

## The cast (owner agreed 2026-12-24; portraits and lines may still be replaced later)

| Row | Attacker | Trickster | Grinder | Wall |
|---|---|---|---|---|
| ~800 | Gwen the Gosling | Hazel the Squirrel | Bean the Hamster | Clem the Clam |
| ~1800 | Roxy the Lynx | Inka the Octopus | Timber the Beaver | Clawdia the Crab |
| ~2200 | Finn the Shark | Jinx the Cobra | Cleo the Camel | Wanda the Walrus |

No name or species repeats one of the 24. The one-liners are the seeds of the bios. Temperament and accessory are
Claude's proposals (accessories follow the roster's rule: one each, none used twice).

| Bot | One-liner | Temperament | Accessory |
|---|---|---|---|
| Gwen | Chases everyone off the pond, forgets her own king | friendly | a saucepan worn as a helmet |
| Hazel | Sets traps, then forgets where she put them | friendly | a treasure map held upside down |
| Bean | Runs and runs, the wheel has not moved yet | friendly | a small towel around the neck |
| Clem | Snaps shut at the first sign of trouble, often with a piece still outside | friendly | a pearl |
| Roxy | Sits still for twenty moves, then pounces once | stern | none, the ear tufts carry it |
| Inka | Eight arms, one already on your rook | smart | a black rook in one arm |
| Timber | Gnaws at one pawn until the position falls | smart | a yellow hard hat |
| Clawdia | Steps sideways, pinches whatever comes close | stern | a knitted mitten on one claw |
| Finn | Smells a loose king across the board | stern | an eye patch |
| Jinx | Sways until you look at the wrong side | smart | a joker card |
| Cleo | Crosses a sixty-move endgame without a drink | smart | a canteen on a strap |
| Wanda | Lies down on the best square and stays | friendly | a captain's cap |

## The bottom row, simulated (2026-12-24)

Maia only, 300 games per setting against plain Maia 700 (the engine of today's bottom row), without styles and opening
books. Fit: mean log-likelihood of 12,014 real moves by 99 Lichess players rated 750 to 850 (benchmark DB, blitz and
rapid, from ply 8), higher is better. "Overlook" plays the move of the position as if the opponent had passed, except after
a capture, a check or a promotion.

| Setting | Against Maia 700 | 95% interval | Fit |
|---|---|---|---|
| Maia 700 | 0 | | -1.705 |
| Maia 1100 (for scale, about +200 on the labels) | +239 | +198 to +287 | |
| Maia 600 | -126 | -165 to -89 | -1.748 |
| Maia 600, temperature 1.2 | -235 | -282 to -195 | -1.798 |
| Maia 600, temperature 1.3 | -273 | -323 to -232 | -1.831 |
| Maia 700, temperature 1.5 | -299 | -352 to -255 | -1.831 |
| Maia 700, temperature 2.0 | -436 | -506 to -384 | |
| Maia 700, overlooks 50% | -79 | -116 to -43 | -1.783 |
| Maia 600, overlooks 50% | -217 | -263 to -176 | -1.825 |
| Maia 600, overlooks 30%, temperature 1.2 | -271 | -323 to -228 | -1.835 |

- **Overlooking the last move is out.** For the same loss of strength it departs further from real moves than temperature, and
  real players fit best with none of it.
- **No setting below plain Maia is more human.** Real players at 600 to 850 fit best at temperature 0.9 to 1.0. So
  the bottom row trades some realism for strength; use as little as reaches the target.
- **Target:** the row needs about -250 on the labels, which is about -300 here. Maia 700 at 1.5 is the starting point.
- **Odd moves:** moves to which Maia gives less than 1% are 3% of the real players' moves, 4% of plain Maia 700's and 9% at
  temperature 1.25 (1.5 not measured, more). Leaving those moves out is untested and not planned (see D1).
- **One bottom row is enough.** The conversion table ends at chess.com 500 (1030 on Lichess). Continued at its slope (57
  points per 100), a chess.com 200 player is at about 880. Of 297 active chess.com players 87 are below 500, 53 of them
  below 400. The seven below 300 who tried today's bottom row scored 33% in 9 games.
- **Speed:** Maia runs at 4,300 positions a second on the RTX 4060 (`onnxruntime-gpu[cuda,cudnn]==1.29.0` in a venv of its own,
  batches of 64), against 12 to 14 on the CPU, 71 with 8 processes. Rows without search can be calibrated in minutes that way. Scripts:
  `temp/new-bots/` (gitignored).

## Settled Decisions (2026-12-24)

- **All three rows together** (owner). Claude had suggested leaving ~2200 for later: about 15 active players, the most calibration.
- **D1, the bottom row gets weaker by temperature** (owner). For this row only, as a setting of its own in the bot's settings.
  This is an agreed exception to "Locked, do not revisit" in `selectBotMove.ts`; the other rows and `policyTemperature` in the
  search budget stay as they are. Start at Maia 700 with temperature 1.5 and move the value only if the row misses 800.
  "Just go with the moderate randomness" (owner): no further variants, moves below 1% are not blocked.
- **D2, one plain list, weakest on top** (owner). No jump to the player's level, it would skip the host's greeting.
- **Portraits must match the others** (owner). Same pipeline: a descriptor per bot in `personaAvatarPrompts.md`,
  `gen_persona_avatars.py` with two existing masters of the same column as reference images (the script only knows
  `--logo-ref` today). The owner sees them next to their neighbours before the merge.

Defaults set by Claude, the owner did not object:

- Ids 600, 1500 and 1700. The ~2200 row gets its label from the usual formula and is corrected when enough
  strong players have played it.
- New bots join the Train voices (by temperament) and the daily host rotation. The rotation is days modulo roster size, so
  the host of a given day changes once.
- "36 named opponents" at nine levels, from about 800, on the homepage and in the README.
- All 12 ship together.

## Before the calibration run

- **The harness does not start:** `scripts/lib/calibration-elo.mjs` imports `wilsonBounds` from
  `frontend/src/lib/scoreConfidence.ts`, which lost it in Phase 242 (#428, 2026-10-18).
- `BOT_STRENGTH_LOOKUP`, from which the harness picks the engine Elo of a rung, is still on the old scale.
- `EXPECTED_PERSONA_COUNT` (24), six rungs a style and `OPEN_ENDED_RUNG` are fixed in the two calibration scripts. The count is
  also in `gen_persona_avatars.py`, the rungs in `gen_exile_theme_art.py` (`_RUNGS`).

## What each new bot needs

- An id. `attacker-800` and the like are stored in `games.persona_id` and must stay. The number in it is only the
  row, so new rows need numbers in between: 600, 1500, 1700.
- Name, species, bio, temperament, spoken lines (`BOT_LINE_TABLES`, `ROSTER_GREETINGS`), and a skin and portrait for Pawn
  of Exile (`EXILE_SKINS`, `assets/personas-exile`), besides the regular portrait. The Exile portrait is derived from
  the regular one by `gen_exile_theme_art.py`, which needs the position of the eyes (`_EYES`). Words in Exile names have at
  most 9 letters.
- "24 named opponents" on the homepage and in the README, and "six levels".

## Open questions

- Do the odd moves of the bottom row look acceptable? The owner plays a few games against it before the merge.
- Does the bottom row land near 800 with styles and opening books? The calibration run answers it.

## Related

- SEED-261224-b7s (closed, the labels), SEED-114 (stronger bots, above today's top row).
