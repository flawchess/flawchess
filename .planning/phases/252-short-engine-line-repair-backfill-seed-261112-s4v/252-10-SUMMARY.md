---
phase: 252-short-engine-line-repair-backfill-seed-261112-s4v
plan: 10
status: done (2026-12-09; Task 3 found nothing to repair)
updated: 2026-12-09
---

# Plan 252-10 Summary: the D-16 node-0 pass

## Task 1: `feed --pass node0` (done, 2026-12-01)

Plan 10 Task 1 had not been executed when the prod short-line feed drained on 2026-12-01
(`--pass` was missing from the CLI); it was built then, in the orchestrator session.

What shipped in `scripts/repair_short_lines.py`:

- `--pass {short,node0}` on `feed` and `status` (default `short`), threaded through `FeedOptions`,
  `feed_window`, the dry run, the report and Sentry context.
- Selection in SQL: node-0 ply <= `DEDUP_MAX_PLY` (missed = flaw ply, allowed = flaw ply + 1), a
  non-empty blob array, node 0 with `b` or `bm` set and neither `s` nor `sm`, non-guest games
  with `full_evals_completed_at` (the `_REWALK_ELIGIBLE_JOINS`).
- Filter in Python, `_node0_rebuildable`, mirroring `_build_flaw_blob_lease_positions`:
  at least `NODE0_MIN_LEGAL_MOVES` (2) legal moves at node 0, a following ply (the lease has no
  board for the final position) and a pv walk of at least `NODE0_MIN_WALK_NODES` (2) nodes.
- NULL by explicit `(user_id, game_id, ply)` keys per line column, predicate re-checked in the
  UPDATE, under the same per-game advisory locks and single transaction as the short pass.
- Own state: `<db>-<scope>-worklist-node0.json` (frozen fresh at the first run, not fenced by
  the repair cursor) and `<db>-<scope>-feed-state-node0.json`. Reports are named
  `feed-<db>-<scope>-node0-<dryrun|pilot|full>-<stamp>.md`.

Deviations from the plan text, with reasons:

- Report names carry the mode after `node0` (pilot and full runs would otherwise collide).
- The two extra lease-mirroring checks (final position, pv walk) were not in the plan. The
  independent review found that the lease writes a `[]` sentinel for those lines, so feeding
  them would replace a real blob with `[]`.

Evidence:

- `uv run pytest tests/scripts/test_repair_short_lines.py -q -n auto`: 66 passed (10 node0 tests,
  every pre-existing feed test unchanged and passing).
- Full pre-merge gate before the review fixes: GATE_EXIT=0 (7123 backend, 7173 frontend tests).
  After the review fixes: ruff format/check, ty and `tests/scripts/` (912 passed) green.
- Mutation checks (each guard removed, the named test failed, file restored byte-identical):
  - legal-move filter: `test_node0_feeds_the_gap_line_and_never_a_single_legal_move_node` (+3)
  - flaw-ply key match in the UPDATE: `test_node0_nulls_only_the_kept_flaw_of_a_column_in_a_two_flaw_game`
  - predicate re-check in the UPDATE: `test_node0_update_rechecks_the_predicate_after_the_selection`
  - final-position check and pv-walk check: `test_node0_never_feeds_a_line_the_lease_would_rebuild_as_an_empty_sentinel`
- Independent review (fresh subagent, named claims): claims 1-5 hold (short pass unchanged,
  selection semantics incl. PG JSON operators on odd shapes, keyed idempotent UPDATE, own state,
  stamp cleared only for fed games under locks). Its two test gaps and the sentinel guard were
  fixed as above. Its operational note for Task 2: check the pilot's `lines NULLed`, since the
  newest 1% of games mostly postdate the 261122-l3u fix and may feed almost nothing.

Prod size before the pass (read-only MCP, 2026-12-01, before the Python filter): 73,551 missed
and 60,141 allowed node-0 gap lines (4.5% and 4.0% of opening lines), 59,577 games.

## Task 2: prod node-0 pass (done 2026-12-02)

- Dry run (`reports/line-repair/feed-prod-all-node0-dryrun-20261201T0621Z.md`): work list
  1,116,101 games; 73,534 missed and 58,015 allowed lines in 57,745 games (the Python filter
  dropped 2,143 of the SQL upper bound, 1.6%). About 4.2% of opening lines, under the ~10% hold.
- Pilot (`reports/line-repair/feed-prod-all-node0-pilot-20261201T0630Z.md`): EXIT 0, newest
  11,162 games, 688 games / 1,568 lines fed and drained in 8.5 min (4,888 games/h, 11,140
  lines/h), NULL window p50 0.04 h, max 0.14 h, eval_changed 0, projected 0.083 weeks.
- Pilot-slice check (prod MCP, newest 11,162 analysed non-guest games): 1 of 17,878 missed and
  24 of 16,443 allowed opening lines still lack a node-0 second move (0.07%, the filtered
  single-move / unrebuildable floor); 0 lines left NULL.
- Full pass launched automatically on the pilot's exit 0 (`temp/line-repair/feed-prod-node0.log`).
- Full pass stopped 2026-12-01 13:59Z with EXIT 3 (`failed_batches`, ConnectionRefusedError):
  the local SSH tunnel died. Prod itself was up (no reboot since 2026-11-21). The cursor had
  been at 433,562 (57,060 of ~131,500 lines drained) since about 12:28 because new imports
  (user 1670: 6,123 games, user 1671: 2,234) held tier 4 from about 10:00. Report:
  `reports/line-repair/feed-prod-all-node0-full-20261201T1359Z.md`, eval_changed 0. Tunnel
  reopened with `bin/prod_db_tunnel.sh` and the full pass relaunched from its state at 14:01Z.
- It stopped the same way at 14:29Z (`reports/line-repair/feed-prod-all-node0-full-20261201T1429Z.md`).
  Cause: the owner's home public IP rotated (.87 -> .182 -> .10), which silently kills a plain
  `ssh -fN` tunnel. Relaunched at 14:31Z under `temp/line-repair/tunnel_keepalive.sh` (ssh -N
  with keepalives in a reconnect loop) and `temp/line-repair/feed_supervisor.sh` (relaunch from
  state after a failed DB step, max 30, never after a gate trip). A forced tunnel kill at
  14:31:33Z reconnected in 5 s, and the idle feeder's next poll succeeded via `pool_pre_ping`.

Preconditions met 2026-12-01: short-line feed EXIT 0 with 0 in flight
(`reports/line-repair/feed-prod-all-full-20261201T0430Z.md`); server HEAD = origin/production =
4721fb640; the 2f43ec19a `eval_drain.py` change reverse-applies cleanly to origin/production
(squash releases, so `merge-base --is-ancestor` cannot show it).

- **Drained 2026-12-02 06:21Z** (`reports/line-repair/feed-prod-all-node0-full-20261202T0621Z.md`):
  EXIT_FEED_NODE0=0 (`grep -c '^EXIT_FEED_NODE0=0' temp/line-repair/feed-prod-node0.log` = 1),
  `status --db prod --pass node0`: 0 in flight. 131,549 lines (73,534 missed, 58,015 allowed) in
  57,745 games, exactly the dry-run selection; eval_changed 0; NULL window p50 0.04 h, p95 0.29 h,
  max 17.7 h (import waits). One supervised restart after a tunnel drop (15:03Z).
- **Before/after node-0 gap share** (prod MCP, non-guest analysed games, node-0 ply <= 20):
  missed 73,551 / 1.65M (4.5%) -> 18 / 1,654,008 (0.001%); allowed 60,141 / 1.51M (4.0%) ->
  2,133 / 1,516,877 (0.14%); 0 opening lines left NULL. The remainder is the filtered floor
  (single-legal-move nodes, mostly the reply to a check on the allowed side, and lines the lease
  cannot extend).
- Prod retag (plan 07 Task 3 step 2) launched 2026-12-02 06:23Z.

## Task 3: benchmark lane node-0 pass (done 2026-12-09: nothing to repair)

- Precondition: plan 08's full benchmark feed exited 0 on 2026-12-08 16:55 UTC with 0 pending
  (`reports/line-repair/feed-benchmark-lane-full-20261208T1655Z.md`); the :8001 backend ran from the main checkout,
  which contains `2f43ec19a`.
- Dry run `feed --db benchmark --scope lane --pass node0 --dry-run` (2026-12-09 18:17Z, 65 s): 146,219 games in the
  work list, 0 missed and 0 allowed lines selected
  (`reports/line-repair/feed-benchmark-lane-node0-dryrun-20261209T1818Z.md`). Zero is the expected result: the
  benchmark re-walk started 2026-12-02, after the D-16 fix was live, so every re-walked line got its node-0 second
  move. Per step 1, no pilot or full pass ran.
- Step 3 (benchmark retag): the full retag already ran 2026-12-07 from `main` (5,638,552 flaws, 105,329 changed);
  with an empty node-0 pass it stands, and lines the re-walk finished after it were tagged by tier 4 on write.
