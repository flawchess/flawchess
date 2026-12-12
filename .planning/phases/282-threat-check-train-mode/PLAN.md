# Phase 282 plan and progress log

Working mode: autonomous (see `CONTEXT.md`, "Working mode"). Nothing is asked along the way; every
decision that `CONTEXT.md` does not settle goes into `UAT.md` under "Decisions and questions for the
owner", numbered. The close stops at the owner spot-check: no merge, no deploy, no prod writes.

A later session continues from this file: read "Progress log" bottom-up, then the next unchecked step.

## Steps (order of work from CONTEXT.md)

1. [x] **Rules version and reports** (D-11 to D-14, AC-1 to AC-3), done 2026-12-11
   - [x] Migration A `c2e4a6b8d0f1` (applied on dev): `rules_version`, `threat_check_reports`;
         test `tests/test_phase_282_rules_version_migration.py`
   - [x] `THREAT_RULES_VERSION` + `tests/services/test_threat_rules_version.py` (proven: fails on an
         unbumped change of `THREAT_ES_DROP` and of a `GraderRules` default)
   - [x] Version filter, stale prepared session dropped at Start and by the prep task, prep deletes
         unserved older windows: `tests/routers/test_threat_check_rules_version.py`
         (mutation-checked: filter and drop each reverted, one test fails each)
   - [x] Report endpoint + solution carries the own report: same test file
   - [x] Report button `ThreatCheckReport.tsx` + 5 tests in `ThreatCheckSolution.test.tsx`
   - [x] `scripts/threat_check/triage_reports.py` + `tests/routers/test_threat_check_triage.py`
   - Left for later steps: the landing-load drop of a stale prepared session rides on D-18 (step 7);
     the real triage run on dev after the UAT's reports (step 8); guest purge must delete
     `threat_check_sessions` once guests are allowed (step 6, `guest_cleanup_service.py`);
     `docs/dev-tooling.md` entries for `triage_reports.py` and `fill_pool.py` (step 7)
2. [x] **Rule round 5** (D-10, AC-4), done 2026-12-12
   - [x] Switches `symmetric_order` (G1), `confirm_cap_incomplete` (G2), `mate_sets_tier` (G3), all on
   - [x] Recordings and the fixture's `material` made again in the new order
   - [x] Measured against the labels (unchanged) and `measure_rules.py --mirror` (0 of 1,742 and 0 of
         74 differ); numbers in the sheet's header
   - [x] Tests in `tests/services/test_threat_grader.py`, each rule proven by reverting it (order
         tie-break off: 98 fail; exchange tie-break off: 1; mate tier off: 12; cap not surfaced: 2)
   - [x] Sheet with Claude's labels: `reports/threat-check/rule-candidates-2026-12-11-round5.md`
         (owner leg L-1 in `UAT.md`)
   - [x] `THREAT_RULES_VERSION = 2`, fingerprint pinned
   - Left for the close: add Q-13 and Q-14 of `UAT.md` to the seed as candidates for rule round 6;
     evidence for AC-4 in `SUMMARY.md` is the sheet's header plus `temp/threat-check/round5/mirror.txt`
     and `measure.txt` (re-run the two commands at the close and paste the output)
3. [x] **Search outside the transaction and carried-over fixes** (D-22 to D-25, AC-10, AC-15),
       done 2026-12-12
   - [x] D-22: `answer_question` claims (answer and arrow written, `result` empty), `_grade_claimed`
         commits, searches, re-locks and writes the grade; `start_window` grades a claim it finds;
         the solution's fallback search commits first too. Tests
         `tests/routers/test_threat_check_search_outside_tx.py` (pool `checkedout()` is 0 and the
         trainer lock is free during the search; a grading that died is graded on the next read; a
         reload during the search does not grade twice); the 273 overtaking test still passes. Each
         part proven by reverting it
   - [x] D-25: `_replace_gone_windows` at Start; `tests/routers/test_threat_check_gone_game.py`
         (4 tests, all fail with the call removed)
   - [x] D-23: a resume opens the solution of the last ended window while the next one is `pending`
         (`unseenSolutionPosition`), and a reload in the same tab does so without a click
         (`lib/threatCheckSolutionMarker.ts`); tests in `ThreatCheckTab.test.tsx`
   - [x] D-24: `meta.expectedErrorStatuses` on the position-threats query (409, 422, 503), no
         refetch on focus or reconnect; tests in `usePositionThreats.test.tsx` against the app's
         own query client, `queryClient.test.ts`
   - Left for step 6: the Train page must mount the Threat Check host when
     `readThreatSolutionMarker()` is set (as it does for `readBlunderCheckSolutionCache`), since the
     host will no longer be mounted by a tab
4. [x] **Migration B and backend integration** (D-15, D-16, D-19, D-20, AC-5 to AC-7), done
   2026-12-12
   - [x] Migration B `e4a6c8d0f2b3` (applied on dev, `alembic check` clean): settings columns and
         CHECKs, session day and expiry, status `expired`, board keys;
         `tests/test_phase_282_train_mode_migration.py` (chain, round trip over old rows incl. an
         unknown zone and a guest, 8 rejected rows, downgrade over the new values)
   - [x] Size: `threat_check_per_session` 0 to 18 step 3 in the schema, default 3, all-off refused by
         API and table; Start, top-up and preparation use the stored size; a prepared session is
         fitted when it opens (`_fit_prepared`)
   - [x] Session day: `session_date` / `expires_on` set at open, `expire_stale_sessions` at Start,
         one session per day (a second Start returns the finished one with `completed: true`),
         closed sessions refuse play ("Session is not open")
   - [x] Resize on a settings change (`resize_for_settings`, the five cases of 251 D-06)
   - [x] Streak: `day_is_complete` with the third pair, `complete_days_for` / `day_complete_on` with
         `threat_check_streak_from`, finish credits the day; reminder follows `day_complete_on`
   - [x] Progress: `modes.threat_check`, `pending_count` over three modes, `threat_check_notice` and
         `POST /train/threat-check-notice/dismiss`
   - Tests: `tests/routers/test_threat_check_train_mode.py` (15), `tests/routers/
     test_train_threat_check_mode.py` (30), `tests/repositories/test_train_three_mode_streak.py`
     (9), three-mode table in `tests/services/test_train_scheduler.py`, two reminder tests. Each
     rule proven by reverting it (expiry, unstarted slots freed, fit at open, one per day, resize
     hook, stored size, closed-session refusals, day credit, day rule, notice window, launch day,
     result over ended windows).
   - Older two-mode test modules switch Threat Check off through the `threat_check_off` fixture
     (`tests/conftest.py`) or `threat_check_per_session=0` in their own seed rows.
   - Left for step 6 (frontend): the `completed` flag on the session response, the conflicts
     "Threat Check is switched off" / "Session is not open", the settings and progress types.
5. [x] **Leaderboards and medals** (D-05, D-28, AC-8), done 2026-12-12
   - [x] Backend: `threat_check_points` / `threat_check_score` in `LeaderboardBoardKind` and
         `_BOARD_SPECS`, `fetch_week_tc_aggregates` over ended session windows, Score % at 18,
         the finalizer writes standings and medals under the new keys, tally per board. The
         windowed aggregate types are now `WindowTotals` / `WindowAggregate` (shared by both
         sequence modes). Tests in `tests/services/test_train_leaderboard.py`,
         `tests/repositories/test_train_leaderboard_repository.py`,
         `tests/repositories/test_train_medals_finalization.py`,
         `tests/routers/test_train_leaderboard.py`; four rules proven by reverting.
   - [x] Frontend: third mode in `TrainLeaderboardCard`'s switch, copy and labels in
         `lib/trainLeaderboard.ts` and `lib/trainMedals.ts`, three `tab-switch` targets;
         `TrainLeaderboardCard.test.tsx` "three-way mode switch" (6 tests, fail with the mode
         removed).
   - Left for step 6: the Threat Check end screen's link to its boards (D-28).
6. [x] **The page** (D-21, D-26, D-27, AC-9, AC-13), done 2026-12-12 (AC-14's browser leg is in step 8)
   - [x] Backend (`fbb81652d`): beta gate off the session routes (kept on `position-threats`), guests
         on pool windows only, guest purge deletes Threat Check sessions
   - [x] Live mode card with Spike (`TrainModeSettings`, slider 0 to 18 step 3, no level picker, Turn
         on = 3), launch notice (`ThreatCheckNotice` on the shared `TrainLaunchNotice`), landing
         grid of three cards and the one "???" teaser (`display: contents` wrappers)
   - [x] Shared rules stepper (`TrainRulesStepper`, `lib/trainRules.ts`) before a first session in
         both drills and behind "Rules, step by step" on both cards; Blunder Check's four texts
         moved out of its Ready gate; shared gates in `hooks/useTrainStartGates.ts`
   - [x] `/train/threat-check` is the drill's route, not a tab: host `ThreatCheckTab` rewritten
         (Start request from the card, resume on a reload, a visit never creates a session,
         `completed`, the two 409s, the session closed under the drill), end screen on
         `TrainScoreScreenView` with the board link and no "Play another session", Threats tab and
         beta redirect removed
   - [x] Hand-off in the order Puzzles, Blunder Check, Threat Check on all three score screens
         (`useContinueAction`), from the drill route through `handOffToToday`
   - [x] Feature-route step `threat-check` (last; backend Literal, frontend registry, recorded on a
         successful Start)
   - [x] Tests: `Train.threatCheck.test.tsx` (15), `ThreatCheckTab.test.tsx` (27),
         `ThreatCheckEndScreen.test.tsx` (13), `ThreatCheckNotice.test.tsx` (5), additions in
         `TrainModeSettings`, `TrainStartScreen`, `TrainModeLauncherRow`, `TrainScoreScreen`,
         `BlunderCheckEndScreen`, `BlunderCheckTab`, `ThreatCheckDrill`, `featureRoute`,
         `tests/test_feature_route.py`, `tests/services/test_blunder_check_rules.py`
   - [x] Mutation-checked (each reverted, the named tests fail): a visit starts a session (7 tests),
         a finished session not sent to its score (1), rules on a resume (2), hand-off not consumed
         on Today (2), start flag (12), route step (1), refresh awaited (1), step missing from the
         backend Literal (2)
   - Left for step 8: the browser check at the usable sizes and the `docs/mobile-foldable-layout.md`
     entry for the three-card landing, the rules stepper and the end screen
7. [ ] **Supply** (D-17, D-18, AC-11, AC-12): prod measurement, `fill_pool.py`, landing-load
       preparation, Score % measurement
8. [ ] **Close**: browser UAT (AC-14, AC-16), independent review with named claims, `SUMMARY.md`,
       `STATE.md`, `ROADMAP.md`, changelog, full gate. Stop at the owner spot-check.

## Decisions taken along the way

Mirrored in `UAT.md` (numbered there as Q-n). Short form here so the code can cite them.

See `UAT.md` Q-1 to Q-7 (step 1), Q-8 to Q-16 (step 2).

## Progress log

- 2026-12-11, session 1: read CONTEXT, 273 SUMMARY, the seed's Phase 2 section, 251 CONTEXT and the
  threat-check backend. Plan written. Starting step 1.
- 2026-12-11, session 1: step 1 done in three commits (backend, report button, triage script). Test
  helpers of the threat-check API tests now live in `tests/threat_check_api.py` (plain helpers) and
  `tests/routers/conftest.py` (fixtures `clock`, `scheduled`, `ctx`; a module opts into `scheduled`
  with `pytestmark = pytest.mark.usefixtures("scheduled")`). Next: step 2, rule round 5.
- 2026-12-11, session 2 (stopped by the usage limit, mid step 2). WIP commit, grader tests NOT green.
  **Done in code:** three `GraderRules` switches, all on: `symmetric_order` (G1: total,
  colour-symmetric move order in `threat_material._Search._order_key` via `move_tie_key`, the
  most advanced to-square first; picked from four orders by node count, see the module docstring;
  also the `capture_gain` tie between equal attackers and the order of `paying_captures`),
  `confirm_cap_incomplete` (G2: `forces_win` answers "wins" / "holds" / "capped",
  `ThreatVerdict.unconfirmed`, `complete` False), `mate_sets_tier` (G3: `_mate_tier`, only the
  fastest forced mates are the key; slower mates are delays, material wins riders, paying captures
  smaller, no engine-only threat). `_material_key` extracted from `_grade_lines`.
  **Recordings:** `reports/threat-check/data/material_wins.json.gz` and the fixture's `material`
  re-recorded in the new order (`record_material.py`, new `--fixture` and `--generation-order`).
  The old-order recording is `temp/threat-check/round5/material_wins_before.json.gz` (gitignored;
  remake with `--generation-order`), the old fixture `temp/threat-check/round5/grader_fixture_before.json`.
  **Measured** (`measure_rules.py --material-before ...`, output in `temp/threat-check/round5/measure.txt`):
  owner labels unchanged by round 5 (R5 16 of 24, named keys 6 of 7, verdicts 28 of 43, before and
  after); of 1,742 recorded questions G1 changes 10 keys and 1 verdict (none to threat) plus 3 asked
  or not by the cap, G3 changes 22 keys (39 moves leave), G2 changes none (0 confirmation caps under
  the new order). Sheets: `temp/threat-check/round5/sheet_g1.md` (11 entries), `sheet_g3.md` (22).
  **Left in step 2:**
  1. Fix the 8 failing tests in `tests/services/test_threat_grader.py`: fixture entries `seed-17`,
     `seed-124` (review each new key, update `expected`), `test_a_mate_is_always_a_threat_and_sets_no_tier`
     and `test_a_mate_is_never_a_delay` (G3 changes them: rewrite for the new rule, keep the old
     behaviour under `mate_sets_tier=False`), `test_material_wins_are_profiled_when_there_are_several`
     (line order), `test_forces_win_stops_at_the_node_cap` (now "capped"), `..._needs_d70[seed-17]`,
     `..._needs_its_rule[seed-17]`.
  2. Not yet measured: whether the unconditional `capture_gain` tie-break changes any recorded key
     (compare against the old `min(..., key=value)`); if it does, put it on the sheet.
  3. Run `measure_rules.py --mirror` (written, never run): 0 differences expected under the registry.
  4. New tests: mirror test over the cheap fixture entries, one fixture entry or unit test per rule
     (G1 `overlay-18` and its mirror, G2 a capped confirmation via a tiny `material_node_cap`, G3 a
     mate in 1 next to material wins, a slower mate, a paying capture as smaller).
  5. Write `reports/threat-check/rule-candidates-2026-12-11-round5.md`: the two sheets with Claude's
     label per entry as the proposal (owner leg in `UAT.md`). Judge G3 for mates in 2 and 3 there:
     if a material win next to a slow mate looks like a fair answer, narrow the rule and say so.
  6. Bump `THREAT_RULES_VERSION` to 2, pin the new fingerprint in
     `tests/services/test_threat_rules_version.py`, update the fixture's `description` and
     `recorded_with`, `scripts/threat_check/diagnose_position.py` if it prints `forces_win`.
  7. `UAT.md`: decisions of step 2 (the tie-break order and why, G2's rule "no question, the overlay
     still draws", G3's scope, `capture_gain` changed without a switch).
  Then steps 3 to 8 as listed above.
- 2026-12-12, session 3: step 2 finished (the seven items listed above are done; the mirror helpers
  live in `scripts/threat_check/mirror.py`, shared by `measure_rules.py --mirror` and the grader tests).
  All Threat Check tests green (431). Next: step 3, search outside the transaction (D-22 to D-25).
- 2026-12-12, session 4: step 3 finished (commits `43f7c5b92`, `0c8dac909` and the D-23/D-24 commit).
  Backend Threat Check API tests green (89), frontend threat-check, queryClient and
  usePositionThreats tests green (56), `tsc -b`, eslint, knip clean. Decisions Q-17 to Q-21 in
  `UAT.md`. Next: step 4, migration B and the backend integration (size, session day and expiry,
  resize, streak, reminder, progress and pending counts).
- 2026-12-12, session 5: step 4 finished and committed. Full backend suite green (8231 passed),
  ruff, ty, depth gate clean. Frontend untouched in this step. Decisions Q-22 to Q-28 in `UAT.md`.
  Next: step 5, leaderboards and medals (D-05, D-28, AC-8): `LeaderboardBoardKind`, `_BOARD_SPECS`
  in `train_leaderboard.py`, the weekly aggregate over ended Threat Check session windows
  (`ix_threat_check_session_windows_ended_at` exists), Score % qualify at 18 windows, medals per
  mode. The board CHECK is already in migration B.
- 2026-12-12, session 5 (cont.): step 5 finished and committed (backend `f3ebb5487`, frontend in
  the next commit). Backend suite 8242 passed; frontend leaderboard and lib tests green, `tsc -b`,
  eslint, knip clean. Decision Q-29 in `UAT.md`. Next: step 6, the page (D-21, D-26, D-27, AC-9,
  AC-13, AC-14): remove the beta gate from the session routes (keep it on `position-threats`),
  guests, guest purge, live mode card with Spike, slider 0 to 18 step 3, shared rules stepper,
  launch notice, level step, discovery dot, score-screen hand-off and board link, remove the
  Threats tab and "Play another session", mount the host from the Train page (also when
  `readThreatSolutionMarker()` is set), handle `completed` and the two new conflicts.
- 2026-12-12, session 6: step 6 finished (backend `fbb81652d`, frontend in the next commit). Full
  frontend suite 7582 passed, `tsc -b`, eslint, knip clean; `tests/test_feature_route.py` and
  `tests/services/test_blunder_check_rules.py` green, ruff and ty clean. One real bug found by a
  test and fixed: the session hook awaited two refetches inside the mutation's `onSuccess`, so the
  drill opened only after the progress read came back (Q-39). Decisions Q-30 to Q-40 and owner leg
  L-2 (Spike's steps) in `UAT.md`. Next: step 7, supply: read-only prod measurement and report in
  `reports/threat-check/`, `scripts/threat_check/fill_pool.py` (dry run only here), the
  landing-load preparation in `GET /train/progress` (needs an autouse neutralizer in
  `tests/conftest.py`; also drops a stale prepared session there), the "being prepared" screen
  starting by itself, the Score % gaming measurement (AC-12), `docs/dev-tooling.md` entries.

### Session 7 (2026-12-12): step 7 in progress, stopped at the usage limit

Committed in this state (code and tests done, records still open):

- D-18 landing preparation (`prepare_on_landing`, `schedule_landing_preparation`, 10-minute cooldown per
  trainer, `has_session_to_start`), tests `tests/routers/test_threat_check_landing_prep.py` (10).
- Automatic start on the "being prepared" screen (`ThreatCheckTab.tsx`: every 10 s, 18 times, then
  "exhausted" with Try again), 4 tests in `ThreatCheckTab.test.tsx`.
- `scripts/threat_check/fill_pool.py` (dry run by default, `--execute` writes), tests
  `tests/routers/test_threat_check_fill_pool.py` (14). `measure_supply.py` and `score_gaming.py`, tests
  `tests/services/test_threat_check_measurements.py` (16). All mutation-proven.
- Prod supply rows (counts only): `reports/threat-check/data/supply_rows_prod_2026-12-12.json.gz`.
  2,305,567 candidates, no cell short, thinnest cell 800 to 900 with 11,239.
- `docs/dev-tooling.md` entries for the four Threat Check scripts.

Still to do for step 7:

1. Dev fill (`fill_pool.py --db dev --execute --workers 4`) was still running when the session stopped:
   read `temp/threat-check/fill-pool-dev-2026-12-12.log` (ends with an `exit N` line; re-run to continue
   if it was cut off). Dev has candidates only for cells 1100 to 1700. Then the AC-11 manual check: for
   every grid level, `repo.pool_windows(user_id=<unused id>, kind="anchored", level=L, band=150, limit=18)`
   returns 18 rows (other levels are served nearest-first).
2. The fill is slower than planned: the material search is Python in the script's one process (about
   88% of a core), so about 16 windows a minute on dev whatever `--workers` is. Correct the engine-time
   estimate in `measure_supply.py` (77 minutes was for one engine at 0.8 s per search) from the run's
   summary, and tell the owner that two instances with disjoint `--min-elo/--max-elo` run in parallel.
3. Write `reports/threat-check/supply-2026-12-12.md` (`measure_supply.py --rows-json
   reports/threat-check/data/supply_rows_prod_2026-12-12.json.gz --out ...`) plus the per-user
   percentiles (p10 85, p25 399, p50 1,688, p75 3,698, p90 7,962) and the verdict (grid of 20 cells,
   target 60, slider maximum 18 holds).
4. AC-12: run `score_gaming.py --db dev --engine` once the fill has ended (the engine competes with it).
   Without the engine: recorded questions, "always No threat" 23.1%, "most valuable capture" 53.6%
   strict to 70.0% generous; dev windows played as the drill plays them, 12.8% and 24.2% to 51.3%. No
   real-play baseline exists (Threat Check tables are not on prod yet; dev holds 18 test windows), so
   the verdict proposal rests on the script's reference scale. Numbers go to SUMMARY.md, the verdict
   proposal to UAT.md.
5. UAT.md: Q-41 onward (cooldown and open-session check of the landing preparation; the auto-start
   polls Start and relies on the Ready gate; the two no-supply notices; grid, target and yield; dry run
   by default and read-only at connection level; one shared sample per round; the script grades with the
   local checkout's rules; rejections are written to prod too; end cells collect clamped ratings; the
   supply query uses 50-point bin midpoints) and the owner legs with exact commands (prod pool fill:
   `bin/prod_db_tunnel.sh watch`, dry run, then `--db prod --execute --workers 4` from the main checkout
   at the deployed commit after the migrations; Score % verdict; phone check AC-17).
6. Tick step 7 here, then step 8 (browser UAT, review, SUMMARY, STATE, ROADMAP, changelog, full gate).

Checks at this commit: ruff, ty, depth gate, `tsc -b`, eslint, knip clean; Threat Check router and
service tests 146 passed; the full backend and frontend suites were last run after step 6.
