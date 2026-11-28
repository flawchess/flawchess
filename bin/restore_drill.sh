#!/usr/bin/env bash
# Restore drill for the offsite DB backups (Phase 265). Runs on the owner's PC:
# downloads one backup from B2, checks it against its manifest, restores it
# into a throwaway Postgres container of the prod image, prints row counts and
# how long each stage took, then removes the container and the download.
#
# It never touches production or the dev database. The age private key is read
# once from AGE_IDENTITY_CMD (for example `op read ...`) into memory and never
# written to disk. A real disaster restore follows the same steps by hand, see
# docs/restore-runbook.md.
#
# Usage: bin/restore_drill.sh [--monthly] [--keep] [--notify] [STAMP]
#        bin/restore_drill.sh install    install + enable the monthly timer
#   STAMP      backup folder, e.g. 2026-11-28T0015Z (default: the newest)
#   --monthly  take it from the monthly bucket instead of the daily one
#   --keep     leave the container (and the download) in place for a look
#   --notify   desktop notification and phone push (ntfy) with the result;
#              what the timer uses
#
# The timer (systemd user unit) makes the drill due at 19:00 Zurich on the 1st.
# 1Password asks for approval before it hands out the age key, so with --notify
# the drill first waits (up to three days) until the screen is unlocked, then
# asks, and asks again later if the prompt went unanswered. Only the result is
# pushed to the phone.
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
UNIT="flawchess-restore-drill"
TIMER_SCHEDULE="*-*-01 19:00 Europe/Zurich"
NETWORK_WAIT_S=300
NETWORK_POLL_S=10
# Waiting for the owner (--notify): how long to wait for an unlocked screen,
# how often to look, how many times to ask 1Password, and the pause after an
# unanswered prompt.
PRESENCE_WAIT_S=259200
PRESENCE_POLL_S=30
KEY_PROMPT_TRIES=3
KEY_PROMPT_RETRY_S=900
# Same private topic as the morning health check (bin/morning_health_check.sh
# setup-push creates it); the push carries only the result line.
NTFY_SERVER="https://ntfy.sh"
NTFY_TOPIC_FILE="$HOME/.config/flawchess/ntfy-topic"

install_timer() {
  local dir="$HOME/.config/systemd/user" root
  root=$(pwd)
  mkdir -p "$dir"
  cat >"$dir/$UNIT.service" <<UNIT_EOF
[Unit]
Description=FlawChess monthly DB restore drill

[Service]
Type=oneshot
WorkingDirectory=$root
ExecStart=$root/bin/restore_drill.sh --notify
TimeoutStartSec=infinity
UNIT_EOF
  cat >"$dir/$UNIT.timer" <<UNIT_EOF
[Unit]
Description=FlawChess monthly DB restore drill (19:00 Zurich on the 1st)

[Timer]
OnCalendar=$TIMER_SCHEDULE
# PC off or asleep at that moment -> run once as soon as it is back.
Persistent=true

[Install]
WantedBy=timers.target
UNIT_EOF
  systemctl --user daemon-reload
  systemctl --user enable --now "$UNIT.timer"
  systemctl --user list-timers "$UNIT.timer" --no-pager
}

if [ "${1:-}" = "install" ]; then
  install_timer
  exit 0
fi

# The timer runs outside the desktop session's environment; point at its bus.
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus}"

# notify <desktop urgency> <ntfy priority or "none"> <title> <body>
notify() {
  notify-send --urgency="$1" --app-name="FlawChess" "$3" "$4" 2>/dev/null || true
  if [ "$2" != "none" ] && [ -s "$NTFY_TOPIC_FILE" ]; then
    curl -s -o /dev/null -m 15 -H "Title: $3" -H "Priority: $2" -d "$4" \
      "$NTFY_SERVER/$(cat "$NTFY_TOPIC_FILE")" || true
  fi
}

# screen_locked: true while the Cinnamon screensaver / lock screen is up. On a
# desktop without that service the call fails, which counts as "not locked",
# so the drill then asks right away as it did before.
screen_locked() {
  gdbus call --session --dest org.cinnamon.ScreenSaver --object-path /org/cinnamon/ScreenSaver \
    --method org.cinnamon.ScreenSaver.GetActive 2>/dev/null | grep -q true
}

# wait_for_owner: block until the screen is unlocked. An unlocked screen is not
# proof that somebody is looking at it, hence the retries in fetch_identity.
wait_for_owner() {
  local waited=0
  while screen_locked; do
    if [ "$waited" -ge "$PRESENCE_WAIT_S" ]; then return 1; fi
    sleep "$PRESENCE_POLL_S"
    waited=$((waited + PRESENCE_POLL_S))
  done
}

# fetch_identity: put the age private key into $identity. Fetched once, up
# front and into memory: 1Password asks for approval per request when called
# from a timer, and a slow download must not outlast that approval.
fetch_identity() {
  local try
  if ! $notify_result; then
    identity=$(eval "$AGE_IDENTITY_CMD")
    return
  fi
  for try in $(seq 1 "$KEY_PROMPT_TRIES"); do
    stage="waiting for an unlocked screen to ask 1Password"
    wait_for_owner || return 1
    stage="asking 1Password for the age key (prompt not approved, try $try of $KEY_PROMPT_TRIES)"
    notify normal none "FlawChess restore drill is due" \
      "Approve the 1Password prompt. The drill then runs by itself for about 15 minutes."
    if identity=$(eval "$AGE_IDENTITY_CMD"); then return 0; fi
    if [ "$try" -lt "$KEY_PROMPT_TRIES" ]; then sleep "$KEY_PROMPT_RETRY_S"; fi
  done
  return 1
}

monthly=false
keep=false
notify_result=false
stamp=""
# What the drill was doing when it stopped, for the failure notification.
stage="starting"
for arg in "$@"; do
  case "$arg" in
    --monthly) monthly=true ;;
    --keep) keep=true ;;
    --notify) notify_result=true ;;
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
  local rc=$?
  if $notify_result && [ "$rc" -eq 0 ]; then
    notify normal default "FlawChess restore drill: PASS" \
      "Backup ${stamp:-?} restored in $(($(date +%s) - t_start))s."
  elif $notify_result; then
    notify critical high "FlawChess restore drill: FAIL" \
      "Stopped while: $stage. Re-run bin/restore_drill.sh by hand."
  fi
  if $keep; then
    echo "Kept: container $CONTAINER, download ${dir:-none}"
    return
  fi
  docker rm -f -v "$CONTAINER" >/dev/null 2>&1 || true
  if [ -n "${dir:-}" ]; then rm -rf "$dir"; fi
}

in_drill() { docker exec -i "$CONTAINER" "$@"; }
# The identity is held in a shell variable (see below), never in a file.
# printf through a process substitution, not a here-string: bash may back
# here-strings with a temp file.
decrypt() { age -d -i <(printf '%s\n' "$identity") "$1"; }

trap cleanup EXIT
if $notify_result; then
  # After a boot or resume the network can lag; Persistent=true fires right away.
  stage="waiting for the network"
  waited=0
  until curl -s -o /dev/null -m 5 https://api.backblazeb2.com; do
    if [ "$waited" -ge "$NETWORK_WAIT_S" ]; then exit 1; fi
    sleep "$NETWORK_POLL_S"
    waited=$((waited + NETWORK_POLL_S))
  done
fi

stage="asking 1Password for the age key"
fetch_identity
printf '%s\n' "$identity" | age-keygen -y >/dev/null
# The clock for the timings starts once the key is there, not while waiting.
t_start=$(date +%s)
t_stage=$t_start

stage="listing backups in $remote"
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

echo "== Restore drill: $remote/$stamp into $image"
docker rm -f -v "$CONTAINER" >/dev/null 2>&1 || true
mkdir -p "$dir"
stage="downloading $stamp"
# Progress output only for a person watching; it floods the journal otherwise.
progress=()
if [ -t 1 ]; then progress=(--progress); fi
rclone copy "${progress[@]}" "$remote/$stamp" "$dir"
stage_done "download"

if [ ! -f "$dir/$BACKUP_MANIFEST_NAME" ]; then
  echo "FAIL: $stamp has no manifest, so it is not a complete backup" >&2
  exit 1
fi
stage="verifying checksums"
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

stage="starting the drill container"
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
stage="decrypting the roles file"
decrypt "$dir/globals.sql.age" >/dev/null
decrypt "$dir/globals.sql.age" \
  | in_drill psql -X -q -U "$DRILL_SUPERUSER" -d postgres >/dev/null 2>"$dir/globals.err" || true
echo "roles restored ($(grep -c ERROR "$dir/globals.err" || true) ignorable errors)"

# Only files the manifest lists (and that were verified above) are restored.
for name in $(grep -v '^#' "$dir/$BACKUP_MANIFEST_NAME" | cut -d' ' -f1 | grep '\.dump\.age$'); do
  dump="$dir/$name"
  db=$(basename "$dump" .dump.age)
  stage="restoring $db"
  echo "restoring $db ..."
  # Decrypted into the throwaway container so pg_restore can run in parallel
  # (it cannot from a pipe). The plaintext goes away with the container.
  decrypt "$dump" | in_drill sh -c 'cat > "/tmp/$1.dump"' sh "$db"
  in_drill createdb -U "$DRILL_SUPERUSER" "$db"
  in_drill pg_restore -U "$DRILL_SUPERUSER" -d "$db" -j "$RESTORE_JOBS" --exit-on-error "/tmp/$db.dump"
  in_drill rm "/tmp/$db.dump"
  stage_done "restore $db"
done

stage="checking the restored databases"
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
