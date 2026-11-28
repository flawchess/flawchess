# Quality Assessment — `flawchess` — chess analysis platform that ranks moves by practical human score, not engine truth

| Field  | Value |
|--------|-------|
| Date   | 2026-11-28 |
| Scope  | `/home/aimfeld/Projects/Games/flawchess`: ≈284,200 code LOC Python (`app/` 66,700, `tests/` 155,600, `scripts/` 45,800, `alembic/` 9,200, `analysis/` 6,900), ≈171,400 code LOC TypeScript/TSX (application source in `app/`+`frontend/src` non-test: 149,100 incl. Python), ≈6,500 SQL; 296 backend test files plus 394 frontend test files; 8,881 tracked files |
| Author | Claude (Opus 5.5) via the `codebase-audit:report` skill (v0.5.0) |
| Method | Static analysis of the repository at commit `d8a0acffd` on branch `main`, plus both test suites executed. Backend: 7,101 passed / 7,109 (8 skipped), 95% coverage. Frontend: 7,084 passed / 7,084, 88.4% statement coverage, see §1. Prior report: `flawchess_quality_assessment_2026-09-04.md` (commit `9b099f57c`, 1,433 commits ago); every one of its 23 findings was re-checked and its status is given in §5. |

**Context.** FlawChess is a free, open-source (AGPL-3.0) chess analysis platform at flawchess.com. Users import their games from chess.com and lichess; positions are matched by 64-bit Zobrist hash instead of opening names, and the app computes win/draw/loss rates, blunder and tactic tagging, endgame conversion, time management, spaced-repetition training, weekly Train leaderboards, and LLM-narrated insights from the user's own games. An in-browser engine fuses Stockfish WASM with Maia ONNX human-move prediction to rank moves by expected practical score, and drives the bot personas. Stack: FastAPI on Python 3.14, SQLAlchemy 2 async, PostgreSQL 18.6, React 19 / TypeScript 6 / Vite 8 PWA, deployed with Docker Compose on a single Hetzner VM behind Caddy and Cloudflare, plus a volunteer fleet of remote Stockfish workers. GitLab Flow (`main` → `production`). One human maintainer, 4,844 commits since 2026-03-11.

---

## Method & Limitations

**What this is.** A senior-engineer static review of a git repo at a specific commit, produced by Claude via the `codebase-audit:report` skill in minutes. Every non-trivial claim cites `file:line` so a reviewer can verify each finding in under a minute.

**What this is not.** Not a formal audit. No interviews with the development team. No legal or professional accountability. No ISO 25010 weighted-scoring methodology. No dynamic penetration testing or load testing. Use this as a first-pass engineering review, not as a substitute for an investor-grade or compliance-grade assessment.

**Confidence levels.** Each finding in the §5 Findings Register is tagged with one of three confidence levels (applies to individual *claims*):

- **Verified** — claim backed by end-to-end reading of the cited file(s).
- **Likely** — claim backed by spot-check of representative files, or strongly implied by configuration.
- **Inferred** — claim backed by absence of contrary evidence (e.g., "no `.github/workflows/` found → no CI"). Inferred ≠ wrong, but is the most likely to miss something the repo's maintainers know that the static analysis cannot see.

**Section assessability.** Each row in §1 Summary Stats carries one of three assessability tiers (applies to *whole sections* — a step above claim-level confidence):

- **Measured** — we ran the tool or parsed the artifact (e.g., coverage artifact exists and was read; tests were executed).
- **Inferred from artifacts** — we read configs and lockfiles but didn't execute anything (e.g., "Dependabot configured" from `.github/dependabot.yml` presence; "Maintainability-test design" from test-file shape without running them).
- **Not assessable without setup** — the probe requires tooling or deps that aren't installed in this environment. State what *would* be needed to upgrade the row to Measured (e.g., "install `node_modules/` then re-run with `SIGNAL_TEST_DEPS_INSTALLED=yes`").

A finding sourced from a "Not assessable" section must not exceed **Inferred** in §5.

**Environment tier.** `warm` — LOC tool on PATH and at least one test runner has its deps installed. No §1 row reads `Not assessable without setup`. One extra data source was used and is cited where relevant: the Sentry MCP (unresolved production issues, last 14 days).

**Dynamic validation.** Backend suite: 7,101 passed / 8 skipped / 0 failed, 95% line coverage, 155.5 s under `-n auto` on 16 cores. Frontend suite: 7,084 passed / 7,084 in 394 files, 0 failed, 88.42% statements / 90.51% lines / 83.62% branches / 84.20% functions, 104.8 s. The working tree was identical before and after both runs (`git status --porcelain` diffed empty). Additionally the nesting-depth gate (`scripts/check_function_size.py app/ --fail-over-depth 4`) exited 0 with "1718 functions scanned, no breaches". Results are separate from the Maintainability grade, which reflects test-suite design, not runtime pass/fail.

**Grade rubric.** A = best-practice everywhere. B = solid with small known gaps. C = works but has real rough edges. D = risky, don't ship. F = broken or absent. `+` / `−` denote half-steps; a dimension drops one tier for each missing obvious element (no backups, no deps automation, etc.). See the §2 Executive Summary table for the per-dimension grades.

---

## 1. Summary Stats

| Metric | Value | Notes |
|---|---|---|
| Total code LOC | ≈511,500 (all languages incl. JSON) / ≈470,000 excl. JSON | Measured (tokei). Python 284,172 / TSX 96,388 / TypeScript 75,013 / JavaScript 14,061 / SQL 6,512 / Shell 1,244. Application source proper: `app/` 66,701 Python; `frontend/src` non-test, non-generated ≈81,700 TS/TSX. The rest is tests, `scripts/`, `alembic/`, research harnesses. |
| Comment LOC | 138,416 total; Python 24,294 (7.9% of code+comment), TS+TSX 49,109 (22.6%) | Measured. Comments record *why*, often with the incident that produced the rule, e.g. `app/main.py:105-123` (logging bug), `app/core/ip_rate_limiter.py:34-36` (eviction bug), `deploy/Caddyfile:84-100` (CSP rollout plan). |
| Test LOC | ≈293,700 (backend `tests/` 192,563 raw lines in 296 files; frontend `__tests__/` ≈101,000 raw lines across 394 test files) | Measured (stats script, raw lines). Backend test code is 2.3× the size of `app/`. Integration-heavy against a real PostgreSQL. 5,896 `def test_` functions in `tests/`. |
| Test suite run — backend | `7,101 passed / 7,109, 0 failed, 8 skipped, coverage 95%` | Measured. `uv run pytest -n auto --cov=app --cov-report=term` (README.md:167-180 + CLAUDE.md `-n auto` guidance). 155.5 s. Up from 4,499 tests / 92% on 2026-09-04. |
| Test suite run — frontend | `7,084 passed / 7,084, 0 failed, coverage 88.4% stmts` | Measured. `cd frontend && npx vitest run --coverage` (README.md:181-184). 104.8 s, 394 test files. Lines 90.51%, branches 83.62%, functions 84.20%. Up from 3,894 tests / 80.8% on 2026-09-04. |
| Test coverage | Backend 95%, frontend 88.4% statements (90.5% lines) | Measured. Per-suite rows are authoritative; no cross-language aggregate. A stale `.coverage` from 2026-09-04 and `htmlcov/` from 2026-05-31 sit in the repo root (gitignored). |
| Commits (last 90 days) | 1,531 | Measured. ≈17/day; 202 (13%) carry a `fix` prefix. 1,433 commits since the previous report. |
| Active contributors (last 90 days) | 1 human (+ renovate[bot] 18, dependabot[bot] 1) | Measured. Bus factor 1. |
| Primary languages | Python, TypeScript, SQL, Shell | Measured. |
| Total files tracked | 8,881 | Measured (`git ls-files`), up from 5,965. |
| Dependency manifests | `pyproject.toml`, `analysis/pyproject.toml`, `frontend/package.json`, `scripts/package.json`, `Dockerfile`, `Dockerfile.worker`, `frontend/Dockerfile`, `docker-compose*.yml` (4) | Measured. |
| Lockfiles present | Yes | Measured. `uv.lock` and `frontend/package-lock.json` committed, enforced in CI via `uv sync --locked` and `npm ci`. |

---

## 2. Executive Summary

| Dimension | Grade | One-line finding |
|---|---|---|
| Architecture | **B+** | Layering is documented and followed, and the nesting-depth gate now runs in CI with zero breaches (`ci.yml:104`); but `train_repository.py` grew from 3,183 to 5,211 LOC and `TrainSolveScreen.tsx` from 1,214 to 2,101, and `eval_remote.py` still holds 7 inline `session.execute`. |
| Code duplication | **A−** | One `apply_game_filters()`, four generated-TS drift gates, the rate limiters all share one `_SlidingWindowRateLimiter` class (`app/core/ip_rate_limiter.py:14`). |
| Error handling / Observability | **A−** | 116 `capture_exception()` against 217 `except` in `app/`, 0 bare excepts, `before_send` fingerprinting, health check now captures DB failures; Sentry shows 2 unresolved production issues (4 events) in 14 days. |
| Secrets / config | **A** | No credential-shaped files, `.env` gitignored, boot-time secret-key assertion; 2 `Settings` fields missing from `.env.example` (`BLOB_BACKFILL_BEFORE_IDLE`, `MAIA_INTRA_OP_THREADS`). |
| Code smells | **A** | Effective TODO count in application code: 0; 0 `@ts-ignore`, 0 real `any`; complexipy over-15 list down from 89 to 76. |
| Maintainability / tests | **A** | 7,101 backend tests at 95% over a real PostgreSQL, 7,084 / 0 failed / 88.4% frontend, 3 parallel CI jobs with ~15 gate classes including the function-size gate; bus factor 1 is the only real dent. |
| Security | **B+** | All three September High findings are fixed or mitigated: Cloudflare `trusted_proxies` (`Caddyfile:25-41`), HSTS/nosniff/Referrer/Permissions/COOP/COEP headers (`:70-89`), and token-version JWT revocation (`app/users.py:323-368`). Still open: the CSP has been report-only for 12 weeks, and the 7-day JWT lives in `localStorage`. |
| Database design | **A−** | 40 FKs, all with explicit `ondelete`; 35 unique and 72 check constraints; `compare_type=True` now set (`alembic/env.py:88,161`); `benchmark_metric` converted to TEXT+CHECK. 4 native enums remain on `games` (`app/models/game.py:23-35`); 12 of 161 migrations have no-op downgrades. |
| Frontend quality | **A−** | `strict` + `noUncheckedIndexedAccess`, 0 `any`, 0 `@ts-ignore`, 1,256 `data-testid`, 225 `aria-label`, 0 `<div onClick>`; large page components keep growing (`Analysis.tsx` 2,820, `TrainSolveScreen.tsx` 2,101). |
| Observability | **B+** | `/api/health` now proves the DB with a 2 s `SELECT 1` and returns 503 (`app/main.py:316-346`); still plain-text logs, 0 request-correlation sites, no off-box log retention. |
| Performance | **B+** | No blocking I/O in async paths, the one-session `asyncio.gather` hazard is respected and documented at 10+ sites, COPY chunking with written OOM rationale; no load-test artifacts. |
| Disaster recovery / backups | **C** | Hetzner daily whole-server snapshots, 7-day retention, offsite (`README.md:208-218`); no logical `pg_dump`, no PITR, no restore runbook, no tested restore. Unchanged for the third report running. |
| Data privacy / GDPR | **C+** | Careful erasure semantics (CASCADE on 21 user FKs, a DB trigger that rewrites leaderboard names to "Deleted user", `train_weekly_standing.py:20-26`), but registered-user deletion is still an email request plus a manual `DELETE FROM users`, and there is no data export. |
| Dependency management | **A−** | Renovate fixed and running with automerge for non-major updates (18 merged PRs in 90 days, `renovate.json:14-20`), pip-audit `--strict`, audit-ci, Trivy, CodeQL, all Dockerfile bases digest-pinned; only the Umami image is tag-only (`docker-compose.yml:137`). |
| Frontend bundle / perf | **B−** | Entry chunk grew from 408 KB to **461 KB gzipped** (1.56 MB raw) in 12 weeks; 6 `lazy()` boundaries; no source maps shipped and none uploaded. |
| CI/CD execution speed | **B+** | Split into 3 parallel jobs with uv and npm caching; median **7 m 31 s** over the last 10 green runs (was 8 m 49 s). Backend pytest still runs serially in CI by design, deploys still `--no-cache` (`deploy.yml:71`). |
| Technical debt / legacy stack | **A** | Python 3.14, Node 24 (`.nvmrc`), React 19.2, PostgreSQL 18.6, Vite 8, Vitest 5, TS 6; no legacy tech; the frozen deps (onnxruntime 1.29.0, onnxruntime-web 1.27.0, stockfish 18) each carry a written owner decision. |

**Bottom line:** Production-grade and measurably better than in September. Of the previous report's 23 findings, 11 are fixed (the Cloudflare client-IP bug, missing security headers, dead Renovate, CI caching, the ungated nesting rule, a DB-blind health check, rate-limiter key growth, digest pins, `compare_type`, the orphan worktree, the benchmark enum), 3 are partly fixed, and the rest are open. The test suite grew by 58% and coverage rose to 95%, which is the standout strength. The weakest dimensions are the same three as last time and none of them is code: a single 7-day snapshot as the only backup, email-only account deletion, and plain-text logs without correlation. The new concern is growth concentration: the Train feature's repository and solve screen each roughly doubled, and the entry bundle is up 13%. Remaining work is closing specific operational gaps, not rescue.

---

## 3. What the App Actually Does — Operational Picture

1. **Auth and session** via `app/users.py` and `app/routers/auth.py`: FastAPI-Users with `BearerTransport` JWTs. Registered users get a 7-day token from `VersionedJWTStrategy` (`app/users.py:323-371`), which embeds `User.token_version` in a `tv` claim and rejects any token whose version no longer matches, so a password reset (`app/users.py:300-305`) revokes outstanding sessions. Guests get a separate longer-lived token and can be promoted in place; admin impersonation uses a claim-aware strategy (`:459`). Passwords are argon2 via pwdlib. Failed logins are rate-limited per email (`app/core/login_rate_limiter.py`).
2. **Import** via `app/services/import_service.py` (1,719 LOC): background async tasks fetch chess.com monthly archives under a shared 3-slot semaphore with delays and stream lichess NDJSON (`app/core/rate_limiters.py:10-14`). Both normalize to one schema before storage, Standard variant only.
3. **Position indexing** via `app/services/zobrist.py`: three 64-bit Zobrist hashes per half-move go into `game_positions` by COPY in chunks; position queries are indexed integer equality, with partial indexes gated on `ply <= MAX_EXPLORER_PLY` (`app/models/game_position.py:27-34`).
4. **Engine analysis** via `app/services/engine.py`, `app/routers/eval_remote.py`, `app/services/eval_apply.py` (3,447 LOC) and `eval_drain.py`: a server Stockfish pool plus volunteer remote workers leasing work over an operator-token API. Results are classified into blunders, mistakes and tactic motifs by `app/services/tactic_detector.py` (2,851 LOC), precision-gated in CI (`ci.yml:130`).
5. **In-browser practical engine** via `frontend/src/lib/engine/`: Stockfish WASM and Maia ONNX in Web Workers, fused by expectimax under an MCTS budget allocator (`mctsSearch.ts`, 992 LOC), with a watchdog for dead worker slots. The same engine drives the bot personas and the avatar commentary.
6. **Analytics and narration** via `endgame_service.py`, `library_service.py` (2,370), `library_repository.py` (3,051) and `insights_llm.py` (2,732): per-user percentiles against a separate benchmark population DB; LLM narration through pydantic-ai with every call logged to `llm_logs`.
7. **Training** via `app/repositories/train_repository.py` (5,211 LOC), `train_pool.py`, `train_leaderboard.py`, `train_medals.py`: spaced-repetition puzzles from the user's own blunders, blunder-check drills, weekly public leaderboards with medals. Time-dependent endpoints take `now` from `dev_now_utc` (`app/core/dev_clock.py`).
8. **Delivery** via Cloudflare → `deploy/Caddyfile` → uvicorn: Caddy trusts only Cloudflare ranges and reads `Cf-Connecting-Ip` (`Caddyfile:25-41`), sets security headers (`:70-101`), serves the prerendered SPA with per-asset-class cache policy, and proxies `/api/*` to the backend. Migrations run on container start (`deploy/entrypoint.sh:4-5`).

### Deployment & infrastructure

- Stack: Python 3.14 / FastAPI / SQLAlchemy 2 async / asyncpg / PostgreSQL 18.6; React 19 / TypeScript 6 / Vite 8 / Tailwind 4; Caddy 2.11.9; Cloudflare proxy; self-hosted Umami 3.4.1 for analytics.
- Host: single Hetzner VM on Docker Compose with tuned Postgres and per-container memory limits (`docker-compose.yml`); remote workers via `Dockerfile.worker` / `docker-compose.worker.yml`.
- Deploy flow: release PR `main` → `production`, then `bin/deploy.sh`, which re-uses a green CI run for the exact tree (`bin/ci_green_for_tree.sh`) or dispatches one, then `deploy.yml` SSHes in for `git reset --hard origin/production` + `docker compose build --no-cache backend caddy` (`deploy.yml:62-71`) and polls `/api/health` (`:78`).
- CI workflow: `.github/workflows/ci.yml`, runs on PRs to `main` and `production` and on dispatch. Three parallel jobs (`backend`, `frontend`, `docker`) plus a `test` aggregator that branch protection requires (`ci.yml:252-255`). Backend: drift gates, pip-audit, ruff check + format, ty (root and `analysis/`), function-size gate, pytest, tagger precision gate. Frontend: `npm ci`, audit-ci, eslint, build, vitest, COOP/COEP + WASM MIME guard, knip. Docker: image build + Trivy. Plus `codeql.yml` and `pages.yml` (data stories).
- Note: squash-merges to `main` are done locally and pushed directly, and `ci.yml` has no `push` trigger, so CI first sees that work at the release PR. The CLAUDE.md pre-merge gate is the stated replacement; Renovate PRs do run CI before automerging.

### Disaster Recovery & Backups

- **Database backups:** Hetzner automatic daily whole-server backups (`README.md:208-210`). No logical `pg_dump`; none of the 25 scripts in `bin/` is a backup script.
- **Offsite storage:** Yes, Hetzner-managed, off the VM.
- **Point-in-time recovery:** Not enabled, stated at `README.md:216`.
- **Restore procedure documented:** No. `README.md:210` says "via the Hetzner Cloud Console"; `docs/production-runbook.md` mentions dump/restore only as the path for a future Postgres 19 upgrade (`:168`).
- **Last tested restore:** Not tested; no evidence in repo, docs or commit history.
- **RPO / RTO targets:** RPO "up to 24 hours" (`README.md:215`); RTO not defined.

Unchanged since April. The README is honest that a logical dump "would be a useful second layer but is not currently configured" (`README.md:218`). The 7-day window matters more now than in April: the system runs long backfills and retags that rewrite millions of rows, and a silent corruption noticed on day 8 has no recovery path except the ad hoc `pg_dump` archives (from 2026-10-04) on the developer machine in gitignored `temp/`.

**Key insight.** The central bet is still Zobrist-hash position matching (`app/services/zobrist.py`): three precomputed integers per half-move replace FEN comparison and opening taxonomies, and the schema pays for it on purpose (natural composite PK, `SmallInteger` ply, ply-gated partial indexes). It holds up. The second bet, client-side engine fusion, also holds: engine cost scales with the user's device, not the server, and the server-side Stockfish load is offloaded to a volunteer fleet whose identity cross-check (`worker_heartbeats.last_ip`) works again now that Caddy resolves real client IPs.

---

## 4. Code Quality Findings

### 4.1 Architecture and layering

- Convention stated in `CLAUDE.md` (routers HTTP only, services logic, repositories DB) and the tree matches: 17 routers, 79 services, 29 repositories, 34 models, 22 schemas; 95 route decorators, all using `APIRouter(prefix=...)` with relative paths (spot-checked `imports.py`, `position_bookmarks.py`, `auth.py`).
- **Fixed since September (F-09).** The nesting-depth rule is now gated in CI (`ci.yml:104`, `check_function_size.py app/ --fail-over-depth 4`) and in the CLAUDE.md pre-merge gate. A local run reports "1718 functions scanned, no breaches", so the eight earlier breaches, including the two at depth 7, were fixed rather than baselined.
- **Still open (F-10).** `app/routers/eval_remote.py` (1,562 LOC) holds 7 inline `session.execute` calls (down from 10); `imports.py` 3, `auth.py` 2, `position_bookmarks.py` 2. There is still no written exception to "no SQL in routers".
- **New: growth concentrates in the Train feature.** `app/repositories/train_repository.py` went from 3,183 to **5,211 LOC** in 12 weeks and is now the largest file in `app/` by 1,700 lines. The functions in it are small (the depth gate passes), so the issue is file-level navigability and merge surface, not function shape. A split along existing sub-features (puzzle pool, blunder check, leaderboards, settings) is a natural seam; `train_leaderboard.py` and `train_medals_repository.py` show the pattern already exists.
- Complexity: `complexipy app/ --max-complexity-allowed 15 --failed` lists 76 functions (down from 89), e.g. `detect_pin` at 29 in `tactic_detector.py` and `process_game_pgn` at 17 in `zobrist.py`. Report-only by design.

### 4.2 Code duplication

- `apply_game_filters()` in `app/repositories/query_utils.py` remains the single implementation of game filtering.
- Generated-file drift gates in CI regenerate TypeScript from Python and fail on any diff (`ci.yml`, backend job), so thresholds and calibration tables cannot diverge between languages.
- The four in-process limiters (guest create, feedback, login failure, password reset) all instantiate one `_SlidingWindowRateLimiter` (`app/core/ip_rate_limiter.py:14-61`; `feedback_rate_limiter.py:8`, `login_rate_limiter.py:14`). The eviction bug fix therefore landed once and covers all four.
- Leaderboard display masking ("Anonymous" / "Deleted user") lives in one server function (`app/services/train_leaderboard.py:79,482-486`) and the frontend type documents that it must render the server value as text (`frontend/src/types/train.ts:560`).

### 4.3 Error handling and observability

- Canonical probes: Python bare `except:` **0 files / 0 sites**. JS/TS empty `catch {}`: **1 file**, `frontend/src/pages/activity/charts.js:88`, a best-effort DOM lookup for a tooltip title in a hand-written chart script. Harmless.
- 116 `capture_exception` sites against 217 `except` blocks in `app/` (53%); 61 `Sentry.captureException` in non-test frontend source; 0 `console.error`/`console.warn` in non-test frontend source.
- `_sentry_before_send` collapses transient asyncpg connection errors into one `db-connection-lost` fingerprint by walking `__cause__` (`app/main.py:78-95`); `_sentry_traces_sampler` drops remote-worker poll endpoints from tracing (`:62-75`).
- The new health check captures the probe failure before returning 503 (`app/main.py:338-345`). During a deploy the migration window will produce a few captured timeouts per release; worth watching that it doesn't become noise.
- Sentry MCP, `is:unresolved environment:production`, 14 days: **2 issues, 4 events, 0 users impacted**: `FLAWCHESS-9G` "Stockfish worker pool: grading watchdog timeout" (3 events, regressed) and `FLAWCHESS-DR` "Maia worker inference error" (1 event, today). Both are client-side engine paths.

### 4.4 Secrets and configuration

- Stats-script credential sweep: `CREDENTIAL_FILES_HIGH_CONFIDENCE_COUNT: 0`, `REVIEW_COUNT: 0`. No quarantine needed.
- `git ls-files` shows only `.env.example`. `git grep` for `sk-`, `xoxb-`, `ghp_`, `AKIA`, PEM private-key headers (excluding reports/docs/planning): only three hits, all synthetic test fixtures (`tests/test_gen_vapid_keys.py:20`, `tests/services/test_push_crypto.py:188`).
- The CSP header embeds a Sentry `sentry_key` in its `report-uri` (`deploy/Caddyfile:101`). That is the public DSN key the frontend SDK already ships to every browser, not a secret.
- **Mostly fixed (F-18).** Of the four fields flagged in September, two were intentionally omitted and are documented as command-line-only in `.env.example`. Two different fields are now missing: `BLOB_BACKFILL_BEFORE_IDLE` and `MAIA_INTRA_OP_THREADS` (36 `Settings` fields in `app/core/config.py`, 34 present in the example).

### 4.5 Code smells

- Canonical TODO/FIXME/XXX/HACK/DEPRECATED probe, excluding `reports/`, `.planning/`, `temp/`, `logs/`, vendored `public/`: **3 sites**, and the application-code hits are the deliberate `_stub_chapter` mechanism in `scripts/gen_benchmarks.py:179,190`. Effective count in `app/` and `frontend/src`: **0**.
- Suppressions: 57 `# ty: ignore[...]` in `app/` (all with rule name); 6 legacy `# type: ignore[...]` remain (`import_service.py:603,1237,1244,1623,1626`, `tactic_detector.py:2726`), against the CLAUDE.md rule to use `# ty: ignore`. All five in `import_service.py` say "dict fallback for test mocks", which means production code carries a type hole to accommodate tests. `noqa`: F401×13, S608×8, BLE001×7, N806×5.
- Frontend: 31 `eslint-disable`, 23 of them `react-hooks/exhaustive-deps` (was 25).
- Magic numbers: rule followed at spot-checks (`_HEALTH_DB_TIMEOUT_S = 2.0`, `_LOGIN_FAILURE_MAX_ATTEMPTS = 10`). One exception: the 7-day JWT lifetime is a bare `604800` twice (`app/users.py:371,504`) while the guest and impersonation lifetimes are named constants.
- **Fixed (F-19).** The orphan `.claude/worktrees/` directory is gone; `git worktree list` shows only the main checkout.

### 4.6 Maintainability and tests

- 296 backend test files, 5,896 test functions; frontend tests under 37 `__tests__/` directories. pytest + pytest-asyncio + xdist; vitest + Testing Library. Backend tests run against a real PostgreSQL 18.6, cloned per session (and per xdist worker, keyed on `PYTEST_XDIST_TESTRUNUID`) from a template that refreshes when the Alembic head moves (`tests/conftest.py`).
- Both suites executed this run: **7,101 passed / 0 failed / 95%** and **7,084 / 0 failed / 88.4%** (§1). Frontend went from 3,894 tests / 80.8% to 7,084 / 88.4%. Backend coverage went from 92% to 95% while `app/` grew 34%.
- CI gates: drift gates, pip-audit, ruff check, ruff format, ty ×2, function-size gate, pytest, tagger precision gate, audit-ci, eslint (with `max-depth` as error), tsc + vite build, vitest, COOP/COEP + MIME guard, knip, docker build, Trivy, plus CodeQL. The `test` aggregator job (`ci.yml:249-255`) is the single required check, with `if: always()` so a failed dependency cannot be read as skipped-green.
- IDE profiles: `.idea/inspectionProfiles/Project_Default.xml` (9 lines) disables spell checking only. Every enforced tool is CI-enforced; no "configured but dead" tool found.
- Migrations: 161; 12 have a no-op `downgrade()`. Nothing distinguishes "deliberately irreversible data repair" from "not written" (F-21, open).
- Bus factor 1: all 1,512 human commits in 90 days are from one person (F-22, open). The written record (CLAUDE.md, `docs/`, `.planning/`, comments with the incident behind each rule) is the mitigation, and it is unusually thorough.

### 4.7 Security

- Canonical probes: f-string SQL into `execute` in `app/`: none outside migrations; CORS wildcard: none (CORS only in development); `send_default_pii=True`: none.
- **Fixed (F-01).** `deploy/Caddyfile:25-41` sets `trusted_proxies static <Cloudflare ranges>` and `client_ip_headers Cf-Connecting-Ip`, and `bin/check_cloudflare_ips.sh` exists to keep the range list current. `deploy/entrypoint.sh:8-12` now documents why `--forwarded-allow-ips='*'` is safe (port 8000 unpublished, Caddy overwrites `X-Forwarded-For`).
- **Fixed (F-02).** `Strict-Transport-Security`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, COOP and COEP are set (`Caddyfile:70-89`), and CI asserts COOP/COEP (`ci.yml:176-194`).
- **Open: the CSP is still report-only.** `Content-Security-Policy-Report-Only` with `frame-ancestors 'none'` and a tight `script-src` (`Caddyfile:101`), reporting to Sentry. The comment (`:91-96`) says to flip to enforcing "after reviewing a few weeks of Sentry violation reports"; it landed on 2026-09-04, twelve weeks ago. Until it flips, the policy blocks nothing, including framing (there is no `X-Frame-Options` fallback).
- **Partly fixed (F-04).** JWTs are now revocable through `token_version` (`app/users.py:323-368`), bumped on password reset. The token is still a 7-day bearer in `localStorage` (`frontend/src/hooks/useAuth.ts:58,78`), so an XSS steals a week-long session. With an enforcing CSP this becomes Low.
- **Fixed (F-17).** `_SlidingWindowRateLimiter._prune` pops empty keys (`app/core/ip_rate_limiter.py:29-41`), with a bug-fix comment. A new per-email failed-login limiter counts failures for nonexistent emails too, so a 429 does not reveal registration (`login_rate_limiter.py:1-11`).
- Auth coverage: 95 routes; remote-worker endpoints fail closed on a missing operator token (spot-checked). CVE ignores in `pip-audit` are documented with reasons (`ci.yml:72-82`).

### 4.8 Database design

- **FK discipline:** 40 `ForeignKey()` declarations in `app/models/`, **all 40** with explicit `ondelete`. 23 reference `users.id`: 21 CASCADE, 2 SET NULL with a reason (`benchmark_ingest_checkpoint.py:68` audit rows, `train_weekly_standing.py:103` public standings, paired with a name-erasing trigger).
- 35 unique constraints/indexes and 72 check constraints (up from 26). New low-volume domain columns follow the TEXT + CHECK rule with a comment saying so (`train_weekly_standing.py:77-80,98-100`).
- **Partly fixed (F-14).** `benchmark_metric` was converted from a native enum to TEXT + CHECK (`app/models/user_benchmark_percentile.py:8,59,105`), and `alembic/env.py:88,161` now sets `compare_type=True`. Four native enums remain on `games` (`app/models/game.py:23-35`: result, color, termination, TC bucket). The house rule says to align them "when you touch them"; `games` is the hottest table, so leaving them is a reasonable call, but the rule and the schema still disagree.
- Timestamps: no naive `DateTime()` in `app/models/`.
- Migrations: 161, 12 no-op downgrades (§4.6).

### 4.9 Frontend quality

- `frontend/tsconfig.app.json:26-32`: `strict`, `noUncheckedIndexedAccess`, `noUnusedLocals`, `noUnusedParameters`, `noUncheckedSideEffectImports`.
- `any`: every grep hit in non-test, non-generated source is the English word in a comment. 0 `@ts-ignore` / `@ts-expect-error`.
- Accessibility and testability: 225 `aria-label`, 0 `<div onClick>`, 1,256 `data-testid` (up from 933).
- Theme: remaining hex literals are SVG icon strokes (`#fff` in `components/icons/*`, `boardMarkers.tsx:139`), shadcn's chart selector strings (`ui/chart.tsx:109`), and one named constant `PULSE_GREY_HEX` (`MoveExplorer.tsx:250`). The September leaks in `Home.tsx` and `MaiaMoveQualityBar.tsx` are gone (F-20 fixed).
- Dead exports: knip gated in CI. eslint `max-depth` is an error.
- Largest components: `Analysis.tsx` 2,820, `TrainSolveScreen.tsx` **2,101** (from 1,214), `EvalChart.tsx` 1,360, `LibraryGameCard.tsx` 1,340, `VariationTree.tsx` 1,146, `App.tsx` 1,141. Per the project's own rules, complexity for page components is soft guidance; `TrainSolveScreen.tsx` nearly doubling is still the one to watch.

### 4.10 Observability

- Canonical probes: Sentry init in the backend (`app/main.py`) and frontend (`frontend/src/instrument.ts`), plus 19 operator scripts under `scripts/` that initialize Sentry themselves, so long backfills report too. Correlation-ID plumbing (`request_id|trace_id|correlation_id|X-Request-Id`) in `app/`, `frontend/src`, `deploy/`: **0**. JSON logger in Python: none.
- **Fixed (F-12).** `/api/health` opens a fresh pooled connection and runs `SELECT 1` under a 2 s `wait_for`, returning 503 `degraded` (`app/main.py:316-346`); the docstring explains why it avoids the request-scoped session.
- **Open (F-11).** Python log format is plain `"%(levelname)s:     %(name)s - %(message)s"` (`app/main.py:123`). Caddy access logs are JSON with header redaction. Docker log retention on prod is short (≈1 hour per the project's own notes), so Sentry is the only durable record, and a request cannot be followed from Caddy to the backend log line.
- Operational tooling exists outside the app: `bin/health_check.sh` and `bin/morning_health_check.sh` for a daily read-only prod snapshot, `pg_stat_statements` reports via the `db-report` skill.

### 4.11 Performance

- N+1: repositories use explicit joins; the documented chunked-UPDATE loops are deliberate.
- Async safety: `asyncio.gather` appears once on a session-free path (`app/services/email_service.py:145`); at least ten docstrings and comments state "sequential, never gather" (`imports.py:264,374`, `library_repository.py:2936,2962`, `train_repository.py:507,878,1121`, `train_settings_service.py:14`). No `requests`, no `time.sleep` in `app/`.
- Batching and OOM containment: game batches and COPY chunk sizes carry the OOM rationale in comments; per-container `mem_limit`/`memswap_limit` in `docker-compose.yml`.
- Frontend engine work runs off the main thread in Web Workers with a watchdog (`workerPoolWatchdog.ts`); the regressed Sentry issue `FLAWCHESS-9G` is that watchdog firing, i.e. the safety net working.
- Not verified: no load-test or profiling artifacts for the API.

### 4.12 Disaster recovery and backups

- One layer: Hetzner daily snapshot, 7-day rolling, offsite (`README.md:208-218`).
- Missing: logical `pg_dump` with longer retention, WAL archiving / PITR, a restore runbook, a recorded restore test, an RTO.
- Grade stays **C**: a backup exists and is offsite (not D); nothing else on the ladder is ticked. The effort to reach B is unchanged at about half a day: a nightly `pg_dump -Fc` to a Hetzner Storage Box with 30-day retention, plus `docs/restore-runbook.md` with one dry run into the benchmark or dev container.

### 4.13 Data privacy and GDPR/FADP

- Privacy page (`frontend/src/pages/Privacy.tsx`) discloses the new public leaderboards and what happens to a deleted user's standings (`:29`), cookie-free Umami, and deletion by email request (`:71-79`).
- **Erasure design is better than the delivery.** CASCADE covers 21 of 23 user FKs; the two SET NULL tables are deliberate, and for public standings a DB trigger (`trg_train_weekly_standings_erase_name`, migration `e3a8c5f17b20`) rewrites `display_name` to "Deleted user" in the same statement (`app/models/train_weekly_standing.py:20-26`). The same docstring states the gap plainly: "No application code path deletes a registered account (it is a manual operator `DELETE FROM users`)". Only two `@router.delete` routes exist (`imports.py:493` games, `position_bookmarks.py:205`).
- Data export (Art. 20): none.
- The grade rises from C to C+ because the leaderboards, which added the first publicly visible user data, shipped with deletion semantics designed in. It stays in C because the user-facing path is still manual.
- `send_default_pii=False` on Sentry; Caddy drops all request headers from logs.

### 4.14 Dependency management and supply chain

- **Fixed (F-03).** Renovate is live (the cause was Mend's Silent mode, not a missing app). 18 Renovate PRs merged in 90 days. `renovate.json:14-20` automerges non-major updates once the required `test` check passes, keeps 0.x packages manual (`:33-41`), groups the four Postgres pins and gates a Postgres major behind dashboard approval (`:43-52`), and disables `onnxruntime-web` with the owner decision recorded (`:54-58`).
- `npm outdated` shows only patch/minor drift against installed `node_modules` (e.g. `@sentry/react` 11.16→11.20, `vite` 8.3.8→8.4.0), plus majors that are deliberately held (`stockfish` 19, `onnxruntime-web` 1.31, `jsdom` 31, `tailwindcss-safe-area` 2).
- Lockfiles committed and enforced (`uv sync --locked`, `npm ci` with `cache: 'npm'` on `package-lock.json`, `ci.yml:141-145`).
- Audit: pip-audit `--strict` with two documented ignores (`ci.yml:72-82`), audit-ci with an empty allowlist (`frontend/audit-ci.jsonc`), Trivy on the built image (`ci.yml:240`), CodeQL.
- **Fixed (F-16).** Every `FROM` line is digest-pinned: `python:3.14-slim@sha256:…` (`Dockerfile:1,22`, `Dockerfile.worker:19,34,68`), `node:24-alpine@sha256:…` and `caddy:2.11.9@sha256:…` (`frontend/Dockerfile:1,13`), and `postgres:18.6-alpine@sha256:…` in compose and CI. The one exception is `ghcr.io/umami-software/umami:3.4.1` by tag (`docker-compose.yml:137`).

### 4.15 Frontend bundle and performance

- **Production bundle size** (`frontend/dist/` built 2026-11-28 11:09): entry `index-CAMXbZGm.js` 1,564,494 B raw / **461,370 B gzipped** (408,303 B in September, 403 KB in August). Next chunks: `maiaWorkerErrors-…js` 79 KB gz, `prerender-…js` 61 KB gz, `client-…js` 58 KB gz, `Train-…js` 55 KB gz. `dist/` is 95 MB, dominated by the Maia model and Stockfish WASM.
- **Code splitting:** 6 `lazy()` boundaries (Train is one of them). The entry chunk grew 53 KB gz in 12 weeks while the Train feature, the main growth area, is already lazy, so the growth is in shared code. `maiaWorkerErrors` at 79 KB gz is an odd name for a shared chunk; it suggests Rollup named a large shared chunk after a small module, which is worth a `manualChunks` look.
- **Heavy runtime assets:** WASM/ONNX served from `public/` with a 30-day cache and `?v=` cache busting, worker glue `no-cache` (`Caddyfile:179-220`).
- **Source maps:** `vite.config.ts` sets no `build.sourcemap` and there is no Sentry Vite plugin, so frontend stack traces in Sentry are minified (the two open issues are both frontend engine paths, where readable frames would help).
- Grade **B−** (from B): mobile-first PWA, 461 KB gz before any route code, trending up.

### 4.16 CI/CD execution speed

- **Observed duration:** last 10 successful `ci.yml` runs: 371–484 s, **median 451 s (7 m 31 s)**, down from 8 m 49 s.
- **Fixed (F-08).** Three parallel jobs (`backend`, `frontend`, `docker`, `ci.yml:10-13`); `astral-sh/setup-uv` with `enable-cache: true` (`:40-42`); `setup-node` with `cache: 'npm'` (`:141-145`).
- **Parallelization:** backend pytest runs serially in CI by deliberate choice (deterministic, bisectable logs; CLAUDE.md D-02). Locally the same suite takes 155 s under `-n auto`. With 7,100 tests this job is now the wall-clock bound; `-n 4` on a GitHub runner would likely cut 2–3 minutes. The project's own notes record that serial CI catches isolation bugs that `-n auto` hides, which is a real argument for keeping one serial run (for example on the release PR only).
- **Deploy:** `docker compose build --no-cache backend caddy` on every release (`deploy.yml:71`). With digest-pinned bases this rebuilds identical layers each time.

### 4.17 Technical debt and legacy stack

- **Runtimes:** Python 3.14 (`.python-version`, `requires-python = ">=3.14"`, `pyproject.toml:5`), Node 24 via `.nvmrc` (`ci.yml:143`), PostgreSQL 18.6, Caddy 2.11.9.
- **Frameworks:** React 19.2, react-router 8, TanStack Query 5, Tailwind 4.3, Vite 8.3, Vitest 5.1 (the September major is done), TypeScript 6 via the `@typescript/typescript6` alias (`frontend/package.json:76`), FastAPI, SQLAlchemy 2, Pydantic 2, pydantic-ai 2.x, FastAPI-Users 15.
- **Modern syntax adopted:** PEP 758 unparenthesized multi-except is already in use (`app/users.py:362`), so the code targets 3.14 rather than merely running on it.
- **Legacy exposure:** none. No class components, no moment/jquery/lodash, no deprecated asyncio or FastAPI lifecycle APIs found.
- **Blocked upgrades, all with written reasons:** `onnxruntime==1.29.0` exact (`pyproject.toml:49-54`, segfault history), `onnxruntime-web` 1.27.0 frozen (`renovate.json:54-58`), `stockfish` 18 (owner decision), TypeScript 6 (TS 7 native compiler available).

---

## 5. Findings Register

**Severity**: Critical = production-blocking or data-loss risk; High = likely to cause incidents within 3 months; Medium = real risk but bounded; Low = minor quality/hygiene.
**Confidence**: Verified / Likely / Inferred.
**Effort**: ≤1h / half-day / 1d / >1d.
**Status** vs the 2026-09-04 report is given in brackets for carried-over IDs.

| ID | Dimension | Finding | Severity | Confidence | Evidence | Effort |
|---|---|---|---|---|---|---|
| F-01 | Disaster recovery | Only backup layer is a 7-day Hetzner snapshot; no logical `pg_dump` with longer retention [open, was F-06] | High | Verified | `README.md:208-218`; no backup script in `bin/` | half-day |
| F-02 | Data privacy | No self-service or admin account deletion; erasure is a manual `DELETE FROM users` despite CASCADE + trigger plumbing [open, was F-05] | High | Verified | `Privacy.tsx:71-79`; `train_weekly_standing.py:23-24`; only `imports.py:493`, `position_bookmarks.py:205` delete routes | half-day |
| F-03 | Security | CSP has been report-only for 12 weeks against its own "few weeks" plan; no enforcing `frame-ancestors` and no `X-Frame-Options` fallback [new] | High | Verified | `deploy/Caddyfile:91-101`; commit of 2026-09-04 | half-day |
| F-04 | Disaster recovery | No restore runbook, no tested restore, RTO undefined [open, was F-07] | Medium | Verified | `docs/production-runbook.md` (no restore section); `README.md:210` | half-day |
| F-05 | Security | 7-day bearer JWT in `localStorage`; now revocable via `token_version`, still a week-long XSS prize until F-03 lands [partly fixed, was F-04] | Medium | Verified | `app/users.py:323-371`; `frontend/src/hooks/useAuth.ts:58,78` | >1d |
| F-06 | Observability | Plain-text Python logs, 0 request-correlation sites, ≈1 h prod log retention [open, was F-11] | Medium | Verified | `app/main.py:123`; 0 hits for `request_id|correlation_id|X-Request-Id` | half-day |
| F-07 | Frontend bundle | Entry chunk 461 KB gz, up 13% in 12 weeks; a 79 KB gz shared chunk named `maiaWorkerErrors` [worse, was F-15] | Medium | Verified | `frontend/dist/assets/index-CAMXbZGm.js` 1,564,494 B / 461,370 B gz | 1d |
| F-08 | Architecture | `train_repository.py` grew 3,183 → 5,211 LOC; largest `app/` file by 1,700 lines [new] | Medium | Verified | `wc -l app/repositories/train_repository.py` | 1d |
| F-09 | Data privacy | No data-export endpoint (Art. 20) [open, was F-13] | Medium | Verified | no export route across 17 routers | half-day |
| F-10 | Maintainability | Bus factor 1 [open, was F-22] | Medium | Verified | 90-day shortlog: 1,512 human commits, 1 author | >1d |
| F-11 | Frontend bundle | No source maps produced or uploaded; frontend Sentry frames are minified, and both open prod issues are frontend [new detail of old F-15 note] | Medium | Verified | `frontend/vite.config.ts` (no `build.sourcemap`, no Sentry plugin); `FLAWCHESS-9G`, `FLAWCHESS-DR` | ≤1h |
| F-12 | Architecture | `eval_remote.py` keeps 7 inline `session.execute` without a documented exception [improved, was F-10] | Low | Verified | `rg -c 'execute\(' app/routers/eval_remote.py` = 7 | 1d |
| F-13 | Frontend quality | `TrainSolveScreen.tsx` grew 1,214 → 2,101 LOC; `Analysis.tsx` at 2,820 [new] | Low | Verified | `wc -l` | >1d |
| F-14 | CI/CD speed | Backend pytest serial in CI is now the wall-clock bound (7 m 31 s median); deploys `--no-cache` | Low | Verified | `ci.yml:124-127`; `deploy.yml:71` | ≤1h |
| F-15 | Code smells | 6 legacy `# type: ignore` in `app/`, 5 of them widening production types for test mocks | Low | Verified | `import_service.py:603,1237,1244,1623,1626`; `tactic_detector.py:2726` | half-day |
| F-16 | Database design | 4 native PG enums remain on `games`, contrary to the house rule [partly fixed, was F-14] | Low | Verified | `app/models/game.py:23-35` | 1d |
| F-17 | Maintainability | 12 of 161 migrations have no-op `downgrade()` with no "irreversible by design" marker [open, was F-21] | Low | Verified | AST scan of `alembic/versions/` | ≤1h |
| F-18 | Secrets / config | 2 `Settings` fields missing from `.env.example` [changed, was F-18] | Low | Verified | `BLOB_BACKFILL_BEFORE_IDLE`, `MAIA_INTRA_OP_THREADS` vs `app/core/config.py` | ≤1h |
| F-19 | Dependency mgmt | Umami image pinned by tag only, all other images by digest | Low | Verified | `docker-compose.yml:137` | ≤1h |
| F-20 | Code smells | 7-day JWT lifetime is a bare `604800` twice, unlike the named guest/impersonation constants | Low | Verified | `app/users.py:371,504` | ≤1h |

**Closed since 2026-09-04** (verified this run): Cloudflare client IP (`Caddyfile:25-41`), security headers (`:70-89`), Renovate (`renovate.json`, 18 merged PRs), CI caching and parallel jobs (`ci.yml:10-13,40-42,141-145`), nesting-depth gate (`ci.yml:104`, 0 breaches), DB-aware health check (`app/main.py:316-346`), rate-limiter key eviction (`ip_rate_limiter.py:29-41`), frontend/Caddy digest pins (`frontend/Dockerfile:1,13`), `compare_type` (`alembic/env.py:88,161`), orphan worktree, frontend hex leaks.

---

## 6. Substantial Problems Worth Addressing

1. **Add a logical backup layer.** The 7-day snapshot is the only recovery path, and the system now runs multi-hour backfills and retags that rewrite millions of rows; a bad rewrite noticed on day 8 is unrecoverable. Add a nightly `docker compose exec db pg_dump -Fc` to a Hetzner Storage Box or B2 with 30-day retention, ideally excluding or separately scheduling the largest derived tables if dump time is a problem. Watch prod `max_connections` and disk headroom while it runs. *(effort: half-day, maps to F-01)*
2. **Write and test the restore.** `docs/restore-runbook.md` covering a snapshot restore and a `pg_restore` into a scratch container, with one recorded dry run and the measured restore time as the RTO. *(effort: half-day, maps to F-04)*
3. **Ship account deletion.** The hard part (CASCADE on 21 FKs, the name-erasing trigger, the guest purge in `guest_cleanup_service.py`) is done. What is missing is `DELETE /users/me` behind a re-authentication or typed confirmation, a Settings button, and an update to `Privacy.tsx:71-79`. A PGN + JSON export is a natural follow-on for Art. 20. *(effort: half-day, maps to F-02, F-09)*
4. **Flip the CSP to enforcing.** Review the Sentry CSP report stream that has collected since September, then rename `Content-Security-Policy-Report-Only` to `Content-Security-Policy` (keep the report endpoint), and extend the CI header guard to assert it. This also turns F-05 from "XSS = 7-day session" into a much smaller risk. *(effort: half-day, maps to F-03, F-05)*
5. **Upload source maps to Sentry.** Build with `sourcemap: 'hidden'` and the Sentry Vite plugin (upload then delete from `dist/`), so the two open engine issues and future ones show real frames. *(effort: ≤1h, maps to F-11)*
6. **Stop the entry-bundle creep.** Run `rollup-plugin-visualizer` once on the current build, find what moved into the entry chunk since September, and push it behind the existing lazy routes or a `manualChunks` rule; add a size budget check to the frontend CI job so the trend is visible. *(effort: 1d, maps to F-07)*

---

## 7. What's Notably Good

- **The audit loop works.** 11 of 23 September findings were closed with root-cause fixes and bug-fix comments at the fix site (`ip_rate_limiter.py:34-36`, `app/main.py:316-330`, `Caddyfile:25-41`), not suppressed or baselined. The nesting gate went in with zero breaches rather than a baseline.
- **Test architecture at scale.** 7,101 backend integration tests over a real PostgreSQL in 155 s locally, with per-worker cloned template databases keyed on the xdist run ID so concurrent sessions don't collide (`tests/conftest.py`), at 95% coverage.
- **Privacy designed into new features.** The leaderboards shipped with SET NULL + a DB trigger that erases the stored name, read-time masking in one function, and a privacy page paragraph, all before any deletion request existed (`train_weekly_standing.py:20-26`, `train_leaderboard.py:482-486`, `Privacy.tsx:29`).
- **Renovate configured with judgement.** Automerge only for non-major updates behind the required check, 0.x packages manual, Postgres pins grouped across four files, frozen packages disabled with the owner decision and date in the description (`renovate.json:14-58`).
- **Universal `ondelete` on 40 FKs** and 72 check constraints, with new domain columns following the TEXT + CHECK rule and saying so in a comment.
- **Comments that record why.** The onnxruntime pin, the logging handler bug, the health-check session choice, the CSP rollout plan, the forwarded-IPs safety argument in `entrypoint.sh`: a second maintainer inherits the reasoning, which is the best available answer to a bus factor of 1.
- **Supply-chain gates** in CI: pip-audit `--strict`, audit-ci with an empty allowlist, Trivy, CodeQL, digest-pinned bases, lockfiles enforced.

---

## 8. Recommended Actions

### Immediate (this week — small, high signal)

1. Nightly `pg_dump` to offsite storage with 30-day retention (half-day, closes the only High in DR).
2. Upload frontend source maps to Sentry (≤1 h, makes the two open prod issues debuggable).
3. Review the CSP report stream and flip to enforcing (half-day).
4. Add `BLOB_BACKFILL_BEFORE_IDLE` and `MAIA_INTRA_OP_THREADS` to `.env.example`; name the `604800` constant; digest-pin Umami (≤1 h total).

### Short term (this month — quality-of-life)

5. `DELETE /users/me` + Settings button + privacy-page update (half-day).
6. Restore runbook with one dry run and a measured RTO (half-day).
7. Bundle visualizer pass and a CI size budget for the entry chunk (1 d).
8. Split `train_repository.py` along its sub-features (puzzle pool, blunder check, leaderboards, settings) (1 d).
9. Replace the 5 "dict fallback for test mocks" `type: ignore`s by making the tests pass `NormalizedGame` (half-day).

### Medium term (next quarter — only if needed)

10. **Dependency updates (Renovate):** already in place and working; keep the Dependency Dashboard (#338) in the weekly routine so held majors (`stockfish` 19, `jsdom` 31, TS 7) are a decision, not drift.
11. Structured JSON logging plus a request ID set in a middleware and forwarded by Caddy, so a Sentry event can be tied to a Caddy access-log line (half-day).
12. Data export endpoint (PGN + JSON) for Art. 20 (half-day).
13. Consider `pytest -n 4` in the PR job with the serial run kept on release PRs only (≤1 h, ≈2–3 min per run).
14. Convert the four `games` native enums to SMALLINT/TEXT + CHECK next time the table needs a migration anyway (1 d).

---

## 9. Bottom Line

FlawChess is a production-grade codebase that has improved materially in twelve weeks: the September security findings are closed or mitigated, dependency automation actually runs, CI got faster, and the backend suite grew to 7,101 tests at 95% coverage without a single failure. Someone joining would find documented conventions that are enforced in CI rather than merely stated, and comments that explain the incident behind each rule. Nothing here calls for a rewrite. The open items are operational, not architectural: a single 7-day snapshot as the only backup, account deletion that still needs the operator, a CSP that has been observing for twelve weeks without enforcing, and a bundle and two Train files that are growing faster than the rest. Quotable: "the code is ahead of the operations; spend the next half-day on backups, not features."
