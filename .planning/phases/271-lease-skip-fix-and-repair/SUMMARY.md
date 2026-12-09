---
phase: 271-lease-skip-fix-and-repair
seed: SEED-261202-k8r
status: done (closed 2026-12-09)
---

# Phase 271 Summary: stop the lease from losing flaw lines and entry-ply flaws, and repair the backlog

## What shipped

Since 2026-07-03 the incremental eval lease skipped positions it wrongly took for resolved (DATA-GAPS #20). Engine
games lost flaw lines (`[]` for good, no tactic tag) and the flaws on the moves into the middlegame and into each
endgame span. The phase had two integration points (D-15):

- **Forward fix** (`60a2bd883`, release #536, live 2026-12-02 23:56 UTC): the lease omits only cached openings
  (D-02); a position counts as searched only when its own row carries a best move (P-1); a missing node-0 pv is a
  hole, not a sentinel (P-2); Path C reports its leftovers (P-3); three counters on `worker_heartbeats` (P-6); the
  canary section a, b, c in `bin/health_check.sh` (D-18); the ground-truth pipeline test (D-17,
  `tests/test_eval_pipeline_ground_truth.py`). Two follow-ups found by canary b on day 1 (F-5, DATA-GAPS #22):
  duplicate analyses of a completed game are discarded (`726535b1a` and its job-id follow-up, release #540).
- **Backlog repair** (`scripts/repair_lease_skips.py`, `00b15b954`, release #537): census, repair and check
  subcommands, then the 1% pilot, the full prod run (Windows box, 2026-12-04 to 2026-12-07), the benchmark lane
  run (2026-12-07), retags of both databases, and the residue selector for DATA-GAPS #28 (2026-12-08, `c98627f01`;
  prod 2026-12-08, benchmark lane at this close, 2026-12-09, `f81406385`).
- **Close** (2026-12-09): canary thresholds reset from the first week (`595f913ed`), seeded-row tests for
  canaries a, b, c (`aceee4cdf`), the benchmark report regenerated (AC-15).

## Acceptance criteria

| # | Outcome | Status | Evidence |
|---|---------|--------|----------|
| AC-1 | entry+1 in the first lease although row P holds an entry eval | pass | `tests/test_eval_worker_endpoints.py::test_build_lease_positions_entry_eval_does_not_omit_next_position`; fails with the lease half reverted (PLAN §6, 2026-12-03) |
| AC-2 | a re-lease holds every non-cached position, cached openings still omitted | pass | `test_build_lease_positions_release_is_full_except_cached_openings`; existing cache-aware lease tests green |
| AC-3 | failed search of entry+1 is a hole, no stamp | pass | `test_atomic_submit_entry_eval_does_not_hide_failed_next_position`; fails with the resolved-signal half reverted |
| AC-4 | node 0 failing in round 2: game pending, no `[]` | pass | `tests/test_lease_skip_fix.py::test_node0_failing_in_later_round_keeps_game_pending_without_sentinel`; fails with the pv-hole rule reverted |
| AC-5 | `[]` still written for mate/game-end node 0 and a pv walking < 2 nodes | pass | `test_sentinel_derivation_rules`, `test_unwalkable_line_gets_its_sentinel_and_the_sibling_line_survives`, `test_flaw_with_two_unwalkable_lines_gets_both_sentinels_at_submit` |
| AC-6 | one permanently failing position reaches Path C within the cap; the report counts leftovers | pass | `test_permanently_failing_position_reaches_path_c_within_cap`, `test_path_c_reports_leftovers_and_tier4_writes_the_sentinel` |
| AC-7 | ground-truth pipeline test over every ordering, serial and `-n auto` | pass | `tests/test_eval_pipeline_ground_truth.py::test_pipeline_stores_the_engine_answer_for_every_position`; five orderings fail with the lease half reverted, `entry_then_entry_next_fails` with the signal half, `complementary_failures` and `terminal_then_rest` with the pv-hole rule (PLAN §6) |
| AC-8 | re-lease share, single-position failure rate and full-tier load before and after | pass, with a deviation | see "AC-8 numbers" below |
| AC-9 | canaries a, b, c on release day and a week later, prod and benchmark | pass | see "AC-9 readings" below |
| AC-10 | dry run prints positions, lines, games, drill rows, split by ply <= 20 | pass | `reports/lease-repair/repair-dryrun-{prod-all,benchmark-lane}-20261203T0926Z.md` and the census files; tables in PLAN §6 "Dry run results" |
| AC-11 | 1% pilot passes every D-07 gate; entry+1 has a best move, entry flaw rate 14-15%, lines non-empty | pass | `repair-pilot-prod-all-20261203T1338Z.md`: 7,293 games walked, 4,092 written, 0 failed searches, entry flaw share 14.7%; census over the pilot games 0 skipped positions and 0 open lines |
| AC-12 | after the prod run: remaining positions and lines counted and explained; count columns equal `game_flaws` | pass | `census-prod-all-20261207T0643Z.md`: 465,418 games to 8, 925,620 skipped positions to 167, 969,022 open lines to 0; the 8 games are DATA-GAPS #25 games (no evals by design); count columns match on all 736,111 engine games since 2026-07-03. Residue the census could not see: DATA-GAPS #28, repaired 2026-12-08 (`repair-full-prod-all-residue-20261208T0908Z.md`) |
| AC-13 | the same for the benchmark engine lane | pass | `repair-full-benchmark-lane-20261207T1928Z.md` and `...T1937Z.md`: 72,840 games written, census 0 open lines and 0 positions; count columns match on all 209,756 benchmark engine games |
| AC-14 | prod and benchmark retags done, reports committed | pass | `reports/retag/retag-2026-12-07.md` (prod: 8,378,932 flaws, 698 changed), `reports/retag/retag-2026-12-07-benchmark.md` (5,638,552 flaws, 105,329 changed) |
| AC-15 | benchmark report regenerated with every entry-eval chapter and §5; Phase 252 plan 09 unblocked | pass | `reports/benchmark/benchmarks-latest.md`: §1 to §3 regenerated by `scripts/gen_benchmarks.py --db benchmark` (run 19:49 to 20:54 UTC 2026-12-09, after the #28 benchmark run), tables spliced verbatim, verdicts and recommendations re-read; §5 kept from Phase 252 (18:29Z same day). Largest shift against 2026-08-18: 3 cp (§3.1.2 ELO-800 p25 −101 → −98); §2.1 baseline +25.21 → +25.35 cp; one verdict word changes (§3.2.1 conversion ELO d 0.51 keep → 0.49 review); no live constant changes. §1 analysis share now counts lane analysis too (30.6% against 22.3% Lichess-only), noted in the report. Diff-gate literals in `tests/scripts/benchmarks/test_chapter{1,2,3,3_4}_diff.py` regenerated from the artifact JSON (§3.3 unchanged); a recorder re-run of the unchanged test bodies against the artifact reports 0 differing literals. Plan 09 was already unblocked and done by Phase 252's close. |
| AC-16 | owner spot-check of repaired games | pass | 11 games of user 28 from the repair work list, opened on the analysis board by the owner: middlegame-entry flaws (5), entry and entry+1 both flagged (3), tagged endgame-span and entry+1 flaws (3), sheet in `temp/close-271/spotcheck.md`; owner: "the tags look right" (2026-12-09). No before-state is stored, so the check judged the current state |
| AC-17 | two independent reviews attacked the named claims; every finding fixed or recorded | pass | forward fix: PLAN §4a (claims 1-5, fixes in `5b2eb2e84`); repair script: PLAN §6 "Independent review of the repair script" (claims 6-9, one blocker and four must-fix, fixed in `fa97109eb`); the F-5 fix had two more named-claim reviews (PLAN §6, 2026-12-04) |
| AC-18 | changelog bullets for the fix and the repair, naming the conversion/parity/recovery shift | pass | `CHANGELOG.md` [Unreleased]: "two mistakes in how games are sent to the analysis workers" and "the games analysed by FlawChess since July 2026 are being repaired" (names the ~6% shift between Conversion, Parity and Recovery) |
| AC-19 | canary section prints counts and denominators; prod runtimes recorded; a seeded bad row warns | pass | output in every `temp/health/<date>.snapshot.txt` (e.g. 2026-12-09: a 198 of 310,286, 9.9 s; b 0 of 80,950, 11.2 s; c 4,476 games, 0.7 s); EXPLAIN ANALYZE before the merge 1.3 s, 0.5 s, 0.5 s (PLAN §4); seeded rows: `tests/test_health_canaries.py::test_canary_a_warns_on_a_non_last_row_without_a_best_move`, `test_canary_b_warns_on_an_empty_line_whose_node0_has_no_pv`, `test_canary_c_warns_when_the_entry_move_loses_its_flaws`, each failing when its count in `bin/health_canaries.sql` is broken |
| AC-20 | fresh-engine check at the pilot and after both runs | pass | `check-prod-all-20261203T1438Z.md` (pilot: median 8 cp to the position after the move, 21 cp to the row's own; 0 of 2,000 controls changed), `check-prod-all-20261207T0930Z.md` (same medians, 0 of 2,000), `check-benchmark-lane-20261207T1935Z.md` (6 cp / 18 cp, 0 of 1,086), `check-prod-all-residue-20261208T0913Z.md` (#28: 7 cp / 67.5 cp, 0 of 2,000) |

### AC-8 numbers

Counters on `worker_heartbeats` since the fix (all workers, read 2026-12-09 on prod), against the T0 snapshot
taken 2026-12-02 21:52 UTC (`temp/phase-271/heartbeats_T0_20261202T2152Z.json`):

| Measure | Before | After (2026-12-02 21:52 to 2026-12-09) |
|---|---|---|
| Positions leased (atomic lane) | 48,260,401 all time | +1,194,577 |
| Holes per leased position | 18.2% all time (includes the weak-worker period) | 9.0% (107,775) |
| Engine games completed | 2,222 games / 24 h on 2026-12-02 | 17,512 games, 1,017,323 plies |
| Positions leased per completed ply | not measurable | 1.17 |
| Atomic submits / resubmits | no counter | 22,175 / 3,762 (17.0%) |
| `plies_resent / plies_leased` (cost of the full re-lease, upper bound, review b) | no counter | 148,090 / 1,194,577 = 12.4% |
| Games with `full_eval_attempts > 0` | 31 of 2,222 (1.4%) | 172 of 17,512 (1.0%), 1 at the cap |

Deviation: the second pre-fix heartbeat sample (PLAN §4) was never taken before the deploy, so "before" is the
all-time T0 totals and the one-day completion count, not a comparable window. The question D-02 left open, whether
the full re-lease costs too much, is answered by the "after" side alone: about 12% of leased positions are resent,
so the incremental "fix the test" lease stays deferred.

### AC-9 readings

Prod, morning health check over engine games completed in the previous 24 h (`temp/health/<date>.snapshot.txt`):

| Day | a: rows without a best move | b: `[]` lines on a node 0 without a pv | c: games / flaw before / at / after entry |
|---|---|---|---|
| before the fix (2026-12-02) | 1,751 of 83,809 (2.09%) | 2,428 of 14,776 | 1,104 / 98 / 42 / 76 |
| 2026-12-03 (release day, 07:50 UTC) | 10 of 10,823 (0.09%) | 0 of 3,266 | 168 / 27 / 38 / 35 |
| 2026-12-04 | 0.07% | 1 of 39,098 (F-5, fixed in #540) | ok |
| 2026-12-05 | 151 of 164,446 (0.09%) | 0 of 43,706 | 2,611 / 360 / 438 / 424 |
| 2026-12-06 | 210 of 136,850 (0.15%) | 2 of 41,484 | 2,272 / 367 / 450 / 409 |
| 2026-12-07 | 4 of 12,187 (0.03%) | 0 of 3,350 | 183 / 24 / 36 / 28 |
| 2026-12-08 | 43 of 97,373 (0.04%) | 0 of 28,058 | 1,363 / 228 / 261 / 263 |
| 2026-12-09 (week later) | 198 of 310,286 (0.06%) | 0 of 80,950 | 4,476 / 674 / 685 / 751 |

All engine games completed since 2026-12-03 on prod, queried 2026-12-09: one `[]` line on a node 0 without a pv
remains, the F-5 line of game 3445188 (2026-12-04). The two lines of 2026-12-06 are gone from the data (healed by
a later write) and were not traced. Pre-release level for (a) was 1 of 795 at entry+1 in the seed; the week runs at
0.03 to 0.15% of all non-last rows. Entry flaw rate (c) 15.3% at the entry on 2026-12-09 against 15.1% / 16.8% one
ply before / after; before the fix 3.8% against 8.9% / 6.9%.

Benchmark lane (fixed code since 2026-12-07; engine games completed after 2026-12-07 12:00 UTC, queried 2026-12-09):
a 0 of 118,931 rows (1,805 games), b 0 of 28,082 lines, c 1,730 games / 191 / 235 / 208 (entry 13.6%).

Thresholds reset from this week (D-18, `595f913ed`): (a) stays at 0.5% (3x the worst day, 4x below the old level);
(b) stays at 0; (c) raised from 50% to 70% of the neighbour mean with a 500-game floor, since the defect itself sat
at 50% and the old threshold could not have seen it.

## Phase close checks (2026-12-09)

- **DATA-GAPS #28 on the benchmark lane** (owner, 2026-12-09): census 1,461 games; dry run on 20,000 games, control
  snapshot, 1% pilot, D-19 check, full run, D-19 check, census, every gate PASS
  (`reports/lease-repair/*-benchmark-lane-residue-20261209T*.md`): 453 evals fixed, 1,008 kept within noise (the
  census afterwards counts exactly these 1,008), 128 flaws added, 3 removed, 160 regraded, 0 drill rows orphaned;
  D-19 median 7 cp from the position after the move, 0 of 2,000 controls changed; count columns match
  `game_flaws` on all 211,594 lane engine games. Run before the report regeneration so §2.1 and §3 read the
  repaired entry evals.
- **Run the real thing**: no user-facing code changed in this close. The repaired data was checked in the running
  app by the owner's spot-check (AC-16); the canaries ran against prod every morning (AC-9).
- **Independent review**: the code of this phase had its reviews when it merged (AC-17, four named-claim reviews).
  This close adds a threshold change, three tests and docs; the tests are proven by mutation of the canary SQL.
- **Pre-merge gate** on `main` at `aceee4cdf` (worktree, after the last code change), every command exit 0: ruff
  format, ruff check, ty (app/tests/scripts and analysis), nesting depth, `pytest -n auto -x` 7,659 passed /
  9 skipped, frontend lint, build, 7,398 tests, knip (`temp/close-271/gate.log`). Later commits are reports and
  docs only.
- **Data canary**: no new pipeline column in the close. The phase's own canaries are a, b, c (D-18).
- **Branch**: none to squash. The forward fix and the repair script were squash-merged at their integration
  points (D-15); the operator runs and this close are commits on `main`. Two doc commits of 2026-12-07 had landed on
  the phase-273 branch (shared checkout) and were cherry-picked to `main` (`54fe412f7`, `874ebba5e`).

## Deviations from CONTEXT

- **D-04 step 4**: the repair NULLs a repaired `[]` line in the same transaction that writes its node-0 pv (inline
  feed), instead of the Phase 252 feeder. Reason in PLAN §6 (a `[]` line shows nothing, so no visible line is lost
  while tier 4 rebuilds it).
- **D-12 / F3**: mate-scored node-0 positions are searched like the others, not treated as legitimately empty; the
  live code has no such rule. Added 138,980 prod lines to the work.
- **AC-8**: no second pre-fix heartbeat sample (above).
- **Two integration points became more**: the F-5 duplicate-submit fix (#540) and the #28 residue selector were
  merged as their own commits on `main`, each with its review.
- **AC-15** was split by Phase 252's close, which regenerated §5 alone on 2026-12-09 against the owner's 2026-12-07
  decision to regenerate once; §1 to §3 were regenerated in this close. The gates were not re-run live: the engine lane still writes to the benchmark DB (146 games in the 30 minutes after the generator finished), so exact counts drift from any snapshot within minutes.

## What was learned

- A marker inferred from a column another job may fill (`best_move IS NULL`) is not a marker. Phase 252 D-02 filled
  best moves on node-0 rows and erased the #20 marker on about 1,350 games (DATA-GAPS #28); a census by engine
  sample would have caught it.
- The day-1 canary found a defect (F-5) that no test predicted: a duplicate tier-3 analysis written over a completed
  game. Read-only canaries with counts and denominators paid for themselves within a day.
- The canary (c) threshold set before any healthy data (50% of neighbours) sat exactly on the defect's own level.
  Thresholds need the "after" week, as D-18 required.
- Operator runs over a home IP need supervision scripts (tunnel drops, the 02:15 UTC reboot, a commit-latency
  STOP); every stop was resumed from the cursor without a mismatch.

## Deferred and open

- **DATA-GAPS #28 retag**: done after the close, 2026-12-09 (owner's call). `retag_flaws.py --game-ids-file`
  scoped it to the changed games: prod 21,634 flaws in 2,370 games, 2 tags changed; benchmark 504,009 flaws in
  a 68,522-game superset, 0 would change. Reports `reports/retag/retag-2026-12-09-{prod,benchmark}-28.md`.
- **Retag race** (PLAN §6): a line tier 4 rebuilds while its retag page is in flight can keep old tags; a handful
  of rows expected, not measured.
- **Canaries d to j** thresholds: Phase 272 AC-12, about 2026-12-18.
- **SEED-261202-e4n** (strict entry eval, one ply convention) is unblocked by this phase.
- **SEED-261204-d7q**: a job created after the game was completed (stale Analyze click) is still applied on top.
- Deferred in CONTEXT and still deferred: the incremental lease (not needed, AC-8), tier 4 healing a missing node-0
  pv, a scheduled fresh-engine sample, guests and lichess-eval games.
