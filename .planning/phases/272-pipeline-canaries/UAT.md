# Phase 272: legs that stay open after the merge

## AC-12: reset the provisional thresholds. Done 2026-12-19

Reset from the 14 snapshots of 2026-12-05 to 2026-12-18; the observed range of each line is in
the constants block of `bin/health_check.sh`. What was decided:

- **Tighter** where the readings stayed far below the threshold: opening cache, accuracy, waiting
  passes, blobs, tempo, the resignation check, the older flaw sample, missing lichess evals. Two
  real defects had slipped past or only just hit the old values (DATA-GAPS #31 at 0.07% against
  0.2%, #32 at 1.1% against 1%).
- **Unchanged:** the zero-tolerance lines (both 2026-12-06 hits were real), the short lines, the
  White flaw share (its band fits the floor of 1,000 flaws), the Maia and material lines.
- **Lichess-eval window 24 h to 72 h** (step 5): the flaw lines were under the floor on 7 of 13
  days. A defect now keeps warning for three mornings after its fix.
- **Own tag minimums for lichess-eval games** (step 6): they run at 4.3 to 8.2% missed and 13.2 to
  19.2% allowed, engine games at 6.6 to 8.7% and 18.0 to 21.0%.
- **Floors** (step 3): no line swung more on its smaller judged days, so none was raised.
- **Runtime** (step 4): 49 s median, 98 s at most, against the 300 s budget.
- **Run against prod with the new values** (2026-12-19): no WARN, 65 s, 1,249 lichess-eval games in
  the 72 h window.

The instructions as they stood:

The thresholds and floors of canaries d to j are set from one reading (2026-12-04). After
about two weeks of daily health-check output:

1. Collect the daily values of every `[canaries ...]` line and the `Time:` lines from
   `temp/health/<date>.snapshot.txt` (the raw health-check output the morning check keeps
   since this phase; the report next to it holds only the findings). A day on which the
   morning check applied a fix holds two runs in one file, each starting with "## Check
   time": take the first.
2. For each constant in the Phase 272 block of `bin/health_check.sh`: set the threshold
   outside the observed range with a margin, tighter where the reading never moved (the
   zero-tolerance lines stay at 0 if they stayed at 0).
3. Check the floors against the quiet days: a line that was judged on fewer rows than made
   its share stable gets a higher floor.
4. Look at the `Time:` lines of the heaviest day. If the section went over about 10 s,
   sample the games or drop the slowest block's least useful lines (D-13).
5. Decide whether `CANARY_LICHESS_WINDOW_HOURS` stays at 24: most days the lichess-eval lines
   read `low n`.
6. Look at the lichess-eval lines on the days they were judged. They share the engine
   thresholds without ever having been read against them; on the dev DB the tag share of
   walkable missed lines was 1.5% for lichess-eval games against the 3% minimum (old data,
   small sample). Give them their own constants if they differ.
7. Remove the "PROVISIONAL" sentence from the constants block and commit the reset.

The same sitting can take Phase 271's week-later reading of a, b and c (its AC-9, due about
2026-12-10) if that has not happened yet: the three constants are in the block above.

## Not a leg of this phase, seen on 2026-12-04

- Canary b reads WARN (1 empty line without a node-0 pv among 46,470). The duplicate-analysis
  fix is on `main` and not deployed; the line leaves the window a day after the deploy.
