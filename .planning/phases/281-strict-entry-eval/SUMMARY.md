# Phase 281 SUMMARY (draft, in progress)

Status 2026-12-10 (checkpoint): code done and committed on `phase/281-strict-entry-eval`
(8ce6fa040 writer/checks/readers/tests, 1eca92be1 move script + canary s, 9ee06eeb4 shard
perf). D-04 refined into D-16 (owner: "you decide"). Move script run on dev. Next: benchmark
dry run (running), owner's go for the benchmark write, AC-12 regeneration, AC-13 table for the
owner spot-check. Open threads at the end of this file.

## Acceptance criteria, evidence so far

| AC | State | Evidence |
|---|---|---|
| AC-1 | done | inventory below |
| AC-2 accessor | done | `tests/test_eval_row_accessor.py` (4 tests). Grep for hand-written shifts outside the accessor: `grep -rn -E "ply *(=\|==) *[a-z_.]*(entry_ply\|span_min_ply\|min_ply)[a-z_]* *- *1\|\.ply *- *1\b" app/ scripts/benchmarks/ scripts/gen_*.py` finds only flaw-row readers of analysed games ("eval before the flaw", NOT AFFECTED below) |
| AC-3 writer | done | `TestBatchedEntryEvalWrite::test_batched_write_multi_game_multi_class`, `test_entry_submit_stores_on_previous_row`, `test_entry_pass_never_overwrites_a_filled_row` |
| AC-4/AC-5 presence | done | `TestSingleWalkTargetCollection` (`test_entry_row_own_eval_does_not_cover`, `test_lichess_eval_on_previous_row_skips_entry`, `test_ply_zero_entry_is_never_a_target`), `TestHotLaneCoveredGate::test_collect_covered_game_ids_filters_correctly` |
| AC-6 entry-pass flaws | done | `tests/test_entry_pass_flaws.py`: complete game, same flaws as before (passes on old and new code); entry eval missing, rows and flaws equal the truth; move P's eval missing, nothing written and the flaws are those of the game with that gap (old code wrote position P's eval into row P) |
| AC-7 readers | done | `tests/test_endgame_repository.py` (incl. `test_ply_zero_span_reads_null_entry_eval`), `tests/test_openings_time_series.py`, `tests/services/test_opening_out_rates_parity.py`, `tests/services/test_endgame_ranked_parity.py`, `tests/test_stats_repository_phase_entry.py`; all fixtures put the entry eval on row P-1 and a decoy on row P |
| AC-8 ground truth | done | `tests/test_eval_pipeline_ground_truth.py`, 11 orderings incl. `entry_then_full`, `entry_then_entry_fails`, `kept_entry_rows_in_the_stamping_round` |
| Revert proof (AC-2..AC-8) | done | app/ + scripts/benchmarks/ stashed, new tests run on the old code: 51 failed, 66 passed (the 66 are unchanged behaviour, e.g. the complete-game AC-6 case); restored: all pass. `test_lichess_eval_on_previous_row_skips_entry` was made discriminating (entry rows empty) after it passed on the old code. Move script: removing the re-plan under the lock fails `test_game_stamped_between_read_and_write_is_left_alone` |
| AC-9 move script | dev + benchmark done, prod dry run done | 21 tests in `tests/scripts/test_move_entry_eval_rows.py`; dev runs below |
| AC-10 query cost | done, one excess accepted by the owner (2026-12-10) | table below; the +37% time series is JIT, seeded as SEED-261210-k2j |
| AC-11 | done | below; DATA-GAPS #30 |
| AC-12 | done | `reports/benchmark/benchmarks-latest.md` (2026-12-10, archived pre-move baseline `benchmarks-2026-12-09.md`); zone diff below |
| AC-13 | **approved by the owner** (2026-12-10, after the user 28 question below) | user table, percentile table, shift split and zone diff below |
| AC-14 canary | benchmark done, dev after merge | canary s, 4 tests in `tests/test_health_canaries_game_rows.py`; benchmark after the move **0 of 1,791,059**; prod before the move 31,937 of 32,417; dev 1,385 (old-code dev backend, see dev runs) |
| AC-15 | **pass** (2026-12-10, after the deploy) | `UAT.md` Results: release PR #551; move with `--old-code-until 2026-12-10T15:53:00+00:00`, 33,156 games and 129,638 rows; second run 0 old-layout rows (4 in-flight full-pass games re-queued by design); canary s on prod 0 of 32,644; CDF seeded (147,609 rows); percentiles recomputed for 741 users, user 28 as approved |

Full backend suite after each stage: 7,692 passed, 9 skipped (2026-12-10).

### AC-9 dev runs (2026-12-10)

Dry run: 151,162 games scanned in 76 s. Real run (10 min, ~250 games/s writing):

```
shift 143,406 | half_finished 1,927 | half_finished_no_entry_rows 106
lichess_clean 5,605 | lichess_fixed 116 | lichess_mixed 2 | lichess_stray_rows 113
undecidable 0 | already_new 0 | changed_under_lock 0
games written 145,451 | rows written 616,111 | games re-queued 1,929
```

Second run: `already_new 143,406`, lichess 0 written, but 1,916 half-finished games written
again (4,069 rows). The first explanation here (the old-code dev backend on :8000 rewriting
the re-queued games in the old layout) was incomplete. An independent review on 2026-12-10
found the real defect: the half-finished branch had no "already moved" exit, so a game it
cleared and re-queued was cleared again on every run once ANY entry pass (old or new code)
refilled it, and the second run never reads 0. Fixed in 484512658
(`half_finished_already_new`), proven by `test_half_finished_game_refilled_in_the_new_layout_is_left_alone`
and `test_script_entry_pass_script_converges` (script, real entry pass, script), both failing
without the fix. The old-code dev backend does also write the old layout into re-queued games
(725 re-stamped between 06:35 and 06:40 UTC; canary s read 1,385 on dev, all re-stamped after
the first run), so the dev 0 readings still wait for the dev backend on the new code.

Dev side effect (owner to know, Phase 273 shares the dev DB): dev is in the new layout while
:8000 runs the main checkout (old code). Old readers there see NULL entry evals for about
143k entry-only dev games, and its entry drain keeps writing the old layout until the merge.
After the merge: restart :8000 on main, run the move script on dev again (twice).

Half-finished on dev: about 560 are real (rows nearly all filled, flaw counts, Path B or a
resweep); about 1,370 are entry-only games with an extra eval on row 1, imported March to
June 2026 by an older writer (prod 87 such games, benchmark 0 in a 1/32 sample). They are
cleared and re-queued like the others: cheap and safe.

### AC-9 benchmark runs (2026-12-10, owner's go)

:8001 lane backend restarted on the Phase 281 code first (D-06): a scratchpad copy of
`bin/run_benchmark_backend.sh` with cwd at the main checkout, uvicorn from the worktree
(`--app-dir`), and the main checkout's `.env` loaded into the process the way `config.py`'s
`load_dotenv()` does from the main checkout (from the worktree it finds none, and pydantic-ai
then lacks `GOOGLE_API_KEY`). Maia loaded, health 200, workers leasing. After the merge the
normal launcher must be run again from the main checkout (UAT.md).

Dry run (4 shards, 12 min): 2,433,014 games; shift 1,791,152; lichess_clean 521,253;
lichess_engine_rows 90,872 (homogenized, skipped); lichess_fixed 29,730; half_finished 7;
7,422,375 rows planned. A sample of 400 lichess_fixed games had every write on the last rows
(mostly an eval on the final-position row, the state canary i calls impossible).

Real run 1 (4 shards, ~45 min): 1,820,888 games written, 7,422,367 rows, 0 changed under the
lock, 7 re-queued. The 7 half-finished games are all in the armed selection; the lane on the
new code refilled and re-stamped them before the second run (they read
`half_finished_already_new`).

Real run 2 (with the half-finished fix): 2,432,980 games, **0 rows planned, 0 written**
(already_new 1,791,118; half_finished_already_new 7; lichess_clean 550,935;
lichess_ambiguous 46, the adjacent-entry state a D-16 fix leaves, skipped by design;
lichess_engine_rows 90,874). Reports: `temp/281-strict-entry-eval/move/report-benchmark-*`.

### AC-9 prod dry run (2026-12-10, read-only)

150,970 games: shift 31,963; lichess_fixed 950 (AC-11 estimated about 950); lichess_clean
118,038; lichess_ambiguous 14 (skipped, possible residue of adjacent entries); lichess_mixed 1
(cleared and re-queued); lichess_engine_rows 4 (rows do not match the PGN, skipped);
lichess_stray_rows 145; half_finished 0; undecidable 0; 128,775 rows planned.

### Independent review findings (separate session, 2026-12-10)

1. Move script not idempotent for half-finished games (no "already moved" exit; the second
   run would never read 0, and the SUMMARY's dev explanation was incomplete). Fixed in
   484512658 with two tests that fail without the fix.
2. Re-queue works only where the entry pass can claim the game (benchmark: armed selection
   only). The script now writes re-queued ids to `requeued-games-<tag>.txt`; the 7 benchmark
   games are all selected. On prod the claim is ungated.
3. No prod dry run: done (above).
4. Not merge-ready: AC-12, AC-13, CHANGELOG, STATE, the formal close review are open; AC-10's
   +37% is the owner's call.
5. Dev side effect for Phase 273: recorded under the dev runs.

### Close review (fresh reviewer, named claims C1 to C8, 2026-12-10)

C1 readers, C2 writer, C3 presence checks, C4 entry-pass flaws, C6 LATERAL probes and C7's
double-shift question held (the worker echoes the leased ply, only `_apply_entry_eval_results`
shifts; old workers need no release). The phase's tests: 132 passed. Findings:

1. **Fixed.** `lichess_ambiguous` was skipped everywhere, so on prod the 14 games the dry run
   counted would have kept the old layout for good (adjacent entries, e.g. a middlegame entry
   at 20 and an endgame island at 21 with moves 19 and 20 without `%eval`: the new readers
   would take row 20, position 20's eval, as position 21's). The skip only protects the
   state a fix leaves; on prod no fix has run, so these are old. New `--old-code-until`
   (the deploy time): an ambiguous lichess game stamped before it is cleared and re-queued
   (`lichess_ambiguous_old`), and a fix that leaves the ambiguous state now re-queues the
   game, so the entry pass re-stamps it after the cutoff and a second run skips it.
   Dev and benchmark first runs found 0 ambiguous games (their later 2 and 46 are fix
   states), so only prod uses the flag. Tests: `test_lichess_ambiguous_game_only_the_old_code_wrote_is_cleared`,
   `test_old_code_until_clears_ambiguous_games_once` (second run 0), the re-queue assert in
   `test_lichess_adjacent_fix_reads_as_ambiguous_on_the_second_plan`: 3 fail on the
   previous script, 21 pass with the fix. Prod dry run with the flag (13:01 UTC):
   `lichess_ambiguous_old` 14, 2 `lichess_fixed` re-queued, 46 re-queued in all.
2. Accepted (nit). A lease taken by the old server for a lichess game whose row P has a
   `%eval` and row P-1 none, submitted to the new server across the deploy restart: target
   P is re-derived, fails, and the game is stamped with row P-1 empty. Window: the 20 s
   entry lease TTL around the restart.
3. Accepted (nit). Canary s can count a game whose middlegame entry at P failed while an
   endgame island at P+1 succeeded (row P filled, row P-1 empty, P+1 without a best move).
   Rare; a WARN is explained before acting (UAT step 5).
4. Noted. `lichess_stray_rows` counts rows: 145 on prod (the earlier "about 30 in 9 games"
   was a 10k-game sample). No entry reader reads them; flaw classification and the eval
   chart read them as before the phase.
5. Fixed: the stale "NO +1 shift" comment in `app/routers/eval_remote.py`.
6. Pre-existing, out of scope: Phase 271's accepted P-4 case (an old-layout entry value on
   the last move's row, kept with a failed terminal search, stamped full) is `not_in_scope`
   for the script; only flaw classification of the last move reads it.

### AC-10 query cost (prod, user 95, interleaved, medians excl. round 1)

| Query | before | after | change |
|---|---|---|---|
| endgame_entry_rows | 671 ms | 815 ms | +21% |
| endgame_bucket_rows | 947 ms | 972 ms | +3% |
| mg_entry_metrics_batch | 2,291 ms | 2,503 ms | +9% |
| mg_entry_time_series_lateral | 528 ms | 724 ms | +37% |

Plain LEFT JOIN for the endgame readers first measured +1,594% (11.7 s: the planner estimated
341k spans instead of 39k and hashed a parallel seq scan of all of user 95's rows). A LATERAL
alone was pulled up into the same join; `LIMIT 1` inside it keeps it a primary-key probe
(`eval_of_position_lateral_sql`, `_with_entry_eval_and_next`). The time-series excess is JIT,
not execution: execution minus JIT 622 ms before against 418 ms after; the new plan's cost
crosses `jit_optimize_above_cost` (500k), so JIT adds inlining and optimization (305 ms
against 22 ms). It already uses the D-07 LATERAL shape; a LAG variant measured 1,138 ms. Kept
and flagged: JIT adds 180 to 550 ms to every one of these queries even before the change
(seed candidate: prod JIT thresholds). Scripts: `temp/281-strict-entry-eval/ac10_explain.py`.

### AC-12 benchmark regeneration and zone diff (2026-12-10)

`scripts/gen_benchmarks.py --db benchmark` from the worktree (07:57 to 09:29 UTC, after both move
runs; the generator's own SQL reads row P-1 since 8ce6fa040). Table rows of the new artifact against
the 2026-12-09 report (old generator on the old layout, the day before the move):

| Section | Reads entry evals | Table rows changed |
|---|---|---|
| 2.1 MG-entry eval | yes | 11 of 15 |
| 3.1.2 EG-entry eval / 3.1.3 achievable score / 3.1.5 achievable gap | yes | 12/16, 10/13, 10/13 |
| 3.2.1 conv/parity/recov, 3.2.2 ΔES gaps, 3.2.3 | yes | 40/52, 30/39, 2/3 |
| 3.4.1 per-class, 3.4.2 per-class gap, 3.4.3 | yes | 31/44, 16/19, 1/2 |
| 3.1.1, 3.1.4, 3.1.6, 3.3.1, 3.3.2, 3.3.3 | no | **0** (row-for-row identical) |

The changes are small because on the benchmark only lichess and fully analysed games read a
different eval (row P held the eval one move after the entry); the 1.79M shifted entry-only games
read the same value from row P-1 that they read from row P before.

| Constant (live) | Before move | After move | Rule | Action |
|---|---|---|---|---|
| `EVAL_BASELINE_PAWNS_WHITE/BLACK` ±0.25 (and `_OPENING_OUT_BASELINE_CP_*` ±25, derived) | +25.35 cp | **+24.51 cp** | change if off by >5 cp | keep |
| `EVAL_NEUTRAL_*_PAWNS` ±0.30 | centered IQR [−23, +35] | [−23, +34] | IQR ≈ ±0.34 | keep |
| `EVAL_BULLET_DOMAIN_PAWNS` 1.5 | [p05, p95] [−91, +90] | [−90, +88] | inside | keep |
| `entry_eval_pawns` / `ENDGAME_ENTRY_EVAL_NEUTRAL_*` ±0.60 (editorial) | IQR [−58, +77] | [−57, +78] | brackets | keep |
| `ENDGAME_ENTRY_EVAL_DOMAIN_PAWNS` 2.25 | [−185, +198] | [−185, +199] | inside | keep |
| `entry_expected_score` [0.45, 0.55] | IQR [46.2%, 55.7%] | [46.2%, 55.7%] | | keep |
| `achievable_score_gap` ±0.05 | [−3.8, +5.2]pp | [−3.8, +5.1]pp | | keep |
| `score_gap_conv` [−0.11, 0.00] / `_parity` ±0.04 / `_recov` [0.01, 0.11] | [−11.1, +0.2] / [−3.7, +4.2] / [+1.0, +11.0] | [−11.1, +0.2] / [−3.8, +4.2] / [+1.1, +11.0] | | keep |
| `TC_METRIC_BANDS` (20 per-TC edges) | | every edge within **0.8pp** of the new TC IQR (largest: classical conv lower 0.685 vs 0.677, recov lower 0.174 vs 0.182) | ~3pp drift | keep |
| `PER_CLASS_GAUGE_ZONES` conv/recov/achievable gap | | per-class pooled rates ≤0.2pp, gap IQRs ≤0.1pp | | keep |

Verdict words that change (both on a threshold): §3.2.1 conversion ELO 0.49 → **0.502** (keep
separate; it was 0.51 on 2026-08-18, no ELO split then either) and §3.2.2 parity ΔES TC 0.16 →
**0.21** (review, which defaults to one zone). **No live constant changes, so `scripts/gen_*` has
nothing to regenerate** (endgame zones TS, flaw thresholds untouched). §5 is not recomputed: no flaw
or tactic metric reads entry evals.

#### Cohort percentile CDF (scoped regen)

`scripts/gen_global_percentile_cdf.py --target benchmark --snapshot-date 2026-05-30 --metrics
<the 9 entry-eval metrics>` from the worktree (same recency anchor as the last full run, so only the
move changes cells; report `reports/percentile/cohort-percentile-cdf-entry-eval-latest.md`, the
Phase 243 precedent). The first attempt died on its first query: the benchmark container's 256 MB
`/dev/shm` could not hold a parallel hash (`work_mem` 256 MB); the rerun set
`max_parallel_workers_per_gather=0` for its own connections only (plan, not results), 105 min.

| metric | rows | rows changed | median abs Δ per breakpoint | max |
|---|---:|---:|---:|---:|
| achievable_score_gap | 12,375 | 11,936 | 0.0008 | 0.017 |
| conversion_rate / parity_rate / recovery_rate | 10,989 / 9,504 / 10,395 | 10,715 / 9,392 / 10,129 | 0.002 | 0.050 / 0.057 / 0.049 |
| score_gap_conv / score_gap_parity / recovery_score_gap | 11,484 / 10,692 / 11,385 | 11,416 / 10,647 / 11,236 | 0.002 | 0.025 / 0.035 / 0.039 |
| opening_worse_rate / opening_better_rate | 12,474 each | 12,187 / 12,267 | 0.003 | 0.031 / 0.039 |
| clock_gap, net_flag_rate, score_gap, time_pressure_score_gap (no entry evals) | | **0** | | |

One cell flips at the 100-user floor each way: (score_gap_conv, 2050, classical) is now suppressed,
(score_gap_parity, 2050, classical) now qualifies. CDF gates: 43 + 53 tests pass
(`tests/scripts/test_gen_global_percentile_cdf_unchanged.py` and the seed/repository/router tests).
Prod and dev read the CDF from `benchmark_cohort_cdf`, seeded from the TSV by
`scripts.seed_cohort_cdf` (post-deploy step, UAT.md).

### AC-13 owner spot-check, users (prod, 2026-12-10, read-only)

Method: the same four service calls (`endgame_ranked_service.get_ranked_stats`,
`endgame_service.get_endgame_stats`, `stats_service.get_most_played_openings`,
`opening_out_stats_service.get_out_of_opening_stats`) run twice against today's prod on one
read-only connection: once with `app/` exported at the merge-base 66960d8b4 (old readers, row P)
and once with the Phase 281 code (row P-1). Script and raw dumps:
`temp/281-strict-entry-eval/spotcheck/` (`dump_user_metrics.py`, `before.json`, `after.json`,
`compare.py`). Real code on both sides, no emulation.

Sample: user 28, chess.com-only users 10 and 534, lichess-heavy users 209, 907 and 515. The script
refuses users with any game the prod move writes (dry-run lists) or any entry-only game, so for
them today's prod rows already are the post-move rows and the new code gives the true "after".
(11, 157, 1308, 20, 107 and 288 were dropped for owning lichess games the move rewrites.) No
heavy prod user has entry-only games: the 31,963 shift games belong to other accounts, and for
an entry-only game the value does not change anyway (old row P and new row P-1 both hold the
eval of position P after the move).

Percentiles are left out: both runs read the old cohort CDF table; they move with the CDF regen.
Endgame Skill is no longer in the API (composite retracted); its inputs are the three rates.

#### Ranked endgame metrics per TC (value, n)

| user | TC | conversion | parity | recovery | achievable gap | conv gap | parity gap | recov gap | entry eval (pawns) |
|---:|---|---|---|---|---|---|---|---|---|
| 10 | bullet | 69.7% → 69.5% (271→266) | 51.9% → 50.0% (159→155) | 32.7% → 35.3% (260→269) | +1.9pp → +2.2pp | -8.9pp → -8.9pp | -0.7pp → -2.8pp | +11.4pp → +12.5pp | -0.05 → -0.00 |
| 10 | blitz | 63.1% → 63.6% (282→280) | 46.2% → 45.5% (158→156) | 25.2% → 25.9% (131→135) | -6.9pp → -6.6pp | -10.9pp → -9.9pp | -3.8pp → -4.8pp | +5.7pp → +5.2pp | +1.09 → +1.09 |
| 10 | rapid | 73.6% → 73.7% (276→278) | 38.6% → 40.6% (158→154) | 20.3% → 17.2% (143→145) | -5.4pp → -4.9pp | -1.5pp → -0.8pp | -10.3pp → -9.9pp | -0.3pp → -0.8pp | +1.09 → +1.02 |
| 10 | classical | n/a → n/a (0→0) | n/a → n/a (0→0) | n/a → n/a (0→0) | n/a → n/a | n/a → n/a | n/a → n/a | n/a → n/a | n/a → n/a |
| 209 | bullet | 67.0% → 65.4% (106→107) | 43.2% → 47.7% (37→44) | 32.4% → 30.3% (74→66) | -3.3pp → -4.7pp | -12.4pp → -12.9pp | +0.1pp → +0.8pp | +11.6pp → +9.5pp | +0.52 → +0.90 |
| 209 | blitz | 72.1% → 70.9% (147→148) | 44.3% → 45.1% (105→102) | 23.8% → 24.8% (151→153) | -4.7pp → -4.4pp | -8.8pp → -9.4pp | -5.9pp → -4.2pp | +3.5pp → +3.5pp | +0.28 → +0.16 |
| 209 | rapid | 74.5% → 75.4% (55→57) | 53.6% → 46.2% (28→26) | 29.7% → 32.4% (37→37) | -1.0pp → -0.7pp | -7.0pp → -4.6pp | +1.8pp → -2.2pp | +6.3pp → +6.8pp | +0.82 → +0.88 |
| 28 | blitz | 60.9% → 58.3% (23→24) | 50.0% → 53.1% (16→16) | 47.1% → 43.8% (17→16) | -1.4pp → -1.6pp | -11.9pp → -12.7pp | +4.8pp → +6.1pp | +8.9pp → +8.6pp | +0.53 → +0.31 |
| 28 | rapid | 75.6% → 76.6% (250→244) | 40.8% → 37.6% (173→181) | 23.2% → 26.0% (198→196) | -4.0pp → -4.1pp | -1.7pp → -0.6pp | -5.6pp → -8.1pp | -1.1pp → -0.2pp | +0.44 → +0.48 |
| 515 | blitz | 68.9% → 68.1% (225→216) | 51.9% → 54.5% (160→178) | 32.9% → 30.9% (161→152) | -0.3pp → -0.3pp | -4.5pp → -5.1pp | +1.6pp → +2.5pp | +3.4pp → +2.8pp | +0.59 → +0.60 |
| 515 | rapid | 79.8% → 80.5% (223→220) | 51.9% → 52.9% (158→153) | 34.0% → 33.3% (94→102) | +3.6pp → +3.9pp | +3.5pp → +3.6pp | +1.4pp → +1.4pp | +1.3pp → +2.4pp | +1.17 → +1.14 |
| 534 | bullet | 75.1% → 71.4% (245→252) | 52.9% → 54.4% (172→170) | 34.5% → 35.1% (290→285) | +4.9pp → +4.3pp | -5.9pp → -8.0pp | +0.1pp → +1.3pp | +13.8pp → +14.3pp | -0.38 → -0.28 |
| 534 | blitz | 63.9% → 63.9% (249→249) | 48.7% → 45.8% (151→165) | 33.2% → 34.6% (196→182) | -3.8pp → -4.2pp | -9.2pp → -9.5pp | -2.0pp → -3.2pp | +5.2pp → +6.3pp | +0.53 → +0.57 |
| 534 | rapid | 57.1% → 55.2% (28→29) | 63.9% → 71.9% (18→16) | 25.0% → 23.8% (20→21) | -1.8pp → -2.0pp | -12.3pp → -13.5pp | +18.2pp → +24.2pp | -4.4pp → -6.3pp | +0.43 → +0.46 |
| 907 | blitz | 86.4% → 89.7% (59→58) | 64.3% → 60.2% (49→49) | 36.4% → 39.1% (22→23) | +10.3pp → +10.2pp | +6.1pp → +5.7pp | +6.2pp → +3.9pp | +10.7pp → +14.5pp | +1.19 → +1.11 |
| 907 | rapid | 79.8% → 77.7% (223→220) | 46.0% → 47.2% (163→177) | 37.8% → 38.9% (119→108) | +1.6pp → +1.7pp | +2.4pp → +1.6pp | -1.9pp → -1.7pp | +2.8pp → +3.7pp | +0.99 → +0.95 |
| 907 | classical | 100.0% → 100.0% (2→2) | n/a → n/a (0→0) | n/a → n/a (0→0) | +17.0pp → +17.5pp | +11.3pp → +11.7pp | n/a → n/a | n/a → n/a | +4.87 → +4.82 |

#### Openings: out of the opening rates (all TCs) and Most Played avg eval

| user | colour | worse rate | better rate | openings | mean avg eval before → after (pawns) | mean abs change |
|---:|---|---|---|---:|---|---:|
| 10 | white | 11.2% → 10.5% | 35.5% → 32.5% | 16 | +0.80 → +0.77 | 0.06 |
| 10 | black | 11.1% → 9.3% | 25.5% → 23.3% | 16 | +0.17 → +0.25 | 0.09 |
| 209 | white | 22.4% → 22.8% | 33.0% → 28.5% | 10 | +0.68 → +0.49 | 0.21 |
| 209 | black | 22.8% → 22.1% | 29.8% → 29.0% | 13 | -0.15 → -0.23 | 0.13 |
| 28 | white | 13.0% → 14.1% | 33.4% → 28.4% | 16 | +0.71 → +0.58 | 0.13 |
| 28 | black | 16.1% → 13.7% | 28.5% → 28.6% | 20 | -0.13 → -0.11 | 0.10 |
| 515 | white | 10.9% → 9.0% | 28.0% → 24.4% | 12 | +0.79 → +0.78 | 0.15 |
| 515 | black | 15.3% → 13.5% | 25.2% → 23.8% | 15 | +0.03 → +0.08 | 0.08 |
| 534 | white | 16.3% → 16.0% | 24.4% → 20.4% | 6 | +0.34 → +0.22 | 0.17 |
| 534 | black | 27.6% → 22.7% | 21.0% → 20.6% | 17 | -0.74 → -0.57 | 0.20 |
| 907 | white | 16.7% → 15.8% | 33.1% → 30.7% | 15 | +0.70 → +0.63 | 0.11 |
| 907 | black | 12.3% → 11.4% | 24.8% → 26.7% | 12 | -0.01 → -0.02 | 0.06 |

Reading: endgame rates and gaps move a few pp either way with bucket counts shifting by a few
games (entry evals one ply apart reclassify games near ±100 cp); no systematic direction. Out of
the opening, both the worse and the better rate fall for 10 of 12 user-colours (up to -5pp, user
28 white better 33.4% → 28.4%): the eval one ply after the entry had more spread, so both tails
were inflated. Their peer bands come from the benchmark, which moved the same way.

### AC-13 owner spot-check, percentiles (prod, read-only)

The ranked endpoints serve stored `user_benchmark_percentiles` rows, so the live calls above show the
same percentile before and after. `temp/281-strict-entry-eval/spotcheck/percentile_recompute.py`
mirrors `_compute_and_upsert_cell` / `_compute_and_upsert_opening_cells` without the upsert: before =
merge-base code + old TSV, after = Phase 281 code + new TSV, the user's stored anchor. Validation:
on the 68 cells whose stored value equals the recomputed one, the recomputed percentile equals the
stored percentile exactly (the other 85 stored rows are stale, older games).

validation, before vs stored prod percentile: n=153, exact(<0.05)=74, median |Δ| 0.08, max 54.6
shift |after − before|: n=153, median 4.5, p75 9.7, p90 14.4, max 46.6

| metric | cells | median |Δ pctl| | max |Δ pctl| |
|---|---:|---:|---:|
| achievable_score_gap | 15 | 0.9 | 5.2 |
| conversion_rate | 13 | 4.0 | 13.3 |
| opening_better_rate | 30 | 9.2 | 46.6 |
| opening_worse_rate | 30 | 3.9 | 19.6 |
| parity_rate | 12 | 5.5 | 17.7 |
| recovery_rate | 12 | 6.5 | 13.8 |
| recovery_score_gap | 13 | 6.1 | 10.7 |
| score_gap_conv | 15 | 2.7 | 17.0 |
| score_gap_parity | 13 | 7.0 | 32.2 |

| user 28 TC | metric | colour | value before → after | percentile before → after |
|---|---|---|---|---|
| blitz | achievable_score_gap | all | -0.014 → -0.016 | 41 → 40 |
| blitz | opening_better_rate | black | 0.326 → 0.348 | 87 → 93 |
| blitz | opening_better_rate | white | 0.396 → 0.375 | 98 → 96 |
| blitz | opening_worse_rate | black | 0.196 → 0.196 | 34 → 35 |
| blitz | opening_worse_rate | white | 0.062 → 0.125 | 0 → 5 |
| blitz | score_gap_conv | all | -0.119 → -0.127 | 11 → 9 |
| rapid | achievable_score_gap | all | -0.040 → -0.041 | 18 → 18 |
| rapid | conversion_rate | all | 0.756 → 0.766 | 51 → 61 |
| rapid | opening_better_rate | black | 0.281 → 0.280 | 70 → 72 |
| rapid | opening_better_rate | white | 0.328 → 0.276 | 88 → 69 |
| rapid | opening_worse_rate | black | 0.158 → 0.131 | 22 → 13 |
| rapid | opening_worse_rate | white | 0.137 → 0.143 | 13 → 18 |
| rapid | parity_rate | all | 0.408 → 0.376 | 8 → 4 |
| rapid | recovery_rate | all | 0.232 → 0.260 | 34 → 48 |
| rapid | recovery_score_gap | all | -0.011 → -0.002 | 26 → 33 |
| rapid | score_gap_conv | all | -0.017 → -0.006 | 40 → 52 |
| rapid | score_gap_parity | all | -0.056 → -0.081 | 16 → 6 |

Largest moves:
  user 209 rapid opening_better_rate white: value 0.333 → 0.226 (n 93→93), pctl 82 → 36
  user 209 rapid score_gap_parity : value 0.018 → -0.022 (n 42→40), pctl 66 → 34
  user 534 bullet opening_better_rate white: value 0.238 → 0.192 (n 483→484), pctl 53 → 26
  user 209 bullet opening_better_rate black: value 0.258 → 0.307 (n 225→228), pctl 35 → 60
  user 515 blitz opening_better_rate white: value 0.262 → 0.221 (n 493→494), pctl 73 → 49
  user 209 bullet opening_better_rate white: value 0.332 → 0.276 (n 232→232), pctl 70 → 47

Reading: percentiles move more than the CDF does (median 4.5 points, p90 14). On the benchmark most
games are entry-only, whose values did not change, so the cohort barely moved; these prod users are
fully analysed, so every game now reads the entry position instead of the position one move later.
Before, they were scored one ply off against a cohort read mostly at the right ply: the mismatch
CONTEXT names as the phase's reason. Opening "better" rates move most (median 9 points, user 209
rapid white 82 → 36). Prod percentiles change only when the persisted rows are recomputed after the
move and the CDF seed (UAT.md).

Owner question (2026-12-10): is user 28 an exception? No. Split of each percentile shift into
the user's value change (old CDF) and the CDF change (new value),
`temp/281-strict-entry-eval/spotcheck/pct_decompose.py`, 153 cells:

| | median abs | max abs | signed median |
|---|---:|---:|---:|
| value effect (percentile points) | 5.2 | 48.2 | −0.7 |
| CDF effect (percentile points) | 0.8 | 5.5 | +0.4 |
| value change (pp) | 1.1 | 10.8 | |

User 28 rapid: conversion 75.6% → 76.6% (n 250 → 244), 51 → 61 (+6.8 value, +3.0 CDF);
recovery 23.2% → 26.0% (n 198 → 196), 34 → 48 (+14.1 value, −0.3 CDF): 3rd and 11th of the
37 endgame-rate cells. The rates move by games changing bucket (entry eval read at the entry
position, not one move later); near the cohort median about 7 percentile points per pp of
conversion at 1800 rapid. A 1pp move is inside the binomial noise (SE about 2.7pp at n 244).
The owner approved AC-13 after this split.

### Browser UAT (2026-12-10)

No frontend change. The worktree backend on :8002 (cwd main checkout for `.env`,
`--lifespan off` so no drain or engine touched the dev DB) behind a worktree Vite on :5176
(proxy pointed at :8002, reverted after), dev user 2 (755 fully analysed games) through a
1-hour token minted with the app's JWT strategy into a served file that was deleted after the
page read it. Endgames Stats rendered completely (overall performance with entry eval +1.09,
conversion 69% / 33rd, parity 37% / 2nd, recovery 23% / 26th, time pressure, type breakdown);
Openings Stats rendered completely (came out worse 20% / 65th, better 41% / 96th, eval after
opening on every bookmarked, most-played and move-insight card). 52 requests 200; one 500,
`POST /api/insights/endgame`: pydantic-ai lacked `GOOGLE_API_KEY` in the :8002 process (the
payload had been built; environment of the UAT launch, not the phase). Console: only the
existing Recharts dev prop warnings.

### Deviations from CONTEXT (with reason)

- D-04 refined into D-16 (CONTEXT has it): per row, from the PGN, because lichess-eval games
  never get evals from the full pass.
- D-05 half-finished games: only the entry rows and the rows before them are cleared, not
  every row. Clearing every row would put games with Path-B results (counts, Maia stamps) on
  canary n's judged line until their next round; the next full round rewrites every row
  anyway. They are re-queued for the entry pass (`evals_completed_at` NULL) and stay in the
  full-pass queue.
- Lichess games our engine rewrote (benchmark homogenization: 93,540 selected lichess games
  hold our evals, not the PGN's) are skipped (`lichess_engine_rows`): D-16's PGN rule would
  read their post-move engine rows as entry rows.
- Lichess adjacent entries: the state a D-16 fix leaves for entries P and P+1 reads like both
  layouts, so `lichess_ambiguous` is skipped rather than cleared (clearing it would undo the
  fix on the second run). D-15's clear stays for engine games; there an old-layout shift that
  would leave such a state is cleared on the first run instead.
- Canary s (D-11) also requires row P+1 without a best move, so a full-pass round with a hole
  at P (legitimate) is not read as the old layout.
- New scope: the canonical builders changed, so the committed cohort CDFs
  (`scripts/gen_global_percentile_cdf.py`, AC-12) and the persisted prod user percentiles
  (prod leg, UAT.md) must be regenerated, not only the golden SQL hashes.
- Canary c (D-11 re-check): reads `game_flaws` of fully analysed engine games only, which the
  full pass rewrote post-move; the entry layout does not reach it. Nothing to change.

### Open after the merge, deferred, seeds

- `UAT.md`: all legs done 2026-12-10 (prod and dev moves, canary s 0 on both, CDF seed, percentile
  recompute, :8001 restart). Residue: 119 percentile rows of 52 users not refreshed (upsert-only Stage B).
  The stale CDF cell the upsert-only seed left (score_gap_conv, 2050, classical) was deleted on prod.
- Seeds: SEED-261210-r5f (reclassify flaws of the lichess games D-16 rewrote),
  SEED-261210-k2j (prod JIT thresholds), SEED-261210-w8n (drop the INCLUDE columns of
  `ix_gp_user_endgame_game`).
- Flag only, no seed: `lichess_stray_rows` (prod 145 rows without a `%eval` outside the
  entry rows and the rows before them, left alone by the move script; close review 4).
- D-13 studies: follow-up note in the inventory below (no reader import; their own
  two-convention rule can drop the entry-only branch after the prod move).

## AC-1 Inventory (D-09)

Grep commands (worktree root):

```
grep -rn -E "eval_cp|eval_mate" --include='*.py' app/ scripts/ bin/          # every eval touch, per file
grep -rn -E "middlegame_entry_(subquery|lateral)|opening_out_mg_entry|phase *(=|==) *1\b|_MIDDLEGAME_PHASE|entry_eval|span_min_ply|ENDGAME_PLY_THRESHOLD" \
     --include='*.py' --include='*.sql' --include='*.sh' app/ scripts/ bin/
grep -rn -E "(array_agg|first_value|DISTINCT ON|ROW_NUMBER|\.distinct\()" --include='*.py' --include='*.sql' app/ scripts/ bin/ | grep -i -E "eval|ply"
grep -rn -E "entry_ply|ENTRY_ROWS_CTE|CLASS_SPAN_CTE|span_gap_ctes|expected_score_sql|FIRST_ENDGAME_ENTRY_CTE" scripts/benchmarks/
grep -rln -E "from app\.(repositories\.(endgame_repository|stats_repository)|services\.(canonical_slice_sql|eval_entry))|from scripts\.benchmarks" scripts/
```

### Writers (store position P's eval on row P-1): CHANGED

| Site | Note |
|---|---|
| `app/services/eval_entry.py::_batch_update_entry_eval_rows` / `_apply_entry_eval_results` | the single entry write; both lanes go through it. The `endgame_class` predicate must go (row P-1 has a different class) |
| `app/services/eval_drain.py::_eval_drain_tick` (local drain) | calls `_apply_entry_eval_results`; covered by the change above |
| `app/routers/eval_remote.py::entry_submit_eval` | same; workers keep submitting by position ply, `/entry-lease` still ships position P's FEN. Docstrings ("no shift") change |

### Presence checks: CHANGED where they read rows

| Site | Status |
|---|---|
| `eval_entry.py::_collect_target_specs` (incl. lichess skip) | CHANGED: test row P-1; drop ply-0 targets (D-03) |
| `import_service.py::_collect_covered_game_ids` (Stage 5c) | CHANGED through `_collect_target_specs` |
| `_entry_claim_sql`, `_pick_pending_game_ids`, `_entry_lease_backlog_probe_sql`, entry-submit lease guard | NOT AFFECTED: they test the `evals_completed_at` stamp, not rows. So D-03's "never re-leased forever" already holds; the game is stamped whatever its targets |
| `eval_drain.py::_any_active_import_or_entry_ply_pending` | NOT AFFECTED (stamp) |

### Readers (eval of entry position Q = row Q-1): CHANGED

| Site | Note |
|---|---|
| `endgame_repository.py::query_endgame_entry_rows` | span entry + LEAD next-span entry |
| `endgame_repository.py::query_endgame_bucket_rows` | per-game first endgame row |
| `stats_repository.py::middlegame_entry_subquery`, `middlegame_entry_lateral` | + docstring "eval AFTER that move" |
| `canonical_slice_sql.py::per_user_cte_score_gap_bucket_tc` | span entry + LEAD |
| `canonical_slice_sql.py::per_user_cte_achievable_tc` | `entry_rows rn = 1` (not in the seed list) |
| `canonical_slice_sql.py::per_user_cte_conv_rate_tc`, `_parity_rate_tc`, `_recovery_rate_tc` | span entry (not in the seed list) |
| `canonical_slice_sql.py::_opening_out_classified_cte` (`opening_out_mg_entry`) | middlegame entry (not in the seed list); `_OPENING_OUT_BASELINE_CP_*` constants then need a refresh (AC-12) |
| `scripts/benchmarks/sql.py::ENTRY_ROWS_CTE`, `span_gap_ctes` | §3.1.3/§3.1.5/§3.2.2/§3.4.x |
| `scripts/benchmarks/entry_eval.py::baseline`, `per_user_color_with` | §2.1/§3.1.2 phase-entry baselines (EVAL_BASELINE_CP_WHITE) |
| `scripts/benchmarks/chapter3_4.py::_341_base_ctes` | `ep.ply = cs.entry_ply` (not in the seed list) |
| `scripts/benchmarks/chapter1.py::_eval_coverage` | coverage at first endgame ply; reads presence on the entry row (not in the seed list) |

Consumers of the changed readers (no own SQL, change through them): `endgame_service.py`,
`endgame_ranked_service.py::_entry_eval_pawns`, `insights_service.py` / `insights_llm.py`
(`entry_eval_pawns` tile and LLM payload), `openings_repository.py` / `openings_service.py`
(mg-entry expected score), `scripts/gen_global_percentile_cdf.py`, `scripts/gen_benchmarks.py`,
`scripts/opening_out_eval_source_report.py`.

### NOT AFFECTED (with reason)

| Site | Reason |
|---|---|
| `eval_apply.py` full pass (`_apply_full_eval_results`, `_classify_engine_row`) | already post-move; since Phase 271 a row with an eval and no best move at k+1 is a hole, so a row P-1 entry value is re-searched and replaced (AC-8 pins it) |
| `canonical_slice_sql.py::_endgame_entry_clocks_cte`, `benchmarks/chapter3_3.py`, `sql.py::FIRST_ENDGAME_ENTRY_CTE`, `clock_routing_case` | clocks at entry / entry+1, no eval |
| `bin/health_canaries.sql` canary c | reads `game_flaws` plies of fully analysed non-lichess games only; their layout does not change. Re-checked after the move per D-11 |
| `library_service.py::_derive_phase_transitions` | phase-marker plies only, no eval |
| `scripts/benchmarks/chapter5.py` (`gf.phase = 1`) | `game_flaws` phase filter, no entry eval |
| `scripts/benchmark_lane.py` + `benchmark_lichess_eval_snapshot` | study snapshot of lichess-arm rows; nothing restores from it |
| flaw/train/library/tactic/blunder-check/accuracy readers (`flaws_service`, `train_pool`, `library_repository`, `forcing_line_gate`, `blunder_check_*`, `accuracy_acpl`, ...) | read whole-game post-move rows of analysed games (coverage gate 90%), never an entry-only game's entry row |
| repair scripts (`repair_lease_skips.py`, `repair_short_lines.py`, `opening_cache_repair.py`, `retag_flaws.py`, `archive/*`) | full-pass data, finished runs |

### D-13 studies (own two-convention rule, do not import changed readers): follow-up note only

`scripts/two_pawns_up/gen_report_v2.py`, `prod_selection_bias.py` (own `MIN(ply) FILTER (phase > 0)`
entry SQL); `scripts/engine_disagreement_study/sample_gate0_positions.py`, `seed153_scan_sample.py`
(import only `_snapshot_boards`, unchanged). After the move their per-row rule can drop the
entry-only branch.

### Tests to update

`tests/services/test_eval_drain.py`, `tests/test_eval_worker_endpoints.py`,
`tests/services/test_import_service.py`, `tests/test_endgame_repository.py`,
`tests/test_openings_time_series.py`, `tests/services/test_canonical_slice_sql.py`,
`tests/services/test_canonical_slice_per_user_vs_benchmark_parity.py`,
`tests/services/test_opening_out_rates_parity.py`, `tests/test_eval_pipeline_ground_truth.py`
(+ possibly `test_remote_eval_worker.py`, `test_eval_remote_schema_bounds.py`, sentry/heartbeat
tests that drive entry-submit).

## AC-11 D-04 count (prod, 2026-12-09)

Script: `temp/281-strict-entry-eval/ac11_lichess_entry_filled.py --db prod --sample 10000`
(random 10,000 of 117,639 lichess-eval games, PGN parsed, entry plies derived by
`_collect_target_specs`; a non-NULL entry row P whose move P has no `%eval` can only be the
entry pass).

```
games: 10000
d04_games: 81                                  (0.81%)
d04_rows_middlegame_entry: 5     d04_rows_endgame_span_entry: 76
d04_rows_counted_middlegame_entry: 5   d04_rows_counted_endgame_span_entry: 7
d04_rows_on_last_move: 44
new_layout_fill_*: 81 (entries whose row P-1 is NULL; the new entry pass would fill these)
games_with_any_nonpgn_eval_row: 90 / nonpgn_eval_rows: 111  (30 rows in ~9 games are not entry rows)
```

Split of the 81 D-04 rows by row P-1:

```
d04_rows_prev_filled_clear: 75   (row P-1 holds lichess's eval of P: row P is a duplicate)
d04_rows_prev_null_shift: 6      (lichess left P-1 empty too: row P's value belongs on P-1)
new_layout_fill_at_final_position: 80 of 81 (last move without %eval; new entry pass fills row P-1)
```

Extrapolated: about 950 prod games, about 950 rows. DATA-GAPS entry to register.

### Finding that changes D-04's premise

D-04 says the cleared row P is then filled by "the existing hole handling". It is not: in
lichess-eval games the full pass writes best moves only and never an eval
(`eval_apply.py::_apply_full_eval_results`, `is_lichess_eval_game` branch). A cleared row P
stays NULL for good, like any other lichess `%eval` gap. The flaws classified from the wrong
value (move P drop about 0, move P+1 measured from position P) stay until the game is
re-classified.
