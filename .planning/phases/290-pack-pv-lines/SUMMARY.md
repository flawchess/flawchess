# Phase 290 Summary: Pack the pv lines

Built on 2026-12-27 on `phase/290-pack-pv-lines`. Decisions D-01 to D-15 and criteria AC-1 to AC-13 in
`CONTEXT.md`. Released the same day in #596: 6 min 54 s of downtime, prod's DB went from 44 GB to 27 GB. Open
legs: `UAT.md`.

## What shipped

- **The format:** `game_flaws.allowed_pv_lines` / `missed_pv_lines` are `smallint[]`, three values per
  node. `app/core/pv_lines.py` packs and unpacks, `PackedPvLines` (`app/models/pv_lines_type.py`) does it
  on every ORM read and write, so Python code still sees `PvNode` dicts and SQL NULL still means "not
  computed yet".
- **The migration** `d3a7c5e9f1b2`: one step, counts before and after, a way back, and
  `ix_game_flaws_blob_backfill` is gone.
- **Train's SQL predicates**, the raw-SQL writers, the submit bounds, `bin/health_canaries.sql` (reads both
  formats) and all scripts that touch the lines.
- **`scripts/check_pv_line_packing.py`:** the full check before the release (P1).
- **Maintenance notice** (D-15): `frontend/src/lib/apiOutage.ts` and `ApiOutageNotice.tsx`.
- **`.github/workflows/deploy.yml`** waits up to 20 minutes for the health check.

No new column, so no new data canary; the existing lines were ported.

## Acceptance criteria

"Old" is `main` at `daf4f996c` on JSONB, "new" is this branch on the packed copy of the same data: dev
plus 214 benchmark users, 437,187 flaws, 238,758 of them with lines. Scripts and logs: `temp/290/`.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| AC-1 | Every prod line survives | met | Prod, 2026-12-27: 9,356,967 of 9,356,967 flaws, 18,702,386 lines, 0 different, 376 s (`p1_prod.log`). Rehearsed with the same script on the 9.6 M-row lab table: all 9,626,440 flaws read, 19,252,880 lines, 0 different, 309 s with 3 connections. |
| AC-2 | Codec | met | `tests/test_pv_lines_packing.py`; 563,418 prod lines (3% sample, 75,471 with a mate, 1,236 with mate 0, 7,378 with a promotion, 200 empty): 0 different in Python, in SQL, and between the two (`ac2.py`). |
| AC-3 | Same tactic tags | met | 238,758 flaws through the retag kernel, 60,310 with a tag: output files identical (`ac34.py`). |
| AC-4 | Same Train candidates | met | 233 users: 35,724 pool rows with their lines, 14,021 due items, the pending counts and 30,983 foreign candidates identical (`ac34.py`). Also 2,557 API answers (reveal, tactic lines, flaws, tactic comparison, archive, current session, progress), byte-identical (`api_diff.py`). |
| AC-5 | Speed | met | Three interleaved rounds: node-0 filter over all flaws 1,326 to 1,396 ms old, 726 to 756 ms new; own pool of user 28 215 to 221 ms old, 128 to 136 ms new. Decode 7.2 to 7.8 us a line against 7.9 to 9.0 for `json.loads`, encode 3.4 to 3.6 against 5.7 to 6.0. |
| AC-6 | Conversion at full size | met | The migration on the 9,626,440-row lab table, twice: 351 s and 358 s in total, both on a machine busy with other work (the ALTER alone took 210 s on a quieter one), WAL 3,065 MB, at most 3.2 GB more disk, all other columns unchanged (same row hash). `full_rehearsal*.log` |
| AC-7 | A failed conversion changes nothing | met | 206,066 rows, `b82ccfd602d7` pending in the same run: with a planted score of 25,000 the migration raises, killed halfway it rolls back; both times old head, old type, all indexes, no leftover functions, 0 rows different (`small_up.sh`). At full size: 5 s after the start of the ALTER the client was killed with `kill -9`, the statement and its lock were gone at once. Also `test_migration_rolls_back_when_the_counts_change`. |
| AC-8 | Rollback | met | Same table: upgrade, three writes with the new code, downgrade: definition identical to the old one, only the three written rows differ and read as normal JSONB; `test_migration_converts_the_rows_and_back`. Full size: 9 min 41 s, all of it under the lock. |
| AC-9 | Workers unchanged | met | No diff in `scripts/remote_eval_worker.py`; `tests/test_eval_worker_endpoints.py`; bounds in `tests/test_eval_remote_schema_bounds.py`. Prod's stored evals lie within ±10,000 (6.5 M opening cache rows, 182,311 positions), the new limit is 19,999. |
| AC-10 | Canaries | met | `test_flaw_line_canaries_read_both_storage_formats`; health check on prod after the release: exit 0, no WARN, NULL and empty line counts at 0 of 50,110 (engine) and 3 of 4,384 (lichess evals) (`p4_health.log`). |
| AC-11 | Size | met | Prod before: heap 18 GB, indexes 2,078 MB, DB 44 GB. Prod after: heap 2,497 MB, indexes 701 MB, DB 27 GB. Lab after: heap 2,473 MB, indexes 719 MB, DB 13 GB smaller. |
| AC-12 | Blob index unused | met | Release day: 698,460,916,762 scans, last one 2026-12-09 21:32 UTC, same as at the start of the phase; one more at 22:35 UTC was my own count of NULL lines. |
| AC-13 | Downtime notice | met | `apiOutage.test.ts`, `ApiOutageNotice.test.tsx`, `TrainStartScreen.test.tsx`; headless Chrome at 375x647, 933x617 and 1280x800 (`notice_uat.mjs`): shows after 27 s, on a running page and on a fresh load, gone at most 3 s after the backend is back, data loaded, no page reload, still logged in; a short restart shows nothing. With 502, 521 and 502 again a running bot game keeps its moves and goes on, `/` waits and then opens the library, and the notice closes above an open menu without closing it (`notice_uat2.mjs`, `notice_uat3.mjs`). The build before the fixes fails the first two: the game is gone, `/` ends on the import page (`uat_final.log`). Wording approved by the owner, 2026-12-27. |

`bin/pre_merge_gate.sh`: green on `1fe25a1e4` (2026-12-27): 8,742 backend tests passed, 9 skipped, 8,016 frontend tests passed, no
files modified.

## Deviations from CONTEXT

- **Downtime 6 min 54 s, not 4 to 6 minutes.** The estimate came from the ALTER alone (210 s). The whole
  migration took 351 and 358 s in the lab, times 1.24 for prod's slower CPU is 7.4 minutes. The counts
  and the ANALYZE around the ALTER are only about 15 s of it, so the rest of the difference is most
  likely the load on the laptop, which was not isolated. Prod's own packing speed, measured after
  P1, gives about 7 minutes (`UAT.md`).
- **Way back 10 to 12 minutes, not 8 to 10.**
- **The notice waits 25 s, not a few seconds:** normal deploys give up to 17 s of errors (Sentry), and
  every one of them would have announced maintenance.
- **Four older bugs fixed here,** because minutes of downtime make them likely: a guest who pressed
  "Use as Guest" or signed up while the API was down lost the account with its games; a failed refetch of
  the profile threw away a running bot game; without a profile, `/` sent everybody to the import page; the
  Google button never appeared on a login form opened during the outage.
- **The limits of D-10 hold for all submitted evals,** not only for the blob nodes: a position's eval can
  become node 0 later.

## Found by the reviews, all fixed

Two independent reviews (data path, notice and deploy), then a third of the fixes. Each fix has a test
that was seen to fail without it (`mutate.sh`, `mutate_fe.sh`, `mutate_fe2.sh`; the client check interval and the check script's row count by hand).

1. **Stopping the backend container did not stop the conversion.** Postgres does not notice a dead client
   during a statement, so the lock would have stayed for minutes and blocked every restart.
   `client_connection_check_interval` is set in the migration.
2. **The check script could miss rows** that were updated while it ran, and still report success.
3. **The refresh after an outage could end a running bot game.** A deploy replaces Caddy too, Cloudflare
   then answers 521, which counted as "the API is back"; the refetch of all queries failed and the page
   dropped the game.
4. **A health request without an answer stopped the polling;** the notice could not be closed above a
   dialog.
5. From the third review: the error view on `/` was a dead end when the profile fails without an outage
   (now "Try again" and "Logout"), and a phone that slept through a restart announced maintenance on
   waking (now only time really watched counts).
6. Not changed: the migration's pack function does not notice extra or missing keys. Checking them costs
   a third more time under the lock, and the check script compares every line beforehand, so that run is
   mandatory for each database.

## Known edges, not fixed

All older than the phase or narrow, and nothing is lost in any of them.

- A bot game that ends during an outage is stored at the next visit to `/bots`, not at once.
- A Blunder Check or Threat Check start that fails needs a tap on "Try again" or "Back". A blunder played on the
  analysis board during the outage gets no facepalm score until the page is opened again.
- A query whose last retry fails just before the API is back can stay in its error state: when the first health
  probe already succeeds nothing is refetched, because some endpoints answer 503 on purpose and would loop.
- The notice's safe area on a real phone was not checked.

## Learned

- **An assertion can lose its meaning in a format change.** `!= "[]"` kept passing after an empty line
  began to read `{}`. All comparisons with the old text form were converted, not only the red ones.
- **"0 lines, identical" is not a result.** Three comparison scripts passed on empty input first (a crash
  before the first row, a login that gave 401, a bot game that had not started). They now fail on it.
- **Time a migration as a whole,** not its largest statement, and on the machine state it will meet.
