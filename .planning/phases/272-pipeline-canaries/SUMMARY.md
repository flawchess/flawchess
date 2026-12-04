# Phase 272 summary: more data canaries for the import and analysis pipeline

Closed 2026-12-04. Decisions and criteria: `CONTEXT.md`. Measurements and design: `PLAN.md`.
Open leg: `UAT.md` (AC-12).

## What shipped

- **`bin/health_canaries.sql`** (new): the canary SQL of the daily health check, seven
  blocks of one `\echo` label and one `SELECT`. a, b and c of Phase 271 moved in
  byte-identical. New:
  - positions of the day's engine games: e (missing evals), three "impossible row" lines of
    i, j.1 (even/odd eval gap), j.3 (last eval against the result);
  - flaws of the day's engine and lichess-eval games: d (short lines, two strata), f (count
    columns), the flaw and game lines of i (stored lines, blobs, tags, tempo, Maia and
    material columns, accuracy, games waiting for a pass), j.2 (White/Black flaw share);
  - opening cache: g (disagreements) with the cache's own empty-value and short-line lines;
  - imports per platform: h, with phase and SAN as the import-written lines of i.
- **`bin/health_check.sh`**: the file is spliced into the existing read-only psql call;
  every `CANARY_*` constant is passed to the server by a loop; 35 new named constants, all
  marked provisional; `\timing on` prints each block's runtime; with
  `HEALTH_CHECK_SNAPSHOT` set the raw output is also appended to that file.
- **`bin/morning_health_check.sh`** sets that variable, so each morning's raw output is
  kept as `temp/health/<date>.snapshot.txt` next to the report.
- **`bin/morning_health_check.prompt.md`**: a reading rule per new WARN, a rule for a canary
  block that prints `ERROR`, and one for a section over its time budget.
- **`tests/test_health_canaries.py`**: 85 tests that run the file's own statements against
  the test database inside a READ ONLY sub-transaction, on a seeded healthy baseline that is
  then broken in one way per test.
- **`.claude/skills/close-phase/SKILL.md`**: the D-06 rule. **`CHANGELOG.md`**: an
  Operations bullet.

Output format of the new blocks: `games | check | n | of | value | verdict`, verdict one of
`ok`, `WARN`, `low n` (below its floor), `info` (never judged), `no games`. Canary h prints
one line per platform with `count/denominator` cells, `warn_on` and the verdict last.

## Acceptance criteria

| # | Status | Evidence |
|---|---|---|
| AC-1 | pass | `git diff main -- bin/health_check.sh`: the inline SQL is replaced by `cat bin/health_canaries.sql` inside the one `PGOPTIONS="-c default_transaction_read_only=on" psql` call. Three full runs of `bin/health_check.sh` against prod on 2026-12-04, each `exit 0` and `(ssh exit 0)`; the last one is appendix B. |
| AC-2 | pass | `main`'s script and the worktree's run back to back on prod: a `3214 \| 155 \| 168141 \| 0.09 \| ok`, b `1 \| 46470 \| WARN`, c `2662 \| 384 \| 462 \| 436 \| ok` from both; `diff` of the three blocks is empty (appendix A). The SQL text of the three blocks is byte-identical to `main` (66 lines, `diff` empty; confirmed by both reviewers). |
| AC-3 | pass | `test_short_line_on_an_ordinary_row_warns`, `test_short_line_from_a_mate_in_one_position_does_not_warn`, `test_short_line_from_a_longer_mate_is_not_excused`, `test_the_mate_check_of_a_missed_line_reads_the_row_before_it`, `test_the_last_three_rows_start_at_ply_count_minus_two`, `test_short_line_on_the_last_rows_warns_on_its_own_line` |
| AC-4 | pass | `test_missing_eval_on_a_mid_game_row_warns[4]` and `[8]`, `test_missing_eval_on_the_final_position_does_not_warn` |
| AC-5 | pass | `test_count_column_that_differs_from_the_flaw_rows_warns`, `test_flaw_counted_for_the_wrong_colour_warns`, `test_null_count_column_on_a_game_with_moves_warns`; the game without moves in `test_healthy_baseline_reads_ok_and_the_benign_cases_flag_nothing` |
| AC-6 | pass | `test_cache_row_with_a_disagreement_warns`, `test_cache_row_confirmed_in_the_window_is_read_even_if_written_long_ago`. Prod: 27,701 rows touched, 65 with a disagreement (0.23%), 1 with two (appendix B). |
| AC-7 | pass | `test_game_with_moves_and_no_positions_warns`, `test_platform_below_its_floor_prints_numbers_without_a_verdict`, `test_structural_import_defect_warns_below_the_floor`, `test_each_import_field_warns_on_its_own` (8 fields). Prod: one line each for chess.com (5,614 games), lichess (87) and flawchess (39, `low n`). |
| AC-8 | pass | `test_a_column_that_goes_empty_warns_on_its_line_and_no_other`, 24 parametrized columns, each asserting the set of WARN lines equals that one line; `test_fill_rates_are_read_only_where_the_pass_is_done` |
| AC-9 | pass | `test_evals_shifted_by_one_row_flip_the_even_odd_check`, `test_sign_flipped_evals_flip_the_even_odd_check_and_the_result_checks`, `test_flaws_of_one_colour_only_warn_on_the_flaw_share` (both colours), `test_result_that_contradicts_the_last_eval_warns_in_resignations`, `test_missing_mate_score_before_a_checkmate_warns` |
| AC-10 | pass | Appendix B: every new line reads `ok`, `info` or `low n`. `low n`: the lichess-eval population (6 games that day) and the flawchess platform (39 imports, floor 50). The benign cases are in that day's data and flag nothing: 1,129 final-position evals missing (`info`), 20 games without moves (`info`), 377 flaws in games without both ratings (`info`), and the final-position rows that hold a line and no best move (267 on the day, PLAN section 1) leave "flaws without a stored line" at 1 and 0 of 23,310. Canary b reads WARN, as it did before this phase: see "Seen on the way". |
| AC-11 | pass, with a note | `\timing` per block, three prod runs (ms): a 580 / 657 / 2455, b 698 / 695 / 3505, c 506 / 567 / 528, positions 572 / 612 / 654, flaws 714 / 695 / 688, cache 855 / 289 / 749, imports 1120 / 597 / 1190. Totals 5.0 s, 4.1 s and 9.8 s. The third run came after 1.5 h without queries: the cold read of the 2.7 GB `games` heap falls on a and b (6.5 s for the three old canaries, 2.3 s when warm). The four new blocks take 3.1 to 3.3 s in every run. |
| AC-12 | open | `UAT.md`: reset from two weeks of `temp/health/<date>.snapshot.txt`, due about 2026-12-18. |
| AC-13 | pass | `git diff main -- bin/morning_health_check.prompt.md`: rules for d, e, f, g, h, i, j.1/j.3, j.2, for `ERROR` in a block and for the time budget. |
| AC-14 | pass | `git diff main -- .claude/skills/close-phase/SKILL.md`: the "Data canary" paragraph under step 5. |
| AC-15 | pass | Two independent reviews, section "Review" below: every finding fixed or recorded. |
| AC-16 | pass | `CHANGELOG.md`, `## [Unreleased]`, "Operations: the daily health check now reads the games imported and analysed in the last 24 hours ...". |

Test runs: `tests/test_health_canaries.py` 85 passed (serial).

Pre-merge gate on the branch rebased onto `main` (f8348a5ea), 2026-12-04: `ruff format` (631
files unchanged), `ruff check`, `ty check app/ tests/ scripts/`, `ty check analysis/`,
`check_function_size.py` (1,745 functions, no breach), `pytest -n auto -x` 7,297 passed and
8 skipped, frontend lint, build, 7,266 tests in 401 files, knip: all green. The backend
suite was started from the main checkout (a worktree has no DB config), where the relative
`--ignore` paths of `addopts` do not match the worktree, so `tests/scripts/benchmarks` and
`tests/scripts/tagger` had to be ignored by absolute path. Before that was noticed, two of
the benchmark diff tests ran and failed on row counts of the live benchmark DB (1,538,582
against 1,538,581), on `main` as well: the Phase 252 re-walk is writing to that DB.

**Proof that the tests bite.** Single-point mutations of the SQL (a carve-out removed, a
row off by one, a parity swapped, a condition dropped, a bound removed, a floor and a
threshold swapped) were applied one at a time with a throwaway script. In the final run
all 36 make a behavioural test fail. Before the review the suite let 9 such mutations
through: one found by my own first run of 22, eight found by the second reviewer. Tests
were added until none survived.

## Deviations from CONTEXT, with the reason

1. **D-10, lichess-eval games are read over 24 h, not 7 days.** The 7-day read took 15.9 s
   on a cold cache (3.8 s warm). Its premise was one day's reading: over the last week
   lichess-eval volume was 1 to 1,839 games a day. `CANARY_LICHESS_WINDOW_HOURS` is its own
   constant.
2. **Canary e is not in canary a's statement.** a, b and c stay byte-identical (D-12,
   claim 4, and the Phase 271 threshold reset still to come). e shares a scan with j.1, j.3.
3. **Canary d's carve-outs are narrower than in CONTEXT.** Only mate-in-1 positions are
   excused (830 of 830 such lines are short; a line there cannot be longer), not every mate
   line. Lines on the game's last three rows are not excluded but judged apart with a wider
   threshold (3%; reading 0.56%), after the review showed that such a line can be longer.
4. **Canary d counts flaw lines (two per flaw), as canary b does,** read through the flaws
   with index lookups: 70 of 43,274 (0.16%) against the seed's 56 of 37,987 distinct rows.
5. **Canary h includes guest games** (2,494 of the day's 5,614 chess.com imports) and
   judges its structural checks below the games floor: one game without positions is a
   defect at any volume. AC-7's "below its floor prints numbers without a verdict" holds
   for the five field shares.
6. **Lines beyond CONTEXT's list**: an eval on the final-position row, a row with both cp
   and mate, position rows in a game without a ply count, missing accuracy or ACPL, the
   cache's own empty values and short lines, clock gaps, and games waiting for a pass.
7. **D-05 "no stored history": the morning run now keeps its raw output** in
   `temp/health/` (gitignored). Without it the readings AC-12 resets the thresholds from
   would exist nowhere: the report keeps only findings. No verdict reads the file.
8. **The constants did not move.** They stay at the top of `bin/health_check.sh`, so Phase
   271's reset of a, b and c (not done yet, due about 2026-12-10) edits the lines it expects.

## Review (AC-15)

`/code-review` (medium) and a fresh reviewer briefed with the four named claims.

| Claim | Verdict of the second reviewer | After the fixes |
|---|---|---|
| 1. Nothing can write; the psql call stays read-only | holds (all blocks run under real psql with the setting; the splice was emulated and is byte-identical to the test loader's substitution) | unchanged |
| 2. No exclusion hides its defect | did not hold: a pass that stops stamping emptied its own denominators (`low n`), and the last-three-rows carve-out excused lines that can be longer | both fixed: two judged "games still waiting" lines; the last rows are a judged stratum |
| 3. Empty window or zero denominator is quiet | holds, one exception: j.1 printed a share and `ok` when one colour had no cp eval | fixed: a value that cannot be computed although its floor is met is a WARN |
| 4. a, b, c unchanged | holds | unchanged |

Findings and what happened to them:

| Finding | Outcome |
|---|---|
| A canary block that errors prints no rows and exits 0; nothing read that as a finding. The D-06 rule makes it likely (the file runs from local `main`, prod runs the release) | fixed: prompt rule for `ERROR:` and for a label without a header; the close-phase rule says the line goes live with the deploy |
| Lichess-eval games at the attempt cap were judged | fixed, `test_lichess_eval_game_at_the_attempt_cap_is_an_attempt_cap_game` |
| Canary h's `warn_on` came after the verdict, so a WARN line did not end in WARN | fixed, `test_import_line_that_warns_ends_in_the_verdict` |
| Canary h would warn on pasted games, on lichess games from before April 2017 (no clocks), on games without a time control (no bucket) | fixed: pasted games' shares never judged, clocks judged on games played in the last 365 days, bucket only with a time control; field threshold 1% to 5% (anonymous lichess opponents: 0.14% over 14 days on prod, 0.89% on dev). Three tests |
| A pass that stops running read `low n` | fixed, `test_a_pass_that_stops_running_warns_on_the_waiting_lines` |
| Last-three-rows carve-out | fixed (deviation 3) |
| Snapshot `tee` could lose the end of the output | fixed: the script runs itself through a pipe; snapshot and output compared with `cmp` on a prod run |
| Partial clock loss printed nowhere | fixed: `clock_gaps` in h |
| `pgn_has_moves` missed games that start after move 1 | fixed, `test_game_that_starts_after_move_one_counts_as_having_moves` |
| j.1 misleading `ok` | fixed, `test_gap_that_cannot_be_computed_warns` |
| e and f trust `ply_count` | fixed for e and j.3 with a line of its own (position rows of a game without a ply count); f recorded: a game that loses its ply count after import is booked under "games without moves" |
| Cache lines for a missing best move or line warned on a single row although the writer can insert a row without a line | fixed: floor 500 rows and 0.5% |
| Eight mutations survived the tests | fixed: eleven tests added, mutation run repeated |
| No automated test runs the assembled script through a shell | recorded. Checked by hand twice (my dev run of the generated remote script, the reviewer's emulation). Two static checks added: final newline, no quote in an echo label |
| Lichess-eval lines share thresholds they were never read against | recorded in `UAT.md` step 6 |
| A day with a fix holds two runs in one snapshot | recorded in `UAT.md` step 1 |
| Pre-existing: every window is the last 24 h, so games completed while the PC was off for longer are never read | recorded under "Deferred" |
| When the opening cache stops being written, its block reads `low n` | recorded under "Deferred" |

## What was learned

- The cost of a canary is the seq scan of `games` (2.7 GB heap, no index on
  `full_evals_completed_at` or `imported_at`): 0.5 to 0.9 s warm and parallel, 2.5 to 4 s
  on the first cold read. The work on the day's rows is 0.1 to 0.7 s. A `CASE` in the
  window predicate made the scan serial (2.2 s); two `OR`ed ranges keep it parallel.
- Week-old rows are cold: the same flaw statement over 7 days of lichess-eval games took
  15.9 s on first read.
- `SET TRANSACTION READ ONLY` inside a savepoint is undone when the savepoint is released,
  which makes "run read-only, then seed more" possible in one test transaction.
- An unquoted heredoc that carries SQL is a second language: a backtick in an SQL comment
  written during the review fixes would have run as a command on the server. The static
  test caught it before it left the worktree.
- The self-written test suite passed with 9 broken variants of the SQL that the review and a mutation run then found. A mutation run
  is cheap for SQL like this and should be part of writing a canary.
- `ck_game_flaws_material_pair`: `material_loss` and `material_missed` are NULL together.

## Seen on the way, not part of this phase

- Canary b reads WARN: 1 empty missed line without a node-0 pv among 46,620 flaw lines. The
  duplicate-analysis fix went out with release #540 during this session; the line leaves
  the window a day after its game was completed.
- 30 of 169,518 position rows break the documented invariant "phase = 2 if and only if
  `endgame_class` is set". Not looked into.
- 25 non-last rows hold a stored line and no best move (the seed read these as clean).
- 21 of 14,491 blunders have no material values although the line pass is stamped (0.14%).

## Deferred

- AC-12, the threshold reset (`UAT.md`).
- An index on `games.full_evals_completed_at` and `games.imported_at` would cut the canary
  section from 4 to 10 s to about 2 s. It needs a migration, which this phase excluded.
- Windows that follow the last successful run instead of a fixed 24 h, so a weekend with
  the PC off is not a blind spot.
- A line for "the opening cache was not written at all today".
- A test that runs the assembled remote script through a shell.
- From CONTEXT, unchanged: a nightly fresh-engine re-search, the benchmark DB, games the
  platform has and we never fetched, automatic baselines, "the stored line starts with the
  stored best move", guest games in the analysis canaries.

## Appendix A: a, b and c from `main`'s script (prod, 2026-12-04)

```
[canary a: non-last rows without a best move, engine games completed in 24 h]
kind | games | null_best_move | non_last_rows | pct | verdict
normal games | 3214 | 155 | 168141 | 0.09 | ok
[canary b: empty flaw lines whose node-0 row has no pv | all flaw lines]
kind | empty_without_pv | flaw_lines | verdict
normal games | 1 | 46470 | WARN
[canary c: games with a middlegame entry | flaw one ply before | at the entry | one ply after]
games | flaw_before | flaw_at | flaw_after | verdict
2662 | 384 | 462 | 436 | ok
(ssh exit 0)
```

The worktree's script printed the same three blocks a few seconds later, with a `Time:` line
after each (`diff` of the blocks without those lines: empty).

## Appendix B: the canary section of the final prod run (2026-12-04, cold cache)

```
[data canaries: bin/health_canaries.sql, the runtime of each block follows it]
[canary a: non-last rows without a best move, engine games completed in 24 h]
kind | games | null_best_move | non_last_rows | pct | verdict
normal games | 3220 | 155 | 168605 | 0.09 | ok
Time: 2454.655 ms (00:02.455)
[canary b: empty flaw lines whose node-0 row has no pv | all flaw lines]
kind | empty_without_pv | flaw_lines | verdict
normal games | 1 | 46620 | WARN
Time: 3505.395 ms (00:03.505)
[canary c: games with a middlegame entry | flaw one ply before | at the entry | one ply after]
games | flaw_before | flaw_at | flaw_after | verdict
2668 | 385 | 464 | 436 | ok
Time: 527.606 ms
[canaries e, i, j.1, j.3: position rows of engine games completed in 24 h]
games | check | n | of | value | verdict
engine | e rows before the final position without an eval | 0 | 165385 | 0.00 | ok
engine | e   not judged: final-position eval missing (legitimate after checkmate and some draws) | 1129 | 3220 | 35.06 | info
engine | i eval on the final-position row (evals one row too low) | 0 | 3220 | 0.00 | ok
engine | i rows with both a cp and a mate score | 0 | 171825 | 0.00 | ok
engine | i position rows of a game without a ply count | 0 | 171825 | 0.00 | ok
engine | j.1 not judged: mean eval after White's moves in cp (value), rows with a cp eval (n) | 76673 | 151429 | 7.88 | info
engine | j.1 not judged: mean eval after Black's moves in cp (value), rows with a cp eval (n) | 74756 | 151429 | 57.60 | info
engine | j.1 mean eval after Black's moves minus after White's, in cp (value) | 76673 | 151429 | 49.72 | ok
engine | j.3 resignations where the eval before the last move has the winner's sign | 1230 | 1336 | 92.07 | ok
engine | j.3 checkmates where the eval before the last move is a mate for the winner | 1102 | 1102 | 100.00 | ok
Time: 653.991 ms
[canaries d, f, i, j.2: flaws of engine games completed in 24 h and of lichess-eval games in 24 h]
games | check | n | of | value | verdict
engine | d short lines (<= 2 plies) among lines that can be longer | 70 | 43274 | 0.16 | ok
engine | d   not judged: short lines from a mate-in-1 position | 830 | 830 | 100.00 | info
engine | d short lines (<= 2 plies) on the last three rows of the game | 14 | 2515 | 0.56 | ok
engine | f games whose mistake or blunder counts differ from their flaw rows | 0 | 3220 | 0.00 | ok
engine | f games with moves whose count columns are NULL | 0 | 3220 | 0.00 | ok
engine | f   not judged: games without moves (count columns legitimately NULL) | 20 | 3240 | 0.62 | info
engine | i games with moves without accuracy or ACPL | 15 | 3220 | 0.47 | ok
engine | i flaws without a stored line at the flaw position | 1 | 23310 | 0.00 | ok
engine | i flaws without a stored line after the flawed move | 0 | 23310 | 0.00 | ok
engine | i games still waiting for a Maia or facepalm pass | 0 | 3240 | 0.00 | ok
engine | i games still waiting for their line blobs | 0 | 3240 | 0.00 | ok
engine | i missed-line blob NULL (blob pass done) | 0 | 23310 | 0.00 | ok
engine | i allowed-line blob NULL (blob pass done) | 0 | 23310 | 0.00 | ok
engine | i missed-line blob empty [] | 1 | 23310 | 0.00 | ok
engine | i allowed-line blob empty [] | 13 | 23310 | 0.06 | ok
engine | i walkable missed lines WITH a tactic tag | 1831 | 23309 | 7.86 | ok
engine | i walkable allowed lines WITH a tactic tag | 4687 | 23297 | 20.12 | ok
engine | i tempo NULL on a flaw whose move has a clock | 334 | 23073 | 1.45 | ok
engine | i   not judged: flaws in games without a rating on both sides (no Maia values due) | 377 | 23310 | 1.62 | info
engine | i maia_played_prob NULL (both sides rated, Maia pass done) | 0 | 22933 | 0.00 | ok
engine | i maia_reply_spread NULL on a blunder (both sides rated, spread pass done) | 0 | 14274 | 0.00 | ok
engine | i maia_best_prob or maia_pre_spread NULL on a blunder (both sides rated, pre pass done) | 0 | 14274 | 0.00 | ok
engine | i maia_best_reply_prob NULL on a blunder (both sides rated, reply pass done) | 0 | 14274 | 0.00 | ok
engine | i material_loss and material_missed NULL on a blunder (stored as a pair, line pass done) | 21 | 14491 | 0.14 | ok
engine | j.2 flaws by White among all flaws | 11528 | 23310 | 49.46 | ok
lichess-eval | d short lines (<= 2 plies) among lines that can be longer | 0 | 54 | 0.00 | low n
lichess-eval | d   not judged: short lines from a mate-in-1 position | 1 | 1 | 100.00 | info
lichess-eval | d short lines (<= 2 plies) on the last three rows of the game | 0 | 6 | 0.00 | low n
lichess-eval | f games whose mistake or blunder counts differ from their flaw rows | 0 | 6 | 0.00 | info
lichess-eval | f games with moves whose count columns are NULL | 0 | 6 | 0.00 | ok
lichess-eval | f   not judged: games without moves (count columns legitimately NULL) | 0 | 6 | 0.00 | info
lichess-eval | i games with moves without accuracy or ACPL | 0 | 6 | 0.00 | low n
lichess-eval | i flaws without a stored line at the flaw position | 0 | 31 | 0.00 | low n
lichess-eval | i flaws without a stored line after the flawed move | 1 | 31 | 3.23 | low n
lichess-eval | i games still waiting for a Maia or facepalm pass | 0 | 6 | 0.00 | low n
lichess-eval | i games still waiting for their line blobs | 0 | 6 | 0.00 | low n
lichess-eval | i missed-line blob NULL (blob pass done) | 0 | 31 | 0.00 | low n
lichess-eval | i allowed-line blob NULL (blob pass done) | 0 | 31 | 0.00 | low n
lichess-eval | i missed-line blob empty [] | 0 | 31 | 0.00 | low n
lichess-eval | i allowed-line blob empty [] | 1 | 31 | 3.23 | low n
lichess-eval | i walkable missed lines WITH a tactic tag | 0 | 31 | 0.00 | low n
lichess-eval | i walkable allowed lines WITH a tactic tag | 5 | 30 | 16.67 | low n
lichess-eval | i tempo NULL on a flaw whose move has a clock | 0 | 31 | 0.00 | low n
lichess-eval | i   not judged: flaws in games without a rating on both sides (no Maia values due) | 0 | 31 | 0.00 | info
lichess-eval | i maia_played_prob NULL (both sides rated, Maia pass done) | 0 | 31 | 0.00 | low n
lichess-eval | i maia_reply_spread NULL on a blunder (both sides rated, spread pass done) | 0 | 19 | 0.00 | low n
lichess-eval | i maia_best_prob or maia_pre_spread NULL on a blunder (both sides rated, pre pass done) | 0 | 19 | 0.00 | low n
lichess-eval | i maia_best_reply_prob NULL on a blunder (both sides rated, reply pass done) | 1 | 19 | 5.26 | low n
lichess-eval | i material_loss and material_missed NULL on a blunder (stored as a pair, line pass done) | 1 | 19 | 5.26 | low n
lichess-eval | j.2 flaws by White among all flaws | 14 | 31 | 45.16 | low n
Time: 688.071 ms
[canaries g, d, i: opening-cache rows written or confirmed in 24 h]
rows | check | n | of | value | verdict
opening cache | g   not judged: rows written in the window | 24072 | 27701 | 86.90 | info
opening cache | g   not judged: rows confirmed in the window | 3679 | 27701 | 13.28 | info
opening cache | g rows with a disagreement | 65 | 27701 | 0.23 | ok
opening cache | g rows with two or more disagreements | 1 | 27701 | 0.00 | ok
opening cache | i rows without an eval | 0 | 27701 | 0.00 | ok
opening cache | i rows without a best move | 0 | 27701 | 0.00 | ok
opening cache | i rows without a stored line | 0 | 27701 | 0.00 | ok
opening cache | d short lines (<= 2 plies) among lines that can be longer | 67 | 27549 | 0.24 | ok
opening cache | d   not judged: short lines from a mate-in-1 position | 152 | 152 | 100.00 | info
Time: 749.139 ms
[canaries h, i: games imported in 24 h, per platform (count/denominator)]
platform | games | no_moves | positions | ply_count | ply_gaps | phase | san | clocks | clock_gaps | tc_bucket | rating | eco | warn_on | verdict
chess.com | 5614 | 24 | 0/5590 | 0/5590 | 0/5590 | 0/304376 | 0/298786 | 0/2732 | 0/5590 | 0/5614 | 0/5614 | 0/5590 |  | ok
lichess | 87 | 0 | 0/87 | 0/87 | 0/87 | 0/4312 | 0/4225 | 0/58 | 0/58 | 0/62 | 0/42 | 0/87 |  | ok
flawchess | 39 | 0 | 0/39 | 0/39 | 0/39 | 0/2472 | 0/2433 | 0/39 | 0/39 | 0/39 | 0/0 | 0/39 |  | low n
Time: 1189.928 ms (00:01.190)
(ssh exit 0)
```
