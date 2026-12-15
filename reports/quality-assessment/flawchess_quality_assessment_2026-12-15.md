# Quality Assessment — `flawchess` — chess analysis and training platform built on the user's own games

| Field  | Value |
|--------|-------|
| Date   | 2026-12-15 |
| Scope  | `/home/aimfeld/Projects/Games/flawchess`: ≈316,700 code LOC Python (`app/` 74,700), ≈183,800 code LOC TypeScript/TSX, ≈7,500 SQL; 307 backend and 417 frontend test files; 9,197 tracked files |
| Author | Claude (Opus 5.5) via the `codebase-audit:report` skill (v0.5.0) |
| Method | Static analysis of the repository at commit `52ba4a582` on branch `phase/282-threat-check-train-mode` (not merged; 169 files ahead of local `main`), plus both test suites executed. Backend: 8,307 passed / 8,315 (8 skipped), 95% coverage. Frontend: 7,627 passed / 7,627, 88.8% statement coverage. See §1. Prior report: `flawchess_quality_assessment_2026-11-28.md` (commit `d8a0acffd`, 255 commits ago); all 20 of its findings were re-checked, see §5. |

**Context.** FlawChess is a free, open-source (AGPL-3.0) chess platform at flawchess.com. Users import games from chess.com and lichess; positions are matched by Zobrist hash, Stockfish finds the flaws, and the app turns them into win/draw/loss statistics, endgame and time-management analytics, and training drills. An in-browser engine combines Stockfish and Maia to rank moves by practical score and drives the bots. Stack: FastAPI on Python 3.14, SQLAlchemy 2 async, PostgreSQL 18.6, and a React 19 / Vite 8 PWA, deployed with Docker Compose on one Hetzner server behind Caddy and Cloudflare, with volunteer Stockfish workers. One human maintainer.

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

**Environment tier.** `warm` — LOC tool on PATH and at least one test runner has its deps installed. No §1 row reads `Not assessable without setup`. Extra read-only sources, cited where used: Sentry (unresolved production issues, 14 days), the production database (size, settings, LLM latency), GitHub (CI runs, code-scanning and Dependabot alerts), and the morning health snapshot of 2026-12-15.

**Dynamic validation.** Backend suite: 8,307 passed / 8 skipped / 0 failed, coverage 95%, 98.8 s. Frontend suite: 7,627 passed / 7,627, coverage 88.84% statements / 90.98% lines / 84.15% branches / 84.67% functions, 65.2 s. The working tree was clean before, between and after the runs. Per-suite details in §1 Summary Stats. Results are separate from the Maintainability grade, which reflects test-suite design, not runtime pass/fail.

**Grade rubric.** A = best-practice everywhere. B = solid with small known gaps. C = works but has real rough edges. D = risky, don't ship. F = broken or absent. `+` / `−` denote half-steps; a dimension drops one tier for each missing obvious element (no backups, no deps automation, etc.). See the §2 Executive Summary table for the per-dimension grades.

---

## 1. Summary Stats

| Metric | Value | Notes |
|---|---|---|
| Total code LOC | ≈569,200 (≈528,300 without JSON) | Measured (tokei). Python 316,663 / TSX 104,412 / TypeScript 79,344 / JavaScript 14,271 / SQL 7,510 / Shell 1,817. Application source: `app/` 74,717 Python code lines; `frontend/src` without tests and generated files ≈134,200 raw lines. |
| Comment LOC | 155,247 total; Python 26,260 (7.7% of code+comment), TS+TSX 51,440 (21.9%) | Measured. The total includes 67,935 lines of Markdown prose, which tokei counts as comments. |
| Test LOC | ≈213,900 raw lines in `tests/`, ≈125,000 in frontend `__tests__/` | Measured. Backend tests are 2.3× the raw size of `app/`. |
| Test suite run — backend | `8,307 passed / 8,315 total, 0 failed, 8 skipped, coverage 95%` | Measured. `uv run pytest -n auto --cov=app --cov-report=term-missing` (README "Test Coverage" plus `-n auto` from CLAUDE.md). Was 7,101 on 2026-11-28. |
| Test suite run — frontend | `7,627 passed / 7,627 total, 0 failed, coverage 88.8%` | Measured. `cd frontend && npx vitest run --coverage` (README "Test Coverage"). Was 7,084. |
| Test coverage | Backend 95%, frontend 88.8% statements | Measured. No single cross-language figure. |
| Commits (last 90 days) | 1,468 | Measured. ≈16 a day; 191 carry a `fix` prefix. |
| Active contributors (last 90 days) | 1 human, plus renovate[bot] (22) and dependabot[bot] (1) | Measured. |
| Primary languages | Python, TypeScript, SQL, Shell | Measured. |
| Total files tracked | 9,197 | Measured; was 8,881. |
| Dependency manifests | `pyproject.toml`, `analysis/pyproject.toml`, `frontend/package.json`, `scripts/package.json`, 3 Dockerfiles, 4 compose files | Measured. |
| Lockfiles present | Yes | `uv.lock` and `frontend/package-lock.json`, enforced by `uv sync --locked` and `npm ci` in CI. |

---

## 2. Executive Summary

| Dimension | Grade | One-line finding |
|---|---|---|
| Architecture | **B+** | Layering is documented and followed, nesting gate clean over 2,049 functions; `train_repository.py` is now 5,638 LOC and `eval_remote.py` still runs SQL in the router. |
| Code duplication | **A−** | One `apply_game_filters()` (`query_utils.py:189`), one rate-limiter class, five drift gates for generated TypeScript (`ci.yml:52-72`). |
| Error handling / Observability | **A−** | 0 bare excepts, 121 capture sites in `app/`; 6 unresolved production issues with 12 events in 14 days, half of them feedback messages. |
| Secrets / config | **A** | No credential files tracked, boot refuses the default secret key (`config.py:222`); 2 settings missing from `.env.example`. |
| Code smells | **A−** | No TODOs in application code; one dead module (`app/core/opponent_strength.py`) and 81 functions over the soft complexity target. |
| Maintainability / tests | **A** | 15,934 passing tests over both stacks, real PostgreSQL, about 20 CI gates; bus factor 1. |
| Security | **A−** | CSP is now enforced and guarded in CI (`Caddyfile:105`, `ci.yml:288`); the 7-day token still lives in `localStorage`. |
| Database design | **A−** | All 53 foreign keys have an explicit `ondelete`, 78 check constraints, no naive timestamps; 4 native enums remain on `games`. |
| Frontend quality | **A−** | Strict TypeScript, 0 `any`, 0 `@ts-ignore`, 0 clickable `<div>`; two page-level files above 2,000 LOC. |
| Observability | **B+** | Database-aware health check and a daily prod health report; logs are plain text without request correlation. |
| Performance | **B+** | Good async discipline overall, but two endpoints hold a database connection during slow external or engine work. |
| Disaster recovery / backups | **A−** | Nightly encrypted offsite dumps under Object Lock, runbook, monthly restore drill; no point-in-time recovery. Was C. |
| Data privacy / GDPR | **C** | The privacy page omits five external services and names the wrong password hash; deletion is manual and there is no export. |
| Dependency management | **A−** | Renovate automerge, pip-audit, audit-ci, Trivy, CodeQL; the deploy action that receives the SSH key is on a floating tag. |
| Frontend bundle / perf | **B−** | Entry chunk flat at 460 KB gzipped, but the first page preloads ≈683 KB of JavaScript. |
| CI/CD execution speed | **B+** | Median 7 m 41 s over 10 green runs, 3 parallel jobs, cached dependencies; serial pytest by design. |
| Technical debt / legacy stack | **A−** | Current runtimes and frameworks, no archived dependency found; about ten frontend libraries have had no release for 18 months or more. |

**Bottom line:** FlawChess is production-grade, and the weakest spot of the last report is fixed: backups went from a single 7-day snapshot to encrypted, tamper-resistant offsite dumps with a tested restore. The content security policy is enforced too. The standout strength is the test suite, which grew by about 1,750 tests in 17 days with no failures. The weakest dimension is now data privacy, mostly because the public privacy page no longer matches what the system does. Next come the first-load bundle size and two endpoints that tie up database connections. The remaining work is closing specific gaps, not rescue.

---

## 3. What the App Actually Does — Operational Picture

1. **Sign-in** via `app/users.py` and `app/routers/auth.py`: FastAPI-Users with bearer tokens. `VersionedJWTStrategy` (`app/users.py:327`) puts the user's `token_version` in each token, so a password reset revokes older tokens. Guests can use the app and be promoted later.
2. **Import** (`app/services/import_service.py`): background tasks read chess.com monthly archives and the lichess game stream, then normalize both into one schema.
3. **Position indexing** (`app/services/zobrist.py`, `app/repositories/game_repository.py:505`): every half-move gets integer position hashes, bulk-loaded with PostgreSQL COPY.
4. **Engine analysis** (`app/routers/eval_remote.py`, `app/services/eval_apply.py`, `eval_drain.py`): the server's Stockfish pool and remote workers evaluate games. The server classifies flaws and tactics itself and does not trust workers for that (`eval_remote.py:12-21`).
5. **Analytics and narration** (`library_service.py`, `endgame_service.py`, `insights_llm.py`): statistics, percentiles against a benchmark population, and an LLM-written endgame report.
6. **Training** (`train_repository.py`, `blunder_check_repository.py`, `threat_check_service.py`): personalized puzzles, Blunder Check and, new on this branch, Threat Check, with weekly leaderboards and medals.
7. **In-browser engine and bots** (`frontend/src/lib/engine/`): Stockfish and Maia run in Web Workers on the user's device.
8. **Delivery** (`deploy/Caddyfile`, `deploy/entrypoint.sh`): Cloudflare, then Caddy, then Uvicorn. Migrations run when the backend container starts.

### Deployment & infrastructure

- Stack: Python 3.14, FastAPI, PostgreSQL 18.6, React 19, Vite 8, Caddy 2.11.9, self-hosted Umami analytics.
- Host: single Hetzner server on Docker Compose, with memory limits of 12 GB for the database and 4 GB for the backend (`docker-compose.yml:70,123`).
- Deploy flow: release PR from `main` to `production`, then `bin/deploy.sh`. `deploy.yml` requires a green CI run for the identical tree, builds on the server, then checks health and security headers.
- CI workflow: `.github/workflows/ci.yml` — drift gates, pip-audit, ruff, ty, nesting gate, pytest, tagger precision, audit-ci, eslint, build, vitest, knip, Caddyfile and CSP checks, Trivy. CodeQL runs separately.
- Work is squash-merged to `main` locally and `ci.yml` has no `push` trigger (`ci.yml:3-9`), so CI first sees it at the release PR. The documented local pre-merge gate covers the interval.

### Disaster Recovery & Backups

- **Database backups:** nightly `pg_dump` of both databases and the roles at 00:15 UTC (`deploy/backup/flawchess-db-backup.cron`, `bin/backup_db.sh`), plus daily Hetzner server snapshots kept 7 days. The newest dump was 3 hours old at the 2026-12-15 health check.
- **Offsite storage:** Backblaze B2 in the EU, encrypted to a key that is not on the server, under Object Lock. 14 daily backups; one per month kept for 12 months (`docs/restore-runbook.md:12-19`).
- **Point-in-time recovery:** off (`archive_mode = off` on prod).
- **Restore procedure documented:** yes, `docs/restore-runbook.md`.
- **Last tested restore:** 2026-12-01, recorded by the health check. A monthly timer schedules the next one for 2027-01-01.
- **RPO / RTO targets:** up to 24 hours of data loss. The drill took 12 minutes on the owner's PC; a server restore is estimated at about an hour and has not been timed (`restore-runbook.md:16`).

**Key insight.** The central bet is exact position matching by integer hash instead of opening names. It holds up: position queries are indexed equality lookups, and the schema supports them with ply-limited partial indexes (`app/models/game_position.py:140-188`). The second bet, running the practical engine on the user's device, keeps that cost off the server. The costliest area in practice has been the evaluation pipeline: `.planning/DATA-GAPS.md` lists 31 data incidents, several caused by two different storage conventions for engine evaluations. Phase 281 reduced those to one.

---

## 4. Code Quality Findings

### 4.1 Architecture and layering

- The routers / services / repositories rule is stated in `CLAUDE.md` and matches the tree: 18 routers, 91 services, 30 repositories, 35 model files, 107 routes.
- The nesting-depth gate passes locally ("2049 functions scanned, no breaches") and runs in CI (`ci.yml:108`).
- `app/repositories/train_repository.py` grew from 5,211 to 5,638 LOC and holds 87 functions. New work does follow a better pattern: Threat Check has its own repository, service, grader and preparation modules.
- `app/routers/eval_remote.py` is 1,724 LOC with 7 inline `execute` calls (lines 512, 525, 631, 719, 821, 1251, 1280). `imports.py` has 3, `auth.py` 2, `position_bookmarks.py` 2. No written exception to the "no SQL in routers" rule was found.

### 4.2 Code duplication

- `apply_game_filters()` at `app/repositories/query_utils.py:189` is the single game-filter implementation; nine files in `app/` reference it.
- Five CI steps regenerate TypeScript or data files from Python and fail on any difference (`ci.yml:52-72`), including a new one for Threat Check thresholds.
- Four rate limiters share one class (`app/core/ip_rate_limiter.py:64`, `feedback_rate_limiter.py:14`, `reset_password_rate_limiter.py:26`, `login_rate_limiter.py:18`).

### 4.3 Error handling and observability

- Canonical probes: 0 bare `except:`. Empty JS/TS catches: 1 file of our own, `frontend/src/pages/activity/charts.js`, plus 3 vendored engine files.
- 121 `capture_exception` sites against 237 `except` clauses in `app/`; 62 `Sentry.captureException` sites in frontend source.
- `_sentry_before_send` (`app/main.py:79`) groups connection errors; `_sentry_traces_sampler` (`:65`) reduces noise from worker polling.
- Sentry, production, unresolved, 14 days: 6 issues and 12 events. Six events are user feedback messages. The rest are two chess.com archive warnings, one service-worker timeout, one engine watchdog timeout and two network errors.

### 4.4 Secrets and configuration

- The credential sweep found 0 high-confidence and 0 review files. Only `.env.example` is tracked.
- Startup fails outside development when `SECRET_KEY` is still the placeholder (`app/core/config.py:222-227`).
- `BLOB_BACKFILL_BEFORE_IDLE` (`config.py:106`) and `MAIA_INTRA_OP_THREADS` (`:179`) are still missing from `.env.example`.

### 4.5 Code smells

- No TODO, FIXME, XXX or HACK in `app/` or `frontend/src`. The two hits in `scripts/gen_benchmarks.py:179,190` are a deliberate stub mechanism.
- `app/core/opponent_strength.py` (61 LOC) is dead: nothing in `app/`, `tests/` or `scripts/` uses its functions, and its coverage is 0%. The backend has no dead-code check comparable to knip.
- 81 functions exceed the soft complexity target of 15 (76 last time). The highest include `_build_eval_series` at 56 and `_build_card` at 50 in `library_service.py`. The project treats this as guidance, not a gate.
- 6 legacy `# type: ignore` remain (`import_service.py:603,1237,1244,1623,1626`, `tactic_detector.py:2732`). The one at `import_service.py:603` says it exists for test mocks.
- The 7-day token lifetime is a bare `604800` twice (`app/users.py:371,504`).
- The unreleased changelog contradicts itself: `CHANGELOG.md:15` says one finished mode keeps the streak, `:22` says every switched-on mode must be done. Line 15 matches the newest commit.

### 4.6 Maintainability and tests

- Backend tests run against real PostgreSQL databases cloned from a migrated template (`tests/conftest.py:50-58`). 6,601 test functions expand to 8,315 cases.
- The weakest backend coverage is in thin HTTP and setup code: `position_bookmarks.py` 63%, `train.py` 72%, `store_paste_game_service.py` 73%.
- CI gates are listed in §3. The `test` job aggregates all jobs and cannot be skipped into passing (`ci.yml:313-321`).
- The committed IDE profile only turns off spell checking. All real enforcement is in CI.
- 168 migrations; 12 have an empty `downgrade()`, and all 12 state the reason in the docstring. The previous report said they were unmarked. That was wrong, and the finding is withdrawn.
- All human commits come from one person. The written record (comments with reasons, phase summaries, the data-gap register) is the main mitigation.

### 4.7 Security

- Canonical probes: the only f-strings passed to `execute` are in Alembic migrations and use constants. No CORS wildcard; CORS is limited to localhost (`app/main.py:285`). `send_default_pii=False` (`:275`).
- Two queries build SQL with f-strings inside `text()` (`eval_queue_service.py:425,486`). Both insert fixed fragments and bind the values, and the code says so.
- **Fixed:** the CSP is enforced with `frame-ancestors 'none'` (`deploy/Caddyfile:105`), and CI fails if it reverts to report-only (`ci.yml:288-298`).
- An AST scan of all 107 routes found 3 without a user, token or operator dependency: Google sign-in availability, guest creation (rate-limited) and the public push key. All three are meant to be public.
- The 7-day bearer token is stored in `localStorage` (`frontend/src/hooks/useAuth.ts:58,78`). With the CSP enforced and revocation in place, the remaining risk is modest. Guest tokens last 365 days (`app/users.py:374`).
- Open CodeQL alerts with a security severity: 5 high and 3 medium. The high ones flag `Math.random`; its uses in the source are cosmetic (persona choice, copy variants, bot timing, piece color). The medium ones flag logging of a worker name that an operator-authenticated client sends (`eval_remote.py:1182,1560`). None looks exploitable, but untriaged alerts hide the next real one.

### 4.8 Database design

- 53 foreign keys in `app/models/`, all with an explicit `ondelete`. Of the 27 that reference `users`, 25 cascade and 2 set NULL by design (`benchmark_ingest_checkpoint.py:68`, `train_weekly_standing.py:105`).
- 78 check constraints, 25 unique constraints or unique indexes, 52 explicit indexes, no timezone-less timestamps.
- Autogenerate compares column types (`alembic/env.py:97,170`).
- Four native enums remain on `games` (`app/models/game.py:23-35`), against the house rule, which allows aligning them when the table is next changed.

### 4.9 Frontend quality

- `strict`, `noUncheckedIndexedAccess`, `noUnusedLocals` and `noUnusedParameters` are on (`frontend/tsconfig.app.json:26-32`).
- No `any`, no `@ts-ignore`, 1,374 `data-testid`, 236 `aria-label`, no `<div onClick>`.
- 35 `eslint-disable` comments, 27 of them for `exhaustive-deps`.
- Remaining hex colors are Google's logo, SVG icon strokes and two named constants (`MoveExplorer.tsx:260`, `arrowColor.ts:23`).
- `Analysis.tsx` shrank from 2,820 to 2,694 LOC and `TrainSolveScreen.tsx` from 2,101 to 2,052. Dead exports are blocked in CI by knip.

### 4.10 Observability

- `/api/health` checks the database with a 2-second limit and returns 503 on failure (`app/main.py:320-352`).
- A daily job writes a production health report covering backups, server load, data canaries and logs (`bin/morning_health_check.sh`, `docs/production-runbook.md:160`).
- Log lines are plain text (`app/main.py:129`). There is no request ID anywhere in `app/`, `frontend/src` or `deploy/`, and container logs are kept for about an hour, so Sentry is the only durable record.
- Frontend stack traces in Sentry are minified: no source maps are uploaded. This is known and parked as `SEED-189`.

### 4.11 Performance

- **Connection held during the LLM call.** `generate_insights` takes a transaction-level lock on the request session and then waits for the model (`insights_llm.py:2671,2692`); its own comment notes that the connection is held for the whole call (`:2669`). On prod, 81 calls in 30 days had a median of 11.4 s, a 95th percentile of 36.4 s and a maximum of 69.8 s. No timeout is set in that module. The pool allows 20 connections (`app/core/database.py:23-24`).
- **Connection held during engine work.** `GET /threat-check/position-threats` queries on the request session and then runs two Stockfish searches and a CPU-bound material search (`app/routers/threat_check.py:424-432`), each search allowed up to 10 s (`threat_search.py:36`). Commit `43f7c5b92` fixed this same pattern for drill answers but not here. The endpoint is limited to beta users today.
- `asyncio.gather` is used for engine calls outside sessions, with comments saying why that is safe (`threat_overlay.py:64-67`). No `requests` or `time.sleep` in `app/`.
- Bulk position inserts use COPY (`game_repository.py:505`), and the pool size carries its out-of-memory rationale (`database.py:12-20`).
- Not verified: behavior under load. The repo has no API load-test results.

### 4.12 Disaster recovery and backups

- **Fixed since the last report.** Phase 265 added nightly encrypted dumps to Backblaze B2. The server's key cannot delete them, so a compromised server cannot destroy its own backups.
- A manifest is uploaded last, so an interrupted dump is never mistaken for a complete one (`restore-runbook.md:31-33`).
- The morning health check fails on a stale backup and warns when the last drill is too old. Today it reported 16 complete daily backups and a drill 13 days ago.
- Remaining gaps: no point-in-time recovery, so up to a day of data can be lost, and no timed restore on server hardware. The private key exists only in 1Password, and the runbook itself advises a second copy (`restore-runbook.md:44`).

### 4.13 Data privacy and GDPR/FADP

- **The privacy page is out of date.** It names Sentry and Hetzner and then says data is shared with nobody else (`frontend/src/pages/Privacy.tsx:49-63`). The system also uses:
  - Google Gemini for the endgame report. Prod logged 223 calls to `gemini-3.8-flash` in the last 90 days. The prompt holds playing statistics; no username or email was found in the prompt code.
  - Resend for password-reset emails (`app/services/email_service.py:43`).
  - Backblaze B2 for encrypted backups (`docs/restore-runbook.md:13`).
  - Cloudflare as the proxy for all traffic (`deploy/Caddyfile:25-33`).
  - Google Fonts, loaded on every page, which sends the visitor's IP address to Google (`frontend/index.html:8`).
- The page says passwords are hashed with bcrypt (`Privacy.tsx:36-37`). The app uses Argon2id.
- Deletion is by email request, and the operator runs `DELETE FROM users` by hand (`train_weekly_standing.py:22-25`). Cascades and a name-erasing trigger make that effective, but no written procedure was found in `docs/`, and there is no user-facing endpoint.
- The page promises deletion of all data without mentioning that monthly backups keep it for up to 12 months.
- No data-export endpoint exists.
- **Resolved on 2026-12-15, after the audit:** a full production dump from 2026-10-04 was still in the gitignored `temp/` folder of the development machine. The offsite backups made it unnecessary, and it has been deleted.

### 4.14 Dependency management and supply chain

- **Automation:** Renovate is active, with 23 merged PRs in 90 days. Non-major updates automerge behind the required check; frozen packages carry a dated reason (`renovate.json`).
- **Lockfiles:** committed and enforced in CI and in the Docker builds.
- **Audit tooling in CI:** pip-audit `--strict` with two documented exceptions (`ci.yml:77-87`), audit-ci, Trivy and CodeQL.
- **Base image pinning:** all Dockerfile bases and Postgres are pinned by digest. Umami is pinned by tag only (`docker-compose.yml:137`).
- **Action pinning:** every GitHub Action uses a movable tag. The one that matters is `appleboy/ssh-action@v1` (`deploy.yml:43`), a third-party action that receives the production SSH key.
- **Known advisories:** 2 open Dependabot alerts (css-what medium, minimatch low), both development-only.
- CI validates the Caddyfile with Caddy 2.11.6 (`ci.yml:282`) while prod runs 2.11.9 (`frontend/Dockerfile:13`).

### 4.15 Frontend bundle and performance

- **Production bundle size** (build of 2026-12-14): entry chunk 1,564,237 B raw, 460 KB gzipped, unchanged from 461 KB. `index.html` preloads nine more chunks, for ≈683 KB of gzipped JavaScript plus 25 KB of CSS before the first page is fully interactive.
- **Code splitting / lazy loading:** Analysis, Bots, Train and Activity are lazy (`frontend/src/App.tsx:66-75`). Home, Library, Openings, Endgames, Admin, Privacy and the auth pages are imported directly (`App.tsx:33-45`), so every visitor downloads the admin page, and the entry chunk contains the chart library.
- An 81 KB gzipped chunk named `maiaWorkerErrors` is among the preloads, although it sounds engine-specific.
- **Source map exposure:** only the service-worker maps ship (`sw.js.map`, `workbox-*.js.map`). Application source maps are neither shipped nor uploaded to Sentry.

### 4.16 CI/CD execution speed

- **Observed workflow duration:** last 10 green `ci.yml` runs took 6 m 21 s to 10 m 05 s, median 7 m 41 s (7 m 31 s last time). 19 of the last 20 runs passed.
- **Test parallelization:** pytest runs serially in CI on purpose. Locally the full suite takes 99 s with `-n auto`.
- **Dependency caching:** uv and npm caches are on (`ci.yml:42,192`).
- **Matrix / sharding:** three parallel jobs; no sharding within a suite.
- **Deploy automation:** manual dispatch with a green-tree check. The server rebuilds with `--no-cache` each time (`deploy.yml:71`).

### 4.17 Technical debt and legacy stack

- **Language runtime versions:** Python 3.14 and Node 24, both current.
- **Framework majors vs latest:** React 19, Vite 8, Vitest 5, Tailwind 4, FastAPI 0.141 and SQLAlchemy 2. Newer majors are available for `chess` (2.0.0; installed 1.11.2), `cryptography`, `jsdom` and, transitively, `anthropic` and `google-genai`.
- **Legacy-technology exposure:** none detected.
- **Dependency maintenance status:** checked with `npm outdated`, `npm view` and `uv pip list --outdated`. No direct npm package is marked deprecated, and none of the 12 repositories spot-checked is archived. These have had no release for about 18 months or more: `@dnd-kit/*` (3 packages), `clsx`, `class-variance-authority`, `qrcode.react`, `vaul`, `next-themes`, `cmdk`, `chess.js`. All are UI or rules helpers, not security code.
- **Deprecated APIs in use:** none found.
- **Build tooling currency:** Vite 8, uv, ruff and ty are current.
- **Blocked upgrades:** onnxruntime 1.29.0 (newer versions crash on the Maia model), onnxruntime-web 1.27.0 and Stockfish 18, all owner decisions with reasons in `pyproject.toml` and `renovate.json`. Python is capped below 3.15 until onnxruntime can move.

---

## 5. Findings Register

**Severity**: Critical = production-blocking or data-loss risk; High = likely to cause incidents within 3 months; Medium = real risk but bounded; Low = minor quality/hygiene.
**Confidence**: Verified / Likely / Inferred.
**Effort**: ≤1h / half-day / 1d / >1d.
Brackets give the status against the 2026-11-28 report.

| ID | Dimension | Finding | Severity | Confidence | Evidence | Effort |
|---|---|---|---|---|---|---|
| F-01 | Data privacy | Privacy page omits Google (Gemini, Fonts), Resend, Backblaze and Cloudflare, claims no other sharing, and names the wrong password hash [new] | High | Verified | `Privacy.tsx:36-63`; `email_service.py:43`; `index.html:8`; `Caddyfile:25-33` | ≤1h |
| F-02 | Data privacy | Account deletion is a manual SQL statement with no written procedure; 12-month backup retention is not disclosed [open, was F-02 High] | Medium | Verified | `Privacy.tsx:69-80`; `train_weekly_standing.py:22-25`; no delete-account route | half-day |
| F-03 | Performance | Insight generation holds a pooled connection during the LLM call (up to 70 s seen) with no timeout set in the module [new] | Medium | Verified | `insights_llm.py:2669-2692`; `database.py:23-24` | half-day |
| F-04 | Performance | `position-threats` holds a connection during engine searches [new] | Medium | Verified | `routers/threat_check.py:424-432`; compare commit `43f7c5b92` | ≤1h |
| F-05 | Dependency mgmt | Third-party deploy action with the production SSH key is on a movable tag [new] | Medium | Verified | `deploy.yml:43-47` | ≤1h |
| F-06 | Frontend bundle | ≈683 KB gzipped JavaScript preloaded on the first page; admin and chart pages are in the entry chunk [open, was F-07] | Medium | Verified | `App.tsx:33-45`; `frontend/dist/index.html:51-59` | half-day |
| F-07 | Observability | Plain-text logs, no request ID, about 1 hour of log retention [open, was F-06] | Medium | Verified | `app/main.py:129` | half-day |
| F-08 | Observability | No frontend source maps in Sentry [open, was F-11; `SEED-189`] | Medium | Verified | `frontend/vite.config.ts` | half-day |
| F-09 | Data privacy | No data export [open, was F-09] | Medium | Inferred | no export route in `app/routers/` | half-day |
| F-10 | Architecture | `train_repository.py` at 5,638 LOC, still growing [open, was F-08] | Medium | Verified | `app/repositories/train_repository.py` | 1d |
| F-11 | Maintainability | Bus factor 1 [open, was F-10] | Medium | Verified | 90-day `git shortlog` | >1d |
| F-12 | Data privacy | Old full production dump kept on the development machine [new; **resolved 2026-12-15**, file deleted] | Medium | Verified | `temp/flawchess-prod-2026-10-04.dump` (gitignored, now gone) | done |
| F-13 | Security | 7-day token in `localStorage` [open, was F-05 Medium; lower now that the CSP is enforced] | Low | Verified | `useAuth.ts:58,78`; `users.py:371` | >1d |
| F-14 | Security | 8 CodeQL security alerts not triaged; all look like false positives or low risk [new] | Low | Likely | `TrainReveal.tsx`, `ThreatCheckDrill.tsx`, `eval_remote.py:1182,1560` | ≤1h |
| F-15 | Disaster recovery | No point-in-time recovery; server restore not timed [was part of F-04] | Low | Verified | `restore-runbook.md:15-16`; prod `archive_mode = off` | 1d |
| F-16 | Code smells | Unreleased changelog gives two opposite streak rules [new] | Low | Verified | `CHANGELOG.md:15,22` | ≤1h |
| F-17 | Code smells | Dead module `opponent_strength.py` [new] | Low | Verified | `app/core/opponent_strength.py:1-61`, 0% coverage | ≤1h |
| F-18 | Architecture | SQL in routers without a documented exception [open, was F-12] | Low | Verified | `eval_remote.py:512-1280`; `imports.py:511-515` | 1d |
| F-19 | CI/CD speed | CI validates the Caddyfile with 2.11.6, prod runs 2.11.9 [new] | Low | Verified | `ci.yml:282`; `frontend/Dockerfile:13` | ≤1h |
| F-20 | Code smells | 6 legacy `type: ignore` in `app/` [open, was F-15] | Low | Verified | `import_service.py:603-1626`; `tactic_detector.py:2732` | half-day |
| F-21 | Database design | 4 native enums on `games` [open, was F-16] | Low | Verified | `app/models/game.py:23-35` | 1d |
| F-22 | Secrets / config | 2 settings missing from `.env.example`; bare `604800` twice; Umami not digest-pinned [open, were F-18, F-19, F-20] | Low | Verified | `config.py:106,179`; `users.py:371,504`; `docker-compose.yml:137` | ≤1h |

**Closed since 2026-11-28:** F-01 offsite backups and F-04 restore runbook and drill (Phase 265), F-03 enforcing CSP (`a7141b473`). **Withdrawn:** F-17, because all 12 empty downgrades do document their reason. **No longer tracked:** F-13 (large page components, now shrinking) and F-14 (serial CI tests, a recorded decision).

---

## 6. Substantial Problems Worth Addressing

1. **Correct the privacy page.** It tells users their data goes only to Sentry and Hetzner, while Google, Resend, Backblaze and Cloudflare also process some of it. List each service with its purpose, fix the password-hash statement, and state how long backups are kept. Hosting the two fonts yourself would remove Google Fonts from the list and also speed up the first page. The wording should get a legal check. *(effort: ≈1 hour for the text, 1-2 more to self-host fonts; maps to §5 F-01)*
2. **Make account deletion a real feature.** The cascades and the name-erasing trigger already exist. What is missing is a confirmed `DELETE` endpoint with a Settings button, or at least a short written procedure for the operator. *(effort: half-day, maps to §5 F-02)*
3. **Release the database connection before slow work.** For `position-threats`, end the read transaction before calling the engine, as `43f7c5b92` does for drill answers. For insights, the per-user lock needs a replacement that does not depend on an open transaction, and the model call needs an explicit timeout. At today's volume this is a latent risk: 20 slow requests at once would block the whole API. *(effort: ≈1 hour and half a day, maps to §5 F-03, F-04)*
4. **Pin the deploy action to a commit.** If the `v1` tag of `appleboy/ssh-action` were ever moved to malicious code, the next deploy would hand over the production SSH key. Pin it by commit hash; Renovate can keep it updated. *(effort: ≈15 minutes, maps to §5 F-05)*
5. **Cut the first-page download.** Load Admin, Endgames, Openings, Library and Privacy lazily, as the other four pages already are. Then check what the 81 KB `maiaWorkerErrors` chunk contains, and add a size limit to CI. *(effort: half-day, maps to §5 F-06)*
6. **Resolved: old production dump deleted.** It held every user's email address and password hash, and the offsite backups replace it. Deleted on 2026-12-15, after the audit. *(maps to §5 F-12)*

---

## 7. What's Notably Good

- **Backups designed against the likely failures.** Encrypted to a key the server does not have, protected from deletion by the server, checked every morning and restored every month (`bin/backup_db.sh`, `bin/restore_drill.sh`).
- **Audit findings get closed at the root.** All three operational High or Medium items on backups and CSP were fixed within days, and the CSP fix came with a CI guard against silent reversal (`ci.yml:288`).
- **A test suite that keeps pace.** 95% backend coverage held while `app/` grew by about 12%, against a real database and in under two minutes locally.
- **An honest incident register.** `.planning/DATA-GAPS.md` records 31 data incidents with cause, size, prevention and repair state, and links them to daily canary checks.
- **Server-side authority over volunteer workers.** Workers supply engine output, but the server decides what counts as a flaw (`eval_remote.py:12-21`).
- **Constraints as a habit.** Every one of 53 foreign keys has an explicit delete rule, including all the new Threat Check tables (`app/models/threat_check.py`).
- **CI that explains slow runs.** Statements over 5 seconds are logged with their query plan, built after a rare planner stall (`ci.yml:127-153`).

---

## 8. Recommended Actions

### Immediate (this week — small, high signal)

1. Correct the privacy page (≈1 hour). Closes the only High finding.
2. Pin `appleboy/ssh-action` by commit hash (≈15 minutes). The old production dump is already deleted.
3. Before merging Phase 282, remove the outdated streak line at `CHANGELOG.md:22` (minutes) and release the connection in `position-threats` (≈1 hour).
4. Clear the small items in F-17, F-19 and F-22, and dismiss or fix the CodeQL alerts (≈2 hours together).

### Short term (this month — quality-of-life)

5. Account deletion endpoint with a Settings button (half-day).
6. Free the connection during insight generation and add a timeout (half-day).
7. Lazy-load the remaining pages and add a bundle size limit in CI (half-day).
8. Upload source maps to Sentry, as planned in `SEED-189` (half-day).

### Medium term (next quarter — only if needed)

9. **Dependency updates (Dependabot / Renovate)** — already in place. Use the dashboard to decide on held majors, `chess` 2.0 first, since the whole backend depends on it.
10. Request IDs and structured logs (half-day).
11. Split `train_repository.py` by sub-feature, following the Threat Check layout (1 day).
12. Data export as PGN and JSON (half-day).
13. Point-in-time recovery, only if losing up to a day of data becomes unacceptable (1 day).

---

## 9. Bottom Line

FlawChess is a well-tested, carefully documented production system, and it is in better shape than it was 17 days ago. A new contributor should expect strict conventions that CI enforces and comments that explain why things are the way they are, along with a few very large files in the training and evaluation code. No rewrite is needed. The operational gap that dominated the last report is closed, and what remains is mostly small: a privacy page that has to catch up with the system, two endpoints that hold connections too long, and a heavy first page load. In one sentence: "The backups are now solid; the next hour belongs to the privacy page."
