# DB backup and restore runbook

Offsite backups of the production Postgres on Backblaze B2 (Phase 265). They sit next to the Hetzner
whole-server snapshots (7 days, same provider) and cover what those cannot: damage noticed after day 7,
losing the Hetzner account, and a compromised server deleting its own backups.

## What exists

| | |
|---|---|
| What is backed up | `flawchess` and `umami` databases (`pg_dump -Fc --compress=zstd`) and the roles (`pg_dumpall --globals-only`) |
| When | nightly at 00:15 UTC, `/etc/cron.d/flawchess-db-backup` runs `bin/backup_db.sh` on the server |
| Where | Backblaze B2 (EU), buckets `flawchess-db-daily` and `flawchess-db-monthly` |
| Retention | 14 daily backups; the first complete backup of each month is kept 12 months |
| Data loss window | up to 24 hours (no WAL archiving) |
| Recovery time | Drill 2026-11-28: **12 minutes** from download to a checked database (6 GB dump, 5 min download, 7 min restore) on the owner's PC with durability switched off. A real restore on the server was not timed; plan for about an hour, plus the time to get a server |
| Encryption | `age`, to a public key. The private key is in 1Password only |
| Tamper resistance | Object Lock (governance mode) on both buckets; the server's key cannot delete or bypass it |
| Watched by | the morning health check (`bin/health_check.sh`, section "Offsite DB backup") |
| Restore test | `bin/restore_drill.sh` on the owner's PC, monthly by a systemd user timer (needs one 1Password approval) |

One backup is one folder named by its UTC start time:

```
flawchess-db-daily/2026-11-28T0015Z/flawchess.dump.age
                                    umami.dump.age
                                    globals.sql.age
                                    MANIFEST.txt
```

`MANIFEST.txt` (file names, sizes, SHA-256 of the encrypted files) is uploaded last. **A folder without a
manifest is not a backup**: the dumps are streamed, so a run that died halfway leaves a truncated file that
cannot be removed while it is locked. Such leftovers expire with the bucket lifecycle and can be ignored.

Dumps do not contain indexes, so a restore rebuilds them. That is most of the restore time.

## Where the keys are

| Secret | Lives in | If lost or leaked |
|---|---|---|
| B2 account login and master key | 1Password | Reset through Backblaze. The master key is the only one that can delete locked files (governance bypass), so it is never put on a machine |
| Server write key (`listBuckets, listFiles, readFiles, writeFiles`) | `/etc/flawchess-backup/rclone.conf` on the server, 1Password | Delete the key in the B2 console, create a new one, replace the file. No backup is affected |
| Read-only key (`listBuckets, listFiles, readFiles`) | `~/.config/flawchess/backup-rclone.conf` on the owner's PC, 1Password | Same as above |
| `age` private key | 1Password only | **Lost: every existing backup is unreadable, with no recovery.** Keep a second copy outside 1Password (printed, or in the emergency kit). Leaked: create a new key pair, put the new public key on the server; old backups stay readable by whoever holds the old key until they expire |
| `age` public key | `deploy/backup/backup.conf.example` in the repo, `/etc/flawchess-backup/backup.conf` on the server | Not a secret. `age-keygen -y` derives it from the private key |

## One-time setup

### 1. Backblaze account and buckets (owner)

1. Create a Backblaze B2 account used for nothing else, **region EU Central**. Turn on 2FA. Store the login
   in 1Password.
2. Create two **private** buckets with **Object Lock enabled at creation**: `flawchess-db-daily` and
   `flawchess-db-monthly`. Bucket names are global on B2; if these are taken, pick others and use them in
   `backup.conf`. **Do not set the retention policy in the web console**: its form has no mode choice and
   sets **compliance** mode, which nobody can undo (seen 2026-11-28).
3. Everything else needs the `b2` command line tool (`uv tool install b2`), authorized once with the
   master key (Application Keys → Master Application Key; the key itself is shown only when generated).
   Type the key at the prompt; never paste `b2 account get` output anywhere, it prints the key.

   ```bash
   b2 account authorize

   # Default retention in GOVERNANCE mode, plus the lifecycle rules. A run killed mid-upload leaves an
   # unfinished large file that is invisible in listings but billed, hence the third lifecycle field.
   b2 bucket update --default-retention-mode governance --default-retention-period "14 days" \
     --lifecycle-rule '{"fileNamePrefix": "", "daysFromUploadingToHiding": 15, "daysFromHidingToDeleting": 1, "daysFromStartingToCancelingUnfinishedLargeFiles": 1}' \
     flawchess-db-daily
   b2 bucket update --default-retention-mode governance --default-retention-period "365 days" \
     --lifecycle-rule '{"fileNamePrefix": "", "daysFromUploadingToHiding": 366, "daysFromHidingToDeleting": 1, "daysFromStartingToCancelingUnfinishedLargeFiles": 1}' \
     flawchess-db-monthly
   b2 bucket get flawchess-db-daily        # check: "mode": "governance"

   # The server key must be restricted to the two buckets: with an all-buckets key rclone tries to
   # create the bucket before writing and fails with a 401.
   b2 key create --bucket flawchess-db-daily --bucket flawchess-db-monthly \
     flawchess-server-backup listBuckets,listFiles,readFiles,writeFiles
   b2 key create flawchess-pc-readonly listBuckets,listFiles,readFiles

   b2 account clear                        # forget the master key on this machine
   ```

   Each `key create` prints `<applicationKeyId> <applicationKey>` once. Store both pairs in 1Password.

### rclone version

Use rclone from rclone.org, not from apt. Ubuntu 24.04 ships 1.60, which only speaks B2 API version 1, and
B2 refuses bucket-restricted keys there ("not currently supported on API version number 1"). Verified
working: 1.76.0. It is not updated by unattended-upgrades; update it by hand now and then.

```bash
curl -fsSLO https://downloads.rclone.org/rclone-current-linux-amd64.deb
sudo apt install ./rclone-current-linux-amd64.deb && rm rclone-current-linux-amd64.deb
```

### 2. Encryption key (owner's PC)

```bash
sudo apt install age        # and rclone as described above
age-keygen            # prints the private key (AGE-SECRET-KEY-1...) and "# public key: age1..."
```

Do not redirect it to a file. Put the private key line into a 1Password item, make the second copy
(see the table above), and note the public key for step 4.

### 3. Owner's PC config

```bash
mkdir -p ~/.config/flawchess
cp deploy/backup/backup.conf.example ~/.config/flawchess/backup.conf
cp deploy/backup/rclone.conf.example ~/.config/flawchess/backup-rclone.conf
chmod 600 ~/.config/flawchess/backup.conf ~/.config/flawchess/backup-rclone.conf
```

In `backup-rclone.conf` put the **read-only** key. In `backup.conf` set `RCLONE_CONFIG` to that file's
absolute path, drop `AGE_RECIPIENT`, and set `AGE_IDENTITY_CMD` to the command that prints the private key
(for example `op read "op://Private/FlawChess backup age key/password"`).

Check: `RCLONE_CONFIG=~/.config/flawchess/backup-rclone.conf rclone lsd b2:` lists both buckets.

### 4. Server

```bash
ssh flawchess
sudo apt install age        # and rclone from rclone.org, see "rclone version"
sudo install -d -o deploy -g deploy -m 700 /etc/flawchess-backup
cd /opt/flawchess
install -m 600 deploy/backup/backup.conf.example /etc/flawchess-backup/backup.conf
install -m 600 deploy/backup/rclone.conf.example /etc/flawchess-backup/rclone.conf
nano /etc/flawchess-backup/rclone.conf     # the SERVER WRITE key
grep AGE_RECIPIENT /etc/flawchess-backup/backup.conf   # already the public key, compare with 1Password
```

The scripts reach the server through a normal deploy, so this step needs a release that contains Phase 265.

### 5. First run, by hand

Run it in `tmux` at a quiet hour, and watch it once:

```bash
cd /opt/flawchess && time bin/backup_db.sh
```

Note the size and duration of `flawchess.dump.age` from the output. While it runs, check from another
shell that the long dump snapshot does not pile up dead tuples behind the eval fleet's writes:

```sql
SELECT relname, n_dead_tup, last_autovacuum FROM pg_stat_user_tables
WHERE relname IN ('game_positions', 'game_flaws', 'games') ORDER BY 1;
```

Then prove the lock holds, with the server's own key:

```bash
export RCLONE_CONFIG=/etc/flawchess-backup/rclone.conf
rclone lsf -R b2:flawchess-db-daily
rclone deletefile --b2-hard-delete b2:flawchess-db-daily/<stamp>/globals.sql.age   # must be refused
```

In the B2 web console the files must show a retention date 14 days out (365 in the monthly bucket).

**What the server key can still do: hide.** Without `--b2-hard-delete`, a delete in B2 only adds a "hide"
marker, and `writeFiles` is enough for that. A compromised server can therefore make every backup vanish
from normal listings. The locked data is untouched: the health check turns FAIL the next morning ("no
complete daily backup"), and `--b2-versions` on any rclone command shows and downloads the hidden files
(their names then carry a version timestamp, e.g. `MANIFEST-v2026-11-28-001500-000.txt`). Do not test this
on a real backup; a hidden file is deleted once its lock expires.

If the run needs more than about 45 minutes, move the cron start earlier; it has to finish before the
01:30 UTC apt run.

### 6. Schedule it

```bash
sudo install -o root -g root -m 644 deploy/backup/flawchess-db-backup.cron /etc/cron.d/flawchess-db-backup
```

Next morning: `journalctl -t flawchess-backup --since today` on the server, and the health check's
"Offsite DB backup" section on the PC.

### 7. First restore drill

On the owner's PC, see the next section. Write the measured total into "Recovery time" at the top of this
file.

## Restore drill (monthly)

```bash
bin/restore_drill.sh                 # newest daily backup
bin/restore_drill.sh --monthly       # newest monthly copy
bin/restore_drill.sh 2026-11-28T0015Z --keep   # a given backup; keep the container for a look
```

It downloads the backup to `temp/restore-drill/`, checks every file against the manifest, restores into
a throwaway container (`flawchess-restore-drill`, the Postgres image from `docker-compose.yml`), prints
row counts of the main tables and the time per stage, and removes everything again. Needs Docker and
about 70 GB of free disk for a prod-sized restore. It never connects to production.

Compare the printed counts with prod: they should be slightly below today's prod numbers and `max_game_id`
close to prod's (the backup is from 00:15 UTC). A count of zero, or a table far below prod, is a failed
drill even if the script says PASS.

The script records the drill in `~/.local/state/flawchess/last-restore-drill`; the morning health check
warns when that is older than 35 days.

**Monthly timer.** `bin/restore_drill.sh install` sets up a systemd user timer that makes the drill due at
19:00 Zurich on the 1st (or at the next boot after that). 1Password asks for approval each time it hands
out the key to a background job, so the drill cannot run unattended. It waits until the screen is
unlocked (up to three days), shows a desktop notification and the 1Password prompt, and runs by itself
once the prompt is approved. An unanswered prompt is repeated 15 minutes later, three times in all. The
phone gets one push with the result, PASS or FAIL with the step it stopped at; after a FAIL, run the
drill by hand. The lock-screen check is for Cinnamon; on another desktop the prompt comes at once.
Inspect with `systemctl --user list-timers flawchess-restore-drill.timer` and
`journalctl --user -u flawchess-restore-drill`.

## Re-running a missed backup

A deploy or reboot during the dump makes that night's run fail (the health check shows a WARN and the
journal lines). Re-run it by hand, the folder name carries the time so nothing collides:

```bash
ssh flawchess "cd /opt/flawchess && bin/backup_db.sh 2>&1 | logger -s -t flawchess-backup"
```

## Real restore

Use this when the database is lost or damaged beyond repair. If only the server is gone and the data was
fine yesterday, a Hetzner snapshot restore is faster; this path is for when the snapshots are gone, too
old, or carry the damage. The drill exercises the same commands against a throwaway container; the steps
around them (new server, stopping the app) have not been rehearsed.

1. **Server.** If needed, create a new one with `deploy/cloud-init.yml`, install `age` and rclone (see "rclone version"), put
   `.env` in place (1Password) and check out the repo at `/opt/flawchess`. Start only the database:
   `docker compose up -d db`. On a server that still runs, stop everything that writes first:
   `docker compose stop backend umami`.
2. **Switch the nightly backup off**, so that it cannot dump a half-restored database and store it as a
   valid backup (on the 1st that copy would be kept a year):
   `sudo rm -f /etc/cron.d/flawchess-db-backup`.
3. **Download and verify** on the server, with the **read-only** key in a temporary rclone config. Check
   the disk first: the download, a decrypted copy and the restored database need about 70 GB together,
   and a damaged database that is kept for inspection stays on top of that (160 GB disk).

   ```bash
   df -h /
   rclone lsf -R --include "MANIFEST.txt" b2:flawchess-db-daily   # only these stamps are complete
   rclone copy --progress b2:flawchess-db-daily/<stamp> /var/tmp/restore
   cd /var/tmp/restore && grep -v '^#' MANIFEST.txt | while read -r name bytes sha; do
     echo "$sha  $name" | sha256sum -c - || break; done
   ```

   If the listing is empty although backups should exist, they may have been hidden (see "What the server
   key can still do"): repeat with `--b2-versions`.
4. **Private key.** Paste it into a file on a RAM disk for the duration: `install -m 600 /dev/null
   /dev/shm/age.key && nano /dev/shm/age.key`.
5. **Restore**, one command at a time, stopping at the first error. Roles first ("role already exists"
   errors are harmless):

   ```bash
   cd /opt/flawchess
   age -d -i /dev/shm/age.key /var/tmp/restore/globals.sql.age \
     | docker compose exec -T db sh -c 'psql -X -U "$POSTGRES_USER" -d postgres'
   ```

   Each database must be restored into an **empty** one. On a fresh server `flawchess` exists and is empty
   and `umami` does not exist. On a damaged server, move the old database out of the way first; drop it
   instead if the disk is too small to keep it:

   ```bash
   docker compose exec -T db sh -c 'psql -X -U "$POSTGRES_USER" -d postgres \
     -c "ALTER DATABASE flawchess RENAME TO flawchess_damaged" -c "CREATE DATABASE flawchess"'
   ```

   Then, for `flawchess` and again for `umami` (create `umami` first if it is missing:
   `CREATE DATABASE umami OWNER umami`):

   ```bash
   db=flawchess
   age -d -i /dev/shm/age.key /var/tmp/restore/$db.dump.age \
     | docker compose exec -T db sh -c 'cat > /tmp/restore.dump'
   docker compose exec -T db sh -c \
     'pg_restore -U "$POSTGRES_USER" -d "$1" -j 4 --exit-on-error /tmp/restore.dump' sh $db
   docker compose exec -T db rm /tmp/restore.dump
   ```

   If `pg_restore` stops with "already exists", the target was not empty: drop and recreate it, do not
   continue on top.
6. **Start and check.** `docker compose up -d`, then `https://flawchess.com/api/health`, a login, and the
   row counts from the drill. The backend runs `alembic upgrade head` on start, which brings an older dump
   up to the deployed schema.
7. **Clean up.** `rm -r /dev/shm/age.key /var/tmp/restore`, remove the temporary rclone config,
   reinstall the cron file (setup step 6), run one backup by hand, and tell
   users what was lost (everything after the backup's timestamp; game imports can be re-run).

## Costs

About 26 backups of roughly 6 GB each (first run 2026-11-28), around 160 GB, at $6.95 per TB a month: a
little over $1 a month. A monthly
drill download is inside B2's free egress allowance (three times the stored amount).
