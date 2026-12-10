# Phase 281: legs that stay open after the merge

## Results (2026-12-10, owner's go): all legs done

| Step | Result |
|---|---|
| 1 deploy | Release PR #551, `7e2f8ce08` on `production`; new backend container started 15:52:23 UTC, site 200 |
| 2 `DEPLOY` | `2026-12-10T15:53:00+00:00` (container start, rounded to the later side) |
| 3 dry run | 15:53 UTC: shift 32,414; lichess_fixed 950; lichess_ambiguous_old 14; lichess_mixed 1; lichess_clean 118,743; lichess_engine_rows 4; stray 145; half_finished 14; undecidable 0. Lichess buckets identical to 13:01; shift is 898 lower because the full pass finished 1,517 engine games since 13:01 (out of scope) while 678 were imported |
| 4 real run | 16:01 to 16:42 UTC: 33,156 games, 129,638 rows written, 0 changed under the lock; shift 32,191, lichess_fixed 950, ambiguous_old 14, mixed 1; 17 games re-queued, all 17 re-stamped by the new code by 16:33 |
| 4 second run | 16:42 to 16:50 UTC: already_new 32,227, lichess_ambiguous 2 (re-stamped after `DEPLOY`, skipped), 0 old-layout rows. It wrote 17 rows in 4 games imported at 16:47 that the full pass was in the middle of (D-05 by design); their entry rows were back in the new layout within seconds |
| 5 canary s | prod 0 of 32,644 |
| 6 DATA-GAPS | #29 and #30 set to done |
| 7 CDF seed | 147,609 upserted, 0 errors; spot rows equal `app/data/cohort_cdf.tsv`. One stale cell was left by the upsert-only seed: (score_gap_conv, 2050, classical), suppressed in the new CDF (96 users, floor 100); its 99 rows deleted on prod 2026-12-10 (owner's go, backup and script in `temp/281-strict-entry-eval/cdf-cleanup/`), table now equal to the file (147,609 rows, 1,491 cells) |
| 8 percentiles | 741 users in 22 min, 0 errors. User 28 rapid: conversion 61.2, recovery 47.6, parity 3.8, white "came out better" 69.4 (as approved). 119 rows of 52 users (87 entry-eval) not refreshed: the pre-existing upsert-never-deletes caveat |
| 9 dev :8000 | `--reload` from the main checkout picked up the merge at 15:14 UTC |
| 10 dev move | first run 1,918 games, 4,071 rows (1,916 half-finished the old code refilled, 2 ambiguous_old); second run 0 rows; canary s 0 of 148,033 |
| 11 :8001 | restarted with `bin/run_benchmark_backend.sh` from the main checkout, Maia loaded |

Reports: `temp/entry-eval-move/` (prod), `temp/281-strict-entry-eval/move/` (dev, second prod run log,
percentile backfill log), `temp/281-strict-entry-eval/deploy/deploy.log`.

## The plan as written before the run

The prod legs need the owner's go and run in this order, the move as soon as possible after
the deploy. Between the deploy and the move, the new readers look at row Q-1 of about 32k
entry-only prod games whose eval still sits on row Q. Those games read a NULL entry eval: they
drop out of the entry-eval metrics, and nothing shows a wrong number. The move takes minutes
(prod dry run: 150,970 games, 128,775 rows planned).

Operator commands run from the main checkout (credentials), through the prod tunnel
(`bin/prod_db_tunnel.sh`). The move script uses two connections.

## AC-15 prod: deploy, move, canary

1. Release PR `main → production` and `bin/deploy.sh` (`/deploy`), owner's go.
2. Note the moment the deploy put the new code live, as UTC with offset (`DEPLOY`, e.g.
   `2026-12-11T09:00:00+00:00`; take it from the deploy log; if in doubt, take the later
   side: a game the new code stamped before it is only cleared and recomputed, while an
   old-code stamp after it would be skipped and keep the old layout). Every run below passes `--old-code-until $DEPLOY`: lichess games
   with adjacent entries whose entry stamp predates it are the old layout
   (`lichess_ambiguous_old`, cleared and re-queued; 14 on 2026-12-10), and without the
   flag they are skipped and keep it.
3. Dry run and compare with the 2026-12-10 13:01 UTC dry run (shift 33,312; lichess_fixed
   950, 2 of them re-queued; lichess_ambiguous_old 14; lichess_mixed 1; lichess_clean 118,743;
   lichess_engine_rows 4; lichess_stray_rows 145 rows, left alone; half_finished 29;
   undecidable 0). New games add to `shift` and `already_new`. `half_finished` are games the
   full pass is in the middle of (the 29: imported 12:30 to 12:40 UTC, 59% of rows
   evaluated), cleared at the entry rows and re-queued by design (D-05); a large number, or
   `undecidable` above 0, is a finding:
   `uv run python scripts/move_entry_eval_rows.py --db prod --dry-run --old-code-until $DEPLOY`
4. Real run, then a second run that must read **0 rows planned, 0 written**:
   `uv run python scripts/move_entry_eval_rows.py --db prod --old-code-until $DEPLOY` (twice;
   the re-queued lichess games are re-stamped by the entry pass after `DEPLOY`, so the
   second run skips them; if one is still waiting for the entry pass it reads
   `lichess_clean`). Keep
   `temp/entry-eval-move/report-prod-*`, `d16-lichess-games-prod.txt` (the lichess games
   written, input for the D-16 flaw seed) and `requeued-games-prod.txt`.
5. Canary s on prod reads **0** (`bin/health_check.sh`, the s line). A non-zero reading
   right after the move is a finding to explain first.
6. DATA-GAPS #29 and #30: State to done on prod, with the run numbers.

## Prod percentiles (AC-12 follow-through)

Order matters (runbook "cohort CDF" section): the seed first, then the recompute.

7. Seed the regenerated cohort CDF into prod's `benchmark_cohort_cdf`:
   `ssh flawchess "cd /opt/flawchess && docker compose exec backend /app/.venv/bin/python -m scripts.seed_cohort_cdf"`
8. Recompute every user's persisted percentiles (nothing else re-triggers Stage B for users
   who do not import): `uv run python -m scripts.archive.backfill_user_percentiles --target prod`.
   Spot-check user 28 afterwards against `temp/281-strict-entry-eval/spotcheck/pct_recompute.md`
   (rapid conversion about 61, recovery about 48, parity about 4, white "came out better" about 69;
   small differences come from games imported since 2026-12-10).
   Known, pre-existing: Stage B upserts and never deletes, so a user whose game count for a
   metric fell below the 30-game floor through reclassification keeps the old row. Count
   them once after the backfill if it matters (rows with `computed_at` older than the run).

## AC-14 dev leg and the local backends

9. After the merge, restart the dev backend :8000 on `main` (the main checkout, shared with
   Phase 273: coordinate). Until then it runs the old code against the moved dev DB and its
   entry drain writes the old layout into re-queued games.
10. Run the move script on dev twice (`--db dev`); the second run reads 0. Canary s on dev
   reads 0.
11. Restart the benchmark lane :8001 with the normal launcher from the main checkout
    (`bin/run_benchmark_backend.sh`); today it runs the worktree's code from a scratchpad copy
    of the launcher, and the worktree goes away with the merge.
