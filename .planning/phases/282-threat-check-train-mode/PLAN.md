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
7. [x] **Supply** (D-17, D-18, AC-11, AC-12): prod measurement, `fill_pool.py`, landing-load
       preparation, Score % measurement
8. [x] **Close** (stopped at the owner spot-check, 2026-12-12): browser UAT (AC-14, AC-16), independent review with named claims, `SUMMARY.md`,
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

### Session 7 (2026-12-12): step 7 done

- D-18 landing preparation (`prepare_on_landing`, `schedule_landing_preparation`, 10-minute cooldown per
  trainer, `has_session_to_start`), tests `tests/routers/test_threat_check_landing_prep.py` (10).
- Automatic start on the "being prepared" screen (`ThreatCheckTab.tsx`: every 10 s, 18 times, then
  "exhausted" with Try again), 4 tests in `ThreatCheckTab.test.tsx`.
- `scripts/threat_check/fill_pool.py` (dry run by default, `--execute` writes), tests
  `tests/routers/test_threat_check_fill_pool.py` (14). `measure_supply.py` and `score_gaming.py`, tests
  `tests/services/test_threat_check_measurements.py` (16). All mutation-proven.
- AC-11: `reports/threat-check/supply-2026-12-12.md` (prod: 2,305,567 candidates, no cell short,
  thinnest cell 47 times the target; grid of 20 cells, target 60, slider maximum 18 holds). Dev fill:
  303 windows in 1,034 s, yield 26%, log `temp/threat-check/fill-pool-dev-2026-12-12.log`; after it
  every level 600 to 2600 draws 18 windows (`temp/threat-check/ac11-dev-levels-2026-12-12.md`).
- AC-12: `reports/threat-check/score-gaming-2026-12-12.md`: on the board "always No threat" 11.5%,
  "always the most valuable capture" 25.6% (a trainer right on 60% of the questions scores 31.9%).
  Verdict proposal in UAT.md L-4.
- UAT.md: owner legs L-3 (prod fill, exact commands), L-4 (Score % verdict), L-5 (phone check), and
  Q-41 to Q-51. `docs/dev-tooling.md`: the four Threat Check scripts.

Next: step 8 (browser UAT with screenshots in `temp/threat-check-uat/`, `docs/mobile-foldable-layout.md`,
independent review with named claims, triage run on dev, SUMMARY, STATE, ROADMAP, changelog, seed
update, full pre-merge gate; stop at the owner spot-check).

### Session 8 (2026-12-12): step 8, browser UAT done, review running

- `/close-phase 282` started: preflight ok.
- Browser UAT done in headless Chrome over CDP (driver `temp/threat-check-uat/282/cdp.mjs`, helpers
  `play.mjs`, scenarios `s01.mjs` to `s35.mjs`, evidence lines in `evidence.log`, screenshots `01` to
  `60`). Covered: desktop landing, settings, first start with the rules, drill with every grade,
  report, end screen, hand-offs, leaderboards (AC-14); two dev-clock days with the streak after one,
  two and three modes (AC-16: stays 1 after one and two modes on day 2, 2 after the third); touch
  arrows at 375x647; guest flow (level step, rules, pool session); "being prepared" with the automatic
  start and "not ready yet" with Try again (Start answered 409 by request interception); reload shows
  the solution (AC-15); every screen at 375x553, 375x647, 475x663, 704x845, 933x617, 1280x800.
- Found and fixed in the UAT: end-screen Score % rounded instead of floored (`192fe743a`); rules
  stepper off-screen Next and too tall on short phones, rules dialog taller than the screen
  (`09d9d7c7f`, `e08cf585c`). UAT.md Q-52 to Q-57 and the dev-state notes.
- `docs/mobile-foldable-layout.md`: Phase 282 entry. Triage run on dev: 1 report, 0 fixed, 1 open
  (`temp/threat-check/triage-dev-2026-12-12.md`).
- Independent review: five fresh reviewers with named claims (migrations and schema; session
  lifecycle, grading and rules version; streak, boards and medals; the prod-writing scripts; the
  frontend). Findings and fixes are logged below when they come in.

Next: fix the review findings (each bug fix with a test proven by reverting), then SUMMARY.md,
STATE.md, ROADMAP.md, CHANGELOG.md, seed update (Q-13, Q-14), the full pre-merge gate, stop the
headless Chrome, and the final report. No merge.

#### Review findings (logged as they come in; A = migrations, B = sessions/grading, C = streak/boards, D = scripts, E = frontend)

Reviewer A (migrations and schema): could not break either migration, downgrade, FKs, locks, guest
cleanup; no canary needed (no pipeline-written column). Low findings:
- A1 = D3b `threat_check_prep._write`: one transaction per batch, a unique or FK violation (fill
  script or a game delete at the same time) rolls the whole batch back. FIX: savepoint per window.
- A2 stale windows held by a dormant trainer's prepared session, and unserved windows whose game is
  gone, are never deleted. DEFER (dead rows, small).
- A3 launch-day stamp: a user who finished puzzles and Blunder Check before the deploy on launch day
  reads as incomplete afterwards (caption, reminder). Covered by UAT Q-27; add the case there.
- A4 NUL character in a report comment gives a 500 and a Sentry event. FIX.
- A5 `has_session_to_start` counts an expired open session, so the landing prepares nothing the day
  after an abandoned session. FIX.
- A7 beta-era windows on the first public board: not on prod (273 was never released). No change.
  (Superseded by D-32: 273 was released 2026-12-15, migration B deletes the beta's sessions.)
- A8 nits (`threat_check_reports.id` BIGSERIAL, no CHECK on rules_version). No change.

Reviewer D (scripts): dry run cannot write (confirmed), atomic per window, connection budget fine.
- D1 (= A6) a checkout whose rules differ from the deployed app is not detected. FIX: for
  `--db prod --execute` refuse a dirty `app/` tree and an `app/` that differs from
  `origin/production`; refuse when the DB holds a higher rules version; banner shows it.
- D2 a dead engine reads as "supply exhausted" (exit 2). FIX: count failed searches, own exit code.
- D3a stock counted once: a concurrent writer can push a cell over its target. FIX: recount per batch.
- D4 UAT command `| tee` hides the exit code and breaks on Ctrl-C. FIX: `--log-file`, exit codes.
- D5 a healed tunnel blip kills the run. FIX: `pool_pre_ping`, retry the store.
- D6 every IntegrityError counted as duplicate; a rejection's FK error ends the run. FIX.
- D7 triage "fixed" wrong in edge cases (same-version regrade noise; a smaller-threat arrow now in
  the key reads open). FIX those two; the direction-blind "verdict changed" is D-14 as written: UAT Q.
- D8 supply report's "three full cells" claim is wrong at the ladder ends. FIX the note.
- D9 banner does not show the resolved database. FIX.
- D10 the sample always spans the whole grid. FIX: limit to the open cells.
- D11 score_gaming: king as cheapest attacker, underpromotion arrow, failed searches uncounted. FIX,
  re-run the report.

Reviewer B (sessions, grading, rules version): claim/search/relock path, ownership, replay, D-25,
D-21, reports and the round-5 symmetry (300 random positions mirrored, 0 differences) not broken.
- B1 (= C1, two reviewers) a question that ran out is recorded only if the client comes back, and
  size 0 then N opens a second session the same day: Score % can be kept near 100% by walking away,
  Points have no daily cap. FIX: settle a begun, unended window as a timeout when its session
  closes (day or resize); a day's closed session is reopened by Start instead of a new one.
- B2 (= C4, two reviewers) the "landing" preparation fires from the nav badge's progress read on
  every page for every registered user, builds not serialized, material search in the API process.
  FIX: own endpoint called by the Train landing only; one build at a time. Deviation from D-18's
  mechanism, UAT Q.
- B3 a rules bump burns pool anchors that were served once. Already UAT Q-2. No change.
- B4 a session completed by a resize counts points of a window that never ended (166%). FIX.
- B5 a session past its day can still be played until a Start closes it (as Blunder Check, on
  purpose). No change; the double credit it enables is C3.
- B6 (= C6) `finish_session` without trainer lock, `complete_session` without status guard. FIX.
- B7 a claimed answer whose own-line search raises blocks the window. FIX: grade from the key.
- B8 (= A4) NUL in a report comment. FIX.
- B9 `position-threats` (beta, from 273) holds a connection during its search; its 503 reaches
  Sentry. DEFER (beta only, not this phase's code).
- B10 (= A5) `has_session_to_start` counts an expired open session. FIX.
- B11 `SessionStatus` Literal lacks "expired". FIX if a response can carry it.

Reviewer C (streak, boards, medals): settings, medals, regressions, performance not broken.
- C2 sparse schedule: modes finished on different days of one session window read "done" on the
  landing but the streak records a miss. Inherited from 251. UAT Q, no change.
- C3 a finish after local midnight credits the day twice (streak +1 and two freezes). FIX.
- C5 the pending count ignores short supply. No change (D-19: missing supply is a defect).
- C7 a failure of the best-effort preparation turns the progress read into a 500. Gone with B2.
- C8 `tc_aggregates=()` defaults could drop the third mode for a future caller. FIX: required.

Reviewer E (frontend): automatic start, reload, rules gate, notice, updates after a session, report
core not broken; 728 tests, tsc, eslint clean.
- E1 a session resized after its Start dead-ends the host (finish 409 / startWindow 404 retry
  loops, Sentry events). FIX: re-read the open session and enter it; both declared expected.
- E2 a failed settings save does not roll back (from 251). No change, UAT note.
- E3 session points lag after a window re-read. FIX.
- E4 `threatStartRequested` survives leaving the route: browser Back starts a session. FIX.
- E5 Try again has no in-flight guard. FIX.
- E6 a report failure is invisible when the dialog was closed while sending. FIX.
- E7 the launch-notice dismiss can flicker back. FIX (cancelQueries).
- E8 nits (button row splits at `sm` like the shared CTA class; raw reason buttons like the
  existing chips). No change.
- E9 leftovers: stale "beta-only" comments, unused `busy` prop, an alias. FIX.

Order of the fixes: 1 fill_pool (in progress: code written, tests to adapt and add), 2 backend
(B1, B4, B6, B7, B8, B10, C3, B2, A1, C8), 3 frontend (E1, E3 to E7, E9, the prepare call),
4 scripts (D7 triage, D11 score_gaming and its report, D8 supply note), 5 UAT.md (new questions,
L-3 commands), docs/dev-tooling.md. Each bug fix with a test proven by reverting.

### Session 9 (2026-12-12): review fixes, groups 2 and 3 done

Committed: `8ba678d09` (backend) and `1f7012ac2` (frontend). Every fix has a test that fails with
the fix reverted (mutation runs, all caught). Working tree clean after this entry.

Backend, done:
- B1/C1: a question left on the clock ends as a timeout when its session closes (day expiry, size
  change), dated at the moment its clock ran out (`_settle_shown_windows`). A window at its Ready
  gate and a claimed answer stay without an outcome. Size 0 and back on the same day continues the
  day's session (`_reopen_switched_off`, `repo.switched_off_session_in_window`); a switched-off
  session nobody saw is deleted and a fresh one composed. This revises my own Q-26 (not a D-xx).
- B4 result sums ended windows on both sides. B6 `finish_session` takes the trainer lock,
  `complete_session` only moves an open session. B7 a search that raises is treated as one that
  found nothing, in the grade and in the solution's fallback (`_own_line_or_none`). B8 NUL dropped
  from a report comment. B10 `has_session_to_start` ignores an open session of a passed day.
  B11 `SessionStatus` has "expired".
- C3: a session finished after midnight credits its day once (`_credited_by_this_walk` in
  `train_repository.apply_day_completion`). Shared code: it fixes the same double freeze for
  Blunder Check. To list as a UAT question.
- B2/C4/C7: the landing preparation is `POST /threat-check/sessions/prepare`, sent by the Train
  landing only; `GET /train/progress` schedules nothing; one preparation at a time
  (`_prepare_lock`). Deviation from D-18's mechanism (same outcome): SUMMARY and a UAT question.
- A1/D3b: `prep._write` stores each row under a savepoint; an unexpected constraint goes to Sentry.
- C8: `aggregates_for_board` requires the Threat Check aggregates.

Frontend, done: E1 (finish 409 "Session has open windows" and a 404 window re-read the session,
at most `MAX_SESSION_RESYNCS` = 3 per visit), E3, E4, E5, E6, E7, E9, the prepare request from
the landing (Today on screen, and after a settings save).

Checks: backend Threat Check and Train suites 1492 passed; frontend full suite 417 files / 7607
passed; `tsc -b`, eslint (0 errors), knip clean; ruff, ty, depth gate clean on `app/`.
Browser (headless Chrome, user 14, dev clock +90 days, `temp/threat-check-uat/282/s36.mjs`,
screenshots 61 to 63): `/library` sends 1 progress read and 0 prepare requests; the Train landing
sends the prepare request (204); session 29 with window 2 on the clock, size 0 (Start answers 409
"switched off"), size 3, Start: the same session 29, outcomes missed / timeout / open, opens on
the timed-out window's solution; end screen "Sequences: 3, Missed threat: 2, Out of time: 1"; a
further Start that day answers session 29, completed.

Still to do, in this order:
1. Scripts: D7 triage (never "fixed" when the window's rules version is the current one; a
   smaller-threat arrow now in the full key counts as fixed), D11 `score_gaming.py` (king is not
   the cheapest attacker, promotion arrow resolves to the queen, count failed arrow searches) and
   re-run `score_gaming.py --db dev --engine` for the report, D8 supply report note.
2. UAT.md: rewrite Q-26; new questions for B1 (timeout on close, one session per day through size
   0; the Blunder Check twin is unchanged), C3 (shared day credit), B2 (prepare request instead of
   the progress read), D7 (direction-blind "verdict changed" is D-14 as written), and the
   no-change list (A2, A3, A7, A8, B3, B5, B9, C2, C5, E2, E8); "What the UAT changed on dev":
   user 14 played a third day at dev clock +90 days. L-3 commands: no `| tee`, `--log-file
   temp/threat-check/fill-pool-prod.log`, `git fetch origin production` first, exit codes
   0/2/3/4/130, the deployed-code guard and `--skip-deployed-check`. `docs/dev-tooling.md` entry
   for the fill options.
3. CHANGELOG: nothing new is user-facing beyond the existing bullets (check once).
4. SUMMARY.md (AC-1 to AC-17 with evidence, deviations incl. D-18's mechanism and Q-26, review
   outcome, learnings, deferred), STATE.md, ROADMAP.md, tick step 8.
5. Full pre-merge gate after the last code change (not yet run as a whole since the fixes).
6. Stop the headless Chrome (background task `b3mfumt9t`), then the final report. No merge.

### Session 9, end: close done up to the owner spot-check

- Scripts (`6aeab5ee1`): D7 triage, D11 score_gaming (report re-run, figures unchanged: 11.5% and
  25.5% on 305 dev windows), D8 supply note. UAT.md: Q-26 revised, Q-58 to Q-64, L-3 commands,
  dev-state note. `docs/dev-tooling.md` fill options. SUMMARY.md, STATE.md, ROADMAP.md, changelog
  Fixed bullet for the day credit.
- Full pre-merge gate after the last code change: ruff format (695 unchanged), ruff check, ty (app,
  tests, scripts; analysis), depth gate (2050 functions, no breach), `pytest -n auto -x` 8321 passed,
  8 skipped; frontend lint 0 errors (4 warnings in the gitignored `coverage/`), build, 7607 tests,
  knip clean.
- Next: the owner's human UAT, then the squash-merge (not done here).

### Session 10 (2026-12-15): beta sessions, better-move step added to the phase

- D-32: migration B deletes the existing sessions instead of backfilling their day. Its tests pass, and
  fail without the delete. Dev is past B, so the dev sessions stay.
- D-33: the better-move step moves into this phase. Not started. Next: step 9 of the order of work, from
  `.planning/seeds/closed/SEED-261215-p10-threat-check-better-move.md` and AC-19.

### Session 11 (2026-12-15): step 9, the better-move step (D-33) and the Reply step (D-34)

Plan, in order:
1. Backend of D-33: migration C, task, endpoint, resume, points, preparation filter. Done
   (`8e336dede`). 12 of 13 reverted safeguards fail a test; the 13th (the trainer lock on the submit)
   is doubled by the guarded UPDATE, which has its own test.
2. D-34's server field: `best_uci` per earlier threat question, read live. Done.
3. Frontend: the step in the drill on parts shared with Blunder Check (`useBetterMoveGrading`,
   `TrainBetterMoveStep`), Reply on the solution (`useThreatSolutionSteps`, the line model of
   `blunderCheckSolution.ts`, `useSolutionLines`). Done.
4. `score_gaming.py` with both bounds, new report.
5. Browser UAT on desktop and at the phone and fold sizes, for AC-19 and AC-20.
6. Independent review: points, reload, early reveal, double submit, the Reply step.
7. Full pre-merge gate, then SUMMARY, UAT (Q-65 onward), STATE, ROADMAP, CHANGELOG.

D-34 arrived while the frontend was being built. It conflicts with nothing built before it. Moved: the
better move's result and the game-move line, from the last question to Reply. The role `best` on the
solution now means the player's best move; the threat has its own role, `threat`.

Done the same day: the step 9 items 4 to 7. Report `score-gaming-2026-12-15.md`; browser UAT at nine sizes
(`b00.mjs` to `b08.mjs`); two reviewers, 6 server and 6 frontend findings, all fixed except the overnight
session (Q-68) and a dev-only migration case (a session expired but still inside its day when C ran; dev
has run C, prod has no session then). Next: the owner's spot-check (`UAT.md`), then the merge.
