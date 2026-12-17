# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**Scoped rules live next to the code** and load automatically when you work there:
- `frontend/CLAUDE.md` — React/TypeScript rules (styling, testids, Umami, frontend Sentry)
- `stories/CLAUDE.md` — public data stories at stories.flawchess.com (`stories/`)

**Reference docs** (read on demand, not preloaded):
- `docs/production-runbook.md` — prod server commands, Postgres tuning values, infra notes
- `docs/git-workflow.md` — release promotion, hotfix flow, changelog/milestone-close checklist
- `docs/dev-tooling.md` — script inventory, DB MCP servers, dev clock

## Project

FlawChess — a free, open-source chess analysis platform at flawchess.com. Tagline: "Engines are flawless, humans play FlawChess."

Users import their games from chess.com and/or lichess and analyze win/draw/loss (WDL) rates by board position using Zobrist hashes. This solves inconsistent opening categorization on existing platforms: instead of named openings, FlawChess matches positions exactly. The product covers openings, endgames, time management, tactics, and spaced-repetition training.

Full feature list: see `README.md`.

## Tech Stack

- **Backend**: FastAPI 0.141.x, Python 3.14, uv, Uvicorn
- **Frontend**: React 19 + TypeScript + Vite 8, react-chessboard 5.x, chess.js, TanStack Query, Tailwind CSS
- **Database**: PostgreSQL (asyncpg). No SQLite.
- **ORM**: SQLAlchemy 2.x async (`select()` API, not legacy 1.x) + Alembic + asyncpg
- **Auth**: FastAPI-Users
- **HTTP client**: httpx async only — never use `requests` or `berserk`
- **Chess logic**: python-chess 1.11.x
- **LLM**: pydantic-ai (Anthropic + Google providers) for narrated insights
- **Validation**: Pydantic v2 throughout

## Commands

```bash
# Dev database (PostgreSQL 18 in Docker — required before running backend or tests)
docker compose -f docker-compose.dev.yml -p flawchess-dev up -d

# Backend
uv sync                                   # Install dependencies from lockfile
uv run uvicorn app.main:app --reload      # Dev server
uv run pytest -n auto                     # FULL suite — always use -n auto locally (~2x faster)
uv run pytest tests/test_foo.py::test_bar # Single test (serial; -n auto is pointless for one test)
uv run ruff check . / uv run ruff format .
uv run ty check app/ tests/ scripts/                    # Type check, zero errors required
uv run --project analysis --with ty ty check analysis/  # analysis/ has its own venv
uv run alembic upgrade head
uv run alembic revision --autogenerate -m "description"

# Frontend
npm install / npm run dev / npm run build / npm run lint / npm test

# CI/CD
gh run list
gh run view <run-id> --log-failed
gh run watch <run-id> --exit-status   # `gh pr checks --watch` exits 0 even on failures
```

**Test isolation**: each pytest session (each xdist worker) clones its own PostgreSQL database from a migrated, openings-seeded template that auto-refreshes when the Alembic head or the openings seed changes, so no manual template rebuild is needed after a migration (see `tests/conftest.py`). xdist DB names carry the run's `PYTEST_XDIST_TESTRUNUID`, so concurrent `-n auto` sessions from different worktrees or agents don't collide; DBs left by a killed run are swept at the next session start (only `flawchess_test_%` DBs with zero connections, never the template). Two concurrent 16-worker sessions peak near 140 connections, above Postgres' default 100: the dev DB runs with `max_connections=300` (`docker-compose.dev.yml`; recreate the container with the `up -d` command above after pulling the change). Isolation covers the database only, not shared files or ports. CI runs `-n 4` (since 2026-12-17, replacing the serial runs of D-02). A parallel run can hide tests that interfere with each other, so a failure that comes and goes with the worker split is an isolation bug: reproduce it with a serial `uv run pytest`.

### Pre-merge gate (MANDATORY before squash-merging to `main`)

```bash
bin/pre_merge_gate.sh   # format, lint, types, nesting depth, full backend and frontend suites
```

It replaces pre-merge CI, stops at the first failure, and works from any worktree. If it reports that it modified files, commit them with a `style(...)`/`chore(...)` prefix.

## Scripts & tooling

Full inventory in `docs/dev-tooling.md`. The rules that matter without looking:

- **`bin/deploy.sh` is the only sanctioned deploy path.** Never deploy by direct SSH.
- **`bin/reset_db.sh` destroys the dev DB — DO NOT RUN WITHOUT EXPLICIT PERMISSION FROM THE USER.** Never make a plan or a test depend on a reset; work against the existing DB.
- **`scripts/gen_*.py`** regenerate committed `frontend/src/generated/*` files. CI fails on drift, so re-run after editing a source registry.
- Three query-only PostgreSQL MCP servers exist: `flawchess-db` (dev), `flawchess-prod-db` (needs `bin/prod_db_tunnel.sh`), `flawchess-benchmark-db` (needs `bin/benchmark_db.sh start`).
- Time-dependent endpoints must take `now_utc` from the `dev_now_utc` dependency (`app/core/dev_clock.py`), never `datetime.now()` inline.

## Architecture

### Backend layout

```
routers/          # HTTP layer only — no business logic
services/         # Business logic (import, analysis)
repositories/     # DB access (no SQL in services)
```

**Router convention** — always `APIRouter(prefix="/resource", tags=["resource"])` with relative paths in decorators. Never embed the resource prefix in individual route paths:

```python
router = APIRouter(prefix="/openings", tags=["openings"])
@router.post("/positions", ...)   # CORRECT — not "/openings/positions"
```

**Shared query filters** — `app/repositories/query_utils.py` contains `apply_game_filters()`, the single implementation for time control, platform, rated, opponent type, recency, and color filtering. All repositories import from there. Never duplicate filter logic in individual repositories.

### Database design rules

- **Foreign key constraints are mandatory.** Every column referencing another table's primary key must use `ForeignKey()` with an explicit `ondelete` policy (typically `CASCADE` for user-owned data). Never use bare integer columns as implicit references.
- **Unique constraints for natural keys** — add a `UniqueConstraint` for any business-level uniqueness, e.g. one import job per user+platform, one game per user+platform+platform_game_id.
- **Use appropriate column types** — don't use BIGINT where SmallInteger suffices.
- **Avoid native PostgreSQL `ENUM`** (evolving it is awkward and Alembic ignores enum changes). Pick by row count: high-cardinality tables (`game_positions`, `game_flaws`) use `SMALLINT` backed by a Python `IntEnum` + `CHECK (col IN (...))`; low-volume domain columns (status, platform, TC bucket) use `TEXT` + `CHECK`, or a lookup table + FK if the value carries metadata. Align existing columns with this when you touch them.

### Import pipeline

Background async tasks (not blocking the API). chess.com fetches monthly archives sequentially with rate-limit delays. lichess streams NDJSON line-by-line. Both normalize to a unified schema before storage.

## Version Control

**GitLab Flow** (adopted 2026-05-16): `main` is the integration trunk, the long-lived `production` branch is exactly what is deployed. Details, hotfix flow, and the changelog/milestone-close checklist: `docs/git-workflow.md`.

- **`main`** — feature/phase work branches off `main` and merges back via **local squash-merge** (`git merge --squash <branch>`, then delete the branch), not a GitHub PR; the round-trip is too slow. `main` may contain unreleased work; pushing to `main` never deploys.
- **The full pre-merge gate runs once, right before each squash-merge that integrates real work.** A subset run is not acceptable at that point. It is NOT a per-commit tax: incremental feature-branch commits and small direct `main` commits run only the relevant tests (or none for trivial no-logic changes).
- **`production`** — tracks the exact commit in prod. Never commit directly to it; only merges from `main` or `hotfix/*`. Every release goes `main → production` via PR, then `bin/deploy.sh` (or the `/deploy` skill).
- **Changelog is not optional.** Append user-facing bullets under `## [Unreleased]` in `CHANGELOG.md` when a phase merges to `main`; never cut a release without a matching entry.

## Project Management

Vanilla Claude Code with a written record in `.planning/`. Artifacts up to Phase 263 come from Open GSD (uninstalled) and stay as history. The rules below fix what gets recorded and what must be true at a merge. How to plan, research, split and order the work is up to you.

**Record** (what was done and why):

- **Seeds** (`.planning/seeds/`) hold ideas. Refine a seed in place, never start a second document for the same idea. `/explore` shapes one; `/grill-me` runs only when the owner starts it.
- **Promotion**, on the owner's word: `.planning/phases/NNN-slug/`, an entry in `ROADMAP.md`, a "Promoted" line in the seed, and a `phase/NNN-slug` branch.
- **`CONTEXT.md` before code**: locked decisions with their reasons, what is deferred, and numbered **acceptance criteria** (observable outcomes, each mapped to a test or a named manual check).
- **`SUMMARY.md` at the end**: what shipped, the evidence for each criterion ("implemented" is not evidence), deviations from CONTEXT with the reason, what was learned, what is deferred. Owner or device legs that stay open go into `UAT.md`.
- **`STATE.md`**: current position and open threads, updated together with `SUMMARY.md`.
- **Context is lost** at `/clear` and at compaction. Decisions and progress that must survive go into the phase folder first.
- **Milestones** are labels over a range of releases, written into `MILESTONES.md` after the fact.
- **Small work** (a fix, a tweak, a tooling change) is a direct commit on `main` or a short branch. The commit message and the changelog bullet are the record.
- **Data gaps**: a bug or oversight that left stored data missing or wrong (prod or benchmark) gets an entry in `.planning/DATA-GAPS.md` right away, in the format described there, and its State is kept current. Feature backfills of new columns are not incidents.

**A phase merges only with** (`/close-phase` runs these in order):

- user-facing changes exercised in the running app, by you; hardware legs and the deploy call stay with the owner
- an independent review by a fresh context, deeper for migrations, eval and scoring logic, and anything that writes prod data
- for every bug fix, a test that fails without the fix
- an owner spot-check of judgement outputs (labels, tags, scores, copy)
- `SUMMARY.md`, a `CHANGELOG.md` bullet, and a green pre-merge gate

**Scope**: do not add unplanned features, refactors, or improvements. If something seems needed but isn't planned, flag it or capture a seed.

## User Context

- Data scientist, 20 years web dev experience, Python expert, proficient with FastAPI
- Not a frontend specialist but comfortable with React

## Communication Style

- **No sycophancy** — never open with hollow praise ("Great question!"). Get straight to substance.
- **Challenge ideas constructively** — if an instruction or approach has flaws, trade-offs, or better alternatives, say so directly with reasoning. Don't just agree and execute.
- **Flag over-engineering and scope creep** — push back when a request adds unnecessary complexity or drifts from the goal.
- **Be honest about uncertainty** — say "I'm not sure" or "this might not work because…" rather than presenting guesses as facts.
- **Disagree and commit** — after raising concerns, respect the user's final call and execute fully.
- **Use em-dashes sparingly** in prose, chat, commits, PRs, and UI copy — they read as an AI tell. Prefer commas, periods, parentheses, or colons; one per paragraph is plenty. Not a hard rule for code comments or existing files.

## Coding Guidelines

Apply to both stacks. Frontend-only rules: `frontend/CLAUDE.md`.

- **No magic numbers** — extract thresholds, limits, and config values into named constants: `const MIN_GAMES_FOR_COLOR = 10`, not a bare `10` in a conditional.
- **Type safety** — leverage TypeScript's type system and Python type hints fully. Avoid `any`; give explicit types for function signatures, props, and return values. Prefer discriminated unions over loose string types. **Never use bare `str` for a fixed set of values** — use `Literal["a", "b", "c"]` in Pydantic schemas, function signatures, and return types, in both schemas and service/repository parameters.
- **ty compliance** — all backend code must pass `uv run ty check app/ tests/ scripts/` with zero errors; ty runs in CI between ruff and pytest and blocks the build.
  - Add explicit return type annotations on all functions.
  - Pydantic models at system boundaries (external API input/output), TypedDicts for internal structured data (filter params, accumulators). See `app/schemas/normalization.py` and `app/services/stats_service.py`.
  - Suppress with `# ty: ignore[rule-name]` (not `# type: ignore`) only where unfixable (SQLAlchemy forward refs, FastAPI-Users generics). Always include the rule name and a brief reason.
- **Comment bug fixes** — add a comment at the fix site explaining what broke and why, so future readers don't have to dig through git history.
- **Nesting depth <= 4** inside any function body, gated by `scripts/check_function_size.py` (backend `app/`) and eslint `max-depth` (frontend). Fix a new breach; never baseline it. Function length and cognitive complexity are not gated: don't split cohesive code to satisfy a metric.

## Error Handling & Sentry (backend)

Sentry is initialized in `app/main.py`. Dashboard: https://flawchess.sentry.io (org/project `flawchess`, ID `4511084868272208`, region de.sentry.io). Frontend rules: `frontend/CLAUDE.md`.

- **Always call `sentry_sdk.capture_exception()`** in every non-trivial `except` block in `app/services/` and `app/routers/`. Logging alone does NOT reach Sentry.
- **Skip trivial/expected exceptions** — `ValueError` from parsing user input (e.g. time control strings), `UserAlreadyExists` from FastAPI-Users, and similar expected conditions are not bugs.
- **Retry loops: capture on the last attempt only** — for chess.com/lichess API retries, don't capture each transient failure. Let the final exception propagate to the top-level handler, which captures it once.
- **Never embed variables in error messages** — this fragments Sentry grouping. Pass variable data via `set_context()` / `set_tag()`:
  ```python
  # WRONG — each job_id creates a separate Sentry issue
  raise RuntimeError(f"Import failed for job {job_id}")

  # RIGHT — preserves grouping
  sentry_sdk.set_context("import", {"job_id": job_id, "user_id": user_id})
  sentry_sdk.capture_exception(exc)
  ```
- **Tags for filterable dimensions** — `source` (import/api/auth), `platform` (chess.com/lichess). `set_context` for structured data (job_id, game_id, user_id).

## Critical Constraints

- **Never use `asyncio.gather` on the same `AsyncSession`** — SQLAlchemy's `AsyncSession` is not safe for concurrent use from multiple coroutines. A single session uses one DB connection, so gather provides no concurrency benefit anyway. Execute queries sequentially within the same session.
- Always use `httpx.AsyncClient` for external HTTP calls — `requests` blocks the event loop.
- lichess `since`/`until` parameters use millisecond timestamps, not seconds.
- Only import `Standard` variant games — filter out Chess960, crazyhouse, etc.
- Time control bucketing: <180s = bullet, <600s = blitz, <=1800s = rapid, else classical (based on estimated game duration).
- PGN parsing: wrap per-game in try/except, handle `UnicodeDecodeError`, loop `read_game()` until `None` for multi-game strings.
- Use `board.board_fen()` (piece placement only), not `board.fen()` (includes castling/en passant), when comparing positions.
- chess.com requires a `User-Agent` header; fetch archives sequentially with 100-300ms delays.
- API responses never expose internal hashes — return FEN for display.
