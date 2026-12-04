# Phase 272: legs that stay open after the merge

## AC-12: reset the provisional thresholds (due about 2026-12-18)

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
