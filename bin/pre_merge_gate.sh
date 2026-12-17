#!/usr/bin/env bash
# Pre-merge gate: run before every squash-merge that integrates real work into main.
# Replaces pre-merge CI. Stops at the first failure. Formatting and autofixable lint are
# applied, not only checked; the last line says whether files changed and need a commit.
# Works from any worktree: missing dependencies are installed first.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
# A venv activated in another checkout would only add uv warnings here.
unset VIRTUAL_ENV

step() { printf '\n=== %s\n' "$*"; "$@"; }
tree_state() { git diff HEAD | git hash-object --stdin; }

before="$(tree_state)"

# onnxruntime/numpy live in this group; without it ty reports phantom import errors.
step uv sync --locked --inexact --group maia-inference
[ -d frontend/node_modules ] || (cd frontend && step npm ci)

step uv run ruff format app/ tests/ scripts/ analysis/
step uv run ruff check . --fix
step uv run ty check app/ tests/ scripts/
step uv run --project analysis --with ty ty check analysis/
step uv run python scripts/check_function_size.py app/ --fail-over-depth 4
step uv run pytest -n auto -x

cd frontend
step npm run lint
step npm run build
step npm test -- --run
step npm run knip
cd ..

if [ "$before" = "$(tree_state)" ]; then
  printf '\nGATE PASSED, no files modified\n'
else
  printf '\nGATE PASSED, but it modified files: commit them with a style(...) or chore(...) prefix\n'
  git status --short
fi
