#!/usr/bin/env bash
# Relaunch scripts/repair_lease_skips.py after a dropped DB connection, so a long prod run
# survives a tunnel drop (the home IP rotates) or a prod reboot with nobody at the keyboard.
# Plain bash only (no setsid, ss or lsof), so it runs under Git Bash on Windows.
#
# Usage (from anywhere; the log path is relative to the repo root):
#   bin/supervise_lease_repair.sh <log> <repair_lease_skips.py args...>
#   bin/supervise_lease_repair.sh temp/lease-repair/full-prod.log repair --db prod --engines 28
# Keep the tunnel up in another terminal with: bin/prod_db_tunnel.sh watch
#
# It relaunches only when the run stopped on a batch that failed with a connection error or a
# lock timeout (a transaction orphaned by a drop). A gate trip, a data mismatch
# (RowCountMismatch, ClassifyMismatch), a finished run or Ctrl-C ends it. The repair resumes
# from its cursor file, so a relaunch repeats at most the batch that was not committed.
set -uo pipefail

if [ $# -lt 2 ]; then
  sed -n '2,14p' "$0"
  exit 2
fi
LOG=$1
shift
cd "$(dirname "$0")/.."

# Longer than the repair's idle_in_transaction_session_timeout (120 s): by the time of the
# relaunch Postgres has ended a transaction the drop orphaned and released its locks.
RELAUNCH_DELAY_S=${RELAUNCH_DELAY_S:-150}
# Relaunches in a row without progress before giving up (about 75 min of outage).
MAX_CONSECUTIVE_RESTARTS=${MAX_CONSECUTIVE_RESTARTS:-30}
# An attempt that ran at least this long made progress: the count in a row starts over.
PROGRESS_RESET_S=1800
# The repair prints "batch failed (<class>: <driver message>); stopping." on a failed batch.
RETRYABLE_CLASSES='ConnectionRefusedError|ConnectionResetError|ConnectionAbortedError|ConnectionDoesNotExistError|TimeoutError|OSError|InterfaceError'
RETRYABLE_MESSAGES='lock timeout|terminating connection|connection is closed|connection was closed|server closed the connection|database system is (starting up|shutting down|in recovery mode)'
RETRYABLE="batch failed \\(($RETRYABLE_CLASSES)|batch failed \\(.*($RETRYABLE_MESSAGES)"

stop_requested=0
trap 'stop_requested=1' INT TERM
attempt_log=$(mktemp)
trap 'rm -f "$attempt_log"' EXIT
mkdir -p "$(dirname "$LOG")"

say() {
  echo "SUPERVISOR $(date -u +%FT%TZ): $*" | tee -a "$LOG"
}

restarts=0
while :; do
  started=$SECONDS
  : > "$attempt_log"
  say "launch: repair_lease_skips.py $* (relaunches in a row: $restarts/$MAX_CONSECUTIVE_RESTARTS)"
  # tee ignores Ctrl-C so the repair can still print while it finishes its batch.
  PYTHONUNBUFFERED=1 uv run python scripts/repair_lease_skips.py "$@" 2>&1 \
    | (trap '' INT; tee -a "$LOG" "$attempt_log")
  rc=${PIPESTATUS[0]}
  if [ "$stop_requested" -eq 1 ]; then
    say "stopped by a signal (exit $rc)"
    exit "$rc"
  fi
  if [ "$rc" -eq 0 ]; then
    say "repair finished (exit 0)"
    exit 0
  fi
  if ! grep -Eq "$RETRYABLE" "$attempt_log"; then
    say "stopped for a reason a relaunch does not fix (exit $rc), see the lines above"
    exit "$rc"
  fi
  if [ $((SECONDS - started)) -ge "$PROGRESS_RESET_S" ]; then
    restarts=0
  fi
  if [ "$restarts" -ge "$MAX_CONSECUTIVE_RESTARTS" ]; then
    say "giving up after $restarts relaunches in a row (exit $rc)"
    exit "$rc"
  fi
  restarts=$((restarts + 1))
  say "connection failure, relaunch in ${RELAUNCH_DELAY_S}s"
  sleep "$RELAUNCH_DELAY_S"
  if [ "$stop_requested" -eq 1 ]; then
    say "stopped by a signal while waiting"
    exit 130
  fi
done
