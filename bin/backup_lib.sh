#!/usr/bin/env bash
# Shared helpers for the offsite DB backup scripts (bin/backup_db.sh,
# bin/restore_drill.sh, bin/health_check.sh). Sourced, never executed.
#
# A backup is one folder per run, named by its UTC start time, in an rclone
# remote:
#   <remote>/2026-11-28T0015Z/flawchess.dump.age
#   <remote>/2026-11-28T0015Z/umami.dump.age
#   <remote>/2026-11-28T0015Z/globals.sql.age
#   <remote>/2026-11-28T0015Z/MANIFEST.txt
# MANIFEST.txt is uploaded last and is the only proof that a backup is
# complete: a streamed upload cannot be retracted, so a dump that died halfway
# leaves a truncated object behind. Everything that reads backups must go
# through the manifest helpers below, never through the dump files themselves.

BACKUP_MANIFEST_NAME="MANIFEST.txt"
# Folder names are UTC start times; the format sorts chronologically as text.
BACKUP_STAMP_FORMAT="+%Y-%m-%dT%H%MZ"
BACKUP_STAMP_GLOB="[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9][0-9][0-9]Z"

# backup_load_conf <path>: source the config file and export RCLONE_CONFIG.
# The file defines DAILY_REMOTE and MONTHLY_REMOTE (rclone paths such as
# "b2:flawchess-db-daily"), and per script AGE_RECIPIENT or AGE_IDENTITY_CMD.
backup_load_conf() {
  local conf="$1"
  if [ ! -r "$conf" ]; then
    echo "backup config not readable: $conf" >&2
    return 1
  fi
  # shellcheck disable=SC1090
  source "$conf"
  : "${DAILY_REMOTE:?DAILY_REMOTE missing in $conf}"
  : "${MONTHLY_REMOTE:?MONTHLY_REMOTE missing in $conf}"
  if [ -n "${RCLONE_CONFIG:-}" ]; then export RCLONE_CONFIG; fi
}

# backup_list_stamps <remote>: complete backups (folders holding a manifest),
# oldest first, one stamp per line. Prints nothing for an empty remote.
backup_list_stamps() {
  local remote="$1"
  rclone lsf -R --files-only \
    --include "/${BACKUP_STAMP_GLOB}/${BACKUP_MANIFEST_NAME}" "$remote" \
    | sed "s|/${BACKUP_MANIFEST_NAME}\$||" | sort
}

# backup_is_stamp <string>: true for a well-formed backup folder name.
backup_is_stamp() {
  # shellcheck disable=SC2053  # the right side is a glob on purpose
  [[ "$1" == $BACKUP_STAMP_GLOB ]]
}

# backup_stamp_epoch <stamp>: the stamp as seconds since the epoch.
backup_stamp_epoch() {
  local stamp="$1"
  date -u -d "${stamp:0:10} ${stamp:11:2}:${stamp:13:2}" +%s
}
