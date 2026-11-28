# Phase 265 summary: offsite, tamper-resistant, restore-tested DB backups

Built 2026-11-28 from SEED-261128-hlo. The code is done and tested locally; **nothing runs in production
yet**. The backup starts once the owner has set up the B2 account and the server (`UAT.md`).

## What shipped

- `bin/backup_db.sh`: nightly `pg_dump -Fc --compress=zstd` of `flawchess` and `umami` plus
  `pg_dumpall --globals-only`, each encrypted with `age` and streamed to B2 through `rclone rcat`. A
  `MANIFEST.txt` (names, sizes, SHA-256) goes up last and marks the backup complete. The first complete
  backup of a month is copied server-side to the monthly bucket.
- `bin/restore_drill.sh`: download, verify against the manifest, restore into a throwaway container of the
  prod Postgres image, row counts and timings, clean up.
- `bin/backup_lib.sh`: the manifest-based listing shared by the scripts.
- `bin/health_check.sh`: section "Offsite DB backup" (freshness, monthly copy, restore-drill age) read with
  a read-only key from the owner's PC, plus the last backup run's journal lines from the server. Rules for
  it in `bin/morning_health_check.prompt.md`.
- `deploy/backup/`: cron file and config examples. `deploy/cloud-init.yml` installs `age` and `rclone`.
- `docs/restore-runbook.md`: setup, first run, drill, real restore, key handling. README, production
  runbook and `docs/dev-tooling.md` point to it.

## Acceptance criteria

Local runs used the dev DB (5.1 GB) and a local-directory rclone remote, with age 1.1.1 and rclone
1.60.1 (apt), and again with rclone 1.76.0 after D-23.

| # | Result | Evidence |
|---|--------|----------|
| AC-1 | pass | `bin/backup_db.sh`: `uploaded flawchess.dump.age: 558338808 bytes in 22s`, `globals.sql.age: 1142 bytes`; `sha256sum` and `stat` of the stored files equal the manifest lines |
| AC-2 | pass | `DATABASES="nosuchdb"`: exit code 1; with `"flawchess nosuchdb"` the folder held `flawchess.dump.age nosuchdb.dump.age` and no `MANIFEST.txt` |
| AC-3 | pass | first run: `first complete backup of 2026-11, copying`; second run: `monthly bucket already has a backup for 2026-11`; monthly remote held one folder, daily two |
| AC-4 | pass | drill: users 29, games 167633, game_positions 12825083, game_flaws 98580, game_best_moves 59146, identical to the dev DB counts; total 42 s |
| AC-5 | pass | one byte flipped in `globals.sql.age`: `FAIL: globals.sql.age does not match the manifest`, no drill container left |
| AC-6 | pass | `PASS ... 0h old`; `WARN ... 30h old (expected under 26h)`; `FAIL ... 60h old (limit 50h)`; `WARN not configured`; after the review also `FAIL ... dated in the future`, `FAIL the backup check aborted` (broken config), `FAIL could not list` (unreachable remote) |
| AC-7 to AC-10 | open | owner legs, `UAT.md` |
| AC-11 | pass | files in the diff |

The local remote cannot show anything B2-specific, so the real buckets were probed from the owner's PC
with the final server key and rclone 1.76.0 (2026-11-28), using throwaway files that were removed
afterwards with the master key:

- streamed write of a 6 byte and a 100 MB (4-part, `--b2-chunk-size 32M`) object: ok, and the 100 MB
  object read back through the read-only key with the same SHA-256
- stored file retention: `{'mode': 'governance', 'retainUntilTimestamp': 1797104133415}`, 14 days out
- `rclone copy` daily to monthly: `Copied (server-side copy)`
- `rclone deletefile --b2-hard-delete`: `401 unauthorized`, file still listed
- write with the read-only key: refused

This is AC-8 in substance, but from the PC; the server leg stays open until the key is installed there.
The first attempt, with apt's rclone 1.60.1, failed on every safe key layout (D-23), and the web console
had put both buckets into compliance mode (D-25).

## Independent review

A fresh reviewer was given six named claims to attack. The failure-leaves-no-manifest and monthly-copy
claims held. Fixed from its findings:

- The server key can hide files (a plain B2 delete is a hide marker, allowed by `writeFiles`). The AC-8
  test now uses `--b2-hard-delete`, and the runbook says what hiding does and how `--b2-versions` undoes
  it (D-20).
- Real restore: switches the cron off first, has a disk check, and restores into an explicitly empty
  database one command at a time instead of a loop that hid errors.
- Dumps carry an in-container `timeout`, children no longer inherit the lock, cron uses `timeout -k`.
- rcat runs with 32M chunks to bound memory; the lock file moved out of `/tmp`.
- The script now compares the bytes it sent with the remote size (D-09 claimed that, the code only
  checked non-zero).
- Health check: bounded rclone timeouts, a FAIL line when the section aborts, future-dated stamps
  rejected.
- Drill: validates the stamp argument (it becomes an `rm -rf` path), fails on a wrong key, restores only
  files the manifest lists.
- Runbook: lifecycle setting for unfinished large files.

## Deviations from the seed

- Freshness is WARN at 26 h and FAIL at 50 h, not FAIL at 26 h (D-17).
- A manifest, not the dump file, defines a backup (D-09). The seed did not have this.
- The server key also has `readFiles`, for the server-side monthly copy (D-08).

## Learned

- A streamed upload cannot be taken back, so "the object exists" proves nothing. Everything keys on a
  marker written last.
- In B2, "cannot delete" does not mean "cannot hide". The alarm for hiding is the freshness check.
- zstd custom-format dumps of this schema are about 11% of the database size (558 MB from 5.1 GB), which
  puts prod (42 GB, of which 12 GB indexes that a dump skips) nearer 4 GB than the seed's 10 GB estimate.
  To be confirmed by AC-7.

## Deferred

WAL archiving, a Sentry cron monitor, and a rehearsal of the real-restore steps around the database
commands (new server, stopping the app); the drill covers the database commands only.
