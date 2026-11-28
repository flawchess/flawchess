#!/usr/bin/env bash
# Restore drill for the offsite DB backups (Phase 265). Runs on the owner's PC:
# downloads one backup from B2, checks it against its manifest, restores it
# into a throwaway Postgres container of the prod image, prints row counts and
# how long each stage took, then removes the container and the download.
#
# It never touches production or the dev database. The age private key is read
# from AGE_IDENTITY_CMD (for example `op read ...`) through a pipe and never
# written to disk. A real disaster restore follows the same steps by hand, see
# docs/restore-runbook.md.
#
# Usage: bin/restore_drill.sh [--monthly] [--keep] [STAMP]
#   STAMP      backup folder, e.g. 2026-11-28T0015Z (default: the newest)
#   --monthly  take it from the monthly bucket instead of the daily one
#   --keep     leave the container (and the download) in place for a look
# Config: ~/.config/flawchess/backup.conf (override with BACKUP_CONF), see
#         deploy/backup/backup.conf.example.

set -euo pipefail

cd "$(dirname "$0")/.."
# shellcheck source=bin/backup_lib.sh
source bin/backup_lib.sh

CONTAINER="flawchess-restore-drill"
DRILL_SUPERUSER="drill"
DOWNLOAD_ROOT="temp/restore-drill"
DRILL_MARKER="${XDG_STATE_HOME:-$HOME/.local/state}/flawchess/last-restore-drill"
RESTORE_JOBS=4
PG_READY_TRIES=60
# Tables whose row counts are printed for comparison with the source database.
COUNT_TABLES="users games game_positions game_flaws game_best_moves"

monthly=false
keep=false
stamp=""
for arg in "$@"; do
  case "$arg" in
    --monthly) monthly=true ;;
    --keep) keep=true ;;
    -*) echo "unknown option: $arg" >&2; exit 2 ;;
    *) stamp="$arg" ;;
  esac
done

backup_load_conf "${BACKUP_CONF:-$HOME/.config/flawchess/backup.conf}"
: "${AGE_IDENTITY_CMD:?AGE_IDENTITY_CMD missing in the backup config}"
remote="$DAILY_REMOTE"
if $monthly; then remote="$MONTHLY_REMOTE"; fi

# The same image prod runs, so a pg_restore version mismatch cannot hide here.
image=$(awk '$1 == "image:" && $2 ~ /^postgres:/ {print $2; exit}' docker-compose.yml)

t_start=$(date +%s)
t_stage=$t_start
timings=""
stage_done() {
  local now
  now=$(date +%s)
  timings+="$(printf '  %-28s %5ds' "$1" $((now - t_stage)))"$'\n'
  t_stage=$now
}

cleanup() {
  if $keep; then
    echo "Kept: container $CONTAINER, download $dir"
    return
  fi
  docker rm -f -v "$CONTAINER" >/dev/null 2>&1 || true
  if [ -n "${dir:-}" ]; then rm -rf "$dir"; fi
}

in_drill() { docker exec -i "$CONTAINER" "$@"; }
decrypt() { age -d -i <(eval "$AGE_IDENTITY_CMD") "$1"; }

if [ -z "$stamp" ]; then
  stamp=$(backup_list_stamps "$remote" | tail -1)
  if [ -z "$stamp" ]; then
    echo "no complete backup found in $remote" >&2
    exit 1
  fi
fi
# The stamp becomes a path that cleanup removes, so it must be a plain stamp.
if ! backup_is_stamp "$stamp"; then
  echo "not a backup stamp: $stamp (expected e.g. 2026-11-28T0015Z)" >&2
  exit 2
fi
dir="$DOWNLOAD_ROOT/$stamp"
trap cleanup EXIT

echo "== Restore drill: $remote/$stamp into $image"
docker rm -f -v "$CONTAINER" >/dev/null 2>&1 || true
mkdir -p "$dir"
rclone copy --progress "$remote/$stamp" "$dir"
stage_done "download"

if [ ! -f "$dir/$BACKUP_MANIFEST_NAME" ]; then
  echo "FAIL: $stamp has no manifest, so it is not a complete backup" >&2
  exit 1
fi
while read -r name bytes sha; do
  actual_bytes=$(stat -c %s "$dir/$name")
  actual_sha=$(sha256sum "$dir/$name" | cut -d' ' -f1)
  if [ "$actual_bytes" != "$bytes" ] || [ "$actual_sha" != "$sha" ]; then
    echo "FAIL: $name does not match the manifest (size $actual_bytes, expected $bytes; sha256 $actual_sha, expected $sha)" >&2
    exit 1
  fi
  echo "verified $name ($bytes bytes)"
done < <(grep -v '^#' "$dir/$BACKUP_MANIFEST_NAME")
stage_done "verify checksums"

# Durability is switched off: this container is thrown away, and a real restore
# can do the same until the data is in (see the runbook).
docker run -d --name "$CONTAINER" --shm-size 256m \
  -e POSTGRES_USER="$DRILL_SUPERUSER" -e POSTGRES_PASSWORD=drill \
  "$image" postgres -c fsync=off -c full_page_writes=off \
  -c max_wal_size=8GB -c maintenance_work_mem=1GB >/dev/null
# Checked over TCP: the image's init phase answers on the socket before the
# real server is up.
tries=0
until in_drill pg_isready -q -h 127.0.0.1 -U "$DRILL_SUPERUSER"; do
  tries=$((tries + 1))
  if [ "$tries" -gt "$PG_READY_TRIES" ]; then
    echo "FAIL: the drill container did not become ready" >&2
    exit 1
  fi
  sleep 1
done
stage_done "start container"

# Roles first. Decrypted on its own so a wrong key fails here instead of
# hiding behind psql; "role already exists" errors from psql are harmless.
decrypt "$dir/globals.sql.age" >/dev/null
decrypt "$dir/globals.sql.age" \
  | in_drill psql -X -q -U "$DRILL_SUPERUSER" -d postgres >/dev/null 2>"$dir/globals.err" || true
echo "roles restored ($(grep -c ERROR "$dir/globals.err" || true) ignorable errors)"

# Only files the manifest lists (and that were verified above) are restored.
for name in $(grep -v '^#' "$dir/$BACKUP_MANIFEST_NAME" | cut -d' ' -f1 | grep '\.dump\.age$'); do
  dump="$dir/$name"
  db=$(basename "$dump" .dump.age)
  echo "restoring $db ..."
  # Decrypted into the throwaway container so pg_restore can run in parallel
  # (it cannot from a pipe). The plaintext goes away with the container.
  decrypt "$dump" | in_drill sh -c 'cat > "/tmp/$1.dump"' sh "$db"
  in_drill createdb -U "$DRILL_SUPERUSER" "$db"
  in_drill pg_restore -U "$DRILL_SUPERUSER" -d "$db" -j "$RESTORE_JOBS" --exit-on-error "/tmp/$db.dump"
  in_drill rm "/tmp/$db.dump"
  stage_done "restore $db"
done

echo
echo "== Restored databases"
in_drill psql -X -q -U "$DRILL_SUPERUSER" -d postgres -A -F ' | ' -P footer=off -c \
  "SELECT datname, pg_size_pretty(pg_database_size(datname)) AS size FROM pg_database WHERE NOT datistemplate AND datname NOT IN ('postgres', '$DRILL_SUPERUSER')"
if [ -f "$dir/flawchess.dump.age" ]; then
  echo
  echo "== flawchess row counts (compare with the source database at backup time)"
  for table in $COUNT_TABLES; do
    printf '%s | %s\n' "$table" \
      "$(in_drill psql -X -q -U "$DRILL_SUPERUSER" -d flawchess -At -c "SELECT count(*) FROM $table")"
  done
  in_drill psql -X -q -U "$DRILL_SUPERUSER" -d flawchess -A -F ' | ' -P footer=off -c \
    "SELECT max(id) AS max_game_id, max(imported_at) AS newest_import FROM games"
  in_drill psql -X -q -U "$DRILL_SUPERUSER" -d flawchess -At -c \
    "SELECT 'alembic head: ' || version_num FROM alembic_version"
fi
stage_done "checks"

echo
echo "== Timings"
printf '%s' "$timings"
printf '  %-28s %5ds\n' "total" $(($(date +%s) - t_start))

mkdir -p "$(dirname "$DRILL_MARKER")"
printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$remote/$stamp" >"$DRILL_MARKER"
echo
echo "PASS: restore drill of $stamp completed. Recorded in $DRILL_MARKER"
