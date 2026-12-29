#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
REPO_ROOT="$(pwd)"

# Free the dev ports, but only from processes belonging to THIS checkout.
#
# This used to be `fuser -k 8000/tcp`. macOS ships BSD fuser, which has no
# `-k` and no `<port>/tcp` syntax, so on a Mac the command only ever printed
# its usage text and freed nothing — leaving uvicorn to die with
# "[Errno 48] Address already in use" a hundred lines further down the log.
# lsof behaves the same on macOS and Linux, so the backstop now works on both.
#
# `-sTCP:LISTEN` is not optional: a bare `lsof -ti tcp:5173` also matches
# ESTABLISHED client sockets, which means the browser tab connected to the
# dev server shows up as a "port holder" and would get killed.
#
# A listener that is not ours is reported and fatal, never killed. Port 8000
# is a popular default and another project's server is not this script's to
# terminate; failing fast here beats the old silent-then-confusing failure.
# Ownership is decided by the absolute repo path appearing in the command
# line, which covers both `<repo>/.venv/bin/python <repo>/.venv/bin/uvicorn`
# and `node <repo>/frontend/node_modules/.bin/vite --host`.
#
# Bug fix: a foreign-looking holder only counts once it outlives the grace
# period. uvicorn's listening socket is inheritable and uvloop does not close
# it in subprocesses, so the backend's Stockfish children hold port 8000 too.
# After the pkill below they live on for a moment, and their command line
# (~/.local/stockfish/sf) does not contain the repo path, so a restart failed
# with "held by a process outside this checkout" on our own dying engines.
PORT_FREE_GRACE_SECONDS=10
free_port() {
  local port="$1" label="$2" pid pids cmd
  local deadline=$((SECONDS + PORT_FREE_GRACE_SECONDS))
  while true; do
    pids="$(lsof -ti "tcp:${port}" -sTCP:LISTEN 2>/dev/null || true)"
    [ -z "$pids" ] && return 0
    [ "$SECONDS" -ge "$deadline" ] && break
    for pid in $pids; do
      cmd="$(ps -p "$pid" -o command= 2>/dev/null || true)"
      if [[ "$cmd" == *"$REPO_ROOT"* ]]; then
        kill "$pid" 2>/dev/null || true
      fi
    done
    sleep 0.5
  done
  echo "Error: port ${port} (${label}) is still in use after ${PORT_FREE_GRACE_SECONDS}s:"
  for pid in $pids; do
    cmd="$(ps -p "$pid" -o command= 2>/dev/null || true)"
    echo "  PID ${pid}: ${cmd:-<unknown>}"
  done
  echo "Stop that process (or free the port) before running this script."
  exit 1
}

# Kill existing backend/frontend processes if running. pkill -f can miss
# orphaned uvicorn child processes (--reload spawns a watcher + worker), so
# free_port above remains the backstop for anything still holding the port.
#
# The vite pattern is deliberately scoped to THIS checkout's node_modules
# rather than the bare string "vite". `pkill -f "vite"` matched any process
# with "vite" anywhere in its command line — a parallel-worktree dev server
# (see .claude/skills/parallel-worktree), an editor, even a grep or the
# shell running this script — and silently killed them. The real dev server
# runs as `node <repo>/frontend/node_modules/.bin/vite --host`, so anchoring
# on the absolute repo path kills exactly our own server and nothing else.
#
# Bug fix: the uvicorn pattern names port 8000. The bare "uvicorn app.main:app"
# also killed the benchmark backend on :8001 (bin/run_benchmark_backend.sh),
# which is meant to run next to this one. A dev server started by hand without
# --port still holds 8000 under this repo's path, so free_port stops it.
pkill -f "uvicorn app\.main:app .*--port 8000" 2>/dev/null || true
pkill -f "${REPO_ROOT}/frontend/node_modules/.bin/vite" 2>/dev/null || true
free_port 8000 backend
free_port 5173 frontend

# Fail fast if a local postgres process is already holding port 5432.
# Docker's port-forward shows up as "com.docke", not "postgres", so this
# correctly distinguishes a conflicting system Postgres from Docker itself.
if lsof -ti :5432 2>/dev/null | xargs -I{} ps -p {} -o comm= 2>/dev/null | grep -qi "postgres"; then
  echo "Error: a local PostgreSQL process is already listening on port 5432."
  echo "Stop your local PostgreSQL service before running this script."
  exit 1
fi

# Ensure dev database is running
echo "Starting dev database..."
docker compose -f docker-compose.dev.yml -p flawchess-dev up -d
until docker compose -f docker-compose.dev.yml -p flawchess-dev exec db pg_isready -U postgres -q 2>/dev/null; do
  sleep 1
done

# Install backend dependencies.
# Include the isolated maia-inference group to mirror CI and the backend Dockerfile
# (both sync it). A bare `uv sync` prunes it on every start, which breaks the pre-push
# `ty check` on app/services/maia_engine.py's deferred onnxruntime/numpy imports.
echo "Installing backend dependencies..."
uv sync --group maia-inference

# Run database migrations
echo "Running migrations..."
uv run alembic upgrade head

# Seed openings if table is empty (first-time setup only — skips instantly otherwise)
OPENINGS_COUNT=$(PGPASSWORD=postgres psql -h localhost -p 5432 -U postgres -d flawchess -tAc "SELECT COUNT(*) FROM openings" 2>/dev/null || echo "0")
if [ "$OPENINGS_COUNT" -eq 0 ]; then
  echo "Seeding openings table..."
  uv run python -m scripts.seed_openings
fi

# Seed cohort CDF if table is empty (first-time setup only — skips instantly otherwise)
COHORT_CDF_COUNT=$(PGPASSWORD=postgres psql -h localhost -p 5432 -U postgres -d flawchess -tAc "SELECT COUNT(*) FROM benchmark_cohort_cdf" 2>/dev/null || echo "0")
if [ "$COHORT_CDF_COUNT" -eq 0 ]; then
  echo "Seeding cohort CDF table..."
  uv run python -m scripts.seed_cohort_cdf
fi

# Stockfish binary for local dev. Prod bakes the pinned sf_18 AVX2 binary into
# the backend image (see Dockerfile); locally we install the identical binary
# to ~/.local/stockfish/sf via bin/install_stockfish.sh. The installer is
# idempotent — once the pinned version is on disk, re-runs are a no-op.
echo "Ensuring Stockfish is installed..."
bin/install_stockfish.sh
export STOCKFISH_PATH="${STOCKFISH_PATH:-$HOME/.local/stockfish/sf}"

# Start backend
echo "Starting backend..."
# Bug fix: without --reload-dir it watches the whole repo, so a commit in a worktree under
# .claude/worktrees restarted this server in the middle of a Sparring game ("Graded too late").
uv run uvicorn app.main:app --reload --reload-dir app --port 8000 &
BACKEND_PID=$!

# Start frontend
echo "Starting frontend..."
cd frontend
npm install --no-audit --no-fund
npm run dev:mobile &
FRONTEND_PID=$!
cd ..

echo ""
echo "Backend:  http://localhost:8000"
echo "Frontend: http://localhost:5173"
echo ""
echo "PIDs: backend=$BACKEND_PID frontend=$FRONTEND_PID"
echo "Press Ctrl+C to stop both."

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; exit" INT TERM
wait
