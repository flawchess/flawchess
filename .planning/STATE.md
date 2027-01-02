# Project State: FlawChess

Kept by hand: the current position and the open threads carried forward. Update it together
with a phase's `SUMMARY.md` (see `CLAUDE.md` "Project Management"). The GSD-era state file,
with its accumulated decisions, quick-task log and metrics up to the v2.32 close, is archived
as `milestones/STATE-through-v2.32.md`.

Workflow: vanilla Claude Code since 2026-11-26 (SEED-261122-v4c). Next phase number: 294.

## Current Position

Last closed: Phase 293 (play a bot from any position on the analysis board, SEED-261108-n9t with SEED-149; custom-start games are in no statistic; Black-to-move games numbered from ply 1), built and merged to `main` 2027-01-02, **not released**. No migration. Open threads, in `phases/293-play-from-here/UAT.md`: L-1 the prod repair of 561 games (`scripts/repair_black_start_plies.py`) **directly after the deploy**, on the owner's word; L-2 AC-4 and DATA-GAPS #35 after the workers have analysed them again; L-3 the feature on a real phone.

Before it: Phase 292 ("Disagree?" reports for Sparring, shared with Threat Check, SEED-270102-xaa; built and released 2027-01-02, #611). One migration, `a4c8e1d5b7f3`: renames `threat_check_reports` (22 rows on prod) to `disagree_reports` and adds a foreign key to `sparring_turns`. Deferred, in `phases/292-disagree-reports/SUMMARY.md`: a turn whose move grading failed for good cannot be reported.

Before it: Phase 288 (Sparring, SEED-261204-eji, the fourth Train mode) together with Phase 291 (belts for Sparring, SEED-261228-b3t), merged to `main` on 2026-12-29 in one commit and released the same day, #604. It brought five migrations after Phase 290's `d3a7c5e9f1b2`: `b7d9f1a3c5e8`, `c4a8e2f6b1d3`, `d5b9f3a7c2e4`, `e7c1a5d9b3f6` and `f2d8b6c4a1e9`. All on prod. Open threads, in `phases/288-sparring/UAT.md` and `phases/291-sparring-belts/UAT.md`: U-6 grading speed and memory on prod after the first games (query there), U-5 a real phone (arrows, sounds, battery, an iPhone after a puzzle session), and the owner's longer-term questions (is a question at every move too much, are the belts' steps right after a few weeks).

Before it: Phase 290 (the pv lines in `game_flaws` packed as `smallint[]`, SEED-261227-p6d section 1, and a maintenance notice while the API is down; merged and released 2026-12-27 in #596, 6 min 54 s of downtime, prod's DB 44 GB to 27 GB, every line equal to the dump taken before). Open thread from it, in `phases/290-pack-pv-lines/UAT.md`: the Train query times after a few days. Dev and benchmark are converted too, and both carry 288's migrations

Before it: Phase 289 (12 new bots in three rows, about 800, 1800 and 2100, SEED-261224-n4r, and the bot ratings from games against humans, SEED-261224-b7s; merged to `main` 2026-12-24 ahead of Phase 288 and released the same day, #584; frontend and scripts only, no migration). Open threads from it, in `phases/289-new-bots/UAT.md`: U-2 a look at the 12 Exile portraits and the new lines. Later: correct the labels of the new rows from games against humans (`scripts/sparring/bot_strength.py`).

Before it: Phase 287 (light app themes Frozen Lake and Zen Garden; built 2026-12-23 without a phase folder, recorded as a phase at closing; merged to `main` and released 2026-12-23 in #580; frontend and art generators only, no migration). Open threads from it, in `phases/287-light-themes/UAT.md`: L-1 both themes on a real phone, done by the owner 2026-12-23; L-2 light theme usage in Umami, together with Phase 286 L-2. Before it: Phase 286 (app themes: Chess Clock, Pawn of Exile and Old Library beside the unchanged Classic, picked in the settings and kept on the device; built 2026-12-22 without a phase folder, recorded as a phase at closing; merged to `main` and released 2026-12-22 with #575; frontend plus one feature-route step, no migration). Open threads from it, in `phases/286-app-themes/UAT.md`: L-1 the themes on a real phone, done by the owner 2026-12-23; L-2 theme usage in Umami about four weeks after the release. Before it: Phase 285 (Threat Check question exclusions, SEED-261220-s7t, merged to `main` and released 2026-12-21 in #571; rules version 8: a threat question is not asked when its key is engine-only or when Maia gives it less than 15%, Maia's policy is stored with every threat question, an anchor turned down only by these rules is recorded with the rules version instead of rejected for good; migration `e8b0c2d4f6a1`). Open threads from it, in `phases/285-threat-check-question-exclusions/UAT.md`: L-1 done 2026-12-21 (released in #571, regrade deleted 295 and regraded 749, the fill stored 325, every cell at 60); L-2 a second regrade run when a later fill asks for it (SEED-261221-k4r); L-3 the caught rate of threat questions and the Score % under version 8, to read on or after 2026-12-28 with Phase 283's L-1. The owner waived the spot-check of the excluded questions (sheet in `temp/threat-check/phase-285/spot-check.md`). Before it: Phase 284 (Personalized Puzzles by difficulty, SEED-261221-h3p, merged to `main` and released 2026-12-21 in #571; while Hilda's tour is unfinished new puzzles have a Maia best-move probability of 50% or more, and no only-one-move puzzle below 15% is served at any level). Open threads from it, in `phases/284-puzzle-difficulty/UAT.md`: L-1 a guest's first session on prod, done by the owner 2026-12-23, L-2 the first-session request time on prod, L-3 first-session completion and puzzle-1 solve rate from mid January 2027. Known edge, owner's call to merge as is: 18 to 44% of registered first sessions with own material hold no own puzzle, and Hilda then says the games are not analysed yet (SUMMARY.md). Before it: Phase 283 (Threat Check sequences are played through, merged to `main` and released 2026-12-20 with #562; a wrong answer no longer ends a sequence, every answer gets a points badge and a 1.2 s feedback hold). Open threads from it, all in `phases/283-threat-check-play-through/UAT.md`: L-1 the average Score % of the week of 2026-12-21, to read on or after 2026-12-28 against the 60 to 75% target (the subtle-threat rules of SEED-261220-s7t shipped with Phase 285; below 60: the one-pawn wins in SEED-261220-d5g); L-2 the Score % board under play-through ("always capture" now scores 50.5 to 60.8% on the dev pool, was 21 to 23%), to read against the real spread of L-1; L-3 the feedback pace on the owner's phone. Next phase number: 290. Phases 283 to 286 are v2.37. The three phases before them are v2.36: Phase 281 (one stored eval convention, SEED-261202-e4n, released 2026-12-10 with #551), Phase 273 (Threat Check MVP, SEED-261204-z0n, beta release 2026-12-15 with #555) and Phase 282 (Threat Check as a Train mode for everyone, released 2026-12-17 with #557). `main` holds one Alembic head, `e8b0c2d4f6a1`.

Status: v2.37 Train for New Players & App Themes closed 2026-12-23 (phases 283 to 286, releases #561 to #579; tag on the forward-port of #579, `79013973e`, identical to `origin/production`)

Per-phase detail is in `MILESTONES.md`, `milestones/v2.37-ROADMAP.md` and each phase's `SUMMARY.md`. On `main` and not released: Phase 293 and the Sparring default 15+10.

Last activity: 2027-01-02 - Phase 293 merged to `main` (play from any position), waits for a release

Open threads carried forward (not blockers):

- Threat Check rules version 9 (forced losses behind engine-only keys) was released 2026-12-25 in #587 and its rule round is done: the prod regrade looked at 1,408 windows (708 regraded in place, 648 confirmed, 25 kept, 27 deleted, exit 0), and the fill had nothing to build, every cell is at 60 or more. Open: some of the 25 kept windows sit in prepared sessions; when the app drops those, a later `fill_pool.py --execute` can ask for one more regrade run (about 6 minutes, SEED-261221-k4r).

- Phase 282 (`phases/282-threat-check-train-mode/UAT.md`): released 2026-12-17 (#557), prod pool filled the same day (L-3, 1,200 windows; run it again after every rules bump). Q-83 (one streak day for user 975) closed without a write, owner's call. Open: on 2026-12-31: re-check Score % against real trainers (query and decision rule in L-4). Not seeded: dead rows A2 (Q-64). Rule round 7: the candidate is in the closed seed (`seeds/closed/SEED-261204-z0n-...md`, "Carried over from Phase 282"), plus the trainers' reports (7 by 2026-12-19); do it before the TypeScript port of SEED-261204-eji. Also open: whether the mode's coach hosts its own drill (Q-54).

- DATA-GAPS #31: the 22 games with a partial eval gap are repaired (2026-12-19). 13 more listed games lack only the eval of the last move, not looked into.

- `jit=off` on prod (SEED-261210-k2j, closed 2026-12-19) goes live with the next deploy; compare the percentile statements in `pg_stat_statements` afterwards.

- Phase 281 follow-ups: SEED-261210-r5f (reclassify flaws in the prod lichess games the D-16 move rewrote, list in `temp/entry-eval-move/d16-lichess-games-prod.txt`), SEED-261210-w8n (drop the endgame index INCLUDE). Small residue, not seeded: 119 percentile rows of 52 users the recompute did not refresh (pre-existing Stage B upsert-only).

- Phase 274 follow-up (`phases/274-lichess-eval-terminal-line/UAT.md`): prod done (repair 2026-12-05, 0 NULL last-move lines by 2026-12-09, canary i 0; DATA-GAPS #23 done, #24 done on prod). Benchmark relink and tier-4 rebuild done 2026-12-09 (856 armed-lane lines, DATA-GAPS #24 done; the 32,627 NULL last-move lines are in unarmed games the lane never walks by design). Open: the forward-fix query (U-2) and the owner spot-check (U-4). Review finding 2 (lichess-eval flaws classified on lichess evals, lines derived on Stockfish evals) is deferred, pre-existing.

- Phase 280 recall measurement (about three weeks after #550, so around 2026-12-29): catch rate and answer time on repeats against first serves decide the 7/14-day gaps and the due order (own first, then score; oldest-first is the alternative). Deferred: a "blind spots fixed" counter, a line on the first miss that promises the repeat.

- Phase 278 follow-ups (`phases/278-bot-games-settings-toggles/UAT.md`): the owner's prod test with a mostly-bot-games account; remove the deprecated `opponent_type` field of `OpeningInsightsRequest` one release after #549.

- Phase 277 follow-ups: the labelled reply arrow is `best_move` while the Punish line starts with the stored line's first move, which differ on about 0.3% of flaw rows (all three surfaces); `fetch_tactic_lines` has no allowed line for a castling or en-passant flaw (`replay_flaw_move` could serve it).

- Phase 252 follow-up done 2026-12-27 (`phases/252-*/252-11-SUMMARY.md`): bullet tranche complete, §5 game gate fixed (entry-only games counted as flawless), all flaw and tempo x phase bands and the diff gate refit; reaches users with the next release. Open, seeded as SEED-261227-t3b: blitz and bullet lane games never got the short-line repair (DATA-GAPS #18) nor the lease-skip repair (#20, found 2026-12-27; it also touches the refit blitz and bullet flaw ranges slightly). Repair both, then give the two their own tactic ranges.

- Phase 271 follow-ups: the retag race (a line tier 4 rebuilds while its retag page is in flight can keep old tags; a handful of rows, not measured); SEED-261204-d7q (a stale Analyze job applied over a completed game); SEED-261202-e4n done as Phase 281.

- DATA-GAPS open items (`DATA-GAPS.md`): #26 residue (22 flaws without lines in 9 games, Maia re-score of 1,249 games), not repaired #2, #6, #12, #22 (1 line), #27.

- Phase 272 AC-12 done 2026-12-19: canary thresholds reset from two weeks of readings, lichess-eval window 72 h (`phases/272-pipeline-canaries/UAT.md`). A phase that adds a pipeline-written column adds its canary line (close-phase step 5).


- Phase 269 follow-up (`phases/269-compose-puzzles-on-start/UAT.md`): a few days after the release, read the `train.compose` Sentry span; p95 > 2 s opens a seed for faster composition. The `entered_at` check passed on release day (only pre-deploy rows lack it); re-run it alongside the span read. Known trade-offs: the badge can overcount when foreign blunders run short (D-03), and the "no own puzzles today" sentence now shows only after Start.

- Phase 268 follow-up: a few weeks after the release, read the `option-change` / `board-size` Umami events to decide whether the grip stays.

- Phase 267 follow-ups: device check on the Fold8 inner screen in landscape (`docs/mobile-foldable-layout.md`); `feedback.source` stays `floating_button` for all user-opened feedback (nav, drawer, analysis More menu), a new value needs a `ck_feedback_source` migration.

- Phase 265 (offsite DB backups, SEED-261128-hlo): AC-10 passed (12 nightly backups by 2026-12-09). Repeat `bin/restore_drill.sh` monthly (the health check warns after 35 days). rclone on the server is from rclone.org and needs manual updates.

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
Current focus: **v2.36 Threat Check & Exact Entry Evals closed 2026-12-17.** No open milestone and no open phase. Next up: the first days of Threat Check (Disagree? reports, rule round 7) and the dated reads in the open threads above.
