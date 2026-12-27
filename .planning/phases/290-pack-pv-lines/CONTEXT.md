# Phase 290: Pack the pv lines in game_flaws

Promoted 2026-12-27 on the owner's word, from SEED-261227-p6d (section 1 only). Branch
`phase/290-pack-pv-lines`, worktree `../flawchess-290`. Backend, scripts one migration and a small
frontend notice; no API change. Status: D-05 to D-08 confirmed
by the owner on 2026-12-27, in implementation.

## Problem

`allowed_pv_lines` and `missed_pv_lines` hold about 14.5 GB of the 44 GB prod DB. JSONB repeats
five keys and the nulls in each of up to 13 nodes a line. As `smallint[]` the same data needs about
a twelfth of the space.

## Facts the decisions rest on

Measured 2026-12-27. "Lab" is a scratch Postgres with prod's version, flags, 8 CPUs and 12 GB,
filled with 9,626,440 rows (2.4 M benchmark flaws, copied four times): 16 GB heap, against prod's
9.34 M rows and 18.3 GB. Prod's CPU is 1.24 times slower than the lab's, its disk reads 870 to
900 MB/s in sequence.

- **The data fits.** In a 2% prod sample (376,768 lines) no node has both a cp and a mate, no value
  is a JSON null or a fraction, no line is longer than 13 nodes. The engine clamps to 10,000 cp and
  mate in 200. There are nodes with "mate 0" (840 in the sample), which is stored as 20000.
- **It is lossless.** 186,028 prod lines through a Python prototype and 192,634 benchmark lines
  through SQL functions: 0 differences.
- **Size:** 1,509 bytes to 129 bytes for both lines of a flaw. Lab heap 16 GB to 2.46 GB.
- **Filter:** the four node-0 predicates select the same 52,673 of 96,317 flaws, in 193 ms instead
  of 373 ms. Without a cast to float they take 1,132 ms, because Postgres then computes `exp()` in
  `numeric`.
- **`ix_game_flaws_blob_backfill` is idle.** Its 698 billion scans are from before 2026-07-28, when
  the lottery moved to `games.blobs_completed_at` (SEED-125). Last scan 2026-12-09, probably an
  operator check. The two live queries that test for NULL use `ix_game_flaws_game_id` and the
  primary key (EXPLAIN on prod).
- **Nothing depends on the table:** no foreign key points at `game_flaws`, no view, no trigger.
- **An older image does not start on a newer schema** (the entrypoint runs `alembic upgrade head`).
  So every rollback starts with a downgrade, whatever the rollout.
- **Prod has no WAL archive and no replica.** WAL only costs local disk (`max_wal_size` 8 GB). The
  nightly dump (7.1 GB) runs 00:15 to 00:27 UTC and locks every table against exclusive locks.
- **Readers the seed does not list:** `bin/health_canaries.sql`. It runs daily from the local
  checkout, so it has to work on prod before and after the release.
- **Workers** send raw evals and `second_uci`; the server builds the nodes. No worker change needed.
  Their blob values have no bounds in the submit schema today.

## Decisions

Settled by the owner:

- **D-01 Format.** `smallint[]`, three values a node: best, second, second move. Centipawns as they
  are, a mate as +/-(20000 + N), a move as from * 512 + to * 8 + promotion, NULL for no value.
- **D-02 States.** SQL NULL is "not computed yet", `{}` is "no line".
- **D-03 Python side.** A custom column type; callers keep getting `PvNode` dicts.
- **D-04 Order.** 290 ships before 288 (2026-12-27). 288 then points `down_revision` at 290's head.

Confirmed by the owner on 2026-12-27, as recommended:

- **D-05 Rollout: convert in one step during a planned deploy at a quiet hour** (option C below).
  About 4 to 6 minutes of downtime was the figure at the confirmation; the full rehearsals later gave
  5 to 8 (AC-6), which the owner has to know before P3. This differs from the starting point of two releases; the
  reasons are under "Rollout".
- **D-06 Space: nothing extra to do.** The one-step conversion writes a new, compact table and frees
  the old one when it commits. No `VACUUM FULL`, no `pg_repack`.
- **D-07 Odd nodes: keep.** 3.2% of them hold data, about 20 MB on prod. Dropping them saves
  nothing worth having, and keeping them makes the way back exact.
- **D-08 Drop `ix_game_flaws_blob_backfill` without a successor.** It also leaves the ignore list in
  `alembic/env.py` and `tests/test_migration_only_indexes_exist.py`.

Implementation decisions (Claude, overridable):

- **D-09 Names stay.** The columns keep their names, so raw SQL, ORM attributes and tests need no
  rename.
- **D-10 Bounds.** The codec raises on a value it cannot store. The two submit schemas get matching
  bounds, so a bad worker value is a 422 and not a wrong mate.
- **D-11 Cast to float** in the shared decode helper of the SQL predicates, with a comment.
- **D-12 Canaries** compare the text form (`[]` or `{}`), which works on both types.
- **D-13 Boundary tests** that store a fractional `b` use the integers on either side.
- **D-14 Scripts.** All live scripts that read or write the lines are ported, including
  `repair_short_lines.py` and `repair_lease_skips.py` (needed again by SEED-261227-t3b).
  `scripts/archive/` stays as it is.
- **D-15 Notice during the downtime** (asked by the owner, 2026-12-27). Caddy serves the app itself,
  so only `/api/*` answers 502 while the migration runs. When that lasts longer than 25 s (a
  normal deploy gives up to 17 s of errors, Sentry) the app shows a notice, polls `/api/health`, and
  removes the notice and refetches the failed queries once the API is back. Cloudflare's 520 to 530
  count as down too: a deploy replaces Caddy itself for a few seconds. No switch on the server, so it covers every long deploy. Tabs that still run the old bundle
  do not show it, unless the notice is released before this phase.
  Added while building (browser check): the notice has a close button, because boards work without
  the API and it covers their top rank, and Train loads its session again by itself, because that is
  a POST and no query refresh repeats it.

## Rollout (D-05, D-06)

### Three options

- **A, two releases** (the starting point): add new columns, write both, backfill, drop the old
  columns in a second release, then `VACUUM FULL`.
- **B, second table:** fill a packed copy of the table in the background, keep it current with a
  trigger, swap the names in the release's migration, drop the old table days later.
- **C, one step:** the release's migration runs `ALTER TABLE ... TYPE smallint[] USING pack(...)`.
  The app is down until it is done.

| | A | B | C |
|---|---|---|---|
| Downtime, lab | 3 min 38 s (`VACUUM FULL` 198 s, indexes 20 s) | about 1 ms for the renames | 3 min 30 s, indexes included |
| Downtime, prod estimate | 4 to 5 min | none beyond the deploy | 4 to 6 min, corrected to 5 to 8 min after the full rehearsals |
| Releases | 2 | 1, plus dropping the old table | 1 |
| Work on prod before the release | backfill: about 8 min of updates, 22 GB WAL, table grows by up to 18 GB | copy: about 2 min, 4 GB WAL, 3.3 GB more disk | none, only a read-only check |
| Temporary code | double writes, fallback reads | two triggers, swap migration, own path for dev and tests | none |
| Way back | easy until the second release | swap the names back | convert back, 10 to 12 min of downtime |

The estimates scale the lab by 1.24 for prod's slower CPU. The lab's figures for A and C ran
while other programs used the laptop, so they are more likely too high than too low.

### Why C

1. **A has the same downtime as C** and adds a second release, double writes and 22 GB of WAL.
2. **B saves about five minutes of downtime, once.** The site has 0.15 to 0.3 active visitors a
   minute between 01 and 09 UTC (Umami, last 14 days), so that is one or two people. The price is
   a trigger on the pipeline's hottest table for days and the most code of the three.
3. **C's weak spot is that the check comes before the change, not after it.** Steps P1 and P2
   cover that: every prod line goes through the same SQL functions before the release, and a fresh
   dump exists.

B stays the fallback if five minutes of downtime is not acceptable. It is proven in the lab: with
four connections writing during the copy, both tables ended up equal, and the copy caused no
deadlocks.

### Steps on prod (each one only after the owner's go)

- **P1 Full check:** create the two conversion functions on prod, then a read-only pass over every
  line: pack, unpack, compare with the original. About 5 min with three connections, no table lock.
  Undo: drop the functions.
- **P2 Dump** `game_flaws` right before the release and check that it restores in the lab.
- **P3 Release** (`/deploy`) at a quiet hour, outside 00:00 to 02:30 UTC (dump, updates, reboot).
  The migration drops the idle index, takes the lock with a timeout, converts both columns and
  compares the counts of rows, NULL and empty lines before it commits. If anything fails it rolls
  back as a whole and prod keeps its old head, so the previous image still starts (AC-7). The
  backend container restarts by itself and would try the conversion again and again, so after a
  failure stop it first, check in `pg_stat_activity` that no `ALTER TABLE game_flaws` is left (the
  migration notices a stopped container within 5 s; otherwise `pg_terminate_backend`), then deploy
  the previous image.
  Keep clear of 04:00 UTC too: the morning health check would see a site that is down and could
  restart the backend in the middle of the conversion.
  `b82ccfd602d7` went out with release #595 on 2026-12-27, so prod's head is the direct parent of
  this migration and no other migration waits on `main`.
- **P4 Look:** sizes, canaries, Sentry, query times, `ANALYZE`.

**The deploy workflow has to wait longer for this release:** its health check gives up after 180 s
and would report a failed deploy. It gets a longer wait (20 min), which does not slow a normal
deploy, because it stops at the first success.

**Workers** treat 502 as normal and raise one Sentry event after 300 s, so one event per worker is
possible. Leases run out after 120 s and are handed out again.

**Rollback:** `alembic downgrade` converts back to exactly the old JSONB (0 differences on 96,317
flaws), then deploy the previous image. The entrypoint of the new image runs `upgrade head`, so its
container has to be stopped before the downgrade (run it as a one-off container) and must not start
again before the previous image is deployed. Full size in the lab: 9 min 41 s, so expect 10 to 12
minutes on prod.

### Dev and benchmark

Both DBs already carry 288's migrations, and the owner's 288 checkout runs on dev. They get the
one-step conversion by hand once 288 is rebased, not before, and each only after a clean run of
`scripts/check_pv_line_packing.py`: the migration's own function does not notice extra or missing
keys. Until then 290 is rehearsed on scratch
databases. The benchmark conversion must not run while a lane or a repair writes there.

## Deferred

- `opening_cache_audit`, the `games` heap and the hash indexes (seed, section 3).
- A repeat of the index rebuilds (seed, section 2).
- The `ladder` in `herring_pool` and the lines in `threat_check_windows` stay JSONB: small tables.

## Acceptance criteria

- **AC-1 Lossless on prod.** Before the release, every line in prod's `game_flaws` goes through pack
  and unpack in SQL, and 0 differ from the original. *(P1 report)*
- **AC-2 Codec.** Python and SQL agree in both directions on mates (also mate 0), promotions, NULL,
  empty, 13-node and even-length lines, and on at least 500,000 prod lines. Values that do not fit
  raise. *(unit tests, sample report)*
- **AC-3 Same tactic tags.** The gate gives identical tags from both formats on at least 200,000
  flaws. *(dry-run retag, old code on JSONB against new code on packed, compared row by row)*
- **AC-4 Same Train candidates.** Own pool, due items, foreign draw and the pending count return
  identical rows for at least 50 users, old against new. *(comparison report)*
- **AC-5 Speed.** The node-0 filter and the decode are not slower than today, interleaved, at least
  three rounds. *(measurement report)*
- **AC-6 Conversion rehearsed at full size.** On the 9.6 M-row lab table the migration itself (not a
  copy of its SQL) runs through; time, WAL and extra disk are recorded, and all other columns are
  unchanged. *(rehearsal log)*
- **AC-7 A failed conversion changes nothing.** Killed halfway and with a planted bad value, the
  migration leaves the old table and the old Alembic head as they were, also with `b82ccfd602d7`
  pending in the same run, and the old code still works on it. *(rehearsal log)*
- **AC-8 Rollback works.** Upgrade, write rows with the new code, downgrade: the JSONB is exactly the
  old one, the new rows are readable by the old code, the table definition is the old one.
  *(rehearsal log)*
- **AC-9 Workers unchanged.** `scripts/remote_eval_worker.py` has no diff, the endpoint tests pass
  unchanged for valid payloads, out-of-range values give a 422. *(tests)*
- **AC-10 Canaries** give the same counts on both formats. *(test, health check after the release)*
- **AC-11 Size.** `game_flaws` and the DB before and after are recorded; expected about 20 GB to
  about 3.3 GB for the table with its indexes. *(P4 readings; before: 18 GB + 2,078 MB, DB 44 GB)*
- **AC-12 No use of the blob index.** Its scan counter on prod has not moved since 2026-12-09 by the
  day of the release. *(query)*
- **AC-13 Downtime notice.** With the backend stopped, a page load and a running page (new bundle)
  show the notice; after the backend starts again it goes away and the data loads without a reload.
  The restart of a normal deploy (under 25 s) shows nothing. *(unit test, browser check; the owner checks the copy)*
