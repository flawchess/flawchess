# Bot strength from games against humans, 2026-12-24

SEED-261224-b7s, run for Phase 288 (Sparring, D8). Source: prod, read-only,
`scripts/sparring/bot_strength.py --db prod --exclude-user 28`. 1,330 persona games of 20 plies or more by 103 players
with an imported rating, the owner left out.

## Answer

**The bots play stronger than their labels at every level, and the gap grows with the label.** The labels were changed
the same day, see "New labels" at the end. The table and the text up to there are about the old ones.

| Label | Games | Players | Average player | Player score | Plays above its label | 90% interval |
|---|---|---|---|---|---|---|
| 750-850 | 291 | 58 | 1327 | 0.80 | +214 | +125 to +295 |
| 900-1050 | 433 | 38 | 1328 | 0.64 | +171 | +77 to +246 |
| 1100-1250 | 191 | 28 | 1454 | 0.51 | +208 | +110 to +339 |
| 1300-1450 | 186 | 30 | 1489 | 0.39 | +220 | +101 to +346 |
| 1500-1650 | 163 | 16 | 1791 | 0.23 | +464 | +343 to +585 |
| 1800 | 66 | 17 | 1694 | 0.00 | over +900 | no upper end |

Every player weighs the same within a band. The interval is a bootstrap over players. Resignations are
adjudicated by the eval (below).

## What the seed asked

- **Which resignations are real losses?** Nearly all: 320 of the 354 games the player resigned were lost (eval below
  about -3). The seed's reading that dropped every loss without checkmate explained the gap away by
  leaving out real losses. The three ways to count a resignation differ by at most 50 points.
- **Enough data per bot?** No, only per band. From 1500 up it is 16 and 17 players.
- **Same scale?** Player ratings are the stored anchors, converted to the lichess scale. The labels come
  from games against engines and were never tied to a human scale. That is the likeliest reason for the
  roughly constant 200 points below 1500.
- **Time control?** No clear effect: blitz and rapid agree within their intervals. Classical has three
  players at most.
- **Style?** Too few games to separate them. The walls are closest to their label (+266 at 1550, the others +425
  to +528 in that band).

## Caveats

- The low bands lean on the Elo formula at rating differences of 300 to 500, where it is least reliable. With
  differences of up to 400 only, the lowest band is on its label (+32, -118 to +147); the bands above it move
  by at most 75 points.
- People may play bots less carefully than rated games. That would show as a constant shift, not as one that
  grows with the label.
- The 1800 bots lost no game here, so the data only give a floor.

## Used for Sparring's boards (D8), until the new labels

A game counts when the bot's rating is at most 200 below the player's. The rating used there is the label plus a
correction at the low end of the intervals (`BOARD_BOT_RATING_CORRECTION` in `app/services/sparring_rules.py`):

| Label | Correction | Counts for players up to |
|---|---|---|
| below 875 | 0 | label + 200 |
| 875 to 1474 | +100 | label + 300 |
| 1475 to 1699 | +300 | label + 500 |
| 1700 and up | +500 | label + 700 |

Without it no bot would count for a player above 2000 (the highest label is 1800); about 15 of the
185 players with a rating who use Train or the bots are there.

## Recommendation

1. **Relabel, in two parts.** Add 200 to every label below 1500, which puts them on the players' scale. Above
   that, refit: 1500 to 1650 plays like 1950 to 2100, and 1800 above 2300.
2. **Not from these games alone for the top.** 17 players and no win say "much stronger", not how much. A few dozen games
   by players above 2000 against the 1500 to 1800 bots would settle it, and Sparring will bring some.
3. **Consider weaker settings for the top bots instead of higher labels.** Players around 1700 to 1900 have no
   bot at their level today: between the 1450 bots (about 1670) and the 1500 ones (about 1950) is a jump.
4. Label promotion is all or nothing per style column (`scripts/gen_persona_calibration.py`), so a relabel is a
   change of its own. When it ships, set the correction to zero in the same commit.

## New labels (same day)

**One shift explains all rows but the top one.** The gap grew with the label because of how the labels were made, not
because of the bots: `calibration_persona_fit.py` took 145 to 210 points off the bots that search, and everything was
capped at 1800. Against the plain engine rating (`rating_vs_maia`) the bots are above by the same amount:

| Bots | Games | Players | Above the engine rating | 90% interval |
|---|---|---|---|---|
| Rows 1 to 4 (no search) | 1,101 | 87 | +227 | +162 to +288 |
| Row 5, light search | 70 | 13 | +236 | +115 to +376 |
| Row 5, deep search | 93 | 9 | +348 | +251 to +534 |
| **Rows 1 to 5** | **1,264** | **93** | **+227** | **+179 to +280** |
| Row 6 | 66 | 17 | +840 | no upper end |

So a label is the engine rating plus 225 (`HUMAN_GAMES_SHIFT`), rounded to 50. For the top row the shift does not hold:
the players made 1.1 points in 66 games, where +227 (about 2370) would have given them 5, 2450 almost 4 and 2550 about 2.
Its label is a lower limit, "2400+".

| Row | Old labels | New labels | Player score | Expected by the old labels | By the new ones |
|---|---|---|---|---|---|
| 1 | 750-900 | 1000-1100 | 0.78 | 0.91 | 0.76 |
| 2 | 1000-1050 | 1200-1250 | 0.57 | 0.79 | 0.57 |
| 3 | 1150-1300 | 1350-1500 | 0.51 | 0.68 | 0.50 |
| 4 | 1250-1450 | 1500-1700 | 0.34 | 0.65 | 0.41 |
| 5 | 1500-1650 | 1900-2050 | 0.19 | 0.71 | 0.29 |
| 6 | 1800 | 2400+ | 0.00 | 0.45 | 0.04 |

(Scores as stored, computed in SQL independently of the script.) Rows 4 and 5 may still be 50 to 100 points too low. The
differences between the four bots of a row come from the engine games alone.

**A possible bias, checked:** chess.com games played below 500 have no counterpart on the Lichess scale, so the ratings of
players who were ever below 500 rest on their better games. That is about half of the players here. The other
half alone gives the same picture: over rows 1 to 5 they score about 2 points in 100 less than the new labels expect.

**Blitz or rapid?** Neither: a label is a Lichess rating in the time control being played. The games were fitted with each player's
rating in the time control of the game. By time control, rows 1 to 5, new labels, players with a rating in that time control:

| Games | Player rating used | Games | Players | Player score | Expected by the label | Bots against their label | 90% interval |
|---|---|---|---|---|---|---|---|
| Blitz | blitz | 371 | 26 | 0.54 | 0.54 | +10 | -90 to +121 |
| Rapid | rapid | 698 | 66 | 0.62 | 0.65 | +26 | -34 to +91 |
| Rapid | rapid, converted to blitz | 698 | 66 | 0.62 | 0.46 | -154 | -213 to -88 |

By the ChessGoals tables a Lichess rapid rating is about 200 points above the same player's blitz rating at 1400 to 1800. So in a rapid game the label
belongs next to the rapid rating; next to a blitz equivalent the bots would look 150 points stronger than they are.

**Sparring:** the correction above is gone. A game counts when the bot's label is at most 200 below the player's rating.

**Refit:** `uv run python -m scripts.sparring.bot_strength --db prod --exclude-user 28`, section "Shift on the engine
rating". The script takes the bots' ratings from the calibration file, not from the games, which keep the label
they were played under. Worth doing when row 5 or 6 has some dozens of games by players above 1900.
