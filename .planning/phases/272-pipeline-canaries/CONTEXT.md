# Phase 272: More data canaries for the import and analysis pipeline (SEED-261204-w3p)

Promoted 2026-12-04 from `.planning/seeds/closed/SEED-261204-w3p-more-pipeline-canaries.md`. The seed holds the
evidence, the prod readings of 2026-12-04 and the alternatives set aside; this file holds what is locked for
the build. A "canary" is a read-only SQL check in the daily health check that prints a count, its denominator
and `ok` or `WARN`.

## Goal

The daily health check notices, within a day, when newly imported or newly analysed games are missing data or
hold data that contradicts itself: the known defect classes (short lines, missing evals, count mismatches,
opening-cache disagreement, import fields going empty) and, through mechanical checks that do not depend on
who played, classes nobody has predicted. It does so without an engine, without writing to the database and
within a few seconds on prod.

## Locked decisions

Owner, 2026-12-04:

- **D-01 The scope includes checks aimed at the next unknown defect class**, on the condition that they do not
  load the server.
- **D-02 No Stockfish and no Maia run for a canary.** SQL only.
- **D-03 The benchmark DB is out of scope.** Prod only.
- **D-04 Mechanical checks, no day-over-day chess statistics.** Fill rates, mirror quantities inside the same
  games, and consistency between stored values. Reason: 7 to 21 users contribute analysed games per day, so
  daily chess rates swing by a factor of two (blunders per 100 plies 4.61 to 10.27 over 35 days) while the lease
  skip moved flaws per game by roughly 1 to 2%.
- **D-05 Fixed thresholds as named constants, set from about two weeks of readings.** Every line prints its
  value and its denominator daily. No stored history, no automatic baseline. Reason: the health check stays
  stateless and read-only.
- **D-06 A process rule: a phase that adds a pipeline-written column or table adds its canary line**, with the
  expected fill rate stated. One line in the close-phase checklist. Reason: a column broken from birth has no
  healthy baseline; the short lines were short from the first day, so there was never a step to detect.
- **D-07 Import checks are field completeness per platform, with a minimum-games floor.** Finding games the
  platform has and we never fetched needs API calls and stays out.
- **D-08 Opening cache: the cache's own `disagreements` and `confirmed` columns on rows written or confirmed in
  the last 24 hours.** The comparison against lichess medians (`/db-report` Check C) stays on demand.

Defaults from the seed session (the owner accepted the list as a whole; each can be overridden):

- **D-09 WARN only, never FAIL.** Each line prints its count and its denominator, so a quiet day reads as
  quiet. Attempt-cap games are counted on their own line and never warn (as Phase 271 D-18).
- **D-10 Population as today:** engine games completed in the last 24 hours, guests excluded. Lichess-eval
  games (about 6 a day on prod) are read over 7 days. Any share whose denominator is below its floor prints
  the numbers without a verdict.
- **D-11 Windows key on `full_evals_completed_at` and `imported_at`, never on `blobs_completed_at`.** A probe on
  the blob stamp ran over two minutes on 2026-12-04.
- **D-12 The canary SQL moves out of `bin/health_check.sh` into a file of its own**, run by the same read-only
  psql call. Canaries a, b and c of Phase 271 move with it unchanged.
- **D-13 Budget:** the whole canary section stays under about 10 seconds on prod (the three existing ones take
  2.3 s). Each query's prod runtime is recorded once; a query that does not fit is sampled or dropped.
- **D-14 The morning prompt gets one reading rule per new WARN:** what it means and what to query next.

## The canaries

Existing, unchanged: **a** (non-last rows without a best move), **b** (empty flaw lines whose node-0 row has no
pv), **c** (flaw rate at the middlegame entry against the plies before and after).

New, regression guards:

- **d Short lines.** Share of stored lines with 2 plies or fewer among lines that can be longer. Excluded: mate
  lines (row k-1 holds `eval_mate`, as in SEED-261112-s4v) and rows at the game end. Reading 2026-12-04: 56 of
  37,987 (0.15%).
- **e Missing eval on a searchable row.** Rows before `ply_count - 1` with neither `eval_cp` nor `eval_mate`,
  read in canary a's scan. Reading: 0. The final-position eval (row `ply_count - 1`) is legitimately NULL after
  checkmate and in some drawn end positions.
- **f Count columns against flaw rows.** Games whose mistake or blunder counts on `games` differ from their
  `game_flaws` rows, and games with moves whose count columns are NULL. Reading: 0 of 3,205. Games without
  moves (`ply_count` NULL, 20 that day) are excluded.
- **g Opening cache.** Rows written or confirmed in the window, by `disagreements` and `confirmed`.
- **h Import field completeness per platform**, over games imported in the window: no `game_positions` rows
  although the PGN has moves, `ply_count` unequal to the last ply, gaps in the ply sequence, no clocks, NULL
  time-control bucket, NULL rating, NULL ECO. Reading: all 0 for chess.com (5,585 games) apart from 24 games
  without moves; lichess 29 of 85 without clocks and 26 of 85 without a rating (see "To settle").

New, for classes nobody predicted:

- **i Fill-rate profile.** One block that prints, per pipeline-written column, the share of empty values on the
  window's rows: `eval`, `best_move`, `pv` at flaw plies, both line blobs (NULL and `[]` separately), tactic
  tags given a walkable line, Maia columns given both ratings, `tempo`, `phase`, clocks.
- **j Mirror checks.**
  1. Mean `eval_cp` on even rows (after White's move) against odd rows (after Black's move). Reading: +7 and
     +57. The mover loses about 25cp per move; a shifted or sign-flipped eval swaps or flattens the gap.
  2. Flaws by White against flaws by Black. Reading: 49.4% and 50.6%.
  3. The eval on row `ply_count - 2` against the result: sign agreement in resignations (1,212 of 1,316, 92%)
     and the winner's sign on a mate eval in checkmates (1,090 of 1,090).

Known benign cases a canary must not flag (seed, "Readings that look like defects and are not"): a pv without
a best move on the final-position row when the last move was a flaw; NULL count columns on games without
moves; NULL Maia columns in games without a rating; a NULL eval on the final position.

## To settle in the plan (measurements, not decisions)

- Every threshold and floor. Provisional at merge, reset after about two weeks of readings (AC-12).
- The cost of canary g on `opening_position_eval` (4.9M rows, not measured).
- Whether the tag and blob fill rates of canary i fit the budget when read through the completion window, in
  canary b's form.
- Whether the lichess no-clock and no-rating shares are normal (correspondence, anonymous or AI opponents).
  Look at those games before setting the floor.
- How the checks share the day's games. `CREATE TEMP TABLE` is expected to be refused under
  `default_transaction_read_only=on` (to verify), so sharing means several checks in one statement.
- Whether the canary file can also be run by pytest against the test database. If it can, the seeded-row checks
  of AC-3 to AC-9 become tests; if psql-only syntax prevents it, they stay named manual checks on the dev DB.
- Sequencing with Phase 271: its week-later canary reading (AC-9, due about 2026-12-10) resets the thresholds
  of a, b and c in the same lines this phase moves. Do the move after that reset, or carry the reset over.

## Deferred

- A nightly fresh-engine re-search of a sample of games (Phase 271 D-19 as a recurring job). The only shape
  that catches evals that are plausibly but slightly wrong; set aside by D-02.
- The benchmark DB (D-03).
- Games the platform has and we never fetched (D-07).
- Stored canary history and automatic baselines (D-05).
- "The stored line starts with the stored best move": 1.2% differ on 2026-12-04, mostly at ply <= 20, probably
  the opening cache's best move next to the game's own line (not confirmed). Worth a look of its own before it
  can be a canary.
- Guest games.

## Named claims for the review

Ordinary phase, `/code-review`. A canary that is wrong is silent, so the reviewer also attacks these:

1. No statement in the canary file can write, and the psql call still runs with
   `default_transaction_read_only=on`.
2. No exclusion hides the defect its canary guards: the mate and game-end carve-outs of d, the no-moves
   carve-out of f, the rating condition on the Maia columns in i.
3. A window without games, or with a zero denominator, prints a quiet line: no error, no WARN.
4. Canaries a, b and c print the same numbers after the move as before it.

## Acceptance criteria

| # | Outcome | Evidence |
|---|---------|----------|
| AC-1 | The canary SQL is a file of its own; `bin/health_check.sh` runs it in the existing read-only psql call | diff; one full `bin/health_check.sh` run against prod with exit 0 |
| AC-2 | Canaries a, b and c print the same values from the new file as from the old inline SQL | both versions run back to back on prod, the three blocks compared in SUMMARY |
| AC-3 | Canary d prints short lines with its denominator; a seeded 1-ply line on a non-mate, non-final row turns it to WARN, a seeded 1-ply mate line does not | seeded-row check (test or dev DB, see "To settle") |
| AC-4 | Canary e: a seeded NULL eval on a mid-game row warns, a NULL eval on the final position does not | seeded-row check |
| AC-5 | Canary f: a seeded count mismatch warns, a seeded NULL count on a game with moves warns, a game without moves does not | seeded-row check |
| AC-6 | Canary g prints the day's new cache rows with their disagreement count; a seeded disagreeing row warns | seeded-row check; prod output in SUMMARY |
| AC-7 | Canary h prints one line per platform; a seeded game with moves in the PGN and no `game_positions` rows warns; a platform below its floor prints numbers without a verdict | seeded-row check; prod output in SUMMARY |
| AC-8 | Canary i prints one line per column with value and denominator; a seeded batch of empty values in one column turns that column's line to WARN and no other | seeded-row check |
| AC-9 | Canary j: seeded games with the evals shifted by one row flip the even/odd check to WARN; the flaw-share and result-agreement checks warn on seeded contradictions | seeded-row check |
| AC-10 | On prod every new line reads `ok` on the day of the merge, or its deviation is explained; the benign cases listed above are present that day and flag nothing | prod output in SUMMARY |
| AC-11 | Each query's prod runtime is recorded and the canary section totals under about 10 s | `\timing` or EXPLAIN ANALYZE numbers in SUMMARY |
| AC-12 | Two weeks after the merge the thresholds and floors are reset from the daily readings and the "provisional" note is removed | follow-up leg in `UAT.md`, commit of the reset |
| AC-13 | `bin/morning_health_check.prompt.md` has a reading rule for each new WARN | diff |
| AC-14 | The close-phase checklist carries the rule of D-06 | diff of `.claude/skills/close-phase/SKILL.md` |
| AC-15 | The review attacked the four named claims; every finding is fixed or recorded | review outcome in SUMMARY |
| AC-16 | `CHANGELOG.md` has an operations bullet | diff |

The health check runs from the owner's PC out of the local checkout, so the canaries are live once the phase
is merged to `main` there. No release and no deploy is needed.
