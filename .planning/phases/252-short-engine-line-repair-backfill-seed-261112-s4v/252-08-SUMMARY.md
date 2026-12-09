---
phase: 252-short-engine-line-repair-backfill-seed-261112-s4v
plan: 08
status: done (2026-12-08)
updated: 2026-12-09
---

# Plan 252-08 Summary: benchmark lane re-walk and retag

## Task 1: :8001 on the new code, benchmark feed pilot (done)

:8001 checks (2026-12-01, owner restarted it with `bin/run_benchmark_backend.sh`):

- uvicorn pid 2571323, cwd `/home/aimfeld/Projects/Games/flawchess` on `main` at e454c06e7, which
  contains the Phase 252 code (3de671271) and the node-0 drain fix 2f43ec19a;
  `_tier4_blob_drain_tick` present in `app/services/eval_drain.py`.
- Environment: EVAL_AUTO_DRAIN_ENABLED, BEST_MOVE_BACKFILL_ENABLED,
  BENCHMARK_SELECTION_GATE_ENABLED, BENCHMARK_HOMOGENIZE_EVAL_SOURCE all true,
  STOCKFISH_POOL_SIZE=1, DATABASE_URL on 5433/flawchess_benchmark.
- Maia: startup log line `maia_engine: Maia ONNX session loaded — inference enabled` (owner
  pasted the log).
- Fallback workers seen in the benchmark `worker_heartbeats`: ai-slim, amalie-pc, amalie-nb
  (schema version 3).

Deviations, with the owner's decisions:

- **D-09 order relaxed** (owner, 2026-12-01): the benchmark feed starts alongside the prod node-0
  pass instead of after the prod retag. Workers fall back to :8001 only when prod has no work,
  so the benchmark feed uses prod's idle gaps and does not slow the prod pass.
- **Stale pilot state archived** (owner, 2026-12-01): the Nov-16 pilot (442 games fed, stopped
  after 8 minutes, :8001 then down for 15 days) tripped the weeks gate on relaunch:
  `reports/line-repair/feed-benchmark-lane-pilot-20261201T0625Z.md`, 1,906 lines drained over
  360.6 h since the first feed, projected 652.8 weeks, eval_changed 0. The rate spans the idle
  gap, not the fleet. `benchmark-lane-feed-state.json` was renamed to
  `benchmark-lane-feed-state.stale-20261116.json` and the pilot relaunched at 06:27Z with a
  fresh clock. 424 of the old 442 games had already drained after the restart; the 18 still
  pending drain on their own and drop out of the fingerprint check.

- **Second pilot stopped on real capacity** (2026-12-01 12:27Z,
  `reports/line-repair/feed-benchmark-lane-pilot-20261201T1227Z.md`): 435 games / 2,083 lines fed,
  7 drained in 6 h, projected 372.6 weeks, eval_changed 0. Cause: the prod node-0 pass kept prod's
  queue full, so the fleet never fell back to :8001 and only its pool-size-1 tick drained. The
  "idle gaps" premise behind relaxing D-09 does not hold while a prod pass runs. Owner's decision:
  resume after the prod node-0 pass drains, archiving this pilot state again (its clock would
  include the wait) and relaunching pilot + full fresh, running during the engine-free prod retag.

- **Third launch** (2026-12-02 06:24Z, after the prod node-0 pass drained): pilot state archived
  as `benchmark-lane-feed-state.stale-20261201.json` (428 fed games, 290 still pending, left to
  drain untracked) and pilot + full relaunched. :8001 had been restarted by the owner about
  2026-12-01 20:07Z (pid 3481447): same checkout on main with 2f43ec19a, same five flags,
  benchmark DATABASE_URL; owner confirmed the startup line `maia_engine: Maia ONNX session
  loaded — inference enabled`.

- **Pilot passed** (`reports/line-repair/feed-benchmark-lane-pilot-20261202T0812Z.md`):
  EXIT_BFEED_PILOT=0, 407 games / 1,868 lines fed and drained in 1.8 h (226 games/h,
  1,037 lines/h), eval_changed 0, projected 1.06 weeks. The full lane feed started on the
  pilot's exit 0. Capacity is the three home-LAN fallback workers plus :8001's own tick.

## Task 2: full benchmark feed, then the benchmark retag (done)

- **Full feed drained** 2026-12-08 16:55 UTC, EXIT_BFEED_FULL=0
  (`reports/line-repair/feed-benchmark-lane-full-20261208T1655Z.md`): 124,823 games fed and completed, 0
  pending; lines NULLed 321,923 missed + 252,648 allowed; 157 eval or flaw-set changes (share 0.00126, gate
  0.005); 808 games/h over 154.5 h; NULL window p50 0.13 h, p95 0.63 h. Gates PASS. The rate is about 3.5x the
  pilot's because the prod passes had finished and the fleet fell back to :8001.
- **Benchmark retag** 2026-12-07 19:49 to 21:37 UTC (`retag_flaws.py`, all users, margin 0.35, from `main` after
  `1dcb752ef`): 5,638,552 flaws examined, 105,329 changed
  (`temp/lease-repair/retag-2026-12-07-benchmark.md`). **Deviation:** it ran right after the SEED-261202-k8r
  benchmark repair (DATA-GAPS #20), before this feed drained and before plan 10 Task 3, not after both as D-14
  orders. It stands because the node-0 pass then selected 0 lines (plan 10 Task 3) and tier 4 tags each line
  it rebuilds when it writes the blob, so lines the feed finished after the retag were tagged on write. The
  retag also delivers the truncated-mate depth fix (DATA-GAPS #21) and the forced-mate row fix (#19) on the
  benchmark.
