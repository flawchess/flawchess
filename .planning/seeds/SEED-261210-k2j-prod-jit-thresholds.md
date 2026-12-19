---
id: SEED-261210-k2j
status: dormant
planted: 2026-12-10
planted_during: Phase 281 AC-10 (query cost on the heaviest prod user)
trigger_when: any time; a short measurement task, owner decides on the setting
scope: measurement plus one Postgres setting on prod (`jit`, or `jit_above_cost` / `jit_inline_above_cost` / `jit_optimize_above_cost`), via the prod Postgres config documented in docs/production-runbook.md
---

# SEED-261210-k2j: Raise or switch off Postgres JIT on prod

Phase 281's EXPLAIN ANALYZE runs (user 95, interleaved) showed JIT adding 180 to 550 ms to
every endgame and middlegame-entry query, before and after the phase. The opening time-series
query went from 528 to 724 ms only because its new plan crosses `jit_optimize_above_cost`
(500k): execution without JIT fell from 622 to 418 ms, JIT went from 22 to 305 ms.

These are OLTP-sized queries on one user's rows; JIT compile time rarely pays off there.
Measure the heaviest endpoints with `SET jit = off` in a session (script:
`temp/281-strict-entry-eval/ac10_explain.py`, gitignored, copied to the main checkout's `temp/` at the Phase 281 close),
then decide between `jit = off` and higher thresholds.

## Evidence (prod, 2026-12-19, `pg_stat_statements` since 2026-07-28)

JIT settings are at the Postgres defaults. JIT is about 1% of all execution time, but it sits in the
per-user stats queries (`canonical_slice_sql`): the most frequent heavy one (6,166 calls, 585 ms mean)
spends 175 ms per call, 30%, on JIT; the next three 17 to 39%. Not shown by this: how much slower
those queries execute without JIT (the AC-10 runs above measured faster, for one query). The setting goes into the db
`command:` of `docker-compose.yml` and needs a Postgres restart if deployed that way.
