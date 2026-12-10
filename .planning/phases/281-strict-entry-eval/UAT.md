# Phase 281: legs that stay open after the merge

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
