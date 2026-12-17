# Phase 282 Summary: Threat Check as a Train mode

Merged to `main` on 2026-12-17 on the owner's word (squash of `phase/282-threat-check-train-mode`). Closed up to the
owner spot-check on 2026-12-12, reopened on 2026-12-15 for the better-move step (D-32 to D-34) and until the merge for
the owner's findings. Released 2026-12-17 (#557), L-3 done the same day.
Decisions D-01 to D-50 and AC-1 to AC-22 in `CONTEXT.md`; the decisions taken inside the phase and the
owner legs in `UAT.md` (Q-1 to Q-86, L-1 to L-6); the step log in `PLAN.md`.

## What shipped

- **Rules version and reports** (D-11 to D-14). Every window carries `rules_version`
  (`THREAT_RULES_VERSION`, 5 since rule round 6); own and pool reads skip older windows, a prepared session holding one is
  dropped and prepared again, unserved older windows are deleted. A fingerprint test fails on any rule
  constant changed without a bump. A "Disagree?" button on the solution stores a report (three reasons,
  optional comment, the key's rules version) in `threat_check_reports`. `scripts/threat_check/
  triage_reports.py` regrades the reported positions under the current rules and writes a
  rule-candidates sheet. Migration A `c2e4a6b8d0f1`.
- **Rule round 5** (D-10). G1 a colour-symmetric move order in the material search, G2 a capped deeper
  confirmation marks the verdict incomplete, G3 only the fastest mate is the key. Switched on in the
  registry on Claude's labels (`reports/threat-check/rule-candidates-2026-12-11-round5.md`), recordings
  and the fixture made again.
- **Search outside the transaction** (D-22): an answer is claimed, the transaction ends, the arrow's
  own line is searched with no connection and no lock, the grade is written under the lock again. Plus
  the carried-over fixes: a gone game's window is replaced at Start (D-25), a reload shows the solution
  of the window that just ended (D-23), expected threat-arrow errors stay out of Sentry (D-24).
- **A Train mode** (D-15, D-16, D-19, D-20; migration B `e4a6c8d0f2b3`). Size 0 to 18 in steps of 3
  (default 6), one session per local day with its expiry, resize by the 251 D-06 rules, reminder and nav
  badge over three modes, launch notice.
- **One finished mode completes the day** (D-30, late owner decision 2026-12-14): the streak's day rule
  is now "any one mode done" for all three modes, replacing 251 D-02 / D-19. The nav badge and the mode
  cards' count badges keep their counts and turn grey once the day counts; the reminder stops after the
  first finished session; the streak explainer and the Threat Check launch notice say so.
- **Leaderboards and medals** (D-05, D-28): Threat Check Points and Score % (qualifies at 18
  sequences), weekly standings and medals under their own keys, a three-way mode switch on the card.
- **The page** (D-21, D-26, D-27): for everyone, guests included (pool windows only, on no board); a
  live third mode card with Spike; a shared rules stepper before the first session of both drills
  (Bruno's four texts moved there) and behind "Rules, step by step" on both cards, there as a page of its
  own (D-35); the drill on its own
  route `/train/threat-check` without a tab; hand-offs between all three score screens; no Threats tab.
- **12 seconds per question** (D-41, late owner decision 2026-12-16), up from 10, as in Blunder Check; the
  ring's colours are 4 s each.
- **Supply** (D-17, D-18): prod measured (`reports/threat-check/supply-2026-12-12.md`), a 20-cell grid of
  60 windows each, `scripts/threat_check/fill_pool.py` (dry run by default) to fill it from the operator's
  machine, a first session prepared when the Train landing opens, and a "being prepared" screen that
  starts the session by itself.
- **Score % gaming measured** (`scripts/threat_check/score_gaming.py`,
  `reports/threat-check/score-gaming-2026-12-15.md`, with the better move's point).
- **The better move** (D-33, migration C `f6b8d0e2a4c7`): after the last question of a sequence, whatever
  the answer there, the trainer plays a good move with every threat on the board in red, for one more
  point and without a clock. Board, grading and retry are shared with Blunder Check
  (`TrainBetterMoveStep`, `useBetterMoveGrading`).
- **Reply on the solution** (D-34): that move is a step of its own after the questions, with Move, Best and
  Game chips and browser-engine lines as on Blunder Check's solution. Earlier questions that held a
  threat get a Best chip, the last question keeps only Arrow and Threat.

## Acceptance criteria

| AC | Status | Evidence |
|---|---|---|
| AC-1 Rules version | pass | `tests/services/test_threat_rules_version.py` (fails on an unbumped change of `THREAT_ES_DROP` and of a `GraderRules` default); `tests/routers/test_threat_check_rules_version.py` (version filter, stale prepared session dropped at Start and by the prep task, open session keeps its key, served points unchanged; filter and drop each mutation-proven); `tests/test_phase_282_rules_version_migration.py` |
| AC-2 Report | pass | `tests/routers/test_threat_check_rules_version.py::test_a_reached_question_can_be_reported_once_its_window_ended` and the refusal tests next to it (before the end, another user's window, unknown reason), `test_a_nul_character_in_a_comment_is_dropped` (review fix); `ThreatCheckSolution.test.tsx` "ThreatCheckSolution report" (6 tests, incl. the dialog staying open while sending) |
| AC-3 Triage | pass | `tests/routers/test_threat_check_triage.py` (stub grader: `not_a_threat` whose move left the key and `answer_should_count` whose arrow scores now are fixed, the rest on the sheet; review fixes `test_a_window_of_the_current_rules_is_never_fixed`, `test_a_smaller_threat_arrow_now_in_the_full_key_is_fixed`). Dev run after the UAT's report: `uv run python scripts/threat_check/triage_reports.py --db dev` printed "1 reports on 1 questions; fixed 0, still open 1, not regraded 0" (`temp/threat-check/triage-dev-2026-12-12.md`) |
| AC-4 Rule round 5 | pass (labelled by the owner 2026-12-17: L-1; two labels became D-45 and D-46) | `measure_rules.py --mirror` re-run at the close: "Recorded questions, registry: 0 of 1742 differ with colours swapped", "Fixture entries, registry: 0 of 74 differ" (without G1: 115 of 1,742 and 6 of 74). The cap hit is surfaced (G2) and handled by the stated rule; next to a mate only the fastest mate is the key (G3). Tests in `tests/services/test_threat_grader.py`, each rule proven by reverting it (order tie-break off: 98 fail; exchange tie-break off: 1; mate tier off: 12; cap not surfaced: 2). Measurement against the labels in the sheet's header: no owner label changes, keys equal to the owner's 16/24 and 6/7 before and after |
| AC-5 Size and resize | pass | `tests/routers/test_threat_check_train_mode.py` (opens with the stored size, cut and topped up as it opens, the five 251 D-06 cases, size 0 closes, a finished session never reopens; review additions for size 0 and back, Q-59); `tests/routers/test_train_threat_check_mode.py` (0 to 18 step 3, default 6, all three at 0 refused by API and table); `tests/test_phase_282_train_mode_migration.py` (existing rows read 6, 8 rejected rows, up and down) |
| AC-6 Streak (D-30) | pass | `tests/services/test_train_scheduler.py::test_day_is_complete_when_any_mode_is_done` (all 8 combinations); `tests/repositories/test_train_three_mode_streak.py` (each mode alone credits, later finishes add nothing, after midnight once, late completion of a missed day, lazy walk, one-day read incl. a leftover session at size 0, launch day ignored); `tests/repositories/test_train_two_mode_streak.py` (puzzles credit then blunder check adds nothing, off-day credit from one mode); `tests/services/test_train_reminder_service.py::test_reminder_skipped_when_puzzles_done_bc_pending`, `::test_reminder_skipped_when_only_threat_check_is_done`. With the old rule put back in `day_is_complete`, 35 of these tests fail; restored, all pass |
| AC-7 Session day and expiry | pass | `tests/routers/test_threat_check_train_mode.py::test_an_unfinished_session_expires_and_only_unseen_windows_come_back`, `test_a_sparse_schedule_keeps_the_session_until_the_next_session_day`, review fix `test_a_question_left_on_the_clock_is_a_timeout_when_its_day_closes` |
| AC-8 Leaderboards and medals | pass | `tests/services/test_train_leaderboard.py`, `tests/repositories/test_train_leaderboard_repository.py`, `tests/repositories/test_train_medals_finalization.py`, `tests/routers/test_train_leaderboard.py` (two keys, Score % at 18, guests and opted-out hidden, standings and medals, tally per mode; four rules proven by reverting); `TrainLeaderboardCard.test.tsx` "three-way mode switch" (6). Browser: the third mode on the leaderboard (screenshots in `temp/threat-check-uat/282/`), one Threat Check medal claimed in the dialog |
| AC-9 Launch for everyone | pass | `fbb81652d`: API tests for a user without the beta flag and a guest (start, play, finish; guest gets pool windows only and is on no board; `position-threats` still refuses a non-beta user); `Train.threatCheck.test.tsx` (Start for a registered user and a guest, level step once). Browser: the guest flow at 475x663 (level step, Spike's rules, 3 pool windows, end screen) |
| AC-10 No connection during the search | pass | `tests/routers/test_threat_check_search_outside_tx.py` (pool `checkedout()` 0 and the trainer lock free during a slow stub search; a grading cut between claim and write is graded on the next read; a reload during the search grades once; review fix: a search that raises grades from the stored key); the 273 overtaking test still passes |
| AC-11 Supply | pass (prod fill: 1,200 windows, 60 in each of 20 cells, 2026-12-17) | `reports/threat-check/supply-2026-12-12.md` (prod: 2,305,567 candidates, no cell short, thinnest cell 47 times the target; grid 20 x 100 Elo, target 60, slider maximum 18). Dev fill: 303 windows (`temp/threat-check/fill-pool-dev-2026-12-12.log`); afterwards every level 600 to 2600 draws 18 windows (`temp/threat-check/ac11-dev-levels-2026-12-12.md`; outside 1100 to 1800 the windows come from outside the band because dev only has those cells, Q-51). Landing preparation: `tests/routers/test_threat_check_landing_prep.py` (12, through the new prepare request). Scripts: `tests/routers/test_threat_check_fill_pool.py` (26), `tests/services/test_threat_check_measurements.py` (19) |
| AC-12 Score % gaming | pass (owner, 2026-12-17: publish, L-4) | `reports/threat-check/score-gaming-2026-12-15.md`, recomputed with the better move's point: see "AC-12 numbers" below |
| AC-13 Rules stepper | pass (copy approved by the owner 2026-12-17, L-2) | `TrainRulesStepper.test.tsx` (10, incl. the board size per viewport height), `ThreatCheckTab.test.tsx` (Spike's rules before a first session, once; not on a resume), `TrainModeSettings` tests (opens again from both cards), `BlunderCheckTab` tests (Bruno's four texts, no intro in the host bubble). Browser: stepper and dialog at all six sizes after the two layout fixes (`09d9d7c7f`, `e08cf585c`) |
| AC-14 The page | pass | Browser UAT in headless Chrome (driver `temp/threat-check-uat/282/cdp.mjs`, scenarios `s01` to `s36`, screenshots `01` to `63`, `evidence.log`): three mode cards, Threat Check's row pending / in progress / done / off, slider minimum as the last mode on, launch notice for an existing user and not for a new one or a guest, nav badge, hand-offs, no Threats tab, the leaderboard's third mode; every screen at 375x553, 375x647, 475x663, 704x845, 933x617, 1280x800 with no horizontal overflow. `docs/mobile-foldable-layout.md` has the Phase 282 entry. D-30 badge colours: `App.test.tsx` "badge is red while the day is open and grey once one mode completes it" (fails with the wiring reverted), `TrainModeLauncherRow.test.tsx` (3 modes); browser on dev user 28 at dev clock +2 d: before, nav badge 29 red (`temp/282-uat-d30/01-desktop-day-open-red.jpg`); after one completed puzzle session, nav 23 grey, Blunder Check 12 and Threat Check 11 grey, flame 1 with one freeze (`02-desktop-day-complete-grey.jpg`); bottom-bar badge at 375x647 grey, `data-state=done`. User 28's row restored from a snapshot afterwards |
| AC-15 Carried-over fixes | pass | Reload on a finished window shows the identical solution (browser, 105 chars before and after); `ThreatCheckTab.test.tsx` (D-23 resume and marker tests); `usePositionThreats.test.tsx` and `queryClient.test.ts` (409, 422, 503 not reported, no refetch on focus); `tests/routers/test_threat_check_gone_game.py` (4) |
| AC-16 A whole day | pass (before D-30; the D-30 rule is AC-6/AC-14) | Browser, user 14 with the dev clock: after one of three modes streak 1, after two still 1, after the third 2 ("2 of 7 this week"); rows "Done today, 13 / 12 / 21 points"; the Threat Check points on the board; the next session prepared after each finish (dev DB after the close: user 14 sessions 27, 28, 29 `completed`, 33 `prepared`); the report of the UAT in `threat_check_reports` (id 1, triaged in AC-3) |
| AC-17 Arrow input on a real phone | pass (owner, 2026-12-17: L-5) | The owner tested arrow input: "it's fine". Before that, touch arrows checked in headless Chrome at 375x647 (key arrow, wrong arrow, false alarm) |
| AC-18 No beta session | pass | `tests/test_phase_282_train_mode_migration.py::test_round_trip_over_existing_rows`, which fails without the delete |
| AC-19 Better move | pass | `tests/routers/test_threat_check_better_move.py` (all five answers, no step after an earlier wrong answer, grades and points, second and concurrent submits, illegal move and other trainers, reload, last sequence, resize, mode off and on, day passed, deleted game, preparation filter); `tests/test_phase_282_better_move_migration.py`; `threatCheckDrill.test.ts` and `ThreatCheckDrill.test.tsx` "the better-move step". Mutations: 12 of 13 server safeguards fail a test when removed (the 13th, the trainer lock on the submit, is doubled by the guarded UPDATE, which has its own test). Browser: see "Browser UAT of step 9" |
| AC-20 Reply | pass | `test_only_earlier_threat_questions_carry_their_best_move`, `test_a_sequence_that_ended_early_shows_the_best_move_of_its_last_reached_question` (deleted game and missing best move included); `threatCheckSolution.test.ts` "the Reply step"; `ThreatCheckSolution.test.tsx` "the Reply step" (13). 16 frontend and 3 server reverts each fail a test. Browser: see below |
| AC-21 Game line | pass | `test_solution_carries_neutral_game_info_for_a_foreign_window_only` (own and foreign); `ThreatCheckSolution.test.tsx` "ThreatCheckSolution game line" (6, one per layout); headless Chrome, dev user 14, session 44, at nine sizes from 375x553 to 1920x1080, foreign and own (the own response patched in the browser): one line each time, no horizontal overflow, reachable above the bottom bar (`temp/threat-check-uat/282-game-info/`) |
| AC-22 Streak gaps outside Threat Check | pass | `tests/routers/test_blunder_check_streak_gaps.py` (D-42, D-43, D-44, the review findings); `BlunderCheckTab.test.tsx` "a reload on the last solution opens it again ...", "a restored solution waits ...", "a solution before the last one is cached by Analyze only"; `useBlunderCheckSession.test.ts` (progress read again). Each fix reverted and seen to fail. Headless Chrome on an isolated database (`temp/threat-check-uat/282-s5b/a.mjs`, `b.mjs`, before the review's fixes): the day is credited on the last solution before Next, a reload opens it again, Next shows the score; size 0 and back keeps session 8; ticking yesterday's day off leaves streak 3 and the one freeze. Prod, read only: two sessions played to their end and not counted (Q-83), nothing written |

### Browser UAT of step 9

Headless Chrome, dev user 14, dev-clock days +110 and +111 (scenarios `b00.mjs` to `b08.mjs`, screenshots
`80` to `97` and `evidence.log` in `temp/threat-check-uat/282/`):

- One 18-sequence session played through: last question caught, missed, wrong arrow, smaller threat and
  timed out; best move, the game's blunder and a move only the browser engine could grade. End screen
  125 of 169 points, equal to the sum in the database; 16 better moves for 16 sequences that reached their
  last question.
- The step and Reply at 1280x800, 375x647, 375x553, 475x663, 704x845, 933x617, 416x569, 616x728 and
  816x528: no horizontal overflow at any size.
- During the step: solution 409, the open session without outcome, finish 409 in the last sequence, a
  reload offers the step again, two moves in a row send one POST, a second submit answers 409.
- Reply: three chips, merged chips, Best on earlier threat questions only, an early end without Reply,
  Analyze and Back with the moves on the board, a reload on the solution.
- After the review's fixes: mode off and on with the solution still refused, a lost submit with Retry, a
  step left and reopened, an own move taken back.

### Pre-merge gate after the final review (2026-12-16)

Run in full on `6f21a8c66`, with `main` (up to `48872347d`) merged into the branch; every step exit 0 and
no file changed: ruff format and check, ty (app, tests, scripts, analysis), nesting depth,
`pytest -n auto -x` (8,388 passed, 8 skipped), frontend lint, build, tests (7,698 passed) and knip. One
Alembic head (`f6b8d0e2a4c7`).

### Pre-merge gate of step 9

Run in full on `1cbb9059c`, after the last code change; every step exit 0 and no file changed: ruff
format and check, ty (app, tests, scripts, analysis), nesting depth, `pytest -n auto -x` (8,362 passed, 8
skipped), frontend lint, build, tests (7,673 passed) and knip.

### AC-12 numbers

`uv run python scripts/threat_check/score_gaming.py --db dev --engine --out
reports/threat-check/score-gaming-2026-12-15.md` (exit 0; 1,285 arrow searches, 0 without a line). The
two strategies have no rule for the better move, so both bounds are given: its point never earned, and
always earned where the last question was reached.

| Strategy | Recorded questions (1,742), Score % | On the board (324 dev windows), better move never / always earned |
|---|---|---|
| Always No threat | 23.1% | 10.3% / 12.8% |
| Always the most valuable capture | 53.7% | 22.8% / 24.5% |
| For scale: right on 50% of the questions | | 20.4% / 22.2% |
| 60% | | 28.5% / 31.4% |
| 70% | | 38.9% / 43.1% |
| 80% | | 52.1% / 58.0% |
| 90% | | 68.6% / 76.7% |

The window rule (the first wrong answer ends the sequence, unreached questions still count as
possible) is what takes the capture strategy from 54% to under 25%. Verdict: owner leg L-4 (proposal:
publish, re-check two weeks after launch).

## Independent review

Five fresh reviewers, each given named claims to attack: (A) migrations and schema, (B) session
lifecycle, grading and the rules version, (C) streak, boards and medals, (D) the prod-writing scripts,
(E) the frontend. None could break the migrations, the claim/search/relock path, ownership checks, the
round-5 symmetry (300 random positions mirrored, 0 differences), the boards, or the dry run's
read-only guarantee. Real findings and their fixes (full triage in `PLAN.md`, "Review findings"):

- Prod fill script (`39fccff8a`): refuses a checkout that differs from `origin/production` or a dirty
  `app/`, and a database with newer rules; a dead engine is its own exit code; the cell is recounted
  before each batch; connection retry; only "already in the pool" and "game gone" are skipped; the
  sample covers only the open cells; `--log-file`.
- Sessions (`8ba678d09`): a question on the clock when its session closes ends as a timeout (it used to
  count nowhere, so walking away kept Score % clean); size 0 and back continues the day's session (it
  opened a new one each time); the result counts ended windows on both sides (166%); finish takes the
  trainer lock and completes only an open session; a search that raises no longer blocks the window; a
  NUL in a comment; an open session of a passed day no longer blocks the landing preparation; a session
  finished after midnight credits its day once (shared day credit); the landing preparation is its own
  request (it ran on the nav badge's progress read on every page) and runs one at a time; the app's
  writer skips a refused row instead of losing the batch.
- Frontend (`1f7012ac2`): a session resized on another device no longer dead-ends the drill; session
  points after a re-read; Back/Forward onto the drill route starts nothing; Try again guard; the report
  dialog stays open while sending; the notice dismissal cannot flicker back; the landing sends the
  prepare request.
- Scripts (`6aeab5ee1`): triage edge cases, score-gaming tie-breaks and failed-search count, the supply
  note at the ladder ends.

Every fix has a test that fails with the fix reverted (mutation runs logged in `PLAN.md`). The
findings left unchanged are listed for the owner in `UAT.md` Q-64.

**D-30 review** (2026-12-14, one fresh reviewer given six named claims on the diff): one real
finding, fixed. `streak_credited_on` keys one date only; under the any-mode rule a day's second and
third sessions reach the eager credit, so a Blunder Check session of Monday finished on Tuesday
(after Tuesday was credited) earned Monday a second credit as a "late completion", and every later
settings PUT then re-credited Tuesday (+1 freeze each). Fix: `apply_day_completion` credits a day
only on its first completed session (`completed_sessions_on`), and the settings PUT calls it only
when a resize completed a session. Tests: `test_train_three_mode_streak.py::test_a_second_session_of_a_credited_day_finished_late_mints_nothing`,
`test_train_settings_two_modes.py::test_settings_put_without_a_resize_never_recredits_today`; each fails
with its fix reverted. Three `test_train_settings_service.py` tests that expected a PUT to credit a
day from raw-seeded (never credited) sessions were rewritten: a PUT now credits only when it completes
a session. Held by the reviewer: callers of the changed signatures, every path that marks a session
completed needs real play (at least one played window or puzzle), the frontend states fail closed to
red, the rewritten tests are not vacuous. Not changed: `bg-red-500` now appears as two named
constants (route dot, badge due), different meanings.

**Step 9 review** (2026-12-15, two fresh reviewers on the diff, one for the server and one for the
frontend, with 9 and 10 named claims, among them points, reload, early reveal, double submit and the
Reply step). Points, reload, double submit, the deleted game, the migrations and Blunder Check held.
Fixed, each with a test that fails when the fix is reverted unless noted:

- Early reveal: switching the mode off closed the session and showed the solution; switched on again the
  same day, the step still gave its point.
- The task's list of graded moves contained the game's blunder in 7 of 325 dev windows.
- A downgrade and a new upgrade of migration C added the point twice.
- The own-anchor query probed every blunder of a trainer for a best move (dev user 28: 44 ms without the
  filter, 910 ms with it, 2 of 21,161 rows excluded). Removed; the preparation already skips such anchors
  (`test_the_preparation_needs_a_best_move_other_than_the_blunder`). No timing test.
- Move grades and the lit chip survived a step that was left and reopened, so an engine move could show
  "??" (shared hooks, also fixed for the puzzle reveal).
- An own move taken back on the last question left every arrow dimmed.
- Sending a report repeated Reply's three searches, and the board's engine competed with them.
- A better move lost to a dropped connection vanished without a word; it now stays with Retry.

Not changed: a session left open overnight can be played out until the next Start, better move included
(the rule for answers, Q-68).

**Final review** (2026-12-16, after all iterations D-30 to D-39: five fresh reviewers on the whole
branch, then one more on the fixes). No merge blocker in the first round, 20 findings. The re-review of
the fixes found two regressions they had made, fixed as well. Fixed, each with a test that fails when the
fix is reverted (text corrections have none):

- Streak: a session played to its end lost its day when the app was closed on the last solution (D-40,
  `test_the_last_move_credits_the_day_without_the_score_screen`), or when its last question ran out
  overnight; a progress read at the moment of a late finish lost the day and its freeze
  (`test_a_progress_read_during_a_late_credit_does_not_lose_the_day`); the badge was red on an off day
  after a completed day.
- Sessions: a mode switched off and on counted a whole new session on the card; a size change during an
  arrow's search issued a question into a closed session; a timeout found by a reload was dated at the
  reload. From the re-review: a window stuck for the day after off and on during a search, and a second
  session after a timezone there and back.
- Page: a reload on a solution changed its bot, and one during the last grade lost the solution; the card
  said Start for a session under way; the rules page could close out of Train after a sign-in redirect; a
  borderline timeout said "There was no threat"; copy promised own games to users without any.
- Operator and admin: the pool fill retries the builders' own read; the activity page's account-age chart
  counts Threat Check.

Browser check in headless Chrome on the running app (`temp/threat-check-uat/282/s78-*.mjs` to `s80.mjs`,
1280x800 and 375x647): the streak moves with the last move, before the score screen; a reload on each of
three solutions keeps its text and bot; a reload during the last grade opens the solution.

Left as they are: browser Forward onto a rules page that a Start has replaced closes to the drill; size 0
and then a larger size without any supply leaves a session with nothing to play, which the next Start
finishes. Three streak gaps outside this phase, all live on prod, were seeded as SEED-261216-s5b and joined
the phase on 2026-12-16 (D-42 to D-44, AC-22).

**Review of the streak-gap fixes** (2026-12-17, one fresh reviewer told to refute five claims): seven
findings, five fixed, each with a test that fails when its fix is reverted. A Blunder Check Start and two
quick settings saves deadlocked (introduced by the fix; 80 random races pass with the trainer lock and
deadlock without it); a day off was still credited twice after an earlier day's session was finished late; a
save that also moved the timezone ahead still judged the day off; the next Start expired a session whose last
question had run out while the app was closed; a restored solution showed before the server had named the
session, and a failed finish had no way back. Two were trade-offs for the owner,
decided 2026-12-17 (no lost streaks first, cheating second): a missed day that can still be made up no longer
costs anything when the weekdays change (Q-82, changed, four test cases fail with the old rule), and
skipping a day by unticking it is accepted (Q-84).

## Deviations from CONTEXT.md

- **D-18's mechanism**: the landing preparation is `POST /threat-check/sessions/prepare`, sent by the
  Train landing, instead of a side effect of `GET /train/progress` (that read is also the nav badge's on
  every page). Same outcome, decided at the review (UAT Q-61).
- **Q-26 revised** (my own decision, not a D-xx): a window whose question was on the clock when its
  session closed is now a timeout instead of uncounted (Q-58).
- **One session per day through size 0** (D-15 made to hold where it did not; Q-59).
- **The shared day credit changed** for all three modes (C3, Q-60): one fix in
  `train_repository.apply_day_completion`.
- **D-30 after the close** (owner, 2026-12-14): the every-mode streak rule of D-02/D-19 became "one
  finished mode completes the day", with grey badges once the day counts. Folded into this phase so no
  user sees "all three required". The `*_streak_from` columns stay, unread. The owner's default-6
  change (`27e505b68`) left "3" in the changelog, ROADMAP and this summary; fixed with D-30.
- **D-31 after the close** (owner, 2026-12-15): Analyze on the Threat Check solution opens in the same
  tab, and Back restores the question, line and position. Evidence: `ThreatCheckSolution.test.tsx`
  ("opens again on the question, line and position ...", with and without StrictMode),
  `ThreatCheckTab.test.tsx` (Back, a reload after it, a malformed view); headless Chrome at 1280x900
  and 375x647 (`temp/threat-check-uat/282/s40.mjs`, `s41.mjs`, screenshots 70 to 73): one tab before
  and after, same question, board and bot after Back, marker gone after Next. Found on the way: the
  shared `useTrainRevealTree` lost a restored position under StrictMode (development only), fixed
  there; reverting the fix fails the StrictMode test.
- **D-32 after the close** (owner, 2026-12-15): the beta's sessions are deleted by migration B (AC-18).
  Evidence: `test_round_trip_over_existing_rows` in `tests/test_phase_282_train_mode_migration.py`,
  which fails without the delete.
- **D-33 and D-34 after the close** (owner, 2026-12-15): the better-move step and the Reply step joined the
  phase (AC-19, AC-20). Built as decided; the details I settled are Q-65 to Q-79.
- **D-35 after the close** (owner, 2026-12-16): the rules use the drills' layout, and the card opens them as a
  page instead of a dialog. Evidence: `TrainRulesStepper.test.tsx` (stage, place of the buttons per screen,
  board shrinks to the text), `Train.threatCheck.test.tsx` "a mode's rules on their own page" (opens from
  both cards, Got it, browser Back, deep link, scroll position), each safeguard reverted and seen to fail;
  headless Chrome at twelve sizes, every step of both modes (`temp/rules-page/r01.mjs` to `r03.mjs`, sizes in
  `docs/mobile-foldable-layout.md`). Its review found four older problems, fixed with tests (`UAT.md`).
- **D-37 after the close** (owner, 2026-12-16): the solution shows the game line (AC-21).
- **D-38 after the close** (owner, 2026-12-16): a "New" pill and a static gold glow on the Threat Check card
  while its launch notice is up. Tests: `TrainModeSettings.test.tsx` (2). Browser at 1280, 704 and 375px with
  the flag forced in the response: pill and count on one line, no horizontal overflow, gone without the flag
  (`temp/threat-check-uat/282/70-new-pill-*.jpg`).

- **D-42 to D-44 after the close** (owner, 2026-12-16): SEED-261216-s5b joined the phase (AC-22). Found on
  the way and fixed: a Start without supply rolled back the completion of a past session.

- **D-45 and D-46 after the close** (owner, 2026-12-17): rule round 6, rules version 3. The owner's labels on the
  round 5 sheet showed key moves the engine refutes. Measured on the recordings (`measure_rules.py`): 25 of 1,742
  keys change (27 moves leave, 3 join, 6 questions go from threat to none); keys equal to the owner's 16 to 17 of
  24 on the second sheet, 6 of 7 and 28 of 43 on the first as before; the game reply stays in 82 of 363 anchor keys.
  About 6% of the questions (101) need an extra engine search. Colour symmetry with the scores: 0 of 1,742 questions and 0 of 77 fixture entries differ (`measure_rules.py --mirror`).
  Tests: the three `round-5-sheet` fixture entries, the section "Rule round 6" in `test_threat_grader.py`,
  `test_a_capture_the_engine_refutes_is_not_drawn`, "a drawn move the engine refutes" in
  `threatCheckSolution.test.ts`; each rule and guard reverted and seen to fail (one of them by a hang). Live
  engine, two runs per position: all four of the owner's positions graded as labelled (`diagnose_position.py`).
  Browser: the solution's copy for a refuted arrow (`temp/threat-check-uat/282/s91-refuted-copy.mjs`; the flag was
  set in the response, since the served window cannot be chosen). Independent review: no wrong key, identical to
  the old grader on 2,612 positions with both rules off; its findings are fixed (a cap on concurrent searches, a
  limit on the analysis board, the mirror check ran without the scores, a miscount in the calibration report), one
  was the owner's (Q-85) and became D-47.
- **D-47** (owner, 2026-12-17), rules version 4: ten smaller threats of the recordings leave, no verdict
  changes. The rule itself changes no key, but re-recording the engine scores moved four keys near the bar
  (`anchor-2557245-50-lead3`, `anchor-1596259-30-lead2`, `anchor-1913353-44-lead4` and `-lead5`: engine noise) (`temp/threat-check/round6/smaller.py`); 121 instead of 129 questions have a smaller threat, 167 instead
  of 101 need an extra search. Tests: `test_a_smaller_threat_is_scored_after_the_key_and_vetoed`,
  `test_a_smaller_capture_the_engine_refutes_is_not_drawn`, fixture entry `anchor-419540-64`.
  pytest 8,438 passed / 8 skipped. The analysis board takes 0.8 to 1.7 s on the owner's four positions (dev machine).
  Gate on this state (2026-12-17): ruff, ty, nesting depth, pytest 8,435 passed / 8 skipped, frontend lint, build,
  7,704 tests and knip, all green.

- **D-48** (owner, 2026-12-17), rules version 5. Against before round 6, 34 of 1,742 keys change (threat / unclear /
  none 906 / 141 / 695); 12 differ from the labelled sheet, listed at its end. The older labels are as before (17 of
  24, 6 of 7, 28 of 43), the game reply stays in 82 anchor keys. 167 questions need the veto. Two recordings
  of all scores are byte-identical (`cmp`); before, four keys differed. The key agrees with a 5M-node reference better than
  at 400k nodes: 4 keys differ instead of 7 to 9 (`temp/threat-check/round6/depth.py`, measured before the hash was
  cleared). The analysis board takes 0.8 to 3.3 s on the owner's four positions (dev machine), up from 0.8 to 1.7.
  Tests: fixture entry `seed-203`, `test_the_veto_compares_two_searches_of_the_same_depth`,
  `test_the_vetos_searches_are_deeper_and_start_from_a_cleared_hash`,
  `test_a_fresh_hash_starts_a_new_game_for_every_search`; bar, base search, depth and cleared hash each reverted and seen
  to fail. Colour symmetry: 0 of 1,742 questions and 0 of 79 fixture entries differ. pytest 8,448 passed / 8 skipped.
  Dev pool refilled under version 5 (279 windows in 16 min, no failed cell besides the ones without enough games);
  AC-12 re-measured on it: 10.2 to 12.4% and 21.1 to 22.6%, a little lower than before
  (`reports/threat-check/score-gaming-2026-12-17.md`).
  Second independent review (D-47 and D-48 only): no wrong key, the searches repeat exactly after warm searches,
  timeouts and a killed worker. Fixed: the drill's deep search saw the game's earlier moves and the analysis board's
  did not (one score of 113 differed, no key), and `position-threats` held its database connection while the engine
  ran. Accepted: a search cancelled within about 4 ms of clearing the hash runs on and delays the worker's next
  search by about a second.
- **Copy of a drawn arrow the engine refutes** (owner's report, 2026-12-17; no key changes, rules version stays 5). A drawn
  exf3 that loses the queen to Rxe7 read "only saves a piece you could have taken": `grade_line` never set `refuted`.
  It now reads D-48's bar, so the solution says "exf3 is no threat: Rxe7 is a strong answer." Lines stored before keep
  the old text. Tests: `test_a_drawn_parry_that_loses_to_a_strong_answer_is_refuted` (reverted and seen to fail), "a parry
  that loses to one" in `threatCheckSolution.test.ts`; `search_arrow_line` on the reported position with the live engine.
  Left as is, on the owner's word: keys by the engine test alone (Bb7, Rfe1), whose solution gives no reason.
- **Analysis board arrows: capped searches and admins only** (D-49, D-50; owner's report, 2026-12-17; no key changes, rules
  version stays 5). Tests: `test_a_capped_material_search_goes_by_a_shallower_one` (reverted and seen to fail),
  `test_position_threats_is_admin_only`, "hides the threat arrows from everyone but admins" in `SettingsPanel.test.tsx`.
  `diagnose_position.py` on game 1460100, ply 24: Bb2 and Bd2, where it gave h4, g4 and b4. The fallback took 0.06 s there.

**Closing review** (2026-12-17, one fresh reviewer told to refute seven claims about the last three code commits: the
refuted-arrow copy, the fixes of the D-48 review, D-49 and D-50). No defect. Two test gaps, closed with tests that fail
when the code is reverted: the admin gate of the board's request ("threat arrows are for admins only" in
`Analysis.test.tsx`), and a capped search that finishes at no depth or only at a shallower one
(`test_a_search_that_finishes_at_no_depth_gives_no_win` and the test above it). Measured by the reviewer:
17 of 5,014 random dev positions hit the cap; on 24 capped positions against an uncapped search, wrong arrows fell from
30 to 2 and missed ones rose from 3 to 6; all 94 deep-scored dev questions graded the same, so the rules version stays 5.
Accepted, admins only: no total time budget over the fallback depths (9 s at most on real positions under load, 28 s
on one artificial board).

Browser check of D-49 and D-50 (headless Chrome, `temp/threat-check-uat/282/s93-admin-arrows.mjs`, screenshot
`s93-admin-arrows.jpg`): game 1460100 at ply 24 draws Bb2 and Bd2 for an admin, who has the switch in Settings; a
non-admin with the old switch on sends no request, gets 403 on a direct one and has no switch.

### Pre-merge gate at the merge (2026-12-17)

`bin/pre_merge_gate.sh` with `main` (`dc14994c9`) merged into the branch, after the last code change: passed, no files
modified. Backend 8,454 passed, 8 skipped, frontend 7,706 passed.

## Data canary

None needed: the phase adds no column or table that the import or analysis pipeline writes (reviewer A
confirmed). Every new column is written by the Train request paths or by the operator's fill script.

## What was learned

- Two reviewers independently found the same two gaps (walking away from a question, and size 0 then
  N), both in rules I had written myself and judged acceptable. A rule that leaves a gaming path open
  needs a reviewer told to game it, not just to check it.
- A trigger placed on a shared read (the progress query) inherits every caller of that read. The nav
  badge made a "landing" preparation fire on every page.
- The browser UAT found three layout defects that the component tests passed (stepper buttons under
  the bottom bar, a dialog taller than the screen, a rounding mismatch). The 375x553 size is the one
  that catches them.
- State keyed to a position only hides old data, it does not drop it. Two hooks kept grades and focus
  under a FEN key, and a step that is switched off and on again on the same FEN got them back.
  `useRevealPreview` had the same bug fixed and commented; its siblings did not.
- "Closed" is not "over": the early-reveal hole came from reading a switched-off session as finished,
  although this phase itself had made it reopenable (Q-59).
- A mutation that makes a test hang leaves the file mutated until the run is killed: always wrap
  mutation runs in `timeout`, and write waits so that a missing cancel fails rather than hangs.
- "Engine noise" had a cause: the hash a pool worker keeps from earlier positions. A single-threaded, node-limited
  search from a cleared hash repeats exactly. Look for the source of noise before buying depth against it.
- Compare a rule change against the committed recording, not only against the old rule on the new recording: that
  comparison hid four keys the re-recording had moved.
- A bar at zero on a noisy measure is a coin flip. Measure the noise (the same search three times, and a deep one)
  before choosing a threshold, and re-run every old label, not only the new ones: the old sheet caught it.
- Module state loaded in `main` is missing in a worker process since Python 3.14 (`forkserver`): a check can pass
  because it checked less than it says. Hand the data to the worker with the job.
- A fix in a state machine needs the same review as the feature: two of the final round's fixes were
  right for the case they came from and broke the neighbouring one (closed, then opened again).

## Deferred

- From CONTEXT.md: level 2 (own ideas), the TypeScript grader port, a cooldown against stretches seen
  in Blunder Check, difficulty ordering, "Train this" from the Library, a worker-fleet job type,
  refunding points for a right report, threat arrows for everyone, the habit question.
- Rule round 7 candidates (a trade in the middle of a line) and the reports as its
  input: in the seed, "Carried over from Phase 282".
- A2 dead rows, B9 the beta
  `position-threats` connection (Q-64).
- The activity page's outcome charts for Threat Check (it counts in the account-age chart only).
- Score % re-check two weeks after the launch (L-4).

## Owner legs (`UAT.md`)

L-1 and L-6, the rule sheets, are done; L-2 (done) Spike's rules steps and example boards; L-3 (done 2026-12-17) fill the pool on prod; L-4 the Score % verdict; L-5 (done) arrow input on a real phone.
