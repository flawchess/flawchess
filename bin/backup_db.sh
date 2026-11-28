#!/usr/bin/env bash
# Nightly offsite backup of the production Postgres (Phase 265): one encrypted
# logical dump per database plus the roles, streamed to Backblaze B2. Runs on
# the server from /etc/cron.d/flawchess-db-backup (deploy/backup/). Setup,
# restore and key handling: docs/restore-runbook.md.
#
# Nothing is written to local disk except a few bytes of checksums in a temp
# dir. The dumps are encrypted to an age PUBLIC key; the server cannot decrypt
# them, and its B2 key cannot delete them.
#
# Usage: bin/backup_db.sh
# Config: /etc/flawchess-backup/backup.conf (override with BACKUP_CONF), see
#         deploy/backup/backup.conf.example.

set -euo pipefail

cd "$(dirname "$0")/.."
# shellcheck source=bin/backup_lib.sh
source bin/backup_lib.sh

# Seconds a single dump may run inside the db container. `timeout` on the host
# (the cron line) cannot reach it: docker exec does not forward signals, and an
# orphaned pg_dump would keep its snapshot open and hold back vacuum.
DUMP_TIMEOUT_S=4200
# rcat buffers whole chunks in memory, several at a time. The default 96M
# chunks can cost a few hundred MB on a host whose containers already claim
# all of its RAM; 32M chunks still allow a 320 GB object.
RCLONE_UPLOAD_FLAGS=(--b2-chunk-size 32M --transfers 2)
# How long to wait for the checksum of a finished stream to hit the temp file.
SHA_WAIT_TENTHS=100

conf="${BACKUP_CONF:-/etc/flawchess-backup/backup.conf}"
backup_load_conf "$conf"
# Next to the config (a directory only the backup user can write), not in /tmp,
# where any local user could pre-create the file and block the run.
LOCK_FILE="$(dirname "$conf")/backup.lock"
: "${AGE_RECIPIENT:?AGE_RECIPIENT missing in the backup config}"
# Databases to dump, and how to reach a shell inside the db container. Both are
# overridable so the script can be tried against the dev DB.
DATABASES="${DATABASES:-flawchess umami}"
DB_EXEC="${DB_EXEC:-docker compose exec -T db}"

log() { printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*"; }

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  log "another backup run holds $LOCK_FILE, exiting"
  exit 1
fi

stamp=$(date -u "$BACKUP_STAMP_FORMAT")
month=${stamp:0:7}
dest="$DAILY_REMOTE/$stamp"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
manifest="$work/$BACKUP_MANIFEST_NAME"
started=$(date +%s)

# in_db <shell snippet> [args]: run a snippet in the db container, where
# POSTGRES_USER is set. The snippet sees the args as $1, $2, ...
in_db() {
  local snippet="$1"
  shift
  # DB_EXEC is a command line on purpose (word splitting wanted).
  # shellcheck disable=SC2086
  # 9>&-: children must not inherit the lock, or a survivor of a killed run
  # would block the next night's backup.
  $DB_EXEC sh -c "$snippet" sh "$@" 9>&-
}

# stream_to_b2 <object name> <command...>: encrypt the command's stdout and
# upload it, then add "name bytes sha256" to the manifest. pipefail makes a
# failing dump fail the whole pipeline; the truncated object it leaves behind
# never gets a manifest.
stream_to_b2() {
  local name="$1" sha_file="$work/$1.sha256" bytes_file="$work/$1.bytes"
  local waited=0 bytes sent sha t0
  shift
  t0=$(date +%s)
  "$@" \
    | age -r "$AGE_RECIPIENT" 9>&- \
    | tee >(sha256sum | cut -d' ' -f1 >"$sha_file") >(wc -c >"$bytes_file") 9>&- \
    | rclone rcat "${RCLONE_UPLOAD_FLAGS[@]}" "$dest/$name" 9>&-
  # The checksum and the byte count are written by background processes that
  # may finish a moment after the pipeline does.
  until [ -s "$sha_file" ] && [ -s "$bytes_file" ]; do
    waited=$((waited + 1))
    if [ "$waited" -gt "$SHA_WAIT_TENTHS" ]; then
      log "checksum for $name never arrived"
      return 1
    fi
    sleep 0.1
  done
  sha=$(cat "$sha_file")
  sent=$(tr -d ' ' <"$bytes_file")
  bytes=$(rclone lsf --format s "$dest/$name")
  if [ "$sent" -eq 0 ] || [ "$bytes" != "$sent" ]; then
    log "$name: sent $sent bytes, the remote holds '${bytes}'"
    return 1
  fi
  printf '%s %s %s\n' "$name" "$bytes" "$sha" >>"$manifest"
  log "uploaded $name: $bytes bytes in $(($(date +%s) - t0))s"
}

log "backup $stamp to $DAILY_REMOTE (databases: $DATABASES)"
{
  echo "# FlawChess DB backup $stamp"
  echo "# $(in_db 'pg_dump --version')"
  echo "# name bytes sha256(encrypted file)"
} >"$manifest"

for db in $DATABASES; do
  stream_to_b2 "$db.dump.age" \
    in_db 'timeout "$2" pg_dump -U "$POSTGRES_USER" -d "$1" -Fc --compress=zstd' "$db" "$DUMP_TIMEOUT_S"
done
stream_to_b2 "globals.sql.age" in_db 'pg_dumpall -U "$POSTGRES_USER" --globals-only'

echo "# duration_s $(($(date +%s) - started))" >>"$manifest"
rclone copyto "$manifest" "$dest/$BACKUP_MANIFEST_NAME"
log "manifest uploaded, daily backup complete"

# Monthly copy: the first complete backup of a month, not strictly the 1st, so
# a failed run on the 1st does not leave the month without a copy. Dumps first,
# manifest last, for the same reason as above.
# Listed into a variable first: `grep -q` in the same pipeline can close it
# early, and under pipefail that would read as "no monthly backup yet".
monthly_stamps=$(backup_list_stamps "$MONTHLY_REMOTE")
if grep -q "^$month-" <<<"$monthly_stamps"; then
  log "monthly bucket already has a backup for $month"
else
  log "first complete backup of $month, copying to $MONTHLY_REMOTE"
  rclone copy --exclude "$BACKUP_MANIFEST_NAME" "$dest" "$MONTHLY_REMOTE/$stamp"
  rclone copyto "$dest/$BACKUP_MANIFEST_NAME" "$MONTHLY_REMOTE/$stamp/$BACKUP_MANIFEST_NAME"
  log "monthly copy complete"
fi

log "done in $(($(date +%s) - started))s"
