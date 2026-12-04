# Project State: FlawChess

Kept by hand: the current position and the open threads carried forward. Update it together
with a phase's `SUMMARY.md` (see `CLAUDE.md` "Project Management"). The GSD-era state file,
with its accumulated decisions, quick-task log and metrics up to the v2.32 close, is archived
as `milestones/STATE-through-v2.32.md`.

Workflow: vanilla Claude Code on trial since 2026-11-26 (SEED-261122-v4c). Next phase number: 273.

## Current Position

Phase: 252 (Short Engine Line Repair Backfill, standalone, 6/10)
Plan: 252-08 (benchmark lane re-walk running since 2026-12-02, about a week at ~226 games/h; then plan 10 Task 3 node-0 pass on the lane, the benchmark retag, and plan 09's §5 refresh). Prod is finished: short-line feed, node-0 pass and prod retag done 2026-12-02 (252-07 and 252-10 summaries). **Blocked (owner, 2026-12-02):** plan 09's §5 refresh and the phase close wait for SEED-261202-k8r's benchmark repair (the SEED-076 incremental lease drops flaws at entry plies and loses flaw lines on prod and the benchmark engine lane); the benchmark re-walk keeps running. **Truncated-mate depth fix (2026-12-04):** prod retagged with `retag_flaws.py --only-mate` (149,380 rows, `reports/retag/retag-2026-12-04.md`). The benchmark needs no separate run: its planned full retag above delivers the fix, provided it runs with code from `1dcb752ef` onward. Benchmark reports don't read tactic depth.

Status: v2.30, v2.31 and v2.32 closed 2026-11-26; Phase 252 still executing

Phase 264 (avatar comments on the game blunder, SEED-261126-g8b) is done: squash-merged to `main` 2026-11-28 after the owner approved the spot-check (AC-13), with D-19 to D-25 amended during implementation (move and icon as the subject, facepalm score sentence on every scored line, "Also fine" in the verdict). Deployed 2026-11-28 in release #520; SEED-261126-g8b closed.

Phase 266 (facepalm score for sideline blunders, SEED-261128-lf7) is done: squash-merged to `main` 2026-11-28 with the type line on stored blunders, the popover wording and the strip layout (D-14 to D-20, owner decisions of the same day). AC-1 to AC-8 pass, two independent reviews. Deployed 2026-11-29 in release #524.

Phase 267 (two-column + tabs layout for /analysis, SEED-261129-pi6) is done: squash-merged to `main` 2026-11-29 after three owner UAT rounds (board controls in the right panel from lg, Stockfish switch in Settings, no strip line cap, 64px eval chart, Feedback as a nav item instead of the floating button, Maia card "Human Move Probability" with a chart that fills the tab). AC-1 to AC-13 pass, `/code-review` found five nits (two fixed, two not defects, one deferred). Deployed. SEED-261129-pi6 done; follow-up idea SEED-261129-q3s (board/tabs splitter on the portrait analysis page).

Phase 268 (desktop boards fit the screen + corner resize grip, SEED-261201-r7k) is done: squash-merged to `main` 2026-12-01. AC-1 to AC-13 pass, `/code-review` found seven issues (all fixed), the owner kept the 880px default ceiling (D-10) and the grip feel on centred pages. Deployed 2026-12-01 (#532). SEED-261201-r7k closed; SEED-261129-q3s (phone-portrait splitter) stays open and should reuse `lib/boardSizePreference.ts`.

Phase 269 (compose the puzzles session on Start, SEED-261202-6uw) is done: squash-merged to `main` 2026-12-02. Visiting Train Today only reads (`GET /train/sessions/current`); Start/Resume composes and stamps `entered_at`; the badge counts the full session size before Start. AC-1 to AC-8 pass (browser UAT on a dev guest), `/code-review` found 3 defects and 5 nits, all fixed with revert-proven tests. Deployed 2026-12-02 09:09 UTC (#534); the owner confirmed the Start flow works on prod. SEED-261202-6uw closed.

Phase 270 (Best / Punish on their own row in the move-info strip, SEED-261202-oqu) is done: squash-merged to `main` 2026-12-02. The strip's headline takes the full width with Best | Punish (or the line stepper and Done) on a row under it; the strip grows only when buttons show. Best on every move (D-09 to D-11) was split out before code to SEED-261202-b7t because `game_positions.pv` exists almost only at flaw plies (D-17); on the shortest phones the move list yields to the strip on flaw moves (D-18, owner). AC-1 to AC-7 pass (browser UAT, tests). Follow-ups on main the same day: eval chart under the strip, the strip and chart on a lighter footer band, the type part ("loses material") next to tactics, no load-time chart tooltip in Analysis (SUMMARY.md). Not deployed yet.

Phase 271 (lease skip fix and backlog repair, SEED-261202-k8r): the forward fix is merged to `main` on 2026-12-03 (first integration point, D-15). `phases/271-lease-skip-fix-and-repair/PLAN.md` holds the design, the owner-confirmed proposals P-1 to P-7, the pre-fix canary values, the independent review and its outcome (section 4a). The phase stays open: SUMMARY.md is written at its end. It is live on prod since 2026-12-02 23:56 UTC (release #536). Open threads: (1) AC-9 canaries on games completed after the deploy: the first reading (02:45 UTC, one game only) is clean, see PLAN section 6; the second reading (221 games, 07:50 UTC on 2026-12-03) is clean too (0.09% rows without a best move, 0 empty lines, entry flaws back); a week-later reading is still due, then reset the provisional canary thresholds in `bin/health_check.sh`; (2) AC-8 "after" numbers from the new `worker_heartbeats` counters, plus a second pre-fix-comparable heartbeat sample (T0 in `temp/phase-271/`); (3) the benchmark lane on port 8001 still runs the old code and its DB lacks migration d5f7b9c1e486; it is restarted only when the Phase 252 re-walk allows (run `bin/benchmark_db.sh start` first); (4) the backlog repair: the script (`scripts/repair_lease_skips.py`) is merged to `main` on 2026-12-03 (second integration point) after the independent review of claims 6 to 9 (one blocker and four must-fix findings, all fixed, PLAN section 6) and a repeated census and dry run (1.65M searches on prod, entry flaw rate 14.2% in the sample, all gates pass). The inline feed is decided. Then the prod run, the benchmark run (after the lane backend restart), retags and the benchmark regeneration. The 1% pilot ran on prod on 2026-12-03 (7,293 games walked, 4,092 written, every gate and the D-19 check pass, PLAN section 6); the cursor stands at 7,293 in `temp/lease-repair/` on ai-slim. Next: the full prod run. SEED-261202-e4n waits for this phase's repair.

Phase 272 (more data canaries for the import and analysis pipeline, SEED-261204-w3p): promoted 2026-12-04, `phases/272-pipeline-canaries/CONTEXT.md` written (D-01 to D-14, AC-1 to AC-16), branch `phase/272-pipeline-canaries` created, no plan and no code yet. Start after Phase 271's week-later canary reading (about 2026-12-10), which resets thresholds in the lines this phase moves.

Last activity: 2026-12-04 - Phase 272 promoted (pipeline canaries, SEED-261204-w3p), no code yet

Open threads carried forward (not blockers):


- Phase 269 follow-up (`phases/269-compose-puzzles-on-start/UAT.md`): a few days after the release, read the `train.compose` Sentry span; p95 > 2 s opens a seed for faster composition. The `entered_at` check passed on release day (only pre-deploy rows lack it); re-run it alongside the span read. Known trade-offs: the badge can overcount when foreign blunders run short (D-03), and the "no own puzzles today" sentence now shows only after Start.

- Phase 268 follow-up: a few weeks after the release, read the `option-change` / `board-size` Umami events to decide whether the grip stays.

- Phase 267 follow-ups: device check on the Fold8 inner screen in landscape (`docs/mobile-foldable-layout.md`); `feedback.source` stays `floating_button` for all user-opened feedback (nav, drawer, analysis More menu), a new value needs a `ck_feedback_source` migration.

- Phase 265 (offsite DB backups, SEED-261128-hlo): deployed 2026-11-28, first prod backup (6.0 GB, 11 min) and first restore drill (12 min, counts equal prod) passed, cron installed. Open: confirm the first scheduled run of 2026-11-29 00:15 UTC in the morning health check (AC-10), then repeat `bin/restore_drill.sh` monthly (the health check warns after 35 days). rclone on the server is from rclone.org and needs manual updates.

- Workflow trial (SEED-261122-v4c, closed): after two or three vanilla phases (264 onward), judge the trial on wall-clock time per phase, rework found by the review, and escaped defects per phase against the GSD baseline (phases 244–251, about 1.1 defect fixes per phase) in `seeds/closed/SEED-261122-v4c-...md`. Compare like with like (a new interactive flow against 249, a data or scoring phase against 247, 248 and 250). Then drop "on trial" from `CLAUDE.md`, or reinstall GSD with the command in the seed.

- Phase 263 accepted as is: WR-03 score bubble on an exhausted day, out-of-band picks at level about 1000 and 2300+ (263-UAT.md). Band draw at LIMIT 200 runs at 492 ms of a 500 ms budget on prod.

- Phase 261 share acceptance: about a week after the release, run `uv run python scripts/blunder_check/caught_rate.py --db prod --since <release date>` over the prod tunnel; accept when the verdict is accept (n >= 500, 95% interval overlapping [0.18, 0.26]); a fail below 0.18 points to an arm dropped somewhere (Pitfall 1).

- Phase 251 follow-ups: review WR-04 (Start within 600 ms of a settings edit drops the pending save), IN-02 (level options duplicated in three components), IN-03 (stale medal-cap comment); launch-notice copy says "Change the amount on the card" though the size lives in the settings row; owner should know assumption A8 (~3.6% sparse-weekday users who split modes across days can lose that day) and W-06 (puzzles on with no material still needs a warm-up session for the streak); low-urgency `drill_sessions (user_id, session_date)` index; `complete_session` could take `user_id` as defense in depth.

- Phase 246 WR-01: archive query has no `drill_solves` index, revisit near 300k rows.
- Phase 241 follow-ups: suspected bugs (INVENTORY §7.2) verified and captured as SEED-202 (start with the tier-4 lichess flag); §7.1 (50 seed candidates) still awaits an owner pass; review IN-01 (`frontend/CLAUDE.md` names two nonexistent components) open.
- Phase 240 after-change funnel not read yet: compare first-session abandonment against `milestones/v2.26-phases/240-.../240-FUNNEL-BEFORE.md`.
- Train grade audit (SEED-193 follow-up): tooling done 2026-10-09 as `temp/grade-audit/phone_grade_audit.py` (gitignored; reads `drill_solves.phone_grade` over the prod tunnel in a READ ONLY transaction, derives keys with the app's own `answer_key_for`, then a depth-18 spot check with local Stockfish). Run around 2026-10-22: `bin/prod_db_tunnel.sh` then `uv run python temp/grade-audit/phone_grade_audit.py --db prod --sample 300 --workers 8 > temp/grade-audit/report-$(date +%F).txt`. Smoke reading at n=140 records (report-smoke-2026-10-09.txt): server-graded moves 30/30 phone agreement; phone vs d18 31/40, phone `inaccuracy` the weak tier (2/8 confirmed). Too small to act on. Missing records skew toward fast Next presses and slow devices (236 WR-02, deferred).
- Pending reads: Train telemetry and the weekly-leaderboard effect (~2026-10-25, data from 2026-10-05); feedback-ask yield (`feedback.source = 'milestone_ask'` vs `floating_button`); Umami funnels on `train-explore-exit` go flat from release #404 (`train-sideline-fork` replaces it).
- Phase 224 guest levers: all four baselines are now in `reports/growth/guest-activation-baseline-2026-09-17.md` (Lever A metric 2 read 2026-10-03: 459/858 engaged home sessions, 53.5%); post-change readings not yet written up.
- Engine follow-ups: SEED-171 closed with its leftovers listed in `seeds/closed/SEED-171-...md` (cross-FEN Maia batching, non-root candidate cap); real-phone throughput for Phases 226/227 never measured.
- Phase 221: a forced only-move that sheds a piece can read as a sacrifice (game 1459049 ply 21); captured in `.planning/notes/2026-09-13-forced-only-move-tagged-sacrifice.md`, no action requested. Lever if sacrifice noise ever matters: lower `SACRIFICE_CLEARANCE_MAX_DEPTH` (4) and retag.

- TypeScript 7 adopted in Phase 232 (D-01, supersedes Phase 217 D-11) via Microsoft's side-by-side alias: `typescript` is `@typescript/typescript6` (TS6 JS API for typescript-eslint and eslint-plugin-sonarjs) and `@typescript/native` is `typescript@7` (the `tsc` in `npm run build`). Unwind once TS 7.1 ships its API and a typescript-eslint release accepts it (typescript-eslint#10940); never merge Renovate's `typescript-7.x` branch as-is (it installs 7 under the `typescript` name and breaks lint).
- Phase 217 device legs (iOS <16.4 no-SIMD, low-memory OOM, WebGPU adapter) deferred for lack of hardware (`v2.16-phases/217-.../217-UAT.md`).
- Phase 215's `Train.guestGate.test.tsx` full-run flake still deferred (`v2.15-phases/215-.../deferred-items.md`).
- SEED-163 (analytics population excludes bot games) captured 2026-09-04, unscheduled.
- SEED-164 resolved by Phase 220 (deployed 2026-09-11); the `disagreements >= 2` few-days watch on `opening_position_eval` is still open.
- SEED-158 re-scoped 2026-09-06: the iOS OOM half is closed (quick task 260906-p54); what remains is WebGPU failing on capable devices (iPhone 14 Pro iOS 26, Linux Brave/Chrome, a Windows 11 notebook), everyone silently on the wasm fallback. Collect the `[maia-worker]` console fallback lines first.
- Sentry 11 deploy watch (Phase 232): prod bundles `tracesSampleRate` 0.1 (read from the live bundle 2026-10-04), so v11 span streaming and the Web Vitals now built into `browserTracingIntegration` change span volume. After the release that ships Phase 232, check span usage in Sentry Stats and lower `VITE_SENTRY_TRACES_SAMPLE_RATE` in `.prod.env` if quota climbs. Source-map gap captured as SEED-189.

## Project Reference

See: .planning/PROJECT.md (updated 2026-11-22 after Phase 259)
Core value: Position-precise WDL across openings + endgames + time pressure on top of users' actual chess.com / lichess games, with personalized LLM commentary and an auto-generated opening-strengths/weaknesses report.
Current focus: **v2.30, v2.31 and v2.32 closed 2026-11-26**; phases 247–263 except 252 regrouped into v2.30 Blunder Check & Facepalm Score (247–251, 253–256, releases #464–#491), v2.31 Facepalm Refits & Move Quality (257–262, #492–#506) and v2.32 Foldable & Tablet Layouts (263 + layout quick tasks, #507–#515), each tagged with a GitHub release on a production forward-port. No open milestone. Phase 252 (SEED-261112-s4v) stays active: plans 07–10 (prod re-walk and retag, node-0 pass, benchmark repair, §5 zone refresh) remain, and it closes into whichever milestone is open when it finishes.
