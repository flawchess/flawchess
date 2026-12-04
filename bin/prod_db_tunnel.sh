#!/usr/bin/env bash
set -euo pipefail

# Open an SSH tunnel to the production PostgreSQL database.
# Forwards local port 15432 to the remote DB on port 5432.
# Usage: bin/prod_db_tunnel.sh         (start tunnel in the background)
#        bin/prod_db_tunnel.sh watch   (foreground, reconnects after a drop: use for long --db prod runs)
#        bin/prod_db_tunnel.sh stop    (stop the background tunnel)

LOCAL_PORT=15432
REMOTE_HOST=127.0.0.1
REMOTE_PORT=5432
SSH_HOST=flawchess
RECONNECT_DELAY_S=5

# The home public IP rotates (seen several times a day), which silently kills a long-lived
# tunnel. Keepalives make ssh notice a dead session within ~45 s and exit instead of leaving
# a port that accepts connections but forwards nothing. ExitOnForwardFailure turns a busy
# local port into an error.
SSH_OPTS=(-o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes)
FORWARD="$LOCAL_PORT:$REMOTE_HOST:$REMOTE_PORT"

port_in_use() {
  lsof -ti :$LOCAL_PORT &>/dev/null
}

if [ "${1:-}" = "stop" ]; then
  if pids=$(lsof -ti :$LOCAL_PORT 2>/dev/null); then
    echo "$pids" | xargs kill 2>/dev/null
    echo "Tunnel stopped."
  else
    echo "No tunnel running on port $LOCAL_PORT."
  fi
  exit 0
fi

if [ "${1:-}" = "watch" ]; then
  if port_in_use; then
    echo "Port $LOCAL_PORT is in use. Stop the background tunnel first: bin/prod_db_tunnel.sh stop"
    exit 1
  fi
  echo "Tunnel localhost:$LOCAL_PORT -> production DB, reconnecting after a drop (Ctrl-C to stop)"
  while :; do
    rc=0
    ssh -N "${SSH_OPTS[@]}" -L "$FORWARD" "$SSH_HOST" || rc=$?
    echo "$(date -u +%FT%TZ) tunnel exited (rc=$rc), reconnecting in ${RECONNECT_DELAY_S}s"
    sleep "$RECONNECT_DELAY_S"
  done
fi

# Check if tunnel is already running
if port_in_use; then
  echo "Tunnel already running on port $LOCAL_PORT."
  exit 0
fi

echo "Opening SSH tunnel to production DB..."
ssh -fN "${SSH_OPTS[@]}" -L "$FORWARD" "$SSH_HOST"

echo "Tunnel open: localhost:$LOCAL_PORT -> production DB"
echo "Stop with: bin/prod_db_tunnel.sh stop"
echo "For long --db prod runs use: bin/prod_db_tunnel.sh watch (reconnects after a drop)"
