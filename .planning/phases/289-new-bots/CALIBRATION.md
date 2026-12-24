# Calibration log, Phase 289

All runs use Maia on the GPU (`scripts/lib/maia_gpu_server.py`); the game ledgers do not record that.

Ratings are on Maia's internal scale; label = rating + 225, rounded to 50.

## ~800 row: Maia 700, temperature 1.5, styles on

132 games against each of today's bottom row (Ziggy, Miko, Pip, Sheldon at their known ratings), 528 per bot, from the
harness openings without books, adjudicated like the games that rated the opponents (`scripts/persona-match.mjs`).

| Bot | Rating | ± | Label |
|---|---|---|---|
| attacker-600 | 574 | 19 | ~800 |
| trickster-600 | 521 | 21 | ~750 |
| grinder-600 | 518 | 22 | ~750 |
| wall-600 | 550 | 20 | ~750 |

Played out to mate instead of adjudicated, the scores are the same within a percentage point or two, with more draws. The row
does not clearly miss 800, so the temperature stays at 1.5.

The same matches with the app's opening books, 132 games per pair: attacker 582 ± 19, trickster 529 ± 21, grinder 541 ± 21, wall 573 ± 19, so
4 to 23 points higher and within the noise. The labels use the games without books, like those of the 24 old bots.

The row's mean is 766 (range asked for: 750 to 850).

## ~1800 row: light search, engine Elo 1500, styles on

48 games against each of the two pinned Maia anchors on either side of the expected strength (`scripts/calibration-harness.mjs`, seed 1),
96 per bot. "Below" and "above" are the bots of the same column in the rows next to it, on the label's scale.

| Bot | vs maia1500 | vs maia1900 | Rating | ± | On the label's scale | Below | Above | Label |
|---|---|---|---|---|---|---|---|---|
| attacker-1500 | 30.5 of 48 | 18 of 48 | 1567 | 36 | 1792 | 1602 | 2008 | ~1800 |
| trickster-1500 | 34 of 48 | 13.5 of 48 | 1559 | 36 | 1784 | 1538 | 2038 | ~1800 |
| grinder-1500 | 28 of 48 | 19.5 of 48 | 1559 | 36 | 1784 | 1684 | 1951 | ~1800 |
| wall-1500 | 32.5 of 48 | 20.5 of 48 | 1601 | 36 | 1826 | 1487 | 1921 | ~1850 |

The row's mean is 1797 (range asked for: 1750 to 1850). No setting was changed.

## ~2200 row: deep search, engine Elo 1900 (Trickster 2100), styles on

96 games per bot against maia2300, the strongest Maia anchor. The Attacker and the Wall also played 5 games each against maia1900, won them
all, and got no more of them because they say nothing.

| Bot | Engine Elo | vs maia2300 | Rating | ± | On the label's scale | Below | Above | Label |
|---|---|---|---|---|---|---|---|---|
| attacker-1700 | 1900 | 70 of 96 | 1883 | 40 | 2108 | 2008 | 2312 | ~2100 |
| trickster-1700 | 2100 | 67 of 96 | 1852 | 39 | 2077 | 2038 | 2468 | ~2100 |
| grinder-1700 | 1900 | 69 of 96 | 1870 | 39 | 2094 | 1951 | 2250 | ~2100 |
| wall-1700 | 1900 | 76.5 of 96 | 1946 | 44 | 2171 | 1921 | 2269 | ~2150 |

The row's mean is 2112 (range asked for: 2100 to 2300), a little below the middle between the measured means of the rows next to it (1980 and 2325).

**One setting was changed.** The Trickster first played at 1900 like the others: 64 of 96, 2052 on the label's scale. That is above the Trickster
of the row below (2038), but both would have been labelled ~2050, which the generator refuses. By D-5 the setting moved, not the
label: 2100, halfway to the top row's 2300, fixed before the games and measured with the same 96 openings and random numbers. The gain is
small (25 points) and the bot stands only 39 points above its neighbour, with an error of about 39 on it alone. The order of these two is
likely, not certain.

## The 24 old bots

Their rows in `persona-calibration-cells.tsv`, their fitted ratings and their lines in `personaCalibration.ts` are the same as before the
phase. In `persona-calibration.json` the field `approx_blitz_pooled` is gone, a leftover of the smoothing that D-12 removed.
