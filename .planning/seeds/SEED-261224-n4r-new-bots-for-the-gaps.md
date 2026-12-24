---
id: SEED-261224-n4r
status: dormant
planted: 2026-12-24
planted_during: relabelling the bots from games against humans (SEED-261224-b7s)
trigger_when: the owner promotes it. The new labels (branch `bots/human-labels`) come first
scope: medium. 12 new bots in 3 rows, a calibration run, portraits and lines for each
---

# SEED-261224-n4r: 12 new bots, for beginners and for the gaps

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
- **About 800:** needs something new. The lowest bots already use Maia at 700, its input ends at 600. Options: a higher
  sampling temperature on Maia's move probabilities (still human-like moves, more of the bad ones), or a bot that now and
  then overlooks something. No random moves: they do not look human.
- **Measuring 800:** the weakest engines on the calibration ladder (`sf0`, `maia700`) are at about 1300 and 1350 on the label's
  scale. A bot of 800 would lose nearly every game against them. Let it play the bots of the first row instead, whose
  strength against humans is known from 383 games.

## Before the calibration run

- **The harness does not start:** `scripts/lib/calibration-elo.mjs` imports `wilsonBounds` from
  `frontend/src/lib/scoreConfidence.ts`, which lost it in Phase 242 (#428, 2026-10-18).
- `BOT_STRENGTH_LOOKUP`, from which the harness picks the engine Elo of a rung, is still on the old scale.
- `EXPECTED_PERSONA_COUNT` (24), six rungs a style and `OPEN_ENDED_RUNG` are fixed in the two calibration scripts.

## What each new bot needs

- An id. `attacker-800` and the like are stored in `games.persona_id` and must stay. The number in it is only the
  row, so new rows need numbers in between: 600, 1500, 1700.
- Name, species, bio, temperament, spoken lines (`BOT_LINE_TABLES`, `ROSTER_GREETINGS`), and a skin and portrait for Pawn
  of Exile (`EXILE_SKINS`, `assets/personas-exile`), besides the regular portrait.
- "24 named opponents" on the homepage and in the README, and "six levels".

## Open questions

- All 12 at once, or the beginners' row first?
- Nine rows on a phone: is the list too long, or should it open at the player's level?
- Which weakening feels human at 800? Needs the owner's eye, not only a score.

## Related

- SEED-261224-b7s (closed, the labels), SEED-114 (stronger bots, above today's top row).
