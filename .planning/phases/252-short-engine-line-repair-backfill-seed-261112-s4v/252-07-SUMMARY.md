---
phase: 252-short-engine-line-repair-backfill-seed-261112-s4v
plan: 07
status: done (2026-12-02)
---

# Plan 252-07 Summary: prod re-walk, benchmark line repair, prod retag

Tasks 1 and 2 were run before this summary existed (the prod feed pilot, and the benchmark line
repair at the owner's request 2026-11-14 to 2026-11-16, see 252-06-SUMMARY.md and
`reports/line-repair/repair-benchmark-lane-full-20261116T0246Z.md`). This summary records Task 3.

## Task 3: prod re-walk drained, then the prod retag (D-14)

**Short-line feed** (`reports/line-repair/feed-prod-all-full-20261201T0430Z.md`):
EXIT_FEED_FULL_RELAUNCH=0, stopped because drained, 0 in flight. Work list 1,056,391 games;
899,825 games re-walked; 2,220,055 missed and 1,801,808 allowed lines NULLed and rebuilt over
294 h (3,059 games/h, 13,673 lines/h, import pauses included); eval_changed 0; NULL window p50
0.10 h, p95 0.71 h, max 25.07 h. Gates PASS.

**Node-0 pass** (plan 10 Task 2, D-16) drained before the retag so one retag covers both:
see 252-10-SUMMARY.md.

**Prod retag** (`reports/retag/retag-2026-12-02-prod.md`): launched 2026-12-02 06:23Z from this
box over the tunnel, `--workers 6 --throttle-ms 50`, no import running; EXIT_RETAG=0 at 13:44Z
(7 h 21 min). 8,173,245 flaws examined, 340,479 rows changed, no page retried.

- Allowed tags suppressed: 14,138 / 1,157,506 (1.2%); missed tags suppressed: 35,867 / 500,713
  (7.2%). Largest missed-side suppressions: PROMOTION 42.6%, UNDER_PROMOTION 25.2%, DEFLECTION
  24.1%, DOUBLE_CHECK 23.1%, DISCOVERED_CHECK 21.4%, SKEWER 15.9%, ATTRACTION 13.2%; mate motifs
  essentially unchanged. The missed side moves most because the truncated 1-2 ply lines were
  missed lines that the forcing-line gate could not check.
- The table counts removals only; the rest of the 340,479 changed rows are new tags and motif or
  depth shifts.

**Sanity (prod MCP, read-only, 2026-12-02 after the retag):**

- 1-element `missed_pv_lines` share, 1% `TABLESAMPLE SYSTEM REPEATABLE (252)` of non-guest
  analysed flaws: 430 / 81,297 = 0.53% (pre-repair about 15.8%). Allowed side: 1,241 / 81,297.
- Non-guest analysed games with `blobs_completed_at` NULL: 0.

## Deviations, with reasons

- **Node-0 pass inserted before the retag** (D-16, added 2026-11-22): plan 10 Task 1 had not
  been built when the short-line feed drained; it was built, reviewed and run first.
- **Retag hardened before the run** (commit 9f05b22d8): the owner's home public IP rotated three
  times on 2026-12-01, killing the plain `ssh -fN` tunnel and stopping the node-0 feeder twice. The
  retag got a bounded per-page retry on connection errors (counters restored, Sentry on the last
  attempt only) and an `idle_in_transaction_session_timeout` of 180 s; it ran over
  `temp/line-repair/tunnel_keepalive.sh`. Independent review and mutation checks in the commit.
- **Not done here:** the prod retag report's motif deltas are not owner-spot-checked yet.
  CLAUDE.md asks for an owner sample of judgement outputs before the phase merges; that belongs to
  the phase close.

## Learned

- Plain `ssh -fN` tunnels are not fit for multi-hour runs from this box; use the keepalive loop
  and a supervisor (memory: project-home-ip-rotation-kills-tunnel).
- Prod imports pause the tier-4 lane for 4-9 h at a time; a feed's wall time is dominated by them.
