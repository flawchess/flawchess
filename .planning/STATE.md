# Project State: FlawChess

Kept by hand: the current position and the open threads carried forward. Update it together
with a phase's `SUMMARY.md` (see `CLAUDE.md` "Project Management"). The GSD-era state file,
with its accumulated decisions, quick-task log and metrics up to the v2.32 close, is archived
as `milestones/STATE-through-v2.32.md`.

Workflow: vanilla Claude Code on trial since 2026-11-26 (SEED-261122-v4c). Next phase number: 283.

## Current Position

Phase 281 (one stored eval convention, SEED-261202-e4n) merged to `main` and released 2026-12-10 (PR #551): every entry-eval reader takes the eval of the entry position, the entry pass writes post-move, benchmarks and the nine entry-eval CDF metrics regenerated. Prod, benchmark and dev rows moved, canary s 0, prod CDF seeded and percentiles recomputed (`phases/281-strict-entry-eval/UAT.md`). Phase 273 (Threat Check, playable MVP on a beta-only Train tab, SEED-261204-z0n) merged to `main` 2026-12-11, not released yet: the drill at `/train/threat-check` and the Threat arrows switch in Settings > Board, both for beta users only, six `threat_check_*` tables (migrations `1d97bdf0d10d` and `a4c6e8f0b392`, one Alembic head). Phase 282, Threat Check as a Train mode (schedule, streak, leaderboards, settings, rules stepper, report button, rule round 5, public launch), is done on branch `phase/282-threat-check-train-mode` and stopped at the owner spot-check (2026-12-12): browser UAT, independent review (five reviewers) with its fixes and the full pre-merge gate are done, `SUMMARY.md` has the evidence per criterion. On 2026-12-14 the owner added D-30 to the phase: the streak needs one finished mode a day instead of every enabled mode, and the badges turn grey once the day counts (tested, browser-checked, separately reviewed). Not merged: the owner goes through `phases/282-threat-check-train-mode/UAT.md` (Q-1 to Q-64, legs L-1 to L-5) first. Next phase number: 283.

Status: v2.33, v2.34 and v2.35 closed 2026-12-09 (retroactive, tags on the forward-ports of releases #535, #543 and #550)

- **v2.33 Analysis Redesign & Desktop Board Fit**: Phases 264 to 270, releases #516 to #535.
- **v2.34 Analysis Data Integrity & Health Canaries**: Phases 252, 271, 272, 274, 275, releases #536 to #543. Phases 252 and 271 closed 2026-12-09, after the tag.
- **v2.35 Best-Move Arrows, Post-Flaw Boards & Second Chances**: Phases 276 to 280, releases #544 to #550.

Per-phase detail is in `MILESTONES.md`, `milestones/v2.3{3,4,5}-ROADMAP.md` and each phase's `SUMMARY.md`. Not released: 17 commits on `main` after the v2.35 tag; the only user-facing one is Phase 252's refit tactic registry (`app/services/tactic_delta_zones.py`, the `[Unreleased]` changelog bullet), which ships with the next release.

Last activity: 2026-12-14 - Phase 282 D-30 (one finished mode completes the streak day) added on the branch (not merged)

Open threads carried forward (not blockers):

- Phase 282 (`phases/282-threat-check-train-mode/UAT.md`): the owner's human UAT before the merge (Q-1 to Q-64 with recommendations; L-1 round-5 labels, L-2 Spike's steps and boards, L-4 Score % verdict, L-5 arrow input on a real phone, which is also 273's AC-14). After the merge and the deploy: L-3, fill the prod pool with `scripts/threat_check/fill_pool.py` (exact commands in L-3). Two weeks after the launch: re-check Score % against real trainers (L-4). Follow-ups noted, not seeded: the Blunder Check twin of "size 0 then N opens a second session" (Q-59), dead rows A2, the beta `position-threats` connection B9 (Q-64). Phase 273's four carried-over fixes are done in 282.

- Phase 281 follow-ups: SEED-261210-r5f (reclassify flaws in the prod lichess games the D-16 move rewrote, list in `temp/entry-eval-move/d16-lichess-games-prod.txt`), SEED-261210-k2j (prod JIT), SEED-261210-w8n (drop the endgame index INCLUDE). Small residue, not seeded: 119 percentile rows of 52 users the recompute did not refresh (pre-existing Stage B upsert-only).

- Phase 274 follow-up (`phases/274-lichess-eval-terminal-line/UAT.md`): prod done (repair 2026-12-05, 0 NULL last-move lines by 2026-12-09, canary i 0; DATA-GAPS #23 done, #24 done on prod). Benchmark relink and tier-4 rebuild done 2026-12-09 (856 armed-lane lines, DATA-GAPS #24 done; the 32,627 NULL last-move lines are in unarmed games the lane never walks by design). Open: the forward-fix query (U-2) and the owner spot-check (U-4). Review finding 2 (lichess-eval flaws classified on lichess evals, lines derived on Stockfish evals) is deferred, pre-existing.

- Phase 280 recall measurement (about three weeks after #550, so around 2026-12-29): catch rate and answer time on repeats against first serves decide the 7/14-day gaps and the due order (own first, then score; oldest-first is the alternative). Deferred: a "blind spots fixed" counter, a line on the first miss that promises the repeat.

- Phase 278 follow-ups (`phases/278-bot-games-settings-toggles/UAT.md`): the owner's prod test with a mostly-bot-games account; remove the deprecated `opponent_type` field of `OpeningInsightsRequest` one release after #549.

- Phase 277 follow-ups: the labelled reply arrow is `best_move` while the Punish line starts with the stored line's first move, which differ on about 0.3% of flaw rows (all three surfaces); `fetch_tactic_lines` has no allowed line for a castling or en-passant flaw (`replay_flaw_move` could serve it).

- Phase 252 follow-ups: the refit tactic registry ships with the next release; a flaw-zone refresh once the benchmark bullet tranche is complete (bullet bands would widen, low_clock x middlegame viable again, then regenerate the §5 diff gate).

- Phase 271 follow-ups: the retag race (a line tier 4 rebuilds while its retag page is in flight can keep old tags; a handful of rows, not measured); SEED-261204-d7q (a stale Analyze job applied over a completed game); SEED-261202-e4n done as Phase 281.

- DATA-GAPS open items (`DATA-GAPS.md`): #26 residue (22 flaws without lines in 9 games, Maia re-score of 1,249 games), not repaired #2, #6, #12, #22 (1 line), #27.

- Phase 272 follow-up (`phases/272-pipeline-canaries/UAT.md`, AC-12): about 2026-12-18, reset the provisional thresholds and floors of canaries d to j in `bin/health_check.sh` from two weeks of `temp/health/<date>.snapshot.txt` (the morning run keeps its raw output there since this phase), check the `Time:` lines against the 10 s budget, and decide the lichess-eval window. Phase 271 reset a, b and c on 2026-12-09 (same constants block). A phase that adds a pipeline-written column adds its canary line (close-phase step 5).


- Phase 269 follow-up (`phases/269-compose-puzzles-on-start/UAT.md`): a few days after the release, read the `train.compose` Sentry span; p95 > 2 s opens a seed for faster composition. The `entered_at` check passed on release day (only pre-deploy rows lack it); re-run it alongside the span read. Known trade-offs: the badge can overcount when foreign blunders run short (D-03), and the "no own puzzles today" sentence now shows only after Start.

- Phase 268 follow-up: a few weeks after the release, read the `option-change` / `board-size` Umami events to decide whether the grip stays.

- Phase 267 follow-ups: device check on the Fold8 inner screen in landscape (`docs/mobile-foldable-layout.md`); `feedback.source` stays `floating_button` for all user-opened feedback (nav, drawer, analysis More menu), a new value needs a `ck_feedback_source` migration.

- Phase 265 (offsite DB backups, SEED-261128-hlo): AC-10 passed (12 nightly backups by 2026-12-09). Repeat `bin/restore_drill.sh` monthly (the health check warns after 35 days). rclone on the server is from rclone.org and needs manual updates.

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
Current focus: **v2.33, v2.34 and v2.35 closed 2026-12-09**; phases 252 and 264–280 except 273 regrouped into v2.33 Analysis Redesign & Desktop Board Fit (264–270, releases #516–#535), v2.34 Analysis Data Integrity & Health Canaries (252, 271, 272, 274, 275, #536–#543) and v2.35 Best-Move Arrows, Post-Flaw Boards & Second Chances (276–280, #544–#550), each tagged with a GitHub release on a production forward-port. No open milestone. Phase 273 (Threat Check MVP, beta only) merged 2026-12-11, unreleased. Phase 282 (Threat Check as a Train mode) is open on its branch.
