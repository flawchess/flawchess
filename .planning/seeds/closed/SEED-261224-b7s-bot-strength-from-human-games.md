---
id: SEED-261224-b7s
status: closed
closed: 2026-12-24
planted: 2026-12-24
planted_during: explore session on Sparring (SEED-261204-eji)
trigger_when: before SEED-261204-eji is promoted (owner, 2026-12-24)
scope: small to medium. An analysis of the stored bot games first; new labels only if it supports them
---

# SEED-261224-b7s: How strong are our bots against humans?

**Closed 2026-12-24.** Analysis in Phase 288 (`reports/bots/bot-strength-2026-12-24.md`), new labels on branch
`bots/human-labels` the same day. Every label is now the bot's engine rating plus 225, on the Lichess scale; the top row
reads "2400+". How the bots play did not change. Owner's decisions: labels only, "2400+" for the top row, new bots for
the gaps as a seed of their own (SEED-261224-n4r).

The bot ratings come from engine calibration games. Enough games against real players are stored now to
check them. Sparring's leaderboard rule compares bot and player ratings, and the Bots page shows them
to everyone.

## What Was Established (prod, 2026-12-24)

Persona games of 20 plies or more with a player rating, owner excluded, every player weighted equally
within a band. Expected is the plain Elo formula.

| Bot label | Games | Players | Avg bot | Avg player | Player score | Expected | Score without unmated losses |
|---|---|---|---|---|---|---|---|
| 750-850 | 275 | 55 | 794 | 1333 | 0.79 | 0.92 | 0.92 |
| 900-1050 | 400 | 35 | 989 | 1320 | 0.62 | 0.80 | 0.77 |
| 1100-1250 | 183 | 24 | 1207 | 1464 | 0.46 | 0.72 | 0.79 |
| 1300-1450 | 163 | 26 | 1359 | 1531 | 0.42 | 0.65 | 0.64 |
| 1500-1800 | 191 | 23 | 1700 | 1693 | 0.07 | 0.54 | 0.18 |

- **Below 1500 the labels look plausible.** The gap closes when losses without checkmate are dropped.
  That drops real losses too, so the truth lies between the two score columns.
- **From 1500 up the bots are clearly stronger than labelled,** under either reading.
- The engine recalibration of 2026-08 found no shift (SEED-133, closed). It played bots against
  engines; this is the first look at games against humans, so the two do not contradict each other.

## Open Questions

- Which resignations are real losses? Use the eval at the end of the game: a resignation in a lost
  position is a loss, one in an even position is an abandoned game.
- Is there enough data per bot, or only per rating band? 23 players carry the top band.
- Are the labels and the player ratings on the same scale (chess.com or lichess, blitz or rapid)?
- Does time control matter? Bots do not get stronger with more time the way people do.
- Relabel the bots, or only correct the rating used by the leaderboard rule? Label promotion is
  all-or-nothing per style column in `scripts/gen_persona_calibration.py`.

## Related

- SEED-261204-eji (Sparring, D8), SEED-133 (closed), SEED-114 (stronger bots above 1900).
