# Phase 275: canaries for values that contradict each other (SEED-261206-c9k)

Closed 2026-12-06. Built in two cuts on the same day; the second after the owner raised the
time budget of the canary section from about 10 s to 300 s.

## What shipped

SQL in `bin/health_canaries.sql`, constants in `bin/health_check.sh`, reading rules in
`bin/morning_health_check.prompt.md`, seeded-row tests. No app code, no migration.

| Canary | Check | Population | Verdict |
|---|---|---|---|
| k | the classifier's rule in SQL on the stored evals, against the `game_flaws` rows | day's engine and lichess-eval games; one in 500 of all analysed games | zero tolerance on the day; a share of games on the older sample |
| l | a mate tag against the mate score of the position its line starts from, and its depth | same | zero tolerance for engine games, info for lichess-eval games; a minimum share of tagged mate flaws |
| m | every stored eval of a lichess-eval game against the `[%eval]` comment of its move in the PGN | lichess-eval games of the day and of the sample | zero tolerance |
| a, e, i, j.1, j.3 for lichess-eval games | the position-row checks on games whose evals came from lichess | lichess-eval games of the day | a: 0.5%; e: 0.2% with a row floor; i: zero; j: the engine thresholds |
| n | results of an analysis (later stamps, accuracy, counts) on a game without evals; the full-eval stamp without the entry stamp; the time-control bucket against the duration rule; a lichess-eval stamp on another platform; a drawn checkmate | every game | zero tolerance; one line not judged (games waiting for another round) |
| o | a lichess import with an eval comment in the PGN and no `lichess_evals_at` | lichess imports of the day, guests included | zero tolerance |
| p | stamped games without a best-move row; best-move rows that cannot be | games stamped by the best-move pass in the day | shown, not judged |
| q | flaws at the first row of an endgame span against the two plies after it | day's engine games | shown, not judged |

Incidents 21, 19, 16 (first cut), 17, 11 and 6 (second cut) get a canary; incident 20's
endgame counterpart gets a line without a verdict. The daily slice of old games is the
first reader of games after their day.

## Acceptance criteria

| # | Criterion | Evidence | Status |
|---|---|---|---|
| 1 | The SQL rule and the classifier agree on every flaw | `test_sql_rule_agrees_with_the_classifier_on_random_evals`, `test_sql_rule_agrees_with_the_classifier_branch_by_branch`, `test_the_branch_list_covers_every_outcome` in `tests/test_health_canaries_consistency.py`; the reviewer ran the rule against the classifier on 59,559 eval pairs, no difference | pass |
| 2 | k reports each kind of disagreement on the right line | tests under "Canary k: what it reports" | pass |
| 3 | l reports a cut line, a neighbouring row, a missing or wrong-side mate, for every mate motif | tests under "Canary l" | pass |
| 4 | m is quiet for equal evals and reports each kind of difference; engine games are not read | tests under "Canary m" | pass |
| 5 | Populations: guests, attempt cap, the slice, counted once, share threshold and floor | tests under "Populations" | pass |
| 6 | Constants equal the Python ones, motif ids equal the detector's mate family | `test_classifier_constants_in_the_script_equal_the_python_ones`, `test_mate_motif_ids_in_the_sql_are_the_detectors_mate_family` | pass |
| 7 | The file passes the heredoc rules | `test_canary_file_is_safe_inside_the_health_check_heredoc`, `test_placeholders_and_constants_are_the_same_set`; the second reviewer ran the whole file through a real unquoted heredoc into a read-only psql on dev: all blocks printed, no ERROR | pass |
| 8 | Every mutation of the k/l/m SQL fails a test | `spike/mutate_canary_sql.py`: 100 run, 99 killed, 1 survivor that changes no output (the PGN carried for engine games too) | pass |
| 9 | Prod: the block runs fast enough and every new line is quiet | first cut: block 1.9 to 2.1 s at one in 3,000. The 10 s budget of this criterion was replaced by the owner's 300 s (D-10): at one in 500 the block takes 10.4 s, the section 17 s. All k, l, m lines ok, info or low n (run of 2026-12-06 below) | pass, budget changed |
| 10 | Unrepaired data is reported | the mate-tag rule by hand on the benchmark DB: 11 of 251 allowed tags in a 1-in-300 sample, all depth 11 on a 12-ply line (incident 21) | pass |
| 11 | The morning prompt explains k, l, m and the older lines | `bin/morning_health_check.prompt.md`, read by hand | pass |
| 12 | Owner leg: the first weeks of readings, threshold reset | UAT.md | open (after merge) |
| 13 | Lichess-eval position lines | tests under "Lichess-eval lines of the position-row block" in `tests/test_health_canaries_game_rows.py` (9 tests) | pass |
| 14 | n: seven cases, each on its line; games waiting with results are not judged | tests under "Canary n" (61 test cases with the parametrised ones) | pass |
| 15 | o: warns on an unstamped lichess import with PGN evals, reads nothing else | `test_a_lichess_import_with_pgn_evals_and_no_stamp_warns`, `test_canary_o_reads_lichess_imports_of_the_window_only`, `test_canaries_n_and_o_have_their_own_thresholds` | pass |
| 16 | p and q count what their labels say and print no verdict | tests under "Canary p" and "Canary q" | pass |
| 17 | Every mutation of the second cut's SQL fails a test | `spike/mutate_canary_sql_cut2.py`: 146 single changes, all killed by `tests/test_health_canaries_game_rows.py` alone (a full run of 144, then the 21 that touch the eval-share rule after the last change, two of them new) | pass |
| 18 | Prod: every new line quiet, section far below 300 s | `bin/health_check.sh` with the phase's canary file, 2026-12-06: section 17.3 s (k, l, m 10.4 s; n, o, p 1.6 s; q 0.5 s); n 0 on all seven lines (of 32,875 to 1,139,060), waiting line 0, o 0 of 76, p 92 of 2,294 and 0 of 13,959 (info), q 128, 162, 149 of 1,279 (info); lichess-eval a 0 of 4,229, e, j.1, j.3 low n (76 games). The only WARN lines of the run are two that predate the phase (e: 144 engine rows without an eval; f: 5 games with NULL counts) | pass |
| 19 | The morning prompt explains n, o, p, q, the lichess-eval lines and the 300 s budget | `bin/morning_health_check.prompt.md`, read by hand; the reviewer checked the names against the SQL | pass |

Tests: `tests/test_health_canaries.py`, `tests/test_health_canaries_consistency.py`,
`tests/test_health_canaries_game_rows.py`: 273 passed (85 of them in the new module).

## Independent review

Two fresh reviewers, each with named claims to attack (nine for the first cut, seven for
the second). Details in CONTEXT.md. The findings that changed the design:

- First cut: m mapped the n-th comment to row n - 1 and shifted on a PGN with a missing
  comment (rewritten to match move by move); l's rule does not hold for lichess-eval games
  (info there).
- Second cut: four of n's first eight lines fired on states the pipeline produces by design
  (a lichess import carries lichess's counts, a retried analysis and a resweep keep earlier
  results without the stamp). The three lines now ask for results on a game whose rows hold
  no evals, and one line was dropped.

The reworked n went back to the second reviewer. The three states now read on the line
that is not judged. One more case was found (a round that fails on more than half of the
plies) and the eval-share rule went from 50% to 25%, backed by a prod sample: of 6,556 games
without the stamp, one holds evals on 10% of its rows or more.

## Deviations from CONTEXT

- D-3 and the 10 s of AC-9 were replaced by D-10 (one in 500, 300 s budget) on the owner's
  word.
- n was planned with eight lines keyed on the full-eval stamp; it ships with seven judged
  lines, three of them keyed on evals (a game counts as analysed before from 25% of its
  rows), and one line that is not judged (review finding 1 of the second cut).
- q leaves out entries with fewer than two moves after them (review finding 6).

## What was learned

- A reading of zero on prod says little about a state that exists only while a queue is
  busy. All four false lines of n read 0 of 1.17 million at 04:00 with every lane empty.
  The reviewer found them by running the pipeline functions, not by reading data.
- "Not analysed" is not a column. A game without `full_evals_completed_at` can hold counts,
  blobs and Maia stamps for three legitimate reasons; the position rows are what says
  whether an analysis ever ran.
- A regular expression per move over a PGN costs 9 ms a game on prod; splitting the
  movetext at its blanks costs 0.8 ms.
- `greatest` and `least` skip NULL in Postgres, so a clamp silently turns a missing value
  into the clamp bound.
- The old-game sample is limited by the buffer cache (about 136 kB of pages a cold game
  against 2 GB of `shared_buffers`), not by time.
- A mutation list is only as good as the tests it runs against: mutants that swap one
  constant for another with the same value, or one stamp column for another when every
  seeded stamp is equal, survive until a test separates them.

## Findings handed to the owner

- June-2026 games whose flaw rows do not follow from their evals (4 of 2,013 sampled games
  on 2026-12-06, 0.20%): in DATA-GAPS "Known gaps without a repair", no numbered incident,
  cause not established.
- A mate tag booked for the side that is being mated in lichess-eval games (one dev case;
  22 of 2,906 lichess-eval mate tags fail the rule in 14 days on prod): a detector fix and a
  retag, item 10 in the seed.
- `resweep_holed_games` had no guest filter while the full-eval queue does not pick guests:
  a guest's re-armed game stayed without its stamp. Reproduced after the close with the
  real functions (resweep, then 300 tier-3 draws and all three claim scopes: never picked)
  and fixed the same day (`fix(eval): the daily resweep no longer re-arms a guest's game`,
  test `test_does_not_rearm_a_guests_game`). Prod held no such game.
- Canaries e and f read WARN on 2026-12-06 (144 rows without an eval, 5 games with NULL
  counts), unrelated to this phase.

## Deferred

- UAT.md: the threshold reset after a week of readings, thresholds for p and q, the floors
  of the lichess-eval lines.
- In the seed: a hole rate per worker, the checks as the exit gate of a repair script,
  benchmark on demand (Phase 272 D-03), a sampled API check for games never fetched (D-07),
  the mate-tag fix, the older sample for canary f once the June games are repaired.

## Going live

The morning check runs `bin/health_check.sh` from the main checkout on the owner's PC, so
the canaries are live as soon as that checkout holds this merge. No deploy is needed and no
line names a column prod does not have.
