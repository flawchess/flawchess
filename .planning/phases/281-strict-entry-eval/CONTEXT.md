# Phase 281: One stored eval convention (post-move everywhere), entry-eval readers on the entry position (SEED-261202-e4n)

Promoted 2026-12-09 after an explore discuss step with the owner. Worktree `../flawchess-281`, branch
`phase/281-strict-entry-eval`. Phase 273 (Threat Check) stays open on the main checkout; no file overlap
(checked 2026-12-09: none of this phase's files are among 273's 98 changed files). No Alembic migration planned;
the head on `main` is `f1a3c5e7b280`.

## Problem

See the seed (`.planning/seeds/closed/SEED-261202-e4n-strict-entry-eval-readers.md`, "Why This Matters" and "What Was
Established"). In short: `eval_cp`/`eval_mate` hold two conventions. Every writer stores the eval of position P on
row P-1 (post-move), except the import-time entry pass, which stores it on row P. The entry readers read row P,
so for about 97% of prod games they judge the user one move after the phase began; about 6% of endgame spans land
in the wrong conversion/parity/recovery bucket. The benchmark is about 64% entry-only, so prod user numbers are
compared against zones built mostly on the other convention.

## Facts the decisions rest on (2026-12-09)

- Row P describes position P (pre-push). Post-move: row P holds the eval of position P+1.
- Prod: 1,032,024 engine stamped, 117,639 lichess (all stamped), 36,087 unstamped (31,736 entry-only, 4,044 no
  eval, 211 half-finished full pass). Benchmark: 1,913,077 unstamped non-lichess (about 93% entry-only, 0.5% half
  finished), 129,070 lichess unstamped, 512,785 lichess stamped, 212,226 engine stamped.
- In stamped prod games no counted span or middlegame entry is at ply 0, and row P-1 is never NULL for a counted
  span (the 6-ply `ENDGAME_PLY_THRESHOLD` excludes single last-row spans). 1,581 prod games have `initial_fen`.
- The entry pass writes only `eval_cp`/`eval_mate` (no `best_move`, no `pv`), skips rows where lichess already
  populated an eval (testing row P), and classifies flaws from the rows it wrote (`eval_entry.py`).
- When the full pass reaches an entry-only game it rewrites every row post-move; since Phase 271 a row with an eval
  but no pv is a hole, so a depth-15 entry value on row P-1 is replaced by the full-pass eval of the same position.
- The "eval AFTER that move" docstring in `stats_repository.py` came from quick task 261115-ntq and described the
  data; the lag was never a decision.

## Decisions

Seed decisions D1 to D8 (owner, 2026-12-09) are carried as D-01 to D-08. D-09 onward are implementation
decisions (Claude, overridable).

- **D-01 Strict entry eval everywhere.** Endgame span entry, the LEAD next-span entry, the middlegame-entry pillar
  (`middlegame_entry_subquery` and `middlegame_entry_lateral`), `canonical_slice_sql`, the benchmark scripts.
- **D-02 One stored convention.** The eval of position P lives on row P-1 in every game. The entry pass (local
  drain and the remote `entry_submit_eval` endpoint) writes there; workers keep submitting by position ply and the
  server shifts, so no worker release. Readers read row Q-1 for position Q with no per-game branch. One small
  accessor (a Python helper and a SQL fragment) names the shift in one place.
- **D-03 Ply-0 entry** (custom start only): no entry eval is stored, the reader gets NULL. The entry pass must not
  re-lease such a game forever because its target can never be written.
- **D-04 Lichess rows the entry pass filled are cleared, not moved** (refined by D-16). Row P-1 already holds lichess's eval of
  position P; the entry value on row P is a duplicate and hides the missing eval of P+1 from the full pass. The move
  script sets row P to NULL. Measure the count first on a prod PGN sample; DATA-GAPS entry if non-zero.
- **D-05 Half-finished full-pass games** are cleared and re-queued, not shifted.
- **D-06 One release.** Writer, checks and readers switch together. An idempotent move script runs on prod right
  after the deploy and once more to catch rows the old code wrote during the deploy window. Minutes of NULL entry
  evals (parity) for about 3% of prod games in between are accepted. Benchmark and dev run the same script; on the
  benchmark lane the backend on :8001 runs the new code first (`bin/benchmark_db.sh start`), since the benchmark DB
  is not static.
- **D-07 Query cost.** Measure the endgame overview and middlegame-entry queries on the heaviest prod user before
  and after. Above +25%, use a LATERAL first-row lookup over the primary key (as `middlegame_entry_lateral` does).
- **D-08 Release and spot-check.** Not in the same release as Phase 252's flaw-zone refresh. CHANGELOG bullet names
  the shift. Owner spot-check before merge: before/after for sample users including user 28, and the zone diff.
- **D-09 Inventory first.** Start with a grep inventory of every reader, writer and presence check of entry evals
  (the LLM insights payload, time pressure at entry, canaries, scripts, tests) and list it in SUMMARY.md. The seed's
  list is a starting point.
- **D-10 The move script shifts per game in one statement** that reads old values, so adjacent entry rows (entries
  at ply 20 and 21) do not overwrite each other. It never overwrites a non-NULL row P-1 in an entry-only game
  (should not occur; count and report if it does). Dry-run mode prints the counts per case. Shardable by
  `md5(id) % n` for the benchmark (Windows box / Git Bash safe, cwd at the main checkout for credentials).
- **D-11 Canary.** A `bin/health_check.sh` line for the old convention coming back: unstamped non-lichess games
  whose middlegame-entry row P holds an eval while row P-1 is NULL. Target 0 after the prod move. Re-check canary
  (c) (flaw rate at the middlegame entry ply), which reads the same rows.
- **D-12 Ground-truth test.** Phase 271's ground-truth pipeline test (D-17, `tests/test_eval_pipeline_ground_truth.py`)
  keeps its expected convention in one helper; that helper changes with the writer, and the test gains the
  entry-pass-then-full-pass ordering: the full pass overwrites the entry value on row P-1 with its own eval of the
  same position, plus best move and pv.
- **D-13 Scripts and studies** that pair a FEN with a stored eval under the two-convention rule (memory: eval_cp has
  two ply conventions) are listed in the inventory. In scope only if they import the changed readers; otherwise a
  follow-up note in SUMMARY.md.

- **D-14 The move script serializes with the live full pass** (added 2026-12-09 after a check of this CONTEXT
  against the code). The entry-only games the script shifts are the full-pass queue itself, so workers submit some of
  them while it runs (prod and the benchmark lane). A game the full pass completes between the script's selection and
  its write would get row P's post-move eval copied onto row P-1 and row P set to NULL. Both full-pass write lanes go
  through `apply_full_eval`, which takes `pg_advisory_xact_lock(_game_write_lock_key(game_id))` first. The script
  takes the same lock per game, then re-reads the game's stamps and layout inside the lock and only then writes; a
  game that is no longer in the selected case is skipped and counted. Short transactions (small batches of games),
  so a submit waits milliseconds. This holds for all three cases (shift, D-04 clear, D-05 clear and re-queue). The
  script never touches row locks of a game without holding that game's advisory lock, so it cannot deadlock with a
  submit.
- **D-15 Old or new layout is decided per game, from the entry plies** (added 2026-12-09, same check). With E the
  game's entry plies (derived as `_collect_target_specs` does) and F its rows that hold an eval: a filled row in
  E but not in E-1 is evidence of the old layout, a filled row in E-1 but not in E of the new one. Old only: shift.
  New only: already moved, skip (this is what makes the second run change 0 rows). Neither or both (adjacent entries
  with a failed engine result, e.g. E = {20, 21} and only row 20 filled), or a filled row outside both sets: not
  decidable, so the game's evals are cleared and `evals_completed_at` is set back to NULL, and the entry pass redoes
  it under the new code (the entry claim goes by that stamp, not by row presence). Counted and reported as its own
  bucket in the dry run; expected near 0.

- **D-16 D-04 refined: per row, from the PGN** (2026-12-10, after the AC-11 count; owner: "you decide"). D-04's
  premise that the cleared row is later filled by the hole handling does not hold: in lichess-eval games the full
  pass writes only best moves, never evals, so a cleared row stays NULL like any lichess `%eval` gap. The AC-11
  sample also found 6 of 81 rows whose row P-1 is NULL too, so the value belongs there. Rule for a lichess-eval game,
  per entry ply P whose row P holds an eval while move P carries no `%eval` in the PGN: row P-1 filled, set row P
  to NULL (duplicate); row P-1 NULL, move the value to row P-1 and set row P to NULL. Rows whose move has a `%eval`
  are lichess's own and never touched. Flaws already classified from the wrong value are not reclassified here:
  the script writes the touched game ids to a file, and a scoped reclassify is a follow-up (Deferred). D-15 applies
  to non-lichess games only; for lichess games the PGN decides.

## Deferred

- Reclassifying flaws of the lichess games D-16 touches (about 950 on prod, about 360 where the row is not the
  last move). Needs a reclassify path for lichess games that reads stored evals; seed it at close.

- Depth difference between entry-only (depth 15) and full-pass (1M nodes) evals. No action.
- Rewriting studies and scripts that carry their own two-convention rule (D-13), unless they import the readers.
- Phase 252's flaw-zone refresh (separate release, D-08).

## Acceptance criteria

| # | Criterion | Evidence |
|---|---|---|
| AC-1 | Inventory of every reader, writer and presence check of entry evals, each marked changed or not affected with the reason | list in SUMMARY.md with the grep commands |
| AC-2 | One accessor (Python helper + SQL fragment) for "eval of position Q"; every reader in the inventory goes through it | unit test of the accessor; grep shows no reader reading the entry row's own eval |
| AC-3 | The entry pass, local and remote (`entry_submit_eval`), writes the eval of position P on row P-1 and leaves row P untouched | tests for both paths with a fake engine; fails with the fix reverted |
| AC-4 | The presence checks (`_collect_target_specs` incl. the lichess skip, entry claim and pending-pick SQL, import covered-game gate) look at row P-1: a game whose entry evals are on row P-1 is not re-leased; a lichess game with the eval of position P on row P-1 is skipped | tests; fail with the fix reverted |
| AC-5 | A ply-0 entry stores nothing, reads NULL, and does not keep the game in the entry lease | test with an `initial_fen` endgame-start game |
| AC-6 | Entry-pass flaw classification reads the new layout and gives the same flaws as before on fixture games (or each difference explained) | test |
| AC-7 | Endgame entry rows, the LEAD next-span entry, `canonical_slice_sql`, both middlegame-entry selections and the benchmark entry-eval scripts read position P's eval: a constructed game where positions P and P+1 fall in different buckets is filed by position P | tests; the subquery/LATERAL parity test still passes; fail with the fix reverted |
| AC-8 | Ground-truth pipeline test covers entry pass then full pass: every row holds the eval of the position after its move, and the full pass replaces the entry value with its own eval, best move and pv | the test, serial and `-n auto` |
| AC-9 | Move script: the three cases (shift entry-only, clear lichess entry-filled rows, clear and re-queue half-finished), adjacent entries, ply 0; a second run changes 0 rows. A game the full pass completes after the script selected it is left untouched (D-14). The undecidable layout (D-15) is cleared and put back into the entry lease | tests on fixtures, including one that stamps the game between selection and write and one for E = {20, 21} with only row 20 filled; dry-run and real-run output on dev with the count per bucket |
| AC-10 | Query cost on the heaviest prod user within +25% of before, or the LATERAL shape adopted with its numbers | EXPLAIN ANALYZE before/after in SUMMARY.md |
| AC-11 | D-04 count measured on a prod PGN sample; DATA-GAPS entry registered if non-zero | query/script output in SUMMARY.md |
| AC-12 | Benchmark DB moved (script output, second run 0), benchmarks regenerated, every zone constant derived from entry evals refreshed and generated files re-run | `reports/benchmark/benchmarks-latest.md`, diff of the constants, `scripts/gen_*` with no drift |
| AC-13 | Owner spot-check: before/after for a user sample including user 28 (conversion/parity/recovery, Endgame Skill, opening avg eval) and the zone diff, approved | table in SUMMARY.md, owner's OK |
| AC-14 | The new canary (D-11) reports 0 on dev and benchmark after the move | `bin/health_check.sh` output |
| AC-15 | Post-merge, owner's go: prod deploy, move script run twice (second 0 rows), canary 0 on prod | UAT.md leg |
