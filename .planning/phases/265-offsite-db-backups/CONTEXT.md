# Phase 265: Offsite, tamper-resistant, restore-tested DB backups (SEED-261128-hlo)

Promoted 2026-11-28 from `.planning/seeds/SEED-261128-hlo-offsite-db-backups-backblaze.md`. The seed holds
the motivation, the sizes and the rejected alternatives; this file holds what is locked for the build.

## Goal

A nightly encrypted logical dump of the prod Postgres (both databases plus roles) lands in Backblaze B2,
cannot be deleted or read by a compromised server, is watched by the morning health check, and has been
restored once with the time recorded.

## Locked decisions

From the seed (owner, 2026-11-28):

- **D-01** Provider is Backblaze B2, EU region, in an account used for nothing else.
- **D-02** Losing up to 24 hours is acceptable. No WAL archiving, no PITR.
- **D-03** Retention: 14 daily and 12 monthly dumps.
- **D-04** Two buckets (`daily`, `monthly`), Object Lock in **governance** mode with a bucket default
  retention, server key without `deleteFiles` and without `bypassGovernance`.
- **D-05** Client-side encryption with `age` to a public key. The private key lives in 1Password only.
- **D-06** Dumps stream to B2. Nothing is written to the server's disk.

Settled here (the seed's open questions), each with its reason:

- **D-07 Upload tool: `rclone` with the native `b2` backend**, installed on the host from apt together
  with `age`. The S3 API demands a Content-MD5 on uploads into a locked bucket, which a stream of unknown
  length makes awkward; the native API takes a SHA-1 per part and rclone does that by itself. Host packages,
  not a container: two small apt packages that unattended-upgrades keeps patched, no image to pin.
  Risk: Ubuntu 24.04 ships rclone 1.60. If the first manual run shows a problem with the restricted key or
  the locked bucket, install the upstream `.deb` instead; the script does not care which one runs.
- **D-08 One server key over both buckets**, capabilities `listBuckets, listFiles, readFiles, writeFiles`.
  `readFiles` is there so the monthly copy can be a server-side copy (D-11). Reading its own old dumps
  gives a compromised server nothing: they are encrypted to a key it does not hold, and it has the live DB
  anyway. The script takes the two remotes as config, so two single-bucket keys also work.
- **D-09 A `MANIFEST.txt` marks a complete backup.** A stream cannot be retracted: if `pg_dump` dies
  halfway, the truncated object is already in the locked bucket. So the script uploads the manifest (file
  names, byte counts, SHA-256 of each encrypted file) only after every upload succeeded and its remote
  size matched, and every reader (freshness check, monthly rule, restore drill) looks for manifests, never
  for dump files. Truncated leftovers expire with the bucket lifecycle.
- **D-10 Object layout:** `<bucket>/<YYYY-MM-DDTHHMMZ>/{flawchess.dump.age, umami.dump.age,
  globals.sql.age, MANIFEST.txt}`. The time in the folder name keeps a manual re-run on the same day from
  colliding with a locked object.
- **D-11 Monthly copy = server-side copy** of the finished daily folder into the monthly bucket when the
  monthly bucket has no manifest for the current month. No second dump, no second upload.
- **D-12 Lock and lifecycle day counts.** Daily: lock 14 days, hide after 15, delete 1 day after hiding
  (15 to 16 dumps present, never fewer than 14). Monthly: lock 365 days, hide after 366, delete 1 day
  after hiding (12 to 13 copies present).
- **D-13 Schedule: 00:15 UTC from `/etc/cron.d`, wrapped in `timeout 75m`.** It must be finished before
  the 01:30 UTC apt run and the 02:15 UTC reboot, and the 05:00 Zurich health check then sees a dump that
  is 3 to 4 hours old. If the first run shows the dump needs more than about 45 minutes, move the start
  earlier; the 01:30 ceiling stays.
- **D-14 Dump format: one `pg_dump -Fc --compress=zstd` stream per database.** A parallel `-Fd` dump
  cannot stream. Revisit only if the measured duration breaks D-13.
- **D-15 Keys and config.**
  - Server: `/etc/flawchess-backup/backup.conf` and `rclone.conf`, owner `deploy`, mode 600. Not in
    `.env`: `bin/deploy.sh` overwrites that file on every deploy, and the backup must not depend on it.
  - Owner's PC: `~/.config/flawchess/backup.conf` and `backup-rclone.conf` with a **read-only** key
    (`listBuckets, listFiles, readFiles`) for the freshness check and the restore drill.
  - `age` private key, the B2 master key and the account login: 1Password only.
  - Key loss: a lost server or PC key is revoked and recreated in the B2 console, no data is affected.
    A lost `age` private key makes every existing dump unreadable; the runbook says so and tells the owner
    to keep a second copy (1Password emergency kit or a printed copy).
- **D-16 No Sentry cron monitor.** The freshness check from the owner's PC covers a dead cron, a failing
  dump and a silently failing upload with one probe and needs no extra secret on the server. The script
  logs to journald (`logger -t flawchess-backup`), and the health check prints the last run's lines.
- **D-17 Freshness thresholds (changes the seed's "FAIL at 26 h").** WARN when the newest daily manifest
  is older than 26 hours, FAIL when older than 50 hours. One missed night (a deploy or reboot at the wrong
  moment) is worth a look, not an urgent phone push; two in a row is. WARN when the current month has no
  monthly manifest from the 2nd on. "Not configured" on the PC is a WARN, so the check cannot rot silently.
- **D-18 The restore drill is a script, `bin/restore_drill.sh`**, because it repeats monthly and a manual
  runbook drifts. It downloads a backup, verifies the SHA-256 sums against the manifest, restores into a
  throwaway Postgres container of the prod image, prints row counts and per-stage timings, and cleans up.
  The `age` identity comes from a command (`op read ...`) through a pipe, so the private key never lands
  on disk. The monthly reminder is a line in the health check that WARNs when the last recorded drill is
  older than 35 days (the drill writes a marker file).
- **D-19 The scripts are run by hand against the dev DB and a local rclone remote before prod.** No pytest
  wrapper: CI has neither `rclone` nor `age`, and a test that always skips proves nothing.

Added after the independent review (2026-11-28):

- **D-20 The server key can hide files, and that is accepted.** In B2 a plain delete only adds a hide
  marker, which `writeFiles` allows. A compromised server can make backups vanish from listings but not
  destroy them: the health check goes FAIL the next morning and `--b2-versions` brings them back within
  the lock period. A key that can write but not hide does not exist in B2.
- **D-21 The freshness check is not a defence against a server that uploads plausible garbage.** It
  catches a dead cron and failed runs. Content is only proven by the monthly restore drill.
- **D-22 The lock file sits next to the config, dumps carry their own in-container timeout, and rcat runs
  with 32M chunks**, for the reasons at each site in `bin/backup_db.sh`.

Changed during the B2 setup (2026-11-28), superseding parts of D-07 and D-08:

- **D-23 rclone comes from rclone.org (1.76 verified), not apt.** apt's 1.60 only speaks B2 API v1, where
  B2 refuses bucket-restricted keys, and with an unrestricted key rclone (1.60 and 1.76 alike) tries to
  create the bucket and gets a 401. Cost: no unattended upgrades for rclone.
- **D-24 The server key is restricted to the two buckets** (one multi-bucket key), same capabilities as
  D-08.
- **D-25 Bucket retention is set with the `b2` CLI only.** The web console's form sets compliance mode
  without saying so; it did on both buckets, caught while they were still empty.

## Deferred

- WAL archiving and PITR (D-02).
- A Sentry cron monitor (D-16); add one if the freshness check ever misses a failure.
- Backing up anything outside Postgres. The server holds no other state worth keeping: the code is in git,
  `.env` is in 1Password, Caddy re-issues certificates.
- Excluding `game_positions` from the dump (seed, "Alternatives set aside").

## Acceptance criteria

| # | Outcome | Evidence |
|---|---------|----------|
| AC-1 | `bin/backup_db.sh` against the dev DB and a local rclone remote writes the three `.age` files plus `MANIFEST.txt`, and the manifest's sizes and SHA-256 sums match the stored files | command output in SUMMARY |
| AC-2 | A dump that fails midway leaves no manifest and exits non-zero | run with a non-existent database in `DATABASES`, output in SUMMARY |
| AC-3 | The first run of a month copies the folder to the monthly remote; a second run in the same month does not | two runs, listing of both remotes |
| AC-4 | `bin/restore_drill.sh` restores that backup into a throwaway container, and its row counts for `games`, `game_flaws`, `game_positions`, `users` equal the dev DB's | drill output next to a dev DB query |
| AC-5 | The drill refuses a backup whose file does not match the manifest | flip a byte in the local remote, output in SUMMARY |
| AC-6 | `bin/health_check.sh` prints the backup section with PASS, WARN and FAIL for a fresh, a 30 h old and a 60 h old newest manifest, and WARN when not configured | outputs against the local remote with faked folder names |
| AC-7 | Prod: a manual run on the server completes; size, duration and dead-tuple growth of the big tables during the run are recorded | owner leg, `UAT.md` |
| AC-8 | Prod: the server key cannot delete a dump (`rclone deletefile --b2-hard-delete` is refused) and an object shows a retention date 14 days out | owner leg, `UAT.md` |
| AC-9 | Prod: a restore drill of a real dump on the owner's PC passes, and its duration is written into the runbook as the recovery time | owner leg, `UAT.md` |
| AC-10 | The morning health check reports the backup as fresh on the day after the cron is installed | owner leg, `UAT.md` |
| AC-11 | README "Backups & Recovery", the production runbook, `docs/dev-tooling.md` and `deploy/cloud-init.yml` describe the new setup; `docs/restore-runbook.md` exists | files in the diff |

AC-7 to AC-10 need the B2 account and the host install, which are the owner's. They stay open in `UAT.md`
after the merge.
