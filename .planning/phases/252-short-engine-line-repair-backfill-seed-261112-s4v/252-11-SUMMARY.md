---
phase: 252-short-engine-line-repair-backfill-seed-261112-s4v
plan: 11
status: done (2026-12-27)
---

# 252-11 Summary: flaw-zone refresh after the bullet tranche, on the right games

Closes the "Flaw-zone refresh" item deferred at the phase close. No PLAN file: owner request of 2026-12-27.

## What was found

§5 measured the flaw bands on every game stamped `evals_completed_at`. That stamp also covers games where only the
entry positions were evaluated. They have no `game_flaws` rows by construction (100% of a 2% sample, against 6 to 7.5
flaws per fully analysed game), so each entered as a zero gap: 53% of 1.39M games. (The new gate drops 58%: another 5%
have lichess evals but no full pass of ours. The app does not count those either, and with them the bands differ by at
most 0.08.) Per-user means shrank, bullet most,
and the served bands were too narrow. The "every bullet band would widen" of the deferred item was this dilution going
away while the tranche filled. Phase 114 introduced the gate, Phase 239 replaced it, and quick 261014-rux brought it
back on 2026-10-14. The lane basis (tactics, Phase 239) and
the facepalm bands (prod) always required `full_evals_completed_at`.

## Owner decision (2026-12-27)

Fix the gate and refit the flaw bands of all four time controls instead of refreshing them on the old basis. Rule B
(each TC its own band) stays.

## What changed

- `scripts/benchmarks/chapter5.py`: whole-cohort gate is `full_evals_completed_at`, the app's own comparison gate.
- `flaw_delta_zones.py`: 12 flaw metrics and 8 tempo x phase cells refit, generated from the run
  (`temp/bullet-flaw-zones/apply_refit.py`, checked with `derive_bands.py --check`). low_clock x middlegame gets a band.
- Test pins, §5 diff gate, report §5 (`benchmarks-2026-12-10.md` is the archived predecessor), skill reference.
- Tactic bands are untouched.

## Evidence

- **Bullet tranche**: 71 of its games are unfinished at the final run and will stay out: 64 have no positions, 6 were
  never fully analysed (no progress for an hour), 1 only lacks its engine lines and is counted.
- **Final run** `2026-12-27T15:09Z`: 565,742 whole-cohort games (4,665 user-cells), lane 138,104. Against a rehearsal
  four hours earlier only bullet moved, each half-width by at most 0.01.
- **Registry matches the run**: `derive_bands.py final/chapter5.json --check` OK, and `build_report.py` asserts the same.
- **Diff gate on the live benchmark DB**: `tests/scripts/benchmarks/test_chapter5_diff.py`, 6 passed.
- **Regression test**: with the old gate put back, `test_entry_only_games_never_enter_a_basis[whole_cohort]` and
  `test_base_cte_is_every_fully_analysed_game_of_a_selected_user` fail; with the fix all pass.
- **In the running app** (dev, own backend and Vite, one account with all four time controls): the API serves the new
  bands, Library Stats draws them at 1280 and 375 px, no page errors. Seen with the rehearsal bands.
- **Independent review** (fresh context): no blocker; recomputed all served bands, pins and diff-gate values. Its text
  findings are fixed. It raised the question decided below.
- **Pre-merge gate** 2026-12-27: passed, 8658 backend and 7982 frontend tests, no files modified.

## Second owner decision (2026-12-27)

- **low_clock x middlegame keeps its range in all four time controls**, rapid and classical included. The cell passes the pooled viability floor (54% non-zero, floor
  50%), but per TC only 41% (rapid) and 28% (classical) of the user-cells have such a flaw, against 74% (bullet) and
  65% (blitz). The ±0.03 and ±0.02 bands there rest on thin data. Kept as the rule says.

## What was learned

- `evals_completed_at` means "entry positions done". Anything that counts flaws must gate on
  `full_evals_completed_at`.
- A rule was partly built on the defect: "bullet narrowest, classical widest, 3x to 15x apart" (2026-10-14) is mostly
  gone. Real spread differences remain for low_clock (about 5x) and hasty (2.6x), 1.3x to 1.6x for the rest.
- The bands matter little for verdicts: a coloured verdict also needs the 99% CI to exclude 0, and that test does most
  of the filtering (12 dev accounts: 58 coloured gaps before, 55 after).

## Deferred

- Own tactic bands for blitz and bullet: both lane tranches are analysed, but all 98k blitz games and the about 43k
  bullet games analysed before the forward fix (2026-11-13) still carry short lines. Repair those, then add the
  tranches to `FULL_ANALYSIS_TRANCHES`. Captured in SEED-261227-t3b.
- Found after the merge, same seed: the lease-skip repair (DATA-GAPS #20) also skipped both tranches, so 74k blitz and
  51k bullet games lack flaws on game-phase entry moves. The refit ranges count them; expected effect a few percent.
